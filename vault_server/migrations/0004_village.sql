-- The Vault becomes a village: positions are (x, y) on a tile map, the village changes over time,
-- residents remember, and agreed ideas become quests for the owner.

-- Old positions were (floor, x) inside the vault and mean nothing on the village map: everyone
-- respawns at home or at work. Characters, missions, conversations and history are untouched.
DELETE FROM character_state;
ALTER TABLE character_state ADD COLUMN y REAL NOT NULL DEFAULT 0;
ALTER TABLE character_state ADD COLUMN facing TEXT NOT NULL DEFAULT 'down';

CREATE TABLE world_objects (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,           -- tree | crop | flowers
    location_id TEXT NOT NULL,
    x           INTEGER NOT NULL,
    y           INTEGER NOT NULL,
    stage       INTEGER NOT NULL DEFAULT 0,
    planted_at  REAL NOT NULL,           -- vault minutes
    updated_at  REAL NOT NULL,           -- vault minutes of the last growth step
    created_by  TEXT,
    data        TEXT
);

CREATE TABLE quests (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    idea            TEXT NOT NULL,
    why             TEXT NOT NULL DEFAULT '',
    first_steps     TEXT NOT NULL DEFAULT '[]',   -- JSON list
    needs           TEXT NOT NULL DEFAULT '[]',   -- JSON list: what it would need (internet, money, accounts...)
    proposed_by     TEXT NOT NULL,                -- JSON list of 2 character ids
    conversation_id TEXT,
    status          TEXT NOT NULL,                -- pending | approved | declined | done | failed
    owner_note      TEXT,
    mission_id      TEXT,
    created_at      TEXT NOT NULL,
    decided_at      TEXT
);

CREATE TABLE memories (
    id           TEXT PRIMARY KEY,
    kind         TEXT NOT NULL,      -- mission | lesson | conversation | idea | owner_feedback
    character_id TEXT,               -- whose memory (NULL = shared village memory)
    role         TEXT,               -- for lessons: which role it helps
    mission_id   TEXT,
    title        TEXT NOT NULL,
    text         TEXT NOT NULL,
    importance   INTEGER NOT NULL DEFAULT 1,
    uses         INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX memories_kind ON memories(kind, character_id);
