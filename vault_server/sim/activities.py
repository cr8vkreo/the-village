"""Village life: what residents do when nobody has given them a task.

Plain code, no AI model. When a resident's schedule says work/break/free time and they have no
assignment, they pick an everyday activity: plant a tree, water the garden, cook, fish, plant
flowers in the square, read, or sit and think up ways to earn money for the owner.

Activities change the village for good: trees and vegetables are saved in the database, grow
over the days, can be harvested and cooked. The game draws them, so the village visibly
becomes nicer over time.
"""
from __future__ import annotations

import random
import uuid
from dataclasses import dataclass

from .routine import Intent
from .states import CharState

TREE_STAGE_MINUTES = 8 * 60      # vault minutes for a tree to grow one stage (0 sapling .. 3 fruiting)
CROP_STAGE_MINUTES = 3 * 60      # vault minutes per crop stage (0 seeds .. 3 ripe)
STUMP_REGROW_MINUTES = 12 * 60   # a stump sprouts (stage 1), then grows back into a sapling
WOOD_PER_TREE = 3                # wood a chopped tree gives the village
KEEP_WILD_TREES = 5              # villagers never chop the last few grown trees
MEALS_MAX = 6


@dataclass(frozen=True)
class Activity:
    id: str
    room: str            # location id, or "@work" for the resident's own workplace
    minutes: float       # how long it takes (vault minutes)
    doing: str           # shown above the resident
    state: str = str(CharState.IDLE)


ACTIVITIES = {a.id: a for a in [
    Activity("plant_tree", "orchard", 50, "Planting a fruit tree"),
    Activity("water_trees", "orchard", 30, "Watering the young trees"),
    Activity("plant_crops", "garden", 40, "Planting vegetables"),
    Activity("tend_garden", "garden", 30, "Watering the vegetables"),
    Activity("harvest", "garden", 30, "Harvesting vegetables"),
    Activity("cook", "cafeteria", 45, "Cooking a meal"),
    Activity("fish", "pond", 50, "Fishing at the pond"),
    Activity("flowers", "comms", 40, "Planting flowers in the square"),
    Activity("read", "research", 40, "Reading at the library"),
    Activity("money_ideas", "@work", 45, "Thinking up ways to earn money for the owner"),
    # anywhere in the village: open grass, paths, the edge of the woods
    Activity("plant_wild_tree", "@outdoors", 50, "Planting a tree"),
    Activity("wild_flowers", "@outdoors", 35, "Planting wildflowers"),
    Activity("stroll", "@outdoors", 25, "Taking a walk"),
    Activity("pick_berries", "@edge", 35, "Picking berries at the edge of the woods"),
    Activity("gather_wood", "@edge", 40, "Gathering firewood"),
    Activity("chop_tree", "@tree", 40, "Chopping down a tree"),
    Activity("watch_clouds", "@outdoors", 25, "Lying in the grass, watching the clouds"),
    Activity("sit_by_pond", "pond", 30, "Sitting by the pond"),
    Activity("sweep_square", "comms", 25, "Sweeping the Town Square"),
    Activity("feed_birds", "comms", 20, "Feeding the birds"),
    Activity("fix_fence", "orchard", 35, "Mending the orchard fence"),
    Activity("tinker", "engineering", 40, "Tinkering in the Workshop"),
    Activity("check_machines", "server", 25, "Checking the machines"),
    Activity("tidy_archive", "archives", 30, "Tidying the Archive House"),
    Activity("coffee", "cafeteria", 25, "Having a coffee at the Café"),
    Activity("visit_cottages", "quarters", 30, "Visiting the cottages"),
    Activity("stretch", "@outdoors", 20, "Stretching in the sun"),
    # things the God game brings
    Activity("build", "@site", 45, "Building"),
    Activity("work_at_building", "@building", 45, "Working at"),
    Activity("festival", "comms", 40, "Dancing at the festival"),
    Activity("gaze_tree", "forbidden_tree", 20, "Staring at the Forbidden Tree"),
    Activity("forage", "woods_clearing", 35, "Foraging in the woods"),
    Activity("mine", "old_mine", 45, "Mining in the Old Mine"),
    # children (no AI: just play)
    Activity("play_tag", "comms", 20, "Playing tag"),
    Activity("butterflies", "@outdoors", 20, "Chasing butterflies"),
    Activity("sandcastle", "pond", 25, "Building a sandcastle by the pond"),
    Activity("climb_tree", "orchard", 20, "Climbing a tree"),
    Activity("story_time", "research", 25, "Listening to stories in the Library"),
    Activity("hide_seek", "@outdoors", 20, "Playing hide and seek"),
]}
CHILD_WEIGHTS = {"play_tag": 3, "butterflies": 3, "sandcastle": 2, "climb_tree": 2, "story_time": 2, "hide_seek": 2}
LEISURE = {"stroll", "watch_clouds", "sit_by_pond", "coffee", "feed_birds", "stretch", "fish", "visit_cottages",
           "read", "pick_berries", "cook"}

# how likely each activity is, by schedule block (before checking it's possible right now)
WEIGHTS = {
    "work": {"money_ideas": 4, "plant_tree": 1, "plant_crops": 1, "tend_garden": 1,
             "harvest": 1, "flowers": 1, "read": 1, "plant_wild_tree": 1, "wild_flowers": 1, "stroll": 1,
             "fix_fence": 1, "tinker": 1, "check_machines": 1, "tidy_archive": 1, "sweep_square": 1,
             "chop_tree": 1},
    "break": {"cook": 3, "fish": 1, "tend_garden": 1, "read": 1, "money_ideas": 1, "coffee": 2, "stroll": 2,
              "sit_by_pond": 1, "feed_birds": 1, "stretch": 1, "watch_clouds": 1},
    "free": {"plant_tree": 2, "plant_crops": 2, "tend_garden": 1, "harvest": 2, "cook": 2,
             "fish": 2, "flowers": 2, "read": 1, "money_ideas": 2, "plant_wild_tree": 2, "wild_flowers": 2,
             "stroll": 3, "pick_berries": 2, "gather_wood": 1, "watch_clouds": 1, "sit_by_pond": 1,
             "feed_birds": 1, "coffee": 1, "visit_cottages": 1, "stretch": 1, "fix_fence": 1, "tinker": 1,
             "gaze_tree": 1, "forage": 2, "mine": 2, "chop_tree": 2},
}
MAX_WILD = {"tree": 16, "flowers": 22}     # the village fills up slowly, not into a jungle
WEIGHTS["social"] = WEIGHTS["free"]


class VillageLife:
    def __init__(self, db, layout, bus, rng: random.Random | None = None):
        self.db = db
        self.layout = layout
        self.bus = bus
        self.rng = rng or random.Random()
        self.current: dict[str, dict] = {}       # character id -> {activity, key, target, ends_at, started}
        self.enabled = True
        self.idle_label = ""                     # set from the owner's Village focus
        self.god = None                          # the God game (buildings, wood, mood), when running
        self.sky = None                          # time and weather
        self.real_time = False                   # village clock = real clock: shorter activities
        self._growth_checked = 0.0

    # ---------- world objects ----------
    def objects(self) -> list[dict]:
        return [dict(r) for r in self.db.all("SELECT id, kind, location_id, x, y, stage, created_by FROM world_objects")]

    def stats(self) -> dict:
        return {"meals": self.db.get_kv("world_state", "meals", 0), "produce": self.db.get_kv("world_state", "produce", 0),
                "fish": self.db.get_kv("world_state", "fish", 0)}

    def _free_plot(self, room: str, kind: str) -> list[int] | None:
        used = {(r["x"], r["y"]) for r in self.db.all("SELECT x, y FROM world_objects WHERE location_id=?", (room,))}
        free = [p for p in self.layout.plots.get(room, []) if tuple(p) not in used]
        return self.rng.choice(free) if free else None

    def _open_ground(self, edge: bool = False) -> list[int] | None:
        """A random grass tile out in the open (or near the edge of the woods), away from buildings, roads,
        water and other things already growing there."""
        L = self.layout
        taken = {(r["x"], r["y"]) for r in self.db.all("SELECT x, y FROM world_objects")}
        plots = {tuple(p) for ps in L.plots.values() for p in ps}
        roads = getattr(L, "road_tiles", None)
        if roads is None:
            roads = set()
            for r in (L.data.get("roads") or []):
                roads |= {(x, y) for x in range(r["x"], r["x"] + r["w"]) for y in range(r["y"], r["y"] + r["h"])}
            for l in (L.data.get("lots") or []):          # building lots stay clear for future buildings
                roads |= {(x, y) for x in range(l["x"] - 1, l["x"] + l["w"] + 1)
                          for y in range(l["y"] - 1, l["y"] + l["h"] + 4)}
            L.road_tiles = roads
        v = L.data.get("village") or {"x": 0, "y": 0, "w": L.width, "h": L.height}
        b = int(L.data.get("border", 2)) + int(v.get("thickness", 0))
        # the village itself, plus any land the villagers have explored
        areas = [(v["x"] + b, v["y"] + b, v["x"] + v["w"] - b, v["y"] + v["h"] - b)]
        if not edge:
            areas += [(r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]) for rid, r in L.regions.items()
                      if rid in L.explored]
        for _ in range(60):
            x0, y0, x1, y1 = self.rng.choice(areas)
            if edge:              # a band just inside the woods around the village
                side, depth = self.rng.randrange(4), self.rng.randrange(1, 4)
                x = self.rng.randrange(x0 + 1, x1 - 1) if side < 2 else (x0 + depth if side == 2 else x1 - 1 - depth)
                y = (y0 + depth if side == 0 else y1 - 1 - depth) if side < 2 else self.rng.randrange(y0 + 1, y1 - 1)
            else:
                x, y = self.rng.randrange(x0 + 1, x1 - 1), self.rng.randrange(y0 + 1, y1 - 1)
            if (x, y) in roads or (x, y) in plots or L.zone_at(x + 0.5, y + 0.5) != "outdoors":
                continue
            if not all(L.walkable(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                continue        # keep clear of walls, water and the woods' edge itself
            if not edge and any((x + dx, y + dy) in taken for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                continue
            return [x, y]
        return None

    def _objs(self, room: str, kind: str, where: str = "") -> list[dict]:
        return [dict(r) for r in self.db.all(
            f"SELECT * FROM world_objects WHERE location_id=? AND kind=? {where}", (room, kind))]

    # ---------- choosing what to do ----------
    def possible(self, act_id: str) -> tuple[bool, list[int] | None]:
        """Can this activity be done right now? Returns (yes, the plot to work at)."""
        room = ACTIVITIES[act_id].room
        if not room.startswith("@") and (room not in self.layout.rooms or not self.layout.rooms[room].spots):
            return False, None        # a place out in land nobody has explored yet
        if act_id == "plant_tree":
            p = self._free_plot("orchard", "tree")
            return p is not None, p
        if act_id == "water_trees":
            young = self._objs("orchard", "tree", "AND stage < 3")
            return bool(young), [young[0]["x"], young[0]["y"]] if young else None
        if act_id == "plant_crops":
            p = self._free_plot("garden", "crop")
            return p is not None, p
        if act_id == "tend_garden":
            growing = self._objs("garden", "crop", "AND stage < 3")
            return bool(growing), [growing[0]["x"], growing[0]["y"]] if growing else None
        if act_id == "harvest":
            ripe = self._objs("garden", "crop", "AND stage >= 3")
            return bool(ripe), [ripe[0]["x"], ripe[0]["y"]] if ripe else None
        if act_id == "flowers":
            p = self._free_plot("comms", "flowers")
            return p is not None, p
        if act_id == "cook":
            return self.stats()["meals"] < MEALS_MAX, None
        if act_id in ("plant_wild_tree", "wild_flowers"):
            kind = "tree" if act_id == "plant_wild_tree" else "flowers"
            if self.db.one("SELECT COUNT(*) n FROM world_objects WHERE location_id='wild' AND kind=?",
                           (kind,))["n"] >= MAX_WILD[kind]:
                return False, None
            p = self._open_ground()
            return p is not None, p
        if act_id == "chop_tree":
            t = self.choppable()
            return t is not None, [t["x"], t["y"]] if t else None
        if act_id == "build":
            site = self.god.site_for_work() if self.god else None
            return site is not None, None
        if act_id == "work_at_building":
            return bool(self.god and self.god.built_places()), None
        if ACTIVITIES[act_id].room in ("@outdoors", "@edge"):
            p = self._open_ground(edge=ACTIVITIES[act_id].room == "@edge")
            return p is not None, p
        return True, None

    def intent(self, char: dict, base: Intent, minutes_now: float) -> Intent:
        """Replace a plain routine intent (work with no task, break, free time) with an activity."""
        if not self.enabled or base.kind == "rest" or char.get("is_overseer"):
            self.current.pop(char["id"], None)
            return base
        cur = self.current.get(char["id"])
        if cur and cur["block"] == base.key and (cur["ends_at"] is None or minutes_now < cur["ends_at"]):
            return self._as_intent(char, cur, base)
        cur = self._choose(char, base, minutes_now)
        self.current[char["id"]] = cur
        return self._as_intent(char, cur, base)

    def _choose(self, char: dict, base: Intent, minutes_now: float) -> dict:
        weights = dict(WEIGHTS.get(base.kind, WEIGHTS["free"]))
        wet = self.sky and self.sky.weather().get("kind") in ("rain", "storm", "snow")
        if char.get("role") == "child":
            weights = dict(CHILD_WEIGHTS)
            buddy = self.god.kid_play_partner(char["id"]) if self.god else None
            if buddy and self.rng.random() < 0.6 and not wet:    # children play together
                t = buddy["target"]
                return {"activity": buddy["activity"], "block": base.key,
                        "key": f"act:{char['id']}:{uuid.uuid4().hex[:6]}", "room": buddy["room"], "plot": None,
                        "target": [t[0] + self.rng.uniform(-1.2, 1.2), t[1] + self.rng.uniform(-0.6, 0.6)] if t else None,
                        "ends_at": None, "started": None,
                        "label": f"{ACTIVITIES[buddy['activity']].doing} with {buddy['with']['name'].split()[0]}"}
        elif self.god and self.god.in_penance(char["id"]):
            from .godgame import PENANCE_CHORES
            weights = dict(PENANCE_CHORES)                  # rebuked: chores only, for a few hours
        elif self.god:
            boost = self.god.leisure_boost()
            if boost >= 4:                                  # festival: everyone to the square
                weights = {"festival": 1}
            else:
                for k in LEISURE & set(weights):
                    weights[k] *= boost
                weights["build"] = 5                        # a building going up draws helpers
                weights["work_at_building"] = 2
                if self.god.wood_needed():
                    weights["gather_wood"] = weights.get("gather_wood", 0) + 4
                    weights["chop_tree"] = weights.get("chop_tree", 0) + 3
        if wet:                                             # bad weather: most people stay in
            for k in list(weights):
                outdoors = ACTIVITIES[k].room in ("@outdoors", "@edge", "@site", "garden", "orchard", "pond", "comms")
                weights[k] *= 0.2 if outdoors else 2.0
        previous = (self.current.get(char["id"]) or {}).get("activity")
        if previous in weights:
            weights[previous] *= 0.3          # vary it a little
        options = []
        for act_id, w in weights.items():
            ok, plot = self.possible(act_id)
            if ok:
                options.append((act_id, w, plot))
        act_id, _, plot = self.rng.choices(options, weights=[o[1] for o in options], k=1)[0]
        act = ACTIVITIES[act_id]
        room = char["work_room"] if act.room == "@work" else act.room
        extra = {}
        if room in ("@outdoors", "@edge", "@tree"):
            room = "comms"        # out and about: counted as the village centre, but they go to the spot itself
        elif room == "@site":
            site = self.god.site_for_work()
            room, extra = site["room"], {"site": site["id"], "label": f"Building the {site['name']}",
                                         "fixed_target": site["target"]}
        elif room == "@building":
            rid, name = self.rng.choice(self.god.built_places())
            room, extra = rid, {"label": f"Working at the {name}"}
        if plot:
            target = [plot[0] + 0.5, plot[1] + 1.4]      # stand just below the plot, facing it
            if not self.layout.walkable(int(target[0]), int(target[1])):
                target = [plot[0] + 1.4, plot[1] + 0.5]
        else:
            target = None
        if extra.get("fixed_target"):
            target = extra.pop("fixed_target")
        return {"activity": act_id, "block": base.key, "key": f"act:{char['id']}:{uuid.uuid4().hex[:6]}",
                "room": room, "plot": plot, "target": target, "ends_at": None, "started": None, **extra}

    def _as_intent(self, char: dict, cur: dict, base: Intent) -> Intent:
        act = ACTIVITIES[cur["activity"]]
        doing = cur.get("label") or self._doing(act)
        return Intent(key=cur["key"], priority=base.priority, room_id=cur["room"], kind=base.kind,
                      state_on_arrival=act.state if base.kind == "work" else str(base.state_on_arrival),
                      activity=doing, reason=doing.lower(), target=cur["target"])

    def _doing(self, act: Activity) -> str:
        if act.id == "money_ideas" and self.idle_label:
            return self.idle_label
        return act.doing

    # ---------- doing it ----------
    def arrived(self, cid: str, minutes_now: float) -> None:
        cur = self.current.get(cid)
        if cur and cur["started"] is None:
            cur["started"] = minutes_now
            scale = 0.5 if self.real_time else 1.0      # in real time, 45 village minutes would feel like forever
            cur["ends_at"] = minutes_now + ACTIVITIES[cur["activity"]].minutes * scale * self.rng.uniform(0.8, 1.2)

    def finish_due(self, characters: dict, minutes_now: float) -> list[str]:
        """Apply finished activities to the village. Returns ids whose activity finished."""
        done = []
        for cid, cur in list(self.current.items()):
            if cur["ends_at"] is not None and minutes_now >= cur["ends_at"] and cid in characters:
                self._apply(characters[cid], cur, minutes_now)
                done.append(cid)
                cur["ends_at"] = minutes_now        # next intent() call picks something new
        return done

    def _apply(self, char: dict, cur: dict, now: float) -> None:
        name, act, plot = char["name"], cur["activity"], cur["plot"]
        words = name.split()
        first = words[1] if len(words) > 1 and words[0] in ("Supervisor", "Overseer") else words[0]
        changed, text = True, None
        if act == "plant_tree" and plot and self.possible("plant_tree")[0]:
            if not self.db.one("SELECT 1 FROM world_objects WHERE location_id='orchard' AND x=? AND y=?", tuple(plot)):
                self._add("tree", "orchard", plot, char["id"], now)
                text = f"{first} planted a fruit tree in the Orchard."
        elif act == "water_trees" and plot:
            self.db.execute("UPDATE world_objects SET updated_at=updated_at-? WHERE kind='tree' AND x=? AND y=?",
                            (TREE_STAGE_MINUTES * 0.4, plot[0], plot[1]))
            text = f"{first} watered the young trees."
        elif act == "plant_crops" and plot:
            if not self.db.one("SELECT 1 FROM world_objects WHERE location_id='garden' AND x=? AND y=?", tuple(plot)):
                self._add("crop", "garden", plot, char["id"], now)
                text = f"{first} planted vegetables in the garden."
        elif act == "tend_garden" and plot:
            self.db.execute("UPDATE world_objects SET updated_at=updated_at-? WHERE kind='crop' AND x=? AND y=?",
                            (CROP_STAGE_MINUTES * 0.5, plot[0], plot[1]))
            text = f"{first} watered the vegetables."
        elif act == "harvest" and plot:
            if self.db.execute("DELETE FROM world_objects WHERE kind='crop' AND stage>=3 AND x=? AND y=?",
                               tuple(plot)).rowcount:
                self.db.set_kv("world_state", "produce", self.stats()["produce"] + 1)
                text = f"{first} harvested vegetables."
        elif act == "cook":
            st = self.stats()
            if st["produce"] > 0:
                self.db.set_kv("world_state", "produce", st["produce"] - 1)
                text = f"{first} cooked a fresh vegetable stew at the Café."
            else:
                text = f"{first} cooked a meal at the Café."
            self.db.set_kv("world_state", "meals", min(MEALS_MAX, st["meals"] + 1))
        elif act == "fish":
            if self.rng.random() < 0.55:
                self.db.set_kv("world_state", "fish", self.stats()["fish"] + 1)
                text = f"{first} caught a fish at the pond."
            else:
                changed = False
        elif act in ("plant_wild_tree", "wild_flowers") and plot:
            kind = "tree" if act == "plant_wild_tree" else "flowers"
            if not self.db.one("SELECT 1 FROM world_objects WHERE x=? AND y=?", tuple(plot)):
                self._add(kind, "wild", plot, char["id"], now)
                text = (f"{first} planted a tree out in the open." if kind == "tree"
                        else f"{first} planted wildflowers.")
        elif act in ("pick_berries", "gather_wood"):
            text = f"{first} came back with {'a basket of berries' if act == 'pick_berries' else 'an armful of firewood'}."
            if act == "pick_berries":
                self.db.set_kv("world_state", "produce", self.stats()["produce"] + 1)
        elif act == "chop_tree" and plot:
            wood = self.fell_at(plot[0], plot[1], now)
            if wood:
                if self.god:
                    self.god.add(wood=wood)
                text = f"{first} chopped down a tree (+{wood} wood)."
            else:
                changed = False          # someone (maybe the GOD) got to it first
        elif act == "flowers" and plot:
            if not self.db.one("SELECT 1 FROM world_objects WHERE location_id='comms' AND x=? AND y=?", tuple(plot)):
                self._add("flowers", "comms", plot, char["id"], now)
                text = f"{first} planted flowers in the Town Square."
        else:
            changed = False
        if act == "build" and self.god and cur.get("site"):
            self.god.on_build_session(char, cur["site"])
            changed, text = False, None
        if self.god and char.get("role") != "child":
            self.god.on_activity_done(char, act)
            if act == "gaze_tree":
                self.god.on_tree_gaze(char)
        if text:
            self.bus.publish("village", text, actor_id=char["id"], room_id=cur["room"], importance=1)
        if changed:
            self.bus.broadcast({"kind": "world_changed"})

    # ---------- trees: chopping and regrowing ----------
    def _stand_by(self, x: int, y: int) -> bool:
        return self.layout.walkable(x, y + 1) or self.layout.walkable(x + 1, y)

    def choppable(self) -> dict | None:
        """A grown tree a villager may chop: wild trees out in the open (never the orchard's fruit trees, never
        the last few), or trees in the explored new lands that someone can stand next to."""
        busy = {tuple(c["plot"]) for c in self.current.values() if c.get("activity") == "chop_tree" and c.get("plot")}
        grown = [dict(r) for r in self.db.all(
            "SELECT * FROM world_objects WHERE kind='tree' AND location_id='wild' AND stage>=3")]
        options = [{"x": r["x"], "y": r["y"], "id": r["id"]} for r in grown if (r["x"], r["y"]) not in busy] \
            if len(grown) > KEEP_WILD_TREES else []
        L = self.layout
        options += [{"x": x, "y": y, "id": None} for x, y in L.trees
                    if L.region_at(x, y) in L.explored and (x, y) not in busy and not L.rocky(x, y)
                    and self._stand_by(x, y)]
        return self.rng.choice(options) if options else None

    def fell(self, obj_id: str, now: float) -> None:
        """The tree comes down and leaves a stump, which grows back over time."""
        self.db.execute("UPDATE world_objects SET kind='stump', stage=0, updated_at=? WHERE id=?", (now, obj_id))

    def fell_at(self, x: int, y: int, now: float) -> int:
        """Chop whatever tree stands on tile (x, y). Returns the wood it gives (0 = no tree there)."""
        row = self.db.one("SELECT * FROM world_objects WHERE kind='tree' AND x=? AND y=?", (x, y))
        if row:
            if row["stage"] < 1:
                return 0
            self.fell(row["id"], now)
            return WOOD_PER_TREE if row["stage"] >= 2 else 1
        if self.layout.fell(x, y):                    # a tree painted on the map
            felled = self.db.get_kv("world_state", "felled_trees", [])
            felled.append([x, y])
            self.db.set_kv("world_state", "felled_trees", felled)
            self._add("stump", "wild", [x, y], "chop", now)
            self.bus.broadcast({"kind": "map_changed"})
            return WOOD_PER_TREE
        return 0

    def restore_felled(self) -> None:
        self.layout.restore_felled(self.db.get_kv("world_state", "felled_trees", []))

    def chop(self, x: int, y: int, now: float) -> dict:
        """The GOD (walking in the village) chops the tree on tile (x, y). Any grown tree will do."""
        row = self.db.one("SELECT stage FROM world_objects WHERE kind='tree' AND x=? AND y=?", (x, y))
        if row and row["stage"] < 1:
            return {"ok": False, "error": "That's only a sapling. Let it grow."}
        wood = self.fell_at(x, y, now)
        if not wood:
            return {"ok": False, "error": "There's no tree there to chop."}
        if self.god:
            self.god.add(wood=wood)
        self.bus.publish("village", f"The GOD chopped down a tree (+{wood} wood).", importance=1)
        self.bus.broadcast({"kind": "world_changed"})
        return {"ok": True, "wood": wood}

    def _add(self, kind: str, room: str, plot: list[int], who: str, now: float) -> None:
        self.db.execute("INSERT INTO world_objects(id, kind, location_id, x, y, stage, planted_at, updated_at, created_by)"
                        " VALUES (?,?,?,?,?,0,?,?,?)", ("o" + uuid.uuid4().hex[:8], kind, room, plot[0], plot[1], now, now, who))

    def grow(self, minutes_now: float) -> None:
        """Trees and crops grow with vault time. Meals get eaten slowly."""
        if minutes_now - self._growth_checked < 10:
            return
        self._growth_checked = minutes_now
        grew = False
        for kind, per in (("tree", TREE_STAGE_MINUTES), ("crop", CROP_STAGE_MINUTES)):
            for r in self.db.all("SELECT id, stage, updated_at FROM world_objects WHERE kind=? AND stage<3", (kind,)):
                if minutes_now - r["updated_at"] >= per:
                    self.db.execute("UPDATE world_objects SET stage=stage+1, updated_at=? WHERE id=?", (minutes_now, r["id"]))
                    grew = True
        for r in self.db.all("SELECT id, stage, updated_at FROM world_objects WHERE kind='stump'"):
            if minutes_now - r["updated_at"] >= STUMP_REGROW_MINUTES:
                if r["stage"] == 0:          # a green shoot appears
                    self.db.execute("UPDATE world_objects SET stage=1, updated_at=? WHERE id=?", (minutes_now, r["id"]))
                else:                        # and becomes a sapling again
                    self.db.execute("UPDATE world_objects SET kind='tree', stage=0, updated_at=? WHERE id=?",
                                    (minutes_now, r["id"]))
                grew = True
        meals = self.stats()["meals"]
        if meals and int(minutes_now) % 240 < 10 and self.db.get_kv("world_state", "meal_eaten_at", 0) < minutes_now - 200:
            self.db.set_kv("world_state", "meals", meals - 1)
            self.db.set_kv("world_state", "meal_eaten_at", minutes_now)
            grew = True
        if grew:
            self.bus.broadcast({"kind": "world_changed"})
