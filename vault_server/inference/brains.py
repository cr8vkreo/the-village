"""Brains: which AI thinks for which character.

A "brain" is a provider plus a model, for example Local (Ollama) + gemma4:e4b.
Every character can have its own brain; a character without one uses the
Vault default (the Overseer default for the Overseer, the worker default for
everyone else).

Local (Ollama) is always available. Claude (Anthropic) becomes "connected" once the owner saves an
API key in AI accounts. ChatGPT (OpenAI) is listed but not built yet. A provider that isn't connected
is refused: nothing pretends to work before it does.
"""
from __future__ import annotations

import threading
import time

from .ollama_client import OllamaError

PROVIDERS = [
    {"id": "ollama", "label": "Local (Ollama)", "connected": True, "kind": "local",
     "note": "Runs on this PC. Private, free, works offline."},
    {"id": "anthropic", "label": "Claude (Anthropic)", "connected": False, "kind": "cloud",
     "note": "Needs an API key from console.anthropic.com (AI accounts). Billed by Anthropic per use."},
    {"id": "openai", "label": "ChatGPT (OpenAI)", "connected": False, "kind": "cloud",
     "note": "Not built yet."},
]
CLOUD_MODELS = {
    "anthropic": [
        {"name": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "quality": 5,
         "good_for": "Recommended Overseer: excellent judgment and writing at a moderate price."},
        {"name": "claude-opus-5-5", "label": "Claude Opus 5.5", "quality": 5,
         "good_for": "The most capable, for the hardest calls. Costs more per request."},
        {"name": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "quality": 4,
         "good_for": "Fast and cheapest. Fine for quick reviews."},
    ],
}
PROVIDER_IDS = {p["id"] for p in PROVIDERS}
CONNECTED = {p["id"] for p in PROVIDERS if p["connected"]}   # updated live by set_connected()
LABELS = {p["id"]: p["label"] for p in PROVIDERS}

# Recommended local models. Sizes are the download sizes listed on ollama.com
# (checked December 2026). "quality" is a rough 1-5 guide for planning and writing.
CATALOG = [
    {"name": "qwen3.5:9b", "label": "Qwen 3.5 9B", "size_gb": 6.6, "quality": 5,
     "good_for": "Strongest pick for the Overseer on an 8 GB card. Next to small residents' models, run it "
                 "on the processor (Residents → Brain) so the two don't keep swapping."},
    {"name": "gemma4:e4b", "label": "Gemma 4 E4B", "size_gb": 6.6, "quality": 4,
     "good_for": "Best all-rounder for an 8 GB card. Good planning, writing and JSON."},
    {"name": "gemma4:12b-it-qat", "label": "Gemma 4 12B (QAT)", "size_gb": 7.2, "quality": 5,
     "good_for": "Smartest that can squeeze onto an 8 GB card. Slower; can't share the card with another model."},
    {"name": "qwen3:8b", "label": "Qwen 3 8B", "size_gb": 5.2, "quality": 4,
     "good_for": "Strong reasoning and structured answers. Leaves a little room on the card."},
    {"name": "gemma4:e2b", "label": "Gemma 4 E2B", "size_gb": 4.6, "quality": 3,
     "good_for": "Lighter Gemma for chatty background residents."},
    {"name": "qwen3.5:4b", "label": "Qwen 3.5 4B", "size_gb": 3.3, "quality": 4,
     "good_for": "Best pick for a computer without a graphics card (runs on the processor): smart for its size."},
    {"name": "qwen3.5:2b", "label": "Qwen 3.5 2B", "size_gb": 2.7, "quality": 3,
     "good_for": "Small and quick: good for residents who mostly talk and brainstorm, with a stronger "
                 "Overseer checking their ideas. Weaker at long reports."},
    {"name": "qwen3.5:0.8b", "label": "Qwen 3.5 0.8B", "size_gb": 1.2, "quality": 2,
     "good_for": "Tiny and very fast. Chatty but shallow: only for lots of residents on a small card."},
    {"name": "qwen3:4b", "label": "Qwen 3 4B", "size_gb": 2.5, "quality": 3,
     "good_for": "Small and fast. Fine for casual chats, weaker at long reports."},
    {"name": "qwen3:14b", "label": "Qwen 3 14B", "size_gb": 9.3, "quality": 5,
     "good_for": "Very capable, but bigger than an 8 GB card: part of it runs on the CPU, slowly."},
    {"name": "qwen2.5-coder:7b", "label": "Qwen 2.5 Coder 7B", "size_gb": 4.7, "quality": 3,
     "good_for": "Code-focused. Good for the Engineer; poor at using tools."},
]
CATALOG_NAMES = {m["name"] for m in CATALOG}
OVERHEAD_GB = 1.2   # working memory a model needs on the card beyond its file size


def set_connected(provider: str, on: bool) -> None:
    """Called when the owner saves or removes a key. Everything reads CONNECTED, so this takes effect at once."""
    for p in PROVIDERS:
        if p["id"] == provider:
            p["connected"] = bool(on)
    if on:
        CONNECTED.add(provider)
    else:
        CONNECTED.discard(provider)
    CONNECTED.add("ollama")


def providers() -> list[dict]:
    return [dict(p) for p in PROVIDERS]


def fit(size_gb: float | None, vram_gb: float | None) -> dict:
    """How well a model of this size fits the graphics card."""
    if size_gb is None or not vram_gb:
        return {"fit": "unknown", "fit_label": "Unknown fit"}
    if size_gb + OVERHEAD_GB <= vram_gb:
        return {"fit": "good", "fit_label": "Fits your GPU"}
    if size_gb <= vram_gb:
        return {"fit": "tight", "fit_label": "Tight fit: uses the whole GPU"}
    return {"fit": "too_big", "fit_label": "Too big: runs partly on CPU (slow)"}


def fit_cpu(size_gb: float | None, ram_gb: float | None) -> dict:
    """No graphics card: the model runs on the processor and lives in ordinary memory (RAM)."""
    if size_gb is None or not ram_gb:
        return {"fit": "unknown", "fit_label": "Unknown fit"}
    if size_gb + OVERHEAD_GB <= ram_gb * 0.35:
        return {"fit": "good", "fit_label": "Runs on the processor (slow but fine)"}
    if size_gb + OVERHEAD_GB <= ram_gb * 0.6:
        return {"fit": "tight", "fit_label": "Big for the processor: very slow"}
    return {"fit": "too_big", "fit_label": "Too big for this computer's memory"}


def same_model(a: str, b: str) -> bool:
    """Ollama treats 'name' and 'name:latest' as the same model."""
    norm = lambda s: s if ":" in s else s + ":latest"
    return norm(a.strip()) == norm(b.strip())


class ProviderNotConnected(OllamaError):
    """A character was given a cloud brain that is not connected yet."""


def resolve(char: dict, defaults: dict) -> tuple[str, str]:
    """The (provider, model) a character thinks with."""
    provider = (char.get("provider") or "ollama").strip()
    model = (char.get("model") or "").strip()
    if not model:
        provider = "ollama"
        model = defaults["overseer"] if char.get("is_overseer") else defaults["worker"]
    return provider, model


class Downloads:
    """Model downloads the owner asked for, with live progress. One at a time per model."""

    def __init__(self, client_getter, on_change):
        self._client = client_getter
        self._on_change = on_change        # called with (name, status_dict) from the download thread
        self.status: dict[str, dict] = {}
        self._lock = threading.Lock()

    def start(self, name: str) -> dict:
        with self._lock:
            cur = self.status.get(name)
            if cur and cur["state"] == "downloading":
                return cur
            st = {"name": name, "state": "downloading", "completed": 0, "total": 0, "percent": 0,
                  "message": "starting", "started": time.time(), "error": None}
            self.status[name] = st
        threading.Thread(target=self._run, args=(name,), daemon=True, name=f"pull-{name}").start()
        return st

    def _run(self, name: str) -> None:
        st = self.status[name]
        last_note = 0.0

        def progress(line: dict) -> None:
            nonlocal last_note
            st["message"] = line.get("status", st["message"])
            if line.get("total"):
                st["total"], st["completed"] = line["total"], line.get("completed", 0)
                st["percent"] = round(100 * st["completed"] / st["total"], 1)
            if time.time() - last_note > 2:
                last_note = time.time()
                self._on_change(name, dict(st))

        try:
            self._client().pull_sync(name, progress)
            st.update(state="done", percent=100, message="installed")
        except Exception as e:      # noqa: BLE001 - shown to the owner as-is
            st.update(state="failed", error=str(e), message="failed")
        self._on_change(name, dict(st))
