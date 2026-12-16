"""Several villages: create one with its own theme and mission, switch to it, send an envoy home."""
from pathlib import Path

import pytest

from fake_ollama import FakeOllama
from test_api import Running
from test_work import fast, wait_for  # noqa: F401
from vault_server import villages


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setattr(villages, "REGISTRY", tmp_path / "villages.json")
    monkeypatch.setattr(villages, "VILLAGES_DIR", tmp_path / "villages")
    return tmp_path


def test_create_switch_and_send_an_envoy(fast, reg):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        fast["village"] = {"slug": "home", "name": "The Village", "theme": "village"}
        with Running(fast) as srv:
            srv.vault.base_config = dict(fast)
            _, vs = srv.req("GET", "/api/villages")
            assert vs["current"] == "home" and [v["slug"] for v in vs["villages"]] == ["home"]
            assert srv.req("POST", "/api/villages", {"name": "Neon City", "theme": "nope", "purpose": "x"})[0] == 400
            code, nv = srv.req("POST", "/api/villages", {"name": "Neon City", "theme": "city",
                                                         "purpose": "Ideas for selling AI services to local shops"})
            assert code == 200 and nv["slug"] == "neon-city"
            home_ada = srv.vault.repo.get("ada")["name"]
            code, sw = srv.req("POST", "/api/villages/switch", {"slug": "neon-city"})
            assert code == 200 and sw["village"]["theme"] == "city"
            v2 = srv.vault_now()
            assert v2.village["slug"] == "neon-city" and v2.layout.data["theme"] == "city"
            assert Path(v2.config["database"]["path"]).parent.parent == reg / "villages" / "neon-city"
            assert v2.repo.get("ada")["name"] != home_ada                 # its own residents
            assert "local shops" in v2.work.focus()["topic"]               # its own mission
            _, st = srv.req("GET", "/api/state")
            assert st["village_info"]["name"] == "Neon City"
            # an envoy goes home with this village's ideas
            code, r = srv.req("POST", "/api/villages/envoy", {"cid": "ada", "to": "home"})
            assert code == 200 and not v2.repo.get("ada"), r
            assert srv.req("POST", "/api/villages/envoy", {"cid": "overseer", "to": "home"})[0] == 400
            code, _ = srv.req("POST", "/api/villages/switch", {"slug": "home"})
            v1 = srv.vault_now()
            names = [c["name"] for c in v1.repo.list()]
            assert r["sent"] in names                                     # the envoy walked in
            inbox = Path(v1.config["files"]["root"]) / "Inbox"
            assert any("Ideas from Neon City" in p.name for p in inbox.iterdir())
