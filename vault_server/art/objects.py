"""Things that change in the village (trees, crops, flowers, meals) and little activity icons.

One sheet of 32x32 cells. Each object is drawn with its base at (16, 28) in its cell, so the game
puts that point on the bottom-middle of the object's tile.
"""
from __future__ import annotations

from .canvas import Canvas, hexc, shade
from .village import OUT, WOOD_D, tree

CELL = 32
NAMES = [
    "tree_0", "tree_1", "tree_2", "tree_3",
    "crop_0", "crop_1", "crop_2", "crop_3",
    "flowers_0", "flowers_1", "flowers_2", "meal",
    "icon_water", "icon_seed", "icon_cook", "icon_fish",
    "icon_book", "icon_money", "icon_talk", "icon_sleep",
    "icon_work", "icon_wait", "icon_flower", "icon_harvest",
    "site_0", "site_1", "site_2", "site_3", "icon_build", "icon_explore", "icon_party", "icon_play",
    "stump_0", "stump_1", "logs", "icon_chop", "icon_mine", "icon_sweep", "icon_fix", "icon_stroll",
]


def render() -> tuple[Canvas, dict]:
    cols = 4
    sheet = Canvas(CELL * cols, CELL * ((len(NAMES) + cols - 1) // cols))
    frames = {}
    for i, name in enumerate(NAMES):
        c = Canvas(CELL, CELL)
        DRAW[name.rsplit("_", 1)[0] if name[-1].isdigit() else name](c, name)
        x, y = (i % cols) * CELL, (i // cols) * CELL
        sheet.blit(c, x, y)
        frames[name] = [x, y, CELL, CELL]
    return sheet, {"cell": CELL, "anchor": [16, 28], "frames": frames}


def _stage(name: str) -> int:
    return int(name[-1])


def d_tree(c: Canvas, name: str) -> None:
    s = _stage(name)
    if s == 0:                                  # sapling
        c.vline(16, 22, 28, WOOD_D)
        for dx, dy in ((-2, 21), (2, 20), (0, 19), (-1, 23), (1, 22)):
            c.set(16 + dx, dy, hexc("5fbf5a"))
        c.outline(OUT)
        return
    if s == 1:                                  # young tree
        c.rect(15, 20, 16, 28, WOOD_D)
        c.disc(16, 16, 6, OUT)
        c.disc(16, 15.5, 5.2, hexc("4f9a48"))
        c.disc(14.5, 14, 2.5, hexc("6abf5a"))
        return
    tree(c, 16, 13, 10)
    if s == 3:                                  # fruiting
        for dx, dy in ((-5, -2), (4, -4), (1, 3), (-3, 5), (6, 2), (-7, 3)):
            c.disc(16 + dx, 13 + dy, 1.4, hexc("e8463a"))
            c.set(16 + dx - 1, 13 + dy - 1, hexc("ff9a8a"))


def d_crop(c: Canvas, name: str) -> None:
    s = _stage(name)
    base = 27
    if s == 0:
        for dx in (-4, 0, 4):
            c.set(16 + dx, base - 2, hexc("e8d8a0"))
        return
    green, dark = hexc("6abf4a"), hexc("3f8a36")
    heights = [0, 3, 6, 9][s]
    for dx in (-5, 0, 5):
        x = 16 + dx
        c.vline(x, base - heights, base, dark)
        c.set(x - 1, base - heights + 1, green)
        c.set(x + 1, base - heights + 1, green)
        if s >= 2:
            c.set(x - 2, base - heights + 3, green)
            c.set(x + 2, base - heights + 2, green)
        if s == 3:                                       # ripe vegetables
            veg = [hexc("e8792a"), hexc("e8463a"), hexc("b05ad0")][(dx + 5) // 5]
            c.disc(x + 0.5, base - 1.5, 1.8, veg)
    c.outline(shade(dark, -0.2))


def d_flowers(c: Canvas, name: str) -> None:
    palette = [[hexc("f06a8a"), hexc("ffd24a")], [hexc("ffffff"), hexc("ffd24a")], [hexc("9a8aff"), hexc("ffffff")]]
    petal, centre = palette[_stage(name)]
    c.disc(16, 25, 7, hexc("3f8a36"))
    c.disc(15, 24, 5, hexc("5fa65a"))
    for (x, y) in ((11, 22), (16, 20), (21, 23), (13, 26), (19, 26)):
        for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
            c.set(x + dx, y + dy, petal)
        c.set(x, y, centre)
    c.outline(OUT)


def d_meal(c: Canvas, name: str) -> None:
    c.disc(16, 24, 6, OUT)
    c.disc(16, 23.5, 5.4, hexc("f4f0e8"))
    c.disc(16, 23, 3.6, hexc("d0763a"))
    c.set(15, 22, hexc("6abf4a"))
    c.set(17, 23, hexc("e8463a"))
    for y in (14, 16):
        c.set(14, y, (255, 255, 255, 140))
        c.set(18, y - 1, (255, 255, 255, 140))


def _bubble(c: Canvas) -> None:
    c.rect(8, 8, 23, 21, OUT)
    c.rect(9, 9, 22, 20, hexc("fff8e0"))
    c.set(15, 22, OUT)
    c.set(16, 22, OUT)
    c.set(15, 21, hexc("fff8e0"))
    c.set(16, 23, OUT)


def d_icon(c: Canvas, name: str) -> None:
    _bubble(c)
    kind = name.split("_", 1)[1]
    ink = hexc("3a3040")
    if kind == "water":
        c.rect(11, 13, 17, 18, hexc("4f9ad8"))
        c.hline(18, 20, 13, hexc("4f9ad8"))
        c.set(21, 15, hexc("8fd0ff"))
        c.set(20, 17, hexc("8fd0ff"))
    elif kind == "seed":
        c.vline(16, 13, 18, hexc("3f8a36"))
        c.set(15, 12, hexc("6abf4a"))
        c.set(17, 13, hexc("6abf4a"))
        c.hline(12, 20, 19, hexc("7e5a3a"))
    elif kind == "cook":
        c.rect(11, 15, 20, 18, hexc("4a4a52"))
        c.hline(9, 22, 15, hexc("6a6a72"))
        for x in (13, 16, 19):
            c.set(x, 13, (180, 180, 180, 255))
            c.set(x - 1, 12, (200, 200, 200, 255))
    elif kind == "fish":
        c.rect(11, 14, 18, 17, hexc("8fb0d8"))
        c.set(19, 13, hexc("8fb0d8"))
        c.set(19, 18, hexc("8fb0d8"))
        c.set(12, 15, ink)
    elif kind == "book":
        c.rect(11, 12, 20, 18, hexc("4f78b8"))
        c.vline(16, 12, 18, hexc("ffffff"))
    elif kind == "money":
        c.disc(16, 15, 4.5, hexc("e8b830"))
        c.disc(16, 15, 3.2, hexc("ffd24a"))
        c.vline(16, 12, 18, hexc("a07a10"))
        c.hline(14, 17, 13, hexc("a07a10"))
        c.hline(15, 18, 17, hexc("a07a10"))
    elif kind == "talk":
        for x in (12, 16, 20):
            c.rect(x - 1, 14, x, 15, ink)
    elif kind == "sleep":
        c.hline(12, 15, 12, ink)
        c.set(14, 13, ink)
        c.hline(12, 15, 14, ink)
        c.hline(17, 19, 15, ink)
        c.set(18, 16, ink)
        c.hline(17, 19, 17, ink)
    elif kind == "work":
        c.rect(11, 12, 13, 14, hexc("7d7f8a"))
        c.rect(14, 13, 20, 13, hexc("7d7f8a"))
        c.rect(15, 14, 16, 19, hexc("b98a58"))
    elif kind == "wait":
        c.disc(16, 15, 4.5, ink)
        c.disc(16, 15, 3.5, hexc("ffffff"))
        c.vline(16, 12, 15, ink)
        c.hline(16, 18, 15, ink)
    elif kind == "flower":
        for dx, dy in ((0, -2), (-2, 0), (2, 0), (0, 2)):
            c.disc(16 + dx, 15 + dy, 1.4, hexc("f06a8a"))
        c.set(16, 15, hexc("ffd24a"))
    elif kind == "harvest":
        c.disc(13, 16, 2.4, hexc("e8792a"))
        c.disc(18, 16, 2.4, hexc("b05ad0"))
        c.set(13, 13, hexc("6abf4a"))
        c.set(18, 13, hexc("6abf4a"))


def d_site(c: Canvas, name: str) -> None:
    """A building going up: marked-out ground, then a frame, then walls and a half roof."""
    stage = int(name[-1])
    WOOD = hexc("b98a58")
    c.rect(4, 24, 27, 29, hexc("a9845a"))                    # cleared ground
    c.rect(2, 26, 5, 29, hexc("8a6a44"))                     # a stack of planks
    c.hline(2, 6, 25, WOOD)
    if stage >= 1:                                           # posts
        for x in (6, 15, 24):
            c.vline(x, 12, 27, WOOD_D)
            c.vline(x + 1, 12, 27, WOOD)
        c.hline(6, 25, 12, WOOD_D)
    if stage >= 2:                                           # walls
        for y in range(16, 27, 3):
            c.hline(7, 24, y, WOOD)
        c.hline(6, 25, 19, WOOD_D)
    if stage >= 3:                                           # half a roof
        for i in range(6):
            c.hline(6 + i, 25 - i, 11 - i, hexc("b5483a") if i % 2 else hexc("c45a44"))
    c.rect(26, 18, 27, 27, hexc("e8c24a"))                   # a ladder
    for y in range(19, 27, 2):
        c.hline(26, 28, y, WOOD_D)


def d_icon2(c: Canvas, name: str) -> None:
    """More activity icons, in the same speech-bubble frame as the others."""
    _bubble(c)
    kind = name.split("_", 1)[1]
    if kind == "build":                                       # a hammer
        c.rect(12, 12, 19, 14, hexc("7d7f8a"))
        c.rect(15, 15, 16, 19, hexc("8a5a3a"))
    elif kind == "explore":                                   # a little map with a red route
        c.rect(11, 12, 20, 18, hexc("e8d8a8"))
        for i, (x, y) in enumerate(((12, 17), (14, 15), (16, 16), (18, 13))):
            c.set(x, y, hexc("c45a44"))
        c.set(19, 13, hexc("c45a44"))
    elif kind == "party":                                     # confetti
        for dx, dy, col in ((-4, -3, "e05a7a"), (2, -3, "ffd24a"), (-1, 0, "4f9ad8"), (3, 1, "6abf4a"),
                            (-3, 2, "ffd24a"), (1, 3, "e05a7a")):
            c.set(16 + dx, 15 + dy, hexc(col))
    elif kind == "chop":                                      # an axe
        c.rect(15, 11, 16, 20, hexc("8a5a3a"))
        c.rect(12, 11, 14, 14, hexc("9aa0ac"))
        c.set(12, 11, hexc("dfe4ea"))
    elif kind == "mine":                                      # a pickaxe
        c.rect(15, 12, 16, 20, hexc("8a5a3a"))
        c.hline(11, 20, 12, hexc("7d7f8a"))
        c.set(11, 13, hexc("7d7f8a"))
        c.set(20, 13, hexc("7d7f8a"))
    elif kind == "sweep":                                     # a broom
        c.vline(16, 10, 16, hexc("8a5a3a"))
        c.rect(13, 17, 19, 19, hexc("e0b84a"))
    elif kind == "fix":                                       # a wrench
        c.rect(15, 13, 16, 20, hexc("7d7f8a"))
        c.rect(13, 10, 18, 12, hexc("7d7f8a"))
        c.set(15, 10, hexc("fff8e0"))
        c.set(16, 10, hexc("fff8e0"))
    elif kind == "stroll":                                    # footprints
        for x, y in ((13, 17), (14, 18), (18, 12), (19, 13)):
            c.set(x, y, hexc("3a3040"))
    else:                                                     # a ball
        c.disc(16, 15, 3, hexc("e05a7a"))
        c.set(15, 14, hexc("ffffff"))


def d_stump(c: Canvas, name: str) -> None:
    """What's left of a chopped tree; stage 1 has a green shoot coming back."""
    bark, top, ring = hexc("6b4a2e"), hexc("d9b07a"), hexc("b8895a")
    c.rect(11, 22, 20, 28, OUT)
    c.rect(12, 23, 19, 28, bark)
    c.vline(14, 24, 28, shade(bark, -0.08))
    c.vline(17, 24, 27, shade(bark, -0.08))
    c.rect(11, 20, 20, 23, OUT)
    c.rect(12, 21, 19, 22, top)
    c.hline(14, 17, 21, ring)
    c.set(15, 22, ring)
    c.set(16, 22, ring)
    c.set(10, 28, bark)                                       # roots
    c.set(21, 28, bark)
    if _stage(name) == 1:
        for dx, dy in ((0, 0), (0, -1), (-1, -2), (1, -3), (0, -2)):
            c.set(18 + dx, 19 + dy, hexc("6abf5a"))


def d_logs(c: Canvas, name: str) -> None:
    """A small pile of chopped logs."""
    bark, end, ring = hexc("7a5434"), hexc("e0b884"), hexc("b8895a")
    for cx, cy in ((12, 25), (19, 25), (15.5, 21)):
        c.disc(cx, cy, 3.6, OUT)
        c.disc(cx, cy, 3.0, bark)
        c.disc(cx, cy, 2.1, end)
        c.set(int(cx), int(cy), ring)


DRAW = {"tree": d_tree, "crop": d_crop, "flowers": d_flowers, "meal": d_meal, "site": d_site,
        "stump": d_stump, "logs": d_logs, "icon_build": d_icon2, "icon_explore": d_icon2, "icon_party": d_icon2,
        "icon_play": d_icon2, "icon_chop": d_icon2, "icon_mine": d_icon2, "icon_sweep": d_icon2, "icon_fix": d_icon2,
        "icon_stroll": d_icon2}
for _n in NAMES:
    if _n.startswith("icon_") and _n not in DRAW:
        DRAW[_n] = d_icon
