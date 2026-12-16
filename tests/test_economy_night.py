"""The economy (good ideas pay, rent is due every night) and the night shift."""
import asyncio

from fake_ollama import FakeOllama
from test_api import Running
from test_work import calm_pc, fast, wait_for  # noqa: F401


def in_loop(v, fn):
    """Run village code on the village's own event loop (it may start background jobs)."""
    async def go():
        return fn()
    return asyncio.run_coroutine_threadsafe(go(), v.loop).result(10)


def test_ideas_pay_and_rent_is_due(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            e = v.economy
            a0, m0 = e.coins("ada"), e.coins("milo")
            in_loop(v, lambda: v.work.store_idea("Budget template shop", "Sell budget templates to freelancers on Etsy. "
                                                 "Make 3 first.", "Cheap to start", [], [],
                                                 [v.engine.characters["ada"], v.engine.characters["milo"]], None))
            assert e.coins("ada") > a0 and e.coins("milo") > m0
            e.on_approved({"title": "x", "proposed_by": ["ada"]})
            assert e.coins("ada") >= a0 + 36                 # 40 minus the 10% village tax
            t0 = e.state()["treasury"]
            before = e.coins("theo")
            e.nightly()
            assert e.coins("theo") == before - 8 and e.state()["treasury"] > t0
            s = e.summary()
            assert s["wallets"][0]["id"] == "ada" and s["last_day"]["best"] == "ada"


def test_night_shift_review_writes_a_report(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            v.engine.clock.minutes = 2 * 1440 + 23 * 60       # 23:00
            night = v.work.jobs.night
            in_loop(v, night.tick)
            owls = v.engine.night_owls
            assert "milo" in owls                              # the archivist (eyes) stays up
            fut = asyncio.run_coroutine_threadsafe(night.review(), v.loop)
            fut.result(30)
            reports = list((v.library.root / "Finished Work" / "Night Reports").glob("*.md"))
            assert reports and "Night report" in reports[0].read_text()
            assert v.db.get_kv("settings", "overseer_direction", "")


def test_roster_keeps_the_useful_ones_on_ai_and_router_steps_down(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            calm_pc(v)
            r = v.roster
            v.economy.pay("ada", 500, "test")
            res = in_loop(v, lambda: (r.set_size(6), r.rerank(False))[1])   # overseer, june, iris, milo + 2 more
            assert "ada" in res["active"] and len(res["active"]) == 6
            for cid in ("overseer", "june", "iris", "milo"):
                assert cid in res["active"]                   # always keep their brain
            npc = res["npcs"][0]
            assert not v.work._free_for_talk(npc, v.work.chars()) and npc not in [c["id"] for c in v.work.team()]
            _, st = srv.req("GET", "/api/state")
            assert npc in st["npcs"]
            # newcomers move in (as NPCs) when the treasury can afford it
            e = v.economy.state(); e["treasury"] = 500; v.economy.save(e)
            c = in_loop(v, r.maybe_newcomer)
            assert c and r.is_npc(c["id"])
            # the router: under strain, optional chatter goes to the small model
            v.work._installed = {"qwen3.5:0.8b"}
            v.resources.level = "strained"
            assert v.work.route(v.engine.characters["ada"], "conv:x")[1] == "qwen3.5:0.8b"
            assert v.work.route(v.engine.characters["ada"], "owner-chat")[1] != "qwen3.5:0.8b"
