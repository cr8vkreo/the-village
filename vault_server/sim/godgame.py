"""The God game: the owner's side of village life. Pure code, no AI: it costs the PC almost nothing.

Resources
  Favor  earned when the villagers get things done (activities, ideas, finished work, explorations)
  Wood   gathered from the woods; new buildings need it
  Food   vegetables, berries and fish (the village's existing produce counter)
  Mood   0-100; festivals lift it, storms and quarrels lower it; drifts back towards 60

Decisions
  Every few village hours a card appears (at most 2 open). Each has options, some cost Favor, Wood or
  Food, and real effects: expeditions that reveal new land, where a new building goes, blessing a family,
  storms, festivals, traders, quarrels, small miracles. Unanswered cards expire with the cautious choice.

The world
  The map reaches east and south into lands under fog. Expeditions (two villagers for a few hours)
  reveal them. Approved ideas get their own building on a lot: villagers build it in their free time
  with wood, and it appears on the map when done.

Families
  With the owner's blessing, two close villagers have a child. Children play (no AI at all) and grow
  up after a few village days into a new villager who takes after a parent. Population is capped.
"""
from __future__ import annotations

import json
import random
import time
import uuid

from ..db import utcnow
from ..sim.states import CharState, Priority

DAY = 1440.0
EVENT_GAP_VM = 150          # village minutes between new decision cards
EVENT_EXPIRE_VM = 720       # unanswered cards expire after half a village day
EXPEDITION_VM = 180         # how long an expedition takes
GROW_UP_DAYS = 3
MAX_POPULATION = 12         # adults and children together (not counting the Overseer)
WOOD_PER_SESSION = 1
STYLES = ["red", "blue", "brown", "grey"]
CHILD_NAMES = ["Pip", "Wren", "Juno", "Kit", "Ollie", "Mira", "Bea", "Finn", "Lark", "Remy", "Tess", "Noor", "Ezra",
               "Ivy", "Cass", "Rio", "Sage", "Toby", "Lumi", "Arlo"]
ICON_WORDS = [("book", ("guide", "course", "ebook", "write", "research", "library", "learn")),
              ("coin", ("sell", "shop", "store", "price", "money", "sales", "offer", "freelanc")),
              ("hammer", ("build", "template", "tool", "automation", "script", "code", "app")),
              ("cup", ("cafe", "community", "newsletter", "social", "audience", "content")),
              ("lens", ("audit", "check", "review", "seo", "analysis"))]


def icon_for(text: str) -> str:
    t = text.lower()
    for icon, words in ICON_WORDS:
        if any(w in t for w in words):
            return icon
    return "star"


class GodGame:
    def __init__(self, vault, rng: random.Random | None = None):
        self.v = vault
        self.db = vault.db
        self.bus = vault.bus
        self.rng = rng or random.Random()
        self._last_tick = 0.0
        self._favor_hour: dict[int, int] = {}

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        from ..roster import MAX_POPULATION as ROSTER_MAX
        st = {"favor": 10, "wood": 0, "mood": 60, "max_population": ROSTER_MAX, "explored": [],
              "expeditions": [], "families": {}, "festival_until": 0, "last_event_vm": 0, "last_birth_vm": -DAY}
        saved = self.db.get_kv("world_state", "god", None)
        if isinstance(saved, dict):
            st.update(saved)
        return st

    def save(self, st: dict) -> None:
        self.db.set_kv("world_state", "god", st)

    def food(self) -> int:
        return int(self.db.get_kv("world_state", "produce", 0)) + int(self.db.get_kv("world_state", "fish", 0))

    def spend_food(self, n: int) -> None:
        produce, fish = int(self.db.get_kv("world_state", "produce", 0)), int(self.db.get_kv("world_state", "fish", 0))
        take = min(produce, n)
        self.db.set_kv("world_state", "produce", produce - take)
        self.db.set_kv("world_state", "fish", max(0, fish - (n - take)))

    def now_vm(self) -> float:
        return float(self.v.engine.clock.minutes)

    def summary(self) -> dict:
        """Also carries each villager's badge (blessed / penance / forbidden) for the game."""
        st = self.state()
        chars = self.v.engine.characters
        return {"favor": st["favor"], "wood": st["wood"], "food": self.food(), "mood": st["mood"],
                "population": sum(1 for c in chars.values() if not c.get("is_overseer")),
                "children": sum(1 for c in chars.values() if c.get("role") == "child"),
                "max_population": st["max_population"], "explored": st["explored"],
                "expeditions": st["expeditions"], "festival": st["festival_until"] > self.now_vm(),
                "open_decisions": self.db.one("SELECT COUNT(*) n FROM god_events WHERE status='open'")["n"],
                "buildings": self.buildings(), "stone": st.get("stone", 0), "gems": st.get("gems", {}),
                "marriages": st.get("marriages", []), "creatures": st.get("creatures", []),
                "insight_gems": st.get("insight_gems", []),
                "badges": {cid: b for cid in chars if (b := self.badge(cid))}}

    def add(self, favor: int = 0, wood: int = 0, mood: int = 0, why: str = "") -> dict:
        st = self.state()
        st["favor"] = max(0, st["favor"] + favor)
        st["wood"] = max(0, st["wood"] + wood)
        st["mood"] = max(0, min(100, st["mood"] + mood))
        self.save(st)
        self.bus.broadcast({"kind": "god_changed"})
        return st

    # ------------------------------------------------------------------ start-up: put the world back as it was
    # ------------------------------------------------------------------ village life runs itself
    def auto_life(self) -> None:
        """What used to be decision cards now just happens, the way a real village would do it."""
        st = self.state()
        now = self.now_vm()
        hour = (now % 1440) / 60
        day = int(now // 1440)
        auto = st.setdefault("auto", {})
        changed = False
        # a building waiting for a spot: the villagers pick the nearest free lot themselves
        b = self.db.one("SELECT id, name FROM village_buildings WHERE status='planned' ORDER BY created_at LIMIT 1")
        if b:
            lots = self.free_lots()
            if lots:
                self.start_building(b["id"], lots[0]["id"])
                self.bus.publish("god", f"The villagers chose a spot for the {b['name']} and started building.",
                                 importance=3)
            elif not self.state()["expeditions"]:
                self.explorable()                  # no room: new land appears for the next expedition
        # expeditions: during the day, when two people are free and there's land under fog
        if 8 <= hour < 16 and not self.state()["expeditions"] and auto.get("explore_day") != day:
            regs = self._explorable() or (self.explorable() if not self.free_lots() else [])
            team = self._free_adults(2)
            if regs and team:
                auto["explore_day"] = day
                changed = True
                self.start_expedition(regs[0]["id"], [c["id"] for c in team])
        # weddings: close couples marry (at most one a week)
        if day - auto.get("wedding_day", -99) >= 7 and 10 <= hour < 17:
            card = self._card_wedding()
            if card:
                auto["wedding_day"] = day
                changed = True
                st2 = self.state()
                st2["auto"] = auto
                self.save(st2)
                self._do_wedding("bless", card[3])
                st = self.state()
                auto = st.setdefault("auto", {})
        # families: married couples sometimes have a child (village size permitting)
        if day - auto.get("birth_check", -99) >= 1 and 9 <= hour < 18:
            auto["birth_check"] = day
            changed = True
            pair = self.close_pair()
            if pair and self.rng.random() < 0.3 and now - st.get("last_birth_vm", -1440) >= 2 * 1440:
                st2 = self.state()
                st2["auto"] = auto
                self.save(st2)
                self.have_child(*pair)
                st = self.state()
                auto = st.setdefault("auto", {})
        # a festival every seventh evening, paid by the treasury
        if day % 7 == 6 and 19 <= hour < 20 and auto.get("festival_day") != day:
            econ = getattr(self.v, "economy", None)
            if not econ or econ.treasury_spend(30, "the weekly festival"):
                auto["festival_day"] = day
                changed = True
                st["festival_until"] = now + 120
                self.bus.publish("god", "Festival night in the Town Square! (Idle AI talk rests for two hours.)",
                                 importance=3)
        if changed:
            st["auto"] = auto
            self.save(st)

    def restore(self) -> None:
        st = self.state()
        for land in st.get("frontier", []):          # land discovered beyond the old edge, in order
            self.v.layout.extend(land)
        self.v.layout.set_explored(st["explored"])
        for b in self.db.all("SELECT * FROM village_buildings WHERE status='done'"):
            self._place_on_map(dict(b))
        self.v.engine.room_names.update({r.id: r.name for r in self.v.layout.rooms.values()})

    # ------------------------------------------------------------------ income from village life
    def on_activity_done(self, char: dict, act_id: str) -> None:
        """Called by VillageLife when someone finishes an everyday activity."""
        hour = int(self.now_vm() // 60)
        n = self._favor_hour.get(hour, 0)
        favor = 1 if n < 4 else 0          # at most 4 favor an hour from chores
        self._favor_hour = {hour: n + favor}
        self.add(favor=favor, wood=1 if act_id == "gather_wood" else 0)
        self.on_gift_chance(char, act_id)
        if act_id in ("forage", "mine"):
            self.on_find(char, act_id)

    def on_idea(self) -> None:
        self.add(favor=2)

    def on_mission_done(self) -> None:
        self.add(favor=5, mood=3)

    # ------------------------------------------------------------------ hooks VillageLife asks about
    def site_for_work(self) -> dict | None:
        """The building under construction, if there's wood to work with."""
        if self.state()["wood"] < WOOD_PER_SESSION:
            return None
        b = self.db.one("SELECT * FROM village_buildings WHERE status='building' ORDER BY created_at LIMIT 1")
        if not b:
            return None
        lot = self._lot(b["lot_id"])
        if not lot:
            return None
        return {"id": b["id"], "name": b["name"], "target": [lot["x"] + lot["w"] / 2, lot["y"] + lot["h"] + 1.4],
                "room": self.room_near(lot)}

    def wood_needed(self) -> bool:
        return bool(self.db.one("SELECT 1 FROM village_buildings WHERE status='building'")) and \
            self.state()["wood"] < 3

    def built_places(self) -> list[tuple[str, str]]:
        return [("bld_" + b["id"], b["name"]) for b in self.db.all("SELECT id, name FROM village_buildings "
                                                                   "WHERE status='done'")]

    def room_near(self, lot: dict) -> str:
        reg = lot.get("region")
        return {"east": "woods_clearing", "south": "fields_crossing", "southeast": "riverbank"}.get(reg, "comms")

    def leisure_boost(self) -> float:
        """Low mood: more breaks. Festival: everyone celebrates."""
        st = self.state()
        if st["festival_until"] > self.now_vm():
            return 4.0
        return 1.6 if st["mood"] < 30 else (0.8 if st["mood"] > 75 else 1.0)

    def on_build_session(self, char: dict, site_id: str) -> None:
        st = self.state()
        if st["wood"] < WOOD_PER_SESSION:
            return
        b = self.db.one("SELECT * FROM village_buildings WHERE id=? AND status='building'", (site_id,))
        if not b:
            return
        st["wood"] -= WOOD_PER_SESSION
        self.save(st)
        built_by = sorted(set(json.loads(b["built_by"] or "[]")) | {char["id"]})
        progress = b["progress"] + 1
        self.db.execute("UPDATE village_buildings SET progress=?, built_by=? WHERE id=?",
                        (progress, json.dumps(built_by), site_id))
        self._update_site_object(site_id)
        first = char["name"].split()[-1] if char["name"].split()[0] in ("Supervisor", "Overseer") else char["name"].split()[0]
        if progress >= b["needed"]:
            self.finish_building(site_id)
        else:
            self.bus.publish("village", f"{first} worked on the {b['name']} ({progress}/{b['needed']}).",
                             actor_id=char["id"], importance=1)
        self.bus.broadcast({"kind": "world_changed"})

    # ------------------------------------------------------------------ buildings
    def _lot(self, lot_id: str | None) -> dict | None:
        return next((l for l in self.v.layout.data.get("lots", []) if l["id"] == lot_id), None)

    def free_lots(self) -> list[dict]:
        used = {r["lot_id"] for r in self.db.all("SELECT lot_id FROM village_buildings WHERE lot_id IS NOT NULL")}
        explored = set(self.state()["explored"])
        return [l for l in self.v.layout.data.get("lots", []) if l["id"] not in used and l["region"] in explored]

    def buildings(self) -> list[dict]:
        return [dict(r) for r in self.db.all("SELECT id, name, purpose, lot_id, status, progress, needed, icon FROM "
                                             "village_buildings ORDER BY created_at")]

    def plan_building(self, name: str, purpose: str, quest_id: str | None = None) -> dict:
        """An approved idea gets a building of its own. Where it goes is the owner's call (a decision card)."""
        if quest_id and self.db.one("SELECT 1 FROM village_buildings WHERE quest_id=?", (quest_id,)):
            return dict(self.db.one("SELECT * FROM village_buildings WHERE quest_id=?", (quest_id,)))
        bid = "b" + uuid.uuid4().hex[:7]
        name = (name or "New building").strip()[:40]
        self.db.execute("INSERT INTO village_buildings(id, name, purpose, quest_id, style, icon, status, created_at) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (bid, name, purpose[:300], quest_id, self.rng.choice(STYLES), icon_for(name + " " + purpose),
                         "planned", utcnow()))
        self.bus.publish("god", f"The village wants to build the {name} for this idea. Pick a spot for it "
                         "(Decisions).", importance=3)
        self.maybe_new_event(force_kind="build_site")
        return dict(self.db.one("SELECT * FROM village_buildings WHERE id=?", (bid,)))

    def start_building(self, bid: str, lot_id: str) -> None:
        lot = self._lot(lot_id)
        self.db.execute("UPDATE village_buildings SET lot_id=?, status='building' WHERE id=?", (lot_id, bid))
        self.v.engine.life._add("site", "lot:" + lot_id, [lot["x"] + lot["w"] // 2, lot["y"] + lot["h"] - 1], "god",
                                self.now_vm())
        self._update_site_object(bid)
        self.bus.broadcast({"kind": "world_changed"})

    def _update_site_object(self, bid: str) -> None:
        b = self.db.one("SELECT * FROM village_buildings WHERE id=?", (bid,))
        if b and b["lot_id"]:
            stage = min(3, int(4 * b["progress"] / max(1, b["needed"])))
            self.db.execute("UPDATE world_objects SET stage=? WHERE kind='site' AND location_id=?",
                            (stage, "lot:" + b["lot_id"]))

    def finish_building(self, bid: str) -> None:
        b = dict(self.db.one("SELECT * FROM village_buildings WHERE id=?", (bid,)))
        self.db.execute("UPDATE village_buildings SET status='done', progress=needed, done_at=? WHERE id=?",
                        (utcnow(), bid))
        self.db.execute("DELETE FROM world_objects WHERE kind='site' AND location_id=?", ("lot:" + b["lot_id"],))
        self._place_on_map({**b, "status": "done"})
        self.add(favor=8, mood=8)
        self.on_building_done(b)
        self.bus.publish("god", f"The {b['name']} is finished! It stands in the "
                         f"{self.v.layout.regions.get(self._lot(b['lot_id'])['region'], {}).get('name', 'village')}, "
                         f"dedicated to: {b['purpose'][:160]}", importance=4)
        self.bus.broadcast({"kind": "map_changed"})

    def _place_on_map(self, b: dict) -> None:
        lot = self._lot(b["lot_id"])
        if not lot:
            return
        bid = "bld_" + b["id"]
        self.v.layout.add_building(
            {"id": bid, "name": b["name"], "x": lot["x"], "y": lot["y"], "w": lot["w"], "h": lot["h"],
             "style": b["style"], "icon": b["icon"], "lot": lot["id"]},
            {"id": bid, "name": b["name"], "kind": "custom", "purpose": b["purpose"][:120], "capacity": 4,
             "x": lot["x"], "y": lot["y"] + lot["h"], "w": lot["w"], "h": 3})
        self.v.engine.room_names[bid] = b["name"]

    # ------------------------------------------------------------------ expeditions
    def discover_land(self) -> dict | None:
        """Everything explored: new land appears beyond the edge of the map (under fog), ready to explore."""
        from ..world import frontier
        st = self.state()
        chunk = frontier.next_chunk(self.v.layout.data, set(st["explored"]), self.rng)
        if not chunk:
            return None
        land = frontier.generate(self.v.layout.data, chunk, self.rng)
        st.setdefault("frontier", []).append(land)
        self.save(st)
        self.v.layout.extend(land)
        self.v.layout.set_explored(st["explored"])
        self.v.engine.room_names.update({r.id: r.name for r in self.v.layout.rooms.values()})
        self.bus.publish("god", f"Scouts glimpsed new land beyond the edge of the map: {land['region']['name']}. "
                         "An expedition can explore it.", importance=3)
        self.bus.broadcast({"kind": "map_changed"})
        return land["region"]

    def explorable(self) -> list[dict]:
        out = self._explorable()
        if not out and not self.state()["expeditions"]:
            if self.discover_land():
                out = self._explorable()
        return out

    def _explorable(self) -> list[dict]:
        done = set(self.state()["explored"])
        going = {e["region"] for e in self.state()["expeditions"]}
        out = []
        for r in self.v.layout.regions.values():
            if r["id"] in done or r["id"] in going:
                continue
            req = r.get("requires") or []
            if req and not any(x in done for x in req):
                continue
            out.append(r)
        return out

    def start_expedition(self, region_id: str, members: list[str]) -> None:
        st = self.state()
        reg = self.v.layout.regions[region_id]
        key = "expedition:" + region_id
        for cid in members:
            self.v.work.direct(cid, key, reg.get("gate", "east_gate"), CharState.WORKING,
                               f"Exploring the {reg['name']}", "sent out by The GOD", int(Priority.IMPORTANT_COMMUNICATION))
        st["expeditions"].append({"region": region_id, "members": members, "ends_vm": self.now_vm() + EXPEDITION_VM})
        self.save(st)
        names = " and ".join(self.v.engine.characters[c]["name"].split()[0] for c in members)
        self.bus.publish("god", f"{names} set out to explore the {reg['name']}.", importance=3)

    def _finish_expeditions(self) -> None:
        st = self.state()
        now = self.now_vm()
        still = []
        for e in st["expeditions"]:
            if now < e["ends_vm"]:
                still.append(e)
                continue
            reg = self.v.layout.regions[e["region"]]
            st["explored"] = sorted(set(st["explored"]) | {e["region"]})
            for cid in e["members"]:
                self.v.work.release(cid, "expedition:" + e["region"])
            names = " and ".join(self.v.engine.characters.get(c, {}).get("name", c).split()[0] for c in e["members"])
            self.v.work.memory.add("idea", f"Explored the {reg['name']}", reg.get("blurb", ""), importance=2)
            self.bus.publish("god", f"{names} came back: the {reg['name']} is explored! {reg.get('blurb', '')}",
                             importance=4)
        st["expeditions"] = still
        self.save(st)
        if set(st["explored"]) != self.v.layout.explored:
            self.v.layout.set_explored(st["explored"])
            self.add(favor=5, mood=5)
            self.bus.broadcast({"kind": "map_changed"})

    # ------------------------------------------------------------------ families
    def adults(self) -> list[dict]:
        return [c for c in self.v.engine.characters.values() if not c.get("is_overseer") and c.get("role") != "child"]

    def close_pair(self) -> tuple[dict, dict] | None:
        """A married couple without a young child (only married couples start families)."""
        chars = self.v.engine.characters
        for a, b in self.state().get("marriages", []):
            if a in chars and b in chars and not (self.children_of(a) or self.children_of(b)):
                return chars[a], chars[b]
        return None

    def _close_pair_unused(self) -> tuple[dict, dict] | None:
        chars = self.v.engine.characters
        parents = {p for f in self.state()["families"].values() for p in f["parents"]}
        rows = self.db.all("SELECT a_id, b_id, familiarity FROM relationships ORDER BY familiarity DESC LIMIT 20")
        for r in rows:
            a, b = chars.get(r["a_id"]), chars.get(r["b_id"])
            if not a or not b or r["familiarity"] < 0.25:
                continue
            if a.get("is_overseer") or b.get("is_overseer") or "child" in (a.get("role"), b.get("role")):
                continue
            if a["id"] in parents or b["id"] in parents:
                continue
            return a, b
        return None

    def have_child(self, a: dict, b: dict) -> dict | None:
        st = self.state()
        pop = len([c for c in self.v.engine.characters.values() if not c.get("is_overseer")])
        if pop >= st["max_population"]:
            self.bus.publish("god", "The village is full: no room for another family right now.", importance=3)
            return None
        used = {c["name"].split()[0] for c in self.v.engine.characters.values()}
        first = next((n for n in self.rng.sample(CHILD_NAMES, len(CHILD_NAMES)) if n not in used), "Sunny")
        family = a["name"].split()[-1]
        look_a, look_b = (a.get("appearance") or {}), (b.get("appearance") or {})
        child = self.v.repo.create({
            "name": f"{first} {family}", "role": "child", "appearance": {**look_b, **{k: v for k, v in look_a.items()
                                                                                    if self.rng.random() < 0.5}},
            "personality": f"Curious and full of energy; takes after {a['name'].split()[0]} and {b['name'].split()[0]}.",
            "communication_style": "Asks a lot of questions.",
            "backstory": f"Born in the village to {a['name']} and {b['name']}, blessed by The GOD.",
            "interests": ["playing", "exploring"]})
        st = self.state()
        st["families"][child["id"]] = {"parents": [a["id"], b["id"]], "born_vm": self.now_vm(),
                                      "grows_vm": self.now_vm() + GROW_UP_DAYS * DAY}
        st["last_birth_vm"] = self.now_vm()
        self.save(st)
        self.v.engine.sync_characters()
        self.bus.broadcast({"kind": "characters_changed"})
        self.bus.publish("god", f"{a['name'].split()[0]} and {b['name'].split()[0]} welcomed a child: {child['name']}! "
                         f"{first} will grow up in {GROW_UP_DAYS} village days.", importance=4)
        return child

    def _grow_up(self) -> None:
        st = self.state()
        now = self.now_vm()
        changed = False
        for cid, fam in list(st["families"].items()):
            if fam.get("grown") or now < fam["grows_vm"]:
                continue
            c = self.v.engine.characters.get(cid)
            if not c:
                fam["grown"] = True
                continue
            parent = self.v.engine.characters.get(self.rng.choice(fam["parents"])) or {}
            role = parent.get("role") if parent.get("role") not in (None, "overseer", "child") else "researcher"
            r = self.v.repo.roles.get(role, {})
            self.db.execute("UPDATE characters SET role=?, department=?, work_room=?, skills=?, tools=?, permissions=?, "
                            "specialty=?, personality=?, updated_at=? WHERE id=?",
                            (role, r.get("department"), r.get("work_room"), json.dumps(r.get("skills", [])),
                             json.dumps(r.get("tools", [])), json.dumps(r.get("permissions", [])),
                             f"Grew up in the village; learned the trade from {parent.get('name', 'the village')}",
                             f"Young, eager and curious; takes after {parent.get('name', 'the village')}.",
                             utcnow(), cid))
            fam["grown"] = True
            changed = True
            self.bus.publish("god", f"{c['name']} has grown up and joined the village as a {role}, like "
                             f"{parent.get('name', 'a parent')}.", importance=4)
        if changed:
            self.save(st)
            self.v.engine.sync_characters()
            self.bus.broadcast({"kind": "characters_changed"})

    # ------------------------------------------------------------------ announcements
    def announce(self, text: str) -> dict:
        text = " ".join(str(text or "").split())[:500]
        if len(text) < 3:
            raise ValueError("Write what you want to announce.")
        aid = "a" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO announcements(id, text, created_at, created_vm) VALUES (?,?,?,?)",
                        (aid, text, utcnow(), self.now_vm()))
        from ..work import focus as focus_mod
        boss = focus_mod.owner(self.v.work.focus())
        self.v.work.memory.add("owner_feedback", f"{boss} declared to the whole village",
                               f"{boss}'s announcement: {text}", importance=4)
        self.bus.publish("announcement", f"{boss} speaks to the village: \"{text}\"", importance=5,
                         data={"announcement_id": aid})
        return {"id": aid, "text": text}

    def declarations(self, days: float = 3) -> str:
        rows = self.db.all("SELECT text FROM announcements WHERE created_vm >= ? ORDER BY created_vm DESC LIMIT 5",
                           (self.now_vm() - days * DAY,))
        return "\n".join(f"- {r['text']}" for r in rows)

    def list_announcements(self, limit: int = 20) -> list[dict]:
        return [dict(r) for r in self.db.all("SELECT * FROM announcements ORDER BY created_vm DESC LIMIT ?", (limit,))]

    # ------------------------------------------------------------------ decision cards
    def tick(self) -> None:
        """Called every second by the work scheduler. Cheap: a few small database reads."""
        if time.time() - self._last_tick < 2:
            return
        self._last_tick = time.time()
        self._finish_expeditions()
        self._grow_up()
        self._expire_events()
        st = self.state()
        hour = int(self.now_vm() // 60)
        if st.get("mood_hour") != hour:       # mood drifts back towards 60, a little each hour
            st["mood_hour"] = hour
            st["mood"] += (1 if st["mood"] < 60 else -1 if st["mood"] > 60 else 0)
            self.save(st)
        self.auto_life()
        self.maybe_opinions()
        self.maybe_kid_ideas()
        self.creature_income()

    def maybe_new_event(self, force_kind: str | None = None, data_hint: dict | None = None) -> dict | None:
        """Only requests that really need The GOD become cards now (keep a creature, move a file, the forbidden
        fruit). Everything else in village life happens by itself (see auto_life)."""
        if not force_kind or force_kind not in ("find", "retire", "temptation"):
            return None
        st = self.state()
        open_n = self.db.one("SELECT COUNT(*) n FROM god_events WHERE status='open'")["n"]
        if not force_kind and (open_n >= 2 or self.now_vm() - st["last_event_vm"] < EVENT_GAP_VM):
            return None
        if force_kind and self.db.one("SELECT 1 FROM god_events WHERE status='open' AND kind=?", (force_kind,)):
            return None
        makers = {"explore": self._card_explore, "build_site": self._card_build_site, "family": self._card_family,
                  "storm": self._card_storm, "festival": self._card_festival, "merchant": self._card_merchant,
                  "quarrel": self._card_quarrel, "miracle": self._card_miracle, "blessing": self._card_blessing,
                  "temptation": lambda: self._card_temptation(data_hint), "wedding": self._card_wedding,
                  "find": lambda: self._card_find(data_hint), "retire": lambda: self._card_retire(data_hint)}
        weights = {"explore": 4, "build_site": 6, "family": 2, "storm": 2, "festival": 2, "merchant": 2,
                   "quarrel": 2, "miracle": 2, "blessing": 2, "temptation": 1, "wedding": 3, "find": 0, "retire": 0}
        kinds = [force_kind] if force_kind else list(weights)
        self.rng.shuffle(kinds)
        kinds.sort(key=lambda k: -weights[k] * self.rng.random())
        for kind in kinds:
            if self.db.one("SELECT 1 FROM god_events WHERE status='open' AND kind=?", (kind,)):
                continue
            card = makers[kind]()
            if card:
                return self._create(kind, *card)
        return None

    def _create(self, kind: str, title: str, text: str, options: list[dict], data: dict) -> dict:
        eid = "e" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO god_events(id, kind, title, text, options, data, status, created_at, created_vm) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (eid, kind, title, text, json.dumps(options), json.dumps(data),
                                                       "open", utcnow(), self.now_vm()))
        st = self.state()
        st["last_event_vm"] = self.now_vm()
        self.save(st)
        self.bus.publish("god", f"A decision for you: {title}", importance=3, data={"event_id": eid})
        self.bus.broadcast({"kind": "god_changed"})
        return self.get_event(eid)

    def get_event(self, eid: str) -> dict | None:
        r = self.db.one("SELECT * FROM god_events WHERE id=?", (eid,))
        if not r:
            return None
        d = dict(r)
        d["options"] = json.loads(d["options"])
        d["data"] = json.loads(d["data"] or "{}")
        return d

    def list_events(self, limit: int = 20) -> list[dict]:
        rows = self.db.all("SELECT id FROM god_events ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, created_vm "
                           "DESC LIMIT ?", (limit,))
        return [self.get_event(r["id"]) for r in rows]

    def _expire_events(self) -> None:
        for r in self.db.all("SELECT id FROM god_events WHERE status='open' AND created_vm < ?",
                             (self.now_vm() - EVENT_EXPIRE_VM,)):
            e = self.get_event(r["id"])
            default = next((o for o in e["options"] if o.get("default")), e["options"][-1])
            self.decide(e["id"], default["id"], expired=True)

    def affordable(self, cost: dict) -> str | None:
        st = self.state()
        for k, have in (("favor", st["favor"]), ("wood", st["wood"]), ("food", self.food())):
            if cost.get(k, 0) > have:
                return f"Not enough {k} ({have}/{cost[k]})."
        return None

    def decide(self, eid: str, option: str, expired: bool = False) -> dict:
        e = self.get_event(eid)
        if not e:
            raise KeyError(eid)
        if e["status"] != "open":
            raise ValueError("That decision was already made.")
        opt = next((o for o in e["options"] if o["id"] == option), None)
        if not opt:
            raise ValueError("Unknown choice.")
        cost = opt.get("cost") or {}
        problem = self.affordable(cost)
        if problem:
            raise ValueError(problem)
        st = self.state()
        st["favor"] -= cost.get("favor", 0)
        st["wood"] -= cost.get("wood", 0)
        self.save(st)
        if cost.get("food"):
            self.spend_food(cost["food"])
        result = getattr(self, "_do_" + e["kind"])(opt["id"], e["data"]) or opt["label"]
        self.db.execute("UPDATE god_events SET status=?, choice=?, result=?, decided_at=? WHERE id=?",
                        ("expired" if expired else "decided", option, result, utcnow(), eid))
        self.bus.publish("god", (f"No answer, so: {result}" if expired else result), importance=3,
                         data={"event_id": eid})
        self.bus.broadcast({"kind": "god_changed"})
        return self.get_event(eid)

    # ---- the cards: each returns (title, text, options, data) or None when it can't happen now
    def _free_adults(self, n: int) -> list[dict]:
        w = self.v.work
        free = [c for c in self.adults() if w._free_for_talk(c["id"], w.chars())]
        self.rng.shuffle(free)
        return free[:n] if len(free) >= n else []

    def _card_explore(self):
        if self.state()["expeditions"]:
            return None
        regs = self.explorable()
        team = self._free_adults(2)
        if not regs or not team:
            return None
        reg = self.rng.choice(regs)
        names = " and ".join(c["name"].split()[0] for c in team)
        return (f"Explore the {reg['name']}?",
                f"{names} want to explore past the {reg.get('gate', '').replace('_', ' ')}: {reg.get('blurb', '')} "
                f"They'd be gone about {EXPEDITION_VM // 60} village hours.",
                [{"id": "go", "label": f"Send {names}", "detail": "Reveals new land for walks, wood and buildings."},
                 {"id": "wait", "label": "Not yet", "detail": "They stay and keep working.", "default": True}],
                {"region": reg["id"], "members": [c["id"] for c in team]})

    def _do_explore(self, choice, data):
        if choice != "go":
            return "The explorers stay home for now."
        team = [cid for cid in data["members"] if self.v.work._free_for_talk(cid, self.v.work.chars())]
        if not team or data["region"] not in {r["id"] for r in self.explorable()}:
            return "The expedition couldn't leave right now."
        self.start_expedition(data["region"], team)
        return f"The expedition to the {self.v.layout.regions[data['region']]['name']} has set out."

    def _card_build_site(self):
        b = self.db.one("SELECT * FROM village_buildings WHERE status='planned' ORDER BY created_at LIMIT 1")
        if not b:
            return None
        lots = self.free_lots()
        if not lots:
            if not self.explorable():
                return None
            return (f"No room for the {b['name']}",
                    f"The villagers want to build the {b['name']}, but every explored spot is taken. Explore new "
                    "land first (an expedition card will come up).",
                    [{"id": "ok", "label": "Understood", "default": True}], {"building": b["id"], "lots": []})
        picks = self.rng.sample(lots, min(3, len(lots)))
        opts = [{"id": l["id"], "label": f"In the {self.v.layout.regions[l['region']]['name']}",
                 "detail": f"Lot by ({l['x']}, {l['y']})."} for l in picks]
        opts.append({"id": "later", "label": "Not yet", "default": True})
        return (f"Where should the {b['name']} go?",
                f"An approved idea gets its own building: {b['purpose'][:200]} The villagers build it in their free "
                f"time; it takes about {b['needed']} work sessions and {b['needed'] * WOOD_PER_SESSION} wood.",
                opts, {"building": b["id"]})

    def _do_build_site(self, choice, data):
        b = self.db.one("SELECT * FROM village_buildings WHERE id=?", (data["building"],))
        if not b or choice in ("later", "ok"):
            return "The building waits for now."
        if choice not in {l["id"] for l in self.free_lots()}:
            return "That spot isn't free any more."
        self.start_building(b["id"], choice)
        return f"Construction of the {b['name']} begins. Villagers will gather wood and build in their free time."

    def _card_family(self):
        st = self.state()
        if self.now_vm() - st["last_birth_vm"] < DAY:
            return None
        if len([c for c in self.v.engine.characters.values() if not c.get("is_overseer")]) >= st["max_population"]:
            return None
        pair = self.close_pair()
        if not pair:
            return None
        a, b = pair
        return (f"{a['name'].split()[0]} and {b['name'].split()[0]} want a family",
                f"{a['name']} and {b['name']} have grown close and would like to raise a child. A child plays around "
                f"the village (no AI, no load on the PC) and grows up in {GROW_UP_DAYS} village days into a new "
                "villager, which does use the AI.",
                [{"id": "bless", "label": "Bless them", "detail": "A child is born.", "cost": {"favor": 10}},
                 {"id": "no", "label": "Not now", "default": True}],
                {"a": a["id"], "b": b["id"]})

    def _do_family(self, choice, data):
        if choice != "bless":
            return "They'll wait a while."
        chars = self.v.engine.characters
        if data["a"] not in chars or data["b"] not in chars:
            return "That family can't happen any more."
        child = self.have_child(chars[data["a"]], chars[data["b"]])
        return f"A child, {child['name']}, is born." if child else "No room in the village for a child now."

    def _card_storm(self):
        return ("A storm is coming",
                "Dark clouds are rolling over the village. The young trees and the crops are exposed.",
                [{"id": "shield", "label": "Shield the village", "detail": "Nothing is lost.", "cost": {"favor": 12}},
                 {"id": "rain", "label": "Let it rain", "detail": "Crops love the rain, but a young tree may fall "
                                                                 "and spirits dip a little.", "default": True}], {})

    def _do_storm(self, choice, data):
        if choice == "shield":
            self.add(mood=3)
            return "The storm passes around the village. Everyone is grateful."
        self.db.execute("UPDATE world_objects SET stage=MIN(3, stage+1) WHERE kind='crop'")
        lost = ""
        young = self.db.all("SELECT id FROM world_objects WHERE kind='tree' AND stage<2")
        if young and self.rng.random() < 0.4:
            self.db.execute("DELETE FROM world_objects WHERE id=?", (self.rng.choice(young)["id"],))
            lost = " One young tree was blown over."
        self.add(mood=-5)
        self.bus.broadcast({"kind": "world_changed"})
        return "It poured all night: the crops shot up." + lost

    def _card_festival(self):
        st = self.state()
        if st["festival_until"] > self.now_vm() - DAY or self.food() < 3:
            return None
        return ("The villagers ask for a festival",
                "They'd like an evening of music and food in the Town Square.",
                [{"id": "hold", "label": "Hold the festival", "detail": "Mood rises a lot; idle AI talk pauses for 2 "
                                                                         "village hours (the PC rests too).",
                  "cost": {"food": 3}},
                 {"id": "work", "label": "Keep working", "detail": "Mood drops a little.", "default": True}], {})

    def _do_festival(self, choice, data):
        if choice != "hold":
            self.add(mood=-8)
            return "No festival this time. A few long faces."
        st = self.state()
        st["festival_until"] = self.now_vm() + 120
        self.save(st)
        self.add(mood=25, favor=3)
        return "Festival in the Town Square! Music, stew and dancing for two village hours."

    def _card_merchant(self):
        if self.state()["wood"] < 4:
            return None
        return ("A trader passes through",
                "A travelling trader offers a sack of seeds and saplings for some firewood.",
                [{"id": "trade", "label": "Trade 4 wood", "detail": "New trees and flowers appear around the village.",
                  "cost": {"wood": 4}},
                 {"id": "no", "label": "No thanks", "default": True}], {})

    def _do_merchant(self, choice, data):
        if choice != "trade":
            return "The trader moves on."
        life = self.v.engine.life
        planted = 0
        for kind in ("tree", "flowers", "flowers", "tree"):
            p = life._open_ground()
            if p:
                life._add(kind, "wild", p, "god", self.now_vm())
                planted += 1
        self.bus.broadcast({"kind": "world_changed"})
        return f"The villagers planted {planted} new trees and flower beds from the trader's seeds."

    def _card_quarrel(self):
        pair = self._free_adults(2)
        q = self.db.one("SELECT title FROM quests ORDER BY created_at DESC LIMIT 1")
        if len(pair) < 2 or not q:
            return None
        a, b = pair
        return (f"{a['name'].split()[0]} and {b['name'].split()[0]} disagree",
                f"{a['name'].split()[0]} thinks \"{q['title']}\" deserves the village's time; "
                f"{b['name'].split()[0]} thinks it's a distraction. They ask you to settle it.",
                [{"id": "a", "label": f"Side with {a['name'].split()[0]}"},
                 {"id": "b", "label": f"Side with {b['name'].split()[0]}"},
                 {"id": "both", "label": "Tell them to work it out", "default": True}],
                {"a": a["id"], "b": b["id"], "topic": q["title"]})

    def _do_quarrel(self, choice, data):
        chars = self.v.engine.characters
        a, b = chars.get(data["a"]), chars.get(data["b"])
        if not a or not b:
            return "The quarrel blew over."
        x, y = sorted([a["id"], b["id"]])
        if choice == "both":
            self.db.execute("UPDATE relationships SET familiarity=MIN(1, familiarity+0.05) WHERE a_id=? AND b_id=?", (x, y))
            self.add(mood=-2)
            return f"{a['name'].split()[0]} and {b['name'].split()[0]} talked it through themselves."
        winner, loser = (a, b) if choice == "a" else (b, a)
        stance = "worth pursuing" if choice == "a" else "a distraction"
        self.v.work.memory.add("owner_feedback", f"The GOD settled a disagreement about {data['topic'][:60]}",
                               f"The GOD sided with {winner['name']}: \"{data['topic']}\" is {stance}.", importance=3)
        self.db.execute("UPDATE relationships SET familiarity=MAX(0, familiarity-0.05) WHERE a_id=? AND b_id=?", (x, y))
        return f"You sided with {winner['name'].split()[0]}: \"{data['topic']}\" is {stance}. Everyone will remember."

    def _card_miracle(self):
        b = self.db.one("SELECT * FROM village_buildings WHERE status='building'")
        if not b:
            return None
        return (f"Speed up the {b['name']}?",
                f"The {b['name']} is {b['progress']}/{b['needed']} done.",
                [{"id": "bless", "label": "Lend a hand", "detail": "+3 progress at once.", "cost": {"favor": 15}},
                 {"id": "no", "label": "Let them build at their pace", "default": True}], {"building": b["id"]})

    def _do_miracle(self, choice, data):
        b = self.db.one("SELECT * FROM village_buildings WHERE id=? AND status='building'", (data["building"],))
        if choice != "bless" or not b:
            return "The builders carry on at their own pace."
        progress = min(b["needed"], b["progress"] + 3)
        self.db.execute("UPDATE village_buildings SET progress=? WHERE id=?", (progress, b["id"]))
        self._update_site_object(b["id"])
        if progress >= b["needed"]:
            self.finish_building(b["id"])
        self.bus.broadcast({"kind": "world_changed"})
        return f"Overnight, the {b['name']} grew by three days' work."

    def _card_blessing(self):
        if not self.db.one("SELECT 1 FROM world_objects WHERE kind IN ('crop','tree') AND stage<3"):
            return None
        return ("Bless the harvest?",
                "The gardens and orchards are growing slowly.",
                [{"id": "bless", "label": "Bless the harvest", "detail": "Everything growing jumps a stage.",
                  "cost": {"favor": 8}},
                 {"id": "no", "label": "Let nature take its course", "default": True}], {})

    def _do_blessing(self, choice, data):
        if choice != "bless":
            return "Nature takes its course."
        self.db.execute("UPDATE world_objects SET stage=MIN(3, stage+1) WHERE kind IN ('crop','tree')")
        self.bus.broadcast({"kind": "world_changed"})
        return "Everything in the gardens and orchards grew overnight."


# ====================================================================== standing, the Forbidden Tree, opinions
BLESS_COST = 5
PENANCE_VM = 240            # a rebuked villager does chores (no idea talks) for 4 village hours
BLESS_VM = 1440             # a blessing lasts a village day
FRUIT_VM = 720              # forbidden knowledge lasts half a village day
OPINION_GAP_VM = 1440       # villagers share their views of The GOD about once a village day
TREE_TALK_CHANCE = 0.35     # after staring at the tree, how often they say what they think (low priority AI)
PENANCE_CHORES = {"sweep_square": 4, "tidy_archive": 3, "fix_fence": 3, "gather_wood": 3, "tend_garden": 2}


def _first(c: dict) -> str:
    parts = c.get("name", "").split()
    return parts[1] if len(parts) > 1 and parts[0] in ("Supervisor", "Overseer") else (parts[0] if parts else "?")


class _Standing:
    def standing(self, cid: str | None = None) -> dict:
        all_ = self.db.get_kv("world_state", "standing", {}) or {}
        return all_.get(cid, {}) if cid else all_

    def _set_standing(self, cid: str, **changes) -> dict:
        all_ = self.db.get_kv("world_state", "standing", {}) or {}
        s = {**all_.get(cid, {}), **changes}
        all_[cid] = s
        self.db.set_kv("world_state", "standing", all_)
        self.bus.broadcast({"kind": "god_changed"})
        return s

    def _char(self, cid: str) -> dict:
        c = self.v.engine.characters.get(cid)
        if not c or c.get("is_overseer"):
            raise KeyError(cid)
        return c

    def bless(self, cid: str, reason: str = "") -> dict:
        c = self._char(cid)
        self.add(mood=2)
        econ = getattr(self.v, "economy", None)
        if econ:
            econ.pay(cid, 25, "blessed by The GOD")
        reason = " ".join(str(reason or "").split())[:300] or "for good work"
        s = self.standing(cid)
        s = self._set_standing(cid, blessings=s.get("blessings", 0) + 1, blessed_until=self.now_vm() + BLESS_VM,
                               penance_until=0)
        self.v.work.memory.add("owner_feedback", "The GOD blessed me", f"The GOD blessed me: {reason}. "
                               "Keep doing what earned it.", character_id=cid, importance=4)
        self.bus.publish("god", f"The GOD blessed {c['name']}: {reason}", actor_id=cid, importance=4)
        return s

    def rebuke(self, cid: str, reason: str = "") -> dict:
        c = self._char(cid)
        reason = " ".join(str(reason or "").split())[:300] or "for poor work"
        s = self.standing(cid)
        s = self._set_standing(cid, rebukes=s.get("rebukes", 0) + 1, penance_until=self.now_vm() + PENANCE_VM,
                               blessed_until=0)
        econ = getattr(self.v, "economy", None)
        if econ:
            econ.pay(cid, -25, "fined by The GOD")
        self.v.work.memory.add("owner_feedback", "The GOD rebuked me", f"The GOD rebuked me: {reason}. "
                               "Do better: avoid repeating it.", character_id=cid, importance=4)
        self.add(mood=-2)
        self.bus.publish("god", f"The GOD rebuked {c['name']}: {reason}. {_first(c)} does chores for a few hours "
                         "instead of idea talks.", actor_id=cid, importance=4)
        return s

    def in_penance(self, cid: str) -> bool:
        return self.standing(cid).get("penance_until", 0) > self.now_vm()

    def is_blessed(self, cid: str) -> bool:
        return self.standing(cid).get("blessed_until", 0) > self.now_vm()

    def has_fruit(self, cid: str) -> bool:
        return self.standing(cid).get("fruit_until", 0) > self.now_vm()

    def badge(self, cid: str) -> str:
        if self.has_fruit(cid):
            return "forbidden"
        if self.in_penance(cid):
            return "penance"
        if self.is_blessed(cid):
            return "blessed"
        return ""

    def honors(self) -> list[dict]:
        """The 'most helpful' board: ideas that reached you, ideas you approved, finished work, your blessings."""
        board = {c["id"]: {"id": c["id"], "name": c["name"], "ideas": 0, "approved": 0, "done": 0}
                 for c in self.v.engine.characters.values() if not c.get("is_overseer") and c.get("role") != "child"}
        for q in self.db.all("SELECT proposed_by, status FROM quests"):
            for cid in json.loads(q["proposed_by"] or "[]"):
                if cid in board:
                    board[cid]["ideas"] += 1
                    board[cid]["approved"] += q["status"] in ("approved", "done")
                    board[cid]["done"] += q["status"] == "done"
        out = []
        for cid, b in board.items():
            s = self.standing(cid)
            b.update(blessings=s.get("blessings", 0), rebukes=s.get("rebukes", 0), badge=self.badge(cid))
            b["score"] = b["ideas"] + 3 * b["approved"] + 5 * b["done"] + 2 * b["blessings"] - 2 * b["rebukes"]
            out.append(b)
        return sorted(out, key=lambda b: -b["score"])

    # ---- the Forbidden Tree
    def tree_place(self) -> str | None:
        return "forbidden_tree" if "forbidden_tree" in self.v.layout.rooms else None

    def on_tree_gaze(self, char: dict) -> None:
        """Someone stood staring at the tree. Sometimes they say what they think; sometimes temptation wins."""
        if char.get("role") == "child":
            return
        if self.rng.random() < TREE_TALK_CHANCE:
            self.v.work._spawn(f"tree:{char['id']}", self.v.work.speak_mind(char, "tree"))
        if not self.has_fruit(char["id"]) and self.rng.random() < 0.25:
            self.maybe_new_event(force_kind="temptation", data_hint={"cid": char["id"]})

    def _card_temptation(self, hint: dict | None = None):
        cid = (hint or {}).get("cid")
        c = self.v.engine.characters.get(cid or "")
        if not c:
            pool = [x for x in self.adults() if not self.has_fruit(x["id"])]
            if not pool or self.rng.random() > 0.3:
                return None
            c = self.rng.choice(pool)
        n = _first(c)
        return (f"{n} reaches for the forbidden fruit",
                f"{c['name']} has been staring at the Forbidden Tree again. The golden fruit hums. {n} believes one "
                "bite would show them things no villager has ever seen. Eating it gives forbidden knowledge: for "
                "half a village day, "
                f"{n} thinks with the Overseer's big model (bolder, sharper ideas, but heavier on the PC). It "
                "unsettles the village.",
                [{"id": "stop", "label": f"Stop {n}", "detail": f"{n} is disappointed (village mood -2)."},
                 {"id": "allow", "label": "Let them eat", "detail": f"Big-model ideas from {n} for half a day. "
                                                                    "Village mood -6."},
                 {"id": "share", "label": "Let the whole village wonder about it",
                  "detail": "Nobody eats. Everyone talks about it today.", "default": True}],
                {"cid": c["id"]})

    def _do_temptation(self, choice, data):
        c = self.v.engine.characters.get(data.get("cid", ""))
        if not c:
            return "The moment passed."
        n = _first(c)
        if choice == "stop":
            self.add(mood=-2)
            self.v.work.memory.add("owner_feedback", "The GOD stopped me at the Forbidden Tree",
                                   "The GOD forbade me from eating the forbidden fruit.", character_id=c["id"],
                                   importance=3)
            return f"You stopped {n}. The fruit stays on the tree."
        if choice == "allow":
            self._set_standing(c["id"], fruit_until=self.now_vm() + FRUIT_VM,
                               fruits=self.standing(c["id"]).get("fruits", 0) + 1)
            self.add(mood=-6)
            self.v.work.memory.add("owner_feedback", "I ate the forbidden fruit",
                                   "The GOD let me eat from the Forbidden Tree. I see further now: I should offer "
                                   "bold, unusual ideas nobody else would think of.", character_id=c["id"],
                                   importance=4)
            self.v.work._spawn(f"fruit:{c['id']}", self.v.work.speak_mind(c, "fruit"))
            return f"{n} ate the forbidden fruit. For half a day, {n} thinks with the Overseer's mind."
        for x in self.adults()[:3]:
            self.v.work._spawn(f"tree:{x['id']}", self.v.work.speak_mind(x, "tree"))
        return "Nobody eats, but the whole village talks about the tree today."

    # ---- what they think of The GOD
    def maybe_opinions(self) -> None:
        st = self.state()
        if self.now_vm() - st.get("last_opinions_vm", -OPINION_GAP_VM) < OPINION_GAP_VM:
            return
        hour = (self.now_vm() % 1440) / 60
        if not 9 <= hour < 20:
            return
        st["last_opinions_vm"] = self.now_vm()
        self.save(st)
        pool = list(self.adults())
        self.rng.shuffle(pool)
        for c in pool[:2]:
            self.v.work._spawn(f"opinion:{c['id']}", self.v.work.speak_mind(c, "god"))

    def save_opinion(self, cid: str, kind: str, text: str, appreciate: str = "", complain: str = "") -> None:
        ops = self.db.get_kv("world_state", "opinions", []) or []
        ops.insert(0, {"cid": cid, "kind": kind, "text": text[:400], "appreciate": appreciate[:300],
                       "complain": complain[:300], "vm": self.now_vm()})
        self.db.set_kv("world_state", "opinions", ops[:40])
        self.bus.broadcast({"kind": "god_changed"})

    def opinions(self, limit: int = 12) -> list[dict]:
        names = {c["id"]: c["name"] for c in self.v.engine.characters.values()}
        return [{**o, "name": names.get(o["cid"], o["cid"])} for o in (self.db.get_kv("world_state", "opinions", [])
                                                                        or [])[:limit]]


for _name, _fn in list(vars(_Standing).items()):
    if callable(_fn) and not _name.startswith("__"):
        setattr(GodGame, _name, _fn)


from .family import install as _install_family  # noqa: E402
_install_family(GodGame)

from .creatures import install as _install_creatures  # noqa: E402
_install_creatures(GodGame)
