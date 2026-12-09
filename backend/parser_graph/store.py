"""Supabase PostgreSQL and MongoDB Atlas persistence for Phase 2 AST & NetworkX graphs."""

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

import networkx as nx
from pymongo import UpdateOne

from core.mongo import get_mongo_db
from core.postgres import get_pg_connection
from parser_graph.graph_engine import deserialize_graph, serialize_graph
from parser_graph.models import FileParseResult, ParsedReference, ParsedSymbol


def replace_repo_symbols_and_edges(
    repo_id: UUID,
    symbols: list[ParsedSymbol],
    references: list[ParsedReference],
) -> tuple[int, int]:
    """Persist AST symbols and resolved dependency edges into Supabase PostgreSQL."""
    symbol_id_by_qname: dict[str, UUID] = {}
    symbol_rows: list[tuple] = []

    for sym in symbols:
        if sym.file_id is None:
            continue
        if sym.qualified_name in symbol_id_by_qname:
            continue
        sym_id = uuid4()
        symbol_id_by_qname[sym.qualified_name] = sym_id
        symbol_rows.append(
            (
                sym_id,
                sym.file_id,
                repo_id,
                sym.symbol_type,
                sym.qualified_name,
                sym.signature[:1000] if sym.signature else None,
                sym.docstring[:4000] if sym.docstring else None,
                sym.start_line,
                sym.end_line,
            )
        )

    edge_rows: list[tuple] = []
    for ref in references:
        src_id = symbol_id_by_qname.get(ref.source_qualified_name)
        if src_id is None:
            continue
        tgt_id = (
            symbol_id_by_qname.get(ref.target_qualified_name)
            if ref.target_qualified_name
            else None
        )
        ext_target = ref.external_target
        if tgt_id is None and not ext_target:
            continue
        edge_rows.append(
            (
                uuid4(),
                repo_id,
                src_id,
                tgt_id,
                ext_target[:500] if ext_target else None,
                ref.edge_type,
                ref.call_line,
                ref.confidence,
            )
        )

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM dependency_edges WHERE repo_id = %s;", (repo_id,))
            cur.execute("DELETE FROM code_symbols WHERE repo_id = %s;", (repo_id,))

            if symbol_rows:
                cur.executemany(
                    """
                    INSERT INTO code_symbols (
                        id, file_id, repo_id, symbol_type, qualified_name,
                        signature, docstring, start_line, end_line
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    symbol_rows,
                )

            if edge_rows:
                cur.executemany(
                    """
                    INSERT INTO dependency_edges (
                        id, repo_id, source_symbol_id, target_symbol_id,
                        external_target, edge_type, call_line, confidence
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    edge_rows,
                )
        conn.commit()

    return len(symbol_rows), len(edge_rows)


def save_ast_documents_to_mongo(
    repo_id: UUID,
    commit_sha: str,
    file_results: list[FileParseResult],
) -> int:
    """Upsert per-file Pass 1 AST summaries into MongoDB Atlas `ast_documents`."""
    if not file_results:
        return 0
    db = get_mongo_db()
    now = datetime.now(timezone.utc)
    ops = []
    for fr in file_results:
        file_key = str(fr.file_id) if fr.file_id else fr.rel_path
        ops.append(
            UpdateOne(
                {
                    "repo_id": str(repo_id),
                    "commit_sha": commit_sha,
                    "file_id": file_key,
                },
                {
                    "$set": {
                        "repo_id": str(repo_id),
                        "commit_sha": commit_sha,
                        "file_id": file_key,
                        "rel_path": fr.rel_path,
                        "module_name": fr.module_name,
                        "ast_summary": fr.ast_summary,
                        "updated_at": now,
                    }
                },
                upsert=True,
            )
        )
    db["ast_documents"].bulk_write(ops, ordered=False)
    return len(ops)


def save_graph_snapshot_to_mongo(
    repo_id: UUID,
    commit_sha: str,
    graph: nx.MultiDiGraph,
    cycles: list[list[str]],
    hubs: list[dict[str, Any]],
) -> None:
    """Persist serialized NetworkX graph snapshot into MongoDB Atlas `graph_snapshots`."""
    db = get_mongo_db()
    payload = serialize_graph(graph)
    db["graph_snapshots"].update_one(
        {"repo_id": str(repo_id), "commit_sha": commit_sha},
        {
            "$set": {
                "repo_id": str(repo_id),
                "commit_sha": commit_sha,
                "graph": payload,
                "node_count": graph.number_of_nodes(),
                "edge_count": graph.number_of_edges(),
                "cycles": cycles,
                "top_hubs": hubs,
                "updated_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )


def load_graph_snapshot_from_mongo(
    repo_id: UUID,
    commit_sha: str,
) -> Optional[nx.MultiDiGraph]:
    """Load a persisted NetworkX graph snapshot from MongoDB Atlas."""
    db = get_mongo_db()
    doc = db["graph_snapshots"].find_one(
        {"repo_id": str(repo_id), "commit_sha": commit_sha},
        {"graph": 1},
    )
    if not doc or "graph" not in doc:
        return None
    return deserialize_graph(doc["graph"])
