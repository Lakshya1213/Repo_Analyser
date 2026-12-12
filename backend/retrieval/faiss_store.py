"""L2-normalized FAISS vector index and chunk artifact store per (repo_id, commit_sha)."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import faiss
import numpy as np

from core.config import get_settings
from retrieval.models import CodeChunk


def get_commit_index_dir(repo_id: UUID, commit_sha: str) -> Path:
    """Return directory storing FAISS index and chunk payloads for a repo commit."""
    settings = get_settings()
    return settings.resolved_faiss_dir() / str(repo_id) / commit_sha


def save_faiss_and_chunks(
    repo_id: UUID,
    commit_sha: str,
    chunks: list[CodeChunk],
    embeddings: np.ndarray,
) -> Path:
    """Build and persist an ID-mapped Inner Product FAISS index over L2-normalized vectors."""
    index_dir = get_commit_index_dir(repo_id, commit_sha)
    index_dir.mkdir(parents=True, exist_ok=True)

    if len(chunks) != int(embeddings.shape[0]):
        raise ValueError(
            f"Mismatch between chunk count ({len(chunks)}) and embeddings ({embeddings.shape[0]})."
        )

    dim = int(embeddings.shape[1]) if embeddings.size > 0 else 384
    base_index = faiss.IndexFlatIP(dim)
    id_index = faiss.IndexIDMap2(base_index)

    if len(chunks) > 0:
        ids = np.arange(len(chunks), dtype=np.int64)
        for idx, ch in enumerate(chunks):
            ch.faiss_vector_id = idx
        id_index.add_with_ids(embeddings.astype(np.float32), ids)

    faiss.write_index(id_index, str(index_dir / "index.faiss"))

    serialized_chunks = [
        {
            "faiss_vector_id": ch.faiss_vector_id,
            "chunk_id": str(ch.chunk_id),
            "file_id": str(ch.file_id),
            "symbol_id": str(ch.symbol_id) if ch.symbol_id else None,
            "rel_path": ch.rel_path,
            "qualified_name": ch.qualified_name,
            "symbol_type": ch.symbol_type,
            "language": ch.language,
            "start_line": ch.start_line,
            "end_line": ch.end_line,
            "chunk_index": ch.chunk_index,
            "token_count": ch.token_count,
            "header_summary": ch.header_summary,
            "text": ch.text,
        }
        for ch in chunks
    ]
    (index_dir / "chunks.json").write_text(
        json.dumps(serialized_chunks, ensure_ascii=False),
        encoding="utf-8",
    )
    return index_dir


def load_faiss_and_chunks(
    repo_id: UUID,
    commit_sha: str,
) -> tuple[faiss.Index, list[dict[str, Any]]]:
    """Load persisted FAISS index and chunk list for a repository commit."""
    index_dir = get_commit_index_dir(repo_id, commit_sha)
    index_path = index_dir / "index.faiss"
    chunks_path = index_dir / "chunks.json"
    if not index_path.is_file() or not chunks_path.is_file():
        raise FileNotFoundError(
            f"FAISS retrieval index not built for repo={repo_id} commit={commit_sha}."
        )
    index = faiss.read_index(str(index_path))
    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    return index, chunks


def search_faiss(
    index: faiss.Index,
    query_vector: np.ndarray,
    top_k: int = 20,
) -> list[tuple[int, float]]:
    """Return `[(faiss_vector_id, cosine_score)]` ordered descending."""
    if index.ntotal == 0:
        return []
    k = min(top_k, int(index.ntotal))
    scores, ids = index.search(query_vector.astype(np.float32), k)
    results: list[tuple[int, float]] = []
    for vec_id, score in zip(ids[0], scores[0]):
        if int(vec_id) < 0:
            continue
        results.append((int(vec_id), float(score)))
    return results
