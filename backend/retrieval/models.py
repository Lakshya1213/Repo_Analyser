"""Domain models for Phase 3 AST-guided chunking and hybrid + graph retrieval."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from uuid import UUID


@dataclass
class CodeChunk:
    """An AST-aligned, context-headed code chunk ready for FAISS + BM25 indexing."""

    chunk_id: UUID
    repo_id: UUID
    commit_sha: str
    file_id: UUID
    symbol_id: Optional[UUID]
    rel_path: str
    qualified_name: str
    symbol_type: str
    language: str
    start_line: int
    end_line: int
    chunk_index: int
    token_count: int
    header_summary: str
    text: str
    faiss_vector_id: int = -1


@dataclass
class GraphNeighbor:
    """1-hop NetworkX caller/callee context attached to a retrieved code chunk."""

    qualified_name: str
    file_path: str
    relation: str  # "caller" | "callee"
    edge_type: str
    call_line: Optional[int] = None


@dataclass
class RetrievedHit:
    """Fused hybrid search hit with exact file/line metadata and 1-hop graph context."""

    rel_path: str
    qualified_name: str
    symbol_type: str
    start_line: int
    end_line: int
    score: float
    sources: list[str]
    header_summary: str
    preview: str
    text: str
    graph_neighbors: list[GraphNeighbor] = field(default_factory=list)


@dataclass
class HybridSearchResponse:
    """Result returned by the 3-stage Hybrid + 1-Hop Graph Retrieval pipeline."""

    repo_id: UUID
    commit_sha: str
    query: str
    hits: list[RetrievedHit] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievalBuildResult:
    """Summary of Phase 3 chunking, BGE embedding, FAISS & BM25 indexing."""

    repo_id: UUID
    commit_sha: str
    chunks_count: int
    vectors_count: int
    index_dir: Path
