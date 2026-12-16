"""Cloud brains (Claude today). Keeps them safe and cheap:
  * the API key comes from the local secrets store, never from the game or the chat;
  * a daily request cap (owner-adjustable) stops runaway spending;
  * usage (requests and tokens) is counted per day so the owner can see it;
  * at most 2 cloud requests at a time.
Cloud requests don't use the PC's graphics card, so they don't take the local AI slots.
"""
from __future__ import annotations

import asyncio
import datetime as dt

from . import brains
from .anthropic_client import AnthropicClient, AnthropicError

DEFAULT_DAILY_CAP = 150


class CloudBrains:
    def __init__(self, vault):
        self.v = vault
        self._sem = asyncio.Semaphore(2)
        self.base_url = None             # tests point this at a stand-in server
        brains.set_connected("anthropic", bool(self.key("anthropic")))

    # ---------- settings ----------
    def key(self, provider: str) -> str | None:
        return self.v.secrets.get(provider)

    def settings(self) -> dict:
        return {"daily_cap": DEFAULT_DAILY_CAP, **self.v.db.get_kv("settings", "cloud", {})}

    def update(self, provider: str, *, api_key: str | None = None, remove_key: bool = False,
               daily_cap: int | None = None) -> dict:
        if provider != "anthropic":
            raise ValueError("Only Claude (anthropic) can be connected so far.")
        if remove_key:
            self.v.secrets.set(provider, None)
            self.v.bus.publish("settings", "Claude disconnected: API key removed from this PC.", importance=3)
        elif api_key is not None:
            key = api_key.strip()
            if not key.startswith("sk-ant-") or len(key) < 30:
                raise ValueError("That doesn't look like an Anthropic API key (they start with sk-ant-).")
            self.v.secrets.set(provider, key)
            self.v.bus.publish("settings", f"Claude API key saved on this PC ({self.v.secrets.mask(key)}).", importance=3)
        if daily_cap is not None:
            if not 1 <= int(daily_cap) <= 5000:
                raise ValueError("Daily cap must be between 1 and 5000 requests.")
            s = self.settings()
            s["daily_cap"] = int(daily_cap)
            self.v.db.set_kv("settings", "cloud", s)
        brains.set_connected(provider, bool(self.key(provider)))
        return self.status()

    def status(self) -> dict:
        key = self.key("anthropic")
        return {"anthropic": {"connected": bool(key), "key": self.v.secrets.mask(key),
                              "key_source": self.v.secrets.source("anthropic"),
                              "models": brains.CLOUD_MODELS["anthropic"]},
                "daily_cap": self.settings()["daily_cap"], "usage_today": self.usage_today(),
                "usage_total": self.v.db.get_kv("settings", "cloud_usage_total", {"requests": 0, "input_tokens": 0,
                                                                         "output_tokens": 0})}

    # ---------- usage ----------
    def _today(self) -> str:
        return dt.date.today().isoformat()

    def usage_today(self) -> dict:
        u = self.v.db.get_kv("settings", "cloud_usage_day", {})
        if u.get("day") != self._today():
            u = {"day": self._today(), "requests": 0, "input_tokens": 0, "output_tokens": 0, "failed": 0}
        return u

    def _count(self, usage: dict | None, failed: bool = False) -> None:
        u = self.usage_today()
        t = self.v.db.get_kv("settings", "cloud_usage_total", {"requests": 0, "input_tokens": 0, "output_tokens": 0})
        if failed:
            u["failed"] = u.get("failed", 0) + 1
        else:
            for d in (u, t):
                d["requests"] = d.get("requests", 0) + 1
                d["input_tokens"] = d.get("input_tokens", 0) + int((usage or {}).get("input_tokens", 0))
                d["output_tokens"] = d.get("output_tokens", 0) + int((usage or {}).get("output_tokens", 0))
        self.v.db.set_kv("settings", "cloud_usage_day", u)
        self.v.db.set_kv("settings", "cloud_usage_total", t)

    # ---------- asking ----------
    def client(self, provider: str) -> AnthropicClient:
        key = self.key(provider)
        if not key:
            raise AnthropicError("Claude isn't connected: add an API key in AI accounts.", "auth")
        return AnthropicClient(key, **({"base_url": self.base_url} if self.base_url else {}))

    async def ask_json(self, provider: str, model: str, system: str, prompt: str, schema: dict, *,
                       max_tokens: int = 1200, temperature: float = 0.5) -> dict:
        if provider != "anthropic":
            raise AnthropicError(f"{brains.LABELS.get(provider, provider)} isn't built yet.", "bad_request")
        used = self.usage_today()["requests"]
        cap = self.settings()["daily_cap"]
        if used >= cap:
            raise AnthropicError(f"Today's Claude limit is reached ({used}/{cap} requests). Raise it in AI accounts "
                                 "or wait until tomorrow.", "cap")
        client = self.client(provider)
        async with self._sem:
            try:
                ans, usage = await asyncio.to_thread(client.chat_json, model, system, prompt, schema,
                                                     max_tokens=max_tokens, temperature=temperature)
            except AnthropicError:
                self._count(None, failed=True)
                raise
        self._count(usage)
        return ans

    async def test(self, model: str) -> dict:
        client = self.client("anthropic")
        res = await asyncio.to_thread(client.test, model)
        self._count(res["usage"])
        return res
