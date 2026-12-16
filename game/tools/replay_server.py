"""Replay a recorded Vault session so the game can be tested without the real backend.

    python tools/replay_server.py [port] [session.json]

Serves /api/state, /api/stream (live replay, looping), /api/system and /api/control/*.
It is a test tool only: nothing here thinks, and no AI is involved.
"""
import base64
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8420
SESSION = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).with_name("sample_session.json")
DATA = json.loads(SESSION.read_text())
STATE = DATA["state"]
MSGS = DATA["messages"]
ROUTES = DATA.get("routes", {})      # recorded GET answers (missions, conversations) at the end of the session
BINARY = {k: base64.b64decode(v) for k, v in DATA.get("binary", {}).items()}       # recorded pictures
PREVIEWS = {k: base64.b64decode(v) for k, v in DATA.get("previews", {}).items()}
PAUSED = {"v": False}
SYSTEM = {
    "ollama": {"reachable": True, "base_url": "http://localhost:11434", "version": "replay"},
    "inference": {"active": [], "queued": 0, "max_concurrent": 2, "paused": False},
    "gpu": {"gpus": [{"name": "Replay GPU", "mem_used_mb": 4200, "mem_total_mb": 8192}]},
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _png(self, data: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        clean = self.path.split("?v=")[0]
        if clean in BINARY:
            return self._png(BINARY[clean])
        if self.path == "/api/state":
            st = dict(STATE)
            st["paused"] = PAUSED["v"]
            return self._json(st)
        if self.path in ROUTES:
            return self._json(ROUTES[self.path])
        if self.path == "/api/system":
            return self._json(SYSTEM)
        if self.path.startswith("/api/conversations?"):
            return self._json([])
        if self.path.startswith(("/api/memories", "/api/quests")):
            return self._json({"items": [], "counts": {}} if "memories" in self.path else [])
        if self.path.startswith("/api/missions") or self.path.startswith("/api/conversations"):
            return self._json([] if "?" in self.path or self.path.endswith("s") else {"error": "not recorded"},
                              200 if "?" in self.path or self.path.endswith("s") else 404)
        if self.path.startswith("/api/control/"):
            return self._json({"simulation_paused": PAUSED["v"]})
        if self.path == "/api/stream":
            return self._stream()
        self._json({"replay": True})

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_PATCH(self):
        cid = self.path.rsplit("/", 1)[-1]
        data = self._body()
        for c in STATE["characters"]:
            if c["id"] == cid:
                if "appearance" in data:
                    c["appearance"] = {**c.get("appearance", {}), **data.pop("appearance")}
                c.update(data)
                return self._json(c)
        self._json({"error": "no such resident"}, 404)

    def do_POST(self):
        if self.path == "/api/art/preview.png":
            data = self._body()
            preset = str((data.get("appearance") or {}).get("preset", ""))
            return self._png(PREVIEWS.get(preset) or next(iter(PREVIEWS.values())))
        if self.path.startswith("/api/quests/"):
            self._body()
            return self._json({"status": "approved"})
        if self.path.endswith("/test"):
            data = self._body()
            time.sleep(1.0)
            return self._json({"line": "Hey! Replay mode here, so this is a canned line, not a real model.",
                               "provider": "ollama", "model": data.get("model") or "gemma4:e4b", "seconds": 1.0})
        if self.path == "/api/world/chop":
            self._body()
            return self._json({"ok": True, "wood": 3})
        if self.path == "/api/models/pull":
            data = self._body()
            return self._json({"name": data.get("name"), "state": "downloading", "percent": 0})
        n = int(self.headers.get("Content-Length", 0))
        if n:
            self.rfile.read(n)
        action = self.path.rsplit("/", 1)[-1]
        print("CONTROL", action, flush=True)
        if action == "pause" or action == "emergency-stop":
            PAUSED["v"] = True
        elif action == "resume":
            PAUSED["v"] = False
        self._json({"simulation_paused": PAUSED["v"], "inference_paused": PAUSED["v"]})

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def send(obj):
            payload = f"data: {json.dumps(obj)}\n\n".encode()
            self.wfile.write(f"{len(payload):X}\r\n".encode() + payload + b"\r\n")
            self.wfile.flush()

        try:
            while True:
                start = time.time()
                for m in MSGS:
                    while time.time() - start < m["_t"]:
                        time.sleep(0.02)
                    msg = {k: v for k, v in m.items() if k != "_t"}
                    if msg.get("kind") in ("tick", "hello"):
                        msg["paused"] = PAUSED["v"]
                    send(msg)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    print(f"Replay server on http://127.0.0.1:{PORT} ({len(MSGS)} messages, looping)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
