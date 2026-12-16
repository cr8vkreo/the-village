"""The night shift. While most of the village sleeps (no AI use: the PC gets a break), a few stay up:

  - the Overseer, on the strongest model, with the PC to itself:
      * the nightly review: what happened today, the best idea, what to do better, tomorrow's direction
        (saved to Finished Work/Night Reports and given to the village in the morning);
      * one detailed plan a night for an idea you approved;
  - the night owl (the villager with the "eyes": a model that can see images): reads the pictures in
    the Village Files and writes what's in them, so everyone can search for them;
  - and at midnight the village does its books (see economy.py) and decides who keeps an AI brain.
Each job runs at most once a night."""
from __future__ import annotations

import base64
import logging
from pathlib import Path

from ..db import utcnow
from ..sim.engine import is_night
from ..sim.states import Priority
from . import focus as focus_mod

log = logging.getLogger("vault.night")
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

REVIEW_SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string", "description": "What happened today, in 3-5 sentences."},
    "best_idea": {"type": "string", "description": "The most promising idea today and why (or empty)."},
    "improve": {"type": "string", "description": "What the village should do better tomorrow."},
    "direction": {"type": "string", "description": "Tomorrow's focus for the villagers, 1-2 sentences."},
    "standouts": {"type": "array", "items": {"type": "string"}, "description": "Names of villagers who did well."},
}, "required": ["summary", "best_idea", "improve", "direction", "standouts"]}

PLAN_SCHEMA = {"type": "object", "properties": {
    "plan": {"type": "string", "description": "A practical step-by-step plan in markdown: goal, first week, "
                                              "what to make first, costs, risks, how to know it works."}},
    "required": ["plan"]}

VISION_SCHEMA = {"type": "object", "properties": {
    "description": {"type": "string", "description": "What the image shows, 2-4 sentences."},
    "text_in_image": {"type": "string", "description": "Any readable text in it, or empty."},
    "tags": {"type": "array", "items": {"type": "string"}}}, "required": ["description", "tags"]}


class NightShift:
    def __init__(self, jobs):
        self.j = jobs
        self.w = jobs.w
        self.v = jobs.v
        self.db = jobs.db
        self.bus = jobs.bus

    def _night_key(self) -> int:
        """The night belongs to the day it started on (a night from 22:00 Day 3 to 06:30 Day 4 is night 3)."""
        m = self.w.engine.clock.minutes
        return int((m - 6.5 * 60) // 1440)

    def _done(self, job: str) -> bool:
        return (self.db.get_kv("world_state", "night_done", {}) or {}).get(job) == self._night_key()

    def _mark(self, job: str) -> None:
        d = self.db.get_kv("world_state", "night_done", {}) or {}
        d[job] = self._night_key()
        self.db.set_kv("world_state", "night_done", d)

    # ---- who stays up
    def vision_agent(self) -> dict | None:
        chars = self.w.chars()
        chosen = self.db.get_kv("settings", "vision_agent", None)
        if chosen in chars:
            return chars[chosen]
        return next((c for c in chars.values() if c["role"] == "archivist"), None)

    def vision_model(self) -> str | None:
        """A model on this PC that can see images (from Ollama's capability list)."""
        chosen = self.v.models().get("vision")
        if chosen:
            return chosen
        caps = self.w._caps
        # best eyes first: at night the graphics card is free for a mid-size model
        preferred = ["gemma4:e4b", "gemma4:e2b", "qwen3.5:9b", "gemma4:12b-it-qat", "qwen3.5:4b", "qwen3.5:2b"]
        for m in preferred + [self.v.models().get("worker"), self.v.models().get("overseer")] + sorted(self.w._installed):
            if m and m in self.w._installed and "vision" in caps.get(m, []):
                return m
        return None

    def tick(self) -> None:
        eng = self.w.engine
        night = is_night(eng.clock.minute_of_day)
        owls = set()
        if night:
            va = self.vision_agent()
            if va:
                owls.add(va["id"])
            owls |= set(self.w.worker_task)            # anyone in the middle of real work keeps going
        eng.night_owls = owls
        if not night or self.v.gateway.paused:
            return
        running = self.w.running
        hour = eng.clock.minute_of_day / 60
        import datetime as _dt
        if _dt.date.today().weekday() == 6 and not self._done("digest") and hour >= 23:
            self._mark("digest")                       # Sunday night: a fresh digest for Claude
            desk = getattr(self.v, "claude_desk", None)
            if desk:
                self.w._spawn("night:digest", __import__("asyncio").to_thread(desk.export))
        if not self._done("books") and (hour < 6.5 or hour >= 23.9):
            self._mark("books")
            econ = getattr(self.v, "economy", None)
            if econ:
                econ.nightly()
            roster = getattr(self.v, "roster", None)
            if roster:
                roster.nightly()
        if not self._done("review") and "night:review" not in running and (hour >= 22.5 or hour < 5):
            self.w._spawn("night:review", self.review())
        elif self._done("review") and not self._done("plan") and "night:plan" not in running:
            self.w._spawn("night:plan", self.plan_one())
        if not self._done("vision") and "night:vision" not in running:
            self.w._spawn("night:vision", self.look_at_images())
        elif self._done("review") and not self._done("images") and "night:images" not in running:
            self.w._spawn("night:images", self.draw_ideas())

    # ---- the Overseer's nightly review
    async def review(self) -> None:
        self._mark("review")
        ov = self.w.overseer()
        if not ov:
            return
        since = self.db.get_kv("world_state", "last_review_at", "")
        ideas = self.db.all("SELECT title, idea, status, overseer_score FROM quests WHERE created_at > ? "
                            "ORDER BY created_at", (since,))
        talks = self.db.all("SELECT topic, outcome FROM conversations WHERE ended_at > ? AND outcome IS NOT NULL "
                            "ORDER BY ended_at DESC LIMIT 12", (since,))
        events = self.db.all("SELECT summary FROM events WHERE ts > ? AND importance >= 3 ORDER BY ts DESC LIMIT 40",
                             (since,)) if since else []
        focus = self.w.focus()
        boss = focus_mod.owner(focus)
        text = ("Ideas today:\n" + "\n".join(f"- {r['title']} [{r['status']}, score {r['overseer_score']}]: "
                                             f"{r['idea'][:200]}" for r in ideas) +
                "\n\nTalks:\n" + "\n".join(f"- {r['topic'][:80]}: {(r['outcome'] or '')[:300]}" for r in talks) +
                "\n\nNotable events:\n" + "\n".join(f"- {r['summary'][:200]}" for r in events))[:9000]
        self.w.direct(ov["id"], "night:review", "overseer", "working", "Night review: going through the day",
                      "night shift", int(Priority.HIGH_ASSIGNMENT))
        try:
            r = await self.w.ask(speaker=ov, schema=REVIEW_SCHEMA, priority=int(Priority.HIGH_ASSIGNMENT),
                                 purpose="night-review", temperature=0.3, max_tokens=900,
                                 prompt=f"It's night; the village sleeps. Review the day for {boss}. Their goal: "
                                        f"{focus_mod.text(focus, focus['topic'])}\n\n{text or 'A quiet day.'}")
        except Exception as e:  # noqa: BLE001
            log.info("night review failed: %s", e)
            return
        finally:
            self.w.release(ov["id"], "night:review")
        day = self.w.engine.clock.day
        body = (f"# Night report, Day {day}\n\n## The day\n{r.get('summary', '')}\n\n## Best idea\n"
                f"{r.get('best_idea', '')}\n\n## Do better tomorrow\n{r.get('improve', '')}\n\n## Tomorrow's direction\n"
                f"{r.get('direction', '')}\n\nStandouts: {', '.join(r.get('standouts') or []) or 'none'}\n")
        lib = self.v.library
        path = lib.write("Finished Work", f"Night report Day {day}", body, sub="Night Reports")
        if r.get("direction"):
            self.db.set_kv("settings", "overseer_direction", str(r["direction"])[:400])
        self.db.set_kv("world_state", "last_review_at", utcnow())
        econ = getattr(self.v, "economy", None)
        if econ:
            econ.reward_standouts(r.get("standouts") or [])
        self.bus.publish("night", f"Night shift: the Overseer reviewed the day. {str(r.get('direction', ''))[:200]}",
                         actor_id=ov["id"], importance=3, data={"file": path})

    # ---- a detailed plan for one approved idea
    async def plan_one(self) -> None:
        self._mark("plan")
        ov = self.w.overseer()
        done = set(self.db.get_kv("world_state", "planned_quests", []) or [])
        q = next((r for r in self.db.all("SELECT id, title, idea, why FROM quests WHERE status IN ('approved','done') "
                                         "ORDER BY decided_at DESC") if r["id"] not in done), None)
        if not ov or not q:
            return
        self.w.direct(ov["id"], "night:plan", "overseer", "working", f"Night shift: planning \"{q['title']}\""[:90],
                      "night shift", int(Priority.HIGH_ASSIGNMENT))
        try:
            r = await self.w.ask(speaker=ov, schema=PLAN_SCHEMA, priority=int(Priority.HIGH_ASSIGNMENT),
                                 purpose="night-plan", temperature=0.3, max_tokens=1400,
                                 prompt=f"Write a practical plan for this approved idea.\nTitle: {q['title']}\n"
                                        f"Idea: {q['idea']}\nWhy: {q['why']}\nOwner's notes: "
                                        f"{self.v.library.owner_context(600)}")
        except Exception as e:  # noqa: BLE001
            log.info("night plan failed: %s", e)
            return
        finally:
            self.w.release(ov["id"], "night:plan")
        path = self.v.library.write("Finished Work", f"Plan - {q['title']}", f"# Plan: {q['title']}\n\n{r.get('plan', '')}",
                                    sub="Plans")
        done.add(q["id"])
        self.db.set_kv("world_state", "planned_quests", sorted(done))
        self.bus.publish("night", f"Night shift: the Overseer wrote a plan for \"{q['title']}\" ({path}).",
                         actor_id=ov["id"], importance=3, data={"file": path})

    # ---- the night owl draws the best idea (ComfyUI), or writes the picture prompts for later
    async def draw_ideas(self) -> None:
        import asyncio
        self._mark("images")
        agent = self.vision_agent()
        tools = getattr(self.v, "tools", None)
        q = self.db.one("SELECT title, idea FROM quests WHERE status IN ('pending','approved','done') "
                        "ORDER BY overseer_score DESC, created_at DESC LIMIT 1")
        if not agent or not tools or not q or not tools.allowed(agent, "image_gen"):
            return
        prompt = (f"Clean concept illustration for a small online business idea: {q['title']}. {q['idea'][:300]} "
                  "Bright, friendly, flat design, no text.")
        if await asyncio.to_thread(tools.comfy_available):
            try:
                rel = await asyncio.to_thread(tools.image_gen, agent, prompt)
                self.bus.publish("night", f"{agent['name'].split()[0]} drew a picture for \"{q['title']}\" ({rel}).",
                                 actor_id=agent["id"], importance=3, data={"file": rel})
                return
            except Exception as e:  # noqa: BLE001
                log.info("image generation failed: %s", e)
        tools.workshop_write(agent, f"Picture idea - {q['title'][:50]}",
                             f"# Picture idea for \"{q['title']}\"\n\nPrompt (for an image app such as ComfyUI):\n\n"
                             f"{prompt}\n\n(No image app is running on this PC, so this is the prompt for later.)\n")

    # ---- the night owl reads the pictures
    async def look_at_images(self, limit: int = 4) -> int:
        self._mark("vision")
        agent, model = self.vision_agent(), self.vision_model()
        if not agent or not model:
            return 0
        lib = self.v.library
        seen = self.db.get_kv("world_state", "images_seen", {}) or {}
        root = Path(lib.root)
        todo = [p for p in sorted(root.rglob("*")) if p.suffix.lower() in IMAGE_TYPES and p.is_file()
                and "Archive" not in p.parts and seen.get(lib.rel(p)) != p.stat().st_mtime][:limit]
        n = 0
        for p in todo:
            if p.stat().st_size > 8 * 1024 * 1024:
                continue
            try:
                img = base64.b64encode(p.read_bytes()).decode()
                r = await self.w.ask_image(agent, model, img, VISION_SCHEMA,
                                           "Describe this picture from the owner's files so it can be found later.")
            except Exception as e:  # noqa: BLE001
                log.info("couldn't read image %s: %s", p, e)
                continue
            rel = lib.rel(p)
            seen[rel] = p.stat().st_mtime
            self.db.set_kv("world_state", "images_seen", seen)
            note = (f"# Picture: {p.name}\n\nFile: {rel}\n\n{r.get('description', '')}\n\n"
                    + (f"Text in the picture: {r['text_in_image']}\n\n" if r.get("text_in_image") else "")
                    + f"Tags: {', '.join(r.get('tags') or [])}\n")
            lib.write("Finished Work", f"Picture notes - {p.stem}", note, sub="Picture Notes")
            n += 1
            self.bus.publish("night", f"{agent['name'].split()[0]} looked at \"{p.name}\": "
                             f"{str(r.get('description', ''))[:160]}", actor_id=agent["id"], importance=2)
        return n
