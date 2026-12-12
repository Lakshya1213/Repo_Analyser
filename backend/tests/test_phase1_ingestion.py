"""Phase 1 unit tests: URL normalization, ignore/safety filtering, edge cases, and hash diffing."""

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from ingestion.filter_engine import filter_and_hash_repository
from ingestion.github_client import fetch_repo_metadata, parse_github_url
from ingestion.hasher import compute_commit_diff
from ingestion.models import (
    FilteredFile,
    InvalidGitHubUrlError,
    ParsedGitHubUrl,
    RepoGuardrailError,
)


def test_parse_github_url_variants():
    p1 = parse_github_url("https://github.com/encode/starlette")
    assert p1 == ParsedGitHubUrl("encode", "starlette", "https://github.com/encode/starlette")

    p2 = parse_github_url("https://github.com/encode/httpx.git/")
    assert p2 == ParsedGitHubUrl("encode", "httpx", "https://github.com/encode/httpx")

    p3 = parse_github_url("git@github.com:fastapi/fastapi.git")
    assert p3 == ParsedGitHubUrl("fastapi", "fastapi", "https://github.com/fastapi/fastapi")

    for bad in ["", "https://gitlab.com/a/b", "https://github.com/onlyowner", "https://github.com/../etc"]:
        with pytest.raises(InvalidGitHubUrlError):
            parse_github_url(bad)


def test_preflight_metadata_non_main_branch_and_size_guardrail():
    parsed = parse_github_url("https://github.com/org/legacy-repo")

    def fake_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"default_branch": "master", "size": 1024, "private": False},
        )

    transport = httpx.MockTransport(fake_handler)
    with patch("ingestion.github_client.httpx.Client", return_value=httpx.Client(transport=transport)):
        meta = fetch_repo_metadata(parsed)
    assert meta.default_branch == "master"
    assert meta.size_kb == 1024

    def oversized_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"default_branch": "main", "size": 300 * 1024, "private": False},
        )

    oversized_transport = httpx.MockTransport(oversized_handler)
    with patch(
        "ingestion.github_client.httpx.Client",
        return_value=httpx.Client(transport=oversized_transport),
    ):
        with pytest.raises(RepoGuardrailError):
            fetch_repo_metadata(parsed)

    # Verify rate-limit HTTP 403 falls back cleanly to git ls-remote for public repos
    def rate_limited_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"X-RateLimit-Remaining": "0"})

    rl_transport = httpx.MockTransport(rate_limited_handler)
    fake_proc = type(
        "FakeProc",
        (),
        {"returncode": 0, "stdout": "ref: refs/heads/develop\tHEAD\nabc123\tHEAD\n"},
    )()
    with patch("ingestion.github_client.httpx.Client", return_value=httpx.Client(transport=rl_transport)):
        with patch("ingestion.github_client.subprocess.run", return_value=fake_proc):
            fb = fetch_repo_metadata(parsed)
    assert fb.default_branch == "develop"
    assert fb.canonical_url == "https://github.com/org/legacy-repo"


def test_filter_engine_gitignore_binary_oversized_and_non_utf8(tmp_path: Path):
    # Root + nested .gitignore
    (tmp_path / ".gitignore").write_text("*.log\nignored_dir/\n", encoding="utf-8")
    (tmp_path / "app.log").write_text("secret log\n", encoding="utf-8")
    (tmp_path / "ignored_dir").mkdir()
    (tmp_path / "ignored_dir" / "skip.py").write_text("x = 1\n", encoding="utf-8")

    # Hard excluded dirs and lockfiles
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "mod.cpython-313.pyc").write_bytes(b"\x00\x01\x02")
    (tmp_path / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "bundle.min.js").write_text("console.log(1)\n", encoding="utf-8")

    # Nested .gitignore
    sub = tmp_path / "pkg"
    sub.mkdir()
    (sub / ".gitignore").write_text("*.tmp\n", encoding="utf-8")
    (sub / "scratch.tmp").write_text("temp\n", encoding="utf-8")
    # Non-UTF-8 comment inside valid Python file
    (sub / "service.py").write_bytes(b"# Latin1 comment \xff\xfe\ndef run():\n    return 42\n")

    # Binary null-byte file disguised with .txt extension
    (tmp_path / "binary_blob.txt").write_bytes(b"hello\x00world")

    # Oversized > 10,000 lines file
    (tmp_path / "generated.py").write_text("x = 1\n" * 10_005, encoding="utf-8")

    files, stats = filter_and_hash_repository(tmp_path)
    rel_paths = {f.rel_path for f in files}

    assert "pkg/service.py" in rel_paths
    assert "app.log" not in rel_paths
    assert "ignored_dir/skip.py" not in rel_paths
    assert "pkg/scratch.tmp" not in rel_paths
    assert "package-lock.json" not in rel_paths
    assert "bundle.min.js" not in rel_paths
    assert "binary_blob.txt" not in rel_paths
    assert "generated.py" not in rel_paths
    assert stats.skipped_binary >= 1
    assert stats.skipped_oversized >= 1

    service_entry = next(f for f in files if f.rel_path == "pkg/service.py")
    assert service_entry.language == "python"
    assert service_entry.line_count == 3


def test_filter_engine_blocks_escaping_symlink(tmp_path: Path):
    repo_dir = tmp_path / "repo"
    outside_dir = tmp_path / "outside"
    repo_dir.mkdir()
    outside_dir.mkdir()
    (repo_dir / "main.py").write_text("print('hi')\n", encoding="utf-8")
    secret = outside_dir / "secret.txt"
    secret.write_text("top-secret", encoding="utf-8")

    escape_link = repo_dir / "leak.txt"
    try:
        escape_link.symlink_to(secret)
    except OSError:
        # Windows without Developer Mode may forbid creating symlinks; verify guard directly
        orig_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self.name == "main.py":
                return outside_dir / "secret.txt"
            return orig_resolve(self, strict=strict)

        with patch("pathlib.Path.is_symlink", autospec=True, side_effect=lambda p: p.name == "main.py"):
            with patch("pathlib.Path.resolve", autospec=True, side_effect=fake_resolve):
                files, stats = filter_and_hash_repository(repo_dir)
        assert files == []
        assert stats.skipped_symlink_escape == 1
        return

    files, stats = filter_and_hash_repository(repo_dir)
    rel_paths = {f.rel_path for f in files}
    assert rel_paths == {"main.py"}
    assert stats.skipped_symlink_escape == 1


def test_incremental_commit_diff_logic():
    f_a = FilteredFile("a.py", "python", "hash_a1", 10, 100)
    f_b = FilteredFile("b.py", "python", "hash_b1", 20, 200)
    prev = {"a.py": "hash_a1", "b.py": "hash_b0", "old.py": "hash_old"}
    curr = [f_a, f_b, FilteredFile("c.py", "python", "hash_c1", 5, 50)]

    diff = compute_commit_diff(prev, curr)
    assert [f.rel_path for f in diff.added] == ["c.py"]
    assert [f.rel_path for f in diff.modified] == ["b.py"]
    assert diff.deleted == ["old.py"]
    assert [f.rel_path for f in diff.unchanged] == ["a.py"]
    assert diff.needs_reparse_count == 2

    # Same commit rerun => 0 re-parses
    same_diff = compute_commit_diff(
        {"a.py": "hash_a1", "b.py": "hash_b1", "c.py": "hash_c1"},
        curr,
    )
    assert same_diff.needs_reparse_count == 0
    assert same_diff.deleted == []
    assert len(same_diff.unchanged) == 3
