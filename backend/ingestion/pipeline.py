"""End-to-end Phase 1 GitHub ingestion orchestrator (supports sync CLI and async background jobs)."""

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from core.config import get_settings
from ingestion.cloner import shallow_clone_repo
from ingestion.filter_engine import filter_and_hash_repository
from ingestion.github_client import fetch_repo_metadata, parse_github_url
from ingestion.hasher import compute_commit_diff
from ingestion.models import IngestionResult
from ingestion.repository_store import (
    bulk_upsert_source_files,
    create_indexing_job,
    get_commit_file_hashes,
    update_indexing_job,
    update_repository_head,
    upsert_repository,
)
from parser_graph.pipeline import SUPPORTED_AST_LANGUAGES, parse_and_build_graph
from retrieval.pipeline import build_retrieval_index


@dataclass(frozen=True)
class PreparedIngestion:
    """Pre-flight validated repository and created job ready for execution."""

    repo_id: UUID
    job_id: UUID
    owner: str
    name: str
    canonical_url: str
    default_branch: str
    previous_commit_sha: Optional[str]


def prepare_ingestion_job(
    github_url: str,
    owner_user_id: Optional[str] = None,
    github_token_override: Optional[str] = None,
    branch_override: Optional[str] = None,
) -> PreparedIngestion:
    """Validate URL, run GitHub metadata pre-flight, upsert repo, and create pending job."""
    settings = get_settings()
    token = github_token_override or (
        settings.github_token.get_secret_value() if settings.github_token else None
    )

    parsed = parse_github_url(github_url)
    metadata = fetch_repo_metadata(parsed, github_token=token)
    target_branch = (branch_override or "").strip() or metadata.default_branch

    repo_id, previous_commit_sha = upsert_repository(
        github_url=metadata.canonical_url,
        owner=metadata.owner,
        name=metadata.name,
        default_branch=target_branch,
        owner_user_id=owner_user_id,
    )
    job_id = create_indexing_job(repo_id=repo_id, stage="pending")
    return PreparedIngestion(
        repo_id=repo_id,
        job_id=job_id,
        owner=metadata.owner,
        name=metadata.name,
        canonical_url=metadata.canonical_url,
        default_branch=target_branch,
        previous_commit_sha=previous_commit_sha,
    )


def execute_ingestion_job(
    prepared: PreparedIngestion,
    github_token_override: Optional[str] = None,
) -> IngestionResult:
    """Run shallow clone, ignore/safety filtering, hash-diffing, and Supabase persistence."""
    settings = get_settings()
    token = github_token_override or (
        settings.github_token.get_secret_value() if settings.github_token else None
    )

    try:
        update_indexing_job(prepared.job_id, stage="cloning", progress_pct=25.0)
        commit_sha, snapshot_path = shallow_clone_repo(
            clone_url=f"{prepared.canonical_url}.git",
            storage_root=settings.resolved_workspace_dir(),
            repo_id=prepared.repo_id,
            branch=prepared.default_branch,
            github_token=token,
        )

        update_indexing_job(
            prepared.job_id,
            stage="filtering",
            progress_pct=60.0,
            commit_sha=commit_sha,
        )
        filtered_files, filter_stats = filter_and_hash_repository(snapshot_path)

        previous_hashes = get_commit_file_hashes(
            prepared.repo_id, prepared.previous_commit_sha
        )
        diff = compute_commit_diff(previous_hashes, filtered_files)

        bulk_upsert_source_files(prepared.repo_id, commit_sha, filtered_files)
        update_repository_head(prepared.repo_id, commit_sha=commit_sha, status="indexed")

        if any(f.language in SUPPORTED_AST_LANGUAGES for f in filtered_files):
            parse_and_build_graph(
                repo_id=prepared.repo_id,
                commit_sha=commit_sha,
                job_id=prepared.job_id,
            )

        if filtered_files:
            build_retrieval_index(
                repo_id=prepared.repo_id,
                commit_sha=commit_sha,
                job_id=prepared.job_id,
            )

        update_indexing_job(
            prepared.job_id,
            stage="ready",
            progress_pct=100.0,
            commit_sha=commit_sha,
            files_total=len(filtered_files),
            files_done=len(filtered_files),
            mark_finished=True,
        )

        return IngestionResult(
            repo_id=prepared.repo_id,
            job_id=prepared.job_id,
            canonical_url=prepared.canonical_url,
            default_branch=prepared.default_branch,
            commit_sha=commit_sha,
            workspace_path=snapshot_path,
            files_total=len(filtered_files),
            filter_stats=filter_stats,
            diff=diff,
            previous_commit_sha=prepared.previous_commit_sha,
        )
    except Exception as exc:
        update_indexing_job(
            prepared.job_id,
            stage="failed",
            progress_pct=0.0,
            error_message=str(exc)[:2000],
            mark_finished=True,
        )
        raise


def ingest_repository(
    github_url: str,
    owner_user_id: Optional[str] = None,
    github_token_override: Optional[str] = None,
    branch_override: Optional[str] = None,
) -> IngestionResult:
    """Execute full Phase 1 ingestion synchronously."""
    prepared = prepare_ingestion_job(
        github_url=github_url,
        owner_user_id=owner_user_id,
        github_token_override=github_token_override,
        branch_override=branch_override,
    )
    return execute_ingestion_job(
        prepared, github_token_override=github_token_override
    )
