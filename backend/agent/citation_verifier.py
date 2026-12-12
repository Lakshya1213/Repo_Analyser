"""Deterministic non-LLM Citation Verifier (Critical Guardrail, Section 5.2).

Validates every cited `file_path:start-end` against Supabase `source_files` and
`code_symbols` for the active `(repo_id, commit_sha)` snapshot. Any fabricated path
is stripped and any out-of-bounds line range is clamped automatically.
"""

import re
from typing import Any
from uuid import UUID

from core.postgres import get_pg_connection
from agent.models import VerifiedCitation

_CITATION_RE = re.compile(
    r"([A-Za-z0-9_.\-/\\]+\.[A-Za-z0-9_]+):(\d+)(?:\s*[-–—\u2011]\s*(\d+))?"
)


def load_snapshot_file_bounds(repo_id: UUID, commit_sha: str) -> dict[str, int]:
    """Load `{rel_path: line_count}` from Supabase `source_files` for exact verification."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT rel_path, GREATEST(line_count, 1) AS line_count
                FROM source_files
                WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE;
                """,
                (repo_id, commit_sha),
            )
            rows = cur.fetchall()
    return {row["rel_path"]: int(row["line_count"]) for row in rows}


def load_symbol_spans(repo_id: UUID) -> dict[str, tuple[str, int, int]]:
    """Load `{qualified_name_or_short: (rel_path, start_line, end_line)}` from `code_symbols`."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT cs.qualified_name, sf.rel_path, cs.start_line, cs.end_line
                FROM code_symbols cs
                JOIN source_files sf ON sf.id = cs.file_id
                WHERE cs.repo_id = %s;
                """,
                (repo_id,),
            )
            rows = cur.fetchall()
    spans: dict[str, tuple[str, int, int]] = {}
    for row in rows:
        qn = str(row["qualified_name"])
        span = (row["rel_path"], int(row["start_line"]), int(row["end_line"]))
        spans[qn] = span
        short = qn.split(".")[-1]
        spans.setdefault(short, span)
    return spans


def verify_and_sanitize_citations(
    answer_text: str,
    raw_citations: list[dict[str, Any]],
    file_bounds: dict[str, int],
    symbol_spans: dict[str, tuple[str, int, int]] | None = None,
) -> tuple[str, list[VerifiedCitation], list[str]]:
    """Verify citations against real snapshot bounds; strip fabricated paths and clamp lines.

    Returns `(sanitized_answer, verified_citations, stripped_warnings)`.
    """
    stripped: list[str] = []
    verified: list[VerifiedCitation] = []
    seen: set[tuple[str, int, int]] = set()
    sym_map = symbol_spans or {}

    def normalize_one(path_str: str, s_line: int, e_line: int, sym: str | None = None) -> VerifiedCitation | None:
        clean_path = path_str.replace("\\", "/").lstrip("./")
        if clean_path not in file_bounds:
            # Try suffix match if model omitted a leading subfolder
            suffix_matches = [p for p in file_bounds if p.endswith(f"/{clean_path}") or p == clean_path]
            if len(suffix_matches) == 1:
                clean_path = suffix_matches[0]
            else:
                return None

        max_lines = max(1, file_bounds[clean_path])
        s = max(1, min(int(s_line), max_lines))
        e = max(s, min(int(e_line), max_lines))

        if sym and sym in sym_map and sym_map[sym][0] == clean_path:
            _, sym_s, sym_e = sym_map[sym]
            if s > sym_e or e < sym_s:
                s, e = max(1, sym_s), min(max_lines, sym_e)

        return VerifiedCitation(file_path=clean_path, start_line=s, end_line=e, symbol=sym)

    for item in raw_citations:
        fp = str(item.get("filePath") or item.get("file_path") or "").strip()
        if not fp:
            continue
        s_val = int(item.get("startLine") or item.get("start_line") or 1)
        e_val = int(item.get("endLine") or item.get("end_line") or s_val)
        sym = item.get("symbol")
        vc = normalize_one(fp, s_val, e_val, str(sym) if sym else None)
        if vc is None:
            stripped.append(f"Stripped unverified path: {fp}")
            continue
        key = (vc.file_path, vc.start_line, vc.end_line)
        if key not in seen:
            seen.add(key)
            verified.append(vc)

    # Also scan markdown text for inline `path:start-end` citations
    def _replace_inline(match: re.Match) -> str:
        raw_p, raw_s, raw_e = match.group(1), int(match.group(2)), int(match.group(3) or match.group(2))
        vc = normalize_one(raw_p, raw_s, raw_e)
        if vc is None:
            stripped.append(f"Stripped inline unverified citation: {match.group(0)}")
            return f"`{raw_p}` (unverified line range removed)"
        key = (vc.file_path, vc.start_line, vc.end_line)
        if key not in seen:
            seen.add(key)
            verified.append(vc)
        return f"{vc.file_path}:{vc.start_line}-{vc.end_line}"

    sanitized_answer = _CITATION_RE.sub(_replace_inline, answer_text)
    return sanitized_answer, verified, stripped
