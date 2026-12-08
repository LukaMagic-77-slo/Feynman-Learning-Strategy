-- Additive migration. Older local tools may continue writing unowned records.
CREATE TABLE IF NOT EXISTS web_users (
    id UUID PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS web_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES web_users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS web_sessions_expiry ON web_sessions (expires_at);
CREATE TABLE IF NOT EXISTS web_login_limits (
    client_address TEXT PRIMARY KEY,
    window_start TIMESTAMPTZ NOT NULL,
    attempts INTEGER NOT NULL
);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS owner_id UUID REFERENCES web_users(id);
ALTER TABLE chat_history ADD COLUMN IF NOT EXISTS owner_id UUID REFERENCES web_users(id);
CREATE INDEX IF NOT EXISTS conversations_owner_order ON conversations (owner_id, timestamp DESC, id DESC);
CREATE INDEX IF NOT EXISTS chat_history_owner_order ON chat_history (owner_id, chat_id, id);
CREATE TABLE IF NOT EXISTS web_exercises (
    user_id UUID PRIMARY KEY REFERENCES web_users(id),
    exercise_id UUID NOT NULL,
    snapshot JSONB NOT NULL,
    question_result JSONB NOT NULL,
    judge_result JSONB
);
CREATE TABLE IF NOT EXISTS web_operations (
    user_id UUID NOT NULL REFERENCES web_users(id),
    request_id UUID NOT NULL,
    fingerprint TEXT NOT NULL,
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, request_id)
);
