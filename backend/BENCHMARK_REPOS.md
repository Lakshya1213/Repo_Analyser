# Benchmark Python Repositories (Phases 1–7 Testbed)

Per the RepoMind Engineering Roadmap (Phase 0), we maintain two fixed open-source Python repositories as our benchmark testbed across ingestion, AST parsing, dependency graphs, Hybrid RAG Recall@5, LangGraph investigation, and HITL refactoring:

1. **Small Benchmark Repo (~35–50 Python files):**
   - **Target:** `tiangolo/full-stack-fastapi-template` (backend subset) or `encode/starlette` (`https://github.com/encode/starlette`)
   - **Why:** Clean async Python modules, decorators, middleware, routing, and relative imports — ideal for verifying Pass 1/Pass 2 AST resolution and `pytest` sandbox runs quickly.

2. **Medium Benchmark Repo (~150–250 Python files):**
   - **Target:** `fastapi/fastapi` (`https://github.com/fastapi/fastapi` — `fastapi/` + `tests/` subset) or `encode/httpx` (`https://github.com/encode/httpx`)
   - **Why:** Rich class hierarchies, `INHERITS`/`CALLS`/`IMPORTS` cross-file chains, `__init__.py` re-exports, and realistic multi-file impact analysis targets.
