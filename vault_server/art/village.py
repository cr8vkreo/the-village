"""The village map, drawn by code from village.json: grass, roads, the pond, buildings, yards and props.

Everything you see in the map picture comes from the layout the backend walks on, so the picture
and the simulation can never disagree. Things that change (trees, crops, flowers, meals) are drawn
by the game on top of this picture from objects.png.
"""
from __future__ import annotations

import math

from .canvas import Canvas, Color, Rand, hexc, ramp, shade

T = 16
R = Rand(20261214)

GRASS = [hexc("6fae4f"), hexc("79b957"), hexc("64a247"), hexc("86c25f")]
THEME = "village"        # set by render(): "village", "city" or "vault" changes the ground, roads, trees and wilds
DIRT = hexc("cfa76a")
DIRT_D = hexc("b48a52")
STONE = hexc("b9b2a2")
WATER = hexc("3f86c8")
ROOF = {"red": hexc("c45a44"), "blue": hexc("4f78b8"), "brown": hexc("8f6440"), "grey": hexc("7d7f8a")}
WALL = {"red": hexc("efe0c2"), "blue": hexc("e9e2cf"), "brown": hexc("d9b98c"), "grey": hexc("c9c5bb")}
WOOD = hexc("9a6a40")
WOOD_D = hexc("704a2a")
OUT = hexc("2b2030")


def noise(x: float, y: float, scale: float, seed: int = 0) -> float:
    """Smooth value noise in 0..1."""
    xs, ys = x / scale, y / scale
    x0, y0 = math.floor(xs), math.floor(ys)
    fx, fy = xs - x0, ys - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = R.at(x0, y0, seed), R.at(x0 + 1, y0, seed)
    c, d = R.at(x0, y0 + 1, seed), R.at(x0 + 1, y0 + 1, seed)
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


# ------------------------------------------------------------------ ground
GRASS_TILE = 720            # the grass repeats every 720 px (a multiple of both noise scales and the tile size)
_grass_cache: dict = {}


def _wrap_noise(x: int, y: int, scale: int, seed: int) -> float:
    """Value noise whose lattice wraps every GRASS_TILE pixels, so grass tiles join without seams."""
    n = GRASS_TILE // scale
    xs, ys = x / scale, y / scale
    x0, y0 = math.floor(xs), math.floor(ys)
    fx, fy = xs - x0, ys - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = R.at(x0 % n, y0 % n, seed), R.at((x0 + 1) % n, y0 % n, seed)
    c, d = R.at(x0 % n, (y0 + 1) % n, seed), R.at((x0 + 1) % n, (y0 + 1) % n, seed)
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _grass_tile() -> list:
    """Drawn once per run (about 2 seconds), then reused for every map: grass never changes."""
    if "tile" not in _grass_cache:
        N = GRASS_TILE
        cv = Canvas(N, N)
        for y in range(N):
            for x in range(N):
                n = _wrap_noise(x, y, 18, 0) * 0.7 + _wrap_noise(x, y, 5, 1) * 0.3
                col = GRASS[2] if n < 0.38 else (GRASS[0] if n < 0.6 else GRASS[1])
                r = R.at(x, y, 7)
                if r < 0.025:
                    col = GRASS[3]
                elif r < 0.04:
                    col = shade(col, -0.07)
                cv.px[y * N + x] = col
        _grass_cache["tile"] = cv.px
    return _grass_cache["tile"]


def _theme_tile() -> list:
    """City: pale paving slabs. Vault: dark riveted metal plates. One 64 px tile, repeated."""
    key = "tile-" + THEME
    if key not in _grass_cache:
        N = 64
        cv = Canvas(N, N)
        for y in range(N):
            for x in range(N):
                if THEME == "city":
                    base = hexc("b8b4aa") if ((x // 32) + (y // 16)) % 2 else hexc("c2beb4")
                    col = shade(base, -0.18) if x % 32 == 0 or y % 16 == 0 else shade(base, (R.at(x, y, 5) - 0.5) * 0.06)
                else:
                    base = hexc("3a3f4a")
                    col = shade(base, -0.25) if x % 32 == 0 or y % 32 == 0 else shade(base, (R.at(x, y, 5) - 0.5) * 0.08)
                    if (x % 32, y % 32) in ((3, 3), (28, 3), (3, 28), (28, 28)):
                        col = hexc("6a7080")
                cv.px[y * N + x] = col
        _grass_cache[key] = cv.px
    return _grass_cache[key]


def grass(cv: Canvas, x0: int, y0: int, x1: int, y1: int) -> None:
    if THEME in ("city", "vault"):
        tile, N = _theme_tile(), 64
        for y in range(y0, y1):
            row = tile[(y % N) * N:(y % N) * N + N]
            cv.px[y * cv.w + x0:y * cv.w + x1] = (row * ((x1 // N) + 2))[x0 % N:x0 % N + (x1 - x0)]
        return
    tile, N = _grass_tile(), GRASS_TILE
    for y in range(y0, y1):
        row = tile[(y % N) * N:(y % N) * N + N]
        line = (row * ((x1 // N) + 2))[x0 % N:x0 % N + (x1 - x0)]
        cv.px[y * cv.w + x0:y * cv.w + x1] = line
    # tufts and tiny flowers
    for ty in range(y0 // T, (y1 + T - 1) // T):
        for tx in range(x0 // T, (x1 + T - 1) // T):
            r = R.at(tx, ty, 11)
            px, py = tx * T + int(R.at(tx, ty, 12) * 12) + 2, ty * T + int(R.at(tx, ty, 13) * 12) + 2
            if r < 0.35:
                for dx, dy in ((0, 0), (-1, -1), (1, -1), (0, -2)):
                    cv.set(px + dx, py + dy, shade(GRASS[0], -0.12))
            elif r < 0.42:
                fc = [hexc("ffffff"), hexc("ffe46a"), hexc("f08ab0"), hexc("9ab8ff")][int(R.at(tx, ty, 14) * 4)]
                for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
                    cv.set(px + dx, py + dy, fc)
                cv.set(px, py, hexc("ffd24a"))


def dirt(cv: Canvas, rx: int, ry: int, rw: int, rh: int, base: Color = DIRT) -> None:
    x0, y0, x1, y1 = rx * T, ry * T, (rx + rw) * T, (ry + rh) * T
    if THEME in ("city", "vault") and base == DIRT:          # streets / glowing walkways
        horiz = rw >= rh
        for y in range(y0, y1):
            for x in range(x0, x1):
                if THEME == "city":
                    col = shade(hexc("4a4d55"), (R.at(x, y, 21) - 0.5) * 0.08)
                    mid = (y - y0 == (y1 - y0) // 2) if horiz else (x - x0 == (x1 - x0) // 2)
                    if mid and ((x if horiz else y) // 8) % 2 == 0:
                        col = hexc("e8e2c8")
                else:
                    col = hexc("262a33")
                    edge = (y - y0 in (0, y1 - y0 - 1)) if horiz else (x - x0 in (0, x1 - x0 - 1))
                    if edge:
                        col = hexc("4fd8e8")
                cv.px[y * cv.w + x] = col
        return
    for y in range(y0, y1):
        for x in range(x0, x1):
            edge = min(x - x0, y - y0, x1 - 1 - x, y1 - 1 - y)
            n = noise(x, y, 6, 3)
            col = base if n > 0.35 else shade(base, -0.04)
            if R.at(x, y, 21) < 0.03:
                col = shade(base, -0.12)
            if edge == 0 and R.at(x, y, 22) < 0.55:
                continue                                  # ragged edge into the grass
            if edge <= 1:
                col = shade(base, -0.08)
            cv.px[y * cv.w + x] = col


def cobbles(cv: Canvas, rx: int, ry: int, rw: int, rh: int) -> None:
    x0, y0 = rx * T, ry * T
    for y in range(y0, y0 + rh * T):
        for x in range(x0, x0 + rw * T):
            row = (y - y0) // 5
            off = 4 if row % 2 else 0
            cx = (x - x0 + off) % 8
            cy = (y - y0) % 5
            stone = shade(STONE, (R.at((x - x0 + off) // 8, row, 31) - 0.5) * 0.08)
            col = shade(STONE, -0.18) if cx == 0 or cy == 0 else stone
            if cx == 1 and cy == 1:
                col = shade(stone, 0.06)
            cv.px[y * cv.w + x] = col
    cv.rect(x0, y0, x0 + rw * T - 1, y0, shade(STONE, -0.25))


def planks(cv: Canvas, rx: int, ry: int, rw: int, rh: int, base: Color = hexc("b98a58")) -> None:
    x0, y0 = rx * T, ry * T
    for y in range(y0, y0 + rh * T):
        for x in range(x0, x0 + rw * T):
            row = (y - y0) // 4
            col = shade(base, -0.15) if (y - y0) % 4 == 3 else shade(base, (R.at(row, (x - x0 + row * 7) // 20, 41) - 0.5) * 0.06)
            if (x - x0 + row * 7) % 20 == 0:
                col = shade(base, -0.15)
            cv.px[y * cv.w + x] = col


def gravel(cv: Canvas, rx: int, ry: int, rw: int, rh: int) -> None:
    dirt(cv, rx, ry, rw, rh, hexc("a7a39a"))
    for y in range(ry * T, (ry + rh) * T, 2):
        for x in range(rx * T, (rx + rw) * T, 2):
            if R.at(x, y, 51) < 0.2:
                cv.set(x, y, hexc("8b877e"))


def water(cv: Canvas, rx: int, ry: int, rw: int, rh: int, t: float = 0.0) -> None:
    x0, y0, x1, y1 = rx * T, ry * T, (rx + rw) * T, (ry + rh) * T
    rad = 10
    for y in range(y0 - 3, y1 + 3):
        for x in range(x0 - 3, x1 + 3):
            # rounded rectangle distance
            dx = max(x0 + rad - x, 0, x - (x1 - 1 - rad))
            dy = max(y0 + rad - y, 0, y - (y1 - 1 - rad))
            dist = math.hypot(dx, dy) - rad
            if dist > 3:
                continue
            if dist > 0:
                cv.set(x, y, hexc("d9c68f") if dist > 1.5 else hexc("bfa774"))     # sandy shore
                continue
            depth = min(1.0, -dist / 14)
            col = shade(WATER, 0.12 - depth * 0.16)
            if (y + int(noise(x, 0, 9, 5) * 4)) % 7 == 0 and R.at(x // 3, y, 61) < 0.45:
                col = shade(col, 0.15)
            if dist > -1.5:
                col = hexc("cfe8f2")                                                  # foam line
            cv.px[y * cv.w + x] = col


# ------------------------------------------------------------------ nature
def tree(cv: Canvas, cx: int, cy: int, r: int, tint: float = 0.0) -> None:
    """A round leafy tree; (cx, cy) = centre of the canopy. In a city: a street tree in a planter;
    in a vault: a glowing crystal pillar."""
    if THEME == "vault":
        h = r + 6
        cv.disc(cx + 1, cy + r + 4, r * 0.6, (0, 0, 0, 60))
        for i, col in enumerate((hexc("2a6a8a"), hexc("3fa8c8"), hexc("8ae8f8"))):
            w = max(1, 4 - i)
            cv.rect(cx - w, cy - h + i * 3, cx + w, cy + r + 3, col)
        cv.rect(cx - 6, cy + 2, cx - 3, cy + r + 3, hexc("3fa8c8"))
        cv.rect(cx + 3, cy + 5, cx + 5, cy + r + 3, hexc("2a6a8a"))
        cv.set(cx, cy - h + 1, hexc("ffffff"))
        return
    if THEME == "city":
        cv.rect(cx - 6, cy + r - 2, cx + 5, cy + r + 4, hexc("7a5a48"))
        cv.hline(cx - 6, cx + 5, cy + r - 2, hexc("9a7a68"))
        r = max(5, r - 3)
    base = shade(hexc("3f8a46"), tint)
    cv.rect(cx - 2, cy + r - 3, cx + 1, cy + r + 4, WOOD_D)
    cv.vline(cx - 2, cy + r - 3, cy + r + 4, shade(WOOD_D, -0.1))
    cv.disc(cx + 1, cy + r + 4, r * 0.75, (0, 0, 0, 50))           # shadow
    cv.disc(cx, cy + 1, r + 1, OUT)
    cv.disc(cx, cy, r, shade(base, -0.1))
    cv.disc(cx - r * 0.25, cy - r * 0.25, r * 0.75, base)
    cv.disc(cx - r * 0.4, cy - r * 0.45, r * 0.35, shade(base, 0.1))
    for i in range(5):
        a = R.at(cx, cy, i) * 6.28
        cv.disc(cx + math.cos(a) * r * 0.55, cy + math.sin(a) * r * 0.55, 1.4, shade(base, 0.14))


def bush(cv: Canvas, x: int, y: int, berries: bool = False) -> None:
    cv.disc(x, y + 1, 5.5, OUT)
    cv.disc(x, y, 5, hexc("3f8a46"))
    cv.disc(x - 1, y - 1, 3.2, hexc("55a253"))
    if berries:
        for dx, dy in ((-2, 1), (2, -1), (1, 2)):
            cv.set(x + dx, y + dy, hexc("e0464a"))


def rock(cv: Canvas, x: int, y: int) -> None:
    cv.disc(x, y + 1, 3.5, OUT)
    cv.disc(x, y, 3, hexc("9a968c"))
    cv.disc(x - 1, y - 1, 1.5, hexc("bdb8ac"))


def forest(cv: Canvas, w: int, h: int, border: int) -> None:
    edge = border * T
    cv.rect(0, 0, w - 1, edge + 4, hexc("2f6a38"))
    cv.rect(0, h - edge - 4, w - 1, h - 1, hexc("2f6a38"))
    cv.rect(0, 0, edge + 4, h - 1, hexc("2f6a38"))
    cv.rect(w - edge - 4, 0, w - 1, h - 1, hexc("2f6a38"))
    spots = []
    for x in range(-6, w + 12, 13):
        spots += [(x, 6), (x + 6, edge - 2), (x + 3, h - edge + 4), (x + 9, h - 6)]
    for y in range(10, h, 13):
        spots += [(6, y), (edge - 3, y + 6), (w - edge + 3, y + 3), (w - 6, y + 9)]
    spots.sort(key=lambda p: p[1])
    for x, y in spots:
        tree(cv, x + int(R.at(x, y, 3) * 6) - 3, y + int(R.at(x, y, 4) * 6) - 3, 9 + int(R.at(x, y, 5) * 4),
             (R.at(x, y, 6) - 0.5) * 0.08)


def wilds(cv: Canvas, tiles) -> None:
    """Untouched wild forest (land nobody has claimed yet): a dark floor under a dense canopy.
    City: blocks of rooftops nobody has moved into. Vault: solid bedrock."""
    tiles = set(map(tuple, tiles))
    if THEME in ("city", "vault"):
        for tx, ty in tiles:
            for y in range(ty * T, ty * T + T):
                for x in range(tx * T, tx * T + T):
                    if THEME == "city":
                        blk = ((x // 48) * 7 + (y // 40) * 3) % 4
                        roof = [hexc("6e5a52"), hexc("5e6168"), hexc("6e665a"), hexc("565e66")][blk]
                        col = hexc("2e2e34") if x % 48 < 3 or y % 40 < 3 else shade(roof, -0.1 if (y % 40) > 30 else 0)
                    else:
                        n = noise(x, y, 9, 8)
                        col = shade(hexc("2c2a30"), (n - 0.5) * 0.4)
                    cv.px[y * cv.w + x] = col
        return
    floor = hexc("2a5a32")
    for tx, ty in tiles:
        cv.rect(tx * T, ty * T, tx * T + T - 1, ty * T + T - 1, floor)
    canopy = sorted(((tx, ty) for tx, ty in tiles if (tx + ty * 3) % 2 == 0), key=lambda p: p[1])
    for tx, ty in canopy:
        tree(cv, tx * T + 8 + int(R.at(tx, ty, 41) * 8) - 4, ty * T + 4 + int(R.at(tx, ty, 42) * 6),
             10 + int(R.at(tx, ty, 43) * 4), (R.at(tx, ty, 44) - 0.5) * 0.1 - 0.15)


def wild_tile(n: int = 256, theme: str = "village") -> Canvas:
    """A seamless patch of the same wild forest, repeated beyond the edges of the map in the game."""
    global THEME
    THEME = theme
    if theme in ("city", "vault"):
        cv = Canvas(n * 2, n * 2)
        wilds(cv, [(x, y) for x in range(n * 2 // T) for y in range(n * 2 // T)])
        out = Canvas(n, n)
        for y in range(n):
            out.px[y * n:(y + 1) * n] = cv.px[y * cv.w:y * cv.w + n]
        THEME = "village"
        return out
    cv = Canvas(n, n, hexc("2a5a32"))
    pts = [(x, y) for y in range(-16, n + 16, 16) for x in range(-16, n + 16, 16) if (x // 16 + y // 16 * 3) % 2 == 0]
    for x, y in sorted(pts, key=lambda p: p[1]):
        px = x + 8 + int(R.at(x % n, y % n, 41) * 8) - 4
        py = y + 4 + int(R.at(x % n, y % n, 42) * 6)
        r = 10 + int(R.at(x % n, y % n, 43) * 4)
        for ox in (-n, 0, n):                       # draw wrapped copies so the tile joins seamlessly
            for oy in (-n, 0, n):
                if -20 < px + ox < n + 20 and -20 < py + oy < n + 20:
                    tree(cv, px + ox, py + oy, r, -0.15)
    return cv


# ------------------------------------------------------------------ buildings
ICONS = {"library": "book", "archive": "box", "townhall": "flag", "workshop": "hammer", "inspect": "lens",
         "cafe": "cup", "machine": "bolt"}


def building(cv: Canvas, b: dict) -> None:
    x0, y0, w, h = b["x"] * T, b["y"] * T, b["w"] * T, b["h"] * T
    style = b.get("style", "red")
    roof, wall = ramp(ROOF[style]), WALL[style]
    wall_h = 2 * T - 2
    wy0 = y0 + h - wall_h
    # shadow on the ground
    cv.rect(x0 + 3, y0 + h, x0 + w + 2, y0 + h + 3, (0, 0, 0, 55))
    # front wall: planks or stone
    for y in range(wy0, y0 + h):
        for x in range(x0, x0 + w):
            if style == "grey":
                cx, cy = (x - x0 + (4 if ((y - wy0) // 5) % 2 else 0)) % 9, (y - wy0) % 5
                col = shade(wall, -0.15) if cx == 0 or cy == 0 else shade(wall, (R.at(x // 9, y // 5, 71) - 0.5) * 0.06)
            else:
                col = shade(wall, -0.1) if (y - wy0) % 5 == 4 else wall
            cv.px[y * cv.w + x] = col
    cv.hline(x0, x0 + w - 1, y0 + h - 1, shade(wall, -0.25))
    # roof with shingles, overhanging the wall a little
    ry1 = wy0 + 2
    for y in range(y0 - 2, ry1):
        for x in range(x0 - 2, x0 + w + 2):
            row = (y - y0 + 2) // 4
            k = (x - x0 + (3 if row % 2 else 0)) % 6
            col = roof["b"]
            if (y - y0 + 2) % 4 == 3:
                col = roof["d"]
            elif k == 0:
                col = shade(roof["b"], -0.07)
            if y < y0 + 2:
                col = roof["l"]
            cv.set(x, y, col)
    cv.hline(x0 - 2, x0 + w + 1, ry1, roof["dd"])
    cv.hline(x0 - 2, x0 + w + 1, ry1 + 1, (0, 0, 0, 70))
    # chimney
    if b["id"] in ("cafe", "machine", "cottage1", "cottage3"):
        cx = x0 + w - 14
        cv.rect(cx, y0 - 7, cx + 6, y0 + 5, hexc("8a5a4a"))
        cv.rect(cx - 1, y0 - 8, cx + 7, y0 - 6, hexc("6a4038"))
    # door, windows, sign
    door_x = x0 + w // 2 - 5
    cv.rect(door_x - 1, wy0 + 6, door_x + 10, y0 + h - 1, WOOD_D)
    cv.rect(door_x, wy0 + 7, door_x + 9, y0 + h - 1, WOOD)
    cv.vline(door_x + 4, wy0 + 7, y0 + h - 1, WOOD_D)
    cv.set(door_x + 7, wy0 + 17, hexc("ffd24a"))
    for wx in (x0 + 6, x0 + w - 18):
        if abs(wx - door_x) < 14:
            continue
        cv.rect(wx - 1, wy0 + 6, wx + 12, wy0 + 18, WOOD_D)
        cv.rect(wx, wy0 + 7, wx + 11, wy0 + 17, hexc("8fc4e8"))
        cv.rect(wx, wy0 + 7, wx + 4, wy0 + 10, hexc("d6eefb"))
        cv.vline(wx + 6, wy0 + 7, wy0 + 17, WOOD_D)
        cv.hline(wx, wx + 11, wy0 + 12, WOOD_D)
        cv.rect(wx - 1, wy0 + 19, wx + 12, wy0 + 20, hexc("4f9a48"))              # window box plants
        for i in range(0, 13, 3):
            cv.set(wx + i, wy0 + 18, hexc("e05a7a") if i % 2 else hexc("ffd24a"))
    icon = ICONS.get(b["id"]) or b.get("icon")
    if icon:
        sx, sy = door_x - 3, wy0 - 1
        cv.rect(sx, sy, sx + 15, sy + 7, WOOD_D)
        cv.rect(sx + 1, sy + 1, sx + 14, sy + 6, hexc("f3e3b8"))
        sign_icon(cv, icon, sx + 5, sy + 2)


def sign_icon(cv: Canvas, icon: str, x: int, y: int) -> None:
    ink = hexc("5a3a2a")
    if icon == "book":
        cv.rect(x, y, x + 5, y + 3, hexc("4f78b8"))
        cv.vline(x + 2, y, y + 3, hexc("ffffff"))
    elif icon == "box":
        cv.rect(x, y, x + 5, y + 3, hexc("b98a58"))
        cv.hline(x, x + 5, y + 1, ink)
    elif icon == "flag":
        cv.vline(x + 1, y, y + 3, ink)
        cv.rect(x + 2, y, x + 5, y + 1, hexc("c45a44"))
    elif icon == "hammer":
        cv.rect(x, y, x + 4, y + 1, hexc("7d7f8a"))
        cv.vline(x + 2, y + 2, y + 3, WOOD)
    elif icon == "lens":
        cv.rect(x + 1, y, x + 3, y + 2, hexc("8fc4e8"))
        cv.set(x + 4, y + 3, ink)
    elif icon == "cup":
        cv.rect(x + 1, y + 1, x + 3, y + 3, hexc("ffffff"))
        cv.set(x + 4, y + 2, hexc("ffffff"))
        cv.set(x + 2, y, hexc("cfcfcf"))
    elif icon == "bolt":
        for i, (dx, dy) in enumerate(((3, 0), (2, 1), (1, 2), (2, 2), (3, 2), (2, 3))):
            cv.set(x + dx, y + dy, hexc("e8b830"))
    elif icon == "star":
        for dx, dy in ((2, 0), (1, 1), (2, 1), (3, 1), (0, 1), (4, 1), (1, 2), (3, 2), (2, 2), (1, 3), (3, 3)):
            cv.set(x + dx, y + dy, hexc("e8b830"))
    elif icon == "coin":
        cv.rect(x + 1, y, x + 4, y + 3, hexc("e8b830"))
        cv.vline(x + 2, y + 1, y + 2, hexc("a87a18"))


# ------------------------------------------------------------------ props
def bench(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 13, y + 3, WOOD)
    cv.hline(x, x + 13, y + 3, WOOD_D)
    cv.rect(x + 1, y + 4, x + 2, y + 6, WOOD_D)
    cv.rect(x + 11, y + 4, x + 12, y + 6, WOOD_D)


def table(cv: Canvas, x: int, y: int, cloth: Color | None = None) -> None:
    cv.disc(x + 7, y + 9, 6, (0, 0, 0, 45))
    cv.rect(x + 1, y + 2, x + 14, y + 9, OUT)
    cv.rect(x + 2, y + 2, x + 13, y + 8, cloth or WOOD)
    cv.hline(x + 2, x + 13, y + 8, shade(cloth or WOOD, -0.15))
    cv.rect(x + 3, y + 10, x + 4, y + 12, WOOD_D)
    cv.rect(x + 11, y + 10, x + 12, y + 12, WOOD_D)


def umbrella(cv: Canvas, x: int, y: int, c: Color) -> None:
    cv.vline(x, y, y + 14, hexc("eae3d2"))
    for i in range(6):
        cv.hline(x - 8 + i, x + 8 - i, y - 6 + i, c if i % 2 == 0 else shade(c, 0.12))
    cv.hline(x - 9, x + 9, y, OUT)


def crate(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 9, y + 8, WOOD_D)
    cv.rect(x + 1, y + 1, x + 8, y + 7, hexc("c08a50"))
    cv.hline(x + 1, x + 8, y + 4, WOOD_D)
    cv.vline(x + 4, y + 1, y + 7, WOOD_D)


def barrel(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 7, y + 9, WOOD_D)
    cv.rect(x + 1, y, x + 6, y + 9, hexc("a26a3a"))
    cv.hline(x, x + 7, y + 2, hexc("6a6a70"))
    cv.hline(x, x + 7, y + 7, hexc("6a6a70"))


def lamp(cv: Canvas, x: int, y: int) -> None:
    cv.vline(x, y, y + 16, hexc("3a3640"))
    cv.rect(x - 2, y - 4, x + 2, y, hexc("3a3640"))
    cv.rect(x - 1, y - 3, x + 1, y - 1, hexc("ffe27a"))
    cv.rect(x - 2, y + 16, x + 2, y + 17, hexc("3a3640"))


def notice_board(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 21, y + 13, WOOD_D)
    cv.rect(x + 1, y + 1, x + 20, y + 11, hexc("b98a58"))
    for i, c in enumerate((hexc("ffffff"), hexc("ffe9a0"), hexc("cfe4ff"), hexc("ffd0d8"))):
        px = x + 2 + i * 5
        cv.rect(px, y + 2 + (i % 2), px + 3, y + 7 + (i % 2), c)
        cv.set(px + 1, y + 2 + (i % 2), hexc("e04a4a"))
    cv.rect(x + 2, y + 14, x + 3, y + 19, WOOD_D)
    cv.rect(x + 18, y + 14, x + 19, y + 19, WOOD_D)


def well(cv: Canvas, x: int, y: int) -> None:
    cv.disc(x + 8, y + 12, 9, (0, 0, 0, 50))
    cv.disc(x + 8, y + 9, 8, OUT)
    cv.disc(x + 8, y + 9, 7, hexc("a09a8e"))
    cv.disc(x + 8, y + 9, 4.5, hexc("2a4a78"))
    cv.vline(x + 1, y - 4, y + 6, WOOD_D)
    cv.vline(x + 15, y - 4, y + 6, WOOD_D)
    cv.rect(x - 1, y - 7, x + 17, y - 4, ROOF["red"])


def flag(cv: Canvas, x: int, y: int) -> None:
    cv.vline(x, y, y + 24, hexc("dcdcdc"))
    cv.rect(x + 1, y, x + 10, y + 6, hexc("c45a44"))
    cv.rect(x + 1, y + 2, x + 10, y + 3, hexc("ffd24a"))


def workbench(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 25, y + 7, WOOD_D)
    cv.rect(x + 1, y + 1, x + 24, y + 6, hexc("b98a58"))
    cv.rect(x + 3, y + 2, x + 8, y + 3, hexc("7d7f8a"))
    cv.rect(x + 14, y + 2, x + 15, y + 5, hexc("e8b830"))
    cv.rect(x + 2, y + 8, x + 3, y + 11, WOOD_D)
    cv.rect(x + 22, y + 8, x + 23, y + 11, WOOD_D)


def shelf_cart(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 15, y + 12, WOOD_D)
    cv.rect(x + 1, y + 1, x + 14, y + 11, hexc("b98a58"))
    for row in (2, 7):
        for i in range(0, 13, 2):
            c = [hexc("c45a44"), hexc("4f78b8"), hexc("5fa65a"), hexc("e8c24a")][(i + row) % 4]
            cv.rect(x + 1 + i, y + row, x + 2 + i, y + row + 3, c)


def antenna(cv: Canvas, x: int, y: int) -> None:
    cv.vline(x, y, y + 20, hexc("7d7f8a"))
    for i in range(3):
        cv.hline(x - 4 + i, x + 4 - i, y + 3 + i * 4, hexc("9a9ca6"))
    cv.set(x, y - 1, hexc("ff4a3a"))


def solar(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y, x + 17, y + 9, hexc("2a3a5a"))
    for i in range(1, 17, 4):
        cv.vline(x + i, y + 1, y + 8, hexc("4a6a9a"))
    cv.hline(x, x + 17, y + 5, hexc("4a6a9a"))


def fence(cv: Canvas, x0: int, y0: int, x1: int, y1: int, gap: tuple[int, int] | None = None) -> None:
    """Fence along a rectangle's top and sides (pixels), with an optional gap (x range) in the bottom side."""
    def post(x, y):
        cv.rect(x - 1, y - 6, x + 1, y + 1, WOOD_D)
        cv.set(x, y - 6, WOOD)
    for x in range(x0, x1 + 1, 8):
        post(x, y0)
    cv.hline(x0, x1, y0 - 4, WOOD)
    for y in range(y0, y1 + 1, 8):
        post(x0, y)
        post(x1, y)
    cv.vline(x0, y0 - 4, y1 - 4, WOOD)
    cv.vline(x1, y0 - 4, y1 - 4, WOOD)
    for x in range(x0, x1 + 1, 8):
        if gap and gap[0] <= x <= gap[1]:
            continue
        post(x, y1)
    cv.hline(x0, (gap or (x1 + 1, 0))[0] - 2, y1 - 4, WOOD)
    if gap:
        cv.hline(gap[1] + 2, x1, y1 - 4, WOOD)


def soil(cv: Canvas, tx: int, ty: int) -> None:
    x, y = tx * T, ty * T
    cv.rect(x + 1, y + 2, x + 14, y + 14, hexc("6a4a30"))
    cv.rect(x + 2, y + 3, x + 13, y + 13, hexc("7e5a3a"))
    for yy in (5, 9, 12):
        cv.hline(x + 3, x + 12, y + yy, hexc("5a3c26"))


# ------------------------------------------------------------------ the whole map
def forbidden_tree(cv: Canvas, cx: int, cy: int) -> None:
    """The Forbidden Tree: dark twisted trunk, deep violet canopy, glowing golden fruit and a ring of stones."""
    for i in range(10):                                   # a ring of pale stones around it
        a = i * 6.283 / 10
        rock(cv, int(cx + math.cos(a) * 26), int(cy + 20 + math.sin(a) * 11))
    cv.disc(cx + 2, cy + 22, 16, (0, 0, 0, 60))           # shadow
    trunk, trunk_d = hexc("4a3040"), hexc("2c1b26")
    cv.rect(cx - 4, cy + 2, cx + 3, cy + 22, trunk)
    cv.vline(cx - 4, cy + 2, cy + 22, trunk_d)
    for dx, dy in ((-7, 20), (6, 21), (-9, 22), (9, 22)):  # roots
        cv.disc(cx + dx, cy + dy, 2, trunk_d)
    leaf, leaf_d, leaf_l = hexc("5b3a8a"), hexc("3a2460"), hexc("7d55b5")
    cv.disc(cx, cy - 6, 20, OUT)
    cv.disc(cx, cy - 7, 19, leaf_d)
    cv.disc(cx - 5, cy - 11, 14, leaf)
    cv.disc(cx + 7, cy - 9, 11, leaf)
    cv.disc(cx - 7, cy - 15, 6, leaf_l)
    for i in range(9):                                    # the fruit
        a = R.at(cx, cy, 40 + i) * 6.283
        r = 6 + R.at(cx, cy, 60 + i) * 11
        fx, fy = cx + math.cos(a) * r, cy - 7 + math.sin(a) * r * 0.8
        cv.disc(fx, fy, 2.6, hexc("8a2a10"))
        cv.disc(fx, fy, 2.0, hexc("ffb43a"))
        cv.set(int(fx) - 1, int(fy) - 1, hexc("fff2b0"))


def mine_entrance(cv: Canvas, x: int, y: int) -> None:
    """A rocky hillside with a timbered mine mouth and a cart."""
    rockc, rock_d, rock_l = hexc("8a8680"), hexc("5e5a56"), hexc("aaa69e")
    cv.disc(x + 24, y + 22, 30, OUT)
    cv.disc(x + 24, y + 22, 29, rock_d)
    cv.disc(x + 18, y + 16, 22, rockc)
    cv.disc(x + 12, y + 10, 9, rock_l)
    cv.rect(x + 14, y + 22, x + 34, y + 47, hexc("1a1418"))           # the dark mouth
    cv.rect(x + 12, y + 20, x + 15, y + 47, WOOD_D)                    # timbers
    cv.rect(x + 33, y + 20, x + 36, y + 47, WOOD_D)
    cv.rect(x + 11, y + 18, x + 37, y + 22, hexc("8a5a3a"))
    for i in range(4):                                                  # rails coming out
        cv.hline(x + 16, x + 32, y + 40 + i * 3, hexc("5a4a40"))
    cv.vline(x + 19, y + 38, y + 52, hexc("7d7f8a"))
    cv.vline(x + 29, y + 38, y + 52, hexc("7d7f8a"))
    cv.rect(x + 40, y + 40, x + 52, y + 48, hexc("6a6a72"))            # a cart with ore
    cv.disc(x + 43, y + 49, 2, OUT)
    cv.disc(x + 50, y + 49, 2, OUT)
    for dx in (42, 46, 50):
        cv.disc(x + dx, y + 39, 2, hexc("9a7ad0") if dx == 46 else rock_l)


def stake(cv: Canvas, x: int, y: int) -> None:
    cv.rect(x, y - 5, x + 1, y, WOOD_D)
    cv.set(x, y - 6, hexc("f3e3b8"))


def field_patch(cv: Canvas, tx: int, ty: int) -> None:
    """A tile of planted field: furrows of soil with green or golden rows."""
    x0, y0 = tx * T, ty * T
    gold = R.at(tx // 4, ty // 3, 41) < 0.45
    for y in range(y0, y0 + T):
        for x in range(x0, x0 + T):
            row = (y - y0) % 4
            if row < 2:
                col = hexc("8a6a44") if row == 0 else hexc("9a7a50")
            else:
                col = hexc("d9b84a") if gold else hexc("6fae4f")
                if R.at(x, y, 43) < 0.2:
                    col = shade(col, -0.12)
            cv.px[y * cv.w + x] = col


def ring_trees(cv: Canvas, v: dict) -> None:
    """The old village's tree line (east and south sides), leaving the gates open."""
    t = int(v.get("thickness", 2))
    gates = [g for g in v.get("gates", [])]

    def in_gate(tx, ty):
        return any(g["x"] - 1 <= tx < g["x"] + g["w"] + 1 and g["y"] - 1 <= ty < g["y"] + g["h"] + 1 for g in gates)
    spots = []
    x_edge = (v["x"] + v["w"] - t) * T
    for py in range(v["y"] * T + 6, (v["y"] + v["h"]) * T, 11):
        for k in range(2):
            px = x_edge + 6 + k * 14
            if not in_gate(px // T, py // T):
                spots.append((px, py))
    y_edge = (v["y"] + v["h"] - t) * T
    for px in range(v["x"] * T + 6, (v["x"] + v["w"]) * T, 11):
        for k in range(2):
            py = y_edge + 6 + k * 14
            if not in_gate(px // T, py // T):
                spots.append((px, py))
    for x, y in sorted(spots, key=lambda p: p[1]):
        tree(cv, x + int(R.at(x, y, 3) * 6) - 3, y + int(R.at(x, y, 4) * 4) - 2, 8 + int(R.at(x, y, 5) * 4),
             (R.at(x, y, 6) - 0.5) * 0.08)


def render(layout: dict) -> Canvas:
    global THEME
    THEME = layout.get("theme", "village")
    try:
        return _render(layout)
    finally:
        THEME = "village"


def _render(layout: dict) -> Canvas:
    W, H = layout["width"] * T, layout["height"] * T
    cv = Canvas(W, H)
    grass(cv, 0, 0, W, H)
    # the new lands: planted fields in the south, more flowers by the river
    keep = set()
    for group in ("roads", "water", "locations"):
        for r in layout.get(group, []):
            keep |= {(x, y) for x in range(r["x"] - 1, r["x"] + r["w"] + 1) for y in range(r["y"] - 1, r["y"] + r["h"] + 1)}
    for lot in layout.get("lots", []):
        keep |= {(x, y) for x in range(lot["x"] - 1, lot["x"] + lot["w"] + 1) for y in range(lot["y"] - 1, lot["y"] + lot["h"] + 4)}
    trees_xy = {tuple(t) for t in layout.get("_trees", [])}
    for reg in layout.get("regions", []):
        if reg.get("terrain") == "fields" and THEME == "village":
            for ty in range(reg["y"] + 1, reg["y"] + reg["h"] - 1):
                for tx in range(reg["x"] + 1, reg["x"] + reg["w"] - 1):
                    # fields come in blocks of 5x3 tiles, like real plots of farmland
                    if (tx, ty) not in keep and (tx, ty) not in trees_xy and R.at(tx // 5, ty // 3, 51) > 0.45:
                        field_patch(cv, tx, ty)
    locs = {l["id"]: l for l in layout["locations"]}
    # ground types
    for r in layout.get("roads", []):
        dirt(cv, r["x"], r["y"], r["w"], r["h"])
    sq = locs.get("comms")
    if sq:
        cobbles(cv, sq["x"], sq["y"], sq["w"], sq["h"])
    if "cafeteria" in locs:
        l = locs["cafeteria"]
        planks(cv, l["x"], l["y"], l["w"], l["h"])
    if "server" in locs:
        l = locs["server"]
        gravel(cv, l["x"], l["y"], l["w"], l["h"])
    # a little path from every door down to the nearest road or yard edge
    for b in layout.get("buildings", []):
        cx = b["x"] + b["w"] // 2 - 1
        y0 = b["y"] + b["h"]
        y1 = y0
        while y1 < layout["height"] - 3 and not any(r["x"] <= cx < r["x"] + r["w"] and r["y"] <= y1 < r["y"] + r["h"]
                                                     for r in layout.get("roads", []) + layout.get("water", [])) \
                and y1 - y0 < 5:
            y1 += 1
        dirt(cv, cx, y0, 2, max(1, y1 - y0), hexc("d8b67c"))
    if "garden" in locs:
        l = locs["garden"]
        dirt(cv, l["x"], l["y"], l["w"], l["h"], hexc("a9845a"))
        for x, y in layout["plots"].get("garden", []):
            soil(cv, x, y)
    for x, y in layout["plots"].get("orchard", []):
        cv.disc(x * T + 8, y * T + 12, 6, hexc("5f9a45"))
    for wtr in layout.get("water", []):
        water(cv, wtr["x"], wtr["y"], wtr["w"], wtr["h"])
    # dock into the pond
    if layout.get("water"):
        wtr = layout["water"][0]
        dx = (wtr["x"] + wtr["w"] // 2) * T - 8
        cv.rect(dx - 1, wtr["y"] * T - 4, dx + 16, wtr["y"] * T + 26, WOOD_D)
        planks(cv, (dx) // T, wtr["y"], 1, 1)
        cv.rect(dx, wtr["y"] * T - 3, dx + 15, wtr["y"] * T + 25, hexc("b98a58"))
        for yy in range(wtr["y"] * T - 3, wtr["y"] * T + 25, 4):
            cv.hline(dx, dx + 15, yy, WOOD_D)
    forest(cv, W, H, layout.get("border", 2))
    wilds(cv, layout.get("_wild", []))
    if layout.get("village"):
        ring_trees(cv, layout["village"])
    def theme_at(tx, ty):
        for reg in layout.get("regions", []):
            if reg["x"] <= tx < reg["x"] + reg["w"] and reg["y"] <= ty < reg["y"] + reg["h"]:
                return reg.get("theme") or reg.get("terrain")
        return None
    for tx, ty in sorted(trees_xy, key=lambda p: p[1]):
        th = theme_at(tx, ty)
        px, py = tx * T + 8 + int(R.at(tx, ty, 21) * 4) - 2, ty * T + 9
        if th == "hills" and R.at(tx, ty, 24) < 0.6:          # rocky hills: boulders instead of most trees
            cv.disc(px + 1, py + 7, 7, OUT)
            cv.disc(px, py + 6, 6.5, hexc("8a8680"))
            cv.disc(px - 2, py + 4, 3.5, hexc("aaa69e"))
            continue
        tree(cv, px, py, 8 + int(R.at(tx, ty, 22) * 3), (R.at(tx, ty, 23) - 0.5) * 0.1 - (0.12 if th == "woods" else 0))
        if th == "grove":                                     # fruit trees in blossom
            for i in range(5):
                a = R.at(tx, ty, 30 + i) * 6.28
                cv.disc(px + math.cos(a) * 5, py + math.sin(a) * 5, 1.5,
                        hexc("f5a3c0") if R.at(tx, ty, 29) < 0.5 else hexc("e8443a"))
    for l in layout["locations"]:                             # landmarks in new land: a signpost and a fire ring
        if l.get("kind") == "landmark":
            sx, sy = (l["x"] + 1) * T, l["y"] * T + 4
            cv.rect(sx + 6, sy, sx + 8, sy + 18, WOOD_D)
            cv.rect(sx, sy + 2, sx + 15, sy + 7, hexc("b98a58"))
            cv.hline(sx, sx + 15, sy + 7, WOOD_D)
            fx, fy = (l["x"] + l["w"] - 2) * T, (l["y"] + 1) * T + 8
            for i in range(8):
                a = i * 0.785
                cv.disc(fx + math.cos(a) * 6, fy + math.sin(a) * 4, 1.8, hexc("8a8680"))
            cv.disc(fx, fy - 1, 2.5, hexc("e8a040"))
    built = {b.get("lot") for b in layout.get("buildings", []) if b.get("lot")}
    for lot in layout.get("lots", []):          # free building lots: four little stakes
        if lot["id"] in built:
            continue
        for sx, sy in ((lot["x"], lot["y"] + 1), (lot["x"] + lot["w"] - 1, lot["y"] + 1),
                       (lot["x"], lot["y"] + lot["h"]), (lot["x"] + lot["w"] - 1, lot["y"] + lot["h"])):
            stake(cv, sx * T + 7, sy * T)
    mn = layout.get("mine")
    if mn:
        mine_entrance(cv, mn["x"] * T, mn["y"] * T)
    ft = layout.get("forbidden_tree")
    if ft:
        forbidden_tree(cv, ft["x"] * T + 8, ft["y"] * T + 2)
    # props per place (drawn before buildings so roofs overlap them)
    P = lambda lid: locs[lid]
    if "garden" in locs:
        l = P("garden")
        fence(cv, l["x"] * T + 4, l["y"] * T + 6, (l["x"] + l["w"]) * T - 5, (l["y"] + l["h"]) * T - 4,
              gap=(l["x"] * T + 20, l["x"] * T + 60))
        barrel(cv, (l["x"] + l["w"] - 1) * T + 2, (l["y"] + l["h"] - 2) * T)
    if "orchard" in locs:
        l = P("orchard")
        fence(cv, l["x"] * T + 2, l["y"] * T + 4, (l["x"] + l["w"]) * T - 3, (l["y"] + l["h"]) * T - 4,
              gap=(l["x"] * T + 2, l["x"] * T + 40))
    if sq:
        notice_board(cv, (sq["x"] + 1) * T, sq["y"] * T + 4)
        well(cv, (sq["x"] + sq["w"] - 3) * T + 4, (sq["y"] + 3) * T)
        lamp(cv, sq["x"] * T + 2, (sq["y"] + sq["h"] - 2) * T)
        lamp(cv, (sq["x"] + sq["w"]) * T - 3, (sq["y"] + sq["h"] - 2) * T)
        bench(cv, (sq["x"] + 1) * T, (sq["y"] + sq["h"] - 1) * T + 4)
    if "cafeteria" in locs:
        cols = [hexc("c45a44"), hexc("4f78b8"), hexc("e8c24a")]
        for i, (x, y) in enumerate(layout["plots"].get("cafeteria", [])):
            table(cv, x * T, y * T, hexc("f4efe4"))
            umbrella(cv, x * T + 8, y * T - 8, cols[i % 3])
    if "research" in locs:
        l = P("research")
        shelf_cart(cv, (l["x"] + 1) * T, (l["y"] + 1) * T)
        bench(cv, (l["x"] + l["w"] - 3) * T, (l["y"] + 2) * T)
        lamp(cv, (l["x"] + l["w"]) * T - 4, (l["y"]) * T + 4)
    if "archives" in locs:
        l = P("archives")
        crate(cv, (l["x"] + 1) * T, (l["y"] + 1) * T + 2)
        crate(cv, (l["x"] + 1) * T + 10, (l["y"] + 1) * T + 6)
        shelf_cart(cv, (l["x"] + l["w"] - 2) * T, (l["y"] + 1) * T)
    if "overseer" in locs:
        l = P("overseer")
        flag(cv, (l["x"] + 1) * T, l["y"] * T)
        bench(cv, (l["x"] + l["w"] - 3) * T, (l["y"] + 2) * T + 4)
        for i in range(2):
            bush(cv, (l["x"] + 2 + i * 5) * T, (l["y"] + l["h"] - 1) * T + 6, berries=True)
    if "engineering" in locs:
        l = P("engineering")
        workbench(cv, (l["x"] + 1) * T, (l["y"] + 1) * T)
        crate(cv, (l["x"] + l["w"] - 2) * T, (l["y"] + 1) * T)
        barrel(cv, (l["x"] + l["w"] - 1) * T, (l["y"] + 2) * T)
    if "inspection" in locs:
        l = P("inspection")
        table(cv, (l["x"] + 1) * T, l["y"] * T + 8, hexc("cfe4ff"))
        lamp(cv, (l["x"] + l["w"]) * T - 4, l["y"] * T + 4)
    if "server" in locs:
        l = P("server")
        antenna(cv, (l["x"] + l["w"] - 1) * T, (l["y"] - 1) * T)
        solar(cv, (l["x"]) * T + 2, (l["y"] + 1) * T)
    if "pond" in locs:
        l = P("pond")
        for i in range(3):
            rock(cv, (l["x"] + 1 + i * 4) * T, (l["y"] + 1) * T + 4)
        bench(cv, (l["x"] + l["w"] - 4) * T, l["y"] * T + 6)
    if "quarters" in locs:
        l = P("quarters")
        for i in range(0, l["w"], 7):
            bush(cv, (l["x"] + i) * T + 6, (l["y"] + l["h"]) * T - 2)
    for x, y in ((13, 25), (34, 13), (12, 13), (40, 13), (20, 21)):
        lamp(cv, x * T + 8, y * T - 6)
    for i in range(18 + (layout["width"] * layout["height"]) // 120):
        x, y = int(R.at(i, 1, 90) * (W - 80)) + 40, int(R.at(i, 2, 90) * (H - 80)) + 40
        tx, ty = x // T, y // T
        if _free_ground(layout, tx, ty):
            (rock if i % 3 == 0 else bush)(cv, x, y)
    # buildings last, sorted top to bottom so lower roofs overlap
    for b in sorted(layout.get("buildings", []), key=lambda b: b["y"]):
        building(cv, b)
    return cv


def _free_ground(layout: dict, tx: int, ty: int) -> bool:
    for group in ("buildings", "water", "roads", "locations"):
        for r in layout.get(group, []):
            if r["x"] - 1 <= tx < r["x"] + r["w"] + 1 and r["y"] - 1 <= ty < r["y"] + r["h"] + 1:
                return False
    b = layout.get("border", 2)
    return b + 1 <= tx < layout["width"] - b - 1 and b + 1 <= ty < layout["height"] - b - 1
