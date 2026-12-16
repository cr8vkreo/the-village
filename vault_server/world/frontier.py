"""New land beyond the map. The world is a grid of chunks (50 x 34 tiles); the old village is chunk (0, 0).
When the villagers have explored everything, a new chunk appears under fog next to the explored land:
a new region with its own landscape, roads joined to the neighbours, building lots and a landmark. There is
no limit: the map keeps growing east and south as long as they keep exploring."""
from __future__ import annotations

import random

CW, CH = 50, 34
BORDER = 2
THEMES = [
    # terrain (tree density in layout.TREE_DENSITY), names, blurb
    ("woods", ["Whistling Pines", "Deepwood", "Fernhollow", "Mossy Wilds", "Owl Woods"],
     "Dense woods: firewood, mushrooms and quiet trails."),
    ("fields", ["Amber Meadows", "Windy Plains", "Clover Fields", "Sunny Steppe", "Barley Downs"],
     "Open meadows: plenty of room for new buildings."),
    ("lake", ["Misty Lake", "Mirror Waters", "Heron Shore", "Lily Lake", "Blue Hollow"],
     "A lake with reedy shores: good fishing and calm walks."),
    ("hills", ["Stonecrown Hills", "Granite Rise", "Windy Tors", "Pebble Heights", "Cairn Hills"],
     "Rocky hills: stone, views and the odd gem."),
    ("grove", ["Silver Grove", "Cherry Hollow", "Orchard Vale", "Blossom Dell", "Honey Grove"],
     "A sunny grove of fruit trees: food and shade."),
]
LANDMARKS = {"woods": "Trailhead", "fields": "Crossroads", "lake": "Lakeshore", "hills": "Lookout", "grove": "Glade"}


def _overlaps(a: dict, b: dict, m: int = 0) -> bool:
    return not (a["x"] + a["w"] + m <= b["x"] or b["x"] + b["w"] + m <= a["x"] or
                a["y"] + a["h"] + m <= b["y"] or b["y"] + b["h"] + m <= a["y"])


def chunks_taken(data: dict) -> dict[tuple, dict]:
    """(cx, cy) -> the region (or the village) that occupies it."""
    out = {tuple(data["village"]["chunk"]): {"id": "village", **data["village"]}}
    for r in data.get("regions", []):
        out[tuple(r["chunk"])] = r
    return out


def next_chunk(data: dict, explored: set, rng: random.Random) -> tuple[int, int] | None:
    """A free chunk next to explored land (east or south only, so coordinates stay positive)."""
    taken = chunks_taken(data)
    open_ = {tuple(data["village"]["chunk"])} | {tuple(r["chunk"]) for r in data.get("regions", [])
                                                 if r["id"] in explored}
    options = []
    for cx, cy in open_:
        for nx, ny in ((cx + 1, cy), (cx, cy + 1)):
            if (nx, ny) not in taken:
                options.append((nx, ny))
    if not options:
        return None
    options.sort(key=lambda c: (c[0] + c[1], rng.random()))       # grow outward evenly
    return options[0]


def generate(data: dict, chunk: tuple[int, int], rng: random.Random) -> dict:
    """The new region, its roads, lots, water and landmark (not yet applied to the map)."""
    cx, cy = chunk
    taken = chunks_taken(data)
    used_names = {r["name"] for r in data.get("regions", [])}
    terrain, names, blurb = rng.choice(THEMES)
    name = next((n for n in rng.sample(names, len(names)) if n not in used_names), f"{names[0]} {cx}-{cy}")
    rid = f"land_{cx}_{cy}"
    x0, y0 = cx * CW, cy * CH
    region = {"id": rid, "name": name, "x": x0, "y": max(y0, BORDER), "w": CW, "h": CH - (BORDER if cy == 0 else 0),
              "terrain": "river" if terrain == "lake" else terrain, "theme": terrain, "chunk": [cx, cy],
              "blurb": blurb}
    left, above = taken.get((cx - 1, cy)), taken.get((cx, cy - 1))
    region["requires"] = [n["id"] for n in (left, above) if n and n["id"] != "village"] or []
    # explorers set out from a neighbour's landmark (or the village gate)
    nb = left or above
    region["gate"] = nb.get("landmark") if nb and nb.get("landmark") else ("east_gate" if left else "south_gate")
    region["hy"] = left["hy"] if left else y0 + 12
    region["vx"] = above["vx"] if above else x0 + 24
    roads = []
    if left:        # the road continues from the neighbour on the left, across the whole chunk
        roads.append({"x": left["vx"], "y": region["hy"], "w": x0 + CW - left["vx"], "h": 2})
    if above:       # and down from the neighbour above
        roads.append({"x": region["vx"], "y": above["hy"], "w": 2, "h": y0 + CH - above["hy"]})
    if not left:
        roads.append({"x": x0, "y": region["hy"], "w": CW, "h": 2})
    if not above:
        roads.append({"x": region["vx"], "y": max(y0, BORDER), "w": 2, "h": CH})
    water, locations, lots = [], [], []
    blockers = list(roads)
    if terrain == "lake":
        for _ in range(30):
            lk = {"x": x0 + rng.randint(4, CW - 16), "y": y0 + rng.randint(4, CH - 11), "w": rng.randint(8, 12),
                  "h": rng.randint(4, 6)}
            if not any(_overlaps(lk, r, 3) for r in blockers):
                water.append(lk)
                blockers.append(lk)
                break
    # the landmark: a meeting place by the road crossing
    for _ in range(40):
        lm = {"x": region["vx"] + rng.choice([-8, 4]), "y": region["hy"] + rng.choice([-5, 3]), "w": 6, "h": 3}
        if x0 + 2 <= lm["x"] <= x0 + CW - 8 and y0 + 2 <= lm["y"] <= y0 + CH - 5 and \
                not any(_overlaps(lm, r, 1) for r in blockers):
            loc = {"id": f"{rid}_landmark", "name": f"{name} {LANDMARKS[terrain]}", "kind": "landmark",
                   "region": rid, "purpose": blurb, "capacity": 4, **lm}
            locations.append(loc)
            blockers.append(lm)
            region["landmark"] = loc["id"]
            break
    # two or three building lots (7 x 5, with a 3-tile yard below)
    for _ in range(200):
        if len(lots) >= 3:
            break
        lot = {"x": x0 + rng.randint(3, CW - 11), "y": y0 + rng.randint(3, CH - 11), "w": 7, "h": 5}
        if not any(_overlaps({**lot, "h": 8}, r, 2) for r in blockers):
            lots.append({"id": f"lot_{cx}_{cy}_{len(lots)}", "region": rid, **lot})
            blockers.append({**lot, "h": 8})
    return {"region": region, "roads": roads, "water": water, "locations": locations, "lots": lots,
            "width": max(int(data["width"]), x0 + CW + BORDER), "height": max(int(data["height"]), y0 + CH + BORDER)}
