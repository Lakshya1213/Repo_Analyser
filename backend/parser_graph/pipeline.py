"""End-to-end Phase 2 orchestrator: multi-language Tree-sitter 2-pass AST + NetworkX graph."""

from typing import Optional
from uuid import UUID

from core.config import get_settings
from core.postgres import get_pg_connection
from ingestion.repository_store import update_indexing_job
from parser_graph.ast_pass1 import parse_python_file_pass1
from parser_graph.ast_pass2 import resolve_cross_file_references
from parser_graph.graph_engine import build_dependency_graph, detect_cycles, rank_hubs
from parser_graph.js_resolver import JsModulePathResolver
from parser_graph.js_ts_parser import parse_js_ts_file_pass1, resolve_js_ts_references
from parser_graph.models import FileParseResult, GraphBuildResult, ParsedReference, ParsedSymbol
from parser_graph.module_resolver import ModulePathResolver
from parser_graph.store import (
    replace_repo_symbols_and_edges,
    save_ast_documents_to_mongo,
    save_graph_snapshot_to_mongo,
)

SUPPORTED_AST_LANGUAGES = ("python", "javascript", "typescript")


def parse_and_build_graph(
    repo_id: UUID,
    commit_sha: Optional[str] = None,
    job_id: Optional[UUID] = None,
) -> GraphBuildResult:
    """Run Tree-sitter Pass 1 + Pass 2 (Python, JS, TS/TSX) and persist NetworkX graph."""
    settings = get_settings()

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            if not commit_sha:
                cur.execute(
                    "SELECT head_commit_sha FROM repositories WHERE id = %s;",
                    (repo_id,),
                )
                repo_row = cur.fetchone()
                if not repo_row or not repo_row["head_commit_sha"]:
                    raise ValueError(f"Repository {repo_id} has no indexed commit SHA.")
                commit_sha = repo_row["head_commit_sha"]

            cur.execute(
                """
                SELECT id, rel_path, language
                FROM source_files
                WHERE repo_id = %s
                  AND commit_sha = %s
                  AND language = ANY(%s)
                  AND is_ignored = FALSE
                ORDER BY rel_path ASC;
                """,
                (repo_id, commit_sha, list(SUPPORTED_AST_LANGUAGES)),
            )
            source_rows = cur.fetchall()

    if job_id:
        update_indexing_job(
            job_id,
            stage="parsing",
            progress_pct=72.0,
            commit_sha=commit_sha,
        )

    snapshot_root = (settings.resolved_workspace_dir() / str(repo_id) / commit_sha).resolve()

    py_rows = [r for r in source_rows if r["language"] == "python"]
    js_ts_rows = [r for r in source_rows if r["language"] in {"javascript", "typescript"}]

    all_file_results: list[FileParseResult] = []
    all_symbols: list[ParsedSymbol] = []
    all_references: list[ParsedReference] = []

    # 1. Python 2-Pass AST
    if py_rows:
        py_resolver = ModulePathResolver([r["rel_path"] for r in py_rows])
        py_results: list[FileParseResult] = []
        py_bytes: dict[str, bytes] = {}

        for row in py_rows:
            rel_path = row["rel_path"]
            fpath = (snapshot_root / rel_path).resolve()
            if not fpath.is_relative_to(snapshot_root) or not fpath.is_file():
                continue
            raw = fpath.read_bytes()
            py_bytes[rel_path] = raw
            parsed = parse_python_file_pass1(
                file_id=row["id"],
                rel_path=rel_path,
                source_bytes=raw,
                resolver=py_resolver,
            )
            py_results.append(parsed)
            all_symbols.extend(parsed.symbols)

        all_file_results.extend(py_results)
        all_references.extend(resolve_cross_file_references(py_results, py_bytes, py_resolver))

    # 2. JavaScript / TypeScript / JSX / TSX 2-Pass AST
    if js_ts_rows:
        tsconfig_path = snapshot_root / "tsconfig.json"
        tsconfig_bytes = tsconfig_path.read_bytes() if tsconfig_path.is_file() else None
        js_resolver = JsModulePathResolver(
            [r["rel_path"] for r in js_ts_rows],
            tsconfig_bytes=tsconfig_bytes,
        )
        js_results: list[FileParseResult] = []
        js_bytes: dict[str, bytes] = {}

        for row in js_ts_rows:
            rel_path = row["rel_path"]
            fpath = (snapshot_root / rel_path).resolve()
            if not fpath.is_relative_to(snapshot_root) or not fpath.is_file():
                continue
            raw = fpath.read_bytes()
            js_bytes[rel_path] = raw
            parsed = parse_js_ts_file_pass1(
                file_id=row["id"],
                rel_path=rel_path,
                source_bytes=raw,
                resolver=js_resolver,
            )
            js_results.append(parsed)
            all_symbols.extend(parsed.symbols)

        all_file_results.extend(js_results)
        all_references.extend(resolve_js_ts_references(js_results, js_bytes))

    if job_id:
        update_indexing_job(
            job_id,
            stage="graph_building",
            progress_pct=88.0,
            commit_sha=commit_sha,
        )

    graph = build_dependency_graph(all_file_results, all_references)
    cycles = detect_cycles(graph)
    hubs = rank_hubs(graph, top_k=15)

    symbols_count, edges_count = replace_repo_symbols_and_edges(
        repo_id=repo_id,
        symbols=all_symbols,
        references=all_references,
    )
    try:
        save_ast_documents_to_mongo(
            repo_id=repo_id, commit_sha=commit_sha, file_results=all_file_results
        )
        save_graph_snapshot_to_mongo(
            repo_id=repo_id,
            commit_sha=commit_sha,
            graph=graph,
            cycles=cycles,
            hubs=hubs,
        )
    except Exception:
        # Supabase remains system of record if MongoDB Atlas IP whitelist needs refreshing
        pass

    internal_edges = sum(1 for r in all_references if r.target_qualified_name is not None)
    external_edges = sum(1 for r in all_references if r.target_qualified_name is None)

    return GraphBuildResult(
        repo_id=repo_id,
        commit_sha=commit_sha,
        files_parsed=len(all_file_results),
        symbols_count=symbols_count,
        edges_count=edges_count,
        internal_edges_count=internal_edges,
        external_edges_count=external_edges,
        cycles_count=len(cycles),
    )
