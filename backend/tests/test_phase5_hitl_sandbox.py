"""Phase 5 tests: Isolated git worktree sandbox, PostgresSaver interrupt() resume, and API bridge."""

import json
from pathlib import Path
import subprocess
from uuid import uuid4

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent.checkpointer import ensure_checkpointer_tables
from agent.refactor_graph import resume_hitl_thread, start_hitl_refactor
from api.main import app
from core.config import get_settings
from core.mongo import get_mongo_db
from core.postgres import get_pg_connection
from hitl_sandbox.models import ProposedFileEdit
from hitl_sandbox.store import list_audit_logs, list_review_requests
from hitl_sandbox.worktree import (
    apply_edits_and_verify_in_sandbox,
    commit_worktree_to_local_branch,
    discard_worktree,
)


def _init_git_repo(repo_dir: Path) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    tests_dir = repo_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    (repo_dir / "greeter.py").write_text(
        'def greet(name: str) -> str:\n    return f"Hello, {name}!"\n',
        encoding="utf-8",
    )
    (tests_dir / "test_greeter.py").write_text(
        'from greeter import greet\n\n\ndef test_greet():\n    assert greet("Ada") == "Hello, Ada!"\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=t@local.dev", "add", "."],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=t@local.dev", "commit", "-m", "init"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(repo_dir), text=True).strip()
    return sha


def test_isolated_git_worktree_and_pytest_verification(tmp_path: Path, monkeypatch):
    repo_id = uuid4()
    ws_root = tmp_path / "workspaces"
    snap_dir = ws_root / str(repo_id) / "initial"
    head_sha = _init_git_repo(snap_dir)
    final_snap = ws_root / str(repo_id) / head_sha
    snap_dir.rename(final_snap)

    monkeypatch.setenv("WORKSPACE_STORAGE_DIR", str(ws_root))
    get_settings.cache_clear()
    tid = f"thr-wt-{uuid4().hex[:8]}"
    try:
        res = apply_edits_and_verify_in_sandbox(
            repo_id=repo_id,
            commit_sha=head_sha,
            thread_id=tid,
            edits=[
                ProposedFileEdit(
                    file_path="greeter.py",
                    search_text='def greet(name: str) -> str:\n    return f"Hello, {name}!"',
                    replace_text='def greet(name: str, prefix: str = "Hello") -> str:\n    return f"{prefix}, {name}!"',
                    rationale="Allow configurable greeting prefix.",
                )
            ],
        )

        # Base indexed snapshot MUST stay completely unmodified
        assert 'prefix: str = "Hello"' not in (final_snap / "greeter.py").read_text(encoding="utf-8")
        assert res.sandboxTests.pytestPassed >= 1
        assert res.sandboxTests.pytestFailed == 0
        assert res.sandboxTests.ruffIssues == 0
        assert len(res.diffSha256) == 64
        assert res.diffs[0].filePath == "greeter.py"

        local_sha = commit_worktree_to_local_branch(
            repo_id=repo_id,
            commit_sha=head_sha,
            thread_id=tid,
            commit_message="test commit",
        )
        assert local_sha != head_sha
        discard_worktree(repo_id=repo_id, commit_sha=head_sha, thread_id=tid)
        assert not (tmp_path / "sandboxes" / str(repo_id) / tid).exists()
    finally:
        get_settings.cache_clear()


class _FakeHitlRefactorLLM:
    """Deterministic LLM mock driving pre-patch inspection and v1/v2 patch JSON."""

    def __init__(self):
        self.tool_phase_done = False

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        last = messages[-1]
        joined = "\n".join(str(getattr(m, "content", "")) for m in messages)
        if "RepoMind Patch Planner" in str(getattr(messages[0], "content", "")):
            if "Hi" in joined and "HUMAN REVISION FEEDBACK" in joined:
                patch = {
                    "title": "Add configurable prefix with Hi default",
                    "rationale": "Updated default prefix to Hi per reviewer feedback.",
                    "edits": [
                        {
                            "file_path": "greeter.py",
                            "search_text": 'def greet(name: str) -> str:\n    return f"Hello, {name}!"',
                            "replace_text": 'def greet(name: str, prefix: str = "Hi") -> str:\n    return f"{prefix}, {name}!"',
                            "rationale": "Honor reviewer feedback.",
                        },
                        {
                            "file_path": "tests/test_greeter.py",
                            "search_text": 'assert greet("Ada") == "Hello, Ada!"',
                            "replace_text": 'assert greet("Ada") == "Hi, Ada!"',
                            "rationale": "Update test expectation for Hi default.",
                        },
                    ],
                    "prTitle": "refactor: configurable greeting prefix (v2)",
                    "prBody": "Verified in isolated git worktree.",
                }
            else:
                patch = {
                    "title": "Add configurable greeting prefix",
                    "rationale": "Adds optional prefix parameter preserving default Hello behavior.",
                    "edits": [
                        {
                            "file_path": "greeter.py",
                            "search_text": 'def greet(name: str) -> str:\n    return f"Hello, {name}!"',
                            "replace_text": 'def greet(name: str, prefix: str = "Hello") -> str:\n    return f"{prefix}, {name}!"',
                            "rationale": "Make prefix configurable.",
                        }
                    ],
                    "prTitle": "refactor: configurable greeting prefix",
                    "prBody": "Verified in isolated git worktree.",
                }
            return AIMessage(content=json.dumps(patch))

        if not self.tool_phase_done and getattr(last, "type", "") != "tool":
            self.tool_phase_done = True
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_read_1",
                        "name": "read_code_range",
                        "args": {"file_path": "greeter.py", "start": 1, "end": 20},
                    }
                ],
            )
        return AIMessage(content="Inspected greeter.py.")


def test_hitl_postgres_saver_interrupt_revise_approve_and_audit(tmp_path: Path, monkeypatch):
    ensure_checkpointer_tables()
    repo_id = uuid4()
    ws_root = tmp_path / "workspaces"
    temp_snap = ws_root / str(repo_id) / "initial"
    head_sha = _init_git_repo(temp_snap)
    snap_dir = ws_root / str(repo_id) / head_sha
    temp_snap.rename(snap_dir)

    tid = f"thr-hitl-{uuid4().hex[:8]}"
    user_id = f"user-{uuid4().hex[:6]}"
    fake_llm = _FakeHitlRefactorLLM()

    monkeypatch.setenv("WORKSPACE_STORAGE_DIR", str(ws_root))
    get_settings.cache_clear()

    try:
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO repositories (id, github_url, owner, name, default_branch, head_commit_sha, status)
                    VALUES (%s, %s, %s, %s, 'main', %s, 'indexed');
                    """,
                    (repo_id, f"https://github.com/test/{repo_id}", "test-owner", f"repo-{tid}", head_sha),
                )
                cur.execute(
                    """
                    INSERT INTO source_files (repo_id, commit_sha, rel_path, language, sha256_hash, line_count, byte_size)
                    VALUES
                        (%s, %s, 'greeter.py', 'python', 'aaa', 2, 60),
                        (%s, %s, 'tests/test_greeter.py', 'python', 'bbb', 5, 90);
                    """,
                    (repo_id, head_sha, repo_id, head_sha),
                )
            conn.commit()

        # 1. Start refactor -> runs sandbox & pauses at Level 2 interrupt() persisted in PostgresSaver
        res = start_hitl_refactor(
            repo_id=repo_id,
            query="Refactor greet function to add configurable prefix.",
            user_id=user_id,
            thread_id=tid,
            llm_override=fake_llm,
        )
        assert res.permission_level == "Level 2 • HITL Review Triggered"
        assert len(res.citations) >= 1

        reviews = list_review_requests(repo_id=repo_id)
        assert len(reviews) == 1
        assert reviews[0]["status"] == "awaiting_level2"
        assert reviews[0]["sandboxTests"]["pytestPassed"] >= 1

        # 2. Resume from PostgresSaver with "revise" feedback -> generates v2 & re-pauses at Level 2
        rev_out = resume_hitl_thread(
            thread_id=tid,
            decision="revise",
            user_id=user_id,
            user_name="Lakshya Reviewer",
            feedback="Use Hi as default prefix",
            llm_override=fake_llm,
        )
        assert rev_out["review"]["revisionNumber"] == 2
        assert rev_out["review"]["status"] == "awaiting_level2"
        assert rev_out["review"]["sandboxTests"]["pytestPassed"] >= 1

        # 3. Resume from PostgresSaver with Level 2 "approve" -> advances to Level 3 PR gate
        app_out = resume_hitl_thread(
            thread_id=tid,
            decision="approve",
            user_id=user_id,
            user_name="Lakshya Reviewer",
            llm_override=fake_llm,
        )
        assert app_out["review"]["status"] == "awaiting_level3"

        # 4. Verify live FastAPI endpoints return the review & audit logs
        with TestClient(app) as client:
            r_list = client.get(f"/api/reviews?repo_id={repo_id}")
            assert r_list.status_code == 200
            assert r_list.json()[0]["threadId"] == tid

            r_pr = client.post(
                f"/api/reviews/{tid}/authorize-pr",
                json={"userId": user_id, "userName": "Lakshya Reviewer"},
            )
            assert r_pr.status_code == 200
            assert r_pr.json()["review"]["status"] == "completed_pr"

            r_aud = client.get(f"/api/audit-logs?repo_id={repo_id}")
            assert r_aud.status_code == 200
            decisions = [a["decision"] for a in r_aud.json()]
            assert "Requested Revisions" in decisions
            assert "Approved Diff" in decisions
            assert "Authorized Git Push & PR" in decisions
    finally:
        get_settings.cache_clear()
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM audit_logs WHERE repo_id = %s;", (repo_id,))
                cur.execute("DELETE FROM review_requests WHERE thread_id = %s;", (tid,))
                cur.execute("DELETE FROM investigation_threads WHERE thread_id = %s;", (tid,))
                cur.execute("DELETE FROM checkpoints WHERE thread_id = %s;", (tid,))
                cur.execute("DELETE FROM checkpoint_blobs WHERE thread_id = %s;", (tid,))
                cur.execute("DELETE FROM checkpoint_writes WHERE thread_id = %s;", (tid,))
                cur.execute("DELETE FROM repositories WHERE id = %s;", (repo_id,))
            conn.commit()
        try:
            get_mongo_db()["sandbox_artifacts"].delete_many({"thread_id": tid})
        except Exception:
            pass
