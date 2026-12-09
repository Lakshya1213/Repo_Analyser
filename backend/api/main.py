"""FastAPI server exposing live Auth, Phase 1 Repository Ingestion, SSE Job Streams, and Source Files."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
from typing import Optional
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from api.auth import authenticate_user, register_user  # noqa: E402
from core.config import get_settings  # noqa: E402
from core.mongo import check_mongo_health, close_mongo_client  # noqa: E402
from core.postgres import check_postgres_health, close_pg_pool, get_pg_connection  # noqa: E402
from ingestion.filter_engine import read_text_safe  # noqa: E402
from ingestion.models import IngestionError, InvalidGitHubUrlError, RepoGuardrailError  # noqa: E402
from ingestion.pipeline import PreparedIngestion, execute_ingestion_job, prepare_ingestion_job  # noqa: E402
from ingestion.repository_store import create_indexing_job  # noqa: E402
from parser_graph.graph_engine import detect_cycles, rank_hubs, reverse_bfs  # noqa: E402
from parser_graph.store import load_graph_snapshot_from_mongo  # noqa: E402
from scripts.migrate import apply_postgres_migrations  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    apply_postgres_migrations()
    yield
    close_pg_pool()
    close_mongo_client()


app = FastAPI(title="RepoMind API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str = "Developer"
    githubHandle: Optional[str] = None


class ConnectRepoRequest(BaseModel):
    githubUrl: str = Field(..., min_length=5)
    branch: Optional[str] = None
    githubToken: Optional[str] = None


def _format_relative_time(dt: Optional[datetime]) -> str:
    if not dt:
        return "Just now"
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "Just now"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


def _map_module_group(rel_path: str) -> str:
    lower = rel_path.lower()
    if "test" in lower:
        return "tests"
    if "auth" in lower or "login" in lower or "jwt" in lower or "security" in lower:
        return "auth"
    if "user" in lower or "account" in lower:
        return "users"
    if "pay" in lower or "billing" in lower or "checkout" in lower:
        return "payments"
    return "core"


def _map_ui_stage(stage: str) -> str:
    if stage == "parsing":
        return "parsing_ast"
    if stage == "graph_building":
        return "building_graph"
    return stage


def _map_repo_row(row: dict) -> dict:
    head_sha = row.get("head_commit_sha") or ""
    raw_status = row.get("status") or "pending"
    ui_status = "ready" if raw_status == "indexed" else raw_status
    dominant_lang = row.get("dominant_language") or "python"
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "owner": row["owner"],
        "githubUrl": row["github_url"],
        "branch": row["default_branch"],
        "commitSha": head_sha[:7] if head_sha else "pending",
        "language": dominant_lang.capitalize(),
        "filesCount": int(row.get("files_count") or 0),
        "symbolsCount": int(row.get("symbols_count") or 0),
        "status": ui_status,
        "lastSyncedAt": _format_relative_time(row.get("updated_at")),
    }


def _fetch_repo_by_id(repo_id: UUID) -> Optional[dict]:
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    r.id,
                    r.github_url,
                    r.owner,
                    r.name,
                    r.default_branch,
                    r.head_commit_sha,
                    r.status,
                    r.updated_at,
                    COALESCE((
                        SELECT COUNT(*)
                        FROM source_files sf
                        WHERE sf.repo_id = r.id AND sf.commit_sha = r.head_commit_sha AND sf.is_ignored = FALSE
                    ), 0) AS files_count,
                    COALESCE((
                        SELECT COUNT(*)
                        FROM code_symbols cs
                        WHERE cs.repo_id = r.id
                    ), 0) AS symbols_count,
                    (
                        SELECT sf.language
                        FROM source_files sf
                        WHERE sf.repo_id = r.id AND sf.commit_sha = r.head_commit_sha AND sf.is_ignored = FALSE
                        GROUP BY sf.language
                        ORDER BY COUNT(*) DESC
                        LIMIT 1
                    ) AS dominant_language
                FROM repositories r
                WHERE r.id = %s;
                """,
                (repo_id,),
            )
            row = cur.fetchone()
    return _map_repo_row(row) if row else None


def _run_job_in_background(
    prepared: PreparedIngestion, github_token_override: Optional[str] = None
) -> None:
    try:
        execute_ingestion_job(prepared, github_token_override=github_token_override)
    except Exception:
        # Failure state and message are already persisted in indexing_jobs by execute_ingestion_job.
        pass


@app.get("/api/health")
def health():
    pg = check_postgres_health()
    mongo = check_mongo_health()
    return {"status": "ok", "postgres": pg, "mongo": mongo}


@app.post("/api/auth/register")
def api_register(payload: RegisterRequest):
    try:
        return register_user(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            role=payload.role,
            github_handle=payload.githubHandle,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/auth/login")
def api_login(payload: LoginRequest):
    try:
        return authenticate_user(email=payload.email, password=payload.password)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@app.get("/api/repos")
def api_list_repos():
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    r.id,
                    r.github_url,
                    r.owner,
                    r.name,
                    r.default_branch,
                    r.head_commit_sha,
                    r.status,
                    r.updated_at,
                    COALESCE((
                        SELECT COUNT(*)
                        FROM source_files sf
                        WHERE sf.repo_id = r.id AND sf.commit_sha = r.head_commit_sha AND sf.is_ignored = FALSE
                    ), 0) AS files_count,
                    COALESCE((
                        SELECT COUNT(*)
                        FROM code_symbols cs
                        WHERE cs.repo_id = r.id
                    ), 0) AS symbols_count,
                    (
                        SELECT sf.language
                        FROM source_files sf
                        WHERE sf.repo_id = r.id AND sf.commit_sha = r.head_commit_sha AND sf.is_ignored = FALSE
                        GROUP BY sf.language
                        ORDER BY COUNT(*) DESC
                        LIMIT 1
                    ) AS dominant_language
                FROM repositories r
                ORDER BY r.updated_at DESC;
                """
            )
            rows = cur.fetchall()
    return [_map_repo_row(r) for r in rows]


@app.post("/api/repos")
def api_connect_repo(payload: ConnectRepoRequest):
    try:
        prepared = prepare_ingestion_job(
            github_url=payload.githubUrl,
            github_token_override=payload.githubToken,
            branch_override=payload.branch,
        )
    except (InvalidGitHubUrlError, RepoGuardrailError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    worker = threading.Thread(
        target=_run_job_in_background,
        args=(prepared, payload.githubToken),
        daemon=True,
    )
    worker.start()

    repo = _fetch_repo_by_id(prepared.repo_id)
    return {
        "repoId": str(prepared.repo_id),
        "jobId": str(prepared.job_id),
        "repository": repo,
    }


@app.post("/api/repos/{repo_id}/sync")
def api_sync_repo(repo_id: UUID):
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, github_url, owner, name, default_branch, head_commit_sha
                FROM repositories
                WHERE id = %s;
                """,
                (repo_id,),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Repository not found.")

    job_id = create_indexing_job(repo_id=repo_id, stage="pending")
    prepared = PreparedIngestion(
        repo_id=repo_id,
        job_id=job_id,
        owner=row["owner"],
        name=row["name"],
        canonical_url=row["github_url"],
        default_branch=row["default_branch"],
        previous_commit_sha=row["head_commit_sha"],
    )
    worker = threading.Thread(target=_run_job_in_background, args=(prepared, None), daemon=True)
    worker.start()
    return {"repoId": str(repo_id), "jobId": str(job_id)}


@app.get("/api/jobs/{job_id}/stream")
async def api_stream_job(job_id: UUID):
    async def event_generator():
        last_payload = None
        while True:
            with get_pg_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, repo_id, commit_sha, stage, progress_pct, files_total, files_done, error_message
                        FROM indexing_jobs
                        WHERE id = %s;
                        """,
                        (job_id,),
                    )
                    job = cur.fetchone()

            if not job:
                err_data = json.dumps({"stage": "failed", "progressPct": 0, "errorMessage": "Job not found"})
                yield f"data: {err_data}\n\n"
                return

            repo = _fetch_repo_by_id(job["repo_id"])
            payload = {
                "jobId": str(job["id"]),
                "repoId": str(job["repo_id"]),
                "stage": _map_ui_stage(job["stage"]),
                "progressPct": float(job["progress_pct"]),
                "filesTotal": int(job["files_total"] or 0),
                "errorMessage": job["error_message"],
                "repository": repo,
            }
            encoded = json.dumps(payload)
            if encoded != last_payload:
                yield f"data: {encoded}\n\n"
                last_payload = encoded

            if job["stage"] in {"ready", "failed"}:
                return

            await asyncio.sleep(0.35)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/repos/{repo_id}/files")
def api_list_repo_files(repo_id: UUID, limit: int = 250):
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT head_commit_sha
                FROM repositories
                WHERE id = %s;
                """,
                (repo_id,),
            )
            repo_row = cur.fetchone()
            if not repo_row:
                raise HTTPException(status_code=404, detail="Repository not found.")
            commit_sha = repo_row["head_commit_sha"]
            if not commit_sha:
                return []

            cur.execute(
                """
                SELECT rel_path, language, line_count, sha256_hash
                FROM source_files
                WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE
                ORDER BY (language = 'python') DESC, rel_path ASC
                LIMIT %s;
                """,
                (repo_id, commit_sha, max(1, min(limit, 500))),
            )
            rows = cur.fetchall()

    settings = get_settings()
    snapshot_root = (settings.resolved_workspace_dir() / str(repo_id) / commit_sha).resolve()
    result = []
    for r in rows:
        rel_path = r["rel_path"]
        content = "// Snapshot file not present on local disk"
        if snapshot_root.exists():
            candidate = (snapshot_root / rel_path).resolve()
            if candidate.is_relative_to(snapshot_root) and candidate.is_file():
                content = read_text_safe(candidate.read_bytes())

        result.append(
            {
                "path": rel_path,
                "language": r["language"] or "other",
                "lines": int(r["line_count"] or 0),
                "sha256": f"sha256:{r['sha256_hash'][:12]}",
                "moduleGroup": _map_module_group(rel_path),
                "content": content,
            }
        )
    return result


@app.get("/api/repos/{repo_id}/symbols")
def api_list_repo_symbols(repo_id: UUID, limit: int = 250):
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    cs.id,
                    cs.symbol_type,
                    cs.qualified_name,
                    cs.signature,
                    cs.start_line,
                    cs.end_line,
                    sf.rel_path,
                    COALESCE((
                        SELECT COUNT(*)
                        FROM dependency_edges de
                        WHERE de.target_symbol_id = cs.id
                    ), 0) AS in_degree
                FROM code_symbols cs
                JOIN source_files sf ON sf.id = cs.file_id
                WHERE cs.repo_id = %s
                  AND cs.symbol_type IN ('function', 'class', 'method')
                ORDER BY in_degree DESC, sf.rel_path ASC, cs.start_line ASC
                LIMIT %s;
                """,
                (repo_id, max(1, min(limit, 500))),
            )
            rows = cur.fetchall()

    return [
        {
            "id": str(r["id"]),
            "name": r["qualified_name"].split(".")[-1],
            "qualifiedName": r["qualified_name"],
            "type": r["symbol_type"],
            "filePath": r["rel_path"],
            "startLine": int(r["start_line"]),
            "endLine": int(r["end_line"]),
            "signature": r["signature"] or r["qualified_name"],
            "inDegree": int(r["in_degree"] or 0),
        }
        for r in rows
    ]


@app.get("/api/repos/{repo_id}/graph")
def api_get_repo_graph(repo_id: UUID, max_nodes: int = 40):
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT head_commit_sha FROM repositories WHERE id = %s;", (repo_id,))
            repo_row = cur.fetchone()
    if not repo_row:
        raise HTTPException(status_code=404, detail="Repository not found.")
    commit_sha = repo_row["head_commit_sha"]
    if not commit_sha:
        return {"nodes": [], "edges": []}

    graph = load_graph_snapshot_from_mongo(repo_id, commit_sha)
    if graph is None or graph.number_of_nodes() == 0:
        return {"nodes": [], "edges": []}

    cycles = detect_cycles(graph)
    cycle_nodes = {n for cyc in cycles for n in cyc}
    hubs = rank_hubs(graph, top_k=max(10, min(max_nodes, 60)))
    top_hub_name = hubs[0]["qualified_name"] if hubs else None

    # Select top symbol hubs + connected callers/callees + file nodes, capped for crisp UI rendering
    selected_ids: list[str] = []
    seen: set[str] = set()
    for hub in hubs:
        if len(selected_ids) >= max_nodes:
            break
        qn = hub["qualified_name"]
        if qn not in seen:
            seen.add(qn)
            selected_ids.append(qn)
        for u, v, _data in list(graph.in_edges(qn, data=True))[:4] + list(graph.out_edges(qn, data=True))[:4]:
            for neighbor in (u, v):
                if len(selected_ids) >= max_nodes:
                    break
                if neighbor not in seen and graph.nodes[neighbor].get("symbol_type") != "module":
                    seen.add(neighbor)
                    selected_ids.append(neighbor)

    # Fallback to module nodes if repository had only module-level imports
    if not selected_ids:
        for node, attrs in graph.nodes(data=True):
            if len(selected_ids) >= max_nodes:
                break
            seen.add(node)
            selected_ids.append(node)

    nodes_out = []
    for qn in selected_ids:
        attrs = graph.nodes[qn]
        fpath = attrs.get("file_path", "")
        sym_type = attrs.get("symbol_type", "function")
        ui_sym_type = "test" if "test" in fpath.lower() else ("file" if sym_type == "module" else "function")
        nodes_out.append(
            {
                "id": qn,
                "label": attrs.get("name", qn.split(".")[-1]),
                "filePath": fpath,
                "moduleGroup": _map_module_group(fpath),
                "symbolType": ui_sym_type,
                "inDegree": int(graph.in_degree(qn)),
                "isTarget": qn == top_hub_name,
                "isCycle": qn in cycle_nodes,
            }
        )

    edges_out = []
    seen_edges: set[tuple[str, str, str]] = set()
    for idx, (u, v, data) in enumerate(graph.edges(data=True)):
        if u in seen and v in seen:
            etype = data.get("edge_type", "CALLS")
            if etype == "INHERITS":
                etype = "CALLS"
            key = (u, v, etype)
            if key in seen_edges:
                continue
            seen_edges.add(key)
            edges_out.append(
                {
                    "id": f"e-{idx}",
                    "source": u,
                    "target": v,
                    "edgeType": "TESTS" if "test" in graph.nodes[u].get("file_path", "").lower() else etype,
                    "isCycle": u in cycle_nodes and v in cycle_nodes,
                }
            )

    return {"nodes": nodes_out, "edges": edges_out}


@app.get("/api/repos/{repo_id}/impact")
def api_get_repo_impact(repo_id: UUID, target: Optional[str] = None, depth: int = 2):
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT head_commit_sha FROM repositories WHERE id = %s;", (repo_id,))
            repo_row = cur.fetchone()
    if not repo_row or not repo_row["head_commit_sha"]:
        raise HTTPException(status_code=404, detail="Indexed repository snapshot not found.")

    commit_sha = repo_row["head_commit_sha"]
    graph = load_graph_snapshot_from_mongo(repo_id, commit_sha)
    if graph is None or graph.number_of_nodes() == 0:
        return None

    hubs = rank_hubs(graph, top_k=10)
    cycles = detect_cycles(graph)
    chosen = target if (target and target in graph) else (hubs[0]["qualified_name"] if hubs else None)
    if not chosen:
        return None

    upstream = reverse_bfs(graph, chosen, depth=depth)
    target_attrs = graph.nodes[chosen]
    risk = "Critical" if len(upstream) >= 10 else ("Medium-High" if len(upstream) >= 3 else "Low")

    return {
        "targetSymbol": target_attrs.get("name", chosen.split(".")[-1]),
        "targetFile": target_attrs.get("file_path", ""),
        "riskLevel": risk,
        "affectedFiles": [
            {
                "filePath": h["file_path"],
                "callSiteLine": int(h["call_line"] or 1),
                "reason": f"{h['qualified_name']} ({h['edge_type']}, confidence={h['confidence']})",
                "hopDepth": int(h["hop_depth"]),
            }
            for h in upstream[:20]
        ],
        "circularDependencies": [" <-> ".join(c) for c in cycles[:10]],
        "architecturalHubs": [
            {
                "symbol": h["qualified_name"],
                "filePath": h["file_path"],
                "callers": int(h["in_degree"]),
            }
            for h in hubs[:6]
        ],
    }
