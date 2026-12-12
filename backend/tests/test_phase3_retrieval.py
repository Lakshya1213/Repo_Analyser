"""Phase 3 tests: offline cached BGE model, AST chunking, hybrid RRF, 1-hop graph, and Recall@5 >= 85%."""

import os
from uuid import uuid4

import numpy as np

from parser_graph.ast_pass1 import parse_python_file_pass1
from parser_graph.ast_pass2 import resolve_cross_file_references
from parser_graph.graph_engine import build_dependency_graph
from parser_graph.module_resolver import ModulePathResolver
from retrieval.chunker import build_ast_chunks_for_file
from retrieval.embedder import embed_documents, embed_query, get_embedder, is_model_cached_locally
from retrieval.faiss_store import save_faiss_and_chunks, load_faiss_and_chunks
from retrieval.hybrid_search import hybrid_search_in_memory


def test_offline_bge_model_cached_no_network(monkeypatch):
    """Confirm cached BGE model loads cleanly offline without any re-download."""
    import retrieval.embedder as emb_mod

    assert is_model_cached_locally() is True
    # Reset singleton to simulate fresh server startup and forbid any online download
    monkeypatch.setattr(emb_mod, "_CACHED_MODEL", None)
    monkeypatch.setattr(emb_mod, "_CACHED_KEY", None)

    orig_init = emb_mod.TextEmbedding.__init__

    def strict_offline_init(self, *args, **kwargs):
        assert kwargs.get("local_files_only") is True, "Tried to load without local_files_only=True!"
        return orig_init(self, *args, **kwargs)

    monkeypatch.setattr(emb_mod.TextEmbedding, "__init__", strict_offline_init)

    model = get_embedder()
    assert model is not None
    assert os.environ.get("HF_HUB_OFFLINE") == "1"

    q_vec = embed_query("How does JWT token validation work?")
    assert q_vec.shape == (1, 384)
    assert np.isclose(np.linalg.norm(q_vec[0]), 1.0, atol=1e-4)


def test_ast_chunker_context_headers_tiny_bundles_and_giant_splits():
    # Generate a >155 line function + 2 tiny 2-line helpers
    body_lines = ["    total = 0"]
    for i in range(1, 55):
        body_lines.append(f"    if total >= {i}:")
        body_lines.append(f"        total += {i}")
        body_lines.append("    else:")
        body_lines.append("        total += 1")
    giant_body = "\n".join(body_lines)

    src = (
        "def tiny_a(x: int) -> int:\n"
        "    return x + 1\n\n"
        "def tiny_b(x: int) -> int:\n"
        "    return x * 2\n\n"
        "def giant_processor(items: list[int]) -> int:\n"
        '    """Process items across many conditional stages."""\n'
        f"{giant_body}\n"
        "    return total\n"
    ).encode("utf-8")

    symbols = [
        {
            "id": uuid4(),
            "symbol_type": "function",
            "qualified_name": "app.proc.tiny_a",
            "signature": "def tiny_a(x: int) -> int",
            "docstring": "",
            "start_line": 1,
            "end_line": 2,
        },
        {
            "id": uuid4(),
            "symbol_type": "function",
            "qualified_name": "app.proc.tiny_b",
            "signature": "def tiny_b(x: int) -> int",
            "docstring": "",
            "start_line": 4,
            "end_line": 5,
        },
        {
            "id": uuid4(),
            "symbol_type": "function",
            "qualified_name": "app.proc.giant_processor",
            "signature": "def giant_processor(items: list[int]) -> int",
            "docstring": "Process items across many conditional stages.",
            "start_line": 7,
            "end_line": 7 + len(body_lines) + 2,
        },
    ]

    chunks = build_ast_chunks_for_file(
        repo_id=uuid4(),
        commit_sha="abc1234",
        file_id=uuid4(),
        rel_path="app/proc.py",
        language="python",
        raw_bytes=src,
        symbols=symbols,
        imports_list=["typing.List"],
    )

    # Tiny helpers should be bundled into 1 chunk
    bundle_chunks = [c for c in chunks if "helpers:" in c.header_summary]
    assert len(bundle_chunks) == 1
    assert "tiny_a" in bundle_chunks[0].text and "tiny_b" in bundle_chunks[0].text

    # Giant function should split into >1 sub-chunk, each repeating context header + signature
    giant_chunks = [c for c in chunks if c.qualified_name == "app.proc.giant_processor"]
    assert len(giant_chunks) >= 2
    for gc in giant_chunks:
        assert "File: app/proc.py" in gc.text
        assert "Signature: def giant_processor(items: list[int]) -> int" in gc.text


def test_hybrid_rrf_1hop_graph_and_15_question_recall_at_5(tmp_path, monkeypatch):
    """Benchmark 15 conceptual + exact-symbol queries and verify Recall@5 >= 85% + 1-hop graph."""
    monkeypatch.setenv("FAISS_INDEX_DIR", str(tmp_path / "faiss"))
    from core.config import get_settings

    get_settings.cache_clear()

    repo_files = {
        "app/__init__.py": b"",
        "app/auth/jwt_tokens.py": (
            b"HTTP_401_UNAUTHORIZED = 401\n\n"
            b"def verify_jwt(token: str, ttl_seconds: int = 3600) -> dict:\n"
            b'    """Validate signed token claims and check exp against ttl_seconds."""\n'
            b"    if not token:\n"
            b"        raise ValueError(HTTP_401_UNAUTHORIZED)\n"
            b"    return {'sub': 'user-1', 'exp': ttl_seconds}\n"
        ),
        "app/auth/login_handler.py": (
            b"from .jwt_tokens import verify_jwt\n\n"
            b"def authenticate_user(username: str, password: str, token: str) -> dict:\n"
            b'    """Verify user credentials and validate bearer session."""\n'
            b"    claims = verify_jwt(token)\n"
            b"    return {'user': username, 'claims': claims}\n"
        ),
        "app/users/profile_store.py": (
            b"def fetch_user_profile(user_id: str) -> dict:\n"
            b'    """Retrieve stored account profile and permissions from PostgreSQL."""\n'
            b"    return {'id': user_id, 'role': 'developer'}\n"
        ),
        "app/payments/checkout.py": (
            b"def create_checkout_intent(cart_id: str, idempotency_key: str) -> dict:\n"
            b'    """Prevent duplicate billing charges using idempotency_key lock."""\n'
            b"    return {'cart': cart_id, 'key': idempotency_key}\n"
        ),
        "app/payments/webhooks.py": (
            b"def verify_stripe_signature(payload: bytes, sig_header: str) -> bool:\n"
            b'    """Verify HMAC webhook signature header from payment gateway."""\n'
            b"    return bool(payload and sig_header)\n"
        ),
        "app/cache/redis_layer.py": (
            b"def cache_dependency_subgraph(repo_id: str, commit_sha: str) -> str:\n"
            b'    """Store serialized NetworkX subgraph in Redis keyed by commit SHA."""\n'
            b"    return f'{repo_id}:{commit_sha}'\n"
        ),
        "app/ratelimit/limiter.py": (
            b"def enforce_sliding_window_quota(client_ip: str, max_rpm: int = 60) -> bool:\n"
            b'    """Throttle excessive API requests per client IP address."""\n'
            b"    return bool(client_ip and max_rpm > 0)\n"
        ),
        "app/db/migrations.py": (
            b"def apply_pg_trgm_indexes(schema: str = 'public') -> None:\n"
            b'    """Create GIN trigram indexes for fast SQL identifier lookup."""\n'
            b"    return None\n"
        ),
        "app/sandbox/worktree.py": (
            b"def run_isolated_pytest_sandbox(commit_sha: str) -> dict:\n"
            b'    """Execute tests inside a temporary isolated git worktree without network."""\n'
            b"    return {'commit': commit_sha, 'passed': True}\n"
        ),
        "app/audit/compliance.py": (
            b"def write_immutable_audit_event(actor_id: str, diff_sha256: str) -> str:\n"
            b'    """Append tamper-evident Level 2/3 human approval decision record."""\n'
            b"    return f'{actor_id}:{diff_sha256}'\n"
        ),
        "app/notifications/email_sender.py": (
            b"def dispatch_pr_review_alert(recipient: str, pr_url: str) -> bool:\n"
            b'    """Send Slack or SMTP notification when a human review gate pauses."""\n'
            b"    return bool(recipient and pr_url)\n"
        ),
        "app/github/shallow_clone.py": (
            b"def clone_depth_one_snapshot(repo_url: str, branch: str) -> str:\n"
            b'    """Fetch single-commit shallow git snapshot avoiding REST rate limits."""\n'
            b"    return f'{repo_url}@{branch}'\n"
        ),
        "app/ast/circular_imports.py": (
            b"def detect_tarjan_scc_cycles(edges: list[tuple[str, str]]) -> list:\n"
            b'    """Find strongly connected circular import loops across modules."""\n'
            b"    return []\n"
        ),
        "app/exports/csv_exporter.py": (
            b"def stream_metrics_csv_report(rows: list[dict]) -> str:\n"
            b'    """Format benchmark Recall@5 and latency metrics as downloadable CSV."""\n'
            b"    return 'metric,value\\n'\n"
        ),
    }

    resolver = ModulePathResolver(repo_files.keys())
    file_results = [
        parse_python_file_pass1(uuid4(), p, content, resolver)
        for p, content in repo_files.items()
    ]
    refs = resolve_cross_file_references(file_results, repo_files, resolver)
    graph = build_dependency_graph(file_results, refs)

    repo_id = uuid4()
    commit_sha = "bench001"
    all_chunks = []
    for fr in file_results:
        if not fr.rel_path.endswith("__init__.py"):
            sym_dicts = [
                {
                    "id": uuid4(),
                    "symbol_type": s.symbol_type,
                    "qualified_name": s.qualified_name,
                    "signature": s.signature,
                    "docstring": s.docstring,
                    "start_line": s.start_line,
                    "end_line": s.end_line,
                }
                for s in fr.symbols
            ]
            all_chunks.extend(
                build_ast_chunks_for_file(
                    repo_id=repo_id,
                    commit_sha=commit_sha,
                    file_id=uuid4(),
                    rel_path=fr.rel_path,
                    language="python",
                    raw_bytes=repo_files[fr.rel_path],
                    symbols=sym_dicts,
                )
            )

    embeddings = embed_documents(c.text for c in all_chunks)
    save_faiss_and_chunks(repo_id, commit_sha, all_chunks, embeddings)
    faiss_index, chunk_dicts = load_faiss_and_chunks(repo_id, commit_sha)

    benchmark_15 = [
        ("How is session expiration checked for tokens?", "app/auth/jwt_tokens.py"),
        ("Where is HTTP_401_UNAUTHORIZED used?", "app/auth/jwt_tokens.py"),
        ("Which function authenticates user credentials and bearer session?", "app/auth/login_handler.py"),
        ("Where do we load user profile and roles?", "app/users/profile_store.py"),
        ("How are duplicate billing charges prevented with idempotency_key?", "app/payments/checkout.py"),
        ("verify_stripe_signature HMAC webhook", "app/payments/webhooks.py"),
        ("How are NetworkX subgraphs cached by commit?", "app/cache/redis_layer.py"),
        ("Where is API request rate throttling per IP implemented?", "app/ratelimit/limiter.py"),
        ("apply_pg_trgm_indexes GIN trigram", "app/db/migrations.py"),
        ("How are AI code patches tested safely without network?", "app/sandbox/worktree.py"),
        ("Where are Level 2 and Level 3 human approval logs recorded?", "app/audit/compliance.py"),
        ("dispatch_pr_review_alert notification", "app/notifications/email_sender.py"),
        ("How does repo cloning avoid GitHub API rate limits?", "app/github/shallow_clone.py"),
        ("detect_tarjan_scc_cycles circular imports", "app/ast/circular_imports.py"),
        ("stream_metrics_csv_report downloadable Recall@5", "app/exports/csv_exporter.py"),
    ]

    hits_in_top5 = 0
    for question, expected_file in benchmark_15:
        results = hybrid_search_in_memory(question, chunk_dicts, faiss_index, graph=graph, top_k=5)
        if any(r.rel_path == expected_file for r in results):
            hits_in_top5 += 1

    recall_at_5 = hits_in_top5 / len(benchmark_15)
    print(f"Benchmark Recall@5: {recall_at_5:.2%} ({hits_in_top5}/{len(benchmark_15)})")
    assert recall_at_5 >= 0.85, f"Recall@5 was {recall_at_5:.2%}, expected >= 85%"

    # Verify 1-hop NetworkX caller expansion attaches authenticate_user as caller of verify_jwt
    jwt_hits = hybrid_search_in_memory("verify_jwt", chunk_dicts, faiss_index, graph=graph, top_k=3)
    assert jwt_hits[0].rel_path == "app/auth/jwt_tokens.py"
    assert any(
        nb.relation == "caller" and nb.qualified_name == "app.auth.login_handler.authenticate_user"
        for nb in jwt_hits[0].graph_neighbors
    )
    get_settings.cache_clear()
