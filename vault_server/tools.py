"""Real-world tools for villagers, with the permission check done here in code (never by the AI).

A villager can use a tool only if (1) the owner has the tool switched on for the village, (2) their role
lists it, or the owner granted it to them, and (3) the call passes the tool's own safety rules. Every call is
logged (who, what, result) and shown in the Command Center.

Tools:
  web_search  - search the web (DuckDuckGo's plain HTML page). Returns titles, links and snippets.
  web_fetch   - read ONE public web page as plain text. Read-only: the Vault downloads the page itself,
                strips everything but the text, runs nothing, saves nothing but the text, never follows
                downloads. Private addresses (this PC, your home network) are refused. Max 1.5 MB.
                Optional allow-list: only these sites.
  workshop    - write a file into Village Files/Workshop/<villager>/ (their sandbox). Nowhere else.
  image_gen   - draw a picture with ComfyUI, if it's installed and running on this PC (127.0.0.1:8188).
Email is not here yet (the owner hasn't set up the village's email account)."""
from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .db import utcnow

MAX_BYTES = 1_500_000
TEXT_TYPES = ("text/html", "text/plain", "application/json", "application/xhtml+xml", "text/markdown")
UA = "Mozilla/5.0 (compatible; AIAgentRealms/1.0; read-only research)"
DEFAULTS = {"web": True, "workshop": True, "image_gen": True}
TOOL_GROUP = {"web_search": "web", "web_fetch": "web", "workshop": "workshop", "image_gen": "image_gen"}
ROLE_EXTRA = {"workshop": None}          # everyone may use their own workshop folder


class ToolError(Exception):
    pass


def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


class _NoPrivateRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = urllib.parse.urlparse(newurl).hostname or ""
        if not _public_host(host):
            raise ToolError("The page tried to send us to a private address. Refused.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def html_to_text(raw: str) -> tuple[str, str]:
    title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    raw = re.sub(r"<(script|style|noscript|svg|iframe|object|embed)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<br\s*/?>|</p>|</div>|</h\d>|</li>", "\n", raw, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return (html.unescape(title.group(1)).strip() if title else ""), text


class Tools:
    def __init__(self, vault):
        self.v = vault
        self.db = vault.db

    # ---- settings and permissions
    def settings(self) -> dict:
        s = self.db.get_kv("settings", "tools", None) or {}
        base = {**DEFAULTS, **(self.v.config.get("tools") or {})}
        return {**base, "allowlist": [], "grants": {}, **s}

    def update_settings(self, patch: dict) -> dict:
        s = self.settings()
        for k in ("web", "workshop", "image_gen"):
            if k in patch:
                s[k] = bool(patch[k])
        if "allowlist" in patch:
            s["allowlist"] = [str(x).strip().lower() for x in patch["allowlist"] if str(x).strip()][:100]
        if "grants" in patch and isinstance(patch["grants"], dict):
            s["grants"] = {str(k): [str(t) for t in v if t in TOOL_GROUP] for k, v in patch["grants"].items()}
        self.db.set_kv("settings", "tools", s)
        return s

    def allowed(self, char: dict, tool: str) -> bool:
        s = self.settings()
        group = TOOL_GROUP.get(tool)
        if not group or not s.get(group):
            return False
        if char.get("role") == "child":
            return False
        if tool == "workshop":
            return True
        return tool in (char.get("tools") or []) or tool in s["grants"].get(char["id"], []) or (
            tool == "image_gen" and char["id"] == (self.db.get_kv("settings", "vision_agent", None) or "milo"))

    def _check(self, char: dict, tool: str) -> None:
        if not self.allowed(char, tool):
            self._log(char, tool, {}, "refused: not allowed")
            raise ToolError(f"{char['name']} isn't allowed to use {tool}.")

    def _log(self, char: dict, tool: str, args: dict, result: str) -> None:
        log = self.db.get_kv("world_state", "tool_log", []) or []
        log.insert(0, {"at": utcnow(), "who": char.get("name", "?"), "cid": char.get("id"), "tool": tool,
                       "args": {k: str(v)[:200] for k, v in args.items()}, "result": result[:300]})
        self.db.set_kv("world_state", "tool_log", log[:300])
        self.v.bus.broadcast({"kind": "tools_changed"})

    def log(self, limit: int = 50) -> list[dict]:
        return (self.db.get_kv("world_state", "tool_log", []) or [])[:limit]

    # ---- web (read-only)
    def _site_ok(self, url: str) -> str:
        u = urllib.parse.urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ToolError("Only normal web addresses (http/https).")
        allow = self.settings()["allowlist"]
        host = u.hostname.lower()
        if allow and not any(host == a or host.endswith("." + a) for a in allow):
            raise ToolError(f"{host} isn't on the allowed sites list.")
        if not _public_host(host):
            raise ToolError("Private addresses (this PC, your home network) are off limits.")
        return host

    def _get(self, url: str, timeout: float = 15) -> tuple[str, str]:
        opener = urllib.request.build_opener(_NoPrivateRedirects)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,text/plain;q=0.9"})
        with opener.open(req, timeout=timeout) as r:
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and not ctype.startswith(TEXT_TYPES):
                raise ToolError(f"Not a web page ({ctype}): downloads are never allowed.")
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                data = data[:MAX_BYTES]
            charset = r.headers.get_content_charset() or "utf-8"
            return ctype, data.decode(charset, errors="replace")

    def web_fetch(self, char: dict, url: str, chars: int = 6000) -> dict:
        self._check(char, "web_fetch")
        try:
            self._site_ok(url)
            ctype, raw = self._get(url)
        except ToolError as e:
            self._log(char, "web_fetch", {"url": url}, f"refused: {e}")
            raise
        except Exception as e:  # noqa: BLE001
            self._log(char, "web_fetch", {"url": url}, f"failed: {e}")
            raise ToolError(f"Couldn't read the page: {e}") from e
        title, text = html_to_text(raw) if "html" in ctype or raw.lstrip().startswith("<") else ("", raw)
        self._log(char, "web_fetch", {"url": url}, f"read {len(text)} characters: {title}")
        return {"url": url, "title": title, "text": text[:chars]}

    def web_search(self, char: dict, query: str, n: int = 5) -> list[dict]:
        self._check(char, "web_search")
        query = " ".join(str(query).split())[:200]
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
        try:
            _, raw = self._get(url)
        except Exception as e:  # noqa: BLE001
            self._log(char, "web_search", {"query": query}, f"failed: {e}")
            raise ToolError(f"Search failed: {e}") from e
        out = []
        for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
                             r'class="result__snippet"[^>]*>(.*?)</a>', raw, re.S):
            href = html.unescape(m.group(1))
            q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            link = q.get("uddg", [href])[0]
            out.append({"title": html_to_text(m.group(2))[1], "url": link, "snippet": html_to_text(m.group(3))[1]})
            if len(out) >= n:
                break
        self._log(char, "web_search", {"query": query}, f"{len(out)} results")
        return out

    # ---- the workshop sandbox
    def workshop_dir(self, char: dict) -> Path:
        from .work.library import safe_name
        d = Path(self.v.library.root) / "Workshop" / safe_name(char["name"], 40)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def workshop_write(self, char: dict, name: str, text: str) -> str:
        self._check(char, "workshop")
        from .work.library import safe_name
        d = self.workshop_dir(char)
        stem = safe_name(Path(str(name)).stem or "note", 80)
        ext = Path(str(name)).suffix.lower()
        ext = ext if ext in (".md", ".txt", ".csv", ".json", ".html", ".py") else ".md"
        p = d / f"{stem}{ext}"
        n = 2
        while p.exists():
            p = d / f"{stem} ({n}){ext}"
            n += 1
        p.write_text(str(text)[:200_000], encoding="utf-8")
        rel = self.v.library.rel(p)
        self._log(char, "workshop", {"file": rel}, "written")
        return rel

    # ---- pictures with ComfyUI (only if the owner has it running)
    COMFY = "http://127.0.0.1:8188"

    def comfy_available(self) -> bool:
        try:
            with urllib.request.urlopen(self.COMFY + "/system_stats", timeout=2) as r:
                return r.status == 200
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def pick_checkpoint(ckpts: list) -> tuple:
        """Choose the picture model and its settings. Fast 'turbo'/'lightning' models come first: they need only
        a few steps, so a mid-range graphics card (like a GTX 1070) draws a picture in seconds instead of minutes.
        Returns (name, size, steps, cfg, sampler, scheduler)."""
        fast = [c for c in ckpts if any(w in c.lower() for w in ("turbo", "lightning", "lcm"))]
        if fast:
            return fast[0], 512, 4, 1.0, "euler_ancestral", "sgm_uniform"
        sd15 = [c for c in ckpts if "xl" not in c.lower()]
        if sd15:
            return sd15[0], 512, 20, 6.5, "euler", "normal"
        return ckpts[0], 768, 20, 6.5, "euler", "normal"

    def image_gen(self, char: dict, prompt: str) -> str:
        """Ask ComfyUI for one picture (a basic text-to-image graph, preferring a fast turbo model) and save it
        to the villager's workshop. Waits up to 3 minutes."""
        self._check(char, "image_gen")
        if not self.comfy_available():
            raise ToolError("ComfyUI isn't running on this PC.")
        with urllib.request.urlopen(self.COMFY + "/object_info/CheckpointLoaderSimple", timeout=10) as r:
            info = json.loads(r.read())
        ckpts = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        if not ckpts:
            raise ToolError("ComfyUI has no image model installed.")
        name, size, steps, cfg, sampler, sched = self.pick_checkpoint(ckpts)
        g = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": name}},
             "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt[:800], "clip": ["1", 1]}},
             "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry, text, watermark", "clip": ["1", 1]}},
             "4": {"class_type": "EmptyLatentImage", "inputs": {"width": size, "height": size, "batch_size": 1}},
             "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                                                        "latent_image": ["4", 0], "seed": int(time.time()), "steps": steps,
                                                        "cfg": cfg, "sampler_name": sampler, "scheduler": sched,
                                                        "denoise": 1.0}},
             "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
             "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "realms"}}}
        req = urllib.request.Request(self.COMFY + "/prompt", data=json.dumps({"prompt": g}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            pid = json.loads(r.read())["prompt_id"]
        for _ in range(90):
            time.sleep(2)
            with urllib.request.urlopen(f"{self.COMFY}/history/{pid}", timeout=10) as r:
                hist = json.loads(r.read())
            if pid in hist:
                imgs = [i for o in hist[pid]["outputs"].values() for i in o.get("images", [])]
                if not imgs:
                    break
                i = imgs[0]
                q = urllib.parse.urlencode({"filename": i["filename"], "subfolder": i.get("subfolder", ""),
                                            "type": i.get("type", "output")})
                with urllib.request.urlopen(f"{self.COMFY}/view?{q}", timeout=30) as r:
                    data = r.read()
                d = self.workshop_dir(char)
                p = d / f"picture {time.strftime('%Y-%m-%d %H%M')}.png"
                p.write_bytes(data)
                rel = self.v.library.rel(p)
                self._log(char, "image_gen", {"prompt": prompt}, f"saved {rel}")
                return rel
        self._log(char, "image_gen", {"prompt": prompt}, "failed: no picture came back")
        raise ToolError("ComfyUI didn't return a picture.")
