"""End-to-end Phase 3 orchestrator: AST-guided chunking, BGE embedding, FAISS & Supabase sync."""

from collections import defaultdict
from typing import Any, Optional
from uuid import UUID

from core.config import get_settings
from core.mongo import get_mongo_db
from core.postgres import get_pg_connection
from ingestion.repository_store import update_indexing_job
from retrieval.chunker import build_ast_chunks_for_file
from retrieval.embedder import embed_documents
from retrieval.faiss_store import save_faiss_and_chunks
from retrieval.models import CodeChunk, RetrievalBuildResult


def _persist_code_chunks_to_supabase(repo_id: UUID, chunks: list[CodeChunk]) -> None:
    rows = [
        (
            ch.chunk_id,
            repo_id,
            ch.symbol_id,
            ch.file_id,
            ch.faiss_vector_id,
            ch.chunk_index,
            ch.token_count,
            ch.header_summary,
        )
        for ch in chunks
    ]
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM code_chunks WHERE repo_id = %s;", (repo_id,))
            if rows:
                cur.executemany(
                    """
                    INSERT INTO code_chunks (
                        id, repo_id, symbol_id, file_id, faiss_vector_id,
                        chunk_index, token_count, header_summary
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    rows,
                )
        conn.commit()


def build_retrieval_index(
    repo_id: UUID,
    commit_sha: Optional[str] = None,
    job_id: Optional[UUID] = None,
) -> RetrievalBuildResult:
    """Chunk indexed files by AST boundaries, embed with cached BGE, and persist FAISS + Supabase."""
    settings = get_settings()

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            if not commit_sha:
                cur.execute("SELECT head_commit_sha FROM repositories WHERE id = %s;", (repo_id,))
                repo_row = cur.fetchone()
                if not repo_row or not repo_row["head_commit_sha"]:
                    raise ValueError(f"Repository {repo_id} has no indexed commit SHA.")
                commit_sha = repo_row["head_commit_sha"]

            cur.execute(
                """
                SELECT id, rel_path, language
                FROM source_files
                WHERE repo_id = %s AND commit_sha = %s AND is_ignored = FALSE
                ORDER BY rel_path ASC;
                """,
                (repo_id, commit_sha),
            )
            file_rows = cur.fetchall()

            cur.execute(
                """
                SELECT id, file_id, symbol_type, qualified_name, signature, docstring, start_line, end_line
                FROM code_symbols
                WHERE repo_id = %s
                ORDER BY start_line ASC;
                """,
                (repo_id,),
            )
            symbol_rows = cur.fetchall()

    # Load extracted imports per file from MongoDB ast_documents if available
    imports_by_file_id: dict[str, list[str]] = {}
    try:
        db = get_mongo_db()
        for doc in db["ast_documents"].find(
            {"repo_id": str(repo_id), "commit_sha": commit_sha},
            {"file_id": 1, "ast_summary.imports": 1},
        ):
            raw_imps = (doc.get("ast_summary") or {}).get("imports", [])
            imp_names = [
                str(item.get("resolved_target") or item.get("module") or "")
                for item in raw_imps
                if item.get("resolved_target") or item.get("module")
            ]
            imports_by_file_id[str(doc["file_id"])] = imp_names
    except Exception:
        imports_by_file_id = {}

    symbols_by_file: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    for s in symbol_rows:
        symbols_by_file[s["file_id"]].append(dict(s))

    snapshot_root = (settings.resolved_workspace_dir() / str(repo_id) / commit_sha).resolve()
    all_chunks: list[CodeChunk] = []

    for frow in file_rows:
        rel_path = frow["rel_path"]
        fpath = (snapshot_root / rel_path).resolve()
        if not fpath.is_relative_to(snapshot_root) or not fpath.is_file():
            continue
        raw_bytes = fpath.read_bytes()
        file_chunks = build_ast_chunks_for_file(
            repo_id=repo_id,
            commit_sha=commit_sha,
            file_id=frow["id"],
            rel_path=rel_path,
            language=frow["language"] or "other",
            raw_bytes=raw_bytes,
            symbols=symbols_by_file.get(frow["id"], []),
            imports_list=imports_by_file_id.get(str(frow["id"]), []),
        )
        all_chunks.extend(file_chunks)

    if job_id:
        update_indexing_job(
            job_id,
            stage="embedding",
            progress_pct=94.0,
            commit_sha=commit_sha,
        )

    embeddings = embed_documents(ch.text for ch in all_chunks)
    index_dir = save_faiss_and_chunks(
        repo_id=repo_id,
        commit_sha=commit_sha,
        chunks=all_chunks,
        embeddings=embeddings,
    )
    _persist_code_chunks_to_supabase(repo_id, all_chunks)

    return RetrievalBuildResult(
        repo_id=repo_id,
        commit_sha=commit_sha,
        chunks_count=len(all_chunks),
        vectors_count=int(embeddings.shape[0]) if embeddings.size > 0 else 0,
        index_dir=index_dir,
    )
