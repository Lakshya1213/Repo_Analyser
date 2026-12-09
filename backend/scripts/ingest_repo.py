"""CLI runner to ingest a GitHub repository through Phase 1 and print summary stats."""

import argparse
from collections import Counter
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402
from ingestion.pipeline import ingest_repository  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a GitHub repository (Phase 1).")
    parser.add_argument("github_url", help="GitHub repository URL (e.g. https://github.com/encode/starlette)")
    args = parser.parse_args()

    try:
        result = ingest_repository(args.github_url)
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT language
                    FROM source_files
                    WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE;
                    """,
                    (result.repo_id, result.commit_sha),
                )
                lang_counts = Counter(row["language"] for row in cur.fetchall())

        print(f"Repository URL : {result.canonical_url}")
        print(f"Repo ID        : {result.repo_id}")
        print(f"Job ID         : {result.job_id}")
        print(f"Default Branch : {result.default_branch}")
        print(f"HEAD Commit    : {result.commit_sha}")
        print(f"Previous Commit: {result.previous_commit_sha or 'None'}")
        print(f"Workspace Path : {result.workspace_path}")
        print(f"Files Indexed  : {result.files_total}")
        print(f"Filter Stats   : {result.filter_stats}")
        print(
            "Commit Diff    : "
            f"added={len(result.diff.added)}, "
            f"modified={len(result.diff.modified)}, "
            f"deleted={len(result.diff.deleted)}, "
            f"unchanged={len(result.diff.unchanged)}"
        )
        print(f"Languages      : {dict(lang_counts)}")
    finally:
        close_pg_pool()


if __name__ == "__main__":
    main()
