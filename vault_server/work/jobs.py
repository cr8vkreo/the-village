"""Village routines beyond talking: the receptionist's desk, solo research trips to the Library, and the
evening meeting where the day's ideas reach the Overseer.

All of them only read the owner's files, move Inbox files into the Library, and write into
Finished Work / Archive. Every AI request goes through the same gateway (hard limit of 2 at once),
and residents still only ever talk in pairs.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from ..db import utcnow
from ..inference.ollama_client import OllamaError, OllamaUnavailable
from ..sim.states import CharState, Priority
from . import focus as focus_mod
from . import library as library_mod
from . import prompts as P

log = logging.getLogger("vault.jobs")

SCAN_EVERY = 30.0          # seconds between looks at the Village Files folder
REVIEW_EVERY = 900          # the receptionist reviews one Library file every 15 minutes
TRIP_GAP = 150.0           # seconds between two research trips
ACKS = ["Thanks, I'll pass that on.", "Got it, that's going to the Overseer.", "Good one. Noted for tonight.",
        "Noted. I'll put it in front of the Overseer.", "Thanks. That one's on the list."]


class VillageJobs:
    def __init__(self, work):
        self.w = work
        self.v = work.v
        self.db = work.db
        self.bus = work.bus
        self.last_trip = 0.0
        self.desk_cooldown = 0.0

    @property
    def lib(self):
        return getattr(self.v, "library", None)

    # ------------------------------------------------------------------ called by the scheduler every second
    _night = None

    @property
    def night(self):
        if self._night is None:
            from .night import NightShift
            self._night = NightShift(self)
        return self._night

    _desk_checked = 0.0

    def tick(self) -> None:
        if not self.lib:
            return
        self.night.tick()
        desk = getattr(self.v, "claude_desk", None)
        if desk and time.time() - self._desk_checked > 60 and "claude:desk" not in self.w.running:
            self._desk_checked = time.time()
            self.w._spawn("claude:desk", asyncio.to_thread(desk.take_in_guides))
        now = time.time()
        running = self.w.running
        if now - self.lib.last_scan > SCAN_EVERY and "files:scan" not in running:
            self.lib.last_scan = now
            self.w._spawn("files:scan", self._scan())
        rec = self.receptionist()
        if rec and "files:desk" not in running and now > self.desk_cooldown and not self.v.gateway.paused:
            if self.lib.inbox_files() or self.lib.needs_summary(1):
                self.w._spawn("files:desk", self._desk(rec))
            elif now > self.review_cooldown and "files:review" not in running:
                self.review_cooldown = now + REVIEW_EVERY
                self.w._spawn("files:review", self._review(rec))
        focus = self.w.focus()
        hour = (self.w.engine.clock.minutes % 1440) / 60
        day = int(self.w.engine.clock.minutes // 1440) + 1
        if hour >= int(focus.get("meeting_hour", 18)) and hour < 22 and "meeting" not in running \
                and self.db.get_kv("settings", "last_meeting_day", 0) != day:
            self.w._spawn("meeting", self.meeting(day))
            return
        if focus.get("library_trips", True) and 7 <= hour < int(focus.get("meeting_hour", 18)) \
                and not any(k.startswith("trip:") for k in running) and now - self.last_trip > TRIP_GAP:
            self._maybe_trip()

    async def _scan(self) -> None:
        try:
            r = await asyncio.to_thread(self.lib.scan)
            if r["added"] or r["changed"]:
                self.bus.broadcast({"kind": "files_changed"})
        except OSError as e:
            log.info("Village Files scan failed: %s", e)

    def owner_notes(self, chars: int = 900) -> str:
        """What the owner has said about himself (files) and announced to the village."""
        god = getattr(self.v, "god", None)
        said = god.declarations() if god else ""
        rules = self.w.owner_rules()
        head = ("The owner's rules: " + "; ".join(rules) + "\n") if rules else ""
        return (head + (f"Announced to the whole village: {said}\n" if said else "")
                + self.lib.owner_context(chars)).strip()

    def receptionist(self) -> dict | None:
        chars = self.w.chars()
        for role in ("receptionist", "archivist"):
            for c in chars.values():
                if c["role"] == role and not c["is_overseer"]:
                    return c
        return None

    def _free(self, cid: str) -> bool:
        return self.w._free_for_talk(cid, self.w.chars())

    # ------------------------------------------------------------------ the receptionist's desk
    async def _desk(self, rec: dict) -> None:
        if not self._free(rec["id"]):
            self.desk_cooldown = time.time() + 20
            return
        key = "desk:" + uuid.uuid4().hex[:6]
        first = rec["name"].split()[0]
        self.w.direct(rec["id"], key, "research", CharState.WORKING, "At the Library front desk, filing new files",
                      "new files in the Inbox", int(Priority.ROUTINE))
        owner = self.lib.owner_context(600)
        try:
            for src in self.lib.inbox_files()[:3]:
                text, problem = await asyncio.to_thread(library_mod.extract_text, src)
                if problem or not text.strip():
                    rel = self.lib.file_from_inbox(src, "Unsorted")
                    self.bus.publish("files", f"{first} filed \"{src.name}\" in Library/Unsorted. "
                                     f"{problem or 'It looks empty.'}", actor_id=rec["id"], importance=3,
                                     data={"file": rel})
                    continue
                r = await self.w.ask(speaker=rec, prompt=P.file_prompt(src.name, text, self.lib.categories(), owner),
                                     schema=P.FILE_SCHEMA, priority=int(Priority.ROUTINE), purpose="file-inbox",
                                     temperature=0.2, max_tokens=400)
                rel = self.lib.file_from_inbox(src, str(r.get("category") or "General"), str(r.get("title") or "") or None)
                doc = self.db.one("SELECT id FROM documents WHERE path=?", (rel,))
                if doc:
                    self.lib.set_summary(doc["id"], str(r.get("summary", "")), list(r.get("tags") or []))
                self.bus.publish("files", f"{first} filed \"{src.name}\" as Library/{rel.split('/', 1)[1]}. "
                                 f"{str(r.get('summary', ''))[:180]}", actor_id=rec["id"], importance=3,
                                 data={"file": rel})
            for d in self.lib.needs_summary(2):
                r = await self.w.ask(speaker=rec, prompt=P.summary_prompt(d["title"], d["folder"], d["body"] or ""),
                                     schema=P.FILE_SCHEMA, priority=int(Priority.ROUTINE), purpose="file-summary",
                                     temperature=0.2, max_tokens=400)
                self.lib.set_summary(d["id"], str(r.get("summary", "")), list(r.get("tags") or []))
                self.bus.publish("files", f"{first} read \"{d['title']}\" ({d['folder']}) and added it to the index.",
                                 actor_id=rec["id"], importance=2)
            self.bus.broadcast({"kind": "files_changed"})
        except (OllamaUnavailable, OllamaError) as e:
            self.desk_cooldown = time.time() + 120
            log.info("desk paused: %s", e)
        except Exception as e:  # noqa: BLE001
            self.desk_cooldown = time.time() + 300
            self.bus.publish("files", f"{first} couldn't file something: {e}", actor_id=rec["id"], importance=3)
        finally:
            self.w.release(rec["id"], key)

    # ------------------------------------------------------------------ is everything in the Library still useful?
    review_cooldown = 0.0
    RELEVANCE_SCHEMA = {"type": "object", "properties": {
        "relevance": {"type": "integer", "minimum": 1, "maximum": 5,
                      "description": "5 = very useful for the owner's goals, 1 = has nothing to do with them"},
        "reason": {"type": "string", "description": "One sentence: why."}}, "required": ["relevance", "reason"]}

    async def _review(self, rec: dict) -> None:
        """The receptionist re-reads one Library file now and then. If it seems irrelevant to what the owner
        wants, she ASKS him (a decision card) before moving it to the Archive. Nothing moves without a yes."""
        god = getattr(self.v, "god", None)
        if not god or not self._free(rec["id"]) or not self.w._idle_talk_allowed_for_trip():
            return
        checked = set(self.db.get_kv("world_state", "relevance_checked", []) or [])
        d = next((r for r in self.db.all("SELECT id, title, summary, substr(body, 1, 1500) AS body, path FROM "
                                         "documents WHERE folder='Library' AND summary IS NOT NULL ORDER BY added_at")
                  if r["id"] not in checked), None)
        if not d:
            return
        checked.add(d["id"])
        self.db.set_kv("world_state", "relevance_checked", sorted(checked)[-2000:])
        focus = self.w.focus()
        goals = focus_mod.text(focus, focus["topic"])
        try:
            r = await self.w.ask(speaker=rec, schema=self.RELEVANCE_SCHEMA, priority=int(Priority.IDLE),
                                 purpose="file-review", temperature=0.2, max_tokens=200,
                                 prompt=f"You keep the owner's Library tidy. The owner's goals: {goals}\n"
                                        f"What the owner says about himself: {self.lib.owner_context(500)}\n"
                                        f"File: {d['path']}\nSummary: {d['summary']}\nStart: {d['body'][:800]}\n"
                                        "How relevant is this file to what the owner wants? Be fair: background "
                                        "knowledge, his own business files and anything he might reuse are relevant.")
        except Exception:  # noqa: BLE001
            return
        if int(r.get("relevance") or 5) <= 2:
            god.propose_retire(rec, d, str(r.get("reason", "")))

    # ------------------------------------------------------------------ solo research trips
    def _maybe_trip(self) -> None:
        if not self.w._idle_talk_allowed_for_trip():
            return
        n = self.db.one("SELECT COUNT(*) n FROM documents WHERE folder IN ('Library','My Businesses','Finished Work') "
                        "AND length(COALESCE(body,'')) > 0")["n"]
        if not n:
            return
        chars = self.w.chars()
        rec = self.receptionist()
        free = [c for cid, c in chars.items() if self._free(cid) and (not rec or cid != rec["id"])]
        if not free:
            return
        self.last_trip = time.time()
        tools = getattr(self.v, "tools", None)
        online = [c for c in free if tools and tools.allowed(c, "web_search") and tools.allowed(c, "web_fetch")]
        if online and self.w.rng.random() < 0.4:          # sometimes a trip onto the web instead of the Library
            c = self.w.rng.choice(online)
            self.w._spawn("trip:" + c["id"], self.web_trip(c))
            return
        c = self.w.rng.choice(free)
        self.w._spawn("trip:" + c["id"], self.trip(c))

    async def trip(self, c: dict) -> dict | None:
        key = "trip:" + uuid.uuid4().hex[:6]
        first = c["name"].split()[0]
        focus = self.w.focus()
        topic = focus_mod.text(focus, focus["topic"])
        self.w.direct(c["id"], key, "research", CharState.RESEARCHING, "On a research trip in the Library",
                      "free time: off to the Library", int(Priority.ROUTINE))
        try:
            plan = await self.w.ask(speaker=c, prompt=P.trip_plan_prompt(
                c, topic, self.owner_notes(800), self.w._quest_digest(8),
                ", ".join(self.lib.categories()[:20])), schema=P.TRIP_PLAN_SCHEMA, priority=int(Priority.ROUTINE),
                purpose="trip-plan", temperature=0.7, max_tokens=250)
            looking = str(plan.get("looking_for", "ideas"))[:200]
            self.w.update_directive(c["id"], activity=f"In the Library, looking for: {looking}"[:90])
            words = " ".join(str(x) for x in (plan.get("search_words") or [])) or looking
            found = self.lib.search(words, 4)
            if not found:
                self.w.memory.add("idea", f"Library trip: nothing on {looking[:60]}",
                                  f"Searched the Library for {words}; found nothing useful.", character_id=c["id"])
                self.bus.publish("trip", f"{first} searched the Library for \"{looking}\" and found nothing on it.",
                                 actor_id=c["id"], importance=2)
                return None
            excerpts = []
            for d in found:
                full = self.lib.read(d["id"], 1800) or {}
                excerpts.append(f"File: {d['path']}\n" + (f"Summary: {d['summary']}\n" if d.get("summary") else "")
                                + (full.get("body") or d.get("snippet") or ""))
            res = await self.w.ask(speaker=c, prompt=P.trip_result_prompt(c, looking, "\n\n---\n".join(excerpts),
                                                                         focus_mod.owner(focus), topic),
                                   schema=P.TRIP_RESULT_SCHEMA, priority=int(Priority.ROUTINE), purpose="trip-ideas",
                                   temperature=0.5, max_tokens=900)
            ideas = [i for i in (res.get("ideas") or []) if isinstance(i, dict)][:2]
            sources = ", ".join(d["path"] for d in found)
            self.w.memory.add("idea", f"Library trip: {looking[:80]}",
                              f"{res.get('findings', '')} Files read: {sources}. Ideas: "
                              + "; ".join(i.get("title", "") for i in ideas), character_id=c["id"], importance=2)
            stored = [self.w.store_idea(i.get("title", ""), i.get("idea", ""),
                                        f"{i.get('why', '')} (Source: {i.get('source') or sources})",
                                        ([f"First version: {i['first_deliverable']}"] if i.get("doable_now")
                                         and i.get("first_deliverable") else []), [], [c], None,
                                        how=f"came back from the Library with")
                      for i in ideas]
            stored = [q for q in stored if q]
            god = getattr(self.v, "god", None)
            if god and stored:
                god.on_trip_find(c, stored[0])
            if res.get("question_for_owner"):
                self.w._maybe_question(res, [c], None)
            self.bus.publish("trip", f"{first} came back from the Library: {str(res.get('findings', ''))[:220]}"
                             + (f" ({len(stored)} new idea{'s' if len(stored) != 1 else ''} for tonight)" if stored
                                else ""), actor_id=c["id"], importance=3 if stored else 2)
            return res
        except (OllamaUnavailable, OllamaError) as e:
            log.info("trip cut short: %s", e)
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("trip failed: %r", e)
            return None
        finally:
            self.w.release(c["id"], key)

    async def web_trip(self, c: dict) -> dict | None:
        """Research on the web: search, read two pages (as plain text, nothing runs or downloads), come back
        with ideas. Same as a Library trip otherwise. The notes go in their workshop folder."""
        key = "trip:" + uuid.uuid4().hex[:6]
        first = c["name"].split()[0]
        focus = self.w.focus()
        topic = focus_mod.text(focus, focus["topic"])
        tools = self.v.tools
        self.w.direct(c["id"], key, "research", CharState.RESEARCHING, "Researching online in the Library",
                      "free time: a web research trip", int(Priority.ROUTINE))
        try:
            plan = await self.w.ask(speaker=c, prompt=P.trip_plan_prompt(
                c, topic, self.owner_notes(800), self.w._quest_digest(8), "the web"), schema=P.TRIP_PLAN_SCHEMA,
                priority=int(Priority.ROUTINE), purpose="trip-plan", temperature=0.7, max_tokens=250)
            looking = str(plan.get("looking_for", "ideas"))[:200]
            words = " ".join(str(x) for x in (plan.get("search_words") or [])) or looking
            self.w.update_directive(c["id"], activity=f"Searching the web for: {looking}"[:90])
            results = await asyncio.to_thread(tools.web_search, c, words, 5)
            pages = []
            for r in results[:4]:
                if len(pages) >= 2:
                    break
                try:
                    pages.append(await asyncio.to_thread(tools.web_fetch, c, r["url"], 2500))
                except Exception:  # noqa: BLE001  (refused or unreachable: try the next one)
                    continue
            if not pages:
                self.bus.publish("trip", f"{first} searched the web for \"{looking}\" but couldn't read anything "
                                 "useful.", actor_id=c["id"], importance=2)
                return None
            excerpts = "\n\n---\n".join(f"Web page: {p['title']} ({p['url']})\n{p['text']}" for p in pages)
            res = await self.w.ask(speaker=c, prompt=P.trip_result_prompt(c, looking, excerpts, focus_mod.owner(focus),
                                                                        topic),
                                   schema=P.TRIP_RESULT_SCHEMA, priority=int(Priority.ROUTINE), purpose="trip-ideas",
                                   temperature=0.5, max_tokens=900)
            sources = ", ".join(p["url"] for p in pages)
            tools.workshop_write(c, f"Web research - {looking[:50]}",
                                 f"# {looking}\n\nSearched: {words}\nRead: {sources}\n\n{res.get('findings', '')}\n")
            ideas = [i for i in (res.get("ideas") or []) if isinstance(i, dict)][:2]
            stored = [q for q in (self.w.store_idea(i.get("title", ""), i.get("idea", ""),
                                                    f"{i.get('why', '')} (Source: {i.get('source') or sources})", [],
                                                    [], [c], None, how="came back from the web with")
                                  for i in ideas) if q]
            self.bus.publish("trip", f"{first} came back from a web research trip: {str(res.get('findings', ''))[:200]}",
                             actor_id=c["id"], importance=3 if stored else 2)
            return res
        except Exception as e:  # noqa: BLE001
            log.info("web trip failed: %r", e)
            return None
        finally:
            self.w.release(c["id"], key)

    # ------------------------------------------------------------------ the evening meeting
    def _today_for(self, cid: str) -> str:
        since = utcnow()[:10]
        rows = self.db.all("SELECT title, text FROM memories WHERE character_id=? AND created_at >= ? "
                           "ORDER BY created_at DESC LIMIT 6", (cid, since))
        return "\n".join(f"- {r['title']}: {r['text'][:220]}" for r in rows)

    async def _say_pair(self, a: dict, b: dict, topic: str, lines: list[tuple[dict, str]], room: str) -> str:
        """Record a short two-person exchange (always two people) and show the speech bubbles."""
        cid = "c" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO conversations(id, kind, topic, reason, room_id, participants, status, started_at, "
                        "ended_at, end_reason) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (cid, "meeting", topic, "evening meeting", room, json.dumps([a["id"], b["id"]]), "ended",
                         utcnow(), utcnow(), "reported"))
        for who, text in lines:
            self.w._say(cid, who, text, room, "meeting")
            await asyncio.sleep(2.5)
        return cid

    def _merge_duplicates(self, items: list[dict]) -> list[dict]:
        """Near-identical ideas (same words in the title and idea) are merged before the meeting: the newest
        version goes to the Overseer, the others are archived as duplicates. Keeps the meeting short."""
        import re as _re
        words = lambda q: set(_re.findall(r"[a-z]{4,}", f"{q['title']} {q['idea']}".lower()))
        kept: list[dict] = []
        for q in sorted(items, key=lambda q: q.get("created_at", ""), reverse=True):
            w = words(q)
            twin = next((k for k in kept if w and len(w & words(k)) / max(1, len(w | words(k))) > 0.45), None)
            if twin:
                self.db.execute("UPDATE quests SET status='turned_down', team_feedback=? WHERE id=?",
                                (f"Merged: a duplicate of \"{twin['title']}\".", q["id"]))
            else:
                kept.append(q)
        if len(kept) < len(items):
            self.bus.publish("quest", f"{len(items) - len(kept)} near-duplicate ideas were merged before the meeting.",
                             importance=2)
        keep_ids = {k["id"] for k in kept}
        return [q for q in items if q["id"] in keep_ids][-12:]   # at most 12 a night (the rest wait for tomorrow)

    async def meeting(self, day: int, force: bool = False) -> dict | None:
        self.db.set_kv("settings", "last_meeting_day", day)
        chars = self.w.chars()
        ov = self.w.overseer()
        collector = next((c for c in chars.values() if c["role"] == "supervisor"), None)
        items = [self.w.get_quest(r["id"]) for r in self.db.all(
            "SELECT id FROM quests WHERE status='collected' ORDER BY created_at")]
        items = self._merge_duplicates(items)
        room = "comms"
        npcs = self.w.npcs()
        attendees = [c for cid, c in chars.items() if not c["is_overseer"] and c.get("role") != "child"
                     and cid not in self.w.worker_task and cid not in self.w.directives and cid not in npcs]
        if collector and collector not in attendees:
            collector = None
        collector = collector or (attendees[0] if attendees else None)
        if not ov or not collector:
            return None
        key = f"meeting:{day}"
        self.bus.publish("meeting", f"Evening meeting in the Town Square: {collector['name'].split()[0]} collects "
                         f"today's ideas ({len(items)} so far) for the Overseer.", importance=3)
        for c in attendees + [ov]:
            self.w.direct(c["id"], key, room, CharState.SOCIALIZING, "At the evening meeting", "evening meeting",
                          int(Priority.IMPORTANT_COMMUNICATION))
        reports = []
        try:
            await asyncio.sleep(8)          # give everyone a moment to walk over
            # 1) each resident tells the collector their best idea of the day: one pair at a time
            for c in attendees:
                if c["id"] == collector["id"]:
                    continue
                ans = await self.w.ask(speaker=c, prompt=P.meeting_report_prompt(c, self._today_for(c["id"])),
                                       schema=P.TURN_SCHEMA, priority=int(Priority.IMPORTANT_COMMUNICATION),
                                       purpose="meeting-report", temperature=0.6, max_tokens=260)
                line = P.clip(str(ans.get("message", "")).strip(), 400)
                if not line:
                    continue
                reports.append(f"- {c['name']}: {line}")
                await self._say_pair(c, collector, "Best idea of the day",
                                     [(c, line), (collector, self.w.rng.choice(ACKS))], room)
            # 2) the collector hands everything to the Overseer
            summary_line = (f"Here's today: {len(items)} idea{'s' if len(items) != 1 else ''} the residents agreed on"
                            + (": " + "; ".join(q["title"] for q in items[:6]) if items else "")
                            + f", plus {len(reports)} report{'s' if len(reports) != 1 else ''} from tonight.")
            await self._say_pair(collector, ov, "Today's ideas for the Overseer",
                                 [(collector, summary_line), (ov, "Thank you. I'll go through all of it and write "
                                                                  "the brief for the owner.")], room)
        except (OllamaUnavailable, OllamaError) as e:
            log.info("meeting cut short: %s", e)
        finally:
            for c in attendees:
                self.w.release(c["id"], key)
        # 3) the Overseer works through the day in one go (the one time his big model is needed)
        if not items and not reports:
            self.w.release(ov["id"], key)
            self.bus.publish("meeting", "Quiet day: no new ideas for the Overseer tonight.", importance=2)
            return None
        self.w.direct(ov["id"], key, ov["work_room"], CharState.WORKING, "Writing the daily brief for the owner",
                      "after the evening meeting", int(Priority.HIGH_ASSIGNMENT))
        try:
            focus = self.w.focus()
            for q in items:
                q["by"] = " and ".join(chars.get(i, {}).get("name", i) for i in q["proposed_by"])
            brief = await self.w.ask(speaker=ov, prompt=P.brief_prompt(
                day, items, "\n".join(reports), self.w._quest_digest(10), focus, self.owner_notes(900),
                self.w.owner_answers_digest(5)), schema=P.BRIEF_SCHEMA, priority=int(Priority.HIGH_ASSIGNMENT),
                purpose=f"daily-brief:{day}", temperature=0.3, max_tokens=2200)
        except Exception as e:  # noqa: BLE001
            self.w.release(ov["id"], key)
            self.bus.publish("meeting", f"The Overseer couldn't finish tonight's brief ({e}). The ideas wait for "
                             "the next meeting.", importance=4)
            return None
        try:
            return self._apply_brief(day, brief, items, reports, ov)
        finally:
            self.w.release(ov["id"], key)

    def _apply_brief(self, day: int, brief: dict, items: list[dict], reports: list[str], ov: dict) -> dict:
        provider, model = self.w.brain(ov)
        from ..inference import brains
        reviewer = f"{ov['name']} ({brains.LABELS.get(provider, provider)}: {model}), daily brief day {day}"
        decisions = {str(d.get("id", "")).strip("[] "): d for d in (brief.get("decisions") or []) if isinstance(d, dict)}
        forwarded, turned = [], []
        for q in items:
            d = decisions.get(q["id"])
            if not d:
                continue          # not decided tonight: stays in the pool for the next meeting
            (forwarded if self.w._apply_review(q, d, reviewer) else turned).append((q, d))
        boss = focus_mod.owner(self.w.focus())
        md = [f"# Daily brief: day {day}", f"*By {ov['name']}, {utcnow()[:16].replace('T', ' ')} UTC*", "",
              f"**{brief.get('headline', '')}**", ""]
        if brief.get("conclusions"):
            md += ["## What today adds up to"] + [f"- {x}" for x in brief["conclusions"]] + [""]
        if forwarded:
            md += [f"## Recommended to {boss} (on the quest board)"]
            for q, d in forwarded:
                md += [f"### {d.get('title') or q['title']} ({d.get('score', '?')}/5)", d.get("notes_for_owner", ""),
                       ""] + [f"1. {s}" for s in (d.get("plan_steps") or [])] + [""]
        if turned:
            md += ["## Turned down"] + [f"- **{q['title']}**: {d.get('feedback_to_team', '')}" for q, d in turned] + [""]
        if reports:
            md += ["## What the residents said tonight"] + reports + [""]
        if brief.get("tomorrow"):
            md += ["## Tomorrow", brief["tomorrow"], ""]
        body = "\n".join(md)
        rel = None
        try:
            rel = self.lib.write(library_mod.FINISHED, f"Day {day} brief", body, sub="Daily Briefs")
        except OSError as e:
            log.info("couldn't save the brief: %s", e)
        bid = "b" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO daily_briefs(id, day, title, body, file, created_at) VALUES (?,?,?,?,?,?)",
                        (bid, day, str(brief.get("headline", f"Day {day}"))[:200], body, rel, utcnow()))
        if brief.get("tomorrow"):
            self.db.set_kv("settings", "overseer_direction", str(brief["tomorrow"])[:600])
        self.w.memory.add("lesson", f"Daily brief day {day}: {brief.get('headline', '')[:120]}",
                          f"{' '.join(brief.get('conclusions') or [])} Tomorrow: {brief.get('tomorrow', '')}",
                          importance=3)
        self.bus.publish("brief", f"The Overseer's brief for day {day} is ready: {len(forwarded)} idea"
                         f"{'s' if len(forwarded) != 1 else ''} recommended, {len(turned)} turned down. "
                         f"{brief.get('headline', '')}"[:400], actor_id=ov["id"], importance=4,
                         data={"brief_id": bid, "file": rel})
        self.bus.broadcast({"kind": "briefs_changed"})
        return {"id": bid, "file": rel, "forwarded": len(forwarded), "turned_down": len(turned)}

    def list_briefs(self, limit: int = 30) -> list[dict]:
        return [dict(r) for r in self.db.all("SELECT * FROM daily_briefs ORDER BY created_at DESC LIMIT ?", (limit,))]

