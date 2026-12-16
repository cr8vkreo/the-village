-- Milestones 2, 3 and 5: missions from the owner, tasks for workers, conversations between residents.

CREATE TABLE missions (
    id           TEXT PRIMARY KEY,
    instruction  TEXT NOT NULL,          -- the owner's words
    status       TEXT NOT NULL,          -- planning | in_progress | reporting | completed | failed
    plan         TEXT,                   -- JSON: the Overseer's plan as returned by the model (validated)
    report       TEXT,                   -- JSON: final report to the owner
    error        TEXT,
    created_at   TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE tasks (
    id               TEXT PRIMARY KEY,
    mission_id       TEXT REFERENCES missions(id),
    key              TEXT NOT NULL,      -- t1, t2 ... inside its mission
    title            TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    objective        TEXT NOT NULL DEFAULT '',
    priority         TEXT NOT NULL DEFAULT 'high',
    role             TEXT NOT NULL,
    assigned_to      TEXT,
    collaborate_with TEXT,               -- role to brainstorm with before working
    status           TEXT NOT NULL,      -- assigned | in_progress | under_review | revision_requested | blocked | completed | failed
    depends_on       TEXT NOT NULL DEFAULT '[]',
    required_tools   TEXT NOT NULL DEFAULT '[]',
    expected_output  TEXT NOT NULL DEFAULT '',
    actual_output    TEXT,               -- JSON from the worker
    errors           TEXT,
    review_status    TEXT,               -- accepted | revise
    review_notes     TEXT,
    revision_count   INTEGER NOT NULL DEFAULT 0,
    approval_required INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    started_at       TEXT,
    completed_at     TEXT
);
CREATE INDEX idx_tasks_mission ON tasks(mission_id);
CREATE INDEX idx_tasks_status ON tasks(status);

CREATE TABLE conversations (
    id           TEXT PRIMARY KEY,
    kind         TEXT NOT NULL,          -- work | report | casual
    topic        TEXT NOT NULL,
    reason       TEXT NOT NULL,
    room_id      TEXT,
    participants TEXT NOT NULL,          -- JSON list of character ids
    status       TEXT NOT NULL,          -- active | ended | interrupted | failed
    end_reason   TEXT,
    outcome      TEXT,                   -- JSON summary/ideas/agreed approach
    task_id      TEXT,
    mission_id   TEXT,
    started_at   TEXT NOT NULL,
    ended_at     TEXT
);

CREATE TABLE messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    speaker_id      TEXT NOT NULL,
    text            TEXT NOT NULL,
    ts              TEXT NOT NULL,
    vault_time      REAL NOT NULL
);
CREATE INDEX idx_messages_conv ON messages(conversation_id);
