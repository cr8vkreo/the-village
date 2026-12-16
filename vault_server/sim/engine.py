"""The living-village simulation loop.

Every tick (default 0.5 s) the engine:
  1. advances the vault clock (only while the host is running and not paused),
  2. asks each character's intent providers what it should be doing and picks
     the most important one (routine now; assignments plug in at Milestone 3),
  3. walks characters toward their goal along real paths around the village map,
  4. detects encounters between characters who share a room,
  5. periodically saves everything to the database.

No AI model is called here. That is intentional: movement and routines must
stay cheap so the Vault keeps living even when Ollama is offline or busy.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from ..characters.repo import CharacterRepo
from ..db import Database, utcnow
from ..events import EventBus
from ..world.layout import Layout, step_along
from .activities import VillageLife
from .clock import VaultClock
from .sky import Sky, real_clock_target
from .routine import Intent, routine_intent
from .states import CharState, Priority

log = logging.getLogger("vault.sim")

ENCOUNTER_COOLDOWN_MIN = 120     # vault minutes before the same pair re-acknowledge
BUBBLE_SECONDS = 4.0
MAX_TICK_DT = 2.0                # if the host stalls/sleeps, don't fast-forward the world

ENERGY_RATE = {  # change per vault minute
    "work": -0.0012, "break": 0.004, "rest": 0.003, "free": 0.0005, "social": 0.0005, "assignment": -0.0015,
    "night_shift": -0.001,
}

# the places in front of buildings, and the building you go into from there
ROOM_BUILDING = {"research": "library", "archives": "archive", "overseer": "townhall", "engineering": "workshop",
                 "inspection": "inspect", "cafeteria": "cafe", "server": "machine"}
COTTAGES = ["cottage1", "cottage2", "cottage3"]
NIGHT_START, NIGHT_END = 22 * 60, 6.5 * 60
WORKING_STATES = {"working", "researching", "reporting", "awaiting_approval"}


def is_night(minute_of_day: float) -> bool:
    return minute_of_day >= NIGHT_START or minute_of_day < NIGHT_END


IntentProvider = Callable[[dict, "Runtime", VaultClock], "Intent | None"]


@dataclass
class Runtime:
    character_id: str
    x: float
    y: float
    room_id: str | None
    state: str
    activity: str = ""
    goal: dict | None = None
    path: list = field(default_factory=list)
    spot_index: int | None = None
    energy: float = 1.0
    current_task_id: str | None = None
    next_shuffle_at: float = 0.0
    facing: str = "down"
    bubble: str | None = None
    bubble_until: float = 0.0
    inside: str | None = None       # the building they're inside (sleeping at home, working at their desk)

    def public(self) -> dict:
        return {
            "id": self.character_id, "x": round(self.x, 3), "y": round(self.y, 3),
            "room_id": self.room_id, "state": self.state, "activity": self.activity,
            "goal_room": (self.goal or {}).get("room_id"), "energy": round(self.energy, 3),
            "facing": self.facing, "bubble": self.bubble if self.bubble_until > time.time() else None,
            "conversation": None,
            "current_task_id": self.current_task_id, "inside": self.inside,
        }


class SimulationEngine:
    def __init__(self, db: Database, layout: Layout, repo: CharacterRepo, bus: EventBus, config: dict):
        self.db = db
        self.layout = layout
        self.repo = repo
        self.bus = bus
        self.cfg = config["simulation"]
        seed = self.cfg.get("seed")
        self.rng = random.Random(seed)
        self.clock = VaultClock(db.get_kv("world_state", "clock_minutes", 7 * 60.0))
        self.sky = Sky(db)
        self._mode_checked = 0.0
        self._mode = "fast"
        self.paused: bool = db.get_kv("world_state", "paused", False)
        self.characters: dict[str, dict] = {}
        self.runtime: dict[str, Runtime] = {}
        self.intent_providers: list[IntentProvider] = [self._routine_provider]
        self.encounter_hooks: list[Callable[[str, str, str], None]] = []
        self.tick_count = 0
        self.last_tick_ms = 0.0
        self._running = False
        self.room_names = {r.id: r.name for r in layout.rooms.values()}
        self.life = VillageLife(db, layout, bus, random.Random(seed))
        self.life.sky = self.sky
        self.life.enabled = bool(self.cfg.get("village_life", True))
        self.life.restore_felled()

    # ---------------- loading & persistence ----------------
    def load(self) -> None:
        self.characters = {c["id"]: c for c in self.repo.list()}
        rows = {r["character_id"]: r for r in self.db.all("SELECT * FROM character_state")}
        self.runtime = {}
        for cid, char in self.characters.items():
            row = rows.get(cid)
            if row:
                rt = Runtime(
                    character_id=cid, x=row["x"], y=row["y"], room_id=row["room_id"], state=row["state"],
                    activity=row["activity"], goal=json.loads(row["goal"]) if row["goal"] else None,
                    path=json.loads(row["path"]) if row["path"] else [], spot_index=row["spot_index"],
                    energy=row["energy"], current_task_id=row["current_task_id"],
                    next_shuffle_at=row["next_shuffle_at"], facing=row["facing"] or "down",
                )
            else:
                rt = self._spawn(char)
            self.runtime[cid] = rt
        self.save()

    def _spawn(self, char: dict) -> Runtime:
        room = self.layout.rooms[char["work_room"] if char["is_overseer"] else char["home_room"]]
        taken = {rt.spot_index for rt in self.runtime.values() if rt.room_id == room.id}
        free = [s for s in room.spots if s.index not in taken]
        spot = free[0] if free else room.spots[0]
        return Runtime(character_id=char["id"], x=spot.x, y=spot.y, room_id=room.id,
                       state=str(CharState.IDLE), activity="Just arrived in the village", spot_index=spot.index)

    def sync_characters(self) -> None:
        """Call after characters are created/edited/removed."""
        fresh = {c["id"]: c for c in self.repo.list()}
        for cid in list(self.runtime):
            if cid not in fresh:
                del self.runtime[cid]
        for cid, char in fresh.items():
            if cid not in self.runtime:
                self.runtime[cid] = self._spawn(char)
            elif self.characters.get(cid, {}).get("schedule") != char["schedule"]:
                self.runtime[cid].goal = None  # re-plan under the new schedule
        self.characters = fresh
        self.save()

    def save(self) -> None:
        now = utcnow()
        rows = [
            (rt.character_id, rt.room_id, 0, rt.x, rt.y, rt.facing, rt.state, rt.activity,
             json.dumps(rt.goal) if rt.goal else None, json.dumps(rt.path), rt.spot_index, rt.energy,
             rt.current_task_id, rt.next_shuffle_at, now)
            for rt in self.runtime.values()
        ]
        if rows:
            self.db.executemany(
                "INSERT INTO character_state(character_id, room_id, floor, x, y, facing, state, activity, goal, path,"
                " spot_index, energy, current_task_id, next_shuffle_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(character_id) DO UPDATE SET room_id=excluded.room_id, y=excluded.y,"
                " facing=excluded.facing, x=excluded.x, state=excluded.state, activity=excluded.activity, goal=excluded.goal,"
                " path=excluded.path, spot_index=excluded.spot_index, energy=excluded.energy,"
                " current_task_id=excluded.current_task_id, next_shuffle_at=excluded.next_shuffle_at,"
                " updated_at=excluded.updated_at",
                rows,
            )
        self.db.set_kv("world_state", "clock_minutes", self.clock.minutes)
        self.db.set_kv("world_state", "paused", self.paused)

    # ---------------- control ----------------
    def set_paused(self, paused: bool, reason: str = "") -> None:
        if paused == self.paused:
            return
        self.paused = paused
        self.save()
        self.bus.publish("control", f"Simulation {'paused' if paused else 'resumed'}" + (f": {reason}" if reason else ""),
                         importance=3)

    # ---------------- the tick ----------------
    def tick(self, dt: float) -> dict:
        start = time.perf_counter()
        dt = max(0.0, min(dt, MAX_TICK_DT))
        if not self.paused:
            if time.monotonic() - self._mode_checked > 5:       # the owner may switch in the game
                self._mode_checked = time.monotonic()
                self._mode = self.db.get_kv("settings", "time_mode", None) or self.cfg.get("time_mode", "real")
            if self._mode == "real":
                before = self.clock.minutes
                self.clock.minutes = real_clock_target(before)
                vault_dt = self.clock.minutes - before
            else:
                minutes_per_sec = float(self.cfg["minutes_per_real_second"])
                self.clock.advance(dt, minutes_per_sec)
                vault_dt = dt * minutes_per_sec
            self.life.real_time = self._mode == "real"
            changed = self.sky.update(self.clock.minutes)
            if changed:
                self.bus.publish("weather", f"The weather turned: {changed['kind']}.", importance=1)
            self.life.finish_due(self.characters, self.clock.minutes)   # before anyone picks a new activity
            arrivals: list[str] = []
            for cid, rt in self.runtime.items():
                char = self.characters.get(cid)
                if not char:
                    continue
                if self._update_character(char, rt, dt, vault_dt):
                    arrivals.append(cid)
            for cid in arrivals:
                self._check_encounters(cid)
            for cid, rt in self.runtime.items():
                char = self.characters.get(cid)
                if char:
                    rt.inside = self._inside(char, rt)
            self.life.grow(self.clock.minutes)
            self.tick_count += 1
            if self.tick_count % int(self.cfg["save_every_ticks"]) == 0:
                self.save()
        self.last_tick_ms = (time.perf_counter() - start) * 1000
        return self.snapshot()

    def _choose_intent(self, char: dict, rt: Runtime) -> Intent:
        best = None
        for provider in self.intent_providers:
            intent = provider(char, rt, self.clock)
            if intent and (best is None or intent.priority < best.priority):
                best = intent
        return best

    def home_building(self, char: dict) -> str | None:
        home = char.get("home_room")
        if home and home.startswith("bld_"):
            return home
        if home == "quarters":
            return COTTAGES[sum(map(ord, char["id"])) % len(COTTAGES)]
        return None

    def _inside(self, char: dict, rt: Runtime) -> str | None:
        """Are they inside a building right now? Asleep at home, or working at their desk."""
        if rt.path or not rt.room_id:
            return None
        kind = (rt.goal or {}).get("kind")
        if kind == "rest" and rt.room_id == char.get("home_room"):
            if is_night(self.clock.minute_of_day):
                rt.activity = "Sleeping"
            return self.home_building(char)
        if rt.state in WORKING_STATES or char.get("is_overseer") or kind == "night_shift":
            return ROOM_BUILDING.get(rt.room_id) or (rt.room_id if rt.room_id.startswith("bld_") else None)
        return None

    night_owls: set = set()          # who stays up for the night shift (set by the work manager each evening)

    def _routine_provider(self, char: dict, rt: Runtime, clock: VaultClock) -> Intent:
        if char["id"] in self.night_owls and is_night(clock.minute_of_day) and not char.get("is_overseer"):
            return Intent(key=f"night:{clock.day}", priority=int(Priority.ROUTINE), room_id=char["work_room"],
                          kind="night_shift", state_on_arrival=str(CharState.WORKING), activity="On the night shift",
                          reason="night owl")
        base = routine_intent(char, clock.day, clock.minute_of_day, self.room_names)
        return self.life.intent(char, base, clock.minutes)    # no task: everyday village life

    def _update_character(self, char: dict, rt: Runtime, dt: float, vault_dt: float) -> bool:
        """Returns True if the character arrived somewhere this tick."""
        intent = self._choose_intent(char, rt)
        if rt.goal is None or rt.goal.get("key") != intent.key:
            self._adopt_intent(char, rt, intent)
        elif not rt.path and (rt.state != intent.state_on_arrival or rt.activity != intent.activity):
            # Same plan, new detail (e.g. "waiting for the AI" -> "working"): update in place, no walking.
            rt.state, rt.activity = intent.state_on_arrival, intent.activity
            rt.goal.update(state_on_arrival=intent.state_on_arrival, activity=intent.activity)
        elif rt.path and rt.goal and (rt.goal.get("activity") != intent.activity
                                      or rt.goal.get("state_on_arrival") != intent.state_on_arrival):
            rt.goal.update(state_on_arrival=intent.state_on_arrival, activity=intent.activity)

        arrived = False
        if rt.path:
            old_x, old_y = rt.x, rt.y
            rt.x, rt.y, rt.path = step_along(rt.x, rt.y, rt.path, dt)
            dx, dy = rt.x - old_x, rt.y - old_y
            if abs(dx) > 1e-6 or abs(dy) > 1e-6:
                rt.facing = ("right" if dx > 0 else "left") if abs(dx) >= abs(dy) else ("down" if dy > 0 else "up")
            zone = self.layout.zone_at(rt.x, rt.y)
            rt.room_id = zone if zone in self.layout.rooms else None
            if not rt.path:
                arrived = True
                rt.room_id = rt.goal["room_id"]
                rt.state = rt.goal["state_on_arrival"]
                rt.activity = rt.goal["activity"]
                rt.next_shuffle_at = self.clock.minutes + self.rng.uniform(20, 70)
                if rt.goal.get("target"):
                    rt.facing = "up"                  # face the tree / crop / flowerbed being worked on
                if str(rt.goal.get("key", "")).startswith("act:"):
                    self.life.arrived(rt.character_id, self.clock.minutes)
        else:
            self._maybe_shuffle(rt)

        kind = (rt.goal or {}).get("kind")
        if not rt.path and kind in ENERGY_RATE:
            rt.energy = max(0.0, min(1.0, rt.energy + ENERGY_RATE.get(kind, 0.0) * vault_dt))
        return arrived

    def _adopt_intent(self, char: dict, rt: Runtime, intent: Intent) -> None:
        same_room = (rt.room_id == intent.room_id and not rt.path and not intent.target)
        rt.goal = {"key": intent.key, "room_id": intent.room_id, "kind": intent.kind, "priority": intent.priority,
                   "state_on_arrival": intent.state_on_arrival, "activity": intent.activity, "reason": intent.reason,
                   "target": intent.target}
        if same_room and intent.key.startswith("act:"):
            self.life.arrived(rt.character_id, self.clock.minutes)
        if same_room:
            # Already here: just change what they're doing, no walking needed.
            changed = rt.state != intent.state_on_arrival
            rt.state, rt.activity = intent.state_on_arrival, intent.activity
            if changed and intent.kind != "assignment":   # work progress is reported by the work system itself
                self.bus.publish("activity", f"{char['name']}: {intent.activity.lower()}",
                                 actor_id=char["id"], room_id=intent.room_id)
            return
        room = self.layout.rooms[intent.room_id]
        if intent.target:
            rt.spot_index, (tx, ty) = None, intent.target
        else:
            rt.spot_index, tx, ty = self._pick_spot(room, rt.character_id)
        rt.path = self.layout.plan_path(rt.x, rt.y, tx, ty)
        rt.state = str(CharState.WALKING)
        rt.activity = f"Walking to {room.name} ({intent.reason})"
        self.bus.publish("movement", f"{char['name']} heads to {room.name} ({intent.reason}).",
                         actor_id=char["id"], room_id=room.id,
                         data={"from": rt.room_id, "to": room.id, "kind": intent.kind})

    def _pick_spot(self, room, cid: str) -> tuple[int | None, float, float]:
        taken = {rt.spot_index for other, rt in self.runtime.items()
                 if other != cid and rt.goal and rt.goal.get("room_id") == room.id}
        free = [s for s in room.spots if s.index not in taken]
        if free:
            spot = self.rng.choice(free)
            return spot.index, spot.x, spot.y
        # Place is full: stand somewhere else in it rather than on top of someone.
        for _ in range(30):
            x, y = self.rng.randrange(room.x0, room.x0 + room.w), self.rng.randrange(room.y0, room.y0 + room.h)
            if self.layout.walkable(x, y):
                return None, x + 0.5, y + 0.5
        if room.spots:
            s = room.spots[0]
            return None, s.x, s.y
        x, y = self.layout.nearest_walkable(*room.center)     # a place nobody can reach yet (fogged land)
        return None, x + 0.5, y + 0.5

    def _maybe_shuffle(self, rt: Runtime) -> None:
        """Small in-room wandering during breaks and free time (cheap, random, believable)."""
        if not rt.goal or rt.goal.get("kind") not in ("break", "free", "social"):
            return
        if self.clock.minutes < rt.next_shuffle_at or rt.room_id not in self.layout.rooms:
            return
        if rt.goal.get("target"):
            return                                     # busy at a tree / crop: stay put
        room = self.layout.rooms[rt.room_id]
        spot_index, tx, ty = self._pick_spot(room, rt.character_id)
        rt.next_shuffle_at = self.clock.minutes + self.rng.uniform(25, 90)
        if abs(tx - rt.x) + abs(ty - rt.y) < 0.5:
            return
        rt.spot_index = spot_index
        rt.path = self.layout.plan_path(rt.x, rt.y, tx, ty)
        rt.state = str(CharState.WALKING)

    # ---------------- encounters ----------------
    def _check_encounters(self, cid: str) -> None:
        rt = self.runtime[cid]
        if not rt.room_id or rt.room_id not in self.layout.rooms:
            return
        for other_id, other in self.runtime.items():
            if other_id == cid or other.room_id != rt.room_id or other.path:
                continue
            if "assignment" in ((rt.goal or {}).get("kind"), (other.goal or {}).get("kind")):
                continue  # people on an assignment don't stop to wave
            a, b = sorted((cid, other_id))
            row = self.db.one("SELECT * FROM relationships WHERE a_id=? AND b_id=?", (a, b))
            last = row["last_interaction"] if row else None
            if last is not None and self.clock.minutes - last < ENCOUNTER_COOLDOWN_MIN:
                continue
            working = (rt.goal or {}).get("kind") == "work"
            chance = 0.35 if working else 0.7
            if self.rng.random() > chance:
                continue  # sometimes people just walk past each other
            self.db.execute(
                "INSERT INTO relationships(a_id, b_id, familiarity, encounters, last_interaction) VALUES (?,?,0.02,1,?)"
                " ON CONFLICT(a_id, b_id) DO UPDATE SET familiarity=MIN(1.0, familiarity+0.02),"
                " encounters=encounters+1, last_interaction=excluded.last_interaction",
                (a, b, self.clock.minutes),
            )
            until = time.time() + BUBBLE_SECONDS
            for r in (rt, other):
                r.bubble, r.bubble_until = "wave", until
            n1, n2 = self.characters[cid]["name"], self.characters[other_id]["name"]
            self.bus.publish("encounter", f"{n1} and {n2} greet each other in {self.room_names[rt.room_id]}.",
                             actor_id=cid, room_id=rt.room_id, data={"with": other_id})
            for hook in self.encounter_hooks:  # Milestone 5 conversation scheduler attaches here
                hook(cid, other_id, rt.room_id)

    # ---------------- views ----------------
    def occupancy(self) -> dict[str, list[str]]:
        occ = {rid: [] for rid in self.layout.rooms}
        for cid, rt in self.runtime.items():
            if rt.room_id in occ and not rt.path:
                occ[rt.room_id].append(cid)
        return occ

    def _acting(self, rt: "Runtime") -> str:
        """The everyday activity a resident is busy with right now (so the game can act it out), or ''."""
        cur = self.life.current.get(rt.character_id)
        if not cur or rt.path or cur.get("started") is None or (rt.goal or {}).get("key") != cur.get("key"):
            return ""
        return cur["activity"]

    def snapshot(self) -> dict:
        return {
            "clock": self.clock.to_dict(), "paused": self.paused,
            "sky": self.sky.describe(self.clock.minutes),
            "characters": [{**rt.public(), "act": self._acting(rt)} for rt in self.runtime.values()],
            "village": self.life.stats(),
            "occupancy": self.occupancy(),
        }

    # ---------------- async loop ----------------
    async def run(self) -> None:
        self._running = True
        interval = float(self.cfg["tick_seconds"])
        last = time.monotonic()
        while self._running:
            await asyncio.sleep(interval)
            now = time.monotonic()
            try:
                snap = self.tick(now - last)
                self.bus.broadcast({"kind": "tick", **snap})
            except Exception:  # never let one bad tick kill the Vault
                log.exception("Simulation tick failed")
            last = now

    def stop(self) -> None:
        self._running = False
        self.save()

    def runtime_dict(self, cid: str) -> dict | None:
        rt = self.runtime.get(cid)
        return asdict(rt) if rt else None
