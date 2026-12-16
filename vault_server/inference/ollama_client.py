"""Minimal Ollama HTTP client (standard library only, no extra packages).

Works the same whether Ollama runs on this machine, in Docker, or on the
Windows PC across the network: only base_url changes.
"""
from __future__ import annotations

import asyncio
import json
import time
import urllib.error
import urllib.request


class OllamaUnavailable(RuntimeError):
    """Ollama could not be reached (not running, wrong address, PC asleep...)."""


class OllamaError(RuntimeError):
    """Ollama answered, but with an error (missing model, bad request...)."""


class OllamaClient:
    def __init__(self, base_url: str, timeout: float = 180, keep_alive: str = "5m"):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.keep_alive = keep_alive
        self.cpu_models: set[str] = set()     # models the owner wants on the processor, not the graphics card

    def _request(self, method: str, path: str, body: dict | None = None, timeout: float | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            try:
                detail = json.loads(detail).get("error", detail)
            except ValueError:
                pass
            raise OllamaError(f"Ollama returned HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise OllamaUnavailable(f"Cannot reach Ollama at {self.base_url} ({reason})") from e
        return json.loads(raw) if raw else {}

    # ---- sync calls (run in a worker thread by the async wrappers) ----
    def version_sync(self) -> str:
        return self._request("GET", "/api/version", timeout=5).get("version", "?")

    def tags_sync(self) -> list[dict]:
        return self._request("GET", "/api/tags", timeout=10).get("models", [])

    def ps_sync(self) -> list[dict]:
        return self._request("GET", "/api/ps", timeout=5).get("models", [])

    def show_sync(self, model: str) -> dict:
        return self._request("POST", "/api/show", {"model": model}, timeout=20)

    def chat_sync(self, model: str, messages: list[dict], *, format: dict | str | None = None,
                  tools: list[dict] | None = None, options: dict | None = None,
                  keep_alive: str | None = None, think: bool | None = None) -> dict:
        body: dict = {"model": model, "messages": messages, "stream": False,
                      "keep_alive": keep_alive or self.keep_alive}
        if format is not None:
            body["format"] = format
        if tools:
            body["tools"] = tools
        if model in self.cpu_models:
            # the owner chose to run this model on the processor: keeps the graphics card free for the
            # other residents' model, so Ollama doesn't swap models in and out of graphics memory
            options = {**(options or {}), "num_gpu": 0}
        if options:
            body["options"] = options
        if think is not None:
            body["think"] = think
        t0 = time.monotonic()
        result = self._request("POST", "/api/chat", body)
        result["_latency_s"] = round(time.monotonic() - t0, 2)
        return result

    def pull_sync(self, model: str, on_progress=None) -> None:
        """Download a model, reporting progress lines ({status, total, completed}). Blocks until done."""
        req = urllib.request.Request(self.base_url + "/api/pull",
                                     data=json.dumps({"model": model, "stream": True}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        try:
            # After the last byte arrives, Ollama checks the whole file before saying "success" and sends
            # nothing meanwhile. On a slow drive that takes minutes, and hanging up cancels the download.
            with urllib.request.urlopen(req, timeout=1800) as resp:
                for raw in resp:
                    if not raw.strip():
                        continue
                    line = json.loads(raw)
                    if line.get("error"):
                        raise OllamaError(line["error"])
                    if on_progress:
                        on_progress(line)
        except urllib.error.HTTPError as e:
            raise OllamaError(f"Ollama returned HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from e
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            raise OllamaUnavailable(f"Cannot reach Ollama at {self.base_url} ({getattr(e, 'reason', e)})") from e

    def unload_sync(self, model: str) -> None:
        """Ask Ollama to free a model from memory right away."""
        self._request("POST", "/api/generate", {"model": model, "keep_alive": 0}, timeout=30)

    # ---- async wrappers ----
    async def version(self) -> str:
        return await asyncio.to_thread(self.version_sync)

    async def tags(self) -> list[dict]:
        return await asyncio.to_thread(self.tags_sync)

    async def ps(self) -> list[dict]:
        return await asyncio.to_thread(self.ps_sync)

    async def show(self, model: str) -> dict:
        return await asyncio.to_thread(self.show_sync, model)

    async def chat(self, model: str, messages: list[dict], **kw) -> dict:
        return await asyncio.to_thread(lambda: self.chat_sync(model, messages, **kw))

    async def unload(self, model: str) -> None:
        await asyncio.to_thread(self.unload_sync, model)
