"""Incremental SHA-256 commit diffing engine."""

from ingestion.models import DiffResult, FilteredFile


def compute_commit_diff(
    previous_hashes: dict[str, str],
    current_files: list[FilteredFile],
) -> DiffResult:
    """Partition current files into Added, Modified, Deleted, and Unchanged sets."""
    added: list[FilteredFile] = []
    modified: list[FilteredFile] = []
    unchanged: list[FilteredFile] = []
    current_paths: set[str] = set()

    for file_item in current_files:
        current_paths.add(file_item.rel_path)
        prev_hash = previous_hashes.get(file_item.rel_path)
        if prev_hash is None:
            added.append(file_item)
        elif prev_hash != file_item.sha256_hash:
            modified.append(file_item)
        else:
            unchanged.append(file_item)

    deleted = sorted(path for path in previous_hashes if path not in current_paths)
    return DiffResult(
        added=added,
        modified=modified,
        deleted=deleted,
        unchanged=unchanged,
    )
