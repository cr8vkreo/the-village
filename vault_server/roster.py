"""Many villagers, few AI brains.

A village can grow large (newcomers move in, children grow up), but only the most useful villagers keep an AI
brain: the "AI roster". Everyone else lives as an NPC: they walk, work the fields, eat, sleep and play like
anyone else, but they don't use the AI at all (no talks, trips or ideas), so the PC doesn't feel them.

Every night the village re-ranks everyone by how useful they've been (ideas that reached the owner, approvals,
finished work, blessings, coins) and moves people on and off the roster. Some people always keep their brain:
the Overseer, the Supervisor, the receptionist and the night owl with the eyes. The roster size comes from
the PC's tier (see hardware.py) and the owner can change it in the Command Center."""
from __future__ import annotations

import random
import uuid

ALWAYS = ("overseer", "supervisor", "receptionist", "archivist")
NEWCOMER_ROLES = ["researcher", "writer", "marketer", "seller", "engineer", "inspector"]
MAX_POPULATION = 30


class Roster:
    def __init__(self, vault):
        self.v = vault
        self.db = vault.db
        self.bus = vault.bus
        self.rng = random.Random()

    def size(self) -> int:
        return int(self.db.get_kv("settings", "ai_roster_size", 0) or self.default_size())

    def default_size(self) -> int:
        hw = getattr(self.v, "hardware", None)
        return hw.tier()["roster"] if hw else 8

    def set_size(self, n: int) -> int:
        n = max(3, min(40, int(n)))
        self.db.set_kv("settings", "ai_roster_size", n)
        self.rerank(announce=True)
        return n

    def npcs(self) -> set:
        return set(self.db.get_kv("world_state", "npcs", []) or [])

    def is_npc(self, cid: str) -> bool:
        return cid in self.npcs()

    def _essential(self, c: dict) -> bool:
        return c.get("is_overseer") or c.get("role") in ALWAYS

    def rerank(self, announce: bool = True) -> dict:
        chars = self.v.engine.characters
        god = getattr(self.v, "god", None)
        econ = getattr(self.v, "economy", None)
        honors = {h["id"]: h["score"] for h in (god.honors() if god else [])}
        adults = [c for c in chars.values() if c.get("role") != "child"]
        essential = [c for c in adults if self._essential(c)]
        others = [c for c in adults if not self._essential(c)]
        score = lambda c: honors.get(c["id"], 0) + (econ.coins(c["id"]) / 25 if econ else 0)
        pins = self.db.get_kv("settings", "roster_pins", {}) or {}        # the owner's own choices win
        others.sort(key=lambda c: ({"ai": 0, "npc": 2}.get(pins.get(c["id"]), 1), -score(c)))
        room = max(0, self.size() - len(essential))
        active = {c["id"] for c in others[:room] if pins.get(c["id"]) != "npc"}
        new_npcs = {c["id"] for c in others if c["id"] not in active}
        old = self.npcs()
        self.db.set_kv("world_state", "npcs", sorted(new_npcs))
        promoted, demoted = old - new_npcs, new_npcs - old
        if announce:
            for cid in promoted & set(chars):
                self.bus.publish("roster", f"{chars[cid]['name']} earned an AI brain again (joined the AI roster).",
                                 actor_id=cid, importance=3)
            for cid in demoted & set(chars):
                self.bus.publish("roster", f"{chars[cid]['name']} now lives as an NPC (not useful enough lately; "
                                 "they can earn their place back).", actor_id=cid, importance=3)
        if promoted or demoted:
            self.bus.broadcast({"kind": "characters_changed"})
        return {"active": sorted(active | {c["id"] for c in essential}), "npcs": sorted(new_npcs)}

    def pin(self, cid: str, mode: str | None) -> dict:
        """The owner decides: always AI, always NPC, or let the ranking decide (None)."""
        pins = self.db.get_kv("settings", "roster_pins", {}) or {}
        if mode in ("ai", "npc"):
            pins[cid] = mode
        else:
            pins.pop(cid, None)
        self.db.set_kv("settings", "roster_pins", pins)
        return self.rerank()

    # ---- newcomers: the village grows when it's doing well
    def maybe_newcomer(self) -> dict | None:
        chars = self.v.engine.characters
        if len([c for c in chars.values() if not c.get("is_overseer")]) >= MAX_POPULATION:
            return None
        econ = getattr(self.v, "economy", None)
        if econ and not econ.treasury_spend(60, "welcoming a newcomer"):
            return None
        from .villages import FIRST, LAST
        used = {c["name"] for c in chars.values()}
        name = next((n for n in (f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}" for _ in range(50))
                     if n not in used), f"Newcomer {uuid.uuid4().hex[:4]}")
        role = self.rng.choice([r for r in NEWCOMER_ROLES if r in self.v.repo.role_names()] or ["researcher"])
        c = self.v.repo.create({"name": name, "role": role,
                                "personality": "New in the village, eager to prove themselves.",
                                "backstory": "Moved here because the village is doing well."})
        self.v.engine.sync_characters()
        self.bus.publish("roster", f"{name} moved into the village as a {role}. (Starts as an NPC until they "
                         "prove useful.)", actor_id=c["id"], importance=3)
        npcs = self.npcs() | {c["id"]}
        self.db.set_kv("world_state", "npcs", sorted(npcs))
        self.bus.broadcast({"kind": "characters_changed"})
        return c

    def nightly(self) -> dict:
        r = self.rerank()
        econ = getattr(self.v, "economy", None)
        if econ and econ.state().get("treasury", 0) >= 200 and self.rng.random() < 0.35:
            self.maybe_newcomer()
        return r
