"""Model request queue, the hard 2-job limit, and behaviour when Ollama is missing or failing."""
import asyncio

import pytest

from fake_ollama import FakeOllama
from vault_server.config import clamp_concurrency
from vault_server.inference.gateway import InferenceGateway, InferenceStopped
from vault_server.inference.ollama_client import OllamaClient, OllamaError, OllamaUnavailable
from vault_server.inference.probe import probe_model


def test_config_can_never_exceed_two():
    assert clamp_concurrency(5) == 2
    assert clamp_concurrency(1) == 1
    assert clamp_concurrency(0) == 1
    assert InferenceGateway(max_concurrent=10).max_concurrent == 2


def test_gateway_never_runs_more_than_two():
    async def scenario():
        gw = InferenceGateway(max_concurrent=99)
        gw.start()
        running, peak = 0, 0

        async def job():
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.05)
            running -= 1
            return "ok"

        futs = [gw.submit(job, priority=5, requester=f"c{i}", purpose="test") for i in range(12)]
        results = await asyncio.gather(*futs)
        await gw.shutdown()
        return results, peak, gw.peak_active, gw.completed

    results, peak, gw_peak, done = asyncio.run(scenario())
    assert results == ["ok"] * 12
    assert peak == 2 and gw_peak == 2 and done == 12


def test_priority_order():
    async def scenario():
        gw = InferenceGateway(max_concurrent=1)
        order = []
        gate = asyncio.Event()

        async def blocker():
            await gate.wait()

        def make(name):
            async def j():
                order.append(name)
            return j

        gw.start()
        first = gw.submit(blocker, priority=5, requester="x", purpose="hold slot")
        await asyncio.sleep(0.01)
        futs = [gw.submit(make("social"), priority=7, requester="a", purpose=""),
                gw.submit(make("critical"), priority=1, requester="b", purpose=""),
                gw.submit(make("routine"), priority=6, requester="c", purpose="")]
        gate.set()
        await asyncio.gather(first, *futs)
        await gw.shutdown()
        return order

    assert asyncio.run(scenario()) == ["critical", "routine", "social"]


def test_pause_and_emergency_stop():
    async def scenario():
        gw = InferenceGateway(max_concurrent=1)
        gw.start()
        gate = asyncio.Event()

        async def slow():
            await gate.wait()
            return 1

        running = gw.submit(slow, priority=5, requester="a", purpose="")
        await asyncio.sleep(0.01)
        queued = [gw.submit(slow, priority=5, requester="b", purpose="") for _ in range(3)]
        cancelled = gw.stop_all("test")
        rejected = gw.submit(slow, priority=1, requester="c", purpose="")
        gate.set()
        outcomes = await asyncio.gather(running, *queued, rejected, return_exceptions=True)
        gw.resume()
        ok = await gw.submit(slow, priority=1, requester="d", purpose="")
        await gw.shutdown()
        return cancelled, outcomes, ok

    cancelled, outcomes, ok = asyncio.run(scenario())
    assert cancelled == 3
    assert all(isinstance(o, InferenceStopped) for o in outcomes)
    assert ok == 1


def test_failures_are_reported_not_swallowed():
    async def scenario():
        gw = InferenceGateway()
        gw.start()

        async def boom():
            raise OllamaUnavailable("down")

        with pytest.raises(OllamaUnavailable):
            await gw.submit(boom, priority=5, requester="a", purpose="")
        stats = gw.stats()
        await gw.shutdown()
        return stats

    stats = asyncio.run(scenario())
    assert stats["failed"] == 1 and "down" in stats["last_error"]


def test_client_against_unreachable_ollama():
    c = OllamaClient("http://127.0.0.1:1", timeout=2)
    with pytest.raises(OllamaUnavailable):
        c.tags_sync()


def test_real_http_concurrency_through_gateway():
    with FakeOllama(delay=0.3) as fake:
        client = OllamaClient(fake.url)

        async def scenario():
            gw = InferenceGateway(2)
            gw.start()
            futs = [gw.submit(lambda: client.chat("gemma4:e4b", [{"role": "user", "content": "hi"}]),
                              priority=5, requester=f"w{i}", purpose="chat") for i in range(6)]
            res = await asyncio.gather(*futs)
            await gw.shutdown()
            return res

        res = asyncio.run(scenario())
        assert all(r["message"]["content"] == "READY" for r in res)
        assert fake.calls == 6 and fake.peak == 2


def test_missing_model_is_a_clear_error():
    with FakeOllama() as fake:
        with pytest.raises(OllamaError, match="not found"):
            OllamaClient(fake.url).chat_sync("nope:1b", [{"role": "user", "content": "x"}])


def test_probe_passes_on_capable_model_and_explains_failures():
    with FakeOllama(delay=0.01) as fake:
        client = OllamaClient(fake.url)

        async def scenario(model):
            gw = InferenceGateway(2)
            gw.start()
            r = await probe_model(client, gw, model)
            await gw.shutdown()
            return r

        good = asyncio.run(scenario("gemma4:e4b"))
        assert all(t["passed"] for t in good["tests"].values()), good
        assert good["verdict"].startswith("Suitable")
        missing = asyncio.run(scenario("gemma4:31b"))
        assert "not available" in missing["verdict"]

    async def offline():
        gw = InferenceGateway(2)
        gw.start()
        r = await probe_model(OllamaClient("http://127.0.0.1:1", timeout=2), gw, "gemma4:e4b")
        await gw.shutdown()
        return r

    assert "not reachable" in asyncio.run(offline())["verdict"]


def test_probe_with_model_lacking_tools_still_usable_via_json():
    with FakeOllama(delay=0.01, tools_ok=False) as fake:
        async def scenario():
            gw = InferenceGateway(2)
            gw.start()
            r = await probe_model(OllamaClient(fake.url), gw, "qwen2.5-coder:7b")
            await gw.shutdown()
            return r

        r = asyncio.run(scenario())
        assert r["tests"]["json"]["passed"] and not r["tests"]["tools"]["passed"]
        assert "structured JSON" in r["verdict"]
