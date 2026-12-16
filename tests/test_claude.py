"""Claude as a brain: key handling, the Overseer on Claude, limits and the local fallback."""
import json
import time

from fake_anthropic import FakeAnthropic
from fake_ollama import FakeOllama
from test_api import Running, fast_cfg  # noqa: F401
from test_work import calm_pc, fast, wait_for  # noqa: F401

KEY = "sk-ant-test-0000000000000000000000000000"


def test_key_is_stored_locally_masked_and_validated(fast_cfg, tmp_path):
    with Running(fast_cfg) as srv:
        code, st = srv.req("GET", "/api/providers")
        assert code == 200 and st["anthropic"]["connected"] is False
        code, e = srv.req("PUT", "/api/providers/anthropic", {"api_key": "hello"})
        assert code == 400 and "sk-ant-" in e["error"]
        # a Claude brain is refused while Claude isn't connected
        code, e = srv.req("PATCH", "/api/characters/overseer", {"provider": "anthropic", "model": "claude-sonnet-5-5"})
        assert code == 400 and "not connected" in e["error"]
        code, st = srv.req("PUT", "/api/providers/anthropic", {"api_key": KEY, "daily_cap": 20})
        assert st["anthropic"]["connected"] and st["daily_cap"] == 20
        assert KEY not in json.dumps(st) and st["anthropic"]["key"].startswith("sk-ant-")
        assert json.loads((tmp_path / "secrets.json").read_text())["anthropic"] == KEY
        _, cat = srv.req("GET", "/api/models")
        assert [p["connected"] for p in cat["providers"]][:2] == [True, True]
        assert cat["cloud_models"]["anthropic"][0]["name"] == "claude-sonnet-5-5"
        code, c = srv.req("PATCH", "/api/characters/overseer", {"provider": "anthropic", "model": "claude-sonnet-5-5"})
        assert code == 200 and c["provider"] == "anthropic"
        assert srv.req("PATCH", "/api/characters/overseer", {"provider": "anthropic", "model": "gemma4:e4b"})[0] == 400
        _, ev = srv.req("GET", "/api/events?type=settings")
        assert not any(KEY in e["summary"] for e in ev)
        code, st = srv.req("PUT", "/api/providers/anthropic", {"remove_key": True})
        assert st["anthropic"]["connected"] is False


def test_overseer_on_claude_reviews_ideas_and_falls_back_when_claude_fails(fast):
    with FakeOllama(delay=0.02) as fake:
        claude = FakeAnthropic(FakeOllama.__new__(FakeOllama))
        # give the stand-in Claude the same answering logic and counters as the stand-in local model
        claude.brain = fake
        fast["ollama"]["base_url"] = fake.url
        try:
            with Running(fast) as srv:
                v = srv.vault
                calm_pc(v)
                v.cloud.base_url = claude.url
                srv.req("PUT", "/api/providers/anthropic", {"api_key": KEY})
                srv.req("PATCH", "/api/characters/overseer", {"provider": "anthropic", "model": "claude-sonnet-5-5"})
                code, t = srv.req("POST", "/api/characters/overseer/test", {})
                assert code == 200 and t["provider"] == "anthropic" and t["model"] == "claude-sonnet-5-5"
                assert claude.calls[-1]["body"]["model"] == "claude-sonnet-5-5"
                assert "Overseer" in claude.calls[-1]["body"]["system"]
                # an agreed idea is reviewed by Claude, not by the local model
                v.work.rng.random = lambda: 0.0
                v.work.idea_gap_seconds = 0
                local_reviews = fake.quest_reviews
                v.loop.call_soon_threadsafe(v.work.on_encounter, "ada", "milo", "garden")
                wait_for(lambda: v.db.one("SELECT COUNT(*) n FROM quests WHERE status='pending'")["n"] == 1, timeout=30)
                q = srv.req("GET", "/api/quests?status=pending")[1][0]
                assert "Claude (Anthropic): claude-sonnet-5-5" in q["reviewed_by"]
                assert any(c["body"]["tools"][0]["input_schema"].get("properties", {}).get("notes_for_owner")
                           for c in claude.calls)
                _, prov = srv.req("GET", "/api/providers")
                assert prov["usage_today"]["requests"] >= 2 and prov["usage_today"]["input_tokens"] >= 240
                # Claude runs out of credit: the village keeps going on the local model and says so once
                claude.fail_with = (400, "Your credit balance is too low to access the Anthropic API.")
                code, t = srv.req("POST", "/api/characters/overseer/test", {})
                assert code == 200 and t["line"]
                _, ev = srv.req("GET", "/api/events?type=models")
                assert any("couldn't use Claude" in e["summary"] and "credit" in e["summary"] for e in ev)
                # daily cap
                claude.fail_with = None
                srv.req("PUT", "/api/providers/anthropic", {"daily_cap": 1})
                calls = len(claude.calls)
                srv.req("POST", "/api/characters/overseer/test", {})
                assert len(claude.calls) == calls, "over the daily cap, Claude is not called"
        finally:
            claude.close()
