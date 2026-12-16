"""The Command Center, the hardware packages and the Claude desk."""
from fake_ollama import FakeOllama
from test_api import Running
from test_work import fast  # noqa: F401
from vault_server import hardware


def test_packages_follow_the_hardware():
    assert hardware.choose({"ram_gb": 32, "vram_gb": 8, "apple_silicon": False}) == "strong"     # the owner's PC
    assert hardware.choose({"ram_gb": 16, "vram_gb": None, "apple_silicon": False}) == "standard"
    assert hardware.choose({"ram_gb": 8, "vram_gb": None, "apple_silicon": False}) == "tiny"       # old laptop
    assert hardware.choose({"ram_gb": 11, "vram_gb": None, "apple_silicon": False, "cpu_cores": 8}) == "starter"
    assert hardware.choose({"ram_gb": 16, "vram_gb": None, "apple_silicon": False, "cpu_cores": 4}) == "tiny"
    assert hardware.choose({"ram_gb": 16, "vram_gb": None, "apple_silicon": True}) == "strong"     # M1 16 GB
    assert hardware.choose({"ram_gb": 64, "vram_gb": None, "apple_silicon": True}) == "ultra"
    assert hardware.choose({"ram_gb": 64, "vram_gb": 24, "apple_silicon": False}) == "ultra"


def test_command_center_hardware_and_claude_desk(fast):
    with FakeOllama(delay=0.02) as fake:
        fast["ollama"]["base_url"] = fake.url
        with Running(fast) as srv:
            v = srv.vault
            code, c = srv.req("GET", "/api/command")
            assert code == 200 and c["people"] and c["roster_size"] >= 3 and "treasury" in c["economy"]
            ada = next(p for p in c["people"] if p["id"] == "ada")
            assert ada["model"] and ada["coins"] is not None
            # the owner pins someone to NPC; the ranking can't override it
            assert srv.req("PUT", "/api/roster", {"cid": "ada", "pin": "npc"})[0] == 200
            assert v.roster.is_npc("ada")
            srv.req("PUT", "/api/roster", {"cid": "ada", "pin": None})
            # hardware packages need confirmation, then set models, roster and approved downloads
            assert srv.req("POST", "/api/hardware/apply", {"package": "standard"})[0] == 400
            code, r = srv.req("POST", "/api/hardware/apply", {"package": "standard", "confirm": True})
            assert code == 200 and v.models()["worker"] == "qwen3.5:2b" and v.roster.size() == 6
            assert "qwen3.5:4b" in v.db.get_kv("settings", "approved_downloads", [])
            # the Claude desk: a digest out, a guide in
            code, d = srv.req("POST", "/api/claude_desk/export")
            assert code == 200 and d["file"].startswith("Claude Desk/For Claude/")
            assert "Village digest for Claude" in (v.library.root / d["file"]).read_text()
            guide = v.claude_desk.root / "From Claude" / "Better ideas.md"
            guide.write_text("# Better ideas\nAlways name the first customer.")
            taken = v.claude_desk.take_in_guides()
            assert taken and not guide.exists()
            assert (v.library.root / "Library" / "Guides from Claude" / "Better ideas.md").exists()
            _, mem = srv.req("GET", "/api/memories?kind=owner_feedback")
            assert any("first customer" in m["text"] for m in mem["items"])


def test_gateway_slots_can_shrink_to_one():
    import asyncio
    from vault_server.inference.gateway import InferenceGateway

    async def go():
        g = InferenceGateway(2)
        g.start()
        g.set_slots(1)
        running = []

        async def job():
            running.append(len(g._active))
            await asyncio.sleep(0.05)
            return 1
        futs = [g.submit(job, priority=5, requester="t", purpose="t") for _ in range(4)]
        await asyncio.gather(*futs)
        await g.shutdown()
        return max(running), g.stats()["max_concurrent"]
    assert asyncio.run(go()) == (1, 1)


def test_old_laptop_gets_the_tiny_package_by_itself(cfg):
    """First start on a small machine: everyone on qwen3.5:0.8b, one AI slot, download approved."""
    from vault_server import hardware
    from vault_server.vault import Vault
    cfg["hardware"]["auto_package"] = True
    v = Vault(cfg)
    v.hardware.spec = lambda: {"ram_gb": 8.0, "vram_gb": None, "apple_silicon": False, "cpu_cores": 2,
                               "gpu": None, "os": "Linux", "arch": "x86_64"}
    v.hardware.first_start_check()
    assert v.db.get_kv("settings", "package") == "tiny"
    models = v.db.get_kv("settings", "models")
    assert models["worker"] == models["overseer"] == "qwen3.5:0.8b"
    assert v.db.get_kv("settings", "ai_slots") == 1
    assert "qwen3.5:0.8b" in v.db.get_kv("settings", "approved_downloads")
    assert hardware.PACKAGES["tiny"]["slots"] == 1
