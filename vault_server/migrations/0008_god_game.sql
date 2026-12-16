-- The God game: decisions for the owner, buildings the villagers construct, announcements.
CREATE TABLE IF NOT EXISTS god_events (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    title       TEXT NOT NULL,
    text        TEXT NOT NULL,
    options     TEXT NOT NULL,             -- JSON list of {id, label, detail, cost}
    data        TEXT,                      -- JSON
    status      TEXT NOT NULL DEFAULT 'open',   -- open | decided | expired
    choice      TEXT,
    result      TEXT,
    created_at  TEXT NOT NULL,
    created_vm  REAL NOT NULL,             -- village minutes
    decided_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_god_events_status ON god_events(status);

CREATE TABLE IF NOT EXISTS village_buildings (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    purpose     TEXT NOT NULL,
    quest_id    TEXT,
    lot_id      TEXT,                      -- NULL until a place is chosen
    style       TEXT NOT NULL,
    icon        TEXT NOT NULL,
    status      TEXT NOT NULL,             -- planned | building | done
    progress    INTEGER NOT NULL DEFAULT 0,
    needed      INTEGER NOT NULL DEFAULT 6,
    built_by    TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL,
    done_at     TEXT
);

CREATE TABLE IF NOT EXISTS announcements (
    id          TEXT PRIMARY KEY,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    created_vm  REAL NOT NULL
);
