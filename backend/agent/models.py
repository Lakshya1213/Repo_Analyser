"""Domain models for Phase 4 Level 1 LangGraph Investigation Agent."""

from dataclasses import dataclass, field
from typing import Any, Literal, Optional
from uuid import UUID

IntentType = Literal[
    "Architecture Explanation",
    "Impact Analysis",
    "Bug/Flow Trace",
    "Code Modification",
]


@dataclass(frozen=True)
class VerifiedCitation:
    """A source citation verified against Supabase source_files and code_symbols."""

    file_path: str
    start_line: int
    end_line: int
    symbol: Optional[str] = None


@dataclass(frozen=True)
class ToolStepRecord:
    """Compact tool execution telemetry matching frontend AgentToolStep contract."""

    id: str
    tool: str
    input_summary: str
    summary: str
    latency_ms: int


@dataclass
class InvestigationResult:
    """Complete verified output of a Level 1 LangGraph investigation."""

    thread_id: str
    repo_id: UUID
    commit_sha: str
    intent: IntentType
    answer: str
    permission_level: str
    steps: list[ToolStepRecord] = field(default_factory=list)
    citations: list[VerifiedCitation] = field(default_factory=list)
    structured_report: dict[str, Any] = field(default_factory=dict)
    tokens_used: int = 0
    latency_ms: int = 0
    unverified_gaps: list[str] = field(default_factory=list)
