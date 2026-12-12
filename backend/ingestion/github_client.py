"""GitHub URL normalization and single-call REST API pre-flight checks."""

import os
import re
import subprocess
from urllib.parse import urlparse

import httpx

from ingestion.models import (
    IngestionError,
    InvalidGitHubUrlError,
    ParsedGitHubUrl,
    RepoGuardrailError,
    RepoPreflightMetadata,
)

GITHUB_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
SSH_GITHUB_RE = re.compile(r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?/?$")
MAX_REPO_SIZE_KB = 250 * 1024  # 250 MB MVP guardrail


def parse_github_url(raw_url: str) -> ParsedGitHubUrl:
    """Normalize HTTPS or SSH GitHub URLs into owner, repo name, and canonical URL."""
    url = raw_url.strip()
    if not url:
        raise InvalidGitHubUrlError("GitHub URL cannot be empty.")

    ssh_match = SSH_GITHUB_RE.match(url)
    if ssh_match:
        owner, name = ssh_match.group(1), ssh_match.group(2)
    else:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in {
            "github.com",
            "www.github.com",
        }:
            raise InvalidGitHubUrlError(
                f"Unsupported GitHub URL '{raw_url}'. Expected https://github.com/<owner>/<repo>."
            )
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) < 2:
            raise InvalidGitHubUrlError(
                f"GitHub URL '{raw_url}' must include both owner and repository name."
            )
        owner = parts[0]
        name = parts[1][:-4] if parts[1].endswith(".git") else parts[1]

    if (
        not owner
        or not name
        or owner in {".", ".."}
        or name in {".", ".."}
        or not GITHUB_SEGMENT_RE.match(owner)
        or not GITHUB_SEGMENT_RE.match(name)
    ):
        raise InvalidGitHubUrlError(f"Invalid GitHub owner or repository name in '{raw_url}'.")

    canonical = f"https://github.com/{owner}/{name}"
    return ParsedGitHubUrl(owner=owner, name=name, canonical_url=canonical)


def _fallback_ls_remote_metadata(
    parsed: ParsedGitHubUrl, timeout_seconds: float = 15.0
) -> RepoPreflightMetadata | None:
    """Resolve public repo visibility & default branch via `git ls-remote` when REST API is rate-limited."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--symref", f"{parsed.canonical_url}.git", "HEAD"],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    default_branch = "main"
    for line in (proc.stdout or "").splitlines():
        m = re.match(r"^ref:\s+refs/heads/([^\s]+)\s+HEAD$", line.strip())
        if m:
            default_branch = m.group(1)
            break
    return RepoPreflightMetadata(
        owner=parsed.owner,
        name=parsed.name,
        canonical_url=parsed.canonical_url,
        default_branch=default_branch,
        size_kb=0,
        is_private=False,
    )


def fetch_repo_metadata(
    parsed: ParsedGitHubUrl,
    github_token: str | None = None,
    max_size_kb: int = MAX_REPO_SIZE_KB,
    timeout_seconds: float = 15.0,
) -> RepoPreflightMetadata:
    """Query GitHub REST API once for visibility, default branch, and repository size."""
    api_url = f"https://api.github.com/repos/{parsed.owner}/{parsed.name}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "RepoMind-Ingestion/0.1",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            response = client.get(api_url, headers=headers)
    except httpx.HTTPError as exc:
        raise IngestionError(f"Failed to contact GitHub API for {parsed.canonical_url}: {exc}") from exc

    if response.status_code == 404:
        raise IngestionError(
            f"Repository '{parsed.owner}/{parsed.name}' was not found (or requires a GITHUB_TOKEN)."
        )
    if response.status_code in {401, 403}:
        remaining = response.headers.get("X-RateLimit-Remaining")
        if remaining == "0" or response.status_code == 403:
            if not github_token:
                fallback = _fallback_ls_remote_metadata(parsed, timeout_seconds=timeout_seconds)
                if fallback is not None:
                    return fallback
            raise IngestionError(
                "GitHub API rate limit exceeded. Configure GITHUB_TOKEN in .env or attach a PAT."
            )
        raise IngestionError(
            f"GitHub API denied access to '{parsed.owner}/{parsed.name}' (HTTP {response.status_code})."
        )
    if response.status_code >= 400:
        raise IngestionError(
            f"GitHub API returned HTTP {response.status_code} for '{parsed.owner}/{parsed.name}'."
        )

    payload = response.json()
    size_kb = int(payload.get("size", 0))
    if size_kb > max_size_kb:
        size_mb = size_kb / 1024
        limit_mb = max_size_kb / 1024
        raise RepoGuardrailError(
            f"Repository '{parsed.owner}/{parsed.name}' is {size_mb:.1f} MB, "
            f"exceeding the {limit_mb:.0f} MB MVP limit."
        )

    default_branch = str(payload.get("default_branch") or "main")
    is_private = bool(payload.get("private", False))
    return RepoPreflightMetadata(
        owner=parsed.owner,
        name=parsed.name,
        canonical_url=parsed.canonical_url,
        default_branch=default_branch,
        size_kb=size_kb,
        is_private=is_private,
    )
