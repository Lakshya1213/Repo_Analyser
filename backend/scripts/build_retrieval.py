"""CLI runner to build Phase 3 FAISS+BM25 retrieval indexes and run hybrid search queries."""

import argparse
from pathlib import Path
import sys
from uuid import UUID

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.mongo import close_mongo_client  # noqa: E402
from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402
from retrieval.hybrid_search import hybrid_search_repository  # noqa: E402
from retrieval.pipeline import build_retrieval_index  # noqa: E402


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
    parser = argparse.ArgumentParser(description="Build & query Phase 3 Hybrid RAG index.")
    parser.add_argument("repo", help="Repo UUID or owner/name (e.g. encode/starlette)")
    parser.add_argument("--query", help="Optional hybrid search query to run after indexing")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    try:
        repo_id = _resolve_repo_id(args.repo)
        res = build_retrieval_index(repo_id)
        print(f"Repo ID     : {res.repo_id}")
        print(f"Commit SHA  : {res.commit_sha}")
        print(f"Chunks Built: {res.chunks_count}")
        print(f"FAISS Vecs  : {res.vectors_count}")
        print(f"Index Dir   : {res.index_dir}")

        if args.query:
            search_res = hybrid_search_repository(repo_id, args.query, top_k=args.top_k)
            print(f"\nTop {len(search_res.hits)} Hybrid Hits for: {args.query!r}")
            for idx, hit in enumerate(search_res.hits, start=1):
                print(
                    f"  {idx}. {hit.rel_path}:{hit.start_line}-{hit.end_line} "
                    f"({hit.qualified_name}) score={hit.score} via={hit.sources}"
                )
                for nb in hit.graph_neighbors[:3]:
                    print(f"       -> 1-hop {nb.relation}: {nb.qualified_name} ({nb.file_path})")
    finally:
        close_pg_pool()
        close_mongo_client()


if __name__ == "__main__":
    main()
