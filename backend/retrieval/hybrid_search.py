"""Phase 3 Stage 3: Reciprocal Rank Fusion (RRF), Symbol Boosting & 1-Hop NetworkX Graph Expansion."""

from collections import defaultdict
import re
from typing import Any, Optional
from uuid import UUID

import faiss
import networkx as nx

from core.postgres import get_pg_connection
from parser_graph.store import load_graph_snapshot_from_mongo
from retrieval.embedder import embed_query
from retrieval.faiss_store import load_faiss_and_chunks, search_faiss
from retrieval.lexical import bm25_search, pg_trgm_symbol_search
from retrieval.models import GraphNeighbor, HybridSearchResponse, RetrievedHit

RRF_K = 60
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


def _extract_query_identifiers(query: str) -> set[str]:
    return {tok.lower() for tok in _IDENT_RE.findall(query)}


def _expand_1hop_neighbors(
    graph: Optional[nx.MultiDiGraph],
    qualified_name: str,
    max_neighbors: int = 6,
) -> list[GraphNeighbor]:
    if graph is None or qualified_name not in graph:
        return []
    neighbors: list[GraphNeighbor] = []
    seen: set[tuple[str, str]] = set()

    for u, _v, data in list(graph.in_edges(qualified_name, data=True)):
        if len(neighbors) >= max_neighbors:
            break
        key = ("caller", u)
        if key in seen:
            continue
        seen.add(key)
        neighbors.append(
            GraphNeighbor(
                qualified_name=u,
                file_path=str(graph.nodes[u].get("file_path", "")),
                relation="caller",
                edge_type=str(data.get("edge_type", "CALLS")),
                call_line=data.get("call_line"),
            )
        )

    for _u, v, data in list(graph.out_edges(qualified_name, data=True)):
        if len(neighbors) >= max_neighbors:
            break
        key = ("callee", v)
        if key in seen:
            continue
        seen.add(key)
        neighbors.append(
            GraphNeighbor(
                qualified_name=v,
                file_path=str(graph.nodes[v].get("file_path", "")),
                relation="callee",
                edge_type=str(data.get("edge_type", "CALLS")),
                call_line=data.get("call_line"),
            )
        )
    return neighbors


def fuse_hybrid_results(
    query: str,
    chunks: list[dict[str, Any]],
    dense_hits: list[tuple[int, float]],
    lexical_hits: list[tuple[int, float]],
    pg_trgm_hits: Optional[list[dict[str, Any]]] = None,
    graph: Optional[nx.MultiDiGraph] = None,
    top_k: int = 5,
) -> list[RetrievedHit]:
    """Fuse dense FAISS, lexical BM25, and pg_trgm rankings via RRF + exact-symbol boost + 1-hop graph."""
    by_vec_id: dict[int, dict[str, Any]] = {
        int(ch.get("faiss_vector_id", idx)): ch for idx, ch in enumerate(chunks)
    }
    by_qname: dict[str, list[int]] = defaultdict(list)
    for vid, ch in by_vec_id.items():
        by_qname[str(ch.get("qualified_name", ""))].append(vid)

    rrf_scores: dict[int, float] = defaultdict(float)
    sources_map: dict[int, set[str]] = defaultdict(set)

    for rank, (vid, _score) in enumerate(dense_hits, start=1):
        if vid in by_vec_id:
            rrf_scores[vid] += 1.0 / (RRF_K + rank)
            sources_map[vid].add("faiss_bge")

    for rank, (vid, _score) in enumerate(lexical_hits, start=1):
        if vid in by_vec_id:
            rrf_scores[vid] += 1.0 / (RRF_K + rank)
            sources_map[vid].add("bm25")

    if pg_trgm_hits:
        for rank, item in enumerate(pg_trgm_hits, start=1):
            for vid in by_qname.get(item["qualified_name"], []):
                rrf_scores[vid] += 1.0 / (RRF_K + rank)
                sources_map[vid].add("pg_trgm")

    # Exact identifier / symbol-name boost
    query_idents = _extract_query_identifiers(query)
    for vid, ch in by_vec_id.items():
        if vid not in rrf_scores:
            continue
        qname = str(ch.get("qualified_name", "")).lower()
        short_name = qname.split(".")[-1]
        rel_path_lower = str(ch.get("rel_path", "")).lower()
        if short_name and short_name in query_idents:
            rrf_scores[vid] += 0.035
            sources_map[vid].add("exact_symbol")
        elif any(tok in rel_path_lower for tok in query_idents if len(tok) >= 4):
            rrf_scores[vid] += 0.012

    ranked_ids = sorted(rrf_scores.keys(), key=lambda vid: rrf_scores[vid], reverse=True)

    hits: list[RetrievedHit] = []
    for vid in ranked_ids[:top_k]:
        ch = by_vec_id[vid]
        text = str(ch.get("text", ""))
        body_part = text.split("\n---\n", 1)[-1]
        preview = "\n".join(body_part.splitlines()[:10])
        qname = str(ch.get("qualified_name", ""))
        hits.append(
            RetrievedHit(
                rel_path=str(ch.get("rel_path", "")),
                qualified_name=qname,
                symbol_type=str(ch.get("symbol_type", "function")),
                start_line=int(ch.get("start_line", 1)),
                end_line=int(ch.get("end_line", 1)),
                score=round(float(rrf_scores[vid]), 6),
                sources=sorted(sources_map[vid]),
                header_summary=str(ch.get("header_summary", "")),
                preview=preview,
                text=text,
                graph_neighbors=_expand_1hop_neighbors(graph, qname),
            )
        )
    return hits


def hybrid_search_in_memory(
    query: str,
    chunks: list[dict[str, Any]],
    faiss_index: faiss.Index,
    graph: Optional[nx.MultiDiGraph] = None,
    top_k: int = 5,
) -> list[RetrievedHit]:
    """Run all 3 retrieval stages against an in-memory FAISS index, BM25 corpus, and NetworkX graph."""
    qvec = embed_query(query)
    dense_hits = search_faiss(faiss_index, qvec, top_k=max(20, top_k * 4))
    lexical_hits = bm25_search(chunks, query, top_k=max(20, top_k * 4))
    return fuse_hybrid_results(
        query=query,
        chunks=chunks,
        dense_hits=dense_hits,
        lexical_hits=lexical_hits,
        pg_trgm_hits=None,
        graph=graph,
        top_k=top_k,
    )


def _load_graph_from_supabase(repo_id: UUID) -> nx.MultiDiGraph:
    """Fallback graph builder from Supabase code_symbols + dependency_edges."""
    g = nx.MultiDiGraph()
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT cs.id, cs.symbol_type, cs.qualified_name, cs.start_line, cs.end_line, sf.rel_path
                FROM code_symbols cs
                JOIN source_files sf ON sf.id = cs.file_id
                WHERE cs.repo_id = %s;
                """,
                (repo_id,),
            )
            sym_rows = cur.fetchall()
            id_to_qname: dict[str, str] = {}
            for s in sym_rows:
                qn = s["qualified_name"]
                id_to_qname[str(s["id"])] = qn
                g.add_node(
                    qn,
                    layer="file" if s["symbol_type"] == "module" else "symbol",
                    symbol_type=s["symbol_type"],
                    file_path=s["rel_path"],
                    start_line=int(s["start_line"]),
                    end_line=int(s["end_line"]),
                )

            cur.execute(
                """
                SELECT source_symbol_id, target_symbol_id, edge_type, call_line, confidence
                FROM dependency_edges
                WHERE repo_id = %s AND target_symbol_id IS NOT NULL;
                """,
                (repo_id,),
            )
            for e in cur.fetchall():
                u = id_to_qname.get(str(e["source_symbol_id"]))
                v = id_to_qname.get(str(e["target_symbol_id"]))
                if u and v:
                    g.add_edge(
                        u,
                        v,
                        edge_type=e["edge_type"],
                        call_line=e["call_line"],
                        confidence=e["confidence"],
                    )
    return g


def hybrid_search_repository(
    repo_id: UUID,
    query: str,
    commit_sha: Optional[str] = None,
    top_k: int = 6,
) -> HybridSearchResponse:
    """Execute full persisted 3-stage hybrid + 1-hop graph retrieval on an indexed repository."""
    if not commit_sha:
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT head_commit_sha FROM repositories WHERE id = %s;", (repo_id,))
                row = cur.fetchone()
                if not row or not row["head_commit_sha"]:
                    raise ValueError(f"Repository {repo_id} has no indexed commit SHA.")
                commit_sha = row["head_commit_sha"]

    faiss_index, chunks = load_faiss_and_chunks(repo_id, commit_sha)
    qvec = embed_query(query)
    dense_hits = search_faiss(faiss_index, qvec, top_k=max(20, top_k * 4))
    lexical_hits = bm25_search(chunks, query, top_k=max(20, top_k * 4))
    trgm_hits = pg_trgm_symbol_search(repo_id, query, top_k=15)
    try:
        graph = load_graph_snapshot_from_mongo(repo_id, commit_sha)
    except Exception:
        graph = _load_graph_from_supabase(repo_id)

    hits = fuse_hybrid_results(
        query=query,
        chunks=chunks,
        dense_hits=dense_hits,
        lexical_hits=lexical_hits,
        pg_trgm_hits=trgm_hits,
        graph=graph,
        top_k=top_k,
    )
    return HybridSearchResponse(
        repo_id=repo_id,
        commit_sha=commit_sha,
        query=query,
        hits=hits,
    )
