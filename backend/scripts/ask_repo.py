"""CLI runner for Phase 4 Level 1 LangGraph Investigation Agent."""

import argparse
from pathlib import Path
import sys
from uuid import UUID

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent.graph import run_level1_investigation  # noqa: E402
from core.mongo import close_mongo_client  # noqa: E402
from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402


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
    parser = argparse.ArgumentParser(description="Ask a Level 1 question about an indexed repo.")
    parser.add_argument("repo", help="Repo UUID or owner/name")
    parser.add_argument("query", help="Question to investigate")
    args = parser.parse_args()

    try:
        repo_id = _resolve_repo_id(args.repo)
        res = run_level1_investigation(repo_id=repo_id, query=args.query)
        print(f"Thread ID : {res.thread_id}")
        print(f"Intent    : {res.intent}")
        print(f"Permission: {res.permission_level}")
        print(f"Tokens    : {res.tokens_used} | Latency: {res.latency_ms} ms")
        print("\nTool Steps:")
        for st in res.steps:
            print(f"  - [{st.tool}] {st.input_summary} -> {st.summary} ({st.latency_ms}ms)")
        print("\nAnswer:\n" + res.answer)
        print("\nVerified Citations:")
        for cit in res.citations:
            print(f"  - {cit.file_path}:{cit.start_line}-{cit.end_line}")
    finally:
        close_pg_pool()
        close_mongo_client()


if __name__ == "__main__":
    main()
