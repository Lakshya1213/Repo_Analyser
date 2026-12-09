"""Phase 2 unit tests: Tree-sitter 2-pass AST parsing, relative imports, dynamic dispatch, and NetworkX algorithms."""

from uuid import uuid4

from parser_graph.ast_pass1 import parse_python_file_pass1
from parser_graph.ast_pass2 import resolve_cross_file_references
from parser_graph.graph_engine import (
    build_dependency_graph,
    deserialize_graph,
    detect_cycles,
    forward_bfs,
    rank_hubs,
    reverse_bfs,
    serialize_graph,
    shortest_call_path,
)
from parser_graph.module_resolver import ModulePathResolver


def test_pass1_handles_syntax_errors_and_extracts_exact_spans():
    files = {"app/auth/jwt.py": b'''"""JWT module doc."""
from datetime import datetime

def generate_token(user_id: str, expires_in: int = 3600) -> str:
    """Create signed token."""
    return f"{user_id}:{expires_in}"

class TokenService:
    def verify(self, token: str) -> bool:
        return bool(token)

def broken_wip(x:
    # Intentional syntax error in WIP code
    return x
'''}
    resolver = ModulePathResolver(files.keys())
    parsed = parse_python_file_pass1(uuid4(), "app/auth/jwt.py", files["app/auth/jwt.py"], resolver)

    qnames = {s.qualified_name: s for s in parsed.symbols}
    assert "app.auth.jwt" in qnames
    assert "app.auth.jwt.generate_token" in qnames
    assert "app.auth.jwt.TokenService" in qnames
    assert "app.auth.jwt.TokenService.verify" in qnames

    gen = qnames["app.auth.jwt.generate_token"]
    assert gen.symbol_type == "function"
    assert gen.start_line == 4
    assert gen.end_line == 6
    assert gen.docstring == "Create signed token."
    assert "expires_in: int = 3600" in gen.signature


def test_pass2_relative_imports_reexports_dynamic_dispatch_and_networkx_algorithms():
    raw_files = {
        "pkg/__init__.py": b"from .core.security import hash_pw\n",
        "pkg/core/__init__.py": b"",
        "pkg/core/security.py": (
            b"def hash_pw(raw: str) -> str:\n"
            b"    return raw + '!'\n\n"
            b"class Mailer:\n"
            b"    def send_welcome_email(self, addr: str) -> None:\n"
            b"        pass\n"
        ),
        "pkg/auth/__init__.py": b"",
        "pkg/auth/login.py": (
            b"from ..core.security import hash_pw\n"
            b"from ..users import service as user_svc\n\n"
            b"def login_user(email: str, pw: str, mailer) -> str:\n"
            b"    hashed = hash_pw(pw)\n"
            b"    mailer.send_welcome_email(email)\n"
            b"    return user_svc.get_user(email) or hashed\n"
        ),
        "pkg/users/__init__.py": b"",
        "pkg/users/service.py": (
            b"from ..auth import login\n\n"
            b"def get_user(email: str) -> str:\n"
            b"    return email\n"
        ),
    }

    resolver = ModulePathResolver(raw_files.keys())
    file_results = [
        parse_python_file_pass1(uuid4(), path, content, resolver)
        for path, content in raw_files.items()
    ]
    refs = resolve_cross_file_references(file_results, raw_files, resolver)

    # Verify relative import `from ..core.security import hash_pw` resolved to internal CALLS edge
    call_edges = [r for r in refs if r.edge_type == "CALLS"]
    assert any(
        r.source_qualified_name == "pkg.auth.login.login_user"
        and r.target_qualified_name == "pkg.core.security.hash_pw"
        and r.confidence == "high"
        for r in call_edges
    )

    # Verify dynamic dispatch fallback `mailer.send_welcome_email(...)` tagged confidence='low'
    assert any(
        r.source_qualified_name == "pkg.auth.login.login_user"
        and r.target_qualified_name == "pkg.core.security.Mailer.send_welcome_email"
        and r.confidence == "low"
        for r in call_edges
    )

    # Build NetworkX graph & verify serialization round-trip
    graph = build_dependency_graph(file_results, refs)
    restored = deserialize_graph(serialize_graph(graph))

    # Reverse BFS on hash_pw finds login_user at hop 1
    upstream = reverse_bfs(restored, "pkg.core.security.hash_pw", depth=2)
    assert any(h["qualified_name"] == "pkg.auth.login.login_user" and h["hop_depth"] == 1 for h in upstream)

    # Forward BFS from login_user reaches hash_pw
    downstream = forward_bfs(restored, "pkg.auth.login.login_user", depth=2)
    assert any(h["qualified_name"] == "pkg.core.security.hash_pw" for h in downstream)

    # Shortest Call Path
    path = shortest_call_path(restored, "pkg.auth.login.login_user", "pkg.core.security.hash_pw")
    assert path == ["pkg.auth.login.login_user", "pkg.core.security.hash_pw"]

    # Tarjan SCC circular import detection between pkg.auth.login <-> pkg.users.service
    cycles = detect_cycles(restored)
    assert any("pkg.auth.login" in cyc and "pkg.users.service" in cyc for cyc in cycles)

    # PageRank / Hubs
    hubs = rank_hubs(restored, top_k=5)
    assert hubs[0]["qualified_name"] == "pkg.core.security.hash_pw"
    assert hubs[0]["in_degree"] >= 1
