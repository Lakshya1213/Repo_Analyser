"""End-to-end Phase 6 Quantitative Evaluation Suite for RepoMind."""

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any, Optional
from uuid import UUID

from agent.citation_verifier import load_snapshot_file_bounds, load_symbol_spans
from core.config import get_settings
from core.mongo import get_mongo_db
from core.postgres import get_pg_connection
from evals.metrics import (
    compute_precision_recall_f1,
    compute_recall_at_k,
    evaluate_citation_validity,
    summarize_efficiency,
)
from parser_graph.graph_engine import detect_cycles, rank_hubs, reverse_bfs
from parser_graph.store import load_graph_snapshot_from_mongo
from retrieval.hybrid_search import _load_graph_from_supabase, hybrid_search_repository


def _report_file_path() -> Path:
    settings = get_settings()
    eval_dir = settings.resolved_workspace_dir().parent / "evals"
    eval_dir.mkdir(parents=True, exist_ok=True)
    return eval_dir / "latest_report.json"


def _build_dynamic_retrieval_cases(repo_id: UUID, commit_sha: str, limit: int = 12) -> list[dict[str, Any]]:
    """Build grounded retrieval benchmark cases from indexed symbols and files."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT sf.rel_path, cs.qualified_name, cs.symbol_type, cs.signature, cs.docstring
                FROM code_symbols cs
                JOIN source_files sf ON sf.id = cs.file_id
                WHERE cs.repo_id = %s AND sf.commit_sha = %s
                  AND cs.symbol_type IN ('function', 'class', 'method')
                ORDER BY (cs.end_line - cs.start_line) DESC
                LIMIT %s;
                """,
                (repo_id, commit_sha, limit),
            )
            sym_rows = cur.fetchall()

    cases: list[dict[str, Any]] = []
    seen_queries: set[str] = set()
    for idx, row in enumerate(sym_rows):
        short_name = str(row["qualified_name"]).split(".")[-1]
        rel_path = str(row["rel_path"])
        if not short_name or short_name in {"<module>", "anonymous"}:
            continue

        # Mix exact symbol lookups and conceptual natural-language queries
        if idx % 2 == 0:
            query = f"Where is {short_name} implemented and defined?"
        else:
            doc = str(row.get("docstring") or "").strip()
            if doc:
                query = doc[:110]
            else:
                stem = Path(rel_path).stem.replace("_", " ").replace("-", " ")
                query = f"{stem} {short_name} implementation"

        if query in seen_queries:
            continue
        seen_queries.add(query)
        cases.append(
            {
                "id": f"ret-{len(cases) + 1}",
                "query": query,
                "expectedPath": rel_path,
                "symbol": row["qualified_name"],
            }
        )

    if len(cases) < 4:
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT rel_path, language
                    FROM source_files
                    WHERE repo_id = %s AND commit_sha = %s
                    ORDER BY line_count DESC
                    LIMIT 8;
                    """,
                    (repo_id, commit_sha),
                )
                file_rows = cur.fetchall()
        for row in file_rows:
            rel_path = str(row["rel_path"])
            stem = Path(rel_path).stem.replace("_", " ").replace("-", " ")
            query = f"configuration or source code in {stem} ({row.get('language') or 'file'})"
            if query in seen_queries:
                continue
            seen_queries.add(query)
            cases.append({"id": f"ret-{len(cases) + 1}", "query": query, "expectedPath": rel_path})

    return cases[:limit]


def run_repository_eval(repo_id: Optional[UUID] = None) -> dict[str, Any]:
    """Run quantitative Recall@5/@10, Impact F1, Citation Validity, and Efficiency benchmarks."""
    started = time.perf_counter()

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            if repo_id:
                cur.execute(
                    """
                    SELECT id, owner, name, head_commit_sha
                    FROM repositories
                    WHERE id = %s AND head_commit_sha IS NOT NULL;
                    """,
                    (repo_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT id, owner, name, head_commit_sha
                    FROM repositories
                    WHERE head_commit_sha IS NOT NULL
                    ORDER BY updated_at DESC
                    LIMIT 1;
                    """
                )
            repo = cur.fetchone()

    if not repo:
        raise ValueError("No indexed repository available to evaluate.")

    target_repo_id = UUID(str(repo["id"]))
    commit_sha = str(repo["head_commit_sha"])
    repo_label = f"{repo['owner']}/{repo['name']}"

    # 1. Retrieval Recall@5 / Recall@10
    retrieval_cases = _build_dynamic_retrieval_cases(target_repo_id, commit_sha, limit=12)
    recall5_scores: list[float] = []
    recall10_scores: list[float] = []
    retrieval_latencies_ms: list[float] = []
    case_details: list[dict[str, Any]] = []

    for case in retrieval_cases:
        t0 = time.perf_counter()
        res = hybrid_search_repository(
            repo_id=target_repo_id,
            query=case["query"],
            top_k=10,
            commit_sha=commit_sha,
        )
        lat_ms = (time.perf_counter() - t0) * 1000
        retrieval_latencies_ms.append(lat_ms)
        retrieved_paths = [h.rel_path for h in res.hits]
        r5 = compute_recall_at_k(retrieved_paths, [case["expectedPath"]], k=5)
        r10 = compute_recall_at_k(retrieved_paths, [case["expectedPath"]], k=10)
        recall5_scores.append(r5)
        recall10_scores.append(r10)
        case_details.append(
            {
                "id": case["id"],
                "query": case["query"],
                "expectedPath": case["expectedPath"],
                "hitAt5": bool(r5),
                "hitAt10": bool(r10),
                "topHits": retrieved_paths[:5],
                "latencyMs": round(lat_ms, 1),
            }
        )

    recall_at_5 = round(sum(recall5_scores) / len(recall5_scores), 4) if recall5_scores else 1.0
    recall_at_10 = round(sum(recall10_scores) / len(recall10_scores), 4) if recall10_scores else 1.0

    # 2. Dependency Graph & Impact Prediction F1 vs PostgreSQL dependency_edges ground truth
    try:
        graph = load_graph_snapshot_from_mongo(target_repo_id, commit_sha)
    except Exception:
        graph = None
    if graph is None or graph.number_of_nodes() == 0:
        graph = _load_graph_from_supabase(target_repo_id)

    hubs = rank_hubs(graph, top_k=5) if graph.number_of_nodes() > 0 else []
    cycles = detect_cycles(graph) if graph.number_of_nodes() > 0 else []

    impact_f1_summary = {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    if hubs:
        top_hub_qname = hubs[0]["qualified_name"]
        upstream_hits = reverse_bfs(graph, top_hub_qname, depth=1)
        predicted_callers = [h["qualified_name"] for h in upstream_hits]

        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT src.qualified_name
                    FROM dependency_edges de
                    JOIN code_symbols src ON src.id = de.source_symbol_id
                    JOIN code_symbols tgt ON tgt.id = de.target_symbol_id
                    WHERE de.repo_id = %s AND tgt.qualified_name = %s;
                    """,
                    (target_repo_id, top_hub_qname),
                )
                gt_rows = cur.fetchall()
        gt_callers = [str(r["qualified_name"]) for r in gt_rows]
        impact_f1_summary = compute_precision_recall_f1(predicted_callers, gt_callers)

    # 3. Citation Validity Rate (including adversarial fake/OOB citations)
    file_bounds = load_snapshot_file_bounds(target_repo_id, commit_sha)
    symbol_spans = load_symbol_spans(target_repo_id)
    sample_real_files = list(file_bounds.items())[:3]
    citation_probes: list[dict[str, Any]] = []
    for fpath, line_cnt in sample_real_files:
        citation_probes.append(
            {
                "answer": f"Inspect {fpath}:1-{line_cnt + 200} and phantom/hallucinated.py:1-20.",
                "citations": [
                    {"filePath": fpath, "startLine": 1, "endLine": line_cnt + 200},
                    {"filePath": "phantom/hallucinated.py", "startLine": 1, "endLine": 20},
                ],
            }
        )
    citation_eval = evaluate_citation_validity(citation_probes, file_bounds, symbol_spans)

    # 4. Agent Efficiency & HITL Workflow Telemetry
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT latency_ms, token_usage
                FROM investigation_threads
                WHERE repo_id = %s AND latency_ms > 0
                ORDER BY created_at DESC
                LIMIT 30;
                """,
                (target_repo_id,),
            )
            thread_rows = cur.fetchall()
            cur.execute(
                """
                SELECT rr.gate_level, rr.decision, rr.test_report_json
                FROM review_requests rr
                JOIN investigation_threads it ON it.thread_id = rr.thread_id
                WHERE it.repo_id = %s;
                """,
                (target_repo_id,),
            )
            review_rows = cur.fetchall()

    latencies = [float(r["latency_ms"]) for r in thread_rows]
    tokens = [int(r["token_usage"] or 0) for r in thread_rows]
    efficiency = summarize_efficiency(latencies, step_counts=[], token_counts=tokens)

    total_reviews = len(review_rows)
    approved_reviews = sum(1 for r in review_rows if r["decision"] == "approve")
    sandbox_zero_fail = 0
    for r in review_rows:
        tr = r.get("test_report_json") or {}
        if isinstance(tr, str):
            tr = json.loads(tr)
        if int(tr.get("pytestFailed", 0)) == 0 and int(tr.get("ruffIssues", 0)) == 0:
            sandbox_zero_fail += 1

    report = {
        "repoId": str(target_repo_id),
        "repository": repo_label,
        "commitSha": commit_sha,
        "evaluatedAt": datetime.now(timezone.utc).isoformat(),
        "durationSec": round(time.perf_counter() - started, 2),
        "metrics": {
            "retrievalRecallAt5": recall_at_5,
            "retrievalRecallAt10": recall_at_10,
            "retrievalCasesCount": len(retrieval_cases),
            "retrievalAvgLatencyMs": (
                round(sum(retrieval_latencies_ms) / len(retrieval_latencies_ms), 1)
                if retrieval_latencies_ms
                else 0.0
            ),
            "impactPredictionF1": impact_f1_summary["f1"],
            "impactPrecision": impact_f1_summary["precision"],
            "impactRecall": impact_f1_summary["recall"],
            "citationValidityRate": citation_eval["citationValidityRate"],
            "strippedHallucinatedCitations": citation_eval["strippedHallucinatedOrOob"],
            "graphNodes": graph.number_of_nodes(),
            "graphEdges": graph.number_of_edges(),
            "circularDependencyCycles": len(cycles),
            "efficiency": efficiency,
            "hitlMetrics": {
                "totalReviews": total_reviews,
                "approvedCount": approved_reviews,
                "sandboxCleanPassRate": (
                    round(sandbox_zero_fail / total_reviews, 4) if total_reviews > 0 else 1.0
                ),
            },
        },
        "cases": case_details,
    }

    _report_file_path().write_text(json.dumps(report, indent=2), encoding="utf-8")
    try:
        get_mongo_db()["eval_reports"].insert_one({**report})
    except Exception:
        pass
    return report


def load_latest_eval_report() -> Optional[dict[str, Any]]:
    path = _report_file_path()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None
