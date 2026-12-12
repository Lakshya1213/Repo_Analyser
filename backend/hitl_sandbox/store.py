"""Supabase PostgreSQL and MongoDB Atlas persistence for Phase 5 HITL reviews and audit logs."""

from datetime import datetime, timezone
import json
from typing import Any, Optional
from uuid import UUID

from core.mongo import get_mongo_db
from core.postgres import get_pg_connection


def upsert_review_request(
    thread_id: str,
    repo_id: UUID,
    commit_sha: str,
    gate_level: int,
    decision: str,
    title: str,
    rationale: str,
    revision_number: int,
    affected_files: list[str],
    diffs: list[dict[str, Any]],
    unified_diff_text: str,
    diff_sha256: str,
    sandbox_tests: dict[str, Any],
    pr_preview: dict[str, Any],
    feedback_history: list[dict[str, Any]],
    ui_status: str,
    feedback_text: Optional[str] = None,
) -> None:
    """Persist review state in Supabase `review_requests` and MongoDB `sandbox_artifacts`."""
    payload_meta = {
        "repo_id": str(repo_id),
        "commit_sha": commit_sha,
        "title": title,
        "rationale": rationale,
        "revision_number": revision_number,
        "affected_files": affected_files,
        "diffs": diffs,
        "diff_sha256": diff_sha256,
        "pr_preview": pr_preview,
        "feedback_history": feedback_history,
        "ui_status": ui_status,
    }
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM review_requests WHERE thread_id = %s;", (thread_id,))
            cur.execute(
                """
                INSERT INTO review_requests (
                    thread_id, gate_level, plan_summary, unified_diffs_json,
                    test_report_json, decision, feedback, decided_at
                )
                VALUES (
                    %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s,
                    CASE WHEN %s = 'pending' THEN NULL ELSE NOW() END
                );
                """,
                (
                    thread_id,
                    gate_level,
                    rationale or title,
                    json.dumps(payload_meta),
                    json.dumps(sandbox_tests),
                    decision,
                    feedback_text,
                    decision,
                ),
            )
        conn.commit()

    try:
        db = get_mongo_db()
        db["sandbox_artifacts"].update_one(
            {"thread_id": thread_id},
            {
                "$set": {
                    "thread_id": thread_id,
                    "repo_id": str(repo_id),
                    "commit_sha": commit_sha,
                    "gate_level": gate_level,
                    "decision": decision,
                    "ui_status": ui_status,
                    "title": title,
                    "rationale": rationale,
                    "revision_number": revision_number,
                    "affected_files": affected_files,
                    "diffs": diffs,
                    "unified_diff_text": unified_diff_text,
                    "diff_sha256": diff_sha256,
                    "sandbox_tests": sandbox_tests,
                    "pr_preview": pr_preview,
                    "feedback_history": feedback_history,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
    except Exception:
        pass


def append_audit_log(
    user_id: str,
    repo_id: Optional[UUID],
    thread_id: str,
    action_type: str,
    commit_sha: Optional[str],
    diff_sha256: Optional[str],
    decision: str,
) -> dict[str, Any]:
    """Append an immutable HITL decision record to Supabase `audit_logs`."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_logs (
                    user_id, repo_id, thread_id, action_type, commit_sha, diff_sha256, decision
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, user_id, repo_id, thread_id, action_type, commit_sha, diff_sha256, decision, timestamp;
                """,
                (user_id, repo_id, thread_id, action_type, commit_sha, diff_sha256, decision),
            )
            row = cur.fetchone()
        conn.commit()
    return dict(row) if row else {}


def list_review_requests(repo_id: Optional[UUID] = None) -> list[dict[str, Any]]:
    """Load review requests formatted for the React Human Review Center UI."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            if repo_id:
                cur.execute(
                    """
                    SELECT rr.id, rr.thread_id, rr.gate_level, rr.plan_summary,
                           rr.unified_diffs_json, rr.test_report_json, rr.decision,
                           rr.feedback, rr.created_at, it.repo_id
                    FROM review_requests rr
                    JOIN investigation_threads it ON it.thread_id = rr.thread_id
                    WHERE it.repo_id = %s
                    ORDER BY rr.created_at DESC;
                    """,
                    (repo_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT rr.id, rr.thread_id, rr.gate_level, rr.plan_summary,
                           rr.unified_diffs_json, rr.test_report_json, rr.decision,
                           rr.feedback, rr.created_at, it.repo_id
                    FROM review_requests rr
                    JOIN investigation_threads it ON it.thread_id = rr.thread_id
                    ORDER BY rr.created_at DESC;
                    """
                )
            rows = cur.fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        meta = row.get("unified_diffs_json") or {}
        if isinstance(meta, str):
            meta = json.loads(meta)
        tests = row.get("test_report_json") or {}
        if isinstance(tests, str):
            tests = json.loads(tests)

        created_at = row.get("created_at")
        created_str = (
            created_at.strftime("%Y-%m-%d %H:%M") if hasattr(created_at, "strftime") else str(created_at or "")
        )

        ui_status = meta.get("ui_status")
        if not ui_status:
            if row["decision"] == "reject":
                ui_status = "rejected"
            elif row["gate_level"] == 3 and row["decision"] == "approve":
                ui_status = "completed_pr"
            elif row["gate_level"] == 3:
                ui_status = "awaiting_level3"
            else:
                ui_status = "awaiting_level2"

        results.append(
            {
                "threadId": row["thread_id"],
                "repoId": str(meta.get("repo_id") or row["repo_id"]),
                "title": meta.get("title") or "Code Modification Review",
                "rationale": meta.get("rationale") or row.get("plan_summary") or "",
                "status": ui_status,
                "revisionNumber": int(meta.get("revision_number") or 1),
                "affectedFiles": list(meta.get("affected_files") or []),
                "diffs": list(meta.get("diffs") or []),
                "sandboxTests": {
                    "worktreeBranch": tests.get("worktreeBranch", f"repomind/{row['thread_id']}"),
                    "pytestPassed": int(tests.get("pytestPassed", 0)),
                    "pytestFailed": int(tests.get("pytestFailed", 0)),
                    "ruffIssues": int(tests.get("ruffIssues", 0)),
                    "durationSec": float(tests.get("durationSec", 0.0)),
                    "logs": list(tests.get("logs") or []),
                },
                "prPreview": meta.get("pr_preview")
                or {
                    "headBranch": f"repomind/{row['thread_id']}",
                    "baseBranch": "main",
                    "title": meta.get("title") or "RepoMind refactor",
                    "body": meta.get("rationale") or "",
                },
                "feedbackHistory": list(meta.get("feedback_history") or []),
                "createdAt": created_str,
                "diffSha256": meta.get("diff_sha256", ""),
            }
        )
    return results


def list_audit_logs(repo_id: Optional[UUID] = None, limit: int = 100) -> list[dict[str, Any]]:
    """Return immutable HITL decision audit rows joined with user and repository metadata."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            if repo_id:
                cur.execute(
                    """
                    SELECT al.id, al.user_id, al.repo_id, al.thread_id, al.action_type,
                           al.commit_sha, al.diff_sha256, al.decision, al.timestamp,
                           r.owner, r.name AS repo_name,
                           u.name AS user_name, u.role AS user_role
                    FROM audit_logs al
                    LEFT JOIN repositories r ON r.id = al.repo_id
                    LEFT JOIN users u ON u.id::text = al.user_id OR u.email = al.user_id
                    WHERE al.repo_id = %s
                    ORDER BY al.timestamp DESC
                    LIMIT %s;
                    """,
                    (repo_id, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT al.id, al.user_id, al.repo_id, al.thread_id, al.action_type,
                           al.commit_sha, al.diff_sha256, al.decision, al.timestamp,
                           r.owner, r.name AS repo_name,
                           u.name AS user_name, u.role AS user_role
                    FROM audit_logs al
                    LEFT JOIN repositories r ON r.id = al.repo_id
                    LEFT JOIN users u ON u.id::text = al.user_id OR u.email = al.user_id
                    ORDER BY al.timestamp DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
            rows = cur.fetchall()

    out: list[dict[str, Any]] = []
    for row in rows:
        ts = row.get("timestamp")
        ts_str = ts.strftime("%Y-%m-%d %H:%M:%S") if hasattr(ts, "strftime") else str(ts or "")
        action = str(row.get("action_type") or "")
        gate_level = "Level 3" if "LEVEL3" in action.upper() or "PR" in action.upper() else "Level 2"
        repo_label = (
            f"{row['owner']}/{row['repo_name']}"
            if row.get("owner") and row.get("repo_name")
            else str(row.get("repo_name") or "unknown")
        )
        raw_hash = str(row.get("diff_sha256") or "")
        short_hash = f"sha256:{raw_hash[:8]}...{raw_hash[-4:]}" if len(raw_hash) > 12 else raw_hash
        out.append(
            {
                "id": str(row["id"]),
                "timestamp": ts_str,
                "userName": row.get("user_name") or row.get("user_id") or "Reviewer",
                "userRole": row.get("user_role") or "Tech Lead / Reviewer",
                "repoName": repo_label,
                "threadId": row["thread_id"],
                "commitSha": str(row.get("commit_sha") or "")[:7] or "HEAD",
                "diffHash": short_hash or "sha256:pending",
                "gateLevel": gate_level,
                "decision": row["decision"],
            }
        )
    return out
