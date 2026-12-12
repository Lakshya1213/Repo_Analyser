"""Isolated Git Worktree Sandbox Manager, Diff Generator, and Verification Runner."""

import base64
import difflib
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
from typing import Optional
from uuid import UUID

import httpx

from core.config import get_settings
from hitl_sandbox.models import (
    DiffFileModel,
    DiffHunkModel,
    DiffLineModel,
    ProposedFileEdit,
    SandboxExecutionResult,
    SandboxTestReport,
)
from parser_graph.ast_pass1 import _create_python_parser
from parser_graph.js_ts_parser import _parser_for_path

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_PYTEST_PASSED_RE = re.compile(r"(\d+)\s+passed")
_PYTEST_FAILED_RE = re.compile(r"(\d+)\s+(?:failed|error|errors)")


def _handle_remove_readonly(func, path, exc_info):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _safe_rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onerror=_handle_remove_readonly)


def _run_cmd(
    args: list[str],
    cwd: Path,
    timeout: int = 120,
) -> tuple[int, str, str]:
    proc = subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def _base_snapshot_dir(repo_id: UUID, commit_sha: str) -> Path:
    settings = get_settings()
    base = settings.resolved_workspace_dir() / str(repo_id) / commit_sha
    if not base.exists():
        raise FileNotFoundError(
            f"Indexed git snapshot not found at {base}. Please sync or re-index the repository."
        )
    return base


def _sandbox_worktree_dir(repo_id: UUID, thread_id: str) -> Path:
    settings = get_settings()
    return settings.resolved_workspace_dir().parent / "sandboxes" / str(repo_id) / thread_id


def _branch_name(thread_id: str) -> str:
    safe_tid = re.sub(r"[^A-Za-z0-9._-]", "-", thread_id)
    return f"repomind/{safe_tid}"


def _resolve_worktree_file(worktree_root: Path, rel_path: str) -> Path:
    cleaned = rel_path.replace("\\", "/").lstrip("./")
    if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
        raise ValueError(f"Invalid or unsafe relative path: '{rel_path}'")
    if ".git" in Path(cleaned).parts:
        raise ValueError(f"Refusing to modify .git metadata path: '{rel_path}'")
    root_resolved = worktree_root.resolve()
    target = (root_resolved / cleaned).resolve()
    if root_resolved not in target.parents and target != root_resolved:
        raise ValueError(f"Path traversal blocked for '{rel_path}'")
    return target


def ensure_isolated_worktree(
    repo_id: UUID,
    commit_sha: str,
    thread_id: str,
    reset_clean: bool = True,
) -> tuple[Path, Path, str]:
    """Create (or reset) an isolated git worktree checked out to a dedicated feature branch."""
    base_dir = _base_snapshot_dir(repo_id, commit_sha)
    worktree_dir = _sandbox_worktree_dir(repo_id, thread_id)
    worktree_dir.parent.mkdir(parents=True, exist_ok=True)
    branch = _branch_name(thread_id)

    if worktree_dir.exists() and reset_clean:
        _run_cmd(["git", "worktree", "remove", "--force", str(worktree_dir)], cwd=base_dir)
        _safe_rmtree(worktree_dir)

    if not worktree_dir.exists():
        _run_cmd(["git", "worktree", "prune"], cwd=base_dir)
        rc, out, err = _run_cmd(
            ["git", "worktree", "add", "-B", branch, str(worktree_dir), "HEAD"],
            cwd=base_dir,
        )
        if rc != 0:
            raise RuntimeError(f"Failed to create git worktree: {err or out}")

    return base_dir, worktree_dir, branch


_LINE_PREFIX_RE = re.compile(r"^\s*\d+:\s?")


def _strip_line_prefixes(text: str) -> str:
    lines = text.splitlines()
    if lines and sum(1 for ln in lines if _LINE_PREFIX_RE.match(ln)) >= max(1, len(lines) // 2):
        return "\n".join(_LINE_PREFIX_RE.sub("", ln, count=1) for ln in lines)
    return text


def _replace_unique_line_block(before_norm: str, search_norm: str, replace_norm: str) -> Optional[str]:
    """Match a unique contiguous block of lines ignoring trailing spaces/indentation slips."""
    before_lines = before_norm.splitlines()
    search_lines = search_norm.splitlines()
    if not search_lines or len(search_lines) > len(before_lines):
        return None

    for mode in ("rstrip", "strip"):
        norm_before = [ln.rstrip() if mode == "rstrip" else ln.strip() for ln in before_lines]
        norm_search = [ln.rstrip() if mode == "rstrip" else ln.strip() for ln in search_lines]
        # Avoid matching blank-only blocks
        if not any(norm_search):
            continue
        matches: list[int] = []
        limit = len(norm_before) - len(norm_search) + 1
        for i in range(limit):
            if norm_before[i : i + len(norm_search)] == norm_search:
                matches.append(i)
        if len(matches) == 1:
            idx = matches[0]
            new_lines = (
                before_lines[:idx]
                + replace_norm.splitlines()
                + before_lines[idx + len(search_lines) :]
            )
            trailing_nl = "\n" if before_norm.endswith("\n") else ""
            return "\n".join(new_lines) + trailing_nl
    return None


def _apply_single_edit(worktree_dir: Path, edit: ProposedFileEdit) -> tuple[str, str, str]:
    """Apply one ProposedFileEdit inside `worktree_dir` and return `(rel_path, before, after)`."""
    rel_path = edit.file_path.replace("\\", "/").lstrip("./")
    target = _resolve_worktree_file(worktree_dir, rel_path)
    before = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""

    if edit.search_text and edit.replace_text is not None:
        raw_search = _strip_line_prefixes(edit.search_text)
        raw_replace = _strip_line_prefixes(edit.replace_text)
        if edit.search_text in before:
            after = before.replace(edit.search_text, edit.replace_text, 1)
        elif raw_search in before:
            after = before.replace(raw_search, raw_replace, 1)
        else:
            norm_before = before.replace("\r\n", "\n")
            norm_search = raw_search.replace("\r\n", "\n")
            norm_replace = raw_replace.replace("\r\n", "\n")
            if norm_search in norm_before:
                after = norm_before.replace(norm_search, norm_replace, 1)
            else:
                flex = _replace_unique_line_block(norm_before, norm_search, norm_replace)
                if flex is not None:
                    after = flex
                elif edit.new_content is not None:
                    after = edit.new_content
                else:
                    raise ValueError(
                        f"Search snippet not found in '{rel_path}'. Re-read exact lines before patching."
                    )
    elif edit.new_content is not None:
        after = edit.new_content
    else:
        raise ValueError(f"Proposed edit for '{rel_path}' had neither search/replace nor new_content.")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(after, encoding="utf-8", newline="\n")
    return rel_path, before, after


def _build_structured_diff(rel_path: str, before: str, after: str) -> tuple[DiffFileModel, str]:
    """Build UI-ready DiffFileModel hunks plus unified diff text for hashing."""
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    udiff_lines = list(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            lineterm="",
        )
    )

    hunks: list[DiffHunkModel] = []
    current_hunk: Optional[DiffHunkModel] = None
    old_line = 0
    new_line = 0

    for line in udiff_lines:
        if line.startswith("--- ") or line.startswith("+++ "):
            continue
        m = _HUNK_HEADER_RE.match(line)
        if m:
            old_line = int(m.group(1))
            new_line = int(m.group(2))
            current_hunk = DiffHunkModel(oldStart=old_line, newStart=new_line, lines=[])
            hunks.append(current_hunk)
            continue
        if current_hunk is None:
            continue
        if line.startswith("+"):
            current_hunk.lines.append(
                DiffLineModel(type="add", newLine=new_line, text=line[1:])
            )
            new_line += 1
        elif line.startswith("-"):
            current_hunk.lines.append(
                DiffLineModel(type="remove", oldLine=old_line, text=line[1:])
            )
            old_line += 1
        elif line.startswith(" "):
            current_hunk.lines.append(
                DiffLineModel(type="context", oldLine=old_line, newLine=new_line, text=line[1:])
            )
            old_line += 1
            new_line += 1

    return DiffFileModel(filePath=rel_path, hunks=hunks), "\n".join(udiff_lines)


def _count_ast_syntax_errors(worktree_dir: Path, rel_paths: list[str]) -> tuple[int, list[str]]:
    """Run Tree-sitter / py_compile syntax verification on modified files inside worktree."""
    issues = 0
    notes: list[str] = []
    ext_to_lang = {
        ".py": "python",
        ".js": "javascript",
        ".mjs": "javascript",
        ".cjs": "javascript",
        ".jsx": "jsx",
        ".ts": "typescript",
        ".tsx": "tsx",
    }
    for rel in rel_paths:
        p = _resolve_worktree_file(worktree_dir, rel)
        if not p.exists():
            continue
        lang = ext_to_lang.get(p.suffix.lower())
        if not lang:
            continue
        src_bytes = p.read_bytes()
        if lang == "python":
            parser = _create_python_parser()
            try:
                compile(src_bytes.decode("utf-8", errors="replace"), rel, "exec")
            except SyntaxError as exc:
                issues += 1
                notes.append(f"Python syntax error in {rel}:{exc.lineno}: {exc.msg}")
                continue
        else:
            parser = _parser_for_path(rel)
        tree = parser.parse(src_bytes)
        if tree.root_node.has_error:
            issues += 1
            notes.append(f"Tree-sitter ({lang}) detected syntax error node in {rel}")
    return issues, notes


def _run_sandbox_verification(
    worktree_dir: Path,
    branch: str,
    modified_files: list[str],
) -> SandboxTestReport:
    """Execute real automated verification inside the isolated git worktree."""
    started = time.perf_counter()
    logs: list[str] = [f"$ git worktree checkout -B {branch}"]
    pytest_passed = 0
    pytest_failed = 0
    ruff_issues = 0

    # 1. Syntax / AST verification across modified files
    syntax_issues, syntax_notes = _count_ast_syntax_errors(worktree_dir, modified_files)
    ruff_issues += syntax_issues
    if syntax_notes:
        logs.extend(syntax_notes)
    else:
        logs.append(f"[ast-check] Verified syntax on {len(modified_files)} modified file(s): 0 errors.")

    # 2. Optional ruff check if installed and Python files exist
    has_py = any(f.endswith(".py") for f in modified_files) or any(worktree_dir.rglob("*.py"))
    if has_py and shutil.which("ruff"):
        rc, r_out, r_err = _run_cmd(["ruff", "check", *modified_files], cwd=worktree_dir, timeout=60)
        if rc != 0:
            lines = [ln for ln in (r_out or r_err).splitlines() if ln.strip()]
            ruff_issues += max(1, len(lines))
            logs.append("$ ruff check (issues found):")
            logs.extend(lines[:12])
        else:
            logs.append("$ ruff check -> 0 lint issues")

    # 3. Run pytest when Python test files exist in worktree
    has_py_tests = any(
        p.name.startswith("test_") or p.name.endswith("_test.py")
        for p in worktree_dir.rglob("*.py")
    )
    if has_py_tests:
        rc, p_out, p_err = _run_cmd(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=worktree_dir,
            timeout=120,
        )
        combined = "\n".join(part for part in (p_out, p_err) if part).strip()
        m_pass = _PYTEST_PASSED_RE.search(combined)
        m_fail = _PYTEST_FAILED_RE.search(combined)
        pytest_passed = int(m_pass.group(1)) if m_pass else 0
        pytest_failed = int(m_fail.group(1)) if m_fail else (1 if rc not in (0, 5) else 0)
        logs.append(f"$ pytest -q (exit {rc})")
        if combined:
            logs.extend(combined.splitlines()[-15:])
    else:
        logs.append("[pytest] No Python test_*.py files in repository; skipped pytest runner.")

    # 4. Run npm/tsc check only if node_modules already exists locally inside snapshot
    if (worktree_dir / "package.json").exists() and (worktree_dir / "node_modules").exists():
        tsc_bin = shutil.which("npx")
        if tsc_bin:
            rc, t_out, t_err = _run_cmd([tsc_bin, "tsc", "--noEmit"], cwd=worktree_dir, timeout=90)
            if rc != 0:
                ruff_issues += 1
                logs.append("$ npx tsc --noEmit (failed):")
                logs.extend((t_out or t_err).splitlines()[:15])
            else:
                logs.append("$ npx tsc --noEmit -> 0 TypeScript errors")

    duration = round(time.perf_counter() - started, 2)
    return SandboxTestReport(
        worktreeBranch=branch,
        pytestPassed=pytest_passed,
        pytestFailed=pytest_failed,
        ruffIssues=ruff_issues,
        durationSec=duration,
        logs=logs,
    )


def apply_edits_and_verify_in_sandbox(
    repo_id: UUID,
    commit_sha: str,
    thread_id: str,
    edits: list[ProposedFileEdit],
) -> SandboxExecutionResult:
    """Create a fresh isolated git worktree, apply edits, run verification, and compute diffs."""
    if not edits:
        raise ValueError("Cannot run sandbox verification with zero file edits.")

    _, worktree_dir, branch = ensure_isolated_worktree(
        repo_id=repo_id,
        commit_sha=commit_sha,
        thread_id=thread_id,
        reset_clean=True,
    )

    before_by_path: dict[str, str] = {}
    after_by_path: dict[str, str] = {}
    ordered_paths: list[str] = []

    for edit in edits:
        rel_path, before, after = _apply_single_edit(worktree_dir, edit)
        if rel_path not in before_by_path:
            before_by_path[rel_path] = before
            ordered_paths.append(rel_path)
        after_by_path[rel_path] = after

    diffs: list[DiffFileModel] = []
    unified_chunks: list[str] = []
    for rel_path in ordered_paths:
        diff_model, udiff = _build_structured_diff(
            rel_path,
            before_by_path[rel_path],
            after_by_path[rel_path],
        )
        if diff_model.hunks:
            diffs.append(diff_model)
            unified_chunks.append(udiff)

    if not diffs:
        raise ValueError("Proposed edits produced no actual diff against the indexed repository.")

    unified_diff_text = "\n\n".join(unified_chunks)
    diff_sha256 = hashlib.sha256(unified_diff_text.encode("utf-8")).hexdigest()
    test_report = _run_sandbox_verification(worktree_dir, branch, ordered_paths)

    return SandboxExecutionResult(
        worktreePath=str(worktree_dir),
        branchName=branch,
        affectedFiles=ordered_paths,
        diffs=diffs,
        unifiedDiffText=unified_diff_text,
        diffSha256=diff_sha256,
        sandboxTests=test_report,
    )


def commit_worktree_to_local_branch(
    repo_id: UUID,
    commit_sha: str,
    thread_id: str,
    commit_message: str,
    author_name: str = "RepoMind Reviewer",
    author_email: str = "repomind@local.dev",
) -> str:
    """Commit verified changes in the isolated worktree onto its local feature branch (Level 2)."""
    base_dir = _base_snapshot_dir(repo_id, commit_sha)
    worktree_dir = _sandbox_worktree_dir(repo_id, thread_id)
    if not worktree_dir.exists():
        raise FileNotFoundError(f"Sandbox worktree for thread '{thread_id}' does not exist.")

    _run_cmd(["git", "add", "-A"], cwd=worktree_dir)
    rc, status_out, _ = _run_cmd(["git", "status", "--porcelain"], cwd=worktree_dir)
    if rc == 0 and status_out.strip():
        rc_c, out_c, err_c = _run_cmd(
            [
                "git",
                "-c",
                f"user.name={author_name}",
                "-c",
                f"user.email={author_email}",
                "commit",
                "-m",
                commit_message,
            ],
            cwd=worktree_dir,
        )
        if rc_c != 0:
            raise RuntimeError(f"Failed to commit worktree branch: {err_c or out_c}")

    rc_rev, head_sha, _ = _run_cmd(["git", "rev-parse", "HEAD"], cwd=worktree_dir)
    if rc_rev != 0:
        _, head_sha, _ = _run_cmd(["git", "rev-parse", _branch_name(thread_id)], cwd=base_dir)
    return head_sha.strip() or commit_sha


def discard_worktree(repo_id: UUID, commit_sha: str, thread_id: str) -> None:
    """Cleanly remove the temporary git worktree and branch (Level 2 Reject or cleanup)."""
    worktree_dir = _sandbox_worktree_dir(repo_id, thread_id)
    branch = _branch_name(thread_id)
    try:
        base_dir = _base_snapshot_dir(repo_id, commit_sha)
        if worktree_dir.exists():
            _run_cmd(["git", "worktree", "remove", "--force", str(worktree_dir)], cwd=base_dir)
        _run_cmd(["git", "worktree", "prune"], cwd=base_dir)
        _run_cmd(["git", "branch", "-D", branch], cwd=base_dir)
    except FileNotFoundError:
        pass
    _safe_rmtree(worktree_dir)


def authorize_level3_push_or_pr(
    repo_id: UUID,
    commit_sha: str,
    thread_id: str,
    owner: str,
    repo_name: str,
    base_branch: str,
    pr_title: str,
    pr_body: str,
    github_token: Optional[str] = None,
) -> dict[str, str]:
    """Execute Level 3 explicit PR authorization (pushes & opens PR if write PAT is provided)."""
    settings = get_settings()
    token = github_token or (
        settings.github_token.get_secret_value() if settings.github_token else None
    )
    branch = _branch_name(thread_id)
    base_dir = _base_snapshot_dir(repo_id, commit_sha)

    result: dict[str, str] = {
        "mode": "local_authorized",
        "headBranch": branch,
        "baseBranch": base_branch,
        "prUrl": "",
        "detail": "Level 3 authorized locally on feature branch (attach write PAT in settings for remote GitHub push).",
    }

    if token:
        raw_creds = f"x-access-token:{token}".encode("utf-8")
        b64_creds = base64.b64encode(raw_creds).decode("ascii")
        rc, out, err = _run_cmd(
            [
                "git",
                "-c",
                f"http.https://github.com/.extraheader=AUTHORIZATION: basic {b64_creds}",
                "push",
                "-u",
                "origin",
                branch,
            ],
            cwd=base_dir,
            timeout=90,
        )
        if rc == 0:
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
            try:
                resp = httpx.post(
                    f"https://api.github.com/repos/{owner}/{repo_name}/pulls",
                    headers=headers,
                    json={
                        "title": pr_title,
                        "head": branch,
                        "base": base_branch,
                        "body": pr_body,
                    },
                    timeout=20.0,
                )
                if resp.status_code in (200, 201):
                    pr_data = resp.json()
                    result["mode"] = "github_pr_created"
                    result["prUrl"] = str(pr_data.get("html_url") or "")
                    result["detail"] = f"Pushed {branch} and opened GitHub Pull Request."
                else:
                    result["detail"] = f"Pushed {branch}; GitHub PR API returned {resp.status_code}."
            except Exception as exc:
                result["detail"] = f"Pushed {branch}; GitHub PR API error: {exc}"
        else:
            safe_err = err if "AUTHORIZATION:" not in err else "Git push rejected (read-only token or permissions)."
            result["detail"] = f"Level 3 authorized locally; remote push skipped ({safe_err[:140]})."

    discard_worktree(repo_id=repo_id, commit_sha=commit_sha, thread_id=thread_id)
    return result
