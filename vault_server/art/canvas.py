"""A tiny pixel canvas that writes PNG files with only the Python standard library.

The village art (characters, map, objects) is drawn by code at startup and cached, so the
Vault needs no image library and no downloaded art. All art is original and owned by the user.
"""
from __future__ import annotations

import colorsys
import struct
import zlib

Color = tuple[int, int, int, int]
CLEAR: Color = (0, 0, 0, 0)


def hexc(h: str, a: int = 255) -> Color:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a


def shade(c: Color, light: float = 0.0, sat: float = 0.0, hue: float = 0.0) -> Color:
    """Lighter (light > 0) or darker (light < 0) version of a colour, nudging hue for nicer pixel-art ramps."""
    h, l, s = colorsys.rgb_to_hls(c[0] / 255, c[1] / 255, c[2] / 255)
    l = min(1.0, max(0.0, l + light))
    s = min(1.0, max(0.0, s + sat))
    h = (h + hue) % 1.0
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return round(r * 255), round(g * 255), round(b * 255), c[3]


def ramp(c: Color) -> dict[str, Color]:
    """dark / base / light shades of one colour (shadows lean cool, highlights warm)."""
    return {"d": shade(c, -0.16, 0.05, -0.02), "b": c, "l": shade(c, 0.12, -0.02, 0.01), "dd": shade(c, -0.3, 0.0, -0.03)}


class Canvas:
    def __init__(self, w: int, h: int, fill: Color = CLEAR):
        self.w, self.h = w, h
        self.px = [fill] * (w * h)

    def get(self, x: int, y: int) -> Color:
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.px[y * self.w + x]
        return CLEAR

    def set(self, x: int, y: int, c: Color) -> None:
        if 0 <= x < self.w and 0 <= y < self.h and c[3]:
            if c[3] == 255:
                self.px[y * self.w + x] = c
            else:
                o = self.px[y * self.w + x]
                a = c[3] / 255
                self.px[y * self.w + x] = (round(c[0] * a + o[0] * (1 - a)), round(c[1] * a + o[1] * (1 - a)),
                                           round(c[2] * a + o[2] * (1 - a)), max(o[3], c[3]))

    def rect(self, x0: int, y0: int, x1: int, y1: int, c: Color) -> None:
        """Filled rectangle, inclusive corners."""
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.set(x, y, c)

    def hline(self, x0: int, x1: int, y: int, c: Color) -> None:
        self.rect(x0, y, x1, y, c)

    def vline(self, x: int, y0: int, y1: int, c: Color) -> None:
        self.rect(x, y0, x, y1, c)

    def disc(self, cx: float, cy: float, r: float, c: Color) -> None:
        for y in range(int(cy - r - 1), int(cy + r + 2)):
            for x in range(int(cx - r - 1), int(cx + r + 2)):
                if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= r * r:
                    self.set(x, y, c)

    def blit(self, other: "Canvas", ox: int, oy: int, flip: bool = False) -> None:
        for y in range(other.h):
            for x in range(other.w):
                c = other.px[y * other.w + (other.w - 1 - x if flip else x)]
                if c[3]:
                    self.set(ox + x, oy + y, c)

    def outline(self, c: Color, x0: int = 0, y0: int = 0, w: int | None = None, h: int | None = None) -> None:
        """Draw an outline around everything opaque inside the box (4-neighbour)."""
        w = w or self.w
        h = h or self.h
        add = []
        for y in range(y0, y0 + h):
            for x in range(x0, x0 + w):
                if self.get(x, y)[3]:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if x0 <= nx < x0 + w and y0 <= ny < y0 + h and self.get(nx, ny)[3] == 255:
                        add.append((x, y))
                        break
        for x, y in add:
            self.set(x, y, c)

    def png(self) -> bytes:
        raw = bytearray()
        for y in range(self.h):
            raw.append(0)
            for c in self.px[y * self.w:(y + 1) * self.w]:
                raw.extend(c)

        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


class Rand:
    """Deterministic per-position randomness (the same map every time)."""

    def __init__(self, seed: int):
        self.seed = seed

    def at(self, *k: int) -> float:
        h = self.seed
        for v in k:
            h = (h * 1103515245 + v * 2654435761 + 12345) & 0xFFFFFFFF
            h ^= h >> 13
        h = (h * 2246822519) & 0xFFFFFFFF
        h ^= h >> 16
        return (h & 0xFFFFFF) / 0x1000000
