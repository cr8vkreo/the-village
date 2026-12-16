"""Missions end to end with a stand-in model: plan -> brainstorm -> work -> report -> review -> final report."""
import time

import pytest

import vault_server.world.layout as layout
from fake_ollama import FakeOllama
from test_api import Running


@pytest.fixture
def fast(cfg, monkeypatch):
    cfg["simulation"]["tick_seconds"] = 0.05
    cfg["simulation"]["village_life"] = False
    monkeypatch.setattr(layout, "WALK_SPEED", 40.0)
    return cfg


def wait_for(fn, timeout=60, step=0.25):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    raise AssertionError("timed out")


def test_full_mission_with_conversations_review_and_report(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            v.work.casual_enabled = False
            code, m = srv.req("POST", "/api/missions", {"instruction": "Write a short plan for storing potatoes."})
            assert code == 201 and m["status"] == "planning"
            done = wait_for(lambda: (lambda x: x if x["status"] in ("completed", "failed") else None)(
                srv.req("GET", f"/api/missions/{m['id']}")[1]), timeout=90)
            assert done["status"] == "completed", done.get("error")
            assert done["report"]["summary"]
            # the result is also a file the owner can open
            from pathlib import Path
            f = Path(v.library.root) / done["result_file"]
            assert done["result_file"].startswith("Finished Work/") and f.exists()
            assert "potatoes" in f.read_text().lower()
            tasks = {t["key"]: t for t in done["tasks"]}
            # plan: researcher (with archivist brainstorm), engineer depending on it, inspector check added automatically
            assert [t["role"] for t in done["tasks"]] == ["researcher", "engineer", "inspector"]
            assert tasks["t2"]["depends_on"] == ["t1"] and set(tasks["t3"]["depends_on"]) == {"t1", "t2"}
            assert all(t["status"] == "completed" and t["actual_output"]["result"] for t in done["tasks"])
            # order respected: t2 started after t1 completed
            assert tasks["t2"]["started_at"] >= tasks["t1"]["completed_at"]
            # the first review asked for a revision, and the task was redone once
            assert sum(t["revision_count"] for t in done["tasks"]) == 1
            # real stored conversations: a work brainstorm and report conversations, each with several lines
            _, convs = srv.req("GET", f"/api/conversations?mission={m['id']}")
            kinds = [c["kind"] for c in convs]
            assert "work" in kinds and kinds.count("report") >= 3
            work = next(c for c in convs if c["kind"] == "work")
            _, full = srv.req("GET", f"/api/conversations/{work['id']}")
            assert len(full["messages"]) >= 3 and full["outcome"]["ideas"]
            assert {msg["speaker_id"] for msg in full["messages"]} == {"ada", "milo"}
            assert full["status"] == "ended" and full["end_reason"]
            # never more than 2 model calls at once
            assert fake.peak <= 2 and v.gateway.peak_active <= 2
            # everyone is released back to their routine afterwards
            assert v.work.directives == {} and v.work.worker_task == {}
            # chain of command: the Supervisor planned and reviewed, the Overseer wrote the final report
            _, ev = srv.req("GET", "/api/events?limit=300")
            text = " | ".join(e["summary"] for e in ev)
            assert "Supervisor assigned" in text and "Supervisor accepted" in text
            assert any(r["kind"] == "report" and "june" in {x["speaker_id"] for x in
                       srv.req("GET", f"/api/conversations/{r['id']}")[1]["messages"]} for r in convs)
            assert done["report"]["deliverable"]


def test_model_outage_blocks_then_resumes(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            v.work.casual_enabled = False
            import vault_server.work.manager as mgr
            mgr.RETRY_SECONDS = 1
            fake.fail_next = 0
            real_url = fake.url
            v.update_model_settings(None, None, "http://127.0.0.1:1")      # Ollama "goes down"
            _, m = srv.req("POST", "/api/missions", {"instruction": "Plan a small library reorganisation."})
            wait_for(lambda: any("can't plan yet" in e["summary"] for e in srv.req("GET", "/api/events?type=mission")[1]))
            assert srv.req("GET", f"/api/missions/{m['id']}")[1]["status"] == "planning"   # nothing lost
            v.update_model_settings(None, None, real_url)                   # Ollama comes back
            done = wait_for(lambda: (lambda x: x if x["status"] == "completed" else None)(
                srv.req("GET", f"/api/missions/{m['id']}")[1]), timeout=90)
            assert done["report"]


def test_plan_validation_rejects_unknown_roles_and_bad_dependencies():
    from vault_server.work.manager import WorkManager
    team = [{"role": "researcher"}, {"role": "engineer"}, {"role": "inspector"}]
    plan = {"tasks": [
        {"key": "a", "title": "Look into it", "role": "researcher", "description": "", "expected_output": "",
         "depends_on": ["zzz"], "collaborate_with": "wizard"},
        {"key": "b", "title": "Cast a spell", "role": "wizard", "description": "", "expected_output": "",
         "depends_on": [], "collaborate_with": "none"},
        {"key": "c", "title": "Build it", "role": "engineer", "description": "", "expected_output": "",
         "depends_on": ["a", "c"], "collaborate_with": "researcher"}]}
    tasks = WorkManager.validate_plan(plan, team)
    assert [t["role"] for t in tasks] == ["researcher", "engineer", "inspector"]
    assert tasks[0]["depends_on"] == [] and tasks[0]["collaborate_with"] == "none"
    assert tasks[1]["depends_on"] == ["t1"]                     # self-reference dropped, renumbered
    assert tasks[2]["depends_on"] == ["t1", "t2"]               # automatic final check


def test_idle_brainstorm_is_two_people_about_money_and_yields_to_work(fast):
    with FakeOllama(delay=0.5) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.work.rng.random = lambda: 0.0          # always talk
            v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "milo", "cafeteria")
            key = wait_for(lambda: next((k for k in v.work.running if k.startswith("idea:")), None))
            wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM messages")["n"] >= 1)
            # a third person can't join: Ada and Milo are taken
            assert v.work.talking("ada") and v.work.talking("milo")
            v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "theo", "cafeteria")
            time.sleep(0.3)
            assert sum(1 for k in v.work.running if k.startswith("idea:")) == 1
            # a work order arrives for Ada mid-chat: she excuses herself
            v.loop.call_soon_threadsafe(v.work.direct, "ada", "work:test", ada_room(v), "working", "Working", "test")
            wait_for(lambda: key not in v.work.running, timeout=30)
            conv = next(c for c in v.work.list_conversations(20) if set(c["participants"]) == {"ada", "milo"})
            assert conv["kind"] == "idea" and conv["status"] in ("interrupted", "ended")
            assert "earn money" in conv["topic"]  # the default focus
            v.work.release("ada")
            # pair history: only Ada and Milo's talks
            _, hist = srv.req("GET", "/api/conversations?between=ada,milo")
            assert hist and all(set(c["participants"]) == {"ada", "milo"} for c in hist)
            _, none = srv.req("GET", "/api/conversations?between=ada,rosa")
            assert none == []


def calm_pc(v):
    """The test machine's own CPU load must not switch off brainstorming mid-test, and chance meetings in
    the village must not start a different talk than the one the test sets up."""
    v.resources.assess = lambda: v.resources.latest
    v.resources._level_changed = lambda *a: None     # a check already running can't flip it back afterwards
    if getattr(v, "god", None):
        v.god.tick = lambda: None                     # no decision cards or expeditions during work tests
    day = int(v.engine.clock.minutes // 1440)
    v.db.set_kv("settings", "last_meeting_day", day)  # and no evening meeting pulling everyone away
    v.resources.level = "ok"
    v.engine.encounter_hooks.clear()
    # these tests check the Overseer's review of one idea at a time (the evening meeting has its own tests)
    from vault_server.work import focus as F
    v.db.set_kv("settings", "focus", {**F.load(v.db), "overseer_review": "each", "library_trips": False})


def ada_room(v):
    return v.engine.characters["ada"]["work_room"]


def test_agreed_idea_becomes_a_quest_the_owner_decides(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.work.rng.random = lambda: 0.0
            v.work.idea_gap_seconds = 0
            v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "milo", "garden")
            # the agreed idea goes to the Overseer first, who forwards it with a tighter plan
            wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM quests WHERE status='pending'")["n"] == 1, timeout=30)
            _, quests = srv.req("GET", "/api/quests?status=pending")
            q = quests[0]
            assert q["original_title"] == "Printable PC care guides" and q["title"] == "Branded PC care guide packs"
            # on a slow computer the scheduler may pair two others first: any two residents is right
            assert len(q["proposed_by"]) == 2 and q["overseer_score"] == 4
            assert q["first_steps"][0] == "Write three sample guides" and "Take payment" in q["needs"]
            assert "Overseer" in q["reviewed_by"] and q["overseer_notes"]
            _, ev = srv.req("GET", "/api/events?type=quest")
            assert any("Overseer recommends" in e["summary"] and e["importance"] >= 4 for e in ev)
            assert not any("Approve" in e["summary"] and e["importance"] >= 4 and "Overseer" not in e["summary"]
                           for e in ev), "the owner is only notified about ideas the Overseer forwards"
            # the same idea again is not added twice
            wait_for(lambda: not any(k.startswith("idea:") for k in v.work.running))
            v.loop.call_soon_threadsafe(v.work.on_encounter, "rosa", "theo", "garden")
            wait_for(lambda: fake.ideas >= 2, timeout=30)
            wait_for(lambda: not any(k.startswith("idea:") for k in v.work.running))
            assert v.db.one("SELECT COUNT(*) n FROM quests")["n"] == 1
            # no agreement, no quest
            fake.ideas_agree, fake.ideas_vary = False, True
            v.loop.call_soon_threadsafe(v.work.on_encounter, "june", "theo", "garden")
            wait_for(lambda: fake.ideas >= 3, timeout=30)
            wait_for(lambda: not any(k.startswith("idea:") for k in v.work.running))
            assert v.db.one("SELECT COUNT(*) n FROM quests")["n"] == 1
            # owner declines with a note: remembered for next time
            code, d = srv.req("POST", f"/api/quests/{q['id']}/decline", {"note": "No cold-calling shops"})
            assert code == 200 and d["status"] == "declined"
            assert srv.req("POST", f"/api/quests/{q['id']}/approve", {})[0] == 409
            _, mem = srv.req("GET", "/api/memories?kind=owner_feedback")
            assert any("No cold-calling" in m["text"] for m in mem["items"])
            assert "No cold-calling" in v.work._quest_digest()
            # an idea the Overseer turns down never bothers the owner, and the team learns why
            fake.ideas_agree, fake.forward_ideas = True, False
            v.loop.call_soon_threadsafe(v.work.on_encounter, "rosa", "june", "garden")
            wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM quests WHERE status='turned_down'")["n"] == 1, timeout=30)
            _, mem = srv.req("GET", "/api/memories?kind=idea")
            assert any("Turned down by the Overseer" in m["title"] and "who pays" in m["text"] for m in mem["items"])
            assert "overseer said" in v.work._quest_digest()
            fake.forward_ideas = True
            v.db.execute("DELETE FROM quests WHERE status='turned_down'")       # let the same idea come back
            # an approved quest becomes a real mission
            fake.ideas_agree = True
            v.loop.call_soon_threadsafe(v.work.on_encounter, "rosa", "milo", "garden")
            wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM quests WHERE status='pending'")["n"] == 1, timeout=30)
            q2 = srv.req("GET", "/api/quests?status=pending")[1][0]
            code, d = srv.req("POST", f"/api/quests/{q2['id']}/approve", {"note": "Keep it local"})
            assert code == 200 and d["status"] == "approved" and d["mission_id"]
            m = srv.req("GET", f"/api/missions/{d['mission_id']}")[1]
            assert "Quest approved by the owner" in m["instruction"] and "Keep it local" in m["instruction"]
            assert "The owner will handle:" in m["instruction"] and "Take payment" in m["instruction"]
            assert "don't stop on owner steps" in m["instruction"]


def test_memory_is_saved_and_used_for_the_next_similar_order(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            v.work.casual_enabled = False
            prompts = []
            real_ask = v.work.ask

            async def spy(**kw):
                prompts.append((kw.get("purpose", ""), kw.get("prompt", "")))
                return await real_ask(**kw)
            v.work.ask = spy
            _, m1 = srv.req("POST", "/api/missions", {"instruction": "Write a guide to keeping a Windows PC healthy."})
            wait_for(lambda: srv.req("GET", f"/api/missions/{m1['id']}")[1]["status"] == "completed", timeout=90)
            _, mem = srv.req("GET", "/api/memories?kind=mission")
            assert any("Windows PC healthy" in x["title"] for x in mem["items"])
            _, lessons = srv.req("GET", "/api/memories?kind=lesson")
            assert lessons["items"], "the review that sent work back becomes a lesson"
            prompts.clear()
            _, m2 = srv.req("POST", "/api/missions", {"instruction": "Update the Windows PC health guide for laptops."})
            wait_for(lambda: srv.req("GET", f"/api/missions/{m2['id']}")[1]["status"] == "completed", timeout=90)
            plan = next(p for purpose, p in prompts if purpose == "plan")
            assert "What the village remembers" in plan and "Windows PC healthy" in plan
            task_prompts = [p for purpose, p in prompts if purpose.startswith("task:")]
            assert any("From the village memory" in p for p in task_prompts)
            _, ev = srv.req("GET", "/api/events?type=memory")
            assert any("remembers related earlier work" in e["summary"] for e in ev)

def test_result_that_only_describes_the_work_is_sent_back(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        fake.meta_next = 1                       # the first deliverable is "it's done, ready for review"
        fake.reviews = 1                         # skip the fake's built-in first revision
        with Running(fast) as srv:
            srv.vault.work.casual_enabled = False
            _, m = srv.req("POST", "/api/missions", {"instruction": "Write a short PC maintenance guide."})
            done = wait_for(lambda: (lambda x: x if x["status"] in ("completed", "failed") else None)(
                srv.req("GET", f"/api/missions/{m['id']}")[1]), timeout=90)
            assert done["status"] == "completed"
            _, ev = srv.req("GET", "/api/events?type=review")
            assert any("Quality check sent" in e["summary"] and "describes the work" in e["summary"] for e in ev)
            for task in done["tasks"]:
                assert "ready for owner review" not in task["actual_output"]["result"]
            # the fake Overseer's report "deliverable" is a stub, so the real one is assembled from team results
            rep = done["report"]
            assert "3-2-1" in rep["deliverable"] and rep["deliverable_source"].startswith("assembled")


def test_deliverable_check():
    from vault_server.work.manager import deliverable_problem
    assert deliverable_problem("Done.")
    assert deliverable_problem("Final Guide Assembly & QC Complete. The synthesis of T1, T2, and T3 has been executed. "
                               "The resulting document meets the 'one-page guide' requirement and adheres to a methodical "
                               "tone. I have integrated the necessary assumptions. The guide is ready for owner review.")
    real = ("1. Update Windows every week and restart. 2. Keep antivirus on and run a full scan monthly. "
            "3. Back up with the 3-2-1 rule: three copies, two kinds of storage, one off-site. 4. Watch for warning "
            "signs: sudden slowness, pop-ups, unknown programs at startup, the fan running hard while idle.")
    assert deliverable_problem(real) is None


def test_busy_colleague_steps_away_to_help_then_returns(fast):
    with FakeOllama(delay=0.3) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            v.work.casual_enabled = False
            _, m = srv.req("POST", "/api/missions", {"instruction": "Write a short PC maintenance guide."})
            done = wait_for(lambda: (lambda x: x if x["status"] in ("completed", "failed") else None)(
                srv.req("GET", f"/api/missions/{m['id']}")[1]), timeout=120)
            assert done["status"] == "completed"
            _, convs = srv.req("GET", f"/api/conversations?mission={m['id']}")
            assert any(c["kind"] == "work" for c in convs)          # the brainstorm happened
            _, ev = srv.req("GET", "/api/events?type=task")
            assert not any("working alone" in e["summary"] for e in ev)
            assert v.work.directives == {}


def test_prompt_shortening_is_marked_not_mistaken_for_an_error():
    from vault_server.work.prompts import clip, report_prompt
    text = "First paragraph about updates.\n\n" + "Backups matter. " * 300
    out = clip(text, 1000)
    assert len(out) < 1200 and "shortened here only to save space" in out and str(len(text)) in out
    assert clip("short", 1000) == "short"
    p = report_prompt("guide", [{"title": "A", "by": "Ada", "status": "completed", "result": text},
                                {"title": "B", "by": "Theo", "status": "completed", "result": text}])
    assert p.count("shortened here only") == 2


def test_clean_line_removes_leaked_fields_and_cuts_at_sentences():
    from vault_server.work.manager import clean_line
    assert clean_line("We build it. End conversation: true", ["Rosa Kade"]) == "We build it."
    long = "First point is fine. " * 30
    out = clean_line(long, ["Ada Voss"])
    assert len(out) <= 400 and out.endswith(".")


def test_a_thinking_model_that_answers_empty_is_asked_again_without_thinking(fast):
    """Qwen 3.5 thinks by default. If the capability lookup failed (model still installing), the first
    answer comes back empty: the village must retry with thinking off, not fail the talk."""
    with FakeOllama(delay=0.02) as fake:
        fake.overthinks = True
        fake.show_fails = True
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.work.rng.random = lambda: 0.0
            v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "milo", "cafeteria")
            wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM messages")["n"] >= 2, timeout=30)
            assert not v.db.one("SELECT 1 FROM conversations WHERE status='failed'")


def test_cut_off_talk_lines_are_rescued_and_repeats_are_caught():
    from vault_server.work import prompts as P
    from vault_server.work.manager import rescue_line, too_similar
    cut = '{"message": "I think we should sell audits. Who would pay \\"real\\" money? And then we coul'
    assert rescue_line(cut, P.TURN_SCHEMA)["message"] == 'I think we should sell audits. Who would pay "real" money?'
    assert rescue_line('{"message": "Too short', P.TURN_SCHEMA) is None
    assert rescue_line(cut, {"properties": {"summary": {}, "message": {}}}) is None   # only talk lines
    a = "I'm thinking about the SEO audit angle since I need recurring revenue to keep the lights on."
    assert too_similar(a, a + " Really.") and not too_similar(a, "Let's price templates at nine dollars each.")
