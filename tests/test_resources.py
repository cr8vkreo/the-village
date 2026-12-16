"""PC load watch: plain warnings when the PC is pushed too hard."""
from vault_server.system.resources import ResourceWatch, recommended_residents


class Stub:
    pass


def make(gpu=None, loaded=(), queued=0, waits=(), residents=6, ram=50.0, models=None):
    v = Stub()
    v.monitor = Stub()
    v.monitor.gpu_info = lambda: {"gpus": [gpu]} if gpu else None
    v.monitor.ollama = {"loaded": list(loaded)}
    v.gateway = Stub()
    v.gateway.stats = lambda: {"active": [], "queued": queued, "max_concurrent": 2,
                               "avg_wait_s": (sum(waits) / len(waits)) if waits else 0.0,
                               "oldest_waiting_s": 0.0, "avg_run_s": 5.0}
    v.engine = Stub()
    v.engine.characters = {f"c{i}": {"id": f"c{i}", "is_overseer": i == 0, "model": (models or {}).get(i)}
                           for i in range(residents)}
    v.models = lambda: {"overseer": "gemma4:e4b", "worker": "gemma4:e4b"}
    v.bus = Stub()
    v.bus.events = []
    v.bus.publish = lambda *a, **k: v.bus.events.append((a, k))
    v.bus.broadcast = lambda *a, **k: None
    w = ResourceWatch(v)
    import psutil
    w._ram = ram
    return v, w


GPU = {"name": "GTX 1070", "mem_used_mb": 6000, "mem_total_mb": 8192, "util_pct": 40}


def test_calm_pc_is_ok():
    v, w = make(gpu=GPU, residents=6)
    r = w.assess()
    assert r["metrics"]["recommended_residents"] == 8
    assert r["level"] in ("ok", "strained")   # strained only if this test machine's CPU is pegged
    assert not any(x["title"] == "Too much for this PC right now" for x in r["warnings"])


def test_long_queue_and_model_on_cpu_are_reported_and_notified():
    loaded = [{"name": "gemma4:12b-it-qat", "size_gb": 8.5, "vram_gb": 6.3}]
    v, w = make(gpu=GPU, loaded=loaded, queued=11, waits=[95, 100])
    r = w.assess()
    titles = {x["title"] for x in r["warnings"]}
    assert r["level"] == "overloaded" and r["label"] == "Overloaded"
    assert {"Too much for this PC right now", "AI partly on the processor"} <= titles
    too_much = next(x for x in r["warnings"] if x["title"] == "Too much for this PC right now")
    assert "residents" in too_much["detail"] and "about 8" in too_much["fix"]
    assert v.bus.events and v.bus.events[-1][1]["importance"] == 5


def test_too_many_residents_and_mixed_models():
    v, w = make(gpu=GPU, residents=12, models={1: "gemma4:12b-it-qat"})
    titles = {x["title"] for x in w.assess()["warnings"]}
    assert {"Lots of residents", "Models take turns"} <= titles


def test_recommendation_scales_with_graphics_memory():
    assert recommended_residents(None) == 4
    assert recommended_residents(8.0) == 8 and recommended_residents(24.0) == 14


def test_slow_answer_while_model_loads_is_explained():
    v, w = make(gpu=GPU)
    v.gateway.stats = lambda: {"active": [{"running_s": 95.0, "requester": "c3"}], "queued": 0, "max_concurrent": 2,
                               "avg_wait_s": 0.0, "oldest_waiting_s": 0.0, "avg_run_s": 5.0}
    r = w.assess()
    assert not r["warnings"], "a resident's model taking 95 s to load isn't worth a warning"
    v.gateway.stats = lambda: {"active": [{"running_s": 130.0, "requester": "c3"}], "queued": 0, "max_concurrent": 2,
                               "avg_wait_s": 0.0, "oldest_waiting_s": 0.0, "avg_run_s": 5.0}
    assert any(x["title"] == "Loading an AI model" for x in w.assess()["warnings"])


def test_overseer_thinking_is_shown_as_expected_work():
    v, w = make(gpu=GPU)
    v.cpu_models = lambda: ["qwen3.5:9b"]
    v.gateway.stats = lambda: {"active": [{"running_s": 40.0, "requester": "c0", "model": "qwen3.5:9b"}], "queued": 0,
                               "max_concurrent": 2, "avg_wait_s": 0.0, "oldest_waiting_s": 0.0, "avg_run_s": 5.0}
    r = w.assess()
    ws = [x for x in r["warnings"] if x["title"] == "The Overseer is thinking"]
    assert ws and "processor" in ws[0]["detail"] and r["level"] == "busy"


def test_memory_warning_names_the_programs_and_is_expected_during_the_meeting():
    import psutil
    v, w = make(gpu=GPU)
    w.top_programs = lambda: [("chrome", 6.2), ("Godot", 1.1)]
    real = psutil.virtual_memory
    psutil.virtual_memory = lambda: type("VM", (), {"percent": 93.0, "used": 30e9, "total": 34e9})()
    try:
        r = w.assess()
        m = [x for x in r["warnings"] if x["title"] == "Memory is tight"]
        assert m and "chrome 6.2 GB" in m[0]["detail"] and r["level"] == "strained"
        v.gateway.stats = lambda: {"active": [{"running_s": 40.0, "requester": "c0", "model": "x"}], "queued": 0,
                                   "max_concurrent": 2, "avg_wait_s": 0.0, "oldest_waiting_s": 0.0, "avg_run_s": 5.0}
        r = w.assess()
        assert r["level"] == "busy" and any(x["title"].startswith("Town meeting") for x in r["warnings"])
    finally:
        psutil.virtual_memory = real
