"""Deterministic ignore, binary/size filtering, and path-traversal safety engine."""

import hashlib
import os
from pathlib import Path, PurePosixPath

import pathspec

from ingestion.models import FilteredFile, FilterStats, RepoGuardrailError

MAX_FILE_BYTES = 500 * 1024  # 500 KB
MAX_FILE_LINES = 10_000
MAX_SOURCE_FILES = 5_000

HARD_EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".eggs",
}

HARD_EXCLUDED_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "Pipfile.lock",
    "composer.lock",
    ".DS_Store",
    "Thumbs.db",
}

BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svgz",
    ".pdf",
    ".mp4",
    ".mov",
    ".mp3",
    ".wav",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".whl",
    ".so",
    ".dll",
    ".dylib",
    ".exe",
    ".bin",
    ".pyc",
    ".pyo",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".sqlite",
    ".db",
}

EXTENSION_LANGUAGE_MAP = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".md": "markdown",
    ".rst": "rst",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".sql": "sql",
    ".sh": "shell",
    ".bash": "shell",
    ".ps1": "powershell",
    ".css": "css",
    ".scss": "css",
    ".html": "html",
    ".xml": "xml",
    ".txt": "text",
    ".ini": "ini",
    ".cfg": "ini",
    ".dockerfile": "dockerfile",
}


def detect_language(rel_path: str) -> str:
    """Infer normalized language tag from filename/extension."""
    p = PurePosixPath(rel_path)
    if p.name == "Dockerfile":
        return "dockerfile"
    if p.name == "Makefile":
        return "makefile"
    return EXTENSION_LANGUAGE_MAP.get(p.suffix.lower(), "other")


def read_text_safe(raw_bytes: bytes) -> str:
    """Decode UTF-8 bytes safely, falling back to replacement on invalid byte sequences."""
    return raw_bytes.decode("utf-8", errors="replace")


def _is_binary_bytes(raw_bytes: bytes, rel_path: str) -> bool:
    ext = PurePosixPath(rel_path).suffix.lower()
    if ext in BINARY_EXTENSIONS:
        return True
    return b"\x00" in raw_bytes[:8192]


def _is_minified_or_lockfile(filename: str) -> bool:
    lower = filename.lower()
    if filename in HARD_EXCLUDED_FILES or lower in HARD_EXCLUDED_FILES:
        return True
    return lower.endswith(".min.js") or lower.endswith(".min.css") or lower.endswith(".bundle.js")


def _load_gitignore_spec(gitignore_path: Path) -> pathspec.PathSpec | None:
    if not gitignore_path.is_file():
        return None
    raw = gitignore_path.read_bytes()
    lines = read_text_safe(raw).splitlines()
    return pathspec.PathSpec.from_lines("gitignore", lines)


def _is_ignored_by_specs(
    rel_posix: str,
    is_dir: bool,
    scoped_specs: list[tuple[str, pathspec.PathSpec]],
) -> bool:
    """Evaluate stacked root and nested .gitignore specs relative to their own directories."""
    candidate_base = f"{rel_posix}/" if is_dir else rel_posix
    for scope_dir, spec in scoped_specs:
        if scope_dir == "":
            sub_path = candidate_base
        elif candidate_base.startswith(f"{scope_dir}/"):
            sub_path = candidate_base[len(scope_dir) + 1 :]
        else:
            continue
        if spec.match_file(sub_path):
            return True
    return False


def _is_symlink_escaping_root(entry_path: Path, root_resolved: Path) -> bool:
    """Return True if a symlink points outside the repository root."""
    if not entry_path.is_symlink():
        return False
    try:
        target_resolved = entry_path.resolve(strict=False)
        return not target_resolved.is_relative_to(root_resolved)
    except OSError:
        return True


def filter_and_hash_repository(
    repo_root: Path,
    max_source_files: int = MAX_SOURCE_FILES,
) -> tuple[list[FilteredFile], FilterStats]:
    """Walk `repo_root`, enforce ignore/safety filters, and hash surviving files."""
    root_resolved = repo_root.resolve(strict=True)
    surviving: list[FilteredFile] = []
    total_seen = 0
    skipped_ignored = 0
    skipped_binary = 0
    skipped_oversized = 0
    skipped_symlink_escape = 0

    # Stack of (rel_dir_posix, PathSpec) matching nested .gitignore scopes
    spec_cache: dict[str, list[tuple[str, pathspec.PathSpec]]] = {"": []}
    root_spec = _load_gitignore_spec(repo_root / ".gitignore")
    if root_spec is not None:
        spec_cache[""].append(("", root_spec))

    for dirpath_str, dirnames, filenames in os.walk(repo_root, topdown=True, followlinks=False):
        dirpath = Path(dirpath_str)
        rel_dir_obj = dirpath.relative_to(repo_root)
        rel_dir = "" if rel_dir_obj == Path(".") else rel_dir_obj.as_posix()

        active_specs = list(spec_cache.get(rel_dir, []))
        if rel_dir != "":
            nested_spec = _load_gitignore_spec(dirpath / ".gitignore")
            if nested_spec is not None:
                active_specs.append((rel_dir, nested_spec))

        # Prune excluded/ignored/escaping directories before descending
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            dpath = dirpath / dname
            if _is_symlink_escaping_root(dpath, root_resolved):
                skipped_symlink_escape += 1
                continue
            if dpath.is_symlink():
                # Do not traverse directory symlinks to avoid loops/duplicates
                continue
            if dname in HARD_EXCLUDED_DIRS or dname.endswith(".egg-info"):
                skipped_ignored += 1
                continue
            rel_sub = f"{rel_dir}/{dname}" if rel_dir else dname
            if _is_ignored_by_specs(rel_sub, is_dir=True, scoped_specs=active_specs):
                skipped_ignored += 1
                continue
            kept_dirs.append(dname)
            spec_cache[rel_sub] = active_specs
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            total_seen += 1
            fpath = dirpath / fname
            rel_file = f"{rel_dir}/{fname}" if rel_dir else fname

            if _is_symlink_escaping_root(fpath, root_resolved):
                skipped_symlink_escape += 1
                continue
            if fpath.is_symlink():
                skipped_ignored += 1
                continue
            if _is_minified_or_lockfile(fname):
                skipped_ignored += 1
                continue
            if _is_ignored_by_specs(rel_file, is_dir=False, scoped_specs=active_specs):
                skipped_ignored += 1
                continue

            try:
                byte_size = fpath.stat().st_size
            except OSError:
                skipped_ignored += 1
                continue

            if byte_size > MAX_FILE_BYTES:
                skipped_oversized += 1
                continue

            raw_bytes = fpath.read_bytes()
            if _is_binary_bytes(raw_bytes, rel_file):
                skipped_binary += 1
                continue

            decoded = read_text_safe(raw_bytes)
            line_count = len(decoded.splitlines())
            if line_count > MAX_FILE_LINES:
                skipped_oversized += 1
                continue

            sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
            surviving.append(
                FilteredFile(
                    rel_path=rel_file,
                    language=detect_language(rel_file),
                    sha256_hash=sha256_hash,
                    line_count=line_count,
                    byte_size=byte_size,
                    is_ignored=False,
                )
            )
            if len(surviving) > max_source_files:
                raise RepoGuardrailError(
                    f"Repository exceeds the {max_source_files} source-file MVP guardrail."
                )

    stats = FilterStats(
        total_seen=total_seen,
        kept=len(surviving),
        skipped_ignored=skipped_ignored,
        skipped_binary=skipped_binary,
        skipped_oversized=skipped_oversized,
        skipped_symlink_escape=skipped_symlink_escape,
    )
    return surviving, stats
