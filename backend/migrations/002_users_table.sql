-- RepoMind Migration 002: Users table for live FastAPI + Supabase Auth portal

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    github_handle TEXT,
    role TEXT NOT NULL DEFAULT 'Developer',
    avatar_initials TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'email',
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email_lower
    ON users (LOWER(email));
