

def test_residents_plant_and_wander_all_over_the_village(world):
    """Wild planting and walks use open grass anywhere, never roads, water, buildings or crowded spots."""
    import random
    from vault_server.sim.activities import ACTIVITIES, VillageLife
    db, layout, repo, *_ = world
    life = VillageLife(db, layout, type("B", (), {"publish": lambda *a, **k: None, "broadcast": lambda *a, **k: None})(),
                       random.Random(3))
    spots = set()
    for _ in range(16):
        ok, p = life.possible("plant_wild_tree")
        assert ok
        x, y = p
        assert layout.zone_at(x + .5, y + .5) == "outdoors" and layout.walkable(x, y)
        assert (x, y) not in {tuple(q) for qs in layout.plots.values() for q in qs}
        life._add("tree", "wild", p, "ada", 0)
        spots.add((x // 10, y // 10))
    assert len(spots) >= 5                     # spread across the map, not one corner
    assert not life.possible("plant_wild_tree")[0]     # and it stops before the village turns into a forest
    pts = [tuple(r) for r in db.all("SELECT x, y FROM world_objects")]
    assert all(abs(a[0] - b[0]) > 1 or abs(a[1] - b[1]) > 1 for i, a in enumerate(pts) for b in pts[i + 1:])
    assert life.possible("pick_berries")[0] and len(ACTIVITIES) >= 25


def _life(world):
    import random
    from vault_server.sim.activities import VillageLife
    db, layout, *_ = world
    bus = type("B", (), {"publish": lambda *a, **k: None, "broadcast": lambda *a, **k: None})()
    return db, layout, VillageLife(db, layout, bus, random.Random(5))


def test_trees_can_be_chopped_and_grow_back(world):
    """A grown tree gives wood and leaves a stump; the stump sprouts and becomes a sapling again."""
    from vault_server.sim.activities import STUMP_REGROW_MINUTES
    db, layout, life = _life(world)
    life._add("tree", "wild", [30, 20], "ada", 0)
    assert life.chop(30, 20, 0)["error"].startswith("That's only a sapling")
    db.execute("UPDATE world_objects SET stage=3")
    res = life.chop(30, 20, 10)
    assert res == {"ok": True, "wood": 3}
    assert db.one("SELECT kind, stage FROM world_objects")["kind"] == "stump"
    assert not life.chop(30, 20, 11)["ok"]                    # nothing left to chop
    life.grow(10 + STUMP_REGROW_MINUTES)
    assert tuple(db.one("SELECT kind, stage FROM world_objects")) == ("stump", 1)
    life.grow(10 + 2 * STUMP_REGROW_MINUTES + 20)
    assert tuple(db.one("SELECT kind, stage FROM world_objects")) == ("tree", 0)


def test_map_trees_can_be_chopped_and_stay_chopped(world):
    """Trees painted on the map in the new lands: chopping one clears the tile for good."""
    db, layout, life = _life(world)
    layout.set_explored(list(layout.regions))
    d = layout.to_dict()
    assert d["trees"]
    x, y = d["trees"][0]
    assert not layout.walkable(x, y)
    assert life.chop(x, y, 0)["ok"]
    assert layout.walkable(x, y) and [x, y] not in layout.to_dict()["trees"]
    assert db.one("SELECT kind FROM world_objects WHERE x=? AND y=?", (x, y))["kind"] == "stump"
    # a fresh start remembers it
    from vault_server.world.layout import Layout
    fresh = Layout.load()
    fresh.set_explored(list(fresh.regions))
    fresh.restore_felled(db.get_kv("world_state", "felled_trees", []))
    assert fresh.walkable(x, y) and (x, y) not in fresh.trees


def test_villagers_pick_trees_to_chop(world):
    db, layout, life = _life(world)
    assert life.choppable() is None                           # nothing explored, no wild trees yet
    layout.set_explored(list(layout.regions))
    t = life.choppable()
    assert t and life._stand_by(t["x"], t["y"])
    ok, plot = life.possible("chop_tree")
    assert ok and plot
