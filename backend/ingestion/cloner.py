"""Isolated shallow git clone workspace manager keyed by repo_id/commit_sha."""

import base64
import os
import shutil
import stat
import subprocess
import uuid
from pathlib import Path
from typing import Optional
from uuid import UUID

from ingestion.models import GitCloneError


def _handle_remove_readonly(func, path, exc_info):
    """Ensure read-only .git pack files on Windows can be deleted cleanly."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _safe_rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onerror=_handle_remove_readonly)


def _run_git(args: list[str], cwd: Optional[Path] = None, timeout: int = 180) -> str:
    """Execute git subprocess and return stdout, scrubbing credentials on error."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitCloneError(f"Git command timed out after {timeout}s.") from exc
    except OSError as exc:
        raise GitCloneError(f"Failed to execute git CLI: {exc}") from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        # Never leak extraheader tokens if git echoes config
        if "AUTHORIZATION:" in stderr:
            stderr = "Git authentication or clone command failed."
        raise GitCloneError(f"Git command failed (exit {proc.returncode}): {stderr}")

    return (proc.stdout or "").strip()


def shallow_clone_repo(
    clone_url: str,
    storage_root: Path,
    repo_id: UUID,
    branch: Optional[str] = None,
    github_token: Optional[str] = None,
) -> tuple[str, Path]:
    """Perform a depth-1 shallow clone into `<storage_root>/<repo_id>/<commit_sha>`.

    Returns `(head_commit_sha, snapshot_path)`.
    """
    repo_dir = storage_root / str(repo_id)
    repo_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = repo_dir / f"_staging_{uuid.uuid4().hex[:10]}"

    git_args: list[str] = []
    if github_token:
        raw_creds = f"x-access-token:{github_token}".encode("utf-8")
        b64_creds = base64.b64encode(raw_creds).decode("ascii")
        git_args.extend(
            ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {b64_creds}"]
        )

    git_args.extend(["clone", "--depth", "1", "--no-tags"])
    if branch:
        git_args.extend(["--branch", branch])
    git_args.extend([clone_url, str(staging_dir)])

    try:
        _run_git(git_args)
        commit_sha = _run_git(["rev-parse", "HEAD"], cwd=staging_dir)
        if not commit_sha:
            raise GitCloneError("Resolved empty HEAD commit SHA after cloning.")

        final_dir = repo_dir / commit_sha
        if final_dir.exists():
            _safe_rmtree(staging_dir)
        else:
            shutil.move(str(staging_dir), str(final_dir))
        return commit_sha, final_dir
    except Exception:
        _safe_rmtree(staging_dir)
        raise
