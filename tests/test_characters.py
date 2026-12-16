import pytest

from conftest import build_world
from vault_server.characters.repo import CharacterError


def test_seed_creates_the_online_money_crew(world):
    _, _, repo, _, _ = world
    chars = repo.list()
    assert [c["role"] for c in chars] == ["overseer", "supervisor", "researcher", "archivist", "engineer", "inspector",
                                          "marketer", "seller", "receptionist"]
    assert chars[0]["is_overseer"] is True
    assert len({c["communication_style"] for c in chars}) == 9  # distinct voices


def test_create_uses_role_defaults_and_persists_across_restart(cfg):
    db, _, repo, _, _ = build_world(cfg)
    repo.seed_if_empty()
    c = repo.create({"name": "Nova Lin", "role": "researcher", "personality": "Thorough", "interests": ["birds"]})
    assert c["work_room"] == "research" and "web_search" in c["tools"]
    assert c["schedule"][0]["start"] == "00:00"
    db.close()
    db2, _, repo2, _, _ = build_world(cfg)  # "restart"
    again = repo2.get(c["id"])
    assert again["name"] == "Nova Lin" and again["interests"] == ["birds"] and again["personality"] == "Thorough"
    db2.close()


def test_update_profile(world):
    _, _, repo, _, _ = world
    updated = repo.update("ada", {"personality": "Calmer now", "appearance": {"hair": "#000000"}})
    assert updated["personality"] == "Calmer now"
    assert updated["appearance"]["hair"] == "#000000" and updated["appearance"]["preset"] == "ada"


@pytest.mark.parametrize("bad, msg", [
    ({"name": "X", "role": "wizard"}, "Unknown role"),
    ({"name": "X", "role": "engineer", "work_room": "moon"}, "not a room"),
    ({"name": "X", "role": "engineer", "schedule": [{"start": "00:00", "end": "12:00", "kind": "work", "room": "@work"}]},
     "must end at 24:00"),
    ({"name": "X", "role": "engineer", "schedule": [
        {"start": "00:00", "end": "08:00", "kind": "rest", "room": "@home"},
        {"start": "09:00", "end": "24:00", "kind": "work", "room": "@work"}]}, "gap or overlap"),
    ({"name": "X", "role": "overseer"}, "already has an Overseer"),
])
def test_validation_rejects_bad_profiles(world, bad, msg):
    _, _, repo, _, _ = world
    with pytest.raises(CharacterError, match=msg):
        repo.create(bad)


def test_soft_delete_keeps_record_and_overseer_is_protected(world):
    db, _, repo, _, engine = world
    repo.delete("theo")
    assert repo.get("theo") is None
    assert repo.get("theo", include_deleted=True)["name"] == "Theo Grant"
    engine.sync_characters()
    assert "theo" not in engine.runtime
    with pytest.raises(CharacterError, match="cannot be removed"):
        repo.delete("overseer")


def test_new_character_appears_in_simulation(world):
    _, _, repo, _, engine = world
    c = repo.create({"name": "Kit Ames", "role": "engineer"})
    engine.sync_characters()
    assert c["id"] in engine.runtime
    assert engine.runtime[c["id"]].room_id == "quarters"
