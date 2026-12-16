"""A tiny stand-in for Ollama used by tests (and handy for demos without a GPU).

Speaks the same HTTP API endpoints the Vault uses and records how many chat
requests were running at the same time, so tests can prove the 2-job cap.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


LINES = ["I think we should start with what we already know and list the gaps.",
         "Good point. I can pull together the background while you sketch the outline.",
         "Let's keep it short and flag anything we can't verify.",
         "Agreed. I'll note the open questions for the Overseer."]


def fill(schema: dict, name: str = "value"):
    t = schema.get("type")
    if "enum" in schema:
        return schema["enum"][0]
    if t == "object":
        return {k: fill(v, k) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        n = max(1, schema.get("minItems", 2))
        return [fill(schema.get("items", {"type": "string"}), name) for _ in range(min(n, 2))]
    if t == "boolean":
        return False
    if t in ("integer", "number"):
        return schema.get("minimum", 3)
    return f"Sample {name}"


class FakeOllama:
    def __init__(self, delay: float = 0.2, models=("gemma4:e4b", "qwen2.5-coder:7b"), tools_ok: bool = True):
        self.delay = delay
        self.models = list(models)
        self.tools_ok = tools_ok
        self.active = 0
        self.peak = 0
        self.calls = 0
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/api/version":
                    return self._send(200, {"version": "0.0.0-fake"})
                if self.path == "/api/tags":
                    return self._send(200, {"models": [{"name": m, "size": 4_000_000_000,
                                                        "details": {"family": "fake", "parameter_size": "4B",
                                                                    "quantization_level": "Q4_K_M"}} for m in fake.models]})
                if self.path == "/api/ps":
                    return self._send(200, {"models": []})
                self._send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.path == "/api/show":
                    if body.get("model") not in fake.models or fake.show_fails:
                        return self._send(404, {"error": f"model '{body.get('model')}' not found"})
                    caps = ["completion"] + (["tools"] if fake.tools_ok else [])
                    return self._send(200, {"capabilities": caps, "details": {"family": "fake"}})
                if self.path == "/api/pull":
                    name = body.get("model", "")
                    if name.startswith("missing"):
                        return self._send(404, {"error": f"pull model manifest: file does not exist"})
                    lines = [{"status": "pulling manifest"}] + [
                        {"status": "downloading", "total": 1000, "completed": c} for c in (250, 500, 1000)] + [
                        {"status": "success"}]
                    data = "".join(json.dumps(x) + "\n" for x in lines).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    if name not in fake.models:
                        fake.models.append(name)
                    return None
                if self.path == "/api/generate":
                    return self._send(200, {"done": True})
                if self.path != "/api/chat":
                    return self._send(404, {"error": "not found"})
                if body.get("model") not in fake.models:
                    return self._send(404, {"error": f"model '{body.get('model')}' not found, try pulling it first"})
                if fake.fail_next > 0:
                    fake.fail_next -= 1
                    return self._send(500, {"error": "simulated model crash"})
                with fake._lock:
                    fake.prompts.append(" ".join(str(m.get("content", "")) for m in body.get("messages", [])))
                    fake.active += 1
                    fake.calls += 1
                    fake.peak = max(fake.peak, fake.active)
                try:
                    time.sleep(fake.delay)
                    if body.get("tools"):
                        if not fake.tools_ok:
                            return self._send(400, {"error": f"{body['model']} does not support tools"})
                        msg = {"role": "assistant", "content": "", "tool_calls": [{"function": {
                            "name": "assign_task", "arguments": {"worker_role": "researcher",
                                                                 "title": "Boiling point at altitude", "priority": "normal"}}}]}
                    elif body.get("format") and fake.overthinks and body.get("think") is not False:
                        # like Qwen 3.5 with thinking left on: the whole budget goes on thinking
                        msg = {"role": "assistant", "content": "", "thinking": "Let me think about this..."}
                    elif body.get("format"):
                        msg = {"role": "assistant", "content": json.dumps(fake.answer(body["format"]))}
                    else:
                        msg = {"role": "assistant", "content": "READY"}
                    self._send(200, {"model": body["model"], "message": msg, "done": True,
                                     "eval_count": 20, "eval_duration": 400_000_000})
                finally:
                    with fake._lock:
                        fake.active -= 1

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.turns = 0
        self.reviews = 0
        self.fail_next = 0        # make the next N chat calls fail with HTTP 500 (to test recovery)
        self.meta_next = 0        # make the next N deliverables only describe the work (to test the check)
        self.ideas = 0
        self.quest_reviews = 0
        self.forward_ideas = True
        self.ideas_agree = True
        self.ideas_vary = False
        self.prompts: list[str] = []
        self.owner_question: str | None = None
        self.overthinks = False
        self.show_fails = False                 # /api/show answers "not found" (a model still installing)                 # answers empty unless think=false is sent   # what idle talks ask the owner     # every chat prompt, to check what the residents were told
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def answer(self, schema: dict):
        props = schema.get("properties", {})
        if "message" in props and "end_conversation" in props:
            self.turns += 1
            return {"message": LINES[self.turns % len(LINES)], "end_conversation": self.turns % 3 == 0}
        if "understanding" in props:
            roles = props["tasks"]["items"]["properties"]["role"]["enum"]
            tasks = [{"key": "t1", "title": "Gather background", "role": roles[roles.index("researcher")] if
                      "researcher" in roles else roles[0], "description": "Collect what we know.",
                      "expected_output": "A short brief", "depends_on": [],
                      "collaborate_with": "archivist" if "archivist" in roles else "none"}]
            if "engineer" in roles:
                tasks.append({"key": "t2", "title": "Draft the plan", "role": "engineer", "description": "Use the brief.",
                              "expected_output": "A plan", "depends_on": ["t1"], "collaborate_with": "none"})
            return {"understanding": "The owner wants a short plan.", "tasks": tasks, "owner_note": "On it."}
        if "notes_for_owner" in props:                    # the Overseer reviewing an agreed idea
            self.quest_reviews += 1
            fwd = self.forward_ideas
            return {"verdict": "forward" if fwd else "turn_down", "score": 4 if fwd else 2,
                    "title": "Branded PC care guide packs" if fwd else "PC care guides",
                    "notes_for_owner": "Cheap to make and repair shops need it. Risk: shops may want it free.",
                    "feedback_to_team": "Good, concrete idea." if fwd else "Too vague: who pays, and how much?",
                    "plan_steps": ["Write three sample guides", "Make a logo-ready template", "Price a 5-pack"],
                    "owner_actions": ["Show the samples to two local shops", "Take payment"]}
        if "verdict" in props:
            self.reviews += 1
            first = self.reviews == 1
            return {"verdict": "revise" if first else "accept",
                    "feedback": "Add one concrete example." if first else "Good enough.", "score": 2 if first else 4}
        if "result" in props and "key_points" in props:     # a worker's deliverable
            if self.meta_next > 0:
                self.meta_next -= 1
                return {"result": "Final Guide Assembly & QC Complete. The synthesis has been executed and the guide is "
                                  "ready for owner review.", "key_points": [], "assumptions": [],
                        "needs_verification": [], "confidence": "high"}
            body = ("Weekly: install Windows updates and restart. Run a full antivirus scan. Empty the recycle bin and "
                    "temporary files. Monthly: check free disk space stays above 15 percent, review startup apps in "
                    "Task Manager and disable ones you do not need, and test that a backup can actually be restored. "
                    "Back up using 3-2-1: three copies, two kinds of storage, one kept away from home.")
            return {"result": body, "key_points": ["updates", "backups"], "assumptions": ["Windows 11"],
                    "needs_verification": ["exact disk threshold"], "confidence": "medium"}
        if "both_agree" in props:                        # outcome of an idle money brainstorm
            out = self._idea_outcome()
            out.update({"learned": "Ada researches markets; Milo builds small tools.",
                        "question_for_owner": self.owner_question or "", "question_why": "So we aim right."})
            return out
        return self._rest(schema, props)

    def _idea_outcome(self):
            self.ideas += 1
            if self.ideas_vary:
                return {"summary": "They agreed on a different idea.", "both_agree": self.ideas_agree,
                        "title": "Résumé polishing service",
                        "idea": "Rewrite job seekers' résumés and cover letters overnight for a flat fee, "
                                "delivered as clean documents ready to send.",
                        "why": "People pay for quick, careful résumé help.", "plan_steps": ["Make two examples"],
                        "owner_actions": ["Take payments"]}
            return {"summary": "Ada and Milo agreed to offer tidy one-page PC care guides to local repair shops.",
                    "both_agree": self.ideas_agree,
                    "title": f"Printable PC care guides #{self.ideas}" if self.ideas_vary else "Printable PC care guides",
                    "idea": "Write short, branded one-page PC care guides that local repair shops can hand to "
                            "customers, sold as a pack with the shop's logo.",
                    "why": "Shops want something to give customers and have no time to write it.",
                    "plan_steps": ["Write two sample guides", "Price a pack of five"],
                    "owner_actions": ["Owner to contact shops"]}

    def _rest(self, schema, props):
        if "category" in props and "summary" in props:      # the receptionist filing a file
            return {"category": "Marketing", "title": "Pricing notes for templates",
                    "summary": "Notes on how to price digital templates for freelancers.", "tags": ["pricing"]}
        if "search_words" in props:                         # planning a Library trip
            return {"looking_for": "how to price templates", "search_words": ["templates", "pricing"]}
        if "findings" in props:                             # back from the Library
            return {"findings": "The pricing notes say freelancers buy budget templates at $9-15.",
                    "ideas": [{"title": "Freelancer budget template pack",
                               "idea": "A pack of three budget spreadsheets for new freelancers, sold for $12 on "
                                       "a digital product store.",
                               "why": "The notes say freelancers pay $9-15 for these.", "source": "Pricing notes",
                               "doable_now": True, "first_deliverable": "One budget spreadsheet template"}],
                    "question_for_owner": "Do you already sell anything on a digital product store?"}
        if "decisions" in props:                            # the Overseer's daily brief
            import re
            ids = re.findall(r"\[(q[0-9a-f]{8})\]", self.prompts[-1] if self.prompts else "")
            return {"headline": "Templates for freelancers look like the quickest start.",
                    "conclusions": ["Digital templates came up twice today."],
                    "decisions": [{"id": qid, "verdict": "forward" if n == 0 else "turn_down", "score": 4 if n == 0 else 2,
                                   "title": "Freelancer template pack" if n == 0 else "", "notes_for_owner": "Cheap to start.",
                                   "feedback_to_team": "Too vague." if n else "Good.", "plan_steps": ["Make one template"],
                                   "owner_actions": ["Open a store"]} for n, qid in enumerate(ids)],
                    "tomorrow": "Look for more template ideas in the Library."}
        if "objective" in props and "tasks" in props:   # the setup probe
            return {"objective": "Potato storage report", "tasks": [
                {"title": "Research storage methods", "role": "researcher", "priority": "normal"},
                {"title": "Verify the report", "role": "inspector", "priority": "normal"}]}
        return fill(schema)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":  # python tests/fake_ollama.py  -> run a fake Ollama for demos
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 11435
    f = FakeOllama(delay=1.0)
    f.server.server_close()
    f.server = ThreadingHTTPServer(("127.0.0.1", port), f.server.RequestHandlerClass)
    print(f"Fake Ollama on http://127.0.0.1:{port}")
    f.server.serve_forever()
