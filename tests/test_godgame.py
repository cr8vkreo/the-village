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
            st = god.state(); st["marriages"] = [["ada", "milo"]]; god.save(st)       # only married couples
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


def test_bless_rebuke_and_the_honor_board(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            st = god.state(); st["favor"] = 2; god.save(st)
            assert srv.req("POST", "/api/god/bless/ada", {"reason": "great niche research"})[0] == 409
            god.add(favor=20)
            code, s = srv.req("POST", "/api/god/bless/ada", {"reason": "great niche research"})
            assert code == 200 and s["blessings"] == 1 and god.is_blessed("ada")
            assert srv.req("POST", "/api/god/bless/overseer", {})[0] == 404
            code, s = srv.req("POST", "/api/god/rebuke/milo", {"reason": "copied old ideas"})
            assert code == 200 and god.in_penance("milo")
            assert not v.work._free_for_talk("milo", v.work.chars())       # no idea talks while doing penance
            _, mem = srv.req("GET", "/api/memories?kind=owner_feedback")
            assert any("copied old ideas" in m["text"] for m in mem["items"])
            _, g = srv.req("GET", "/api/god")
            assert g["badges"]["ada"] == "blessed" and g["badges"]["milo"] == "penance"
            top = g["honors"][0]
            assert top["id"] == "ada" and g["honors"][-1]["id"] == "milo"
            assert g["sky"]["kind"] in ("clear", "cloudy", "rain", "storm", "snow", "fog")


def test_forbidden_fruit_gives_the_overseers_mind(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            assert "forbidden_tree" in v.layout.rooms and v.layout.rooms["forbidden_tree"].spots
            theo = v.engine.characters["theo"]
            worker_model = v.work.brain(theo)[1]
            e = god._create("temptation", *god._card_temptation({"cid": "theo"}))
            god.add(favor=20)
            assert srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "allow"})[0] == 200
            assert god.has_fruit("theo") and god.badge("theo") == "forbidden"
            assert v.work.brain(theo)[1] == v.models()["overseer"]


def test_villagers_share_what_they_think_of_god(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = True
            v.work.idea_gap_seconds = 10 ** 6
            v.resources.assess = lambda: v.resources.latest
            v.resources.level = "ok"
            v.loop.call_soon_threadsafe(v.work._spawn, "op", v.work.speak_mind(v.engine.characters["sam"], "god"))
            wait_for(lambda: god.opinions(), timeout=20)
            assert god.opinions()[0]["cid"] == "sam" and god.opinions()[0]["text"]


def test_gifts_wedding_home_and_children_on_the_smallest_model(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            god.rng.random = lambda: 0.0                       # always give the gift
            god.on_gift_chance(v.engine.characters["rosa"], "cook")
            assert god.familiarity("rosa", god.best_friend("rosa")) > 0
            assert god._card_family() is None                 # nobody is married yet
            god.befriend("rosa", "theo", 0.6)
            card = god._card_wedding()
            assert card and {card[3]["a"], card[3]["b"]} == {"rosa", "theo"}
            god.add(favor=30)
            v.db.set_kv("world_state", "produce", 10)
            e = god._create("wedding", *card)
            assert srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "bless"})[0] == 200
            assert god.spouse("rosa") == "theo" and god.state()["festival_until"] > god.now_vm()
            home = v.db.one("SELECT * FROM village_buildings WHERE quest_id='home:rosa:theo'")
            assert home and "Home" in home["name"]
            _, rel = srv.req("GET", "/api/relationships")
            assert any(r["married"] and {r["a"], r["b"]} == {"rosa", "theo"} for r in rel["relationships"])
            # now they can start a family; the child thinks with the smallest installed model
            assert {c["id"] for c in god.close_pair()} == {"rosa", "theo"}
            child = god.have_child(v.engine.characters["rosa"], v.engine.characters["theo"])
            v.work._installed = {"qwen3.5:0.8b", "qwen3.5:2b"}
            assert v.work.brain(v.engine.characters[child["id"]]) == ("ollama", "qwen3.5:0.8b")
            # the home is finished: the family moves in
            st = god.state(); st["explored"] = ["east"]; god.save(st)
            v.layout.set_explored(["east"])
            god.start_building(home["id"], god.free_lots()[0]["id"])
            god.finish_building(home["id"])
            for cid in ("rosa", "theo", child["id"]):
                assert v.engine.characters[cid]["home_room"] == "bld_" + home["id"]
            # foraging and mining are possible once the woods are explored
            assert v.engine.life.possible("mine")[0] and v.engine.life.possible("forage")[0]
            god.rng.random = lambda: 0.0
            god.on_find(v.engine.characters["rosa"], "mine")
            assert god.state()["stone"] == 2 and sum(god.state()["gems"].values()) == 1


def test_owner_walks_up_and_chats(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            v.work.casual_enabled = False
            _, st = srv.req("GET", "/api/state")
            assert len(st["layout"]["walk"]) == st["layout"]["height"] and "1" in st["layout"]["walk"][12]
            assert srv.req("POST", "/api/chat/ada", {"text": ""})[0] == 400
            code, r = srv.req("POST", "/api/chat/ada", {"text": "What are you working on today?"})
            assert code == 200 and r["reply"] and r["history"][0]["from"] == "owner"
            assert v.work.directives["ada"]["key"] == "chat:owner"
            assert srv.req("GET", "/api/chat/ada")[1]["history"]
            srv.req("POST", "/api/chat/ada", {"end": True})
            assert "ada" not in v.work.directives


def test_new_land_appears_beyond_the_map_when_everything_is_explored(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            w0 = v.layout.width
            st = god.state(); st["explored"] = ["east", "south", "southeast"]; god.save(st)
            v.layout.set_explored(st["explored"])
            new = god.explorable()
            assert len(new) == 1 and new[0]["id"].startswith("land_")
            assert v.layout.width > w0 or v.layout.height > 70
            reg = new[0]
            assert not v.layout.rooms[reg["landmark"]].spots           # under fog until explored
            st = god.state(); st["explored"].append(reg["id"]); god.save(st)
            v.layout.set_explored(st["explored"])
            assert v.layout.rooms[reg["landmark"]].spots
            assert god.free_lots()                                      # new building lots out there
            _, s = srv.req("GET", "/api/state")
            assert any(r["id"] == reg["id"] for r in s["layout"]["regions"])


def test_creatures_and_gems_from_library_trips(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            quest = {"id": "q9", "title": "Budget template shop", "idea": "Sell budget templates to freelancers."}
            god.rng.random = lambda: 0.1                    # a creature (not a gem)
            god.on_trip_find(v.engine.characters["ada"], quest)
            e = v.db.one("SELECT id FROM god_events WHERE kind='find' AND status='open'")
            ev = god.get_event(e["id"])
            assert ev["data"]["type"] == "creature" and ev["data"]["element"] == "gold"
            assert srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "keep"})[0] == 200
            cr = god.creatures()
            assert len(cr) == 1 and cr[0]["finder"] == "ada"
            _, g = srv.req("GET", "/api/god")
            assert g["creatures"][0]["species"] == cr[0]["species"]
            f0 = god.state()["favor"]
            god.creature_income()
            assert god.state()["favor"] > f0
            # a gem of insight
            god.rng.random = lambda: 0.7                    # a gem this time
            ev = god._create("find", *god._card_find({"finder": "milo", "quest": quest}))
            assert ev["data"]["type"] == "gem"
            assert srv.req("POST", f"/api/god/decide/{ev['id']}", {"option": "keep"})[0] == 200
            assert god.state()["insight_gems"][0]["idea"] == "Budget template shop"


def test_librarian_asks_before_moving_a_file_out(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v, god = srv.vault, srv.vault.god
            v.work.casual_enabled = False
            lib = v.library
            lib.ensure()
            f = lib.root / "Library" / "General" / "Old cat recipes.md"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("Recipes for cat food from 1998.")
            lib.scan()
            d = dict(v.db.one("SELECT id, path, title, summary FROM documents WHERE title='Old cat recipes'"))
            god.propose_retire(v.engine.characters["iris"], d, "Nothing to do with making money online.")
            e = v.db.one("SELECT id FROM god_events WHERE kind='retire' AND status='open'")
            assert e and f.exists()                         # nothing moves without a yes
            assert srv.req("POST", f"/api/god/decide/{e['id']}", {"option": "retire"})[0] == 200
            assert not f.exists()
            moved = lib.root / "Archive" / "Removed from Library" / "Old cat recipes.md"
            assert moved.exists() and moved.read_text().startswith("Recipes")
            assert not v.db.one("SELECT 1 FROM documents WHERE id=?", (d["id"],))
