"""Domain models for Phase 2 Tree-sitter 2-Pass AST parsing and NetworkX dependency graphs."""

from dataclasses import dataclass, field
from typing import Literal, Optional
from uuid import UUID

SymbolType = Literal["module", "class", "method", "function"]
EdgeType = Literal["CALLS", "IMPORTS", "INHERITS"]
ConfidenceLevel = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class ParsedImport:
    """An import statement extracted during Pass 1."""

    module: Optional[str]
    imported_name: Optional[str]
    alias: Optional[str]
    is_relative: bool
    level: int
    resolved_module: Optional[str]
    resolved_target: Optional[str]
    line: int
    is_wildcard: bool = False


@dataclass(frozen=True)
class ParsedSymbol:
    """A module, class, method, or function declaration extracted during Pass 1."""

    file_id: Optional[UUID]
    rel_path: str
    module_name: str
    symbol_type: SymbolType
    qualified_name: str
    name: str
    signature: str
    docstring: str
    start_line: int
    end_line: int
    parent_qualified_name: Optional[str] = None
    parameters: tuple[str, ...] = ()
    return_type: Optional[str] = None
    decorators: tuple[str, ...] = ()
    bases: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParsedReference:
    """A cross-file or intra-file dependency edge resolved during Pass 2."""

    source_qualified_name: str
    target_qualified_name: Optional[str]
    external_target: Optional[str]
    edge_type: EdgeType
    call_line: int
    confidence: ConfidenceLevel = "high"


@dataclass
class FileParseResult:
    """Pass 1 output for a single Python source file."""

    file_id: Optional[UUID]
    rel_path: str
    module_name: str
    symbols: list[ParsedSymbol] = field(default_factory=list)
    imports: list[ParsedImport] = field(default_factory=list)
    ast_summary: dict = field(default_factory=dict)


@dataclass(frozen=True)
class GraphBuildResult:
    """Summary of Phase 2 parsing and NetworkX graph persistence."""

    repo_id: UUID
    commit_sha: str
    files_parsed: int
    symbols_count: int
    edges_count: int
    internal_edges_count: int
    external_edges_count: int
    cycles_count: int
