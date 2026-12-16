"""The village: a top-down tile map, its places, and how people walk around it.

A position is (x, y) in tiles; a person stands at a tile's centre (x + 0.5, y + 0.5).
Buildings, water and the tree border can't be walked on; everything else can.
People follow real paths (A* over the tile grid): no teleporting, no walking through walls.
"Locations" (the old rooms: Library, Workshop, Café...) are walkable areas, mostly the yards in
front of buildings, so you can always see who is where.
"""
from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

LAYOUT_FILE = Path(__file__).resolve().parent / "village.json"

WALK_SPEED = 2.2       # tiles per real second


@dataclass
class Spot:
    index: int
    x: float
    y: float


@dataclass
class Room:
    """A named place in the village (kept the name Room: the rest of the code calls them rooms)."""
    id: str
    name: str
    kind: str
    purpose: str
    capacity: int
    x0: int
    y0: int
    w: int
    h: int
    spots: list[Spot] = field(default_factory=list)

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x < self.x0 + self.w and self.y0 <= y < self.y0 + self.h

    @property
    def center(self) -> tuple[float, float]:
        return self.x0 + self.w / 2, self.y0 + self.h / 2

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "kind": self.kind, "purpose": self.purpose,
                "capacity": self.capacity, "x": self.x0, "y": self.y0, "w": self.w, "h": self.h,
                "spots": [[s.x, s.y] for s in self.spots]}


def _hash01(x: int, y: int, seed: int = 0) -> float:
    """A fixed pseudo-random number per tile (so the woods look the same every time)."""
    h = (x * 73856093) ^ (y * 19349663) ^ (seed * 83492791)
    h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
    return (h & 0xFFFF) / 0x10000


TREE_DENSITY = {"woods": 0.22, "fields": 0.03, "river": 0.06, "hills": 0.08, "grove": 0.15}


class Layout:
    def __init__(self, data: dict):
        self.data = data
        self.width = int(data["width"])
        self.height = int(data["height"])
        self.plots: dict[str, list[list[int]]] = data.get("plots", {})
        self.regions: dict[str, dict] = {r["id"]: r for r in data.get("regions", [])}
        self.explored: set[str] = set()
        self.trees: set[tuple[int, int]] = set()          # wild trees in the new lands (drawn and blocked)
        self.felled: set[tuple[int, int]] = set()         # trees chopped down (no longer drawn or blocked)
        self.base_blocked = self._base_blocked()
        self.data["_trees"] = sorted([x, y] for x, y in self.trees)     # the map picture draws these too
        self.data["_wild"] = sorted([x, y] for x, y in self.wild)
        self.rooms: dict[str, Room] = {}
        for r in data["locations"]:
            self._add_room(r)
        self._rebuild()

    # ---------- what can be walked on ----------
    def _rect_tiles(self, r: dict, margin: int = 0):
        for y in range(r["y"] - margin, r["y"] + r["h"] + margin):
            for x in range(r["x"] - margin, r["x"] + r["w"] + margin):
                if 0 <= x < self.width and 0 <= y < self.height:
                    yield x, y

    def _base_blocked(self) -> list[list[bool]]:
        d = self.data
        border = int(d.get("border", 0))
        blocked = [[False] * self.width for _ in range(self.height)]
        for y in range(self.height):
            for x in range(self.width):
                if x < border or y < border or x >= self.width - border or y >= self.height - border:
                    blocked[y][x] = True
        v = d.get("village")
        if v:                       # the old village's tree line, with gates out to the new lands
            t = int(v.get("thickness", 2))
            gates = {xy for g in v.get("gates", []) for xy in self._rect_tiles(g)}
            for y in range(v["y"], v["y"] + v["h"]):
                for x in range(v["x"], v["x"] + v["w"]):
                    ring = x >= v["x"] + v["w"] - t or y >= v["y"] + v["h"] - t
                    if ring and (x, y) not in gates and x < self.width and y < self.height:
                        blocked[y][x] = True
        for r in list(d.get("buildings", [])) + list(d.get("water", [])):
            for x, y in self._rect_tiles(r):
                blocked[y][x] = True
        # the wilds: land that isn't the village or any region yet (dense forest; it becomes land later)
        owned = [v] if v else []
        owned += list(self.regions.values())
        self.wild = set()
        if v:
            for y in range(self.height):
                for x in range(self.width):
                    if not blocked[y][x] and not any(o["x"] <= x < o["x"] + o["w"] and o["y"] <= y < o["y"] + o["h"]
                                                     for o in owned):
                        self.wild.add((x, y))
                        blocked[y][x] = True
        # trees in the new lands: never on roads, lots, places or by the water
        keep_clear = set()
        for group in ("roads", "locations", "water"):
            for r in d.get(group, []):
                keep_clear |= set(self._rect_tiles(r, 1))
        for lot in d.get("lots", []):
            keep_clear |= set(self._rect_tiles({**lot, "h": lot["h"] + 3}, 1))
        self.trees = set()
        for reg in self.regions.values():
            dens = TREE_DENSITY.get(reg.get("terrain"), 0.05)
            for x, y in self._rect_tiles(reg):
                if (x, y) in keep_clear or blocked[y][x] or (x, y) in getattr(self, "felled", ()):
                    continue
                edge = min(x - reg["x"], y - reg["y"], reg["x"] + reg["w"] - 1 - x, reg["y"] + reg["h"] - 1 - y)
                if _hash01(x, y, 7) < dens + (0.12 if edge == 0 and reg.get("terrain") == "fields" else 0):
                    self.trees.add((x, y))
                    blocked[y][x] = True
        return blocked

    def _rebuild(self) -> None:
        """Blocked = fixed obstacles + land nobody has explored yet + anything that can't be reached."""
        blocked = [row[:] for row in self.base_blocked]
        for rid, reg in self.regions.items():
            if rid not in self.explored:
                for x, y in self._rect_tiles(reg):
                    blocked[y][x] = True
        # flood fill from the village road: pockets nobody can walk to are treated as blocked
        start = (24, 12) if 0 <= 24 < self.width and 0 <= 12 < self.height and not blocked[12][24] else None
        if start:
            seen = {start}
            stack = [start]
            while stack:
                x, y = stack.pop()
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < self.width and 0 <= ny < self.height and not blocked[ny][nx] and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            for y in range(self.height):
                for x in range(self.width):
                    if not blocked[y][x] and (x, y) not in seen:
                        blocked[y][x] = True
        self.blocked = blocked
        for room in self.rooms.values():
            room.spots = self._spread_spots(room)

    # ---------- chopping trees ----------
    def rocky(self, x: int, y: int) -> bool:
        """In the rocky hills most 'trees' are drawn as boulders: those can't be chopped."""
        from ..art.village import R
        reg = self.regions.get(self.region_at(x, y) or "")
        return bool(reg) and (reg.get("theme") or reg.get("terrain")) == "hills" and R.at(x, y, 24) < 0.6

    def fell(self, x: int, y: int) -> bool:
        """Take a tree off the map: it is no longer drawn or in the way. False if there's no tree there."""
        if (x, y) not in self.trees or self.rocky(x, y):
            return False
        self.trees.discard((x, y))
        self.felled.add((x, y))
        self.base_blocked[y][x] = False
        self.data["_trees"] = sorted([tx, ty] for tx, ty in self.trees)
        self._rebuild()
        return True

    def restore_felled(self, tiles) -> None:
        """At start-up: the trees chopped in earlier sessions stay chopped."""
        for t in tiles or []:
            x, y = int(t[0]), int(t[1])
            self.felled.add((x, y))
            if (x, y) in self.trees:
                self.trees.discard((x, y))
                self.base_blocked[y][x] = False
        self.data["_trees"] = sorted([tx, ty] for tx, ty in self.trees)
        self._rebuild()

    def set_explored(self, region_ids) -> None:
        self.explored = {r for r in region_ids if r in self.regions}
        self._rebuild()

    def region_at(self, x: float, y: float) -> str | None:
        for rid, r in self.regions.items():
            if r["x"] <= x < r["x"] + r["w"] and r["y"] <= y < r["y"] + r["h"]:
                return rid
        return None

    def _add_room(self, r: dict) -> Room:
        room = Room(id=r["id"], name=r["name"], kind=r["kind"], purpose=r["purpose"],
                    capacity=int(r["capacity"]), x0=r["x"], y0=r["y"], w=r["w"], h=r["h"])
        self.rooms[room.id] = room
        return room

    def add_building(self, b: dict, yard: dict) -> None:
        """A new building the villagers finished (on a lot), plus the yard in front of it as a place."""
        if any(x["id"] == b["id"] for x in self.data["buildings"]):
            return
        self.data["buildings"].append(b)
        self.data["locations"].append(yard)
        for x, y in self._rect_tiles(b):
            self.base_blocked[y][x] = True
        self._add_room(yard)
        self._rebuild()

    def extend(self, land: dict) -> None:
        """New land beyond the old edge (see frontier.py): the map grows, the new region starts under fog."""
        d = self.data
        if any(r["id"] == land["region"]["id"] for r in d.get("regions", [])):
            return
        d["width"], d["height"] = land["width"], land["height"]
        self.width, self.height = land["width"], land["height"]
        d.setdefault("regions", []).append(land["region"])
        self.regions[land["region"]["id"]] = land["region"]
        for key in ("roads", "water", "lots"):
            d.setdefault(key, []).extend(land[key])
        for loc in land["locations"]:
            d["locations"].append(loc)
            self._add_room(loc)
        self.base_blocked = self._base_blocked()
        for b in d["buildings"]:
            for x, y in self._rect_tiles(b):
                self.base_blocked[y][x] = True
        d["_trees"] = sorted([x, y] for x, y in self.trees)
        d["_wild"] = sorted([x, y] for x, y in self.wild)
        self._rebuild()

    def _spread_spots(self, room: Room) -> list[Spot]:
        """Standing places spread over the location, never on a plot (tree, crop) or a wall."""
        plots = {tuple(p) for ps in self.plots.values() for p in ps}
        tiles = [(x, y) for y in range(room.y0, room.y0 + room.h) for x in range(room.x0, room.x0 + room.w)
                 if not self.blocked[y][x] and (x, y) not in plots]
        chosen: list[tuple[int, int]] = []
        cx, cy = room.center
        tiles.sort(key=lambda t: (abs(t[0] + 0.5 - cx) + abs(t[1] + 0.5 - cy)))
        for min_gap in (2.5, 1.5, 1.0):
            for t in tiles:
                if len(chosen) >= room.capacity:
                    break
                if all(math.dist(t, c) >= min_gap for c in chosen):
                    chosen.append(t)
        return [Spot(i, x + 0.5, y + 0.5) for i, (x, y) in enumerate(chosen)]

    @classmethod
    def load(cls, path: Path = LAYOUT_FILE) -> "Layout":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.data.items() if k not in ("locations", "regions") and not k.startswith("_")}
        d["rooms"] = [r.to_dict() for r in self.rooms.values()]
        d["regions"] = [{**r, "explored": r["id"] in self.explored} for r in self.regions.values()]
        # where the owner's avatar can walk: one string per row, "1" = walkable
        d["walk"] = ["".join("0" if b else "1" for b in row) for row in self.blocked]
        # trees on the map that can be chopped (explored land only; boulders left out)
        d["trees"] = sorted([x, y] for x, y in self.trees
                            if (self.region_at(x, y) in self.explored) and not self.rocky(x, y))
        return d

    # ---------- where am I ----------
    def walkable(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height and not self.blocked[y][x]

    def room_at(self, x: float, y: float) -> Room | None:
        for room in self.rooms.values():
            if room.contains(x, y):
                return room
        return None

    def zone_at(self, x: float, y: float) -> str:
        """Location id, or 'outdoors' for roads and open ground."""
        room = self.room_at(x, y)
        return room.id if room else "outdoors"

    def nearest_walkable(self, x: float, y: float) -> tuple[int, int]:
        tx, ty = int(x), int(y)
        if self.walkable(tx, ty):
            return tx, ty
        for r in range(1, max(self.width, self.height)):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if self.walkable(tx + dx, ty + dy):
                        return tx + dx, ty + dy
        raise ValueError("no walkable tile")

    # ---------- walking ----------
    def plan_path(self, x: float, y: float, tx: float, ty: float) -> list[list[float]]:
        """Waypoints (tile centres, then the exact target) along walkable tiles. A*, 8 directions,
        no corner cutting past walls."""
        start = self.nearest_walkable(x, y)
        goal = self.nearest_walkable(tx, ty)
        if start == goal:
            return [[float(tx), float(ty)]]
        open_ = [(0.0, 0.0, start)]
        came: dict[tuple[int, int], tuple[int, int]] = {}
        cost = {start: 0.0}
        while open_:
            _, g, cur = heapq.heappop(open_)
            if cur == goal:
                break
            if g > cost.get(cur, math.inf):
                continue
            cx, cy = cur
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, ny = cx + dx, cy + dy
                if not self.walkable(nx, ny):
                    continue
                if dx and dy and not (self.walkable(cx + dx, cy) and self.walkable(cx, cy + dy)):
                    continue
                ng = g + (1.4142 if dx and dy else 1.0)
                if ng < cost.get((nx, ny), math.inf):
                    cost[(nx, ny)] = ng
                    came[(nx, ny)] = cur
                    heapq.heappush(open_, (ng + math.dist((nx, ny), goal), ng, (nx, ny)))
        if goal not in came and goal != start:
            return [[float(tx), float(ty)]]          # unreachable: shouldn't happen on a sane map
        tiles = [goal]
        while tiles[-1] != start:
            tiles.append(came[tiles[-1]])
        tiles.reverse()
        # keep only the corners of the route, so movement looks smooth
        pts = [(t[0] + 0.5, t[1] + 0.5) for t in tiles[1:]]
        simplified = []
        for i, p in enumerate(pts):
            if 0 < i < len(pts) - 1:
                a, b = pts[i - 1], pts[i + 1]
                if (p[0] - a[0], p[1] - a[1]) == (b[0] - p[0], b[1] - p[1]):
                    continue
            simplified.append([p[0], p[1]])
        if simplified:
            simplified[-1] = [float(tx), float(ty)]
        else:
            simplified = [[float(tx), float(ty)]]
        return simplified


def step_along(x: float, y: float, path: list[list[float]], dt: float) -> tuple[float, float, list[list[float]]]:
    """Advance along waypoints for dt seconds at walking speed. Returns new (x, y, remaining path)."""
    remaining = [list(p) for p in path]
    budget = WALK_SPEED * dt
    while remaining and budget > 1e-9:
        tx, ty = remaining[0]
        dist = math.hypot(tx - x, ty - y)
        if dist <= budget:
            x, y = tx, ty
            budget -= dist
            remaining.pop(0)
        else:
            x += (tx - x) / dist * budget
            y += (ty - y) / dist * budget
            budget = 0
    return x, y, remaining
