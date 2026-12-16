"""Village focus: the owner decides what idle residents think about, and what they must not get stuck on."""
import time
from fake_ollama import FakeOllama
from test_api import Running
from test_work import calm_pc, fast, wait_for  # noqa: F401  (fixture)

from vault_server.work import prompts as P


def test_focus_defaults_validation_and_presets(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            _, d = srv.req("GET", "/api/focus")
            f = d["focus"]
            assert f["preset"] == "money" and "wrapper" in f["ignore"] and f["brief"] and not f["auto_start"]
            assert any(p["id"] == "custom" for p in d["presets"])
            assert srv.req("PUT", "/api/focus", {"preset": "nope"})[0] == 400
            assert srv.req("PUT", "/api/focus", {"preset": "custom", "topic": "hi"})[0] == 400
            code, d = srv.req("PUT", "/api/focus", {"preset": "products"})
            assert code == 200 and "digital products" in d["focus"]["topic"]
            assert srv.vault.engine.life.idle_label == "Designing a product to sell"
            code, d = srv.req("PUT", "/api/focus", {"preset": "custom", "topic": "Logo ideas for my  repair shop",
                                                   "brief": "Shop is called CR8V", "auto_start": True})
            assert code == 200 and d["focus"]["topic"] == "Logo ideas for my repair shop"
            assert d["focus"]["status"].startswith("Thinking about: Logo") and d["focus"]["auto_start"]
            # survives a restart of the settings read
            assert srv.vault.work.focus()["brief"] == "Shop is called CR8V"
            code, d = srv.req("PUT", "/api/focus", {"reset": True})
            assert d["focus"]["preset"] == "money"


def test_idea_prompts_carry_the_focus_and_the_make_it_rule():
    f = {"topic": "video scripts for my channel", "brief": "Tech tips for beginners",
         "ignore": "needing a wrapper first"}
    turn = P.turn_prompt({"name": "Ada"}, "Milo", "idea", "x", "", [], 3, focus=f)
    assert "video scripts for my channel" in turn and "Tech tips" in turn and "needing a wrapper first" in turn
    assert "IS the product" in turn and "never say you need one first" in turn
    q = {"title": "T", "idea": "I", "why": "W", "first_steps": [], "needs": []}
    review = P.quest_review_prompt(q, "Ada and Milo", "", f)
    assert "video scripts" in review and "Tech tips" in review and "needing a wrapper first" in review
    assert "'wrapper'" in review


def test_brainstorm_uses_the_owner_focus_and_auto_start_begins_a_first_version(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.work.rng.random = lambda: 0.0
            v.work.idea_gap_seconds = 0
            srv.req("PUT", "/api/focus", {"preset": "custom", "topic": "printable guides for PC repair customers",
                                          "auto_start": True})
            v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "milo", "garden")
            q = wait_for(lambda: v.db.one("SELECT * FROM quests WHERE status='approved'"), timeout=40)
            assert q["owner_note"].startswith("Started automatically") and q["mission_id"]
            assert any("printable guides for PC repair customers" in p and "IS the product" in p for p in fake.prompts)
            conv = next(c for c in v.work.list_conversations(20) if c["kind"] == "idea")
            assert conv["topic"] == "printable guides for PC repair customers"
            m = srv.req("GET", f"/api/missions/{q['mission_id']}")[1]
            assert "FIRST VERSION only" in m["instruction"]
            _, ev = srv.req("GET", "/api/events?type=quest")
            assert any("auto-start is on" in e["summary"] for e in ev)
            _, mem = srv.req("GET", "/api/memories?kind=owner_feedback")
            assert not any("Owner approved" in x["title"] for x in mem["items"]), "the owner didn't approve it"


def test_expert_talks_run_in_parallel_ask_god_and_remember_his_answers(fast):
    with FakeOllama(delay=0.3) as fake:
        fake.owner_question = "Do you prefer ideas you can run part-time, or ones that need a full day?"
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.work.idea_gap_seconds = 0
            v.engine.clock.minutes = 10 * 60             # daytime
            code, d = srv.req("PUT", "/api/focus", {"preset": "online_ideas", "owner_name": "The GOD",
                                                    "talks_at_once": 2, "talk_length": 8})
            f = d["focus"]
            assert code == 200 and f["style"] == "experts" and f["talks_at_once"] == 2 and f["talk_length"] == 8
            assert srv.req("PUT", "/api/focus", {"talks_at_once": "lots"})[0] == 400
            # the scheduler pairs free residents up on its own: two talks at the same time, never 3 people
            wait_for(lambda: v.work.idle_talks() == 2, timeout=20)
            talking = [cid for cid in v.engine.characters if v.work.talking(cid)]
            assert len(talking) == 4 and "overseer" not in talking
            assert v.work.idle_talks() <= 2
            q = wait_for(lambda: v.db.one("SELECT * FROM owner_questions WHERE status='open'"), timeout=60)
            assert "part-time" in q["question"]
            # the same question isn't asked twice
            wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM conversations WHERE kind='idea' AND status!='active'")
                     ["n"] >= 2, timeout=60)
            assert v.db.one("SELECT COUNT(*) n FROM owner_questions")["n"] == 1
            convs = [c for c in v.work.list_conversations(20) if c["kind"] == "idea" and c["status"] != "active"]
            short = [(c["lines"], v.db.one("SELECT status, end_reason FROM conversations WHERE id=?", (c["id"],)))
                     for c in convs if c["lines"] < 4]
            # ending early because the (scripted) test AI repeated itself is correct behaviour, not a failure
            short = [(n, r) for n, r in short if r["end_reason"] != "they started repeating themselves"]
            assert convs and not [(n, dict(r)) for n, r in short], short   # long talks (min 8-4 lines)
            assert v.db.one("SELECT COUNT(*) n FROM memories WHERE text LIKE '%Who is good at what%'")["n"] >= 2
            # talk prompts: experts style, God's name, follow-up questions
            assert any("You START this conversation" in p and "The GOD" in p for p in fake.prompts)
            assert any("follow-up question" in p for p in fake.prompts)
            _, qs = srv.req("GET", "/api/questions")
            assert qs[0]["status"] == "open" and qs[0]["asked_by_names"]
            assert srv.req("POST", f"/api/questions/{q['id']}/answer", {"answer": ""})[0] == 409
            code, a = srv.req("POST", f"/api/questions/{q['id']}/answer", {"answer": "Part-time, under 5 hours a week."})
            assert code == 200 and a["status"] == "answered"
            assert srv.req("POST", f"/api/questions/{q['id']}/answer", {"answer": "x"})[0] == 409
            assert "Part-time, under 5 hours" in v.work.owner_answers_digest()
            _, mem = srv.req("GET", "/api/memories?kind=owner_feedback")
            assert any("The GOD answered" in m["title"] for m in mem["items"])
            n = len(fake.prompts)
            wait_for(lambda: any("Part-time, under 5 hours" in p for p in fake.prompts[n:]), timeout=60)


def test_real_orders_hold_back_new_idle_talks(fast):
    with FakeOllama(delay=0.05) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.work.idea_gap_seconds = 0
            srv.req("PUT", "/api/focus", {"preset": "online_ideas", "talks_at_once": 3})
            v.work.v.gateway.queued_more_important_than = lambda p: 1   # an order is waiting for the AI
            assert not v.work._idle_talk_allowed()
            v.work.v.gateway.queued_more_important_than = lambda p: 0
            assert v.work._idle_talk_allowed()
            v.resources.level = "strained"
            assert not v.work._idle_talk_allowed()


def test_online_preset_brings_its_own_brief_but_keeps_the_owners(fast):
    from vault_server.work import focus as F
    with FakeOllama() as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            _, d = srv.req("PUT", "/api/focus", {"preset": "online_ideas", "brief": F.DEFAULT_BRIEF})
            assert d["focus"]["brief"] == F.ONLINE_BRIEF and d["focus"]["ignore"] == F.ONLINE_IGNORE
            _, d = srv.req("PUT", "/api/focus", {"preset": "online_ideas", "brief": "My own words here."})
            assert d["focus"]["brief"] == "My own words here."
            _, d = srv.req("PUT", "/api/focus", {"preset": "money"})
            assert d["focus"]["brief"] == "My own words here."        # still the owner's
