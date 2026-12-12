"""CLI runner for Phase 6 Quantitative Evaluation Benchmarks."""

import argparse
from pathlib import Path
import sys
from uuid import UUID

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.mongo import close_mongo_client  # noqa: E402
from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402
from evals.suite import load_latest_eval_report, run_repository_eval  # noqa: E402


def _resolve_repo_id(repo_ref: str | None) -> UUID | None:
    if not repo_ref:
        return None
    try:
        return UUID(repo_ref)
    except ValueError:
        pass
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM repositories WHERE LOWER(owner || '/' || name) = LOWER(%s);",
                (repo_ref.strip(),),
            )
            row = cur.fetchone()
    if not row:
        raise ValueError(f"Repository '{repo_ref}' not found in Supabase.")
    return UUID(str(row["id"]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RepoMind Phase 6 quantitative benchmarks.")
    parser.add_argument("repo", nargs="?", default=None, help="Optional owner/name or repo UUID")
    args = parser.parse_args()

    try:
        repo_id = _resolve_repo_id(args.repo)
        report = run_repository_eval(repo_id=repo_id)
        m = report["metrics"]
        print(f"=== RepoMind Phase 6 Evaluation Report ({report['repository']} @ {report['commitSha'][:7]}) ===")
        print(f"Retrieval Recall@5  : {m['retrievalRecallAt5'] * 100:.1f}% ({m['retrievalCasesCount']} queries)")
        print(f"Retrieval Recall@10 : {m['retrievalRecallAt10'] * 100:.1f}%")
        print(f"Impact F1 (1-hop)   : {m['impactPredictionF1']:.4f} (P={m['impactPrecision']:.2f}, R={m['impactRecall']:.2f})")
        print(f"Citation Validity   : {m['citationValidityRate'] * 100:.1f}% (stripped {m['strippedHallucinatedCitations']} bad refs)")
        print(f"Agent Efficiency    : samples={m['efficiency']['samples']}, p50={m['efficiency']['p50LatencyMs']}ms, p95={m['efficiency']['p95LatencyMs']}ms")
        print(f"Report saved to     : backend/data/evals/latest_report.json")
    finally:
        close_pg_pool()
        close_mongo_client()


if __name__ == "__main__":
    main()
