"""SQLite persistence with numbered migrations.

Why SQLite: it is a single file, needs no server, survives restarts, and is
built into Python. WAL mode lets the UI read while the simulation writes.

Migrations: every schema change is a new numbered .sql file in
vault_server/migrations/. On startup, unapplied files run in order. Before
migrating an existing database, a timestamped backup copy is made, so an
update can never silently destroy data.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str, backup_dir: str | None = None):
        self.path = path
        self.backup_dir = backup_dir
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.applied_migrations = self.migrate()

    # ---------- migrations ----------
    def migrate(self) -> list[str]:
        with self._lock:
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            done = {r[0] for r in self.conn.execute("SELECT version FROM schema_migrations")}
            pending = sorted(p for p in MIGRATIONS_DIR.glob("*.sql") if p.stem not in done)
            if pending and done and self.path != ":memory:":
                self._backup(reason="pre-migration")
            applied = []
            for mig in pending:
                sql = mig.read_text(encoding="utf-8")
                try:
                    self.conn.execute("BEGIN")
                    for statement in _split_sql(sql):
                        self.conn.execute(statement)
                    self.conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)", (mig.stem, utcnow())
                    )
                    self.conn.execute("COMMIT")
                    applied.append(mig.stem)
                except Exception:
                    self.conn.execute("ROLLBACK")
                    raise
            return applied

    def schema_version(self) -> str | None:
        row = self.one("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1")
        return row["version"] if row else None

    def _backup(self, reason: str) -> str | None:
        if not self.backup_dir:
            return None
        Path(self.backup_dir).mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = Path(self.backup_dir) / f"vault-{stamp}-{reason}.db"
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        shutil.copy2(self.path, dest)
        return str(dest)

    def backup(self) -> str | None:
        """Consistent online backup using SQLite's backup API."""
        if self.path == ":memory:" or not self.backup_dir:
            return None
        Path(self.backup_dir).mkdir(parents=True, exist_ok=True)
        dest = Path(self.backup_dir) / f"vault-{datetime.now().strftime('%Y%m%d-%H%M%S')}-manual.db"
        with self._lock:
            target = sqlite3.connect(dest)
            self.conn.backup(target)
            target.close()
        return str(dest)

    # ---------- helpers ----------
    def execute(self, sql: str, params=()):
        with self._lock:
            return self.conn.execute(sql, params)

    def executemany(self, sql: str, rows):
        with self._lock:
            self.conn.execute("BEGIN")
            try:
                self.conn.executemany(sql, rows)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    def one(self, sql: str, params=()):
        with self._lock:
            return self.conn.execute(sql, params).fetchone()

    def all(self, sql: str, params=()):
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    # key/value stores
    def get_kv(self, table: str, key: str, default=None):
        assert table in ("world_state", "settings")
        row = self.one(f"SELECT value FROM {table} WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set_kv(self, table: str, key: str, value) -> None:
        assert table in ("world_state", "settings")
        self.execute(
            f"INSERT INTO {table}(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )

    def size_bytes(self) -> int:
        if self.path == ":memory:":
            return 0
        total = 0
        for suffix in ("", "-wal", "-shm"):
            p = Path(self.path + suffix)
            if p.exists():
                total += p.stat().st_size
        return total

    def close(self) -> None:
        with self._lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                self.conn.close()


def _split_sql(sql: str) -> list[str]:
    # Strip comment lines, split on ';'. Migrations must not use ';' inside strings.
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
