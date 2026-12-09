-- RepoMind Phase 0: Complete 9-Table PostgreSQL Schema (Supabase / PostgreSQL 16)
-- Includes pg_trgm for lexical/fuzzy symbol search and commit-SHA isolation.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 1. Connected GitHub repositories and latest indexed commit
CREATE TABLE IF NOT EXISTS repositories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    github_url TEXT NOT NULL UNIQUE,
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    default_branch TEXT NOT NULL DEFAULT 'main',
    head_commit_sha TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    owner_user_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_repositories_owner_name UNIQUE (owner, name)
);

-- 2. Resumable indexing job state machine
CREATE TABLE IF NOT EXISTS indexing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    commit_sha TEXT,
    stage TEXT NOT NULL DEFAULT 'pending'
        CHECK (stage IN ('pending', 'cloning', 'filtering', 'parsing', 'graph_building', 'embedding', 'ready', 'failed')),
    progress_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    files_total INTEGER NOT NULL DEFAULT 0,
    files_done INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_indexing_jobs_repo_started
    ON indexing_jobs (repo_id, started_at DESC);

-- 3. Filtered source file inventory per commit for SHA-256 incremental diffing
CREATE TABLE IF NOT EXISTS source_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    commit_sha TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    language TEXT,
    sha256_hash TEXT NOT NULL,
    line_count INTEGER NOT NULL DEFAULT 0,
    byte_size INTEGER NOT NULL DEFAULT 0,
    is_ignored BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_source_files_repo_commit_path UNIQUE (repo_id, commit_sha, rel_path)
);

CREATE INDEX IF NOT EXISTS idx_source_files_repo_commit
    ON source_files (repo_id, commit_sha);
CREATE INDEX IF NOT EXISTS idx_source_files_rel_path_trgm
    ON source_files USING GIN (rel_path gin_trgm_ops);

-- 4. Exact AST symbol inventory for lookup_symbol and deterministic citation verification
CREATE TABLE IF NOT EXISTS code_symbols (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    file_id UUID NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    repo_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    symbol_type TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    signature TEXT,
    docstring TEXT,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    CONSTRAINT chk_code_symbols_line_span CHECK (start_line > 0 AND end_line >= start_line)
);

CREATE INDEX IF NOT EXISTS idx_code_symbols_repo_qname
    ON code_symbols (repo_id, qualified_name);
CREATE INDEX IF NOT EXISTS idx_code_symbols_file_id
    ON code_symbols (file_id);
CREATE INDEX IF NOT EXISTS idx_code_symbols_qname_trgm
    ON code_symbols USING GIN (qualified_name gin_trgm_ops);

-- 5. Resolved dependency edges (CALLS, IMPORTS, INHERITS) for SQL + NetworkX rebuilds
CREATE TABLE IF NOT EXISTS dependency_edges (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    source_symbol_id UUID NOT NULL REFERENCES code_symbols(id) ON DELETE CASCADE,
    target_symbol_id UUID REFERENCES code_symbols(id) ON DELETE SET NULL,
    external_target TEXT,
    edge_type TEXT NOT NULL CHECK (edge_type IN ('CALLS', 'IMPORTS', 'INHERITS')),
    call_line INTEGER,
    confidence TEXT NOT NULL DEFAULT 'high' CHECK (confidence IN ('high', 'medium', 'low')),
    CONSTRAINT chk_dependency_edges_target CHECK (target_symbol_id IS NOT NULL OR external_target IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_dependency_edges_repo_source
    ON dependency_edges (repo_id, source_symbol_id);
CREATE INDEX IF NOT EXISTS idx_dependency_edges_repo_target
    ON dependency_edges (repo_id, target_symbol_id);

-- 6. AST-aligned chunks mapping FAISS vector IDs back to exact files and symbols
CREATE TABLE IF NOT EXISTS code_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    symbol_id UUID REFERENCES code_symbols(id) ON DELETE CASCADE,
    file_id UUID NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    faiss_vector_id BIGINT,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    token_count INTEGER NOT NULL DEFAULT 0,
    header_summary TEXT,
    CONSTRAINT uq_code_chunks_file_symbol_idx UNIQUE (file_id, symbol_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_code_chunks_repo_faiss
    ON code_chunks (repo_id, faiss_vector_id);

-- 7. Investigation sessions linked to LangGraph PostgresSaver thread_ids
CREATE TABLE IF NOT EXISTS investigation_threads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    thread_id TEXT NOT NULL UNIQUE,
    permission_level INTEGER NOT NULL DEFAULT 1 CHECK (permission_level IN (1, 2, 3)),
    query TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    token_usage INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_investigation_threads_repo
    ON investigation_threads (repo_id, created_at DESC);

-- 8. Pending and resolved Level 2 / Level 3 HITL approval requests
CREATE TABLE IF NOT EXISTS review_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id TEXT NOT NULL REFERENCES investigation_threads(thread_id) ON DELETE CASCADE,
    gate_level INTEGER NOT NULL CHECK (gate_level IN (2, 3)),
    plan_summary TEXT NOT NULL,
    unified_diffs_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    test_report_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    decision TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending', 'approve', 'revise', 'reject')),
    feedback TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_review_requests_decision
    ON review_requests (decision, created_at DESC);

-- 9. Immutable compliance audit trail for all Level 2 & Level 3 mutations
CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    repo_id UUID REFERENCES repositories(id) ON DELETE SET NULL,
    thread_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    commit_sha TEXT,
    diff_sha256 TEXT,
    decision TEXT NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_repo_ts
    ON audit_logs (repo_id, timestamp DESC);
