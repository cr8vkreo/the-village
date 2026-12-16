-- The owner's files: what the village knows (the Library), plus daily briefs from the Overseer.
CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,      -- relative to the Village Files folder
    folder      TEXT NOT NULL,             -- Library | My Businesses | Objectives | Finished Work
    title       TEXT NOT NULL,
    kind        TEXT NOT NULL,             -- file extension
    size        INTEGER NOT NULL DEFAULT 0,
    mtime       REAL NOT NULL DEFAULT 0,
    category    TEXT,                      -- topic or business it belongs to
    summary     TEXT,                      -- written by the receptionist (AI): marked as such in the UI
    tags        TEXT,                      -- JSON list
    body        TEXT,                      -- extracted text (capped)
    status      TEXT NOT NULL DEFAULT 'new',  -- new | indexed | unreadable
    note        TEXT,
    added_at    TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);

CREATE TABLE IF NOT EXISTS daily_briefs (
    id          TEXT PRIMARY KEY,
    day         INTEGER NOT NULL,          -- village day number
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,             -- markdown
    file        TEXT,                      -- where it was saved (relative to Village Files)
    created_at  TEXT NOT NULL
);

ALTER TABLE quests ADD COLUMN archived_file TEXT;
ALTER TABLE missions ADD COLUMN result_file TEXT;
