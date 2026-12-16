"""Missions, tasks and conversations.

Flow for one owner order (a "mission"):
  (The Supervisor, if the Vault has one, does the planning and task reviews; otherwise the Overseer does.)
  1. The Overseer plans it into 2-4 tasks for the right specialists (structured JSON, validated here).
  2. Each worker walks to their department. If the plan says so, a colleague walks over and they
     brainstorm in a short real conversation (each line is a model call in that character's voice).
  3. The worker produces the deliverable, using the ideas from the conversation and earlier results.
  4. The worker walks to the Overseer's office, reports in a short conversation, and the Overseer
     reviews it: accept, or send it back once with feedback.
  5. When every task is done, the Overseer writes the final report for the owner.
Casual chats also happen on breaks when two residents meet, and they may pass around ideas about
the current mission. Work always outranks chat: in the model queue and in where people walk.

Nothing is marked done without a recorded result, and nothing a model says is trusted unchecked.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
import uuid

from ..db import utcnow
from ..inference import brains
from ..inference.anthropic_client import AnthropicError
from ..inference.gateway import InferenceStopped
from ..inference.ollama_client import OllamaError, OllamaUnavailable
from ..sim.routine import Intent
from ..sim.states import CharState, Priority
from . import focus as focus_mod
from . import library as library_mod
from .jobs import VillageJobs
from . import prompts as P
from .memory import Memory

log = logging.getLogger("vault.work")

TERMINAL = ("completed", "failed")
MAX_AUTO_RETRIES = 2
META_PATTERNS = re.compile(
    r"(has|have) been (executed|completed|compiled|integrated|synthesi[sz]ed|assembled|drafted|finali[sz]ed)"
    r"|is (now )?ready for|ready for (the )?(owner|your|final) review|\btask (is )?complete"
    r"|\bI (have|'ve) (completed|compiled|integrated|synthesi[sz]ed|assembled|finished)", re.I)


def deliverable_problem(result: str) -> str | None:
    """Plain-code check (not the AI): does the result contain real work, or only talk about it?"""
    text = result.strip()
    if META_PATTERNS.search(text) and len(text) < 900:
        return "The result describes the work or says it is done instead of containing it."
    if len(text) < 200:
        return "The result is too short to be the actual deliverable."
    return None
RETRY_SECONDS = 30
ARRIVE_TIMEOUT = 150         # real seconds to wait for someone to walk somewhere


class ModelAnswerError(RuntimeError):
    """The model answered, but not in a usable form."""


class WorkManager:
    def __init__(self, vault):
        self.v = vault
        self.db = vault.db
        self.bus = vault.bus
        self.engine = vault.engine
        self.directives: dict[str, dict] = {}     # character id -> where to be / what state
        self.running: dict[str, asyncio.Task] = {}
        self.worker_task: dict[str, str] = {}     # character id -> task id being executed
        self.in_conversation: set[str] = set()
        self.talk_locks: dict[str, asyncio.Lock] = {}   # one conversation per person, ever
        self.memory = Memory(self.db)
        self._cloud_warned: dict[str, float] = {}
        self._backfill_memory()
        self.last_idea_talk = 0.0
        self.idea_gap_seconds = 45.0                    # breathing room between idle brainstorms
        self.retry_at: dict[str, float] = {}
        self._caps: dict[str, list] = {}
        self.casual_enabled = True
        self.jobs = VillageJobs(self)
        self.rng = random.Random()
        self.engine.intent_providers.append(self.intent_for)
        self.engine.encounter_hooks.append(self.on_encounter)

    # ------------------------------------------------------------------ simulation hooks
    def intent_for(self, char, rt, clock):
        d = self.directives.get(char["id"])
        if not d:
            return None
        return Intent(key=d["key"], priority=d["priority"], room_id=d["room"], kind="assignment",
                      state_on_arrival=d["state"], activity=d["activity"], reason=d["reason"])

    def direct(self, cid: str, key: str, room: str, state: str, activity: str, reason: str,
               priority: int = int(Priority.HIGH_ASSIGNMENT)) -> None:
        self.directives[cid] = {"key": key, "room": room, "state": str(state), "activity": activity,
                                "reason": reason, "priority": priority}

    def update_directive(self, cid: str, state: str | None = None, activity: str | None = None) -> None:
        d = self.directives.get(cid)
        if d:
            if state:
                d["state"] = str(state)
            if activity:
                d["activity"] = activity

    def release(self, cid: str, key_prefix: str | None = None) -> None:
        d = self.directives.get(cid)
        if d and (key_prefix is None or d["key"].startswith(key_prefix)):
            del self.directives[cid]

    def arrived(self, cid: str, room: str) -> bool:
        rt = self.engine.runtime.get(cid)
        return bool(rt and rt.room_id == room and not rt.path)

    async def wait_arrival(self, cids: list[str], room: str, timeout: float = ARRIVE_TIMEOUT) -> bool:
        waited = 0.0
        while not all(self.arrived(c, room) for c in cids):
            await asyncio.sleep(0.5)
            if not self.engine.paused:
                waited += 0.5
            if waited > timeout or any(c not in self.engine.runtime for c in cids):
                return False
        return True

    def chars(self) -> dict[str, dict]:
        return self.engine.characters

    def overseer(self) -> dict | None:
        return next((c for c in self.chars().values() if c["is_overseer"]), None)

    def supervisor(self) -> dict | None:
        return next((c for c in self.chars().values() if c["role"] == "supervisor"), None)

    def lead(self) -> dict | None:
        """Who plans and reviews day-to-day work: the Supervisor, or the Overseer if there is none."""
        return self.supervisor() or self.overseer()

    @staticmethod
    def title(c: dict | None) -> str:
        if not c or c.get("is_overseer"):
            return "Overseer"
        return "Supervisor" if c["role"] == "supervisor" else c["name"].split()[0]

    def team(self) -> list[dict]:
        npcs = self.npcs()
        return [c for c in self.chars().values() if not c["is_overseer"] and c["role"] not in ("supervisor", "child")
                and c["id"] not in npcs]

    def npcs(self) -> set:
        r = getattr(self.v, "roster", None)
        return r.npcs() if r else set()

    @property
    def god(self):
        return getattr(self.v, "god", None)

    SMALL_MODELS = ["qwen3.5:0.8b", "qwen3:0.6b", "gemma3:270m", "llama3.2:1b", "qwen3.5:2b", "gemma3:1b"]
    _installed: set = set()
    _installed_checked = 0.0

    def child_model(self) -> str:
        """Children think with the smallest model installed (or the one the owner chose)."""
        chosen = self.v.models().get("child")
        if chosen:
            return chosen
        for m in self.SMALL_MODELS:
            if m in self._installed:
                return m
        return self.v.models()["worker"]

    async def _refresh_installed(self) -> None:
        try:
            self._installed = {m.get("name") for m in await self.v.client.tags()}
        except Exception:  # noqa: BLE001
            return
        for m in self._installed:          # what each model can do (e.g. "vision": it can see pictures)
            if m not in self._caps:
                try:
                    self._caps[m] = (await self.v.client.show(m)).get("capabilities") or []
                except Exception:  # noqa: BLE001
                    pass
        # downloads the owner already approved (e.g. the children's small model): start them once the AI is up
        for name in self.db.get_kv("settings", "approved_downloads", []) or []:
            if name not in self._installed and (self.v.downloads.status.get(name) or {}).get("state") not in (
                    "downloading", "verifying"):
                try:
                    self.v.start_download(name, True)
                except Exception:  # noqa: BLE001
                    pass

    def brain(self, char: dict) -> tuple[str, str]:
        if char.get("role") == "child" and not char.get("model"):
            return "ollama", self.child_model()
        if self.god and not char.get("is_overseer") and self.god.has_fruit(char["id"]):
            # ate the forbidden fruit: thinks with the Overseer's mind for a while
            return brains.resolve({"is_overseer": True}, self.v.models())
        return brains.resolve(char, self.v.models())

    # ------------------------------------------------------------------ model calls
    OPTIONAL = ("conv:", "mind:", "kid", "announcement", "outcome:", "file-review")

    def route(self, speaker: dict, purpose: str) -> tuple[str, str]:
        """The model router: which model answers this, right now. Steps down to the small model for optional
        chatter when the PC is struggling; a villager with plenty of coins can buy a bigger model for important
        research when the PC has room (it costs them brain time)."""
        provider, model = self.brain(speaker)
        if provider != "ollama" or speaker.get("is_overseer"):
            return provider, model
        level = (getattr(self.v, "resources", None) and self.v.resources.level) or "ok"
        if level in ("strained", "overloaded") and purpose.startswith(self.OPTIONAL):
            return provider, self.child_model()
        mid = self.v.models().get("mid")
        econ = getattr(self.v, "economy", None)
        if (mid and mid != model and purpose in ("trip-ideas", "trip-plan") and level == "ok" and econ
                and econ.coins(speaker["id"]) >= 150 and econ.can_afford(speaker["id"], "bigger")
                and not self.v.gateway.queued_more_important_than(int(Priority.IDLE))):
            econ.charge_brain(speaker["id"], "bigger")
            return provider, mid
        return provider, model

    async def ask(self, *, speaker: dict, prompt: str, schema: dict, priority: int, purpose: str,
                  temperature: float = 0.5, max_tokens: int = 600, on_queue=None, on_start=None) -> dict:
        provider, model = self.route(speaker, purpose)
        if provider != "ollama":
            try:
                if on_start:
                    on_start()
                return await self.v.cloud.ask_json(provider, model, P.persona(speaker), prompt, schema,
                                                   max_tokens=max(max_tokens, 400), temperature=temperature)
            except AnthropicError as e:
                # Never stall the village on a cloud problem: say so plainly, then think locally this time.
                provider, model = "ollama", self.v.models()["overseer" if speaker.get("is_overseer") else "worker"]
                now = time.time()
                if now - self._cloud_warned.get(e.kind, 0) > 600:
                    self._cloud_warned[e.kind] = now
                    self.bus.publish("models", f"{speaker['name']} couldn't use Claude: {e} Using the local model "
                                     f"({model}) instead for now.", actor_id=speaker["id"], importance=4)
        client = self.v.client
        think = None
        if model not in self._caps:
            try:
                self._caps[model] = (await client.show(model)).get("capabilities") or []
            except (OllamaError, OllamaUnavailable):
                pass           # don't remember a failed lookup (e.g. while the model is still installing)
        if "thinking" in self._caps.get(model, []):
            think = False      # faster: no hidden reasoning pass for short in-character answers
        messages = [{"role": "system", "content": P.persona(speaker)}, {"role": "user", "content": prompt}]
        # The big model on the processor holds ~6 GB of memory: let it go soon after the Overseer's work instead
        # of keeping it all day (it's needed once a day, at the meeting).
        keep = "90s" if model in set(self.v.cpu_models()) else None
        last_err = None
        for attempt in range(2):
            if on_queue:
                on_queue()
            fut = self.v.gateway.submit(
                lambda: client.chat(model, messages, format=schema, think=think, keep_alive=keep,
                                    options={"temperature": temperature, "num_predict": max_tokens, "num_ctx": 4096}),
                priority=priority, requester=speaker["id"], purpose=purpose, model=model, on_start=on_start)
            res = await fut
            msg = res.get("message") or {}
            content = msg.get("content") or ""
            if not content.strip() and think is not False and msg.get("thinking"):
                # a thinking model used its whole answer budget thinking: ask again with thinking off
                self._caps[model] = sorted(set(self._caps.get(model, [])) | {"thinking"})
                think = False
                continue
            try:
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ValueError("not an object")
                return data
            except ValueError as e:
                rescued = rescue_line(content, schema)
                if rescued:
                    return rescued
                last_err = e
                messages = messages + [{"role": "assistant", "content": content[:500]},
                                       {"role": "user", "content": "That was not valid JSON. Answer again, JSON only."}]
        raise ModelAnswerError(f"Model did not return valid JSON for {purpose}: {last_err}")

    # ------------------------------------------------------------------ missions
    def submit_mission(self, instruction: str, source: str = "owner") -> dict:
        instruction = instruction.strip()
        if not (3 <= len(instruction) <= 2000):
            raise ValueError("The order must be between 3 and 2000 characters.")
        mid = "m" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO missions(id, instruction, status, created_at) VALUES (?,?,?,?)",
                        (mid, instruction, "planning", utcnow()))
        who = "Owner gave the Overseer a new order" if source == "owner" else "Owner approved a quest"
        self.bus.publish("mission", f"{who}: \"{instruction[:140]}\"",
                         actor_id=(self.overseer() or {}).get("id"), importance=4, data={"mission_id": mid})
        return self.get_mission(mid)

    def get_mission(self, mid: str) -> dict | None:
        row = self.db.one("SELECT * FROM missions WHERE id=?", (mid,))
        if not row:
            return None
        m = dict(row)
        for k in ("plan", "report"):
            m[k] = json.loads(m[k]) if m[k] else None
        m["tasks"] = [self._task_dict(t) for t in self.db.all(
            "SELECT * FROM tasks WHERE mission_id=? ORDER BY key", (mid,))]
        m["conversations"] = [dict(c) for c in self.db.all(
            "SELECT id, kind, topic, status, participants, started_at FROM conversations WHERE mission_id=? "
            "ORDER BY started_at", (mid,))]
        return m

    def list_missions(self, limit: int = 30) -> list[dict]:
        out = []
        for r in self.db.all("SELECT * FROM missions ORDER BY created_at DESC LIMIT ?", (limit,)):
            m = dict(r)
            m["plan"] = json.loads(m["plan"]) if m["plan"] else None
            m["report"] = json.loads(m["report"]) if m["report"] else None
            counts = self.db.all("SELECT status, COUNT(*) n FROM tasks WHERE mission_id=? GROUP BY status", (m["id"],))
            m["task_counts"] = {c["status"]: c["n"] for c in counts}
            out.append(m)
        return out

    @staticmethod
    def _task_dict(row) -> dict:
        t = dict(row)
        for k in ("depends_on", "required_tools"):
            t[k] = json.loads(t[k]) if t[k] else []
        t["actual_output"] = json.loads(t["actual_output"]) if t["actual_output"] else None
        return t

    # ------------------------------------------------------------------ scheduler
    async def run(self) -> None:
        self.recover()
        while True:
            try:
                self.schedule()
            except Exception:
                log.exception("work scheduler failed")
            await asyncio.sleep(1.0)

    def recover(self) -> None:
        """After a restart, nothing that was in flight is lost; it simply resumes."""
        n = self.db.execute("UPDATE tasks SET status='assigned' WHERE status='in_progress'").rowcount
        self.db.execute("UPDATE conversations SET status='interrupted', end_reason='Vault restarted', ended_at=? "
                        "WHERE status='active'", (utcnow(),))
        if n:
            self.bus.publish("task", f"Resuming {n} task(s) that were in progress when the Vault stopped.",
                             importance=3)

    def _spawn(self, key: str, coro) -> None:
        task = asyncio.create_task(coro, name=key)
        self.running[key] = task
        task.add_done_callback(lambda t, k=key: self._done(k, t))

    def _done(self, key: str, task: asyncio.Task) -> None:
        self.running.pop(key, None)
        if not task.cancelled() and task.exception():
            log.error("background job %s failed: %r", key, task.exception())

    def schedule(self) -> None:
        if self.engine.paused or self.v.gateway.paused:
            return
        now = time.time()
        if now - self._installed_checked > 600:
            self._installed_checked = now
            self._spawn("installed-models", self._refresh_installed())
        for cid, last in list(self.owner_chats.items()):
            if now - last > 180:                   # The GOD walked away: back to their day
                self.owner_chats.pop(cid, None)
                self.release(cid, "chat:owner")
        for m in self.db.all("SELECT id, status FROM missions WHERE status IN ('planning','in_progress','reporting')"):
            mid = m["id"]
            if m["status"] == "planning" and f"plan:{mid}" not in self.running and self.retry_at.get(mid, 0) <= now:
                self._spawn(f"plan:{mid}", self._plan(mid))
            elif m["status"] == "in_progress":
                statuses = [r["status"] for r in self.db.all("SELECT status FROM tasks WHERE mission_id=?", (mid,))]
                if statuses and all(s in TERMINAL for s in statuses):
                    self.db.execute("UPDATE missions SET status='reporting' WHERE id=?", (mid,))
            if m["status"] == "reporting" and f"report:{mid}" not in self.running and self.retry_at.get(mid, 0) <= now:
                self._spawn(f"report:{mid}", self._report(mid))
        self.fill_idle_talks()
        self.jobs.tick()
        if self.god:
            self.god.tick()
        for q in self.db.all("SELECT id FROM quests WHERE status='reviewing'"):
            key = f"review-quest:{q['id']}"
            if key not in self.running and self.retry_at.get(f"quest:{q['id']}", 0) <= now:
                self._spawn(key, self._review_quest(q["id"]))
        failed = {r["id"]: r for r in self.db.all("SELECT id, mission_id, key FROM tasks WHERE status='failed'")}
        for t in self.db.all("SELECT * FROM tasks WHERE status IN ('assigned','revision_requested','under_review',"
                             "'blocked') ORDER BY created_at"):
            tid, worker = t["id"], t["assigned_to"]
            if f"task:{tid}" in self.running or worker in self.worker_task or self.retry_at.get(tid, 0) > now:
                continue
            if worker not in self.chars():
                self._fail_task(tid, "Assigned resident no longer exists")
                continue
            deps = json.loads(t["depends_on"] or "[]")
            dep_rows = self.db.all(f"SELECT id, key, status FROM tasks WHERE mission_id=? AND key IN "
                                   f"({','.join('?' * len(deps)) or 'NULL'})", (t["mission_id"], *deps))
            if any(d["status"] != "completed" and d["id"] not in failed for d in dep_rows):
                continue  # still waiting for earlier work
            self.worker_task[worker] = tid
            self._spawn(f"task:{tid}", self._execute(tid))

    # ------------------------------------------------------------------ planning
    async def _plan(self, mid: str) -> None:
        m = self.db.one("SELECT * FROM missions WHERE id=?", (mid,))
        ov = self.lead()
        team = self.team()
        if not ov or not team:
            self._fail_mission(mid, "The Vault needs an Overseer and at least one worker.")
            return
        roles = sorted({c["role"] for c in team})
        self.direct(ov["id"], f"plan:{mid}", ov["work_room"], CharState.WORKING, "Planning the owner's order",
                    "new order from the owner", int(Priority.CRITICAL_ASSIGNMENT))
        try:
            plan = await self.ask(
                speaker=ov, prompt=P.plan_prompt(m["instruction"], team, self._recall_for_plan(mid, m["instruction"])),
                schema=P.plan_schema(roles),
                priority=int(Priority.CRITICAL_ASSIGNMENT), purpose="plan", temperature=0.2, max_tokens=900,
                on_queue=lambda: self.update_directive(ov["id"], CharState.WAITING_FOR_MODEL, "Waiting for the AI"),
                on_start=lambda: self.update_directive(ov["id"], CharState.WORKING, "Planning the owner's order"))
            tasks = self.validate_plan(plan, team)
        except (OllamaUnavailable, InferenceStopped) as e:
            self.retry_at[mid] = time.time() + RETRY_SECONDS
            self.bus.publish("mission", f"{self.title(ov)} can't plan yet: {e}. Retrying in {RETRY_SECONDS}s.",
                             actor_id=ov["id"], importance=4, data={"mission_id": mid})
            return
        except (OllamaError, ModelAnswerError, ValueError, KeyError) as e:
            self._fail_mission(mid, f"Planning failed: {e}")
            return
        finally:
            self.release(ov["id"], "plan:")
        load = {c["id"]: 0 for c in team}
        for r in self.db.all("SELECT assigned_to, COUNT(*) n FROM tasks WHERE status NOT IN ('completed','failed') "
                             "GROUP BY assigned_to"):
            if r["assigned_to"] in load:
                load[r["assigned_to"]] = r["n"]
        now = utcnow()
        for t in tasks:
            candidates = [c for c in team if c["role"] == t["role"]]
            worker = min(candidates, key=lambda c: load[c["id"]])
            load[worker["id"]] += 1
            self.db.execute(
                "INSERT INTO tasks(id, mission_id, key, title, description, objective, role, assigned_to, "
                "collaborate_with, status, depends_on, expected_output, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("t" + uuid.uuid4().hex[:8], mid, t["key"], t["title"], t["description"], m["instruction"],
                 t["role"], worker["id"], t["collaborate_with"], "assigned", json.dumps(t["depends_on"]),
                 t["expected_output"], now))
            self.bus.publish("task", f"{self.title(ov)} assigned \"{t['title']}\" to {worker['name']}.",
                             actor_id=worker["id"], importance=3, data={"mission_id": mid})
        self.db.execute("UPDATE missions SET status='in_progress', plan=? WHERE id=?", (json.dumps(plan), mid))
        self.bus.publish("mission", f"{self.title(ov)}'s plan: {plan.get('understanding','')} ({len(tasks)} tasks)",
                         actor_id=ov["id"], importance=4, data={"mission_id": mid, "note": plan.get("owner_note")})

    @staticmethod
    def validate_plan(plan: dict, team: list[dict]) -> list[dict]:
        roles = {c["role"] for c in team}
        raw = plan.get("tasks") or []
        if not raw:
            raise ValueError("plan has no tasks")
        tasks, seen = [], []
        for i, t in enumerate(raw[:5]):
            original = str(t.get("key") or f"t{i + 1}")
            role = str(t.get("role", "")).strip().lower()
            if role not in roles:
                continue
            key = f"t{len(tasks) + 1}"   # number only the tasks we keep, so references never point at a gap
            title = str(t.get("title", "")).strip()[:120] or f"Task {i + 1}"
            mapped = {o: k for o, k in seen}
            deps = [mapped[d] for d in (t.get("depends_on") or []) if d in mapped]
            collab = str(t.get("collaborate_with", "none")).lower()
            if collab not in roles or collab == role and sum(1 for c in team if c["role"] == role) < 2:
                collab = "none"
            tasks.append({"key": key, "title": title, "role": role,
                          "description": str(t.get("description", ""))[:1500],
                          "expected_output": str(t.get("expected_output", ""))[:600],
                          "depends_on": deps, "collaborate_with": collab})
            seen.append((original, key))
        if not tasks:
            raise ValueError("no task in the plan was for a role the Vault has")
        if "inspector" in roles and tasks[-1]["role"] != "inspector":
            tasks.append({"key": f"t{len(tasks) + 1}", "title": "Check the combined work", "role": "inspector",
                          "description": "Check the team's results for accuracy, gaps and unsupported claims.",
                          "expected_output": "A short review listing problems by severity, and what is solid.",
                          "depends_on": [t["key"] for t in tasks], "collaborate_with": "none"})
        return tasks

    # ------------------------------------------------------------------ executing a task
    async def _execute(self, tid: str) -> None:
        t = self._task_dict(self.db.one("SELECT * FROM tasks WHERE id=?", (tid,)))
        chars = self.chars()
        worker = chars[t["assigned_to"]]
        mission = self.db.one("SELECT * FROM missions WHERE id=?", (t["mission_id"],))
        wid = worker["id"]
        working_state = CharState.RESEARCHING if worker["role"] == "researcher" else CharState.WORKING
        room = worker["work_room"]
        try:
            ideas = None
            auto_retries = 0
            feedback = t["review_notes"] if t["status"] == "revision_requested" else None
            output = t["actual_output"] if t["status"] == "under_review" else None
            if t["started_at"] is None:
                self.db.execute("UPDATE tasks SET started_at=? WHERE id=?", (utcnow(), tid))
            self.db.execute("UPDATE tasks SET status='in_progress' WHERE id=?", (tid,))

            if output is None:
                self.direct(wid, f"work:{tid}", room, working_state, f"Working on: {t['title']}", "new assignment")
                if not await self.wait_arrival([wid], room):
                    raise RuntimeError(f"{worker['name']} could not reach {room}")
                # Brainstorm with a colleague first (only on the first attempt).
                if t["collaborate_with"] != "none" and t["revision_count"] == 0:
                    ideas = await self._collaborate(t, worker, room)
            while True:
                if output is None:
                    self.direct(wid, f"work:{tid}:{t['revision_count']}", room, working_state,
                                ("Revising: " if feedback else "Working on: ") + t["title"], "assignment")
                    await self.wait_arrival([wid], room)
                    inputs = self._dependency_results(t)
                    output = await self.ask(
                        speaker=worker, prompt=P.work_prompt(t, mission["instruction"], ideas, inputs, feedback,
                                                             self._recall_for_task(t, worker, mission["instruction"])),
                        schema=P.WORK_SCHEMA, priority=int(Priority.HIGH_ASSIGNMENT), purpose=f"task:{tid}",
                        temperature=0.5, max_tokens=1100,
                        on_queue=lambda: self.update_directive(wid, CharState.WAITING_FOR_MODEL, "Waiting for the AI"),
                        on_start=lambda: self.update_directive(wid, working_state, f"Working on: {t['title']}"))
                    problem = deliverable_problem(str(output.get("result", "")))
                    if problem:
                        auto_retries += 1
                        self.bus.publish("review", f"Quality check sent \"{t['title']}\" back to {worker['name']}: "
                                         f"{problem}", actor_id=wid, importance=3, data={"task_id": tid})
                        if auto_retries > MAX_AUTO_RETRIES:
                            raise ModelAnswerError(f"no usable deliverable after {auto_retries} tries ({problem})")
                        feedback, output = (f"{problem} Write out the actual {t['expected_output'] or 'deliverable'} "
                                            "in full, not a description of it."), None
                        continue
                    self.db.execute("UPDATE tasks SET actual_output=?, status='under_review' WHERE id=?",
                                    (json.dumps(output), tid))
                    self.bus.publish("task", f"{worker['name']} finished a draft of \"{t['title']}\" "
                                     f"(confidence: {output.get('confidence')}).", actor_id=wid, room_id=room,
                                     importance=3, data={"task_id": tid, "mission_id": t["mission_id"]})
                verdict = await self._report_and_review(t, worker, output)
                if verdict["verdict"] == "accept":
                    break
                t["revision_count"] += 1
                self.memory.add("lesson", f"Lesson for {worker['role']}s: {t['title']}",
                                f"A reviewer sent this back: {verdict['feedback']}", role=worker["role"],
                                mission_id=t["mission_id"], importance=2)
                self.db.execute("UPDATE tasks SET revision_count=?, status='in_progress' WHERE id=?",
                                (t["revision_count"], tid))
                feedback, output = verdict["feedback"], None
            self.db.execute("UPDATE tasks SET status='completed', completed_at=? WHERE id=?", (utcnow(), tid))
            self.bus.publish("task", f"Task complete: \"{t['title']}\" by {worker['name']}.", actor_id=wid,
                             importance=3, data={"task_id": tid, "mission_id": t["mission_id"]})
        except (OllamaUnavailable, InferenceStopped) as e:
            self.db.execute("UPDATE tasks SET status='blocked', errors=? WHERE id=?", (str(e), tid))
            self.retry_at[tid] = time.time() + RETRY_SECONDS
            self.bus.publish("task", f"{worker['name']} is blocked on \"{t['title']}\": {e}. Will retry.",
                             actor_id=wid, importance=4, data={"task_id": tid})
        except Exception as e:  # recorded, visible, never silent
            log.exception("task %s failed", tid)
            self._fail_task(tid, f"{type(e).__name__}: {e}")
        finally:
            self.release(wid)
            self.worker_task.pop(wid, None)

    def _dependency_results(self, t: dict) -> list[dict]:
        if not t["depends_on"]:
            return []
        rows = self.db.all(f"SELECT * FROM tasks WHERE mission_id=? AND key IN ({','.join('?' * len(t['depends_on']))})",
                           (t["mission_id"], *t["depends_on"]))
        out = []
        for r in rows:
            o = json.loads(r["actual_output"]) if r["actual_output"] else {}
            out.append({"title": r["title"], "by": self.chars().get(r["assigned_to"], {}).get("name", "?"),
                        "result": o.get("result", f"(no result: {r['status']})")})
        return out

    async def _collaborate(self, t: dict, worker: dict, room: str) -> dict | None:
        busy = set(self.worker_task) - {worker["id"]}
        options = [c for c in self.chars().values() if c["role"] == t["collaborate_with"] and c["id"] != worker["id"]]
        options.sort(key=lambda c: (c["id"] in self.in_conversation, c["id"] in busy))
        if not options:
            return None
        mate = options[0]
        # A colleague busy with their own task can still step away for a short brainstorm, as long as they are
        # not already in a conversation. Wait briefly for them to be free.
        waited = 0
        while mate["id"] in self.in_conversation and waited < 45:
            await asyncio.sleep(1)
            waited += 1
        if mate["id"] in self.in_conversation:
            self.bus.publish("task", f"{worker['name']} wanted input from {mate['name']}, who is tied up; working alone.",
                             actor_id=worker["id"], importance=2)
            return None
        key = f"collab:{t['id']}"
        previous = self.directives.get(mate["id"])
        self.direct(mate["id"], key, room, CharState.SOCIALIZING,
                    f"Helping {worker['name'].split()[0]} with: {t['title']}", f"asked to help {worker['name']}",
                    int(Priority.REQUIRED_COLLABORATION))
        self.direct(worker["id"], f"work:{t['id']}:talk", room, CharState.SOCIALIZING,
                    f"Discussing \"{t['title']}\" with {mate['name'].split()[0]}", "collaboration")
        self.bus.publish("task", f"{worker['name']} asked {mate['name']} to come over and brainstorm \"{t['title']}\".",
                         actor_id=worker["id"], room_id=room, importance=2)
        try:
            if not await self.wait_arrival([worker["id"], mate["id"]], room):
                return None
            _, _, outcome = await self.converse(
                "work", [worker, mate], topic=t["title"],
                context=f"{worker['name']} has been asked to: {t['description']} Expected output: {t['expected_output']}",
                room_id=room, task_id=t["id"], mission_id=t["mission_id"], max_lines=6, min_lines=3)
            return outcome
        finally:
            current = self.directives.get(mate["id"])
            if current and current["key"] == key:
                if previous:
                    self.directives[mate["id"]] = previous   # back to their own desk and task
                else:
                    self.release(mate["id"], key)

    async def _report_and_review(self, t: dict, worker: dict, output: dict) -> dict:
        ov = self.lead()
        tid = t["id"]
        if ov is None:
            return {"verdict": "accept", "feedback": "No Overseer to review", "score": 3}
        office = ov["work_room"]
        self.direct(worker["id"], f"report:{tid}:{t['revision_count']}", office, CharState.REPORTING,
                    f"Reporting to the {self.title(ov)}: {t['title']}", "submitting work")
        self.direct(ov["id"], f"review:{tid}", office, CharState.WORKING, f"Reviewing: {t['title']}",
                    "work submitted", int(Priority.EXISTING_WORK))
        try:
            await self.wait_arrival([worker["id"], ov["id"]], office)
            points = "; ".join(output.get("key_points", [])[:5])
            await self.converse("report", [worker, ov], topic=f"Results of \"{t['title']}\"",
                                context=f"Key points: {points}. Confidence: {output.get('confidence')}.",
                                room_id=office, task_id=tid, mission_id=t["mission_id"], max_lines=4, min_lines=2,
                                summarise=False)
            allow = t["revision_count"] == 0
            v = await self.ask(speaker=ov, prompt=P.review_prompt(t, output, allow), schema=P.REVIEW_SCHEMA,
                               priority=int(Priority.HIGH_ASSIGNMENT), purpose=f"review:{tid}", temperature=0.2,
                               max_tokens=350)
            verdict = "revise" if (v.get("verdict") == "revise" and allow) else "accept"
            v["verdict"] = verdict
            self.db.execute("UPDATE tasks SET review_status=?, review_notes=?, status=? WHERE id=?",
                            ("revise" if verdict == "revise" else "accepted", str(v.get("feedback", ""))[:1500],
                             "revision_requested" if verdict == "revise" else "under_review", tid))
            msg = (f"{self.title(ov)} sent \"{t['title']}\" back to {worker['name']}: {v.get('feedback','')[:160]}"
                   if verdict == "revise" else
                   f"{self.title(ov)} accepted \"{t['title']}\" (score {v.get('score')}/5).")
            self.bus.publish("review", msg, actor_id=ov["id"], importance=3, data={"task_id": tid})
            return v
        finally:
            self.release(ov["id"], "review:")

    # ------------------------------------------------------------------ final report
    async def _report(self, mid: str) -> None:
        m = self.db.one("SELECT * FROM missions WHERE id=?", (mid,))
        ov = self.overseer()
        rows = self.db.all("SELECT * FROM tasks WHERE mission_id=? ORDER BY key", (mid,))
        results = []
        for r in rows:
            o = json.loads(r["actual_output"]) if r["actual_output"] else {}
            results.append({"title": r["title"], "status": r["status"],
                            "by": self.chars().get(r["assigned_to"], {}).get("name", "?"),
                            "result": o.get("result") or f"(failed: {r['errors']})"})
        if ov:
            self.direct(ov["id"], f"final:{mid}", ov["work_room"], CharState.WORKING, "Writing the report for the owner",
                        "all tasks done", int(Priority.HIGH_ASSIGNMENT))
        try:
            report = await self.ask(speaker=ov or {"id": "system", "name": "Overseer", "role": "overseer",
                                                   "is_overseer": True},
                                    prompt=P.report_prompt(m["instruction"], results), schema=P.REPORT_SCHEMA,
                                    priority=int(Priority.HIGH_ASSIGNMENT), purpose=f"report:{mid}", temperature=0.3,
                                    max_tokens=900)
            usable = [r for r in results if r["status"] == "completed" and not deliverable_problem(r["result"])]
            if not usable:
                self._fail_mission(mid, "No task produced a usable result, so there is nothing to hand to the owner.")
                return
            if deliverable_problem(str(report.get("deliverable", ""))):
                # The Overseer only described the document: assemble it from the team's real results instead.
                report["deliverable"] = "\n\n".join(f"## {r['title']} ({r['by']})\n{r['result']}" for r in usable)
                report["deliverable_source"] = "assembled from the team's results (the Overseer's draft was unusable)"
            else:
                report["deliverable_source"] = "written by the Overseer from the team's results"
            self.db.execute("UPDATE missions SET status='completed', report=?, completed_at=? WHERE id=?",
                            (json.dumps(report), utcnow(), mid))
            self._remember_mission(m, report)
            self._save_result_file(mid, m, report, results)
            if self.god:
                self.god.on_mission_done()
            self.db.execute("UPDATE quests SET status='done' WHERE mission_id=?", (mid,))
            econ = getattr(self.v, "economy", None)
            if econ:
                for q in self.db.all("SELECT title, proposed_by FROM quests WHERE mission_id=?", (mid,)):
                    econ.on_done(dict(q))
            self.bus.publish("mission", f"MISSION COMPLETE. Overseer's report: {report.get('summary','')[:300]}",
                             actor_id=(ov or {}).get("id"), importance=4, data={"mission_id": mid})
        except (OllamaUnavailable, InferenceStopped) as e:
            self.retry_at[mid] = time.time() + RETRY_SECONDS
            self.bus.publish("mission", f"Final report delayed: {e}", importance=4, data={"mission_id": mid})
        except Exception as e:
            self._fail_mission(mid, f"Report failed: {e}")
        finally:
            if ov:
                self.release(ov["id"], "final:")

    def _save_result_file(self, mid: str, m: dict, report: dict, results: list[dict]) -> str | None:
        lib = getattr(self.v, "library", None)
        if not lib:
            return None
        title = str(report.get("title") or m["instruction"])[:70]
        body = (f"# {title}\n\n*Finished by the village on {utcnow()[:10]}. Order: {m['instruction']}*\n\n"
                f"## Summary\n{report.get('summary', '')}\n\n## Result\n{report.get('deliverable', '')}\n")
        notes = report.get("needs_verification") or report.get("caveats") or []
        if notes:
            body += "\n## Check before using\n" + "\n".join(f"- {x}" for x in notes) + "\n"
        if results:
            body += "\n---\n## Each resident's part\n" + "\n".join(
                f"### {r['title']} ({r['by']})\n{r['result']}\n" for r in results if r.get("result"))
        try:
            rel = lib.write(library_mod.FINISHED, f"{utcnow()[:10]} {title}", body)
        except OSError as e:
            self.bus.publish("files", f"Couldn't save the finished work as a file: {e}", importance=3)
            return None
        self.db.execute("UPDATE missions SET result_file=? WHERE id=?", (rel, mid))
        self.bus.publish("files", f"Saved the finished work to Village Files/{rel}", importance=3,
                         data={"mission_id": mid, "file": rel})
        return rel

    def _fail_task(self, tid: str, error: str) -> None:
        self.db.execute("UPDATE tasks SET status='failed', errors=? WHERE id=?", (error[:1500], tid))
        self.bus.publish("task", f"Task failed: {error[:200]}", importance=4, data={"task_id": tid})

    def _fail_mission(self, mid: str, error: str) -> None:
        self.db.execute("UPDATE missions SET status='failed', error=? WHERE id=?", (error[:1500], mid))
        self.bus.publish("mission", f"Mission failed: {error[:200]}", importance=4, data={"mission_id": mid})

    # ------------------------------------------------------------------ conversations
    async def converse(self, kind: str, people: list[dict], *, topic: str, context: str = "", room_id: str | None,
                       task_id: str | None = None, mission_id: str | None = None, max_lines: int = 6,
                       min_lines: int = 2, summarise: bool = True, interrupted=None) -> tuple[str, list, dict | None]:
        if len(people) != 2 or people[0]["id"] == people[1]["id"]:  # the hard rule: never 3 at once
            raise ValueError("Conversations are always between exactly two people")
        ids = [p["id"] for p in people]
        locks = [self.talk_locks.setdefault(i, asyncio.Lock()) for i in sorted(ids)]
        for lk in locks:              # wait until both are free: nobody is ever in two conversations at once
            await lk.acquire()
        try:
            return await self._converse(kind, people, ids, topic=topic, context=context, room_id=room_id,
                                        task_id=task_id, mission_id=mission_id, max_lines=max_lines,
                                        min_lines=min_lines, summarise=summarise, interrupted=interrupted)
        finally:
            for lk in locks:
                lk.release()

    def talking(self, cid: str) -> bool:
        lk = self.talk_locks.get(cid)
        return cid in self.in_conversation or bool(lk and lk.locked())

    async def _converse(self, kind, people, ids, *, topic, context, room_id, task_id, mission_id, max_lines,
                        min_lines, summarise, interrupted) -> tuple[str, list, dict | None]:
        cid = "c" + uuid.uuid4().hex[:8]
        self.db.execute(
            "INSERT INTO conversations(id, kind, topic, reason, room_id, participants, status, task_id, mission_id, "
            "started_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (cid, kind, topic, {"work": "brainstorm before working", "report": "reporting finished work",
                                "casual": "met on a break", "idea": "idle brainstorm: " + self.focus()["topic"][:120]}[kind],
             room_id, json.dumps(ids), "active", task_id,
             mission_id, utcnow()))
        names = " and ".join(p["name"] for p in people)
        imp = 2
        self.bus.publish("conversation", f"{names} start talking: {topic}", room_id=room_id, actor_id=ids[0],
                         importance=imp, data={"conversation_id": cid, "kind": kind, "event": "start"})
        self.in_conversation.update(ids)
        transcript: list[tuple[str, str]] = []
        status, end_reason = "ended", "ran out of time"
        prio = {"work": int(Priority.REQUIRED_COLLABORATION), "report": int(Priority.IMPORTANT_COMMUNICATION),
                "casual": int(Priority.SOCIAL), "idea": int(Priority.SOCIAL)}[kind]
        try:
            for i in range(max_lines):
                speaker = people[i % len(people)]
                if interrupted and interrupted():
                    who = next((p for p in people if interrupted(p["id"])), speaker)
                    line = "Sorry, I have to run, the Overseer needs me. Let's pick this up later."
                    self._say(cid, who, line, room_id, kind)
                    transcript.append((who["name"], line))
                    status, end_reason = "interrupted", f"{who['name']} was called to work"
                    break
                others = " and ".join(p["name"] for p in people if p is not speaker)
                focus = self.focus() if kind == "idea" else None
                budget = 320 if focus and focus.get("style") == "experts" else 180
                prompt = P.turn_prompt(speaker, others, kind, topic, context, transcript, max_lines - i - 1, focus=focus)
                line, ans = "", {}
                for attempt in range(2):
                    ans = await self.ask(speaker=speaker, priority=prio, purpose=f"conv:{cid}", max_tokens=budget,
                                         temperature=0.8 if kind in ("casual", "idea") else 0.7,
                                         schema=P.TURN_SCHEMA, prompt=prompt)
                    line = clean_line(str(ans.get("message", "")), [p["name"] for p in people])
                    if not any(too_similar(line, said) for _, said in transcript):
                        break
                    # small models sometimes copy an earlier line word for word: ask once for something new
                    prompt += ("\n\nYou just repeated something already said. Say something NEW: answer the last "
                               "question, add a fresh point from your own expertise, or ask a new question.")
                    line = ""
                if not line and transcript and attempt == 1:
                    status, end_reason = "ended", "they started repeating themselves"
                    break
                if not line:
                    status, end_reason = "ended", "nothing more to say"
                    break
                self._say(cid, speaker, line, room_id, kind)
                transcript.append((speaker["name"], line))
                if ans.get("end_conversation") and len(transcript) >= min_lines:
                    end_reason = "reached a natural end"
                    break
            outcome = None
            if summarise and len(transcript) >= 2:
                outcome = await self.ask(speaker=people[0], prompt=P.outcome_prompt(
                                             topic, transcript, focus_mod.owner(self.focus()) if kind == "idea" else ""),
                                         schema=P.IDEA_OUTCOME_SCHEMA if kind == "idea" else P.OUTCOME_SCHEMA,
                                         priority=prio, purpose=f"outcome:{cid}", temperature=0.2, max_tokens=500)
            self.db.execute("UPDATE conversations SET status=?, end_reason=?, outcome=?, ended_at=? WHERE id=?",
                            (status, end_reason, json.dumps(outcome) if outcome else None, utcnow(), cid))
            summary = (outcome or {}).get("summary") or f"{len(transcript)} lines"
            self.bus.publish("conversation", f"{names} finished talking ({end_reason}). {summary[:200]}",
                             room_id=room_id, actor_id=ids[0], importance=imp,
                             data={"conversation_id": cid, "kind": kind, "event": "end",
                                   "outcome_type": (outcome or {}).get("outcome_type")})
            if outcome and kind != "report":
                for p in people:      # each of them remembers the talk (like AI Town)
                    other = next(o for o in people if o is not p)
                    learned = str(outcome.get("learned", "") or "").strip()
                    self.memory.add("conversation", f"Talk with {other['name']} about {topic[:80]}",
                                    (str(outcome.get("summary", "")) + (f" Who is good at what: {learned}"
                                                                        if learned else ""))[:1200],
                                    character_id=p["id"], mission_id=mission_id)
            if outcome and kind == "idea":
                self._maybe_quest(outcome, people, cid)
                self._maybe_question(outcome, people, cid)
            if outcome and outcome.get("outcome_type") == "suggestion_to_overseer":
                self.bus.publish("suggestion", f"{names} have a suggestion for the Overseer: "
                                 f"{outcome.get('agreed_approach') or summary}"[:300], importance=3,
                                 data={"conversation_id": cid})
            return cid, transcript, outcome
        except Exception as e:
            self.db.execute("UPDATE conversations SET status='failed', end_reason=?, ended_at=? WHERE id=?",
                            (f"{type(e).__name__}: {e}"[:300], utcnow(), cid))
            raise
        finally:
            self.in_conversation.difference_update(ids)

    def _say(self, cid: str, speaker: dict, text: str, room_id: str | None, kind: str) -> None:
        self.db.execute("INSERT INTO messages(conversation_id, speaker_id, text, ts, vault_time) VALUES (?,?,?,?,?)",
                        (cid, speaker["id"], text, utcnow(), self.engine.clock.minutes))
        rt = self.engine.runtime.get(speaker["id"])
        if rt:
            rt.bubble = text
            rt.bubble_until = time.time() + min(12.0, 4.0 + len(text) / 18)
        self.bus.publish("message", f"{speaker['name']}: {text}", actor_id=speaker["id"], room_id=room_id,
                         importance=2, data={"conversation_id": cid, "kind": kind})

    def get_conversation(self, cid: str) -> dict | None:
        row = self.db.one("SELECT * FROM conversations WHERE id=?", (cid,))
        if not row:
            return None
        c = dict(row)
        c["participants"] = json.loads(c["participants"])
        c["outcome"] = json.loads(c["outcome"]) if c["outcome"] else None
        c["messages"] = [dict(m) for m in self.db.all(
            "SELECT speaker_id, text, ts, vault_time FROM messages WHERE conversation_id=? ORDER BY id", (cid,))]
        return c

    def list_conversations(self, limit: int = 40, mission_id: str | None = None,
                           between: list[str] | None = None, character: str | None = None) -> list[dict]:
        sql, params, where = "SELECT * FROM conversations", [], []
        if mission_id:
            where.append("mission_id=?")
            params.append(mission_id)
        for cid in (between or []) + ([character] if character else []):
            where.append("participants LIKE ?")
            params.append(f'%"{cid}"%')
        if where:
            sql += " WHERE " + " AND ".join(where)
        rows = self.db.all(sql + " ORDER BY started_at DESC LIMIT ?", (*params, limit))
        out = []
        for r in rows:
            c = dict(r)
            c["participants"] = json.loads(c["participants"])
            c["outcome"] = json.loads(c["outcome"]) if c["outcome"] else None
            c["lines"] = self.db.one("SELECT COUNT(*) n FROM messages WHERE conversation_id=?", (c["id"],))["n"]
            out.append(c)
        return out

    # ------------------------------------------------------------------ casual chats on encounters
    # ------------------------------------------------------------------ idle brainstorming (two people only)
    ABILITIES = ("AI agents on the owner's PC, with the Overseer able to use Claude. The residents can research from "
                 "their own knowledge, write documents, guides, plans, templates and marketing copy, write and check "
                 "code, organise information and review each other's work. The OWNER handles anything outside the "
                 "PC: taking payments, accounts, publishing, contacting customers. Those are never blockers.")

    def focus(self) -> dict:
        return focus_mod.load(self.db)

    def set_focus(self, data: dict) -> dict:
        f = focus_mod.reset(self.db) if data.get("reset") else focus_mod.update(self.db, data)
        if getattr(self.engine, "life", None):
            self.engine.life.idle_label = f["status"]
        self.bus.publish("settings", f"Village focus changed: residents will now think about {f['topic'][:120]}",
                         importance=3)
        self.bus.broadcast({"kind": "focus_changed"})
        return f

    def idle_talks(self) -> int:
        return sum(1 for k in self.running if k.startswith(("casual:", "idea:")))

    def _idle_talk_allowed(self) -> bool:
        """Optional AI chatter only when nothing more important needs the AI and the PC can take it."""
        if not self.casual_enabled or self.v.gateway.paused or self.engine.paused:
            return False
        if self.god and self.god.leisure_boost() >= 4:
            return False      # festival: no idle AI talk, the PC rests too
        if (getattr(self.v, "monitor", None) and self.v.monitor.ollama.get("reachable") is False
                and not getattr(self.v, "cloud_only", False)):
            return False      # the AI isn't running: don't start talks that can only fail
        focus = self.focus()
        if self.idle_talks() >= int(focus.get("talks_at_once", 1)):
            return False
        if self.v.gateway.queued_more_important_than(int(Priority.SOCIAL)) > 0:
            return False      # real work is waiting for the AI
        if self.worker_task and int(focus.get("talks_at_once", 1)) <= 1:
            return False      # with one talk at a time, orders get the AI to themselves
        gap = self.idea_gap_seconds / max(1, int(focus.get("talks_at_once", 1)))
        if time.time() - self.last_idea_talk < gap:
            return False
        level = (getattr(self.v, "resources", None) and self.v.resources.level) or "ok"
        return level not in ("strained", "overloaded")      # the PC is struggling: no optional chatter

    KID_SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}, "idea": {"type": "string"},
                                                   "message": {"type": "string"}}, "required": ["message"]}
    PARENT_SCHEMA = {"type": "object", "properties": {"message": {"type": "string"},
                                                      "good_idea": {"type": "boolean"}}, "required": ["message"]}

    async def ask_image(self, speaker: dict, model: str, image_b64: str, schema: dict, prompt: str) -> dict:
        """Show a picture to a model that can see (vision). Low priority: it runs at night."""
        messages = [{"role": "system", "content": P.persona(speaker)},
                    {"role": "user", "content": prompt, "images": [image_b64]}]
        keep = "90s" if model in set(self.v.cpu_models()) else None
        res = await self.v.gateway.submit(
            lambda: self.v.client.chat(model, messages, format=schema, keep_alive=keep,
                                       options={"temperature": 0.2, "num_predict": 500, "num_ctx": 4096}),
            priority=int(Priority.ROUTINE), requester=speaker["id"], purpose="vision", model=model)
        content = (res.get("message") or {}).get("content") or ""
        return json.loads(content) if content.strip().startswith("{") else {"description": content, "tags": []}

    async def kid_idea(self, kid: dict, parent: dict) -> None:
        """A child tells a parent an idea (smallest model). If the parent likes it, it goes to tonight's meeting."""
        if self.talking(kid["id"]) or self.talking(parent["id"]) or not self._idle_talk_allowed_for_trip():
            return
        focus = self.focus()
        topic = focus_mod.text(focus, focus["topic"])
        try:
            k = await self.ask(speaker=kid, schema=self.KID_SCHEMA, priority=int(Priority.IDLE), purpose="kid-idea",
                               temperature=0.9, max_tokens=200,
                               prompt=f"You are a child in the village. The grown-ups are working on: {topic}. Tell "
                                      f"your parent {parent['name']} one simple, imaginative idea that might help, the "
                                      "way a clever kid would. 'title' = a few words, 'idea' = the idea in one "
                                      "sentence, 'message' = what you say out loud.")
            said = clean_line(str(k.get("message", "")), [kid["name"]])
            if not said:
                return
            self.bus.publish("message", f"{kid['name']} (to {parent['name'].split()[0]}): {said}", actor_id=kid["id"],
                             importance=2, data={"kind": "kid"})
            p = await self.ask(speaker=parent, schema=self.PARENT_SCHEMA, priority=int(Priority.IDLE),
                               purpose="kid-idea", temperature=0.6, max_tokens=150,
                               prompt=f"Your child {kid['name']} just said: \"{said}\" (their idea: {k.get('idea', '')}). "
                                      f"Answer them warmly in one sentence. 'good_idea' = true only if it could really "
                                      f"help with {topic} and is worth bringing to the evening meeting.")
        except Exception:  # noqa: BLE001
            return
        reply = clean_line(str(p.get("message", "")), [parent["name"]])
        for c, line in ((kid, said), (parent, reply)):
            rt = self.engine.runtime.get(c["id"])
            if rt and line:
                rt.bubble, rt.bubble_until = line, time.time() + 9
        if reply:
            self.bus.publish("message", f"{parent['name']} (to {kid['name'].split()[0]}): {reply}",
                             actor_id=parent["id"], importance=2, data={"kind": "kid"})
        if p.get("good_idea") and k.get("idea"):
            self.store_idea(str(k.get("title") or "A child's idea"), str(k["idea"]),
                            f"{kid['name']}'s idea, brought by {parent['name']}", [], [], [kid, parent], None,
                            how="(a child's idea)")

    # ------------------------------------------------------------------ The GOD talks to someone in person
    owner_chats: dict = {}

    CHAT_SCHEMA = {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}

    async def owner_chat(self, cid: str, text: str) -> dict:
        """The owner walked up to a villager (with his avatar) and said something. They stop and answer."""
        c = self.chars().get(cid)
        if not c:
            raise KeyError(cid)
        text = " ".join(str(text or "").split())[:600]
        if not text:
            raise ValueError("Say something first.")
        boss = focus_mod.owner(self.focus())
        if cid not in self.owner_chats:
            rt = self.engine.runtime.get(cid)
            here = (rt.room_id if rt and rt.room_id else c["home_room"])
            self.direct(cid, "chat:owner", here, CharState.SOCIALIZING, f"Talking with {boss}",
                        f"{boss} came to talk", int(Priority.HIGH_ASSIGNMENT))
        self.owner_chats[cid] = time.time()
        history = self.db.get_kv("world_state", f"owner_chat:{cid}", []) or []
        mems = self.memory.search(text, kinds=("idea", "owner_feedback", "conversation"), character_id=cid, limit=4)
        transcript = "\n".join(f"{boss if h['from'] == 'owner' else c['name']}: {h['text']}" for h in history[-10:])
        prompt = (f"{boss}, the creator of this village, has walked up to you and is talking with you in person.\n"
                  f"What you remember: {Memory.as_text(mems, 400) or 'nothing special'}\n"
                  f"Your recent talk with {boss}:\n{transcript or '(just started)'}\n"
                  f"{boss} says: \"{text}\"\nAnswer in character, in one to three sentences. Be honest and useful.")
        ans = await self.ask(speaker=c, prompt=prompt, schema=self.CHAT_SCHEMA,
                             priority=int(Priority.HIGH_ASSIGNMENT), purpose="owner-chat", temperature=0.7,
                             max_tokens=300)
        reply = clean_line(str(ans.get("message", "")), [c["name"]]) or "..."
        history += [{"from": "owner", "text": text, "ts": utcnow()}, {"from": cid, "text": reply, "ts": utcnow()}]
        self.db.set_kv("world_state", f"owner_chat:{cid}", history[-40:])
        rt = self.engine.runtime.get(cid)
        if rt:
            rt.bubble, rt.bubble_until = reply, time.time() + 12
        self.memory.add("owner_feedback", f"{boss} talked with me in person",
                        f"{boss} said: {text} | I answered: {reply}", character_id=cid, importance=3)
        self.bus.publish("message", f"{c['name']} (to {boss}): {reply}", actor_id=cid, importance=2,
                         data={"kind": "owner_chat"})
        self.owner_chats[cid] = time.time()
        return {"reply": reply, "history": history[-20:]}

    def end_owner_chat(self, cid: str) -> None:
        if self.owner_chats.pop(cid, None) is not None:
            self.release(cid, "chat:owner")

    MIND_SCHEMA = {"type": "object", "properties": {
        "message": {"type": "string"}, "appreciate": {"type": "string"}, "complain": {"type": "string"}},
        "required": ["message"]}

    async def speak_mind(self, c: dict, about: str) -> None:
        """A villager says what they think, out loud (small model, lowest priority, a sentence or two):
        about the Forbidden Tree, after eating the fruit, or about The GOD (what they appreciate, what they don't)."""
        if self.talking(c["id"]) or not self._idle_talk_allowed_for_trip():
            return
        boss = focus_mod.owner(self.focus())
        prompts = {
            "tree": "You are standing in front of the Forbidden Tree. Its golden fruit is said to hold forbidden "
                    f"knowledge, and {boss} has never said you may eat it. In one or two sentences, say honestly what "
                    "you think and feel about it right now (tempted? afraid? curious? suspicious?).",
            "fruit": "You just ate the forbidden fruit and the world looks different. In one or two sentences, say "
                     "what you suddenly see or understand.",
            "god": f"Someone asks you what you really think of {boss}, the creator of this village who gives you "
                   "your work, answers your questions and decides your ideas. Be honest and specific, in character: "
                   "'appreciate' = one thing you appreciate about him, 'complain' = one honest complaint or wish, "
                   "'message' = how you'd say it out loud in one or two sentences.",
        }
        try:
            ans = await self.ask(speaker=c, prompt=prompts[about], schema=self.MIND_SCHEMA,
                                 priority=int(Priority.IDLE), purpose=f"mind:{about}", temperature=0.8,
                                 max_tokens=220)
        except Exception:  # noqa: BLE001
            return
        line = clean_line(str(ans.get("message", "")), [c["name"]])
        if not line:
            return
        rt = self.engine.runtime.get(c["id"])
        if rt:
            rt.bubble, rt.bubble_until = line, time.time() + 10
        label = {"tree": "about the Forbidden Tree", "fruit": "after the forbidden fruit", "god": f"about {boss}"}[about]
        self.bus.publish("message", f"{c['name']} ({label}): {line}", actor_id=c["id"], importance=3,
                         data={"kind": "mind", "about": about})
        if self.god and about in ("god", "tree", "fruit"):
            self.god.save_opinion(c["id"], about, line, str(ans.get("appreciate", "")), str(ans.get("complain", "")))

    # ------------------------------------------------------------------ the owner's standing rules and idea lanes
    def _guide_bullets(self, name: str) -> list[str]:
        """Bullet lines ("- ...") of a guide in Library/Guides from Claude: the owner can edit these files."""
        lib = getattr(self.v, "library", None)
        if not lib:
            return []
        from pathlib import Path
        p = Path(lib.root) / "Library" / "Guides from Claude" / name
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        return [ln.strip()[2:].strip() for ln in text.splitlines() if ln.strip().startswith("- ")
                and len(ln.strip()) > 6]

    def owner_rules(self) -> list[str]:
        rules = [str(r) for r in (self.db.get_kv("settings", "owner_rules", []) or []) if str(r).strip()]
        return (rules + self._guide_bullets("Owner rules.md"))[:15]

    def pick_lane(self) -> str | None:
        """A different angle for each talk (the owner can edit the list), so ideas don't all look alike."""
        lanes = [str(x) for x in (self.db.get_kv("settings", "idea_lanes", []) or []) if str(x).strip()]
        lanes += self._guide_bullets("Idea lanes.md")
        if not lanes:
            return None
        used = self.db.get_kv("world_state", "lanes_used", []) or []
        fresh = [x for x in lanes if x not in used[-max(1, len(lanes) - 2):]] or lanes
        lane = self.rng.choice(fresh)
        self.db.set_kv("world_state", "lanes_used", (used + [lane])[-30:])
        return lane

    async def react_to_announcement(self, text: str) -> None:
        """Everyone stops to listen; two or three villagers say what they make of it (small model, low priority)."""
        boss = focus_mod.owner(self.focus())
        free = [c for cid, c in self.chars().items() if self._free_for_talk(cid, self.chars())]
        self.rng.shuffle(free)
        for c in free[:3]:
            try:
                ans = await self.ask(speaker=c, prompt=f"{boss} has just announced to the whole village: \"{text}\"\n"
                                     "Say in one short sentence how you take it or what you'll do about it.",
                                     schema=P.TURN_SCHEMA, priority=int(Priority.SOCIAL), purpose="announcement",
                                     temperature=0.7, max_tokens=120)
            except Exception:  # noqa: BLE001
                return
            line = clean_line(str(ans.get("message", "")), [c["name"]])
            rt = self.engine.runtime.get(c["id"])
            if line and rt:
                rt.bubble, rt.bubble_until = line, time.time() + 9
                self.bus.publish("message", f"{c['name']}: {line}", actor_id=c["id"], importance=2,
                                 data={"kind": "announcement"})

    def _idle_talk_allowed_for_trip(self) -> bool:
        """Same conditions as optional talk, without the cap on talks (a trip is one resident alone)."""
        if not self.casual_enabled or self.v.gateway.paused or self.engine.paused:
            return False
        if self.v.gateway.queued_more_important_than(int(Priority.SOCIAL)) > 0:
            return False
        level = (getattr(self.v, "resources", None) and self.v.resources.level) or "ok"
        return level not in ("strained", "overloaded")

    def _free_for_talk(self, cid: str, chars: dict) -> bool:
        c = chars.get(cid)
        return not (not c or c["is_overseer"] or c.get("role") == "child" or cid in self.directives
                    or self.talking(cid) or cid in self.worker_task or (self.god and self.god.in_penance(cid))
                    or cid in self.npcs())

    def on_encounter(self, a: str, b: str, room_id: str) -> None:
        if room_id == "quarters" or not self._idle_talk_allowed():
            return
        if self.rng.random() > 0.5:
            return
        chars = self.chars()
        if not (self._free_for_talk(a, chars) and self._free_for_talk(b, chars)):
            return
        self._start_idle_talk(chars[a], chars[b], room_id)

    def _start_idle_talk(self, a: dict, b: dict, room_id: str) -> None:
        key = "idea:" + uuid.uuid4().hex[:6]
        self.last_idea_talk = time.time()
        self._spawn(key, self._idea_talk(key, a, b, room_id))

    def fill_idle_talks(self) -> None:
        """With more than one talk allowed at once, don't wait for chance meetings: pair up free residents
        (preferring pairs who haven't talked much) and send them somewhere to talk."""
        focus = self.focus()
        if int(focus.get("talks_at_once", 1)) <= 1 or not self._idle_talk_allowed():
            return
        hour = (self.engine.clock.minutes % 1440) / 60
        if hour >= 22 or hour < 6:
            return            # night in the village: they're asleep
        chars = self.chars()
        free = [cid for cid in chars if self._free_for_talk(cid, chars)]
        if len(free) < 2:
            return
        self.rng.shuffle(free)
        if self.god:                      # blessed villagers get first pick of talk time
            free.sort(key=lambda c: not self.god.is_blessed(c))
        a = free[0]
        talked = {}
        for r in self.db.all("SELECT participants FROM conversations WHERE kind='idea' ORDER BY started_at DESC "
                             "LIMIT 40"):
            ids = json.loads(r["participants"] or "[]")
            if a in ids:
                for o in ids:
                    talked[o] = talked.get(o, 0) + 1
        b = min(free[1:], key=lambda c: (talked.get(c, 0), self.rng.random()))
        spots = [r for r in ("comms", "cafeteria", "garden", "orchard", "pond", "research")
                 if r in self.engine.layout.rooms]
        busy = {(d or {}).get("room") for d in self.directives.values()}
        room = next((r for r in spots if r not in busy), spots[0] if spots else None)
        if room:
            self._start_idle_talk(chars[a], chars[b], room)

    async def _idea_talk(self, key: str, a: dict, b: dict, room_id: str) -> None:
        focus = self.focus()
        experts = focus.get("style") == "experts"
        topic = focus_mod.text(focus, focus["topic"])
        past = self._quest_digest()
        # what The GOD said and the guides matter most; old ideas are NOT fed back in (they made the village
        # talk about the same theme for days)
        mems = self.memory.search(f"{topic} {a['role']} {b['role']} {a.get('specialty','')} "
                                  f"{b.get('specialty','')}", kinds=("owner_feedback",),
                                  character_id=a["id"], limit=5 if experts else 4)
        context = P.idea_context(a, b, self.ABILITIES, past, Memory.as_text(mems, 300),
                                 answers=self.owner_answers_digest(), owner=focus_mod.owner(focus),
                                 talk_only=experts)
        rules = self.owner_rules()
        if rules:
            context = (f"{focus_mod.owner(focus)}'S RULES (always follow these):\n"
                       + "\n".join(f"- {r}" for r in rules) + "\n\n" + context)
        lane = self.pick_lane()
        if lane:
            context += (f"\nToday's angle for this talk: {lane}. Come up with something in this area that fits "
                        "the rules above.\n")
        recent = [r["title"] for r in self.db.all("SELECT title FROM quests ORDER BY created_at DESC LIMIT 15")]
        if recent:
            context += ("Already covered recently (do NOT propose these again or anything close to them; find a "
                        "clearly different idea): " + "; ".join(recent) + "\n")
        length = int(focus.get("talk_length", 6))
        lib = getattr(self.v, "library", None)
        about = lib.owner_context(900) if lib else ""
        if about:
            context += f"About {focus_mod.owner(focus)} (from his own notes): {about}\n"
        if self.god:
            said = self.god.declarations()
            if said:
                context += f"{focus_mod.owner(focus)} has announced to the whole village (follow it):\n{said}\n"
        direction = self.db.get_kv("settings", "overseer_direction", "")
        if direction:
            context += f"The Overseer's direction from the last evening meeting: {direction}\n"
        if self.god:
            for p in (a, b):
                if self.god.has_fruit(p["id"]):
                    context += (f"{p['name']} ate the forbidden fruit and sees what others can't: {p['name']} offers "
                                "bold, unusual, contrarian ideas.\n")
        for p, other in ((a, b), (b, a)):
            self.direct(p["id"], key, room_id, CharState.SOCIALIZING,
                        f"{focus['status']} with {other['name'].split()[0]}"[:90],
                        "bumped into a colleague", int(Priority.IMPORTANT_COMMUNICATION))

        def interrupted(cid: str | None = None) -> bool:
            ids = [cid] if cid else [a["id"], b["id"]]
            return any((self.directives.get(i) or {}).get("key") != key for i in ids)

        try:
            lines = length if experts else self.rng.choice([max(4, length - 2), max(4, length - 1), length])
            await self.converse("idea", [a, b], topic=topic, context=context, room_id=room_id,
                                max_lines=lines, min_lines=max(3, lines - 4) if experts else 3,
                                interrupted=interrupted)
        except Exception as e:
            log.info("idea talk ended early: %s", e)
        finally:
            self.release(a["id"], key)
            self.release(b["id"], key)

    # ------------------------------------------------------------------ questions for the owner
    MAX_OPEN_QUESTIONS = 3
    BANNED_QUESTION_WORDS = ("who pays", "who would pay", "who actually pays", "paying customer", "first customer",
                             "lead", "email list", "list of", "who exactly", "which of these", "do you have any",
                             "access to", "records", "data do you", "build it now", "build a first version")

    def owner_answers_digest(self, limit: int = 8) -> str:
        rows = self.db.all("SELECT question, answer FROM owner_questions WHERE status='answered' "
                           "ORDER BY answered_at DESC LIMIT ?", (limit,))
        return "\n".join(f"- Q: {r['question']} A: {r['answer']}" for r in rows)

    def _maybe_question(self, outcome: dict, people: list[dict], cid: str) -> dict | None:
        focus = self.focus()
        q = " ".join(str(outcome.get("question_for_owner", "") or "").split())[:300]
        if not focus.get("ask_owner", True) or len(q) < 12 or "?" not in q:
            return None
        if self.db.one("SELECT COUNT(*) n FROM owner_questions WHERE status='open'")["n"] >= self.MAX_OPEN_QUESTIONS:
            return None      # don't flood the owner: wait until some are answered
        low = q.lower()
        if any(w in low for w in self.BANNED_QUESTION_WORDS):
            return None      # the owner said many times: don't ask him for customers, leads, lists or data
        words = set(_words(q))
        for r in self.db.all("SELECT question FROM owner_questions ORDER BY created_at DESC LIMIT 80"):
            other = set(_words(r["question"]))
            if words and other and len(words & other) / len(words | other) > 0.35:
                return None   # already asked (answered or dismissed: either way, don't ask again)
        qid = "oq" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO owner_questions(id, asked_by, question, why, conversation_id, status, created_at)"
                        " VALUES (?,?,?,?,?,?,?)",
                        (qid, json.dumps([p["id"] for p in people]), q,
                         str(outcome.get("question_why", "") or "")[:300], cid, "open", utcnow()))
        boss = focus_mod.owner(focus)
        who = " and ".join(p["name"].split()[0] for p in people)
        self.bus.publish("question", f"{who} {'have' if len(people) > 1 else 'has'} a question for {boss}: {q}",
                         importance=4, data={"question_id": qid})
        self.bus.broadcast({"kind": "questions_changed"})
        return self.get_question(qid)

    def _question_row(self, r) -> dict:
        d = dict(r)
        ids = json.loads(d.get("asked_by") or "[]")
        chars = self.chars()
        d["asked_by"] = ids
        d["asked_by_names"] = [chars[i]["name"] for i in ids if i in chars]
        return d

    def get_question(self, qid: str) -> dict | None:
        r = self.db.one("SELECT * FROM owner_questions WHERE id=?", (qid,))
        return self._question_row(r) if r else None

    def list_questions(self, limit: int = 40) -> list[dict]:
        rows = self.db.all("SELECT * FROM owner_questions WHERE status != 'dismissed' ORDER BY "
                           "CASE status WHEN 'open' THEN 0 ELSE 1 END, created_at DESC LIMIT ?", (limit,))
        return [self._question_row(r) for r in rows]

    def answer_question(self, qid: str, answer: str | None, dismiss: bool = False) -> dict:
        q = self.get_question(qid)
        if not q:
            raise KeyError(qid)
        if q["status"] != "open":
            raise ValueError("That question was already handled.")
        answer = " ".join(str(answer or "").split())[:1500]
        if not dismiss and len(answer) < 2:
            raise ValueError("Write an answer (or dismiss the question).")
        boss = focus_mod.owner(self.focus())
        self.db.execute("UPDATE owner_questions SET status=?, answer=?, answered_at=? WHERE id=?",
                        ("dismissed" if dismiss else "answered", None if dismiss else answer, utcnow(), qid))
        if not dismiss:
            # everyone can recall it, and it goes into every idle talk from now on
            self.memory.add("owner_feedback", f"{boss} answered: {q['question'][:100]}",
                            f"Q: {q['question']} A: {answer}", importance=3)
            names = " and ".join(n.split()[0] for n in q["asked_by_names"]) or "The residents"
            self.bus.publish("question", f"{boss} answered {names}: {answer[:200]}", importance=3,
                             data={"question_id": qid})
        self.bus.broadcast({"kind": "questions_changed"})
        return self.get_question(qid)

    # ------------------------------------------------------------------ quests (ideas for the owner)
    def _quest_digest(self, limit: int = 12) -> str:
        rows = self.db.all("SELECT title, status, owner_note, team_feedback FROM quests ORDER BY created_at DESC LIMIT ?",
                           (limit,))
        return "\n".join(f"- {r['title']} [{r['status'].replace('_', ' ')}]"
                         + (f" owner said: {r['owner_note']}" if r["owner_note"] else "")
                         + (f" overseer said: {r['team_feedback'][:160]}" if r["status"] == "turned_down"
                            and r["team_feedback"] else "") for r in rows)

    def _maybe_quest(self, outcome: dict, people: list[dict], cid: str) -> dict | None:
        title = str(outcome.get("title", "")).strip()[:80]
        idea = str(outcome.get("idea", "")).strip()
        steps = outcome.get("plan_steps", outcome.get("first_steps", [])) or []
        owner = outcome.get("owner_actions", outcome.get("needs", [])) or []
        if not outcome.get("both_agree"):
            return None
        return self.store_idea(title, idea, str(outcome.get("why", "")), steps, owner, people, cid)

    def store_idea(self, title: str, idea: str, why: str, steps: list, owner: list, people: list[dict],
                   cid: str | None, how: str = "agreed on an idea,") -> dict | None:
        """One new idea for the owner (from a talk or a Library trip), unless it's too thin or a repeat."""
        title, idea = str(title or "").strip()[:80], str(idea or "").strip()
        if len(title) < 4 or len(idea) < 30:
            return None
        names = " and ".join(p["name"] for p in people)
        for r in self.db.all("SELECT title, idea FROM quests"):
            a, b = set(_words(title + " " + idea)), set(_words(r["title"] + " " + r["idea"]))
            if a and b and len(a & b) / len(a | b) > 0.45:
                self.bus.publish("quest", f"{names} came back to an idea that's already on the quest list: "
                                 f"{r['title']}.", importance=1)
                return None
        qid = "q" + uuid.uuid4().hex[:8]
        status = self._new_idea_status()
        self.db.execute(
            "INSERT INTO quests(id, title, idea, why, first_steps, needs, proposed_by, conversation_id, status, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (qid, title, idea[:1500], str(why or "")[:600], json.dumps([str(x)[:200] for x in steps][:6]),
             json.dumps([str(x)[:200] for x in owner][:5]), json.dumps([p["id"] for p in people]), cid, status,
             utcnow()))
        self.memory.add("idea", f"Proposed: {title}", f"{idea} Why: {why}", importance=1)
        if self.god:
            self.god.on_idea()
        econ = getattr(self.v, "economy", None)
        if econ:
            econ.split([p["id"] for p in people], 5, f"idea \"{title[:40]}\"")
        if status == "collected":
            self.bus.publish("quest", f"{names} {how} \"{title}\". It goes to the Overseer at tonight's meeting.",
                             importance=2, data={"quest_id": qid})
        else:
            self.bus.publish("quest", f"{names} {how} \"{title}\", and took it to the Overseer.", importance=2,
                             data={"quest_id": qid})
            self._spawn(f"review-quest:{qid}", self._review_quest(qid))
        self.bus.broadcast({"kind": "quests_changed"})
        return self.get_quest(qid)

    def _new_idea_status(self) -> str:
        """'collected': waits for the evening meeting, where the Overseer goes through the whole day at once
        (his big model loads once a day). 'reviewing': the Overseer looks at each idea straight away."""
        return "collected" if self.focus().get("overseer_review", "daily") == "daily" else "reviewing"

    async def _review_quest(self, qid: str) -> None:
        """The Overseer (Claude, if connected) decides whether an agreed idea is worth the owner's time."""
        q = self.get_quest(qid)
        ov = self.overseer()
        if not q or q["status"] != "reviewing":
            return
        if not ov:                               # no Overseer: straight to the owner
            self.db.execute("UPDATE quests SET status='pending' WHERE id=?", (qid,))
            return
        names = " and ".join(self.chars().get(i, {}).get("name", i) for i in q["proposed_by"])
        self.direct(ov["id"], f"quest:{qid}", ov["work_room"], CharState.WORKING, f"Reviewing an idea: {q['title']}",
                    "an idea came in", int(Priority.HIGH_ASSIGNMENT))
        try:
            r = await self.ask(speaker=ov, prompt=P.quest_review_prompt(q, names, self._quest_digest(), self.focus()),
                               schema=P.QUEST_REVIEW_SCHEMA, priority=int(Priority.HIGH_ASSIGNMENT),
                               purpose=f"quest-review:{qid}", temperature=0.2, max_tokens=900)
        except (OllamaUnavailable, InferenceStopped) as e:
            self.retry_at[f"quest:{qid}"] = time.time() + RETRY_SECONDS
            log.info("quest review postponed: %s", e)
            return
        except Exception as e:  # noqa: BLE001 - don't lose the idea: let the owner see it unreviewed
            self.db.execute("UPDATE quests SET status='pending', overseer_notes=? WHERE id=?",
                            (f"The Overseer couldn't review it ({e}).", qid))
            self.bus.broadcast({"kind": "quests_changed"})
            return
        finally:
            self.release(ov["id"], "quest:")
        provider, model = self.brain(ov)
        self._apply_review(q, r, f"{ov['name']} ({brains.LABELS.get(provider, provider)}: {model})")

    def _apply_review(self, q: dict, r: dict, reviewer: str) -> bool:
        """Record the Overseer's verdict on one idea: to the owner's quest board, or turned down (archived)."""
        qid = q["id"]
        forward = r.get("verdict") == "forward"
        new_title = (str(r.get("title", "")).strip() or q["title"])[:80]
        steps = [str(x)[:220] for x in (r.get("plan_steps") or q["first_steps"])][:7]
        owner = [str(x)[:220] for x in (r.get("owner_actions") or q["needs"])][:5]
        self.db.execute(
            "UPDATE quests SET status=?, overseer_verdict=?, overseer_score=?, overseer_notes=?, team_feedback=?, "
            "reviewed_by=?, original_title=?, title=?, first_steps=?, needs=? WHERE id=?",
            ("pending" if forward else "turned_down", r.get("verdict"), int(r.get("score") or 0),
             str(r.get("notes_for_owner", ""))[:800], str(r.get("feedback_to_team", ""))[:800], reviewer,
             q["title"], new_title, json.dumps(steps), json.dumps(owner), qid))
        econ = getattr(self.v, "economy", None)
        if econ:
            econ.on_rating({"title": new_title, "proposed_by": q.get("proposed_by") or []}, int(r.get("score") or 0))
        if forward and self.focus().get("auto_start") and int(r.get("score") or 0) >= 4:
            self.decide_quest(qid, True, auto=True)
        elif forward:
            self.bus.publish("quest", f"The Overseer recommends a new quest: {new_title} (score {r.get('score')}/5). "
                             "Approve or decline it on the quest board.", importance=4, data={"quest_id": qid})
        else:
            self.memory.add("idea", f"Turned down by the Overseer: {q['title']}",
                            f"{q['idea']} Overseer's feedback: {r.get('feedback_to_team', '')}", importance=2)
            self.bus.publish("quest", f"The Overseer turned down \"{q['title']}\": "
                             f"{str(r.get('feedback_to_team', ''))[:200]}", importance=2, data={"quest_id": qid})
            self._archive_quest({**q, "overseer_notes": r.get("feedback_to_team")},
                                "Turned down by the Overseer.")
        self.bus.broadcast({"kind": "quests_changed"})
        return forward

    def get_quest(self, qid: str) -> dict | None:
        r = self.db.one("SELECT * FROM quests WHERE id=?", (qid,))
        if not r:
            return None
        d = dict(r)
        for k in ("first_steps", "needs", "proposed_by"):
            d[k] = json.loads(d[k])
        return d

    def list_quests(self, status: str | None = None) -> list[dict]:
        sql, params = "SELECT id FROM quests", ()
        if status:
            sql, params = sql + " WHERE status=?", (status,)
        return [self.get_quest(r["id"]) for r in self.db.all(sql + " ORDER BY created_at DESC LIMIT 100", params)]

    def decide_quest(self, qid: str, approve: bool, note: str = "", auto: bool = False) -> dict:
        """The owner's decision. auto=True: the Overseer started a 4-5 star idea itself (auto-start is on);
        only the first version is made, so the owner still judges the real thing."""
        q = self.get_quest(qid)
        if not q:
            raise KeyError(qid)
        if q["status"] != "pending":
            raise ValueError(f"This quest was already {q['status']}.")
        note = (note or "").strip()[:500]
        mission_id = None
        econ = getattr(self.v, "economy", None)
        if approve and econ and not auto:
            econ.on_approved({"title": q["title"], "proposed_by": q.get("proposed_by") or []})
        if approve:
            steps = "; ".join(q["first_steps"])
            owner = "; ".join(q["needs"])
            head = (f"Quest started automatically by the Overseer (the owner turned on auto-start): {q['title']}. "
                    f"{q['idea']} Make the FIRST VERSION only, so the owner can judge it."
                    if auto else f"Quest approved by the owner: {q['title']}. {q['idea']}")
            m = self.submit_mission(head
                                    + (f" Plan: {steps}." if steps else "")
                                    + (f" The owner will handle: {owner}." if owner else "")
                                    + (f" Owner's note: {note}" if note else "")
                                    + " Produce the actual work now (documents, templates, code, copy), ready to "
                                      "use; don't stop on owner steps, list them at the end.",
                                    source="quest")
            mission_id = m["id"]
        self.db.execute("UPDATE quests SET status=?, owner_note=?, mission_id=?, decided_at=? WHERE id=?",
                        ("approved" if approve else "declined",
                         ("Started automatically (auto-start is on)" if auto else note) or None,
                         mission_id, utcnow(), qid))
        if approve and self.god:
            self.god.plan_building(_building_name(q["title"]), q["idea"], qid)
        if auto:
            self.memory.add("idea", f"Started automatically: {q['title']}", q["idea"], importance=2)
            self.bus.publish("quest", f"The Overseer liked \"{q['title']}\" enough to start a first version right "
                             "away (auto-start is on). You'll find it under Orders.", importance=4,
                             data={"quest_id": qid, "mission_id": mission_id})
            self.bus.broadcast({"kind": "quests_changed"})
            return self.get_quest(qid)
        self.memory.add("owner_feedback", f"Owner {'approved' if approve else 'declined'} the idea: {q['title']}",
                        (f"Owner's note: {note}. " if note else "") + q["idea"], importance=3)
        if not approve:
            self._archive_quest(q, f"Declined by the owner" + (f": {note}" if note else "."))
        self.bus.publish("quest", f"Owner {'approved' if approve else 'declined'} the quest \"{q['title']}\""
                         + (f": {note}" if note else "."), importance=3, data={"quest_id": qid, "mission_id": mission_id})
        self.bus.broadcast({"kind": "quests_changed"})
        return self.get_quest(qid)

    def _archive_quest(self, q: dict, why: str) -> str | None:
        """Declined and turned-down ideas get a file in Village Files/Archive (not the Library)."""
        lib = getattr(self.v, "library", None)
        if not lib:
            return None
        sub = "Declined quests" if why.startswith("Declined") else "Turned down by the Overseer"
        body = (f"# {q['title']}\n\n*{why}* ({utcnow()[:10]})\n\n## The idea\n{q['idea']}\n\n## Why it could work\n"
                f"{q.get('why') or ''}\n")
        if q.get("first_steps"):
            body += "\n## Plan\n" + "\n".join(f"- {x}" for x in q["first_steps"]) + "\n"
        if q.get("overseer_notes"):
            body += f"\n## Overseer's notes\n{q['overseer_notes']}\n"
        try:
            rel = lib.write(library_mod.ARCHIVE, q["title"], body, sub=sub)
        except OSError:
            return None
        self.db.execute("UPDATE quests SET archived_file=? WHERE id=?", (rel, q["id"]))
        return rel

    # ------------------------------------------------------------------ memory helpers
    def _recall_for_plan(self, mid: str, instruction: str) -> str:
        mems = self.memory.search(instruction, kinds=("mission", "owner_feedback", "lesson"), limit=3)
        if mems:
            self.bus.publish("memory", f"The {self.title(self.lead())} remembers related earlier work: "
                             + "; ".join(m["title"][:60] for m in mems), importance=2, data={"mission_id": mid})
        return Memory.as_text(mems, 1500)

    def _recall_for_task(self, t: dict, worker: dict, instruction: str) -> str:
        lessons = self.memory.search(f"{t['title']} {t['description']}", kinds=("lesson",), role=worker["role"], limit=3)
        earlier = self.memory.search(f"{instruction} {t['title']}", kinds=("mission",), limit=1)
        return Memory.as_text(lessons + earlier, 1200)

    def _backfill_memory(self) -> None:
        """Vaults from before the memory existed: remember the orders already finished (once)."""
        if self.db.get_kv("settings", "memory_backfilled", False):
            return
        done = {r["mission_id"] for r in self.db.all("SELECT mission_id FROM memories WHERE kind='mission'")}
        n = 0
        for m in self.db.all("SELECT * FROM missions WHERE status='completed' AND report IS NOT NULL"):
            if m["id"] not in done:
                try:
                    self._remember_mission(m, json.loads(m["report"]), quiet=True)
                    n += 1
                except (ValueError, TypeError):
                    pass
        self.db.set_kv("settings", "memory_backfilled", True)
        if n:
            log.info("memory: remembered %d earlier finished orders", n)

    def _remember_mission(self, m, report: dict, quiet: bool = False) -> None:
        plan = json.loads(m["plan"]) if m["plan"] else {}
        text = (f"Order: {m['instruction']}\nPlan: {plan.get('understanding', '')}\n"
                f"Result summary: {report.get('summary', '')}\n"
                f"Caveats: {'; '.join(report.get('caveats', []))}\n"
                f"Final deliverable:\n{P.clip(str(report.get('deliverable', '')), 4000)}")
        self.memory.add("mission", m["instruction"][:150], text, mission_id=m["id"], importance=3)
        if quiet:
            return
        self.bus.publish("memory", f"Saved to the village memory: \"{m['instruction'][:80]}\"", importance=1,
                         data={"mission_id": m["id"]})


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]{4,}", text.lower())]

def _building_name(title: str) -> str:
    """'Freelancer budget template pack' -> 'Freelancer Template House' style names, short enough for a sign."""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]*", title or "") if w.lower() not in
             ("a", "an", "the", "for", "of", "and", "to", "with", "on", "in", "by", "pack", "service", "packs")]
    core = " ".join(w.capitalize() for w in words[:2]) or "Idea"
    return f"{core} House"


def rescue_line(content: str, schema: dict | None) -> dict | None:
    """A talk line that ran past the answer budget arrives as cut-off JSON ({"message": "I think we sh).
    Keep what was said up to the last full sentence instead of throwing the whole line away."""
    props = set((schema or {}).get("properties", {}))
    if "message" not in props or props - {"message", "end_conversation"}:
        return None
    m = re.search(r'"message"\s*:\s*"((?:[^"\\]|\\.)*)', content or "", re.S)
    if not m:
        return None
    text = m.group(1)
    try:
        text = json.loads('"' + text.rstrip("\\") + '"')
    except ValueError:
        text = text.replace('\\"', '"').replace("\\n", " ")
    end = max(text.rfind(". "), text.rfind("! "), text.rfind("? "), text.rfind("."), text.rfind("?"), text.rfind("!"))
    text = text[:end + 1].strip() if end > 20 else ""
    return {"message": text, "end_conversation": False} if len(text) > 20 else None


def too_similar(a: str, b: str, limit: float = 0.6) -> bool:
    wa, wb = set(_words(a)), set(_words(b))
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) > limit


def clean_line(text: str, names: list[str]) -> str:
    t = text.strip().strip('"').strip()
    for n in names + [n.split()[0] for n in names]:
        if t.lower().startswith(n.lower() + ":"):
            t = t[len(n) + 1:].strip()
    t = re.sub(r"^\*[^*]{0,60}\*\s*", "", t)          # drop a leading *stage direction*
    t = re.sub(r"\s*\(?\bend[_ ]conversation\b\s*[:=]\s*(true|false)\)?\.?\s*$", "", t, flags=re.I)  # leaked field
    if len(t) > 400:                                     # cut at a sentence end, not mid-word
        cut = t[:400]
        t = cut[:max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? ")) + 1] or cut
    return t.strip()
