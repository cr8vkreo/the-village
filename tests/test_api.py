"""End-to-end: the real server on a real port, a real HTTP client, a fake Ollama."""
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn

from fake_ollama import FakeOllama
from vault_server.api.app import create_app
from vault_server.vault import Vault


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Running:
    def __init__(self, cfg):
        self.port = free_port()
        self.vault = Vault(cfg)
        self.app = create_app(self.vault)
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port,
                                                    log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("server did not start")

    def __exit__(self, *a):
        self.server.should_exit = True
        self.thread.join(10)

    def vault_now(self):
        """The running village (the owner may have switched to another one)."""
        return self.app.state.vault

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
                                   headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


@pytest.fixture
def fast_cfg(cfg):
    cfg["simulation"]["tick_seconds"] = 0.1
    cfg["simulation"]["minutes_per_real_second"] = 10
    return cfg


def test_full_api_with_ollama_available(fast_cfg):
    with FakeOllama(delay=0.05) as fake:
        fast_cfg["ollama"]["base_url"] = fake.url
        with Running(fast_cfg) as srv:
            code, state = srv.req("GET", "/api/state")
            assert code == 200 and len(state["characters"]) == 9 and len(state["runtime"]) == 9
            assert {r["id"] for r in state["layout"]["rooms"]} >= {"overseer", "research", "archives", "engineering",
                                                                   "inspection", "comms", "cafeteria", "server"}
            # create / edit / delete via API
            code, c = srv.req("POST", "/api/characters", {"name": "Iris Moe", "role": "archivist"})
            assert code == 201
            code, bad = srv.req("POST", "/api/characters", {"name": "", "role": "archivist"})
            assert code == 400 and "error" in bad
            code, c2 = srv.req("PUT", f"/api/characters/{c['id']}", {"specialty": "Maps"})
            assert c2["specialty"] == "Maps"
            code, detail = srv.req("GET", f"/api/characters/{c['id']}")
            assert detail["runtime"]["room_id"] == "quarters"
            assert srv.req("DELETE", f"/api/characters/{c['id']}")[0] == 200
            assert srv.req("DELETE", "/api/characters/overseer")[0] == 400
            # setup check sees the fake Ollama and the configured model
            code, checks = srv.req("GET", "/api/setup")
            by = {c["id"]: c for c in checks}
            assert by["ollama"]["status"] == "ok" and by["model_overseer"]["status"] == "ok"
            # model settings change takes effect
            code, m = srv.req("PUT", "/api/settings/models", {"worker": "qwen2.5-coder:7b"})
            assert m["models"]["worker"] == "qwen2.5-coder:7b"
            code, checks = srv.req("GET", "/api/setup")
            assert {c["id"]: c for c in checks}["model_worker"]["status"] == "ok"
            code, m = srv.req("PUT", "/api/settings/models", {"overseer": "gemma4:31b"})
            code, checks = srv.req("GET", "/api/setup")
            assert {c["id"]: c for c in checks}["model_overseer"]["status"] == "warn"
            srv.req("PUT", "/api/settings/models", {"overseer": "gemma4:e4b"})
            # probe through the gateway
            code, report = srv.req("POST", "/api/inference/probe", {"model": "gemma4:e4b"})
            assert report["verdict"].startswith("Suitable"), report
            assert fake.peak <= 2
            # system snapshot
            code, sysinfo = srv.req("GET", "/api/system")
            assert sysinfo["ollama"]["reachable"] and sysinfo["inference"]["completed"] >= 3
            # events are recorded and filterable
            code, ev = srv.req("GET", "/api/events?type=character")
            assert any("Iris Moe" in e["summary"] for e in ev)


def test_vault_runs_without_ollama_and_controls_work(fast_cfg):
    with Running(fast_cfg) as srv:  # base_url points at a closed port
        code, s1 = srv.req("GET", "/api/state")
        time.sleep(1.0)
        code, s2 = srv.req("GET", "/api/state")
        assert s2["clock"]["minutes"] > s1["clock"]["minutes"], "simulation keeps running without Ollama"
        code, checks = srv.req("GET", "/api/setup")
        assert {c["id"]: c for c in checks}["ollama"]["status"] == "fail"
        code, report = srv.req("POST", "/api/inference/probe", {})
        assert "not reachable" in report["verdict"]
        # pause / resume / emergency stop
        assert srv.req("POST", "/api/control/pause")[1]["simulation_paused"] is True
        _, a = srv.req("GET", "/api/state")
        time.sleep(0.5)
        _, b = srv.req("GET", "/api/state")
        assert a["clock"] == b["clock"]
        assert srv.req("POST", "/api/control/resume")[1]["simulation_paused"] is False
        code, stop = srv.req("POST", "/api/control/emergency-stop")
        assert stop["simulation_paused"] and stop["inference_paused"]
        code, ev = srv.req("GET", "/api/events?type=control")
        assert any("EMERGENCY STOP" in e["summary"] for e in ev)


def test_live_stream_and_browser_disconnect(fast_cfg):
    with Running(fast_cfg) as srv:
        r = urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/api/stream", timeout=10)
        kinds = []
        while "tick" not in kinds and len(kinds) < 50:
            line = r.readline().decode()
            if line.startswith("data: "):
                kinds.append(json.loads(line[6:])["kind"])
        r.close()  # browser goes away
        assert kinds[0] == "hello" and "tick" in kinds
        _, s1 = srv.req("GET", "/api/state")
        time.sleep(0.6)
        _, s2 = srv.req("GET", "/api/state")
        assert s2["clock"]["minutes"] > s1["clock"]["minutes"], "simulation continues after the interface disconnects"


def test_restart_recovery_through_vault_lifecycle(fast_cfg):
    with Running(fast_cfg) as srv:
        time.sleep(1.0)
        _, before = srv.req("GET", "/api/state")
    with Running(fast_cfg) as srv2:
        _, after = srv2.req("GET", "/api/state")
        assert after["clock"]["minutes"] >= before["clock"]["minutes"]
        _, ev = srv2.req("GET", "/api/events?type=system")
        assert any("Village online" in e["summary"] for e in ev)
        assert len(after["characters"]) == 9  # not re-seeded


def test_unclean_shutdown_is_detected(fast_cfg):
    v = Vault(fast_cfg)
    v.repo.seed_if_empty()
    v.db.set_kv("world_state", "clean_shutdown", False)  # as if the machine lost power
    v.db.close()
    with Running(fast_cfg) as srv:
        _, ev = srv.req("GET", "/api/events?type=system")
        assert any("recovered after an unexpected stop" in e["summary"] for e in ev)
