"""The village memory: what the residents remember between jobs and between restarts.

Kinds of memory
  mission         a finished order: what was asked, the plan, and the final result (shared by everyone)
  lesson          what a reviewer corrected, kept for that role ("next time, include the actual steps")
  conversation    a summary of a talk, kept by each person who took part (like AI Town)
  idea            a money idea the residents agreed on
  owner_feedback  what the owner approved or declined, and why

How it's used
  * Planning a new order: the Supervisor sees similar past orders and their results, so a repeat or
    a variation starts from earlier work instead of from scratch.
  * Doing a task: the worker sees lessons for their role and earlier results to build on.
  * Idle brainstorming: they see past ideas and the owner's decisions, so they don't repeat
    themselves and they learn what the owner likes.

Search uses SQLite's built-in full-text index (FTS5) when available, plain word matching otherwise.
No extra model or download is needed.
"""
from __future__ import annotations

import logging
import re
import sqlite3
import uuid

from ..db import utcnow

log = logging.getLogger("vault.memory")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'-]{2,}")
STOP = {"the", "and", "for", "with", "that", "this", "from", "into", "your", "you", "are", "was", "will", "can",
        "how", "what", "about", "make", "put", "together", "page", "one", "our", "their", "have", "has"}


def keywords(text: str) -> list[str]:
    out = []
    for w in WORD.findall(text.lower()):
        w = w.strip("'-")
        if w not in STOP and w not in out:
            out.append(w)
    return out[:24]


class Memory:
    def __init__(self, db):
        self.db = db
        self.fts = False
        try:
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(mid UNINDEXED, title, text)")
            self.fts = True
            # rebuild the index if it's behind (e.g. after restoring a backup)
            n_mem = db.one("SELECT COUNT(*) n FROM memories")["n"]
            n_idx = db.one("SELECT COUNT(*) n FROM memories_fts")["n"]
            if n_mem != n_idx:
                db.execute("DELETE FROM memories_fts")
                for r in db.all("SELECT id, title, text FROM memories"):
                    db.execute("INSERT INTO memories_fts(mid, title, text) VALUES (?,?,?)", (r["id"], r["title"], r["text"]))
        except sqlite3.OperationalError as e:
            log.info("Full-text search not available (%s); using simple word matching for memories", e)

    # ---------- writing ----------
    def add(self, kind: str, title: str, text: str, *, character_id: str | None = None, role: str | None = None,
            mission_id: str | None = None, importance: int = 1) -> str:
        mid = "mem" + uuid.uuid4().hex[:8]
        title, text = title.strip()[:200], text.strip()[:6000]
        self.db.execute("INSERT INTO memories(id, kind, character_id, role, mission_id, title, text, importance, "
                        "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (mid, kind, character_id, role, mission_id, title, text, importance, utcnow()))
        if self.fts:
            self.db.execute("INSERT INTO memories_fts(mid, title, text) VALUES (?,?,?)", (mid, title, text))
        return mid

    def forget(self, mid: str) -> bool:
        n = self.db.execute("DELETE FROM memories WHERE id=?", (mid,)).rowcount
        if self.fts:
            self.db.execute("DELETE FROM memories_fts WHERE mid=?", (mid,))
        return bool(n)

    # ---------- reading ----------
    def search(self, query: str, *, kinds: tuple[str, ...] | None = None, character_id: str | None = None,
               role: str | None = None, limit: int = 3, min_score: float = 0.0) -> list[dict]:
        words = keywords(query)
        if not words:
            return []
        where, params = [], []
        if kinds:
            where.append(f"m.kind IN ({','.join('?' * len(kinds))})")
            params += list(kinds)
        if character_id is not None:
            where.append("(m.character_id=? OR m.character_id IS NULL)")
            params.append(character_id)
        if role is not None:
            where.append("(m.role=? OR m.role IS NULL)")
            params.append(role)
        cond = (" AND " + " AND ".join(where)) if where else ""
        rows = []
        if self.fts:
            q = " OR ".join(f'"{w}"' for w in words)
            try:
                rows = self.db.all(
                    "SELECT m.*, -bm25(memories_fts) AS score FROM memories_fts JOIN memories m ON m.id = memories_fts.mid "
                    f"WHERE memories_fts MATCH ?{cond} ORDER BY score DESC LIMIT ?", (q, *params, limit * 3))
            except sqlite3.OperationalError:
                rows = []
        if not rows and not self.fts:
            cand = self.db.all(f"SELECT m.*, 0 AS score FROM memories m WHERE 1=1{cond} ORDER BY created_at DESC LIMIT 400",
                               tuple(params))
            scored = []
            for r in cand:
                hay = (r["title"] + " " + r["text"]).lower()
                s = sum(1 for w in words if w in hay) / len(words)
                if s > 0:
                    scored.append((s, r))
            scored.sort(key=lambda x: -x[0])
            rows = [dict(r, score=s) for s, r in scored[:limit * 3]]
        out = []
        for r in rows:
            d = dict(r)
            d["score"] = round(float(d.get("score") or 0) * (1 + 0.15 * (d.get("importance") or 1)), 3)
            if d["score"] > min_score:
                out.append(d)
        out.sort(key=lambda d: -d["score"])
        out = out[:limit]
        if out:
            now = utcnow()
            for d in out:
                self.db.execute("UPDATE memories SET uses=uses+1, last_used_at=? WHERE id=?", (now, d["id"]))
        return out

    def recent(self, *, kind: str | None = None, character_id: str | None = None, limit: int = 50) -> list[dict]:
        sql, params = "SELECT * FROM memories WHERE 1=1", []
        if kind:
            sql += " AND kind=?"
            params.append(kind)
        if character_id:
            sql += " AND character_id=?"
            params.append(character_id)
        return [dict(r) for r in self.db.all(sql + " ORDER BY created_at DESC LIMIT ?", (*params, limit))]

    def counts(self) -> dict:
        return {r["kind"]: r["n"] for r in self.db.all("SELECT kind, COUNT(*) n FROM memories GROUP BY kind")}

    @staticmethod
    def as_text(mems: list[dict], limit_chars: int = 900) -> str:
        parts = []
        for m in mems:
            body = m["text"] if len(m["text"]) <= limit_chars else m["text"][:limit_chars].rsplit(" ", 1)[0] + " [...]"
            parts.append(f"- ({m['kind']}, {m['created_at'][:10]}) {m['title']}: {body}")
        return "\n".join(parts)
