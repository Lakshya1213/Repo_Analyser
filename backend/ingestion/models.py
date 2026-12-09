"""Domain models and exceptions for Phase 1 GitHub ingestion."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from uuid import UUID


class IngestionError(Exception):
    """Base error for Phase 1 ingestion failures."""


class InvalidGitHubUrlError(IngestionError):
    """Raised when a supplied GitHub repository URL is malformed."""


class RepoGuardrailError(IngestionError):
    """Raised when a repository exceeds MVP size or file-count limits."""


class GitCloneError(IngestionError):
    """Raised when shallow git cloning or HEAD SHA resolution fails."""


@dataclass(frozen=True)
class ParsedGitHubUrl:
    """Normalized GitHub owner/repo identity."""

    owner: str
    name: str
    canonical_url: str


@dataclass(frozen=True)
class RepoPreflightMetadata:
    """Metadata retrieved from GitHub REST API before cloning."""

    owner: str
    name: str
    canonical_url: str
    default_branch: str
    size_kb: int
    is_private: bool


@dataclass(frozen=True)
class FilteredFile:
    """Surviving source file metadata after ignore/binary/size filtering."""

    rel_path: str
    language: str
    sha256_hash: str
    line_count: int
    byte_size: int
    is_ignored: bool = False


@dataclass(frozen=True)
class FilterStats:
    """Counters summarizing files kept and skipped during filtering."""

    total_seen: int = 0
    kept: int = 0
    skipped_ignored: int = 0
    skipped_binary: int = 0
    skipped_oversized: int = 0
    skipped_symlink_escape: int = 0


@dataclass(frozen=True)
class DiffResult:
    """Incremental commit comparison result against previous indexed commit."""

    added: list[FilteredFile] = field(default_factory=list)
    modified: list[FilteredFile] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    unchanged: list[FilteredFile] = field(default_factory=list)

    @property
    def needs_reparse_count(self) -> int:
        return len(self.added) + len(self.modified)


@dataclass(frozen=True)
class IngestionResult:
    """End-to-end result of Phase 1 repository ingestion."""

    repo_id: UUID
    job_id: UUID
    canonical_url: str
    default_branch: str
    commit_sha: str
    workspace_path: Path
    files_total: int
    filter_stats: FilterStats
    diff: DiffResult
    previous_commit_sha: Optional[str] = None
