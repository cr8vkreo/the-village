-- Questions residents send to the owner ("The GOD") to understand what he wants.
CREATE TABLE IF NOT EXISTS owner_questions (
    id              TEXT PRIMARY KEY,
    asked_by        TEXT NOT NULL,          -- JSON list of character ids (usually the pair that talked)
    question        TEXT NOT NULL,
    why             TEXT,
    conversation_id TEXT,
    status          TEXT NOT NULL DEFAULT 'open',   -- open | answered | dismissed
    answer          TEXT,
    created_at      TEXT NOT NULL,
    answered_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_owner_questions_status ON owner_questions(status, created_at);
