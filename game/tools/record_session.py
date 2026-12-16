"""Record a village session (real backend + stand-in model) for replay_server.py. Developer tool.

    python game/tools/record_session.py [seconds]
"""
import base64
import json
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from fake_ollama import FakeOllama  # noqa: E402
from test_api import Running  # noqa: E402
from vault_server.art import characters  # noqa: E402
from vault_server.config import load_config  # noqa: E402

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 90
tmp = Path(tempfile.mkdtemp())
cfg = load_config(path=tmp / "none.toml", overrides={
    "database": {"path": str(tmp / "v.db"), "backup_dir": str(tmp / "b")},
    "tools": {"web": False},
    "simulation": {"seed": 99, "time_mode": "fast", "minutes_per_real_second": 3.0, "tick_seconds": 0.5},
})
if len(sys.argv) > 2:          # e.g. "city": record a city-themed village (for screenshots)
    cfg["village"] = {"slug": "home", "name": sys.argv[2].capitalize() + " Test", "theme": sys.argv[2]}
msgs = []
with FakeOllama(delay=0.8) as fake:
    cfg["ollama"]["base_url"] = fake.url
    with Running(cfg) as srv:
        v = srv.vault
        v.work.idea_gap_seconds = 10
        fake.owner_question = "Which online platforms do you already have accounts on?"
        srv.req("PUT", "/api/focus", {"preset": "online_ideas", "owner_name": "The GOD", "talks_at_once": 2,
                                      "talk_length": 10})
        v.engine.clock.minutes = max(v.engine.clock.minutes, 9 * 60)
        from pathlib import Path as _P
        fr = _P(v.library.root)
        (fr / "Library" / "Marketing").mkdir(parents=True, exist_ok=True)
        (fr / "Library" / "Marketing" / "Etsy pricing notes.md").write_text("Printable planners sell for $5-12.")
        (fr / "My Businesses" / "CR8V Computing.md").write_text("# CR8V Computing\nMobile PC repair and upkeep.")
        (fr / "Inbox" / "ideas from my phone.txt").write_text("Template packs for freelancers; budget sheets.")
        v.resources.assess()
        # a head start: a few things already planted, so the village isn't bare
        for kind, room, plot in [("tree", "orchard", [42, 16]), ("tree", "orchard", [44, 19]), ("crop", "garden", [14, 16]),
                                 ("crop", "garden", [15, 16]), ("flowers", "comms", [21, 14])]:
            v.engine.life._add(kind, room, plot, "ada", v.engine.clock.minutes - 1000)
        v.engine.life.grow(v.engine.clock.minutes + 20)
        # the God game: the woods explored, one idea's building finished, another going up, a child, decisions
        god = v.god
        st = god.state(); st.update(explored=["east"], favor=34, wood=5, mood=72); god.save(st)
        v.layout.set_explored(["east"])
        done = god.plan_building("Template House", "Budget template packs for freelancers.", "rq1")
        lots = god.free_lots()
        god.start_building(done["id"], lots[0]["id"])
        god.finish_building(done["id"])
        b2 = god.plan_building("Guide House", "Printable PC care guides.", "rq2")
        god.start_building(b2["id"], god.free_lots()[0]["id"])
        v.db.execute("UPDATE village_buildings SET progress=3 WHERE id=?", (b2["id"],))
        god._update_site_object(b2["id"])
        v.db.execute("DELETE FROM god_events")
        x, y = sorted(["ada", "milo"])
        v.db.execute("INSERT OR REPLACE INTO relationships(a_id, b_id, familiarity) VALUES (?,?,?)", (x, y, 0.8))
        st = god.state(); st["marriages"] = [["ada", "milo"]]; god.save(st)
        god.have_child(v.engine.characters["ada"], v.engine.characters["milo"])
        st = god.state(); st["last_birth_vm"] = -5000; god.save(st)
        v.db.execute("INSERT OR REPLACE INTO relationships(a_id, b_id, familiarity) VALUES (?,?,?)",
                     tuple(sorted(["rosa", "theo"])) + (0.7,))
        god._create("wedding", *god._card_wedding())
        god._create("storm", *god._card_storm())
        god.announce("This week: only ideas I can start for under $50. No ads, no cold calls.")
        stop = threading.Event()

        def listen():
            r = urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/api/stream", timeout=SECONDS + 60)
            t0 = time.time()
            while not stop.is_set():
                line = r.readline()
                if line.startswith(b"data: "):
                    m = json.loads(line[6:])
                    m["_t"] = round(time.time() - t0, 2)
                    msgs.append(m)
        threading.Thread(target=listen, daemon=True).start()
        time.sleep(3)
        v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "milo", "research")
        time.sleep(SECONDS / 2)
        srv.req("POST", "/api/missions", {"instruction": "Write a one-page guide to keeping a home PC healthy."})
        srv.req("POST", "/api/trips/rosa")
        time.sleep(max(5, SECONDS / 2 - 70))
        srv.req("POST", "/api/meeting")
        time.sleep(70)
        stop.set()

        def raw(path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{path}", method="POST" if body else "GET",
                                         data=json.dumps(body).encode() if body else None,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()

        routes, binary = {}, {}
        for path in ["/api/missions", "/api/conversations?limit=30", "/api/conversations?limit=40", "/api/system",
                     "/api/models", "/api/world", "/api/quests", "/api/memories?limit=80", "/api/resources",
                     "/api/art/looks", "/api/art/objects.json", "/api/providers", "/api/focus", "/api/settings/models", "/api/questions", "/api/files", "/api/briefs", "/api/god", "/api/command", "/api/tools",
                     "/api/villages", "/api/relationships"]:
            routes[path] = srv.req("GET", path)[1]
        for m in routes["/api/missions"][:3]:
            routes[f"/api/missions/{m['id']}"] = srv.req("GET", f"/api/missions/{m['id']}")[1]
        for c in routes["/api/conversations?limit=40"][:20]:
            routes[f"/api/conversations/{c['id']}"] = srv.req("GET", f"/api/conversations/{c['id']}")[1]
        state = srv.req("GET", "/api/state")[1]
        for ch in state["characters"]:
            cid = ch["id"]
            routes[f"/api/conversations?limit=5&character={cid}"] = srv.req("GET", f"/api/conversations?limit=5&character={cid}")[1]
            binary[f"/api/art/character/{cid}.png"] = base64.b64encode(raw(f"/api/art/character/{cid}.png")).decode()
        routes["/api/conversations?limit=40&between=ada,milo"] = srv.req("GET", "/api/conversations?limit=40&between=ada,milo")[1]
        binary["/api/art/map.png"] = base64.b64encode(raw("/api/art/map.png")).decode()
        binary["/api/art/wild.png"] = base64.b64encode(raw("/api/art/wild.png")).decode()
        binary["/api/art/objects.png"] = base64.b64encode(raw("/api/art/objects.png")).decode()
        previews = {p: base64.b64encode(raw("/api/art/preview.png", {"appearance": {"preset": p}})).decode()
                    for p in characters.PRESETS}
out = {"state": state, "messages": [m for m in msgs if m.get("kind") in ("tick", "event", "world_changed", "resources", "god_changed")],
       "routes": routes, "binary": binary, "previews": previews}
dest = ROOT / "game" / "tools" / "sample_session.json"
dest.write_text(json.dumps(out))
print("recorded", len(out["messages"]), "messages,", len(routes), "routes ->", dest)
