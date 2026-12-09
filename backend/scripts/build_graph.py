"""CLI runner to parse AST symbols and build NetworkX dependency graph for an indexed repo."""

import argparse
from pathlib import Path
import sys
from uuid import UUID

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.mongo import close_mongo_client  # noqa: E402
from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402
from parser_graph.graph_engine import (  # noqa: E402
    detect_cycles,
    forward_bfs,
    rank_hubs,
    reverse_bfs,
    shortest_call_path,
)
from parser_graph.pipeline import parse_and_build_graph  # noqa: E402
from parser_graph.store import load_graph_snapshot_from_mongo  # noqa: E402


def _resolve_repo_id(target: str) -> UUID:
    try:
        return UUID(target)
    except ValueError:
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id FROM repositories
                    WHERE github_url = %s OR (owner || '/' || name) = %s
                    LIMIT 1;
                    """,
                    (target, target),
                )
                row = cur.fetchone()
        if not row:
            raise SystemExit(f"Repository '{target}' not found in Supabase.")
        return row["id"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 2 AST + NetworkX graph builder.")
    parser.add_argument("repo", help="Repo UUID or owner/name (e.g. encode/starlette)")
    parser.add_argument("--impact", help="Optional qualified symbol name for Reverse BFS impact")
    parser.add_argument("--trace", help="Optional qualified symbol name for Forward BFS trace")
    parser.add_argument("--path", nargs=2, metavar=("SRC", "DST"), help="Shortest call path")
    args = parser.parse_args()

    try:
        repo_id = _resolve_repo_id(args.repo)
        res = parse_and_build_graph(repo_id)
        print(f"Repo ID        : {res.repo_id}")
        print(f"Commit SHA     : {res.commit_sha}")
        print(f"Python Files   : {res.files_parsed}")
        print(f"Symbols Saved  : {res.symbols_count}")
        print(
            f"Edges Saved    : {res.edges_count} "
            f"(internal={res.internal_edges_count}, external={res.external_edges_count})"
        )
        print(f"Import Cycles  : {res.cycles_count}")

        graph = load_graph_snapshot_from_mongo(res.repo_id, res.commit_sha)
        if graph:
            print("\nTop Architectural Hubs:")
            for hub in rank_hubs(graph, top_k=5):
                print(
                    f"  - {hub['qualified_name']} ({hub['symbol_type']}) "
                    f"in_degree={hub['in_degree']} pagerank={hub['pagerank']}"
                )

            cycles = detect_cycles(graph)
            if cycles:
                print("\nCircular Import Cycles:")
                for cyc in cycles[:5]:
                    print(f"  - {' <-> '.join(cyc)}")

            if args.impact:
                print(f"\nReverse BFS Impact for {args.impact}:")
                for hit in reverse_bfs(graph, args.impact, depth=2):
                    print(f"  - hop {hit['hop_depth']}: {hit['qualified_name']} ({hit['edge_type']})")

            if args.trace:
                print(f"\nForward BFS Trace for {args.trace}:")
                for hit in forward_bfs(graph, args.trace, depth=2):
                    print(f"  - hop {hit['hop_depth']}: {hit['qualified_name']} ({hit['edge_type']})")

            if args.path:
                print(f"\nShortest Call Path {args.path[0]} -> {args.path[1]}:")
                print("  ->", " -> ".join(shortest_call_path(graph, args.path[0], args.path[1])))
    finally:
        close_pg_pool()
        close_mongo_client()


if __name__ == "__main__":
    main()
