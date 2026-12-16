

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
