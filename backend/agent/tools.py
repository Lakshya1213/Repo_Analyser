"""Narrow, deterministic read-only tool suite for the Level 1 LangGraph agent.

Security & Token Guardrails (Section 5.1 & 8.2):
  - Zero shell access or whole-file dumps
  - read_code_range capped at 150 lines/call with path-traversal protection
  - Duplicate range reads blocked via visited_ranges
  - Retrieved code wrapped in explicit <untrusted_repo_code> XML delimiters
"""

import json
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from langchain_core.tools import StructuredTool
import networkx as nx
from pydantic import BaseModel, Field, model_validator

from core.config import get_settings
from core.postgres import get_pg_connection
from ingestion.filter_engine import read_text_safe
from parser_graph.graph_engine import (
    detect_cycles as nx_detect_cycles,
    forward_bfs,
    reverse_bfs,
    shortest_call_path,
)
from parser_graph.store import load_graph_snapshot_from_mongo
from retrieval.hybrid_search import _load_graph_from_supabase, hybrid_search_repository

MAX_READ_LINES = 150


class SearchCodeInput(BaseModel):
    query: str = Field(..., description="Semantic or exact-symbol search query")
    top_k: int = Field(default=4, ge=1, le=8, description="Number of hybrid hits to return")


class LookupSymbolInput(BaseModel):
    symbol_name: str = Field(..., description="Function, class, method, or qualified symbol name")


class ReadCodeRangeInput(BaseModel):
    file_path: str = Field(..., description="Repository-relative file path")
    start: int = Field(default=1, ge=1, description="1-based start line (defaults to 1)")
    end: int = Field(
        default=80,
        ge=1,
        description="1-based end line (defaults to 80; capped at 150 lines from start)",
    )

    @model_validator(mode="before")
    @classmethod
    def _normalize_line_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            patched = dict(data)
            if "start" not in patched and "start_line" in patched:
                patched["start"] = patched["start_line"]
            if "end" not in patched and "end_line" in patched:
                patched["end"] = patched["end_line"]
            return patched
        return data


class GetDependenciesInput(BaseModel):
    target: str = Field(..., description="Symbol name or qualified_name to inspect")
    direction: str = Field(
        default="both",
        description="Direction: 'upstream' (callers), 'downstream' (callees), or 'both'",
    )
    depth: int = Field(default=2, ge=1, le=3, description="Traversal hop depth (1-3)")


class FindCallPathInput(BaseModel):
    source_sym: str = Field(..., description="Starting symbol name or qualified_name")
    target_sym: str = Field(..., description="Destination symbol name or qualified_name")


class DetectCyclesInput(BaseModel):
    scope_path: Optional[str] = Field(
        default=None, description="Optional folder prefix to filter circular imports"
    )


class ListDirectoryInput(BaseModel):
    rel_path: str = Field(
        default="", description="Optional relative folder path (empty string lists repo root)"
    )


class RepoToolContext:
    """Stateful execution context for one investigation thread."""

    def __init__(self, repo_id: UUID, commit_sha: str) -> None:
        self.repo_id = repo_id
        self.commit_sha = commit_sha
        self.visited_ranges: set[tuple[str, int, int]] = set()
        self.evidence_ledger: list[dict[str, Any]] = []
        self._graph: Optional[nx.MultiDiGraph] = None

    def _get_graph(self) -> nx.MultiDiGraph:
        if self._graph is not None:
            return self._graph
        try:
            g = load_graph_snapshot_from_mongo(self.repo_id, self.commit_sha)
        except Exception:
            g = None
        if g is None or g.number_of_nodes() == 0:
            g = _load_graph_from_supabase(self.repo_id)
        self._graph = g
        return g

    def _resolve_symbol_node(self, symbol_name: str) -> Optional[str]:
        g = self._get_graph()
        if symbol_name in g:
            return symbol_name
        lower = symbol_name.lower()
        exact_short = [n for n in g.nodes if n.split(".")[-1].lower() == lower]
        if exact_short:
            return max(exact_short, key=lambda n: g.in_degree(n))
        partial = [n for n in g.nodes if lower in n.lower()]
        if partial:
            return max(partial, key=lambda n: g.in_degree(n))
        return None

    def search_code(self, query: str, top_k: int = 4) -> str:
        res = hybrid_search_repository(
            repo_id=self.repo_id,
            query=query,
            commit_sha=self.commit_sha,
            top_k=max(1, min(top_k, 8)),
        )
        payload = []
        for h in res.hits:
            compact_preview = "\n".join(h.preview.splitlines()[:6])[:400]
            payload.append(
                {
                    "file_path": h.rel_path,
                    "qualified_name": h.qualified_name,
                    "symbol_type": h.symbol_type,
                    "start_line": h.start_line,
                    "end_line": h.end_line,
                    "score": h.score,
                    "sources": h.sources,
                    "preview_xml": (
                        f'<untrusted_repo_code path="{h.rel_path}" '
                        f'lines="{h.start_line}-{h.end_line}">\n{compact_preview}\n</untrusted_repo_code>'
                    ),
                    "one_hop_neighbors": [
                        {
                            "relation": nb.relation,
                            "qualified_name": nb.qualified_name,
                            "file_path": nb.file_path,
                        }
                        for nb in h.graph_neighbors[:3]
                    ],
                }
            )
        return json.dumps({"query": query, "hits": payload}, ensure_ascii=False)

    def lookup_symbol(self, symbol_name: str) -> str:
        clean = symbol_name.strip()
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        cs.qualified_name,
                        cs.symbol_type,
                        cs.signature,
                        cs.docstring,
                        cs.start_line,
                        cs.end_line,
                        sf.rel_path
                    FROM code_symbols cs
                    JOIN source_files sf ON sf.id = cs.file_id
                    WHERE cs.repo_id = %s
                      AND (cs.qualified_name ILIKE %s OR cs.qualified_name %% %s)
                    ORDER BY similarity(cs.qualified_name, %s) DESC, (cs.symbol_type <> 'module') DESC
                    LIMIT 10;
                    """,
                    (self.repo_id, f"%{clean}%", clean, clean),
                )
                rows = cur.fetchall()
        matches = [
            {
                "qualified_name": r["qualified_name"],
                "symbol_type": r["symbol_type"],
                "file_path": r["rel_path"],
                "start_line": int(r["start_line"]),
                "end_line": int(r["end_line"]),
                "signature": r["signature"],
                "docstring": (r["docstring"] or "")[:300],
            }
            for r in rows
        ]
        return json.dumps({"symbol_name": clean, "matches": matches}, ensure_ascii=False)

    def read_code_range(self, file_path: str, start: int = 1, end: int = 80) -> str:
        clean_rel = file_path.replace("\\", "/").lstrip("./")
        s_line = max(1, int(start))
        e_line = min(s_line + MAX_READ_LINES - 1, max(s_line, int(end)))

        # Block duplicate redundant reads of already visited line ranges
        for prev_path, prev_s, prev_e in self.visited_ranges:
            if prev_path == clean_rel and prev_s <= s_line and e_line <= prev_e:
                return json.dumps(
                    {
                        "status": "already_read",
                        "file_path": clean_rel,
                        "start_line": s_line,
                        "end_line": e_line,
                        "note": "Exact range already present in evidence_ledger.",
                    }
                )

        settings = get_settings()
        snapshot_root = (
            settings.resolved_workspace_dir() / str(self.repo_id) / self.commit_sha
        ).resolve()
        candidate = (snapshot_root / clean_rel).resolve()
        if not candidate.is_relative_to(snapshot_root) or not candidate.is_file():
            return json.dumps({"error": f"File '{clean_rel}' not found in commit snapshot."})

        text = read_text_safe(candidate.read_bytes())
        lines = text.splitlines()
        total = len(lines)
        if total == 0:
            return json.dumps({"file_path": clean_rel, "start_line": 1, "end_line": 1, "code": ""})

        s_clamped = min(s_line, total)
        e_clamped = min(e_line, total)
        numbered_lines = [
            f"{ln}: {lines[ln - 1][:220]}" for ln in range(s_clamped, e_clamped + 1)
        ]
        numbered = "\n".join(numbered_lines)
        if len(numbered) > 3500:
            numbered = numbered[:3500] + "\n... [truncated to fit token budget]"
        self.visited_ranges.add((clean_rel, s_clamped, e_clamped))
        self.evidence_ledger.append(
            {
                "file_path": clean_rel,
                "start_line": s_clamped,
                "end_line": e_clamped,
                "line_count": e_clamped - s_clamped + 1,
            }
        )
        wrapped = (
            f'<untrusted_repo_code path="{clean_rel}" lines="{s_clamped}-{e_clamped}">\n'
            f"{numbered}\n</untrusted_repo_code>"
        )
        return json.dumps(
            {
                "file_path": clean_rel,
                "start_line": s_clamped,
                "end_line": e_clamped,
                "total_file_lines": total,
                "code": wrapped,
            },
            ensure_ascii=False,
        )

    def get_dependencies(self, target: str, direction: str = "both", depth: int = 2) -> str:
        g = self._get_graph()
        resolved = self._resolve_symbol_node(target)
        if not resolved:
            return json.dumps({"target": target, "resolved": None, "upstream": [], "downstream": []})

        d = max(1, min(int(depth), 3))
        upstream = reverse_bfs(g, resolved, depth=d) if direction in {"upstream", "both"} else []
        downstream = forward_bfs(g, resolved, depth=d) if direction in {"downstream", "both"} else []
        return json.dumps(
            {
                "target": target,
                "resolved": resolved,
                "file_path": g.nodes[resolved].get("file_path", ""),
                "upstream_callers": upstream[:25],
                "downstream_callees": downstream[:25],
            },
            ensure_ascii=False,
        )

    def find_call_path(self, source_sym: str, target_sym: str) -> str:
        g = self._get_graph()
        src = self._resolve_symbol_node(source_sym)
        dst = self._resolve_symbol_node(target_sym)
        if not src or not dst:
            return json.dumps(
                {"source": source_sym, "target": target_sym, "path": [], "note": "Symbol not found."}
            )
        path = shortest_call_path(g, src, dst)
        enriched = [
            {
                "qualified_name": node,
                "file_path": g.nodes[node].get("file_path", ""),
                "start_line": g.nodes[node].get("start_line", 1),
            }
            for node in path
        ]
        return json.dumps({"source": src, "target": dst, "path": enriched}, ensure_ascii=False)

    def detect_cycles(self, scope_path: Optional[str] = None) -> str:
        g = self._get_graph()
        cycles = nx_detect_cycles(g, scope_path=scope_path)
        return json.dumps({"scope_path": scope_path, "cycles": cycles}, ensure_ascii=False)

    def list_directory(self, rel_path: str = "") -> str:
        prefix = rel_path.replace("\\", "/").strip("/")
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                if prefix:
                    cur.execute(
                        """
                        SELECT rel_path, language, line_count
                        FROM source_files
                        WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE
                          AND (rel_path LIKE %s OR rel_path = %s)
                        ORDER BY rel_path ASC
                        LIMIT 150;
                        """,
                        (self.repo_id, self.commit_sha, f"{prefix}/%", prefix),
                    )
                else:
                    cur.execute(
                        """
                        SELECT rel_path, language, line_count
                        FROM source_files
                        WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE
                        ORDER BY rel_path ASC
                        LIMIT 150;
                        """,
                        (self.repo_id, self.commit_sha),
                    )
                rows = cur.fetchall()
        entries = [
            {"rel_path": r["rel_path"], "language": r["language"], "lines": int(r["line_count"])}
            for r in rows
        ]
        return json.dumps({"rel_path": prefix or "/", "files": entries}, ensure_ascii=False)

    def build_langchain_tools(self) -> list[StructuredTool]:
        """Return the 7 narrow read-only LangChain StructuredTool instances."""
        return [
            StructuredTool.from_function(
                func=self.search_code,
                name="search_code",
                description="Hybrid FAISS+BM25+pg_trgm search across the codebase returning symbol matches, scores, previews, and 1-hop neighbors.",
                args_schema=SearchCodeInput,
            ),
            StructuredTool.from_function(
                func=self.lookup_symbol,
                name="lookup_symbol",
                description="Exact/fuzzy symbol lookup from PostgreSQL code_symbols returning signature, docstring, file_path, and line span.",
                args_schema=LookupSymbolInput,
            ),
            StructuredTool.from_function(
                func=self.read_code_range,
                name="read_code_range",
                description="Read exact line-numbered source lines (max 150 lines per call) from a repository file.",
                args_schema=ReadCodeRangeInput,
            ),
            StructuredTool.from_function(
                func=self.get_dependencies,
                name="get_dependencies",
                description="Query NetworkX graph for upstream callers, downstream callees, or imports up to depth 3.",
                args_schema=GetDependenciesInput,
            ),
            StructuredTool.from_function(
                func=self.find_call_path,
                name="find_call_path",
                description="Find shortest execution path between two symbols across files.",
                args_schema=FindCallPathInput,
            ),
            StructuredTool.from_function(
                func=self.detect_cycles,
                name="detect_cycles",
                description="List circular file-import cycles from NetworkX Tarjan SCC analysis.",
                args_schema=DetectCyclesInput,
            ),
            StructuredTool.from_function(
                func=self.list_directory,
                name="list_directory",
                description="List clean filtered repository files under a relative path (excluding ignored files).",
                args_schema=ListDirectoryInput,
            ),
        ]
