"""Serves the village art: the map picture, the objects sheet and each resident's sprite sheet.

Drawn by code on first use and cached in data/art/, so later starts are instant. The cache key
includes the art version and the layout, so edits redraw automatically.
"""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

from . import characters, objects, village

ART_VERSION = "4"


class ArtService:
    def __init__(self, cache_dir: Path, layout_data: dict):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.layout = layout_data
        self._lock = threading.Lock()
        self._mem: dict[str, bytes] = {}

    def _cached(self, name: str, make) -> bytes:
        if name in self._mem:
            return self._mem[name]
        with self._lock:
            path = self.dir / name
            if path.exists():
                data = path.read_bytes()
            else:
                data = make()
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
            if len(self._mem) > 200:
                self._mem.clear()
            self._mem[name] = data
            return data

    def map_png(self) -> bytes:
        h = hashlib.sha1((ART_VERSION + json.dumps(self.layout, sort_keys=True)).encode()).hexdigest()[:12]
        return self._cached(f"map-{h}.png", lambda: village.render(self.layout).png())

    def wild_png(self) -> bytes:
        theme = self.layout.get("theme", "village")
        return self._cached(f"wild-{theme}-{ART_VERSION}.png", lambda: village.wild_tile(theme=theme).png())

    def objects(self) -> tuple[bytes, dict]:
        meta = None

        def make():
            nonlocal meta
            cv, meta = objects.render()
            return cv.png()
        png = self._cached(f"objects-{ART_VERSION}.png", make)
        if meta is None:
            meta = objects.render()[1]
        return png, meta

    def character_png(self, appearance: dict | None, cid: str = "") -> bytes:
        parts = characters.resolve(appearance, cid)
        return self._cached(f"char-{ART_VERSION}-{characters.key(parts)}.png", lambda: characters.sheet(parts).png())
