"""Brains: per-character models, the model catalog, downloads, the Supervisor."""
import json
import time

import pytest

from fake_ollama import FakeOllama
from test_api import Running, fast_cfg  # noqa: F401  (fixture re-export)
from vault_server.characters.repo import CharacterError
from vault_server.inference import brains


def test_fit_labels():
    assert brains.fit(4.6, 8.0)["fit"] == "good"
    assert brains.fit(7.2, 8.0)["fit"] == "tight"
    assert brains.fit(9.3, 8.0)["fit"] == "too_big"
    assert brains.fit(5.0, None)["fit"] == "unknown" and "fit_label" in brains.fit(1, 8)
    assert brains.same_model("llama3", "llama3:latest") and not brains.same_model("qwen3:4b", "qwen3:8b")


def test_resolve_defaults_and_overrides():
    d = {"overseer": "big", "worker": "small"}
    assert brains.resolve({"is_overseer": True}, d) == ("ollama", "big")
    assert brains.resolve({"is_overseer": False}, d) == ("ollama", "small")
    assert brains.resolve({"provider": "ollama", "model": "qwen3:8b"}, d) == ("ollama", "qwen3:8b")
    assert brains.resolve({"provider": "anthropic", "model": ""}, d) == ("ollama", "small")


def test_character_brain_is_saved_validated_and_cleared(world):
    _, _, repo, _, _ = world
    c = repo.update("ada", {"provider": "ollama", "model": "qwen3:8b"})
    assert (c["provider"], c["model"]) == ("ollama", "qwen3:8b")
    with pytest.raises(CharacterError, match="not connected"):
        repo.update("ada", {"provider": "anthropic", "model": "claude-something"})
    with pytest.raises(CharacterError, match="Unknown AI provider"):
        repo.update("ada", {"provider": "skynet", "model": "x"})
    c = repo.update("ada", {"model": ""})
    assert c["model"] is None and c["provider"] is None
    c = repo.update("ada", {"appearance": {"hair": "braids", "hair_color": "red"}})
    assert c["appearance"]["hair"] == "braids" and "suit" in c["appearance"]


def test_supervisor_seeded_and_added_to_existing_vaults(world):
    db, _, repo, _, _ = world
    ids = [c["id"] for c in repo.list()]
    assert "june" in ids and repo.get("june")["role"] == "supervisor"
    # an existing vault from before the Supervisor existed gets her once ...
    for table, col in (("character_state", "character_id"), ("relationships", "a_id"), ("relationships", "b_id"),
                       ("events", "actor_id"), ("characters", "id")):
        db.execute(f"DELETE FROM {table} WHERE {col}='june'")
    db.set_kv("settings", "seeds_known", [i for i in ids if i != "june"])
    assert repo.seed_if_empty() == 1 and repo.get("june")
    # ... but someone the owner deleted is never brought back
    repo.delete("june")
    assert repo.seed_if_empty() == 0 and repo.get("june") is None


def wait_for(fn, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(0.1)
    raise AssertionError("timed out")


def test_catalog_download_and_test_line(fast_cfg):
    with FakeOllama(delay=0.05) as fake:
        fast_cfg["ollama"]["base_url"] = fake.url
        with Running(fast_cfg) as srv:
            code, cat = srv.req("GET", "/api/models")
            assert code == 200 and cat["ollama_reachable"]
            assert [p["id"] for p in cat["providers"]] == ["ollama", "anthropic", "openai"]
            assert [p["connected"] for p in cat["providers"]] == [True, False, False]
            rec = {m["name"]: m for m in cat["recommended"]}
            assert rec["gemma4:e4b"]["installed"] is True and rec["qwen3:8b"]["installed"] is False
            assert rec["gemma4:e4b"]["label"] == "Gemma 4 E4B"
            if cat["ai_mode"] == "cpu":       # this test machine has no graphics card: fit is judged by RAM
                assert rec["qwen3.5:2b"]["fit_label"].startswith(("Runs on the processor", "Big for")) or \
                    cat["ram_gb"] < 9
            elif (cat.get("vram_gb") or 0) >= 10:
                assert rec["gemma4:e4b"]["fit"] in ("good", "unknown")
            else:                             # small graphics memory (e.g. an 8 GB Apple Silicon Mac): any honest verdict
                assert rec["gemma4:e4b"]["fit"] in ("good", "unknown", "tight", "too_big")
            assert "Overseer Halden Reyes" in cat["used_by"]["gemma4:e4b"]
            # downloads need explicit confirmation
            code, e = srv.req("POST", "/api/models/pull", {"name": "qwen3:8b"})
            assert code == 400 and "confirm" in e["error"]
            code, st = srv.req("POST", "/api/models/pull", {"name": "qwen3:8b", "confirm": True})
            assert code == 200 and st["state"] == "downloading"
            wait_for(lambda: srv.vault.downloads.status["qwen3:8b"]["state"] == "done")
            code, cat = srv.req("GET", "/api/models")
            assert {m["name"]: m for m in cat["recommended"]}["qwen3:8b"]["installed"] is True
            srv.req("POST", "/api/models/pull", {"name": "missing:1b", "confirm": True})
            wait_for(lambda: srv.vault.downloads.status["missing:1b"]["state"] == "failed")
            # assign the new brain and hear the character speak with it
            code, c = srv.req("PATCH", "/api/characters/rosa", {"provider": "ollama", "model": "qwen3:8b"})
            assert code == 200 and c["model"] == "qwen3:8b"
            code, line = srv.req("POST", "/api/characters/rosa/test", {})
            assert code == 200 and line["model"] == "qwen3:8b" and line["line"]
            code, line = srv.req("POST", "/api/characters/milo/test", {"model": "qwen2.5-coder:7b"})
            assert code == 200 and line["model"] == "qwen2.5-coder:7b"
            code, line = srv.req("POST", "/api/characters/milo/test", {"model": "not-installed:1b"})
            assert code == 503 and "not found" in line["error"]
            assert srv.req("POST", "/api/characters/nobody/test", {})[0] == 404


def test_art_is_drawn_by_code_and_served(fast_cfg, tmp_path):
    import io
    import struct
    with Running(fast_cfg) as srv:
        import urllib.request
        def get(path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{path}", method="POST" if body else "GET",
                                         data=json.dumps(body).encode() if body else None,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=240) as r:       # slow test computers draw the map slowly
                return r.headers.get("Content-Type"), r.read()
        ct, png = get("/api/art/map.png")
        assert ct == "image/png" and png[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", png[16:24])
        assert (w, h) == (100 * 16, 70 * 16)
        ct, sheet = get("/api/art/character/ada.png")
        assert struct.unpack(">II", sheet[16:24]) == (64, 96)
        _, meta = get("/api/art/objects.json")
        assert "tree_3" in json.loads(meta)["frames"]
        _, looks = get("/api/art/looks")
        looks = json.loads(looks)
        assert "ponytail" in looks["parts"]["hair"] and "overseer" in looks["presets"]
        _, a = get("/api/art/preview.png", {"appearance": {"preset": "chef"}})
        _, b = get("/api/art/preview.png", {"appearance": {"preset": "chef", "hat": "cap"}})
        assert a != b and a[:8] == b"\x89PNG\r\n\x1a\n"


def test_a_model_can_be_put_on_the_processor(fast_cfg):
    from fake_ollama import FakeOllama
    from test_api import Running
    with FakeOllama() as fake:
        fast_cfg["ollama"]["base_url"] = fake.url
        with Running(fast_cfg) as srv:
            v = srv.vault
            code, d = srv.req("PUT", "/api/models/placement", {"model": "qwen3.5:9b", "on_processor": True})
            assert code == 200 and d["cpu_models"] == ["qwen3.5:9b"]
            assert "qwen3.5:9b" in v.client.cpu_models
            body = {}
            orig = v.client._request
            v.client._request = lambda m, p, b=None, timeout=None: body.update(b or {}) or {"message": {"content": "{}"}}
            v.client.chat_sync("qwen3.5:9b", [{"role": "user", "content": "hi"}])
            assert body["options"]["num_gpu"] == 0
            body.clear()
            v.client.chat_sync("qwen3.5:2b", [{"role": "user", "content": "hi"}])
            assert "num_gpu" not in (body.get("options") or {})
            v.client._request = orig
            code, d = srv.req("PUT", "/api/models/placement", {"model": "qwen3.5:9b", "on_processor": False})
            assert d["cpu_models"] == []
            assert srv.req("PUT", "/api/models/placement", {"model": ""})[0] == 400
            _, cat = srv.req("GET", "/api/models")
            assert cat["cpu_models"] == []


def test_give_every_resident_one_model_and_the_overseer_another(fast_cfg):
    from fake_ollama import FakeOllama
    from test_api import Running
    with FakeOllama() as fake:
        fast_cfg["ollama"]["base_url"] = fake.url
        with Running(fast_cfg) as srv:
            srv.req("PATCH", "/api/characters/ada", {"provider": "ollama", "model": "gemma4:e4b"})
            code, d = srv.req("POST", "/api/models/assign", {"model": "qwen3.5:2b", "group": "residents"})
            assert code == 200 and d["models"]["worker"] == "qwen3.5:2b" and "Ada Voss" in d["reset"]
            code, d = srv.req("POST", "/api/models/assign", {"model": "qwen3.5:9b", "group": "overseer"})
            assert code == 200 and d["models"]["overseer"] == "qwen3.5:9b"
            assert srv.req("POST", "/api/models/assign", {"model": "x", "group": "everyone"})[0] == 400
            v = srv.vault
            chars = v.engine.characters
            assert brains.resolve(chars["ada"], v.models())[1] == "qwen3.5:2b"
            assert brains.resolve(chars["overseer"], v.models())[1] == "qwen3.5:9b"
