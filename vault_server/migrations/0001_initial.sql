-- Milestone 1: characters, live character state, relationships, events, world state, settings.

CREATE TABLE characters (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    role                TEXT NOT NULL,
    department          TEXT NOT NULL,
    is_overseer         INTEGER NOT NULL DEFAULT 0,
    appearance          TEXT NOT NULL DEFAULT '{}',   -- JSON
    personality         TEXT NOT NULL DEFAULT '',
    communication_style TEXT NOT NULL DEFAULT '',
    specialty           TEXT NOT NULL DEFAULT '',
    backstory           TEXT NOT NULL DEFAULT '',
    skills              TEXT NOT NULL DEFAULT '[]',   -- JSON list
    tools               TEXT NOT NULL DEFAULT '[]',   -- JSON list
    permissions         TEXT NOT NULL DEFAULT '[]',   -- JSON list
    interests           TEXT NOT NULL DEFAULT '[]',   -- JSON list
    room_preferences    TEXT NOT NULL DEFAULT '{}',   -- JSON {room_id: weight}
    schedule            TEXT NOT NULL DEFAULT '[]',   -- JSON list of blocks
    home_room           TEXT NOT NULL,
    work_room           TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    deleted_at          TEXT
);

CREATE TABLE character_state (
    character_id    TEXT PRIMARY KEY REFERENCES characters(id),
    room_id         TEXT,
    floor           REAL NOT NULL,
    x               REAL NOT NULL,
    state           TEXT NOT NULL,
    activity        TEXT NOT NULL DEFAULT '',
    goal            TEXT,               -- JSON: where it is heading and why
    path            TEXT,               -- JSON list of waypoints still to walk
    spot_index      INTEGER,
    energy          REAL NOT NULL DEFAULT 1.0,
    current_task_id TEXT,
    next_shuffle_at REAL NOT NULL DEFAULT 0,
    updated_at      TEXT NOT NULL
);

CREATE TABLE relationships (
    a_id             TEXT NOT NULL,
    b_id             TEXT NOT NULL,
    familiarity      REAL NOT NULL DEFAULT 0,
    affinity         REAL NOT NULL DEFAULT 0,
    encounters       INTEGER NOT NULL DEFAULT 0,
    last_interaction REAL,
    PRIMARY KEY (a_id, b_id)
);

CREATE TABLE events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,          -- real UTC time
    vault_time REAL NOT NULL,          -- vault minutes since founding
    type       TEXT NOT NULL,
    actor_id   TEXT,
    room_id    TEXT,
    importance INTEGER NOT NULL DEFAULT 1,
    summary    TEXT NOT NULL,
    data       TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_events_type ON events(type);
CREATE INDEX idx_events_actor ON events(actor_id);

CREATE TABLE world_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
