"""Village people, drawn by code: 16x24 pixel characters with 4-direction walking animation.

An appearance is a small dictionary of choices (all strings, so it fits the character profile):
  skin, hair, hair_color, beard, glasses, hat, hat_color, outfit, outfit_color, pants_color, shoes_color
Unknown or missing values fall back to the character's preset. Older Vault-era values are ignored.

Sprite sheet layout: 4 columns (idle, step, idle, step) x 4 rows (down, left, right, up), 16x24 each.
"""
from __future__ import annotations

import hashlib
import json

from .canvas import CLEAR, Canvas, Color, hexc, ramp, shade

FW, FH = 16, 24
DIRS = ["down", "left", "right", "up"]
OUTLINE = hexc("2b2030")

SKIN = {"porcelain": "ffe0cf", "light": "f6c9a8", "tan": "e0a77c", "brown": "b9754c", "dark": "8a5232",
        "deep": "5e3420", "green": "8fbf6a"}
HAIR_COLOR = {"black": "2e2a33", "brown": "6b4429", "chestnut": "8e4a2a", "ginger": "d06a2c", "blonde": "e7c45e",
              "white": "e8e4dc", "grey": "9b9a9e", "blue": "4a77c9", "pink": "e58bb7", "green": "5fa05a"}
CLOTH = {"red": "c94a4a", "orange": "e08a3a", "yellow": "e8c24a", "green": "5fa65a", "teal": "3f9c9a",
         "blue": "4a74c9", "navy": "34407a", "purple": "8a5ab8", "pink": "e08ab0", "brown": "8a5a3a",
         "white": "eee8dc", "grey": "8d8f98", "black": "3a3640"}
HAIR = ["short", "long", "bob", "bun", "spiky", "ponytail", "curly", "buzz", "bald"]
BEARD = ["none", "stubble", "full", "moustache"]
GLASSES = ["none", "round", "square", "sunglasses"]
HAT = ["none", "cap", "beanie", "straw", "headband", "flower", "chef"]
OUTFIT = ["tshirt", "longsleeve", "overalls", "dress", "apron", "jacket", "coat", "vest"]

PARTS = {
    "skin": list(SKIN), "hair": HAIR, "hair_color": list(HAIR_COLOR), "beard": BEARD, "glasses": GLASSES,
    "hat": HAT, "hat_color": list(CLOTH), "outfit": OUTFIT, "outfit_color": list(CLOTH),
    "pants_color": list(CLOTH), "shoes_color": list(CLOTH),
}
LABELS = {"skin": "Skin", "hair": "Hair", "hair_color": "Hair colour", "beard": "Beard", "glasses": "Glasses",
          "hat": "Hat", "hat_color": "Hat colour", "outfit": "Outfit", "outfit_color": "Outfit colour",
          "pants_color": "Trousers", "shoes_color": "Shoes"}

PRESETS = {
    "overseer": dict(skin="light", hair="short", hair_color="grey", beard="full", glasses="square", hat="none",
                     hat_color="navy", outfit="coat", outfit_color="navy", pants_color="black", shoes_color="brown"),
    "june": dict(skin="brown", hair="bun", hair_color="black", beard="none", glasses="none", hat="none",
                 hat_color="teal", outfit="vest", outfit_color="teal", pants_color="navy", shoes_color="brown"),
    "ada": dict(skin="porcelain", hair="long", hair_color="ginger", beard="none", glasses="round", hat="none",
                hat_color="green", outfit="jacket", outfit_color="green", pants_color="brown", shoes_color="brown"),
    "milo": dict(skin="tan", hair="curly", hair_color="brown", beard="moustache", glasses="square", hat="none",
                 hat_color="purple", outfit="longsleeve", outfit_color="purple", pants_color="grey", shoes_color="black"),
    "rosa": dict(skin="tan", hair="ponytail", hair_color="black", beard="none", glasses="none", hat="headband",
                 hat_color="red", outfit="overalls", outfit_color="orange", pants_color="blue", shoes_color="black"),
    "theo": dict(skin="dark", hair="buzz", hair_color="black", beard="stubble", glasses="none", hat="cap",
                 hat_color="yellow", outfit="tshirt", outfit_color="yellow", pants_color="navy", shoes_color="white"),
    "farmer": dict(skin="light", hair="short", hair_color="blonde", beard="none", glasses="none", hat="straw",
                   hat_color="yellow", outfit="overalls", outfit_color="white", pants_color="blue", shoes_color="brown"),
    "chef": dict(skin="brown", hair="short", hair_color="black", beard="stubble", glasses="none", hat="chef",
                 hat_color="white", outfit="apron", outfit_color="white", pants_color="black", shoes_color="black"),
    "scholar": dict(skin="porcelain", hair="bob", hair_color="chestnut", beard="none", glasses="round", hat="none",
                    hat_color="navy", outfit="coat", outfit_color="brown", pants_color="brown", shoes_color="brown"),
    "gardener": dict(skin="tan", hair="long", hair_color="blonde", beard="none", glasses="none", hat="flower",
                     hat_color="pink", outfit="dress", outfit_color="green", pants_color="white", shoes_color="brown"),
    "tinkerer": dict(skin="deep", hair="spiky", hair_color="blue", beard="none", glasses="sunglasses", hat="none",
                     hat_color="black", outfit="vest", outfit_color="grey", pants_color="black", shoes_color="red"),
    "elder": dict(skin="light", hair="bald", hair_color="white", beard="full", glasses="round", hat="none",
                  hat_color="brown", outfit="longsleeve", outfit_color="red", pants_color="brown", shoes_color="brown"),
}
PRESET_LABELS = {"overseer": "Overseer", "june": "Supervisor", "ada": "Researcher", "milo": "Archivist",
                 "rosa": "Engineer", "theo": "Inspector", "farmer": "Farmer", "chef": "Cook", "scholar": "Scholar",
                 "gardener": "Gardener", "tinkerer": "Tinkerer", "elder": "Elder"}


def resolve(appearance: dict | None, cid: str = "") -> dict:
    """Full set of choices: explicit valid values win over the preset."""
    appearance = appearance or {}
    preset = str(appearance.get("preset", ""))
    if preset not in PRESETS:
        preset = cid if cid in PRESETS else list(PRESETS)[6 + int(hashlib.md5(cid.encode()).hexdigest(), 16) % 6]
    out = dict(PRESETS[preset], preset=preset)
    for k, opts in PARTS.items():
        v = str(appearance.get(k, ""))
        if v in opts:
            out[k] = v
    return out


def options() -> dict:
    return {"parts": PARTS, "labels": LABELS, "presets": PRESETS, "preset_labels": PRESET_LABELS,
            "frame": [FW, FH], "dirs": DIRS, "frames": 4}


def key(parts: dict) -> str:
    return hashlib.sha1(json.dumps({k: parts.get(k) for k in PARTS}, sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ drawing one frame
def draw_frame(p: dict, d: str, f: int) -> Canvas:
    """d in down/right/up (left = mirrored right), f in 0..3 (0,2 idle; 1,3 steps)."""
    c = Canvas(FW, FH)
    skin = ramp(hexc(SKIN[p["skin"]]))
    hair = ramp(hexc(HAIR_COLOR[p["hair_color"]]))
    cloth = ramp(hexc(CLOTH[p["outfit_color"]]))
    pants = ramp(hexc(CLOTH[p["pants_color"]]))
    shoes = ramp(shade(hexc(CLOTH[p["shoes_color"]]), -0.08))
    hatc = ramp(hexc(CLOTH[p["hat_color"]]))
    step = f in (1, 3)
    lead = 1 if f == 1 else -1          # which leg/arm goes forward
    by = 1 if step else 0                # body bob
    side = d == "right"
    outfit = p["outfit"]

    # ---- legs & shoes
    if not side:
        for i, lx in enumerate((5, 8)):
            lift = 1 if step and ((i == 0) == (lead == 1)) else 0
            c.rect(lx, 18 + by, lx + 2, 21 - lift, pants["b"])
            c.vline(lx + 2, 18 + by, 21 - lift, pants["d"])
            c.rect(lx, 22 - lift, lx + 2, 23 - lift, shoes["b"])
            c.hline(lx, lx + 2, 23 - lift, shoes["d"])
    else:
        back, front = (5, 8) if not step else ((4, 9) if lead == 1 else (6, 7))
        for lx, col in ((back, pants["d"]), (front, pants["b"])):
            c.rect(lx, 18 + by, lx + 2, 21, col)
            c.rect(lx, 22, lx + 3, 23, shoes["b"] if col == pants["b"] else shoes["d"])

    # ---- torso
    top = 12 + by
    if not side:
        c.rect(5, top, 10, top, cloth["b"])
        c.rect(4, top + 1, 11, 18 + by, cloth["b"])
        c.vline(11, top + 1, 18 + by, cloth["d"])
        c.hline(4, 11, 18 + by, cloth["d"])
    else:
        c.rect(5, top, 10, 18 + by, cloth["b"])
        c.vline(5, top, 18 + by, cloth["d"])
    if outfit == "dress":
        for i, y in enumerate(range(17 + by, 21 + by)):
            c.hline(4 - i // 2, 11 + i // 2, y, cloth["b"] if y < 20 + by else cloth["d"])
    if outfit == "coat":
        for y in range(18 + by, 21 + by):
            c.hline(4 if not side else 5, 11 if not side else 10, y, cloth["d"] if y == 20 + by else cloth["b"])
    if outfit == "overalls" and d != "up":
        c.rect(5, top + 3, 10, 18 + by, pants["b"])
        if not side:
            c.vline(5, top, top + 2, pants["d"])
            c.vline(10, top, top + 2, pants["d"])
            c.set(7, top + 4, pants["l"])
            c.set(8, top + 4, pants["l"])
    if outfit == "apron" and d != "up":
        c.rect(5 if not side else 8, top + 2, 10, 20 + by, hexc("f4f0e8"))
        c.hline(5 if not side else 8, 10, top + 2, hexc("d9d2c4"))
    if outfit in ("jacket", "vest") and d == "down":
        inner = hexc("f1ece2") if outfit == "jacket" else shade(cloth["b"], 0.25)
        c.rect(7, top + 1, 8, 18 + by, inner)
    if outfit == "vest" and d == "down":
        c.set(6, top + 3, cloth["l"])
        c.set(9, top + 3, cloth["l"])

    # ---- arms
    sleeve_rows = {"tshirt": 2, "apron": 2, "overalls": 2, "dress": 1, "vest": 0}.get(outfit, 4)
    if outfit == "vest":
        sleeve_col = shade(cloth["b"], 0.25)
        sleeve_rows = 2
    else:
        sleeve_col = cloth["b"]
    if not side:
        for ax, swing in ((3, -lead), (12, lead)):
            dy = (1 if swing > 0 else 0) if step else 0
            for i, y in enumerate(range(top + 1 + dy, top + 6 + dy)):
                col = sleeve_col if i < sleeve_rows else skin["b"]
                c.set(ax, y, col if ax == 3 else shade(col, -0.08))
    else:
        hx = {0: 7, 2: 7, 1: 9, 3: 5}[f]
        for i, y in enumerate(range(top + 1, top + 6)):
            x = 7 + (hx - 7) * i // 4
            c.set(x, y, sleeve_col if i < sleeve_rows else skin["b"])
            c.set(x + 1, y, shade(sleeve_col if i < sleeve_rows else skin["b"], -0.1))

    # ---- head
    hy = by
    rows = {2: (5, 10), 3: (4, 11), 10: (4, 11), 11: (5, 10)}
    for y in range(2, 12):
        x0, x1 = rows.get(y, (3, 12))
        c.hline(x0, x1, y + hy, skin["b"])
        c.set(x1, y + hy, skin["d"])
    if d == "down":
        for ex in (5, 10):
            c.vline(ex, 7 + hy, 8 + hy, hexc("2b2030"))
            c.set(ex, 7 + hy, hexc("4a3a50"))
        c.set(4, 9 + hy, shade(hexc("ff8a8a"), 0.05, 0, 0))
        c.set(11, 9 + hy, shade(hexc("ff8a8a"), 0.05, 0, 0))
        c.hline(7, 8, 10 + hy, skin["dd"])
    elif side:
        c.vline(10, 7 + hy, 8 + hy, hexc("2b2030"))
        c.set(11, 9 + hy, hexc("ff9a90"))
        c.set(13, 8 + hy, skin["b"])
        c.hline(9, 10, 10 + hy, skin["dd"])

    # ---- beard
    b = p["beard"]
    if b != "none" and d != "up":
        if b == "stubble":
            for x in range(5 if not side else 8, 11 if not side else 12, 2):
                c.set(x, 10 + hy, hair["d"])
                c.set(x + 1, 11 + hy, hair["d"])
        elif b == "full":
            if not side:
                c.rect(4, 9 + hy, 11, 11 + hy, hair["b"])
                c.rect(5, 12 + hy, 10, 12 + hy, hair["d"])
                c.hline(7, 8, 10 + hy, skin["dd"])
            else:
                c.rect(7, 9 + hy, 12, 11 + hy, hair["b"])
        elif b == "moustache":
            c.hline(6 if not side else 10, 9 if not side else 12, 9 + hy, hair["b"])

    # ---- hair
    _hair(c, p["hair"], d, hy, hair)

    # ---- glasses
    g = p["glasses"]
    if g != "none" and d != "up":
        frame = hexc("4a3a50") if g == "square" else (hexc("8a6a3a") if g == "round" else hexc("2b2030"))
        lens = hexc("1c1c28") if g == "sunglasses" else None
        if not side:
            for gx in (4, 9):
                c.rect(gx, 7 + hy, gx + 2, 8 + hy, lens or CLEAR) if lens else None
                c.hline(gx, gx + 2, 6 + hy, frame)
                c.vline(gx, 7 + hy, 7 + hy, frame)
                c.vline(gx + 2, 7 + hy, 7 + hy, frame)
            c.hline(7, 8, 7 + hy, frame)
        else:
            c.rect(9, 7 + hy, 11, 8 + hy, lens or CLEAR) if lens else None
            c.hline(8, 12, 6 + hy, frame)
            c.vline(11, 7 + hy, 8 + hy, frame)

    # ---- hat
    _hat(c, p["hat"], d, hy, hatc)

    c.outline(OUTLINE)
    return c


def _hair(c: Canvas, style: str, d: str, hy: int, h: dict) -> None:
    if style == "bald":
        return
    side = d == "right"
    up = d == "up"
    hb, hd, hl = h["b"], h["d"], h["l"]

    def cap(bottom: int):
        c.hline(5, 10, 1 + hy, hb)
        c.hline(4, 11, 2 + hy, hb)
        for y in range(3, bottom + 1):
            c.hline(3, 12, y + hy, hb)
        c.hline(5, 8, 2 + hy, hl)
        c.hline(4, 6, 3 + hy, hl)

    if style == "buzz":
        c.hline(4, 11, 2 + hy, hd)
        c.hline(3, 12, 3 + hy, hd)
        if up:
            c.rect(3, 4 + hy, 12, 8 + hy, hd)
        elif side:
            c.rect(3, 4 + hy, 6, 7 + hy, hd)
        return
    if up:
        cap(9 if style not in ("long", "ponytail") else 9)
        c.hline(4, 11, 10 + hy, hd)
        if style == "long":
            c.rect(3, 10 + hy, 12, 14 + hy, hb)
            c.hline(3, 12, 14 + hy, hd)
        if style == "ponytail":
            c.rect(7, 10 + hy, 8, 14 + hy, hb)
        if style == "bun":
            c.disc(8, 1.5 + hy, 2.2, hb)
        return
    if side:
        cap(5)
        c.rect(3, 6 + hy, 6, 9 + hy, hb)
        c.vline(3, 6 + hy, 9 + hy, hd)
        if style in ("long",):
            c.rect(3, 9 + hy, 6, 14 + hy, hb)
            c.vline(3, 9 + hy, 14 + hy, hd)
        if style == "bob":
            c.rect(3, 9 + hy, 7, 10 + hy, hb)
        if style == "ponytail":
            c.rect(1, 5 + hy, 3, 11 + hy, hb)
            c.vline(1, 6 + hy, 11 + hy, hd)
        if style == "bun":
            c.disc(5, 2 + hy, 2.2, hb)
        if style == "spiky":
            for x in (4, 7, 10):
                c.set(x, 0 + hy, hb)
                c.set(x + 1, 1 + hy, hb)
        if style == "curly":
            for x in range(3, 12, 2):
                c.set(x, 6 + hy, hb)
            c.set(12, 4 + hy, hb)
        return
    # facing the viewer
    cap(4)
    for x in range(3, 13):                      # fringe
        if x % 3 != 1:
            c.set(x, 5 + hy, hb)
    c.vline(3, 5 + hy, 8 + hy, hb)
    c.vline(12, 5 + hy, 8 + hy, hd)
    if style == "long":
        c.rect(2, 6 + hy, 3, 15 + hy, hb)
        c.rect(12, 6 + hy, 13, 15 + hy, hd)
    elif style == "bob":
        c.rect(2, 6 + hy, 3, 10 + hy, hb)
        c.rect(12, 6 + hy, 13, 10 + hy, hd)
    elif style == "bun":
        c.disc(8, 0.8 + hy, 2.2, hb)
        c.set(7, 0 + hy, hl)
    elif style == "ponytail":
        c.rect(13, 5 + hy, 14, 10 + hy, hd)
    elif style == "spiky":
        for x in (4, 7, 10):
            c.set(x, 0 + hy, hb)
            c.set(x + 1, 0 + hy, hb)
            c.set(x, 1 + hy, hb)
    elif style == "curly":
        for x in (2, 13):
            for y in range(5, 10, 2):
                c.set(x, y + hy, hb)
        c.hline(4, 11, 1 + hy, hb)


def _hat(c: Canvas, style: str, d: str, hy: int, h: dict) -> None:
    if style == "none":
        return
    side = d == "right"
    up = d == "up"
    hb, hd, hl = h["b"], h["d"], h["l"]
    if style == "cap":
        c.hline(5, 10, 0 + hy, hb)
        c.rect(3, 1 + hy, 12, 3 + hy, hb)
        c.hline(4, 7, 1 + hy, hl)
        if d == "down":
            c.hline(3, 12, 4 + hy, hd)
        elif side:
            c.hline(9, 14, 4 + hy, hd)
    elif style == "beanie":
        c.hline(5, 10, 0 + hy, hb)
        c.rect(3, 1 + hy, 12, 3 + hy, hb)
        c.hline(3, 12, 4 + hy, hd)
        c.set(8, -1 + hy + 1, hl)
    elif style == "straw":
        c.rect(5, 0 + hy, 10, 2 + hy, hb)
        c.hline(5, 10, 2 + hy, hd)
        c.hline(1, 14, 3 + hy, hb)
        c.hline(2, 13, 4 + hy, hd)
        c.hline(6, 9, 0 + hy, hl)
    elif style == "headband":
        if not up:
            c.hline(3, 12, 4 + hy, hb)
            c.set(4, 4 + hy, hl)
        else:
            c.hline(3, 12, 6 + hy, hb)
    elif style == "flower":
        fx, fy = (11, 3) if not side else (6, 2)
        c.set(fx, fy + hy, hl)
        c.set(fx - 1, fy + hy, hb)
        c.set(fx + 1, fy + hy, hb)
        c.set(fx, fy - 1 + hy, hb)
        c.set(fx, fy + 1 + hy, hb)
        c.set(fx, fy + hy, hexc("ffe46a"))
    elif style == "chef":
        white, grey = hexc("faf7f0"), hexc("d8d2c6")
        c.rect(4, -0 + hy, 11, 3 + hy, white)
        c.disc(6, 0.5 + hy, 2, white)
        c.disc(10, 0.5 + hy, 2, white)
        c.hline(3, 12, 4 + hy, grey)


# ------------------------------------------------------------------ the sheet
def sheet(parts: dict) -> Canvas:
    out = Canvas(FW * 4, FH * 4)
    for f in range(4):
        down = draw_frame(parts, "down", f)
        right = draw_frame(parts, "right", f)
        up = draw_frame(parts, "up", f)
        out.blit(down, f * FW, 0)
        out.blit(right, f * FW, FH, flip=True)    # left = mirrored right
        out.blit(right, f * FW, FH * 2)
        out.blit(up, f * FW, FH * 3)
    return out
