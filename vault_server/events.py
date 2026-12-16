"""Event log + live broadcast.

Everything notable that happens in the Vault becomes an event row in the
database (so it survives restarts and can be filtered later) and is pushed to
every connected browser. Browsers are optional: if none are connected, events
are still recorded, and the simulation never waits for a browser.
"""
from __future__ import annotations

import asyncio
import json
from typing import Callable

from .db import Database, utcnow

QUEUE_SIZE = 500


class EventBus:
    def __init__(self, db: Database, clock_fn: Callable[[], float]):
        self.db = db
        self.clock_fn = clock_fn
        self._subscribers: set[asyncio.Queue] = set()
        self.listeners: list[Callable[[dict], None]] = []  # e.g. the terminal printer

    # ---------- live subscribers (browser connections) ----------
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def broadcast(self, message: dict) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                # A slow or frozen browser tab must never slow the Vault down.
                # Drop its backlog and tell it to reload a full snapshot.
                while not q.empty():
                    q.get_nowait()
                q.put_nowait({"kind": "resync"})

    # ---------- recorded events ----------
    def publish(self, type: str, summary: str, *, actor_id: str | None = None, room_id: str | None = None,
                importance: int = 1, data: dict | None = None) -> dict:
        event = {
            "ts": utcnow(), "vault_time": round(self.clock_fn(), 2), "type": type, "actor_id": actor_id,
            "room_id": room_id, "importance": importance, "summary": summary, "data": data or {},
        }
        cur = self.db.execute(
            "INSERT INTO events(ts, vault_time, type, actor_id, room_id, importance, summary, data) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (event["ts"], event["vault_time"], type, actor_id, room_id, importance, summary, json.dumps(event["data"])),
        )
        event["id"] = cur.lastrowid
        self.broadcast({"kind": "event", "event": event})
        for fn in self.listeners:
            try:
                fn(event)
            except Exception:
                pass
        return event

    def recent(self, limit: int = 100, *, type: str | None = None, actor_id: str | None = None,
               room_id: str | None = None, before_id: int | None = None, min_importance: int = 0) -> list[dict]:
        where, params = ["importance >= ?"], [min_importance]
        for col, val in (("type", type), ("actor_id", actor_id), ("room_id", room_id)):
            if val:
                where.append(f"{col} = ?")
                params.append(val)
        if before_id:
            where.append("id < ?")
            params.append(before_id)
        rows = self.db.all(
            f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", (*params, min(limit, 500))
        )
        out = []
        for r in rows:
            d = dict(r)
            d["data"] = json.loads(d["data"])
            out.append(d)
        return out
