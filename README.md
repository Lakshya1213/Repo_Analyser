<div align="center">

# RepoMind — AI-Powered GitHub Repository Intelligence Platform

**Codebase comprehension, structural dependency mapping, and sandboxed refactoring with deterministic verification.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=111111)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?style=for-the-badge&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-PostgresSaver-FF6B35?style=for-the-badge)](https://langchain-ai.github.io/langgraph/)
[![Tree-sitter](https://img.shields.io/badge/Tree--sitter-Py%20%7C%20JS%20%7C%20TS-2EA043?style=for-the-badge)](https://tree-sitter.github.io/tree-sitter/)
[![FAISS](https://img.shields.io/badge/Search-FAISS%20%2B%20BM25%20RRF-7C3AED?style=for-the-badge)](https://github.com/facebookresearch/faiss)
[![PostgreSQL](https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)](https://supabase.com/)
[![MongoDB](https://img.shields.io/badge/MongoDB-Atlas-47A248?style=for-the-badge&logo=mongodb&logoColor=white)](https://www.mongodb.com/atlas)

[Architecture](#-system-architecture) • [Core Capabilities](#-core-capabilities) • [Quick Start](#-quick-start-local-laptop) • [API Reference](#-api--sse-endpoints) • [Deployment](#-cloud-deployment-vercel--render) • [Test Suite](#-verification--test-suite)

</div>

---

## Why RepoMind?

Standard code assistants guess from flat text snippets. **RepoMind** treats any GitHub repository as a live, queryable software system by combining:

1. **Two-Pass Tree-sitter AST Parsing** across **Python, JavaScript, and TypeScript** (error-tolerant symbol & cross-file call extraction).
2. **Deterministic NetworkX Call & Import Graphs** (Reverse/Forward BFS blast radius, shortest execution paths, Tarjan SCC circular-dependency detection, and PageRank hub ranking).
3. **Code-Aware Hybrid RAG** fusing dense **FAISS (`BAAI/bge-small-en-v1.5`, offline-cached)** and lexical **BM25 (`rank-bm25`)** with **Reciprocal Rank Fusion (RRF)** and 1-hop graph context expansion.
4. **Citation-Verified LangGraph Investigation Agent** backed by PostgreSQL checkpoints (`PostgresSaver`), tool traces, and deterministic line-range verification against the indexed commit snapshot.
5. **3-Tier Human-in-the-Loop (HITL) Refactoring Sandbox** running edits and tests inside isolated **`git worktree`** branches before any human review or optional PR authorization.

---

## System Architecture

> **Interactive Diagram:** GitHub renders Mermaid diagrams natively — use the top-right controls on the diagram to zoom and pan.

```mermaid
flowchart TB
    subgraph Client["Frontend — React + Vite + TypeScript (repomind-website/)"]
        Scroll["7-Chapter 3D WebP Story (GSAP + Lenis)"]
        AuthUI["Auth & RBAC Portal (Admin / Reviewer / Developer / Viewer)"]
        Workbench["Cyber-Obsidian Workbench (Chat, React Flow Graph, AST, Review Center, Audit Log)"]
    end

    subgraph API["FastAPI Control Plane (backend/api/main.py)"]
        REST["REST Endpoints + SSE Streams (/api/jobs, /api/threads)"]
        Router["Level 1 / Level 2 Intent Router"]
        Verifier["Citation Verifier (Line-Range & Symbol Guard)"]
    end

    subgraph Intelligence["Indexing, Graph & Retrieval Pipeline"]
        Ingest["Shallow Git Cloner + .gitignore / Secret Filter + SHA-256 Hasher"]
        AST["Two-Pass Tree-sitter AST (Python, JS, JSX, TS, TSX)"]
        NX["NetworkX MultiDiGraph (BFS, Tarjan SCC, PageRank, Shortest Path)"]
        RAG["AST Chunker + Offline BGE-small-en-v1.5 + FAISS + BM25 (RRF)"]
    end

    subgraph Execution["Agent & HITL Sandbox"]
        LG["LangGraph Investigator (7 Deterministic Tools)"]
        RF["LangGraph Level 2 Refactor Graph (PostgresSaver interrupt)"]
        WT["Isolated Git Worktree Runner (Diff SHA-256 + Pytest/AST Checks)"]
    end

    subgraph Storage["Dual Database & Artifact Persistence"]
        PG["Supabase PostgreSQL (Repos, Files, Symbols, Edges, Chunks, Sessions, Reviews, Audit, Checkpoints)"]
        MDB["MongoDB Atlas (ast_documents, graph_snapshots, agent_traces, eval_reports, sandbox_artifacts)"]
        Disk["Local / Container Artifacts (Cloned Snapshots, FAISS Indexes, Cached ONNX Model)"]
    end

    Client <-->|"HTTP + SSE (with HTTP Polling Fallback)"| API
    REST --> Ingest --> AST --> NX --> RAG
    Router -->|"Read-Only Q&A"| LG
    Router -->|"Code Change Request"| RF --> WT
    LG --> Verifier --> REST
    AST --> PG & MDB
    NX --> MDB
    RAG --> Disk & PG
    RF --> PG & MDB
```

---

## Core Capabilities

<details open>
<summary><b>1. Two-Pass Tree-sitter AST &amp; NetworkX Graph Engine</b> (<code>backend/parser_graph/</code>)</summary>

<br />

| Stage | Module | What It Does |
| :--- | :--- | :--- |
| **Module Resolution** | `module_resolver.py`, `js_resolver.py` | Resolves Python relative imports (`..`), package roots, `__init__.py` re-exports, and JS/TS module paths + index barrels. |
| **Pass 1 (Declarations)** | `ast_pass1.py`, `js_ts_parser.py` | Extracts modules, classes, functions, methods, signatures, decorators, docstrings, and exact `start_line`–`end_line` spans even if adjacent lines contain syntax errors. |
| **Pass 2 (Wiring)** | `ast_pass2.py` | Walks function/method bodies to link cross-file `CALLS`, `IMPORTS`, and `INHERITS` edges with explicit `high` / `low` confidence and external-package tagging. |
| **Graph Analytics** | `graph_engine.py` | Builds a `NetworkX MultiDiGraph` supporting **Reverse BFS** (upstream blast radius), **Forward BFS** (downstream trace), **Shortest Call Path**, **Tarjan SCC** (circular imports), and **PageRank / In-Degree Hub Ranking**. |

</details>

<details>
<summary><b>2. Code-Aware Hybrid RAG Pipeline</b> (<code>backend/retrieval/</code>)</summary>

<br />

* **AST-Boundary Chunking (`chunker.py`):** Splits source files along real AST symbol boundaries, injects hierarchical file/class context headers, bundles tiny consecutive helpers, and sub-splits oversized blocks cleanly.
* **Offline-First Embeddings (`embedder.py`):** Uses `fastembed` (`BAAI/bge-small-en-v1.5`) with persistent `.ready_*` cache verification, `HF_HUB_OFFLINE=1` when cached, `threads=1`, and `batch_size=16` for low-RAM stability.
* **Hybrid RRF + Graph Expansion (`hybrid_search.py`, `faiss_store.py`, `lexical.py`):** Combines semantic cosine similarity (`FAISS IndexFlatIP`) with exact identifier matching (`BM25Okapi`) via Reciprocal Rank Fusion, then pulls 1-hop graph neighbors (`CALLS` / `INHERITS`) to surface callers and definitions automatically.

</details>

<details>
<summary><b>3. LangGraph Agent &amp; 7 Deterministic Tools</b> (<code>backend/agent/</code>)</summary>

<br />

RepoMind exposes **7 read-only investigation tools** (`backend/agent/tools.py`) to the LLM (`groq` / OpenAI-compatible endpoint, default `openai/gpt-oss-120b`), streams step-by-step tool traces via SSE, saves persistent chat sessions (`investigation_threads` + `chat_sessions`), and verifies every cited file/line span in `citation_verifier.py` against PostgreSQL before displaying answers:

1. `search_code(query, top_k)` — Hybrid FAISS + BM25 RRF retrieval with 1-hop AST graph expansion
2. `lookup_symbol(symbol_name)` — Exact & fuzzy (`pg_trgm`) symbol lookup across classes, functions, and methods
3. `read_code_range(file_path, start, end)` — Reads verified line ranges from the indexed repository snapshot
4. `get_dependencies(target, direction, depth)` — Upstream, downstream, or full-neighborhood NetworkX BFS impact query
5. `find_call_path(source_sym, target_sym)` — Shortest execution/import chain between two symbols
6. `detect_cycles(scope_path)` — Tarjan Strongly Connected Components circular-dependency check
7. `list_directory(rel_path)` — Filtered repository tree navigation

</details>

<details>
<summary><b>4. 3-Tier Human-in-the-Loop (HITL) Workflow &amp; Git Worktree Sandbox</b> (<code>backend/hitl_sandbox/</code>)</summary>

<br />

```mermaid
sequenceDiagram
    actor User as Developer / Reviewer
    participant UI as Workbench & Review Center
    participant Router as Agent Router
    participant Sandbox as Isolated Git Worktree
    participant Gate as PostgresSaver HITL Gate

    User->>UI: Ask architecture question (Read-Only)
    Router-->>UI: Level 1 Autonomous Answer + Verified Citations

    User->>UI: Request code change / refactor
    Router->>Sandbox: Create branch repomind/thr-... in worktree
    Sandbox->>Sandbox: Apply patch + run AST/lint + pytest
    Sandbox->>Gate: Compute diff SHA-256 & pause at interrupt()
    Gate-->>UI: Level 2 Review Card (Diff + Sandbox Test Logs)

    alt Approve (Level 2)
        User->>UI: Approve diff (RBAC checked)
        UI-->>User: Marked approved + ready for Level 3 PR Authorization
    else Request Revisions
        User->>UI: Submit revision instructions
        UI->>Gate: Resume graph with human feedback
    else Reject
        User->>UI: Reject & discard worktree
        UI->>Sandbox: Clean worktree & log immutable audit entry
    end
```

* **RBAC & Immutable Audit Trail:** Every registration, login, Level 2 decision (`Approve` / `Request Revisions` / `Reject`), and Level 3 PR Authorization is recorded in `audit_logs`.
* **Evaluation Suite (`backend/evals/`):** Automated recall, citation precision, latency, and safety harness accessible via UI (`Audit & Evals`) and `scripts/run_evals.py`.

</details>

<details>
<summary><b>5. Interactive Cyber-Obsidian UI</b> (<code>repomind-website/</code>)</summary>

<br />

* **3D Scroll Story (`ScrollStoryPage.tsx`):** 7-chapter WebP frame sequence scrubbed via GSAP + Lenis highlighting RepoMind's architecture.
* **Repository Chat:** Real-time SSE reasoning stream, collapsible `Agent Investigation Steps`, clickable verified citations that open the **Code Inspector Drawer**, and persisted session history.
* **Dependency Explorer:** Interactive React Flow graph (`@xyflow/react`), clickable blast-radius filter (`Upstream` / `Downstream` / `Both`), circular-dependency inspector, and Top Architectural Hubs leaderboard.
* **Repositories & AST:** Live GitHub repository ingestion (public or private with read-only PAT), incremental commit sync, and searchable 2-Pass AST symbol inventory.
* **Human Review Center & Audit Log:** Side-by-side diff inspection, sandbox test output, multi-turn revision loop, Level 3 PR gate, cryptographic audit chain, and live Evaluation runner.

</details>

---

## Repository Layout

```text
Repo_Analyser/
├── backend/
│   ├── api/main.py                 # FastAPI app, REST endpoints, SSE job & agent streams
│   ├── core/config.py              # Pydantic Settings validator & path resolvers
│   ├── core/db.py                  # PostgreSQL pool + MongoDB Atlas client + health probes
│   ├── ingestion/                  # Shallow git cloner, filter engine, SHA-256 hasher, sync pipeline
│   ├── parser_graph/               # Python + JS/TS Tree-sitter AST passes & NetworkX graph engine
│   ├── retrieval/                  # AST chunker, offline BGE embedder, FAISS + BM25 RRF search
│   ├── agent/                      # LangGraph investigator, router, 7 tools, PostgresSaver, citation verifier
│   ├── hitl_sandbox/               # Isolated git worktree runner & review persistence
│   ├── evals/                      # Retrieval & agent evaluation metrics + benchmark suite
│   ├── migrations/                 # SQL schemas (001_initial, 002_users, 003_chat_sessions)
│   ├── scripts/                    # CLI helpers (migrate, ingest_repo, build_graph, build_retrieval, ask_repo, run_evals, reset_data)
│   ├── tests/                      # Phase 0–6 & live API integration pytest suite
│   └── Dockerfile                  # Production Python 3.11 + git image with pre-baked BGE embeddings
├── repomind-website/
│   ├── src/components/scroll/      # 7-chapter 3D scroll showcase landing page
│   ├── src/components/auth/        # Sign In / Create Account / RBAC portal
│   ├── src/components/workspace/   # Chat, React Flow Dependency Explorer, AST, Review Center, Code Drawer
│   ├── src/services/api.ts         # Typed API client with SSE + HTTP polling fallback
│   └── vite.config.ts              # Local /api dev proxy to 127.0.0.1:8000
├── start_repomind.ps1              # One-command local Windows PowerShell launcher
├── .env.example                    # Root environment configuration template
└── RepoMind_Detailed_Engineering_Roadmap.pdf
```

---

## Quick Start (Local Laptop)

### Prerequisites
* **Python 3.11+** & **Node.js 18+** & **Git**
* **Supabase PostgreSQL** connection string (**port `5432`** Session Pooler or Direct connection — required for LangGraph `PostgresSaver`)
* **MongoDB Atlas** URI (`mongodb+srv://...`)
* **LLM API Key** (configured for Groq OpenAI-compatible API by default, e.g. `openai/gpt-oss-120b`)

### 1. Configure Environment & Migrate Databases
Copy `.env.example` to `.env` in the repository root and set `DATABASE_URL`, `MONGODB_URI`, and `LLM_API_KEY`:

```powershell
# From d:\repo_project\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\migrate.py
```

```powershell
# From d:\repo_project\repomind-website
npm install
```

### 2. Launch Both Servers

<details open>
<summary><b>Option A — One-Command Launcher (Windows PowerShell)</b></summary>

```powershell
# From d:\repo_project
.\start_repomind.ps1
```

Useful flags in `start_repomind.ps1`:
* `.\start_repomind.ps1 -NewWindows` — launches Backend and Frontend in separate windows
* `.\start_repomind.ps1 -Reload` — enables Uvicorn auto-reload for backend development
* `.\start_repomind.ps1 -BackendOnly` / `-FrontendOnly` — starts a single service

</details>

<details>
<summary><b>Option B — Two Separate Terminals (Cross-Platform)</b></summary>

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`)**
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Vite + React Frontend (`http://127.0.0.1:5173`)**
```powershell
cd repomind-website
npm run dev
```

</details>

Open **`http://127.0.0.1:5173`** in your browser (or verify backend health at **`http://127.0.0.1:8000/api/health`**), create an account in the Auth Portal, and connect any GitHub repository URL to start indexing!

<details>
<summary><b>CLI Power-User Scripts (<code>backend/scripts/</code>)</b></summary>

```powershell
# Check DB connectivity and extensions
.\.venv\Scripts\python.exe scripts\verify_phase0.py

# Ingest + AST + Graph + Hybrid Index via CLI
.\.venv\Scripts\python.exe scripts\ingest_repo.py https://github.com/encode/httpx
.\.venv\Scripts\python.exe scripts\build_graph.py --repo encode/httpx
.\.venv\Scripts\python.exe scripts\build_retrieval.py --repo encode/httpx

# Ask the LangGraph agent directly from CLI
.\.venv\Scripts\python.exe scripts\ask_repo.py --repo encode/httpx "How does URL joining handle relative paths?"

# Run evaluation benchmark suite
.\.venv\Scripts\python.exe scripts\run_evals.py

# Wipe all indexed repository data & start fresh
.\.venv\Scripts\python.exe scripts\reset_data.py
```

</details>

---

## API & SSE Endpoints

<details>
<summary><b>Click to expand full FastAPI endpoint table (<code>backend/api/main.py</code>)</b></summary>

| Group | Method & Path | Description |
| :--- | :--- | :--- |
| **System** | `GET /api/health` | Verifies PostgreSQL extensions (`pg_trgm`, `pgcrypto`), tables, and MongoDB Atlas collections. |
| **Auth** | `POST /api/auth/register`, `POST /api/auth/login` | Account creation & login with workspace RBAC role (`admin`, `reviewer`, `developer`, `viewer`). |
| **Repositories** | `GET /api/repos`, `POST /api/repos`, `POST /api/repos/{repo_id}/sync` | List repos, trigger async clone + AST + graph + FAISS/BM25 indexing, or sync latest commit. |
| **Jobs (SSE + Poll)** | `GET /api/jobs/{job_id}`, `GET /api/jobs/{job_id}/stream` | Live indexing progress (`pending` → `cloning` → `filtering` → `parsing_ast` → `building_graph` → `embedding` → `ready`). |
| **Code & AST** | `GET /api/repos/{repo_id}/files`, `GET /api/repos/{repo_id}/symbols` | Filtered repository file browser (supports file content reads) and searchable AST symbol catalog. |
| **Graph & Search** | `GET /api/repos/{repo_id}/graph`, `GET /api/repos/{repo_id}/impact`, `GET /api/repos/{repo_id}/search` | Full graph nodes/edges, cycles & hubs, BFS blast-radius lookup, and Hybrid RRF code search. |
| **Agent & Chat** | `POST /api/repos/{repo_id}/ask`, `GET /api/threads/{thread_id}/stream`, `GET /api/repos/{repo_id}/sessions` | Start Level 1/2 investigation, stream tool-call SSE events, and restore saved conversation history. |
| **HITL Reviews** | `GET /api/reviews`, `POST /api/reviews/{thread_id}/decide`, `approve-level2`, `request-revisions`, `reject`, `authorize-pr` | Inspect diffs + sandbox logs, submit human decisions, loop revisions, and gate Level 3 PR authorization. |
| **Governance** | `GET /api/audit-logs`, `GET /api/evals/latest`, `POST /api/evals/run` | Query immutable audit events and run or inspect evaluation suite metrics. |

</details>

---

## Cloud Deployment (Vercel + Render)

RepoMind is configured for decoupled production hosting on **Vercel (Frontend)** + **Render Docker Web Service (Backend)** + **Supabase** + **MongoDB Atlas**:

1. **Backend on Render (Docker):**
   * **Root Directory:** `backend` (uses [backend/Dockerfile](backend/Dockerfile), which installs `git`, Python dependencies, and **pre-bakes `BAAI/bge-small-en-v1.5`** into `/app/data/models` during build to avoid runtime download spikes).
   * **Environment Variables:** `DATABASE_URL` (port `5432`), `MONGODB_URI`, `MONGODB_DB_NAME`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL`, `WORKSPACE_STORAGE_DIR=/app/data/workspaces`, `FAISS_INDEX_DIR=/app/data/faiss`, `MODEL_CACHE_DIR=/app/data/models`, `EMBEDDING_MODEL_NAME=BAAI/bge-small-en-v1.5`, and `CORS_ORIGINS=https://<your-vercel-domain>.vercel.app`.
2. **Frontend on Vercel:**
   * **Root Directory:** `repomind-website` (Vite framework preset).
   * **Environment Variable:** `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`.
3. **Reliability Note:** Both job and agent SSE endpoints emit `: keepalive` heartbeats, and [api.ts](repomind-website/src/services/api.ts) automatically falls back to `GET /api/jobs/{jobId}` HTTP polling if a proxy closes an idle SSE connection.

<details>
<summary><b>Environment Variables Reference (<code>.env.example</code>)</b></summary>

| Variable | Required | Purpose |
| :--- | :---: | :--- |
| `DATABASE_URL` | Yes | Supabase PostgreSQL Session Pooler / Direct URI (`port 5432` required for `PostgresSaver`) |
| `MONGODB_URI` | Yes | MongoDB Atlas cluster URI for AST trees, NetworkX snapshots, traces & eval reports |
| `MONGODB_DB_NAME` | No | MongoDB database name (default: `repomind`) |
| `LLM_API_KEY` | Yes* | Groq / OpenAI-compatible key for LangGraph investigation & refactoring (*required for AI Q&A) |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_BASE_URL` | No | Defaults to `groq` / `openai/gpt-oss-120b` / `https://api.groq.com/openai/v1` |
| `GITHUB_TOKEN` | No | Optional PAT to increase GitHub rate limits or clone private repositories |
| `CORS_ORIGINS` | No | Comma-separated allowed frontend URLs for FastAPI CORS |
| `WORKSPACE_STORAGE_DIR` / `FAISS_INDEX_DIR` / `MODEL_CACHE_DIR` | No | Storage paths for cloned repos, FAISS indexes, and offline BGE weights |

</details>

---

## Verification & Test Suite

Run the phase-by-phase backend suite or frontend production build locally:

```powershell
# Backend tests (Phases 0–6 + live API bridge)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend TypeScript check & Vite bundle
cd repomind-website
npm run build
```

<details>
<summary><b>View Test Coverage Matrix (<code>backend/tests/</code>)</b></summary>

| Test File | Scope Covered |
| :--- | :--- |
| `test_phase0_setup.py` | Env config validation, Supabase schema & extensions, MongoDB collections |
| `test_phase1_ingestion.py` | Shallow clone, `.gitignore` + secret filtering, SHA-256 content-addressable storage |
| `test_phase2_ast_graph.py` | Python 2-Pass Tree-sitter AST, cross-file wiring, BFS, Tarjan SCC, PageRank hubs |
| `test_phase2_js_ts.py` | JavaScript, JSX, TypeScript & TSX AST symbol extraction and module resolution |
| `test_phase3_retrieval.py` | Offline BGE caching, AST chunking, Hybrid RRF + 1-hop graph Recall@5 benchmark |
| `test_phase4_agent.py` | LangGraph 7-tool investigator, citation verification, SSE streaming |
| `test_phase5_hitl_sandbox.py` | Git worktree isolation, diff SHA-256, `PostgresSaver` `interrupt()` & revision/approve flow |
| `test_phase6_evals_and_polish.py` | RBAC enforcement, audit logs, and automated evaluation runner |
| `test_api_live_bridge.py` | Live FastAPI `/api/health`, auth, and repository listing integration |

</details>
