"""Supabase PostgreSQL persistence for repositories, indexing_jobs, and source_files."""

from typing import Optional
from uuid import UUID

from core.postgres import get_pg_connection
from ingestion.models import FilteredFile

VALID_JOB_STAGES = {
    "pending",
    "cloning",
    "filtering",
    "parsing",
    "graph_building",
    "embedding",
    "ready",
    "failed",
}


def upsert_repository(
    github_url: str,
    owner: str,
    name: str,
    default_branch: str,
    owner_user_id: Optional[str] = None,
) -> tuple[UUID, Optional[str]]:
    """Insert or update a repository row and return `(repo_id, previous_head_commit_sha)`."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, head_commit_sha
                FROM repositories
                WHERE owner = %s AND name = %s;
                """,
                (owner, name),
            )
            existing = cur.fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE repositories
                    SET github_url = %s,
                        default_branch = %s,
                        updated_at = NOW()
                    WHERE id = %s;
                    """,
                    (github_url, default_branch, existing["id"]),
                )
                conn.commit()
                return existing["id"], existing["head_commit_sha"]

            cur.execute(
                """
                INSERT INTO repositories (github_url, owner, name, default_branch, status, owner_user_id)
                VALUES (%s, %s, %s, %s, 'indexing', %s)
                RETURNING id;
                """,
                (github_url, owner, name, default_branch, owner_user_id),
            )
            row = cur.fetchone()
        conn.commit()
    return row["id"], None


def update_repository_head(repo_id: UUID, commit_sha: str, status: str) -> None:
    """Update latest indexed commit SHA and repository status."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE repositories
                SET head_commit_sha = %s,
                    status = %s,
                    updated_at = NOW()
                WHERE id = %s;
                """,
                (commit_sha, status, repo_id),
            )
        conn.commit()


def create_indexing_job(repo_id: UUID, stage: str = "pending") -> UUID:
    """Create a new indexing_jobs tracking record."""
    if stage not in VALID_JOB_STAGES:
        raise ValueError(f"Invalid indexing stage: {stage}")
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO indexing_jobs (repo_id, stage, progress_pct)
                VALUES (%s, %s, 0.00)
                RETURNING id;
                """,
                (repo_id, stage),
            )
            row = cur.fetchone()
        conn.commit()
    return row["id"]


def update_indexing_job(
    job_id: UUID,
    stage: str,
    progress_pct: float,
    commit_sha: Optional[str] = None,
    files_total: Optional[int] = None,
    files_done: Optional[int] = None,
    error_message: Optional[str] = None,
    mark_finished: bool = False,
) -> None:
    """Update an indexing job's stage and progress metrics."""
    if stage not in VALID_JOB_STAGES:
        raise ValueError(f"Invalid indexing stage: {stage}")
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE indexing_jobs
                SET stage = %s,
                    progress_pct = %s,
                    commit_sha = COALESCE(%s, commit_sha),
                    files_total = COALESCE(%s, files_total),
                    files_done = COALESCE(%s, files_done),
                    error_message = COALESCE(%s, error_message),
                    finished_at = CASE WHEN %s THEN NOW() ELSE finished_at END
                WHERE id = %s;
                """,
                (
                    stage,
                    progress_pct,
                    commit_sha,
                    files_total,
                    files_done,
                    error_message,
                    mark_finished,
                    job_id,
                ),
            )
        conn.commit()


def get_commit_file_hashes(repo_id: UUID, commit_sha: Optional[str]) -> dict[str, str]:
    """Fetch `{rel_path: sha256_hash}` for a given repository commit."""
    if not commit_sha:
        return {}
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT rel_path, sha256_hash
                FROM source_files
                WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE;
                """,
                (repo_id, commit_sha),
            )
            rows = cur.fetchall()
    return {row["rel_path"]: row["sha256_hash"] for row in rows}


def bulk_upsert_source_files(
    repo_id: UUID,
    commit_sha: str,
    files: list[FilteredFile],
) -> int:
    """Persist filtered source file inventory for a commit idempotently."""
    if not files:
        return 0

    rows = [
        (
            repo_id,
            commit_sha,
            f.rel_path,
            f.language,
            f.sha256_hash,
            f.line_count,
            f.byte_size,
            f.is_ignored,
        )
        for f in files
    ]
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO source_files (
                    repo_id, commit_sha, rel_path, language,
                    sha256_hash, line_count, byte_size, is_ignored
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (repo_id, commit_sha, rel_path)
                DO UPDATE SET
                    language = EXCLUDED.language,
                    sha256_hash = EXCLUDED.sha256_hash,
                    line_count = EXCLUDED.line_count,
                    byte_size = EXCLUDED.byte_size,
                    is_ignored = EXCLUDED.is_ignored;
                """,
                rows,
            )
        conn.commit()
    return len(rows)
