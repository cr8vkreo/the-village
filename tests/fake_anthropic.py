"""A stand-in for the Claude API (/v1/messages with a forced tool), answering like FakeOllama does."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeAnthropic:
    def __init__(self, brain, key="sk-ant-test-0000000000000000000000000000"):
        self.brain = brain           # a FakeOllama: reuse its schema-aware answers
        self.key = key
        self.calls = []
        self.fail_with = None        # (http code, message) to simulate errors
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                fake.calls.append({"headers": dict(self.headers), "body": body})
                if self.headers.get("x-api-key") != fake.key:
                    return self._send(401, {"type": "error", "error": {"type": "authentication_error",
                                                                        "message": "invalid x-api-key"}})
                if fake.fail_with:
                    return self._send(fake.fail_with[0], {"type": "error", "error": {"message": fake.fail_with[1]}})
                tool = body["tools"][0]
                assert body["tool_choice"] == {"type": "tool", "name": tool["name"]}
                ans = fake.brain.answer(tool["input_schema"])
                self._send(200, {"content": [{"type": "tool_use", "name": tool["name"], "input": ans}],
                                 "usage": {"input_tokens": 120, "output_tokens": 40}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
