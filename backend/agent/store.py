"""Supabase and MongoDB Atlas persistence for Phase 4 investigation threads and traces."""

from datetime import datetime, timezone
import json
from typing import Any, Optional
from uuid import UUID

from core.mongo import get_mongo_db
from core.postgres import get_pg_connection


def create_investigation_thread(
    repo_id: UUID,
    user_id: str,
    thread_id: str,
    query: str,
    permission_level: int = 1,
) -> None:
    """Insert a new investigation_threads row in Supabase PostgreSQL."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO investigation_threads (
                    repo_id, user_id, thread_id, permission_level, query, status
                )
                VALUES (%s, %s, %s, %s, %s, 'running')
                ON CONFLICT (thread_id) DO NOTHING;
                """,
                (repo_id, user_id, thread_id, permission_level, query),
            )
        conn.commit()


def complete_investigation_thread(
    thread_id: str,
    status: str,
    token_usage: int,
    latency_ms: int,
) -> None:
    """Update investigation_threads status, token usage, and latency on completion."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE investigation_threads
                SET status = %s,
                    token_usage = %s,
                    latency_ms = %s
                WHERE thread_id = %s;
                """,
                (status, token_usage, latency_ms, thread_id),
            )
        conn.commit()


def save_agent_trace_step(
    thread_id: str,
    repo_id: UUID,
    step_number: int,
    tool: str,
    input_summary: str,
    summary: str,
    latency_ms: int,
    evidence: Optional[list[dict[str, Any]]] = None,
) -> None:
    """Append a reasoning/tool step into MongoDB Atlas `agent_traces`."""
    try:
        db = get_mongo_db()
        db["agent_traces"].update_one(
            {"thread_id": thread_id, "step_number": step_number},
            {
                "$set": {
                    "thread_id": thread_id,
                    "repo_id": str(repo_id),
                    "step_number": step_number,
                    "tool": tool,
                    "input_summary": input_summary,
                    "summary": summary,
                    "latency_ms": latency_ms,
                    "evidence_snapshot": evidence or [],
                    "created_at": datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
    except Exception:
        # Keep agent resilient if MongoDB Atlas IP whitelist temporarily blocks writes
        pass


def _short_relative_time(dt: Optional[datetime]) -> str:
    if not dt:
        return "now"
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "now"
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


def save_thread_chat_message(
    thread_id: str,
    repo_id: UUID,
    user_id: str,
    query: str,
    message_payload: dict[str, Any],
    session_id: Optional[str] = None,
    session_title: Optional[str] = None,
) -> None:
    """Persist the completed ChatMessage JSON in Supabase PostgreSQL (and mirror to MongoDB)."""
    eff_session_id = (session_id or thread_id).strip()
    eff_title = (session_title or query).strip()[:72]
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE investigation_threads
                SET session_id = COALESCE(session_id, %s),
                    session_title = COALESCE(NULLIF(session_title, ''), %s),
                    response_json = %s::jsonb
                WHERE thread_id = %s;
                """,
                (
                    eff_session_id,
                    eff_title,
                    json.dumps(message_payload, ensure_ascii=False),
                    thread_id,
                ),
            )
        conn.commit()

    try:
        db = get_mongo_db()
        db["agent_traces"].update_one(
            {"thread_id": thread_id, "step_number": 9999},
            {
                "$set": {
                    "thread_id": thread_id,
                    "repo_id": str(repo_id),
                    "user_id": user_id,
                    "session_id": eff_session_id,
                    "step_number": 9999,
                    "tool": "final_message",
                    "query": query,
                    "message_payload": message_payload,
                    "created_at": datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
    except Exception:
        pass


def load_repo_chat_sessions(repo_id: UUID, limit: int = 40) -> list[dict[str, Any]]:
    """Load saved chat conversations grouped by session_id straight from Supabase PostgreSQL."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT it.thread_id,
                       COALESCE(it.session_id, it.thread_id) AS session_id,
                       it.session_title,
                       it.query,
                       it.status,
                       it.permission_level,
                       it.token_usage,
                       it.latency_ms,
                       it.created_at,
                       it.response_json,
                       rr.plan_summary
                FROM investigation_threads it
                LEFT JOIN review_requests rr ON rr.thread_id = it.thread_id
                WHERE it.repo_id = %s
                ORDER BY it.created_at ASC
                LIMIT %s;
                """,
                (repo_id, max(1, min(limit, 120))),
            )
            rows = cur.fetchall()

    if not rows:
        return []

    sessions_map: dict[str, dict[str, Any]] = {}
    for row in rows:
        sid = str(row["session_id"])
        tid = str(row["thread_id"])
        created_at = row.get("created_at")
        title = str(row.get("session_title") or row.get("query") or "Conversation").strip()
        if len(title) > 52:
            title = title[:52].rstrip() + "..."

        if sid not in sessions_map:
            sessions_map[sid] = {
                "sessionId": sid,
                "title": title,
                "updatedAt": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at or ""),
                "relativeTime": _short_relative_time(created_at),
                "_sort_ts": created_at.timestamp() if hasattr(created_at, "timestamp") else 0.0,
                "messages": [],
            }
        else:
            if hasattr(created_at, "timestamp") and created_at.timestamp() >= sessions_map[sid]["_sort_ts"]:
                sessions_map[sid]["_sort_ts"] = created_at.timestamp()
                sessions_map[sid]["updatedAt"] = created_at.isoformat()
                sessions_map[sid]["relativeTime"] = _short_relative_time(created_at)

        sessions_map[sid]["messages"].append(
            {
                "id": f"u-{tid}",
                "role": "user",
                "content": str(row["query"]),
            }
        )

        saved_resp = row.get("response_json")
        if isinstance(saved_resp, str):
            try:
                saved_resp = json.loads(saved_resp)
            except Exception:
                saved_resp = None

        if isinstance(saved_resp, dict) and saved_resp.get("content"):
            sessions_map[sid]["messages"].append(saved_resp)
        else:
            perm = (
                "Level 2 • HITL Review Triggered"
                if int(row["permission_level"] or 1) >= 2
                else "Level 1 • Autonomous Read-Only"
            )
            fallback_text = (
                str(row["plan_summary"])
                if row.get("plan_summary")
                else f"Saved query `{row['query']}` ({row['status']})."
            )
            sessions_map[sid]["messages"].append(
                {
                    "id": tid,
                    "role": "assistant",
                    "permissionLevel": perm,
                    "content": fallback_text,
                    "tokensUsed": int(row["token_usage"] or 0),
                    "latencyMs": int(row["latency_ms"] or 0),
                    **({"linkedReviewId": tid} if int(row["permission_level"] or 1) >= 2 else {}),
                }
            )

    ordered = sorted(sessions_map.values(), key=lambda s: s["_sort_ts"], reverse=True)
    for item in ordered:
        item.pop("_sort_ts", None)
    return ordered


def load_repo_chat_history(repo_id: UUID, limit: int = 12) -> list[dict[str, Any]]:
    """Return flattened messages from the most recent chat session for backward compatibility."""
    sessions = load_repo_chat_sessions(repo_id=repo_id, limit=max(limit, 24))
    if not sessions:
        return []
    return list(sessions[0].get("messages") or [])
