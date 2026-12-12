"""Phase 3 Stage 2: Code-aware BM25 lexical search + Supabase pg_trgm identifier matching."""

import re
from typing import Any
from uuid import UUID

from rank_bm25 import BM25Okapi

from core.postgres import get_pg_connection

_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def tokenize_code(text: str) -> list[str]:
    """Tokenize code/identifiers preserving both exact symbols and split sub-tokens."""
    raw_tokens = _TOKEN_RE.findall(text)
    tokens: list[str] = []
    for tok in raw_tokens:
        lower = tok.lower()
        tokens.append(lower)
        # Split snake_case and CamelCase parts while keeping original identifier
        if "_" in tok:
            for part in tok.split("_"):
                if part:
                    tokens.append(part.lower())
        camel_split = _CAMEL_RE.sub(" ", tok).split()
        if len(camel_split) > 1:
            for part in camel_split:
                tokens.append(part.lower())
    return tokens


def bm25_search(
    chunks: list[dict[str, Any]],
    query: str,
    top_k: int = 20,
) -> list[tuple[int, float]]:
    """Run BM25Okapi over tokenized chunk texts + file/symbol headers."""
    if not chunks:
        return []
    query_tokens = tokenize_code(query)
    if not query_tokens:
        return []

    corpus = [
        tokenize_code(
            f"{ch.get('rel_path', '')} {ch.get('qualified_name', '')} {ch.get('text', '')}"
        )
        for ch in chunks
    ]
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(query_tokens)

    ranked = sorted(
        (
            (int(ch.get("faiss_vector_id", idx)), float(score))
            for idx, (ch, score) in enumerate(zip(chunks, scores))
            if float(score) > 0.0
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    return ranked[:top_k]


def pg_trgm_symbol_search(
    repo_id: UUID,
    query: str,
    top_k: int = 15,
) -> list[dict[str, Any]]:
    """Query Supabase code_symbols & source_files using pg_trgm similarity and ILIKE."""
    tokens = [t for t in _TOKEN_RE.findall(query) if len(t) >= 3]
    if not tokens:
        return []
    # Prefer identifier-like tokens (underscore or CamelCase or longest tokens)
    candidates = sorted(
        set(tokens),
        key=lambda t: ("_" in t or any(c.isupper() for c in t[1:]), len(t)),
        reverse=True,
    )[:5]

    hits: list[dict[str, Any]] = []
    seen_qnames: set[str] = set()
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            for term in candidates:
                cur.execute(
                    """
                    SELECT
                        cs.qualified_name,
                        sf.rel_path,
                        cs.start_line,
                        cs.end_line,
                        similarity(cs.qualified_name, %s) AS sim
                    FROM code_symbols cs
                    JOIN source_files sf ON sf.id = cs.file_id
                    WHERE cs.repo_id = %s
                      AND (cs.qualified_name ILIKE %s OR cs.qualified_name %% %s)
                    ORDER BY sim DESC, (cs.symbol_type <> 'module') DESC
                    LIMIT %s;
                    """,
                    (term, repo_id, f"%{term}%", term, top_k),
                )
                for row in cur.fetchall():
                    qn = row["qualified_name"]
                    if qn in seen_qnames:
                        continue
                    seen_qnames.add(qn)
                    hits.append(
                        {
                            "qualified_name": qn,
                            "rel_path": row["rel_path"],
                            "start_line": int(row["start_line"]),
                            "end_line": int(row["end_line"]),
                            "score": float(row["sim"] or 0.5),
                        }
                    )
    hits.sort(key=lambda h: h["score"], reverse=True)
    return hits[:top_k]
