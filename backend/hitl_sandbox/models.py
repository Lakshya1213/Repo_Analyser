"""Typed Pydantic models for Phase 5 HITL diffs, sandbox verification, and audit records."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ProposedFileEdit(BaseModel):
    """A single file modification proposed by the Phase 5 Patch Planner."""

    file_path: str = Field(..., description="Repository-relative POSIX file path")
    search_text: Optional[str] = Field(
        default=None,
        description="Exact snippet to replace inside existing file (null to replace/create full file)",
    )
    replace_text: Optional[str] = Field(
        default=None,
        description="Replacement snippet matching search_text",
    )
    new_content: Optional[str] = Field(
        default=None,
        description="Full new file contents when creating a file or replacing entire file",
    )
    rationale: str = Field(default="", description="Brief explanation of why this edit is needed")


class DiffLineModel(BaseModel):
    type: Literal["context", "remove", "add"]
    oldLine: Optional[int] = None
    newLine: Optional[int] = None
    text: str


class DiffHunkModel(BaseModel):
    oldStart: int
    newStart: int
    lines: list[DiffLineModel] = Field(default_factory=list)


class DiffFileModel(BaseModel):
    filePath: str
    hunks: list[DiffHunkModel] = Field(default_factory=list)


class SandboxTestReport(BaseModel):
    worktreeBranch: str
    pytestPassed: int = 0
    pytestFailed: int = 0
    ruffIssues: int = 0
    durationSec: float = 0.0
    logs: list[str] = Field(default_factory=list)


class PRPreviewModel(BaseModel):
    headBranch: str
    baseBranch: str
    title: str
    body: str


class FeedbackEntryModel(BaseModel):
    author: str
    text: str
    timestamp: str


class SandboxExecutionResult(BaseModel):
    worktreePath: str
    branchName: str
    affectedFiles: list[str]
    diffs: list[DiffFileModel]
    unifiedDiffText: str
    diffSha256: str
    sandboxTests: SandboxTestReport
