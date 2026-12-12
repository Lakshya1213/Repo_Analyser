-- RepoMind Phase 6/Chat Persistence: Store multi-turn conversation sessions & full messages in PostgreSQL
ALTER TABLE investigation_threads
    ADD COLUMN IF NOT EXISTS session_id TEXT,
    ADD COLUMN IF NOT EXISTS session_title TEXT,
    ADD COLUMN IF NOT EXISTS response_json JSONB;

CREATE INDEX IF NOT EXISTS idx_investigation_threads_repo_session
    ON investigation_threads (repo_id, session_id, created_at ASC);
