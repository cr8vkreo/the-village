"""Character profiles: create, read, update, soft-delete.

Characters are data, not code. A role template (data/roles.json) supplies
defaults; every field can be edited per character from the UI or API.
Deleting is a soft delete: the profile disappears from the Vault but its
history (events, later memories and work records) is kept.
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from ..db import Database, utcnow
from ..inference.brains import CONNECTED, LABELS, PROVIDER_IDS
from ..world.layout import Layout

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
JSON_FIELDS = ("appearance", "skills", "tools", "permissions", "interests", "room_preferences", "schedule")
SCHEDULE_KINDS = {"work", "break", "rest", "free", "social"}
ROOM_PLACEHOLDERS = {"@home", "@work", "@preferred"}
TIME_RE = re.compile(r"^(\d{2}):(\d{2})$")

DEFAULT_APPEARANCE = {"suit": "#3c6e8f", "accent": "#e0b040", "skin": "#d2a27f", "hair": "#3a2a1a", "hair_style": "short"}


class CharacterError(ValueError):
    pass


def load_roles() -> dict:
    return json.loads((DATA_DIR / "roles.json").read_text(encoding="utf-8"))


def parse_hhmm(value: str) -> int:
    m = TIME_RE.match(value)
    if not m:
        raise CharacterError(f"Time '{value}' must look like HH:MM")
    h, mnt = int(m.group(1)), int(m.group(2))
    if h > 24 or mnt > 59 or (h == 24 and mnt):
        raise CharacterError(f"Time '{value}' is out of range")
    return h * 60 + mnt


class ScheduleBlock(BaseModel):
    start: str
    end: str
    kind: str
    room: str

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        if v not in SCHEDULE_KINDS:
            raise ValueError(f"kind must be one of {sorted(SCHEDULE_KINDS)}")
        return v


class CharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    role: str
    department: str | None = None
    specialty: str = ""
    personality: str = ""
    communication_style: str = ""
    backstory: str = ""
    interests: list[str] | None = None
    skills: list[str] | None = None
    tools: list[str] | None = None
    permissions: list[str] | None = None
    appearance: dict[str, str] | None = None
    room_preferences: dict[str, float] | None = None
    schedule: list[ScheduleBlock] | None = None
    home_room: str | None = None
    work_room: str | None = None
    is_overseer: bool = False
    provider: str | None = None   # brain: None/empty = Vault default
    model: str | None = None
    id: str | None = None


class CharacterPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    department: str | None = None
    specialty: str | None = None
    personality: str | None = None
    communication_style: str | None = None
    backstory: str | None = None
    interests: list[str] | None = None
    skills: list[str] | None = None
    tools: list[str] | None = None
    permissions: list[str] | None = None
    appearance: dict[str, str] | None = None
    room_preferences: dict[str, float] | None = None
    schedule: list[ScheduleBlock] | None = None
    home_room: str | None = None
    work_room: str | None = None
    provider: str | None = None   # "" clears back to the Vault default
    model: str | None = None


class CharacterRepo:
    def __init__(self, db: Database, layout: Layout):
        self.db = db
        self.layout = layout
        self.roles = load_roles()

    # ---------- reads ----------
    def list(self, include_deleted: bool = False) -> list[dict]:
        sql = "SELECT * FROM characters" + ("" if include_deleted else " WHERE deleted_at IS NULL")
        return [self._row(r) for r in self.db.all(sql + " ORDER BY is_overseer DESC, created_at")]

    def get(self, cid: str, include_deleted: bool = False) -> dict | None:
        row = self.db.one("SELECT * FROM characters WHERE id=?", (cid,))
        if not row or (row["deleted_at"] and not include_deleted):
            return None
        return self._row(row)

    def role_names(self) -> list[str]:
        return [k for k in self.roles if not k.startswith("_")]

    # ---------- writes ----------
    def create(self, data: CharacterIn | dict) -> dict:
        if isinstance(data, dict):
            data = CharacterIn(**data)
        if data.role not in self.role_names():
            raise CharacterError(f"Unknown role '{data.role}'. Known roles: {', '.join(self.role_names())}")
        tpl = self.roles[data.role]
        is_overseer = data.is_overseer or data.role == "overseer"
        if is_overseer and self.db.one("SELECT 1 FROM characters WHERE is_overseer=1 AND deleted_at IS NULL"):
            raise CharacterError("The Vault already has an Overseer. There can only be one.")
        cid = data.id or _slug(data.name)
        if self.db.one("SELECT 1 FROM characters WHERE id=?", (cid,)):
            cid = f"{cid}-{uuid.uuid4().hex[:4]}"
        schedule = [b.model_dump() for b in data.schedule] if data.schedule else tpl.get(
            "schedule", self.roles["_default_worker_schedule"])
        record = {
            "id": cid,
            "name": data.name.strip(),
            "role": data.role,
            "department": data.department or tpl["department"],
            "is_overseer": 1 if is_overseer else 0,
            "appearance": {**DEFAULT_APPEARANCE, **(data.appearance or {})},
            "personality": data.personality,
            "communication_style": data.communication_style,
            "specialty": data.specialty,
            "backstory": data.backstory,
            "skills": data.skills if data.skills is not None else tpl["skills"],
            "tools": data.tools if data.tools is not None else tpl["tools"],
            "permissions": data.permissions if data.permissions is not None else tpl["permissions"],
            "interests": data.interests or [],
            "room_preferences": data.room_preferences or tpl["room_preferences"],
            "schedule": schedule,
            "home_room": data.home_room or tpl["home_room"],
            "work_room": data.work_room or tpl["work_room"],
            "provider": (data.provider or "").strip() or None,
            "model": (data.model or "").strip() or None,
        }
        self._validate(record)
        now = utcnow()
        cols = list(record) + ["created_at", "updated_at"]
        vals = [json.dumps(record[c]) if c in JSON_FIELDS else record[c] for c in record] + [now, now]
        self.db.execute(
            f"INSERT INTO characters({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals
        )
        return self.get(cid)

    def update(self, cid: str, patch: CharacterPatch | dict) -> dict:
        current = self.get(cid)
        if not current:
            raise CharacterError(f"No character '{cid}'")
        if isinstance(patch, dict):
            patch = CharacterPatch(**patch)
        changes = patch.model_dump(exclude_unset=True)
        if "schedule" in changes and changes["schedule"] is not None:
            changes["schedule"] = [ScheduleBlock(**b).model_dump() if isinstance(b, dict) else b for b in changes["schedule"]]
        if "appearance" in changes and changes["appearance"] is not None:
            changes["appearance"] = {**current["appearance"], **changes["appearance"]}
        brain = {k: (str(changes.pop(k)).strip() or None) for k in ("provider", "model")
                 if k in changes and changes[k] is not None}
        changes = {k: v for k, v in changes.items() if v is not None}
        changes.update(brain)
        if brain.get("model", "x") is None:      # clearing the model clears the provider too
            changes["provider"] = None
        if not changes:
            return current
        merged = {**current, **changes}
        self._validate(merged)
        sets = ", ".join(f"{k}=?" for k in changes) + ", updated_at=?"
        vals = [json.dumps(v) if k in JSON_FIELDS else v for k, v in changes.items()] + [utcnow(), cid]
        self.db.execute(f"UPDATE characters SET {sets} WHERE id=?", vals)
        return self.get(cid)

    def delete(self, cid: str) -> None:
        current = self.get(cid)
        if not current:
            raise CharacterError(f"No character '{cid}'")
        if current["is_overseer"]:
            raise CharacterError("The Overseer cannot be removed. Edit its profile instead.")
        self.db.execute("UPDATE characters SET deleted_at=? WHERE id=?", (utcnow(), cid))
        self.db.execute("DELETE FROM character_state WHERE character_id=?", (cid,))

    def seed_if_empty(self) -> int:
        seeds = json.loads((DATA_DIR / "seed_characters.json").read_text(encoding="utf-8"))
        if self.db.one("SELECT 1 FROM characters LIMIT 1"):
            return self._add_new_seeds(seeds)
        for s in seeds:
            self.create(s)
        self.db.set_kv("settings", "seeds_known", [s["id"] for s in seeds])
        return len(seeds)

    def _add_new_seeds(self, seeds: list[dict]) -> int:
        """Residents added to the seed list in an update join existing Vaults once.
        Anyone the owner deleted is never brought back."""
        known = set(self.db.get_kv("settings", "seeds_known", None) or
                    [r["id"] for r in self.db.all("SELECT id FROM characters")])
        added = 0
        for s in seeds:
            if s["id"] in known:
                continue
            known.add(s["id"])
            if not self.db.one("SELECT 1 FROM characters WHERE id=?", (s["id"],)):
                self.create(s)
                added += 1
        self.db.set_kv("settings", "seeds_known", sorted(known))
        return added

    # ---------- internals ----------
    def _validate(self, rec: dict) -> None:
        rooms = self.layout.rooms
        if rec.get("provider") and rec["provider"] not in PROVIDER_IDS:
            raise CharacterError(f"Unknown AI provider '{rec['provider']}'. Known: {', '.join(sorted(PROVIDER_IDS))}")
        if rec.get("provider") and rec["provider"] not in CONNECTED:
            raise CharacterError(f"{LABELS[rec['provider']]} is not connected to the Vault yet. "
                                 "Pick a local model for now.")
        if rec.get("provider") == "anthropic" and rec.get("model") and not str(rec["model"]).startswith("claude-"):
            raise CharacterError("Pick one of the Claude models for a Claude brain")
        if rec.get("provider") and not rec.get("model"):
            raise CharacterError("Pick a model for that provider, or clear both to use the Vault default")
        for key in ("home_room", "work_room"):
            if rec[key] not in rooms:
                raise CharacterError(f"{key} '{rec[key]}' is not a room")
        for room_id in rec["room_preferences"]:
            if room_id not in rooms:
                raise CharacterError(f"room_preferences mentions unknown room '{room_id}'")
        blocks = rec["schedule"]
        if not blocks:
            raise CharacterError("Schedule needs at least one block")
        cursor = 0
        for b in sorted(blocks, key=lambda b: parse_hhmm(b["start"])):
            start, end = parse_hhmm(b["start"]), parse_hhmm(b["end"])
            if end <= start:
                raise CharacterError(f"Schedule block {b['start']}-{b['end']} ends before it starts")
            if start != cursor:
                raise CharacterError(f"Schedule has a gap or overlap at {b['start']} (blocks must cover 00:00-24:00)")
            if b["room"] not in rooms and b["room"] not in ROOM_PLACEHOLDERS:
                raise CharacterError(f"Schedule room '{b['room']}' is not a room")
            cursor = end
        if cursor != 24 * 60:
            raise CharacterError("Schedule must end at 24:00")

    @staticmethod
    def _row(row) -> dict[str, Any]:
        d = dict(row)
        for k in JSON_FIELDS:
            d[k] = json.loads(d[k])
        d["is_overseer"] = bool(d["is_overseer"])
        return d


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:24] or uuid.uuid4().hex[:8]
