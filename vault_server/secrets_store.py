"""Local secrets (API keys). Stored in config/secrets.json on this PC only; never sent to the game or
shown in full anywhere (the API only ever returns a masked version). An environment variable wins if set.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}


class Secrets:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def get(self, provider: str) -> str | None:
        env = os.environ.get(ENV.get(provider, ""), "").strip()
        return env or (self._load().get(provider) or None)

    def set(self, provider: str, key: str | None) -> None:
        data = self._load()
        if key:
            data[provider] = key.strip()
        else:
            data.pop(provider, None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def source(self, provider: str) -> str | None:
        if os.environ.get(ENV.get(provider, ""), "").strip():
            return "environment variable"
        return "this PC (config/secrets.json)" if self._load().get(provider) else None

    @staticmethod
    def mask(key: str | None) -> str | None:
        if not key:
            return None
        return key[:7] + "…" + key[-4:] if len(key) > 14 else "…" + key[-2:]
