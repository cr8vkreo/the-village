"""Replay a recorded Vault session so the game can be tested without the real backend.

    python tools/replay_server.py [port] [session.json]

Serves /api/state, /api/stream (live replay, looping), /api/system and /api/control/*.
It is a test tool only: nothing here thinks, and no AI is involved.
"""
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

    def do_GET(self):
        if self.path == "/api/state":
            st = dict(STATE)
            st["paused"] = PAUSED["v"]
            return self._json(st)
        if self.path in ROUTES:
            return self._json(ROUTES[self.path])
        if self.path == "/api/system":
            return self._json(SYSTEM)
        if self.path.startswith("/api/missions") or self.path.startswith("/api/conversations"):
            return self._json([] if "?" in self.path or self.path.endswith("s") else {"error": "not recorded"},
                              200 if "?" in self.path or self.path.endswith("s") else 404)
        if self.path.startswith("/api/control/"):
            return self._json({"simulation_paused": PAUSED["v"]})
        if self.path == "/api/stream":
            return self._stream()
        self._json({"replay": True})

    def do_POST(self):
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
