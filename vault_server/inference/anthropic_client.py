"""Claude (Anthropic API) client, standard library only.

Answers are forced into our JSON shape the reliable way: we give Claude one tool whose input schema
is the answer format and require it to call that tool. The key never leaves this PC except in the
request to api.anthropic.com.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

API_URL = "https://api.anthropic.com"
VERSION = "2023-06-01"


class AnthropicError(RuntimeError):
    """Claude couldn't answer. `kind` says why: auth, credit, rate, overloaded, bad_request, network, cap."""

    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind


class AnthropicClient:
    def __init__(self, api_key: str, base_url: str = API_URL, timeout: float = 120):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(
            self.base_url + "/v1/messages", data=json.dumps(body).encode(), method="POST",
            headers={"x-api-key": self.api_key, "anthropic-version": VERSION, "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")[:600]
            try:
                msg = json.loads(raw).get("error", {}).get("message", raw)
            except ValueError:
                msg = raw
            kind = {401: "auth", 403: "auth", 429: "rate", 529: "overloaded", 404: "bad_request"}.get(e.code, "error")
            if "credit balance" in msg.lower() or "billing" in msg.lower():
                kind = "credit"
            plain = {"auth": "The Claude API key was refused. Check it in AI accounts.",
                     "credit": "Your Anthropic account is out of credit (console.anthropic.com → Billing).",
                     "rate": "Claude is rate-limiting requests right now; try again shortly.",
                     "overloaded": "Claude is overloaded right now; try again shortly."}.get(kind)
            raise AnthropicError(f"{plain or 'Claude returned an error'} (HTTP {e.code}: {msg})", kind) from e
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            raise AnthropicError(f"Can't reach Claude ({getattr(e, 'reason', e)}). Is the internet connected?",
                                 "network") from e

    def chat_json(self, model: str, system: str, prompt: str, schema: dict, *, max_tokens: int = 1200,
                  temperature: float = 0.5) -> tuple[dict, dict]:
        """Returns (answer matching schema, usage {input_tokens, output_tokens, seconds})."""
        t0 = time.monotonic()
        body = {
            "model": model, "max_tokens": max_tokens, "temperature": temperature, "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "tools": [{"name": "answer", "description": "Give your answer in this exact format.",
                       "input_schema": schema}],
            "tool_choice": {"type": "tool", "name": "answer"},
        }
        res = self._post(body)
        for block in res.get("content", []):
            if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                usage = dict(res.get("usage") or {})
                usage["seconds"] = round(time.monotonic() - t0, 2)
                return block["input"], usage
        raise AnthropicError("Claude didn't answer in the expected format.", "bad_request")

    def test(self, model: str) -> dict:
        ans, usage = self.chat_json(model, "You are a helpful assistant.", "Reply with ok=true.",
                                    {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
                                    max_tokens=50, temperature=0)
        return {"ok": bool(ans.get("ok", True)), "usage": usage}
