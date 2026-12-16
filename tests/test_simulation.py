"""Village map, walking, schedules, everyday activities, occupancy, encounters, recovery."""
import json
import math
from pathlib import Path

from conftest import build_world, run_ticks
from vault_server.sim.routine import JITTER_MINUTES, block_starts, routine_intent
from vault_server.world.layout import WALK_SPEED, Layout, step_along

ROOT_DIR = Path(__file__).resolve().parent.parent


def set_clock(engine, hhmm: str, day: int = 1):
    h, m = map(int, hhmm.split(":"))
    engine.clock.minutes = (day - 1) * 1440 + h * 60 + m


# ---------------- the map ----------------
def test_village_map_is_consistent():
    L = Layout.load()
    assert {"overseer", "comms", "research", "archives", "engineering", "inspection", "cafeteria", "server",
            "quarters", "garden", "orchard", "pond"} <= set(L.rooms)
    for room in L.rooms.values():
        if L.region_at(room.x0, room.y0):          # out in land nobody has explored yet: no places to stand
            assert room.spots == [], room.id
            continue
        assert room.spots and len(room.spots) == room.capacity, room.id
    L.set_explored(list(L.regions))
    for room in L.rooms.values():
        assert room.spots and len(room.spots) == room.capacity, room.id
        for s in room.spots:
            assert L.walkable(int(s.x), int(s.y)) and room.contains(s.x, s.y), (room.id, s)
    for name, plots in L.plots.items():
        for x, y in plots:
            assert L.walkable(x, y), (name, x, y)
    # every place can be reached from every other place
    a = L.rooms["quarters"].spots[0]
    for room in L.rooms.values():
        b = room.spots[-1]
        path = L.plan_path(a.x, a.y, b.x, b.y)
        assert path[-1] == [b.x, b.y]


def test_paths_never_cross_buildings_or_water():
    L = Layout.load()
    a, b = L.rooms["research"].spots[0], L.rooms["orchard"].spots[0]
    x, y, path = a.x, a.y, L.plan_path(a.x, a.y, b.x, b.y)
    while path:
        x, y, path = step_along(x, y, path, 0.05)
        assert L.walkable(int(x), int(y)), (x, y)
    assert (x, y) == (b.x, b.y)


def test_step_along_reaches_target():
    assert step_along(1.5, 1.5, [[4.5, 1.5], [4.5, 5.5]], dt=100) == (4.5, 5.5, [])


def test_no_teleporting_or_wall_walking_during_a_full_day(world):
    _, layout, _, _, engine = world
    dt = 0.5
    prev = {cid: (rt.x, rt.y) for cid, rt in engine.runtime.items()}
    engine.cfg["minutes_per_real_second"] = 4.0
    moved = set()
    for _ in range(int(1440 / 4 / dt)):
        engine.tick(dt)
        for cid, rt in engine.runtime.items():
            x0, y0 = prev[cid]
            assert math.hypot(rt.x - x0, rt.y - y0) <= WALK_SPEED * dt + 1e-6, (cid, x0, y0, rt.x, rt.y)
            assert layout.walkable(int(rt.x), int(rt.y)), (cid, rt.x, rt.y)
            if (rt.x, rt.y) != (x0, y0):
                moved.add(cid)
            prev[cid] = (rt.x, rt.y)
    assert moved >= {"ada", "milo", "rosa", "theo", "june"}


# ---------------- schedules ----------------
def test_routine_intents_follow_schedule(world):
    _, _, repo, _, engine = world
    ada = repo.get("ada")
    names = engine.room_names
    assert routine_intent(ada, 1, 10 * 60, names).room_id == "research"
    lunch = routine_intent(ada, 1, 12 * 60 + 30, names)
    assert lunch.room_id == "cafeteria" and lunch.state_on_arrival == "taking_break"
    assert routine_intent(ada, 1, 3 * 60, names).room_id == "quarters"
    assert routine_intent(repo.get("overseer"), 1, 3 * 60, names).room_id == "overseer"


def test_jitter_is_bounded_and_varies_by_day(world):
    _, _, repo, _, _ = world
    ada = repo.get("ada")
    d1, d2 = block_starts(ada, 1), block_starts(ada, 2)
    for (s, b) in d1:
        h, m = map(int, b["start"].split(":"))
        assert abs(s - (h * 60 + m)) <= JITTER_MINUTES
    assert [s for s, _ in d1] != [s for s, _ in d2]


def test_without_village_life_people_go_where_the_schedule_says(world):
    _, _, _, _, engine = world
    engine.life.enabled = False
    set_clock(engine, "09:30")
    run_ticks(engine, 60)
    expected = {"ada": "research", "milo": "archives", "rosa": "engineering", "theo": "inspection",
                "overseer": "overseer", "june": "comms"}
    for cid, room in expected.items():
        rt = engine.runtime[cid]
        assert rt.room_id == room and not rt.path, (cid, rt.room_id, rt.path)
    assert engine.runtime["ada"].state == "waiting_for_assignment"


def test_schedule_edit_replans(world):
    _, _, repo, _, engine = world
    engine.life.enabled = False
    set_clock(engine, "10:00")
    run_ticks(engine, 60)
    repo.update("rosa", {"schedule": [{"start": "00:00", "end": "24:00", "kind": "work", "room": "server"}]})
    engine.sync_characters()
    run_ticks(engine, 60)
    assert engine.runtime["rosa"].room_id == "server"


# ---------------- village life ----------------
def test_idle_residents_do_village_activities_that_change_the_village(world):
    db, _, _, bus, engine = world
    engine.cfg["minutes_per_real_second"] = 6.0
    set_clock(engine, "08:00")
    run_ticks(engine, 600)                         # one vault day of village life
    texts = [e["summary"] for e in bus.recent(500, type="village")]
    assert texts, "idle residents should get things done around the village"
    objs = engine.life.objects()
    stats = engine.life.stats()
    assert objs or stats["meals"] or stats["fish"], (texts, stats)
    acts = {cur["activity"] for cur in engine.life.current.values()}
    assert acts, "everyone off-duty has an activity"
    # activities only happen where they belong: on plots, or out on open grass
    for o in objs:
        if o["location_id"] == "wild":
            assert engine.layout.zone_at(o["x"] + .5, o["y"] + .5) == "outdoors"
        else:
            assert [o["x"], o["y"]] in engine.layout.plots[o["location_id"]]


def test_trees_and_crops_grow_over_time(world):
    db, _, _, _, engine = world
    life = engine.life
    life._add("tree", "orchard", [42, 16], "ada", 0.0)
    life._add("crop", "garden", [14, 16], "ada", 0.0)
    for m in range(0, 3 * 1440, 10):
        life.grow(float(m))
    stages = {o["kind"]: o["stage"] for o in life.objects()}
    assert stages == {"tree": 3, "crop": 3}


def test_overseer_stays_in_town_hall(world):
    _, _, _, _, engine = world
    set_clock(engine, "10:00")
    run_ticks(engine, 60)
    assert engine.runtime["overseer"].room_id == "overseer"


# ---------------- occupancy ----------------
def test_full_place_overflow_does_not_stack(world):
    _, layout, repo, _, engine = world
    engine.life.enabled = False
    for i in range(4):  # Machine House capacity is 3
        repo.create({"name": f"Tech {i}", "role": "engineer",
                     "schedule": [{"start": "00:00", "end": "24:00", "kind": "work", "room": "server"}]})
    engine.sync_characters()
    run_ticks(engine, 90)
    techs = [rt for cid, rt in engine.runtime.items() if cid.startswith("tech")]
    assert all(rt.room_id == "server" for rt in techs)
    assert sum(1 for rt in techs if rt.spot_index is None) == 1
    spots = {(round(rt.x, 2), round(rt.y, 2)) for rt in techs}
    assert len(spots) == 4


# ---------------- encounters & events ----------------
def test_encounters_recorded_with_cooldown(world):
    db, _, _, bus, engine = world
    engine.life.enabled = False
    set_clock(engine, "12:00")
    run_ticks(engine, 120)
    enc = bus.recent(100, type="encounter")
    assert enc, "people sharing the café should acknowledge each other"
    pairs = [tuple(sorted((e["actor_id"], e["data"]["with"]))) for e in enc]
    assert len(pairs) == len(set(pairs)), "same pair should not re-greet within the cooldown"


def test_movement_events_have_reasons(world):
    _, _, _, bus, engine = world
    set_clock(engine, "07:40")
    run_ticks(engine, 30)
    moves = bus.recent(50, type="movement")
    assert moves and all("(" in e["summary"] for e in moves)


# ---------------- pause ----------------
def test_pause_freezes_world(world):
    _, _, _, _, engine = world
    run_ticks(engine, 5)
    engine.set_paused(True)
    before = (engine.clock.minutes, {c: (r.x, r.y) for c, r in engine.runtime.items()})
    run_ticks(engine, 20)
    after = (engine.clock.minutes, {c: (r.x, r.y) for c, r in engine.runtime.items()})
    assert before == after


# ---------------- restart recovery ----------------
def test_restart_restores_positions_goals_and_clock(cfg):
    db, _, repo, _, engine = build_world(cfg)
    repo.seed_if_empty()
    engine.load()
    set_clock(engine, "07:40")
    run_ticks(engine, 4)
    walking = [cid for cid, rt in engine.runtime.items() if rt.path]
    assert walking
    engine.save()
    saved = {cid: (rt.x, rt.y, rt.facing, rt.state, json.dumps(rt.goal), json.dumps(rt.path))
             for cid, rt in engine.runtime.items()}
    clock = engine.clock.minutes
    db.close()

    db2, _, _, _, engine2 = build_world(cfg)
    engine2.load()
    assert engine2.clock.minutes == clock
    for cid, rt in engine2.runtime.items():
        assert (rt.x, rt.y, rt.facing, rt.state, json.dumps(rt.goal), json.dumps(rt.path)) == saved[cid]
    run_ticks(engine2, 60)
    assert all(not engine2.runtime[c].path or engine2.runtime[c].goal for c in walking)
    db2.close()


def test_migrations_are_idempotent_and_backup_on_upgrade(cfg, tmp_path):
    db, *_ = build_world(cfg)
    assert db.schema_version() == sorted(p.stem for p in (ROOT_DIR / "vault_server" / "migrations").glob("*.sql"))[-1]
    db.close()
    db2, *_ = build_world(cfg)
    assert db2.applied_migrations == []
    assert db2.backup() and list((tmp_path / "backups").glob("*.db"))
    db2.close()
