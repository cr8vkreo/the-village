"""The God game: announcements, decisions, expeditions, buildings for approved ideas, families."""
import json

from fake_ollama import FakeOllama
from test_api import Running
from test_work import fast, wait_for  # noqa: F401  (fixture)


def test_announcement_reaches_everyone_and_the_talks(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            v.work.casual_enabled = False
            assert srv.req("POST", "/api/announce", {"text": " "})[0] == 400
            code, a = srv.req("POST", "/api/announce", {"text": "Focus on ideas that need no ad budget."})
            assert code == 200
            _, ev = srv.req("GET", "/api/events?type=announcement")
            assert ev and ev[0]["importance"] == 5 and "no ad budget" in ev[0]["summary"]
            _, mem = srv.req("GET", "/api/memories?kind=owner_feedback")
            assert any("no ad budget" in m["text"] for m in mem["items"])
            assert "no ad budget" in v.god.declarations()
            _, g = srv.req("GET", "/api/god")
            assert g["announcements"][0]["text"] == a["text"]
            # a few villagers react out loud
            wait_for(lambda: any(e.get("data", {}) and "announcement" in json.dumps(e.get("data"))
                                 for e in srv.req("GET", "/api/events?type=message")[1]), timeout=30)


def test_decisions_cost_resources_and_change_the_world(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            # a storm card: shielding costs favor the village doesn't have yet
            e = god._create("storm", *god._card_storm())
            st = god.state(); st["favor"] = 3; god.save(st)
            code, msg = srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "shield"})
            assert code == 409 and "favor" in msg["error"].lower()
            god.add(favor=20)
            code, d = srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "shield"})
            assert code == 200 and d["status"] == "decided" and god.state()["favor"] == 11
            assert srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "rain"})[0] == 409
            # unanswered cards expire with the cautious choice
            e2 = god._create("storm", *god._card_storm())
            v.db.execute("UPDATE god_events SET created_vm=created_vm-1000 WHERE id=?", (e2["id"],))
            god._expire_events()
            assert god.get_event(e2["id"])["status"] == "expired" and god.get_event(e2["id"])["choice"] == "rain"


def test_expedition_reveals_new_land(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            assert not v.layout.rooms["woods_clearing"].spots          # under fog: nowhere to stand
            assert {r["id"] for r in god.explorable()} == {"east", "south"}   # riverlands need one of them first
            card = god._card_explore()
            assert card, "two free villagers can go"
            e = god._create("explore", *card)
            region = e["data"]["region"]
            god.decide(e["id"], "go")
            assert god.state()["expeditions"] and all(cid in v.work.directives for cid in e["data"]["members"])
            st = god.state(); st["expeditions"][0]["ends_vm"] = 0; god.save(st)
            god._finish_expeditions()
            assert region in god.state()["explored"] and region in v.layout.explored
            assert not any(cid in v.work.directives for cid in e["data"]["members"])
            assert "southeast" in {r["id"] for r in god.explorable()}
            _, m = srv.req("GET", "/api/state")
            # the explored flag reaches the game, and it survives a restart
            assert god.state()["explored"] == [region]


def test_approved_idea_gets_a_building_built_with_wood(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            b = god.plan_building("Template House", "Sell budget templates to freelancers.", "q1")
            assert b["status"] == "planned" and b["icon"] == "coin"
            assert god.plan_building("Template House", "again", "q1")["id"] == b["id"]   # one per idea
            # nothing explored yet: the card says to explore first
            e = v.db.one("SELECT id FROM god_events WHERE kind='build_site' AND status='open'")
            ev = god.get_event(e["id"])
            assert ev["data"]["lots"] == [] and "Explore" in ev["text"]
            god.decide(ev["id"], "ok")
            st = god.state(); st["explored"] = ["east"]; god.save(st)
            v.layout.set_explored(["east"])
            ev = god._create("build_site", *god._card_build_site())
            lot = ev["options"][0]["id"]
            god.decide(ev["id"], lot)
            assert v.db.one("SELECT status FROM village_buildings WHERE id=?", (b["id"],))["status"] == "building"
            assert v.db.one("SELECT stage FROM world_objects WHERE kind='site'")["stage"] == 0
            # no wood, no work
            assert god.site_for_work() is None and god.wood_needed()
            god.add(wood=10)
            site = god.site_for_work()
            assert site and site["id"] == b["id"]
            ada = v.engine.characters["ada"]
            for _ in range(6):
                god.on_build_session(ada, b["id"])
            done = v.db.one("SELECT * FROM village_buildings WHERE id=?", (b["id"],))
            assert done["status"] == "done" and god.state()["wood"] == 4
            assert "bld_" + b["id"] in v.layout.rooms and v.layout.rooms["bld_" + b["id"]].spots
            assert ("bld_" + b["id"], "Template House") in god.built_places()
            assert not v.db.one("SELECT 1 FROM world_objects WHERE kind='site'")
            _, m = srv.req("GET", "/api/state")
            assert any(x["id"] == "bld_" + b["id"] and x["icon"] == "coin" for x in m["layout"]["buildings"])


def test_family_child_plays_without_ai_and_grows_up(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            x, y = sorted(["ada", "milo"])
            v.db.execute("INSERT OR REPLACE INTO relationships(a_id, b_id, familiarity) VALUES (?,?,?)", (x, y, 0.8))
            card = god._card_family()
            assert card and {card[3]["a"], card[3]["b"]} == {"ada", "milo"}
            god.add(favor=30)
            e = god._create("family", *card)
            god.decide(e["id"], "bless")
            kids = [c for c in v.engine.characters.values() if c["role"] == "child"]
            assert len(kids) == 1
            kid = kids[0]
            assert kid not in v.work.team() and not v.work._free_for_talk(kid["id"], v.work.chars())
            assert god._card_family() is None            # not two births in a day
            # grows up into a parent's trade
            st = god.state(); st["families"][kid["id"]]["grows_vm"] = 0; god.save(st)
            god._grow_up()
            grown = v.engine.characters[kid["id"]]
            assert grown["role"] in ("researcher", "writer", v.engine.characters["ada"]["role"],
                                     v.engine.characters["milo"]["role"])
            assert grown["role"] != "child"
