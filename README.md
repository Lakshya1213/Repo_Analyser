# RepoMind — AI-Powered GitHub Repository Intelligence Platform

An end-to-end developer intelligence platform combining **Tree-sitter AST parsing**, **NetworkX dependency graphs**, **Code-Aware Hybrid RAG (FAISS + BM25)**, **LangGraph agentic investigation**, and **3-Tier Human-in-the-Loop (HITL)** approval workflows.

## Repository Contents

- **`repomind-website/`** — Complete React + TypeScript + Vite + Tailwind + GSAP + Lenis + React Flow web application featuring:
  - **7-Chapter 3D Scroll Story** scrubbed frame-by-frame from extracted WebP sequences (`public/frames/` & `public/img/`)
  - **Authentication Portal** (Sign In, Create Account, GitHub OAuth simulation, persisted session)
  - **Cyber-Obsidian Developer Workbench:**
    - *Repository Chat* (LangGraph tool-call traces, clickable file/line citations, subtle 3D RAG particle backdrop)
    - *Dependency Explorer* (Interactive React Flow graph + 3D NetworkX Topology toggle + Impact Analysis)
    - *Human Review Center* (Level 2 diff viewer + isolated `git worktree` test logs + revision feedback loop + separate Level 3 PR authorization gate)
    - *Repositories & AST* (GitHub URL ingestion pipeline + 2-Pass AST symbol inventory + 3D Spatial AST / Monolith views)
    - *Audit Log* (Cryptographic attestation chain + interactive 3D HITL Titanium Core)
- **`RepoMind_Detailed_Engineering_Roadmap.pdf`** — 12-page architecture specification and 8-week build blueprint.
- **`*.mp4`** — Source 3D render videos used to generate the scroll-scrubbed and interactive 3D WebP sequences.

## Running the Website Locally

```bash
cd repomind-website
npm install
npm run dev
```

Demo login credentials (or create your own account in the UI):
- **Email:** `alex@repomind.dev`
- **Password:** `Password123!`
