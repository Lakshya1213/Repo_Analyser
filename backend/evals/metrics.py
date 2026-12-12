"""Quantitative evaluation metrics for Retrieval, Graph/Impact F1, Citation Validity, and Latency."""

from dataclasses import dataclass, field
import math
from typing import Any, Iterable, Optional

from agent.citation_verifier import verify_and_sanitize_citations


@dataclass(frozen=True)
class EvalCaseResult:
    case_id: str
    category: str
    passed: bool
    score: float
    details: dict[str, Any] = field(default_factory=dict)


def compute_recall_at_k(
    retrieved_items: list[str],
    expected_items: Iterable[str],
    k: int = 5,
) -> float:
    """Return 1.0 if any expected item appears in the top-k retrieved items (hit@k), else 0.0."""
    expected = {e.replace("\\", "/").lstrip("./") for e in expected_items if e}
    if not expected:
        return 1.0
    top_k = [r.replace("\\", "/").lstrip("./") for r in retrieved_items[:k]]
    return 1.0 if any(item in expected for item in top_k) else 0.0


def compute_precision_recall_f1(
    predicted: Iterable[str],
    ground_truth: Iterable[str],
) -> dict[str, float]:
    """Compute exact set-based Precision, Recall, and F1 score."""
    pred_set = {p.strip() for p in predicted if p and p.strip()}
    gt_set = {g.strip() for g in ground_truth if g and g.strip()}
    if not pred_set and not gt_set:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    if not pred_set or not gt_set:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    tp = len(pred_set & gt_set)
    precision = tp / len(pred_set)
    recall = tp / len(gt_set)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def evaluate_citation_validity(
    raw_answers_and_citations: list[dict[str, Any]],
    file_bounds: dict[str, int],
    symbol_spans: Optional[list[tuple[str, int, int]]] = None,
) -> dict[str, Any]:
    """Verify deterministic citation sanitizer strips 100% of invalid paths and clamps bounds."""
    total_post_citations = 0
    valid_post_citations = 0
    total_stripped = 0

    for item in raw_answers_and_citations:
        answer_text = str(item.get("answer", ""))
        raw_cits = list(item.get("citations") or [])
        _, verified, stripped = verify_and_sanitize_citations(
            answer_text=answer_text,
            raw_citations=raw_cits,
            file_bounds=file_bounds,
            symbol_spans=symbol_spans,
        )
        total_stripped += len(stripped)
        for vc in verified:
            total_post_citations += 1
            max_lines = file_bounds.get(vc.file_path, 0)
            if 1 <= vc.start_line <= vc.end_line <= max_lines:
                valid_post_citations += 1

    validity_rate = (
        round(valid_post_citations / total_post_citations, 4)
        if total_post_citations > 0
        else 1.0
    )
    return {
        "totalVerifiedCitations": total_post_citations,
        "validPostGuardrailCitations": valid_post_citations,
        "strippedHallucinatedOrOob": total_stripped,
        "citationValidityRate": validity_rate,
    }


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


def summarize_efficiency(
    latencies_ms: list[float],
    step_counts: list[int],
    token_counts: list[int],
) -> dict[str, Any]:
    """Compute p50/p95 latency, mean steps, and mean token usage."""
    s_lat = sorted(float(x) for x in latencies_ms)
    return {
        "samples": len(s_lat),
        "p50LatencyMs": _percentile(s_lat, 0.50),
        "p95LatencyMs": _percentile(s_lat, 0.95),
        "avgSteps": round(sum(step_counts) / len(step_counts), 2) if step_counts else 0.0,
        "avgTokens": round(sum(token_counts) / len(token_counts), 1) if token_counts else 0.0,
    }
