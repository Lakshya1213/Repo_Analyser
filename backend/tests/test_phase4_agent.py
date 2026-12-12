"""Phase 4 unit tests: policy router, citation verifier, tool guardrails, and bounded LangGraph loop."""

import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage

from agent.citation_verifier import verify_and_sanitize_citations
from agent.graph import MAX_TOOL_ITERATIONS, run_level1_investigation
from agent.router import classify_intent
from agent.tools import MAX_READ_LINES, RepoToolContext


def test_intent_and_policy_router():
    assert classify_intent("Explain how authentication works in this project.") == "Architecture Explanation"
    assert classify_intent("Which files will be affected if I modify generate_token?") == "Impact Analysis"
    assert classify_intent("what if i change the resovle company function what function will effect") == "Impact Analysis"
    assert classify_intent("if I modify generate_token what breaks?") == "Impact Analysis"
    assert classify_intent("Are there any circular dependencies in backend/?") == "Impact Analysis"
    assert classify_intent("Trace the login execution path step by step.") == "Bug/Flow Trace"
    assert classify_intent("Refactor JWT token generation to support expiration.") == "Code Modification"


def test_deterministic_citation_verifier_strips_and_clamps():
    file_bounds = {"src/App.tsx": 45, "src/utils/auth.py": 120}
    raw_cits = [
        {"filePath": "src/App.tsx", "startLine": 10, "endLine": 500, "symbol": "App"},
        {"filePath": "src/hallucinated/ghost.py", "startLine": 1, "endLine": 25},
    ]
    answer = "See src/App.tsx:10-500 and also src/hallucinated/ghost.py:1-25 for details."

    sanitized, verified, stripped = verify_and_sanitize_citations(answer, raw_cits, file_bounds)

    assert len(verified) == 1
    assert verified[0].file_path == "src/App.tsx"
    assert verified[0].start_line == 10
    assert verified[0].end_line == 45
    assert "src/App.tsx:10-45" in sanitized
    assert "1-25" not in sanitized
    assert len(stripped) >= 1


def test_read_code_range_guardrails_and_dedupe(tmp_path: Path, monkeypatch):
    repo_id = uuid4()
    commit_sha = "deadbeef"
    snap = tmp_path / "repos" / str(repo_id) / commit_sha
    snap.mkdir(parents=True)
    # 220-line file to verify 150-line cap
    (snap / "big.py").write_text("\n".join(f"line_{i} = {i}" for i in range(1, 221)), encoding="utf-8")
    (tmp_path / "outside.txt").write_text("secret", encoding="utf-8")

    monkeypatch.setenv("WORKSPACE_STORAGE_DIR", str(tmp_path / "repos"))
    from core.config import get_settings

    get_settings.cache_clear()
    try:
        ctx = RepoToolContext(repo_id=repo_id, commit_sha=commit_sha)

        # Path traversal blocked
        esc = json.loads(ctx.read_code_range("../../outside.txt", 1, 10))
        assert "error" in esc

        # Line read capped at 150 lines & XML delimited
        first = json.loads(ctx.read_code_range("big.py", 1, 200))
        assert first["start_line"] == 1
        assert first["end_line"] == MAX_READ_LINES
        assert '<untrusted_repo_code path="big.py" lines="1-150">' in first["code"]

        # Duplicate overlapping read blocked via visited_ranges
        dup = json.loads(ctx.read_code_range("big.py", 10, 50))
        assert dup["status"] == "already_read"
    finally:
        get_settings.cache_clear()


class _FakeInfiniteToolLLM:
    """Fake LLM that keeps requesting read_code_range until LangGraph hits MAX_TOOL_ITERATIONS."""

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.calls = 0

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.calls += 1
        # If invoked by Synthesizer (no tools needed), return valid JSON
        if any("RepoMind Synthesizer" in str(getattr(m, "content", "")) for m in messages):
            return AIMessage(
                content=json.dumps(
                    {
                        "answer": f"Checked {self.file_path}:1-5 and fabricated.py:1-10.",
                        "summary": "Synthesized after bounded investigation.",
                        "flow": [],
                        "citations": [
                            {"filePath": self.file_path, "startLine": 1, "endLine": 5},
                            {"filePath": "fabricated.py", "startLine": 1, "endLine": 10},
                        ],
                        "riskNote": None,
                    }
                )
            )
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"call_{self.calls}",
                    "name": "list_directory",
                    "args": {"rel_path": ""},
                }
            ],
        )


def test_bounded_langgraph_loop_and_policy_gate(tmp_path: Path, monkeypatch):
    repo_id = uuid4()
    commit_sha = "cafebabe"
    fake_llm = _FakeInfiniteToolLLM("src/main.py")

    with (
        patch("agent.graph.load_snapshot_file_bounds", return_value={"src/main.py": 20}),
        patch("agent.graph.load_symbol_spans", return_value={}),
        patch("agent.tools.RepoToolContext.list_directory", return_value='{"rel_path": "/", "files": []}'),
    ):
        # 1. Policy Gate blocks Code Modification in Level 1
        mod_res = run_level1_investigation(
            repo_id=repo_id,
            query="Refactor main.py to use async",
            commit_sha=commit_sha,
            llm_override=fake_llm,
            persist_to_db=False,
        )
        assert mod_res.intent == "Code Modification"
        assert "Level 1" in mod_res.answer
        assert len(mod_res.steps) == 0

        # 2. Bounded loop stops at MAX_TOOL_ITERATIONS (8) and verifies citations
        arch_res = run_level1_investigation(
            repo_id=repo_id,
            query="Explain the architecture of main.py",
            commit_sha=commit_sha,
            llm_override=fake_llm,
            persist_to_db=False,
        )
        assert arch_res.intent == "Architecture Explanation"
        tool_exec_steps = [s for s in arch_res.steps if s.tool != "citation_verifier"]
        assert len(tool_exec_steps) == MAX_TOOL_ITERATIONS
        assert len(arch_res.citations) == 1
        assert arch_res.citations[0].file_path == "src/main.py"
        assert "fabricated.py:1-10" not in arch_res.answer


def test_read_code_range_line_aliases_and_synthesizer_tool_leak_guard():
    from agent.graph import _parse_synthesizer_json
    from agent.tools import ReadCodeRangeInput

    parsed_alias = ReadCodeRangeInput(file_path="backend/main.py", start_line=80, end_line=150)
    assert parsed_alias.start == 80
    assert parsed_alias.end == 150

    leaked = '[read_code_range]{\n"file_path": "backend/main.py",\n"start_line": 80,\n"end_line": 150\n}'
    assert _parse_synthesizer_json(leaked) == {}
