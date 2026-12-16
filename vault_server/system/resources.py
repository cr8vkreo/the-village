"""Is the PC keeping up? Watches CPU, memory, the graphics card and the AI queue, and says so plainly.

Levels: ok -> busy -> strained -> overloaded. Each warning says what is happening, why it matters,
and what helps. When the level gets worse, the owner gets a notification. While the PC is strained
the residents stop optional AI chatter (idle brainstorming) by themselves; real work continues.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import time

import psutil

from ..inference import brains

log = logging.getLogger("vault.resources")
LEVELS = ["ok", "busy", "strained", "overloaded"]
LABELS = {"ok": "Running smoothly", "busy": "Busy", "strained": "Pushing it", "overloaded": "Overloaded"}


def _top_programs(limit: int = 3) -> list[tuple[str, float]]:
    """The programs using the most memory, added up by name (Chrome has many processes)."""
    import psutil
    totals: dict[str, float] = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            name = (p.info["name"] or "?").removesuffix(".exe")
            totals[name] = totals.get(name, 0.0) + p.info["memory_info"].rss / 1e9
        except (psutil.Error, AttributeError, TypeError):
            continue
    return sorted(((n, gb) for n, gb in totals.items() if gb >= 0.5), key=lambda x: -x[1])[:limit]


def cpu_temp_c() -> float | None:
    """The hottest processor reading, where the system offers one (Linux; not Windows or macOS)."""
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    best = None
    for name, entries in (temps or {}).items():
        if name.lower() not in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "applesmc", "acpitz", "thinkpad"):
            continue
        for e in entries:
            if e.current and 0 < e.current < 130:
                best = max(best or 0.0, float(e.current))
    return best


def recommended_residents(vram_gb: float | None) -> int:
    """How many residents a PC can comfortably keep busy with 2 AI slots, by graphics memory."""
    if not vram_gb:
        return 4
    if vram_gb < 7:
        return 5
    if vram_gb < 11:
        return 8
    if vram_gb < 17:
        return 10
    return 14


class ResourceWatch:
    def __init__(self, vault, interval: float = 5.0):
        self.v = vault
        self.interval = interval
        self.cpu = collections.deque(maxlen=6)          # last ~30 s
        self.level = "ok"
        self.latest: dict = {"level": "ok", "label": LABELS["ok"], "warnings": [], "metrics": {}}
        self._hogs: tuple[float, list] = (0.0, [])
        psutil.cpu_percent(None)

    def top_programs(self) -> list[tuple[str, float]]:
        """Cached for a minute: walking every process isn't free."""
        import time as _t
        if _t.time() - self._hogs[0] > 60:
            try:
                self._hogs = (_t.time(), _top_programs())
            except Exception:  # noqa: BLE001
                self._hogs = (_t.time(), [])
        return self._hogs[1]

    def assess(self) -> dict:
        self.cpu.append(psutil.cpu_percent(None))
        vm = psutil.virtual_memory()
        g = (self.v.monitor.gpu_info() or {}).get("gpus") or []
        gpu = g[0] if g else None
        inf = self.v.gateway.stats()
        o = self.v.monitor.ollama or {}
        loaded = o.get("loaded") or []
        residents = [c for c in self.v.engine.characters.values()]
        vram_gb = round(gpu["mem_total_mb"] / 1024, 1) if gpu else None
        mode = self.v.ai_mode() if hasattr(self.v, "ai_mode") else ("gpu" if gpu else "cpu")
        residents = [c for c in residents if c.get("role") != "child"]     # children use no AI
        roster = getattr(self.v, "roster", None)
        if roster:
            residents = [c for c in residents if not roster.is_npc(c["id"])]     # NPCs use no AI either
        rec = 3 if mode == "cpu" else recommended_residents(vram_gb)
        cpu_pinned = set(self.v.cpu_models()) if hasattr(self.v, "cpu_models") else set()
        models_in_use = sorted({brains.resolve(c, self.v.models())[1] for c in residents})
        gpu_models = [m for m in models_in_use if m not in cpu_pinned]   # the ones that share the card
        sizes_gb = {e["name"]: e["size_gb"] for e in brains.CATALOG}
        if mode == "gpu" and gpu_models and max(sizes_gb.get(m, 5.0) for m in gpu_models) <= 3.5:
            rec += 4          # small residents' models: the card has room for more of them
        cpu_avg = sum(self.cpu) / len(self.cpu)

        warnings = []

        def warn(level, title, detail, fix=""):
            warnings.append({"level": level, "title": title, "detail": detail, "fix": fix})

        temp = cpu_temp_c()
        if temp is not None and temp >= 80:
            hot = temp >= 92
            warn("overloaded" if hot else "strained", "Processor is very hot" if hot else "Processor running hot",
                 f"The processor is at {temp:.0f} °C. The villagers pause their optional chatter until it cools.",
                 "On a MacBook running Linux, install the fan helper (sudo apt install mbpfan) so the fans speed up. "
                 "Keep the laptop on a hard surface; the 'tiny' package in the Command Center keeps it cooler.")

        overseers = {c["id"] for c in residents if c.get("is_overseer")}
        boss_working = any(a.get("requester") in overseers for a in inf["active"]) or \
            "meeting" in (getattr(getattr(self.v, "work", None), "running", None) or {})
        if vm.percent >= 85:
            hogs = self.top_programs()
            who = (" Biggest users: " + ", ".join(f"{n} {gb:.1f} GB" for n, gb in hogs) + ".") if hogs else ""
            if boss_working:
                warn("busy", "Town meeting: the Overseer is working",
                     f"Memory is at {vm.percent:.0f}% while the Overseer's big model works. That's expected and "
                     "eases off when he's done." + who, "Nothing to do.")
            elif vm.percent >= 95:
                warn("overloaded", "Memory almost full", f"The PC is using {vm.percent:.0f}% of its memory." + who,
                     "Close some of those programs.")
            elif vm.percent >= 92:
                warn("strained", "Memory is tight", f"The PC is using {vm.percent:.0f}% of its memory." + who,
                     "Close some of those programs if things feel slow.")
            else:
                warn("busy", "Memory is getting full", f"The PC is using {vm.percent:.0f}% of its memory." + who)
        if cpu_avg >= 90 and mode == "cpu":
            warn("busy", "Processor busy thinking", f"The processor is at {cpu_avg:.0f}%: with no graphics card, "
                 "the AI runs on it. That's expected.", "Small models (Qwen 3.5 4B or 2B) keep it quicker.")
        elif cpu_avg >= 90:
            warn("strained", "Processor maxed out", f"The processor has been at {cpu_avg:.0f}% for the last half minute.",
                 "Usually means part of the AI model runs on the processor. A smaller model helps.")
        if gpu:
            used = gpu["mem_used_mb"] / max(1, gpu["mem_total_mb"])
            if used >= 0.97:
                warn("busy", "Graphics card memory full",
                     f"{gpu['mem_used_mb']} of {gpu['mem_total_mb']} MB in use.", "Expected while a big model is loaded.")
        for m in (loaded if mode == "gpu" else []):   # without a graphics card everything runs on the processor
            if m.get("name") in cpu_pinned:
                continue          # the owner put this one on the processor on purpose
            size, on_gpu = float(m.get("size_gb") or 0), float(m.get("vram_gb") or 0)
            if size > 0 and on_gpu < size * 0.95:
                share = 100 * (1 - on_gpu / size)
                warn("strained" if share > 20 else "busy", "AI partly on the processor",
                     f"{share:.0f}% of {m['name']} doesn't fit on the graphics card and runs on the processor, "
                     "which is several times slower.", "Pick a smaller model for some residents (Residents → Brain).")
        if len(gpu_models) > 1 and vram_gb:
            sizes = {e["name"]: e["size_gb"] for e in brains.CATALOG}
            total = sum(sizes.get(m, 5.0) for m in gpu_models)
            if total + brains.OVERHEAD_GB > vram_gb:
                warn("busy", "Models take turns", f"Residents use {len(gpu_models)} different models "
                     f"({', '.join(gpu_models)}) that don't fit on the graphics card together, so the PC reloads "
                     "them when it switches.", "Give everyone the same model, or put the big one on the processor (Residents → Brain).")
        wait = max(inf.get("avg_wait_s", 0.0), inf.get("oldest_waiting_s", 0.0))
        if wait >= 90 or inf["queued"] >= 10:
            warn("overloaded", "Too much for this PC right now",
                 f"AI requests are waiting about {wait:.0f} s ({inf['queued']} in line). {len(residents)} residents "
                 f"share {inf['max_concurrent']} AI slots.",
                 f"Fewer residents (about {rec} suit this PC), a smaller model, or fewer orders at once.")
        elif wait >= 30 or inf["queued"] >= 5:
            warn("strained", "AI queue is long", f"AI requests wait about {wait:.0f} s ({inf['queued']} in line).",
                 "Work still gets done, just slower. Idle brainstorming pauses until it clears.")
        # The Overseer's big model is supposed to make the PC work hard (it runs rarely). The residents'
        # small model shouldn't: only flag them when something is really off.
        overseers = {c["id"] for c in residents if c.get("is_overseer")}
        boss = [a for a in inf["active"] if a.get("requester") in overseers]
        others = [a for a in inf["active"] if a.get("requester") not in overseers]
        if boss:
            secs = max(a.get("running_s", 0) for a in boss)
            warn("busy", "The Overseer is thinking",
                 f"The Overseer's model is working ({secs:.0f} s so far)"
                 + (" on the processor" if any(a.get("model") in cpu_pinned for a in boss) else "")
                 + ". The PC works hard while it does; that's expected.",
                 "Nothing to do. Residents keep talking with their own model meanwhile.")
        longest = max((a.get("running_s", 0) for a in others), default=0)
        if longest >= 120:
            loading = not loaded
            warn("busy", "Loading an AI model" if loading else "AI is slow to answer",
                 f"A resident's AI request has been running for {longest:.0f} s"
                 + (" while a model loads from the disk (after a restart or a model switch)." if loading else "."),
                 "Loading happens once; giving everyone the same model avoids repeats." if loading else
                 "Long answers take time; if this keeps happening, try a smaller model.")
        if len(residents) > rec:
            where = ("a computer without a graphics card" if mode == "cpu" else
                     f"a PC with {vram_gb or '?'} GB of graphics memory")
            warn("busy", "Lots of residents", f"{len(residents)} residents; about {rec} suit {where}.",
                 "Extra residents mostly wait for the AI.")

        level = max((w["level"] for w in warnings), key=LEVELS.index, default="ok")
        self.latest = {
            "level": level, "label": LABELS[level], "warnings": warnings, "checked_at": time.time(),
            "metrics": {
                "cpu_pct": round(cpu_avg, 1), "cpu_temp_c": temp, "ram_pct": vm.percent, "ram_used_gb": round(vm.used / 1e9, 1),
                "ram_total_gb": round(vm.total / 1e9, 1),
                "gpu_name": gpu["name"] if gpu else None,
                "gpu_util_pct": gpu.get("util_pct") if gpu else None,
                "vram_used_mb": gpu["mem_used_mb"] if gpu else None, "vram_total_mb": gpu["mem_total_mb"] if gpu else None,
                "ai_active": len(inf["active"]), "ai_slots": inf["max_concurrent"], "ai_queued": inf["queued"],
                "ai_avg_wait_s": inf.get("avg_wait_s", 0.0), "ai_avg_run_s": inf.get("avg_run_s", 0.0),
                "ai_mode": mode, "residents": len(residents), "recommended_residents": rec, "models_in_use": models_in_use,
                "loaded_models": loaded,
            },
        }
        self._level_changed(level, warnings)
        return self.latest

    def _level_changed(self, level: str, warnings: list[dict]) -> None:
        if level == self.level:
            return
        worse = LEVELS.index(level) > LEVELS.index(self.level)
        self.level = level
        top = max(warnings, key=lambda w: LEVELS.index(w["level"]), default=None)
        if worse and level in ("strained", "overloaded") and top:
            self.v.bus.publish("resources", f"PC {LABELS[level].lower()}: {top['title']}. {top['detail']} {top['fix']}",
                               importance=4 if level == "strained" else 5, data={"level": level})
        elif not worse and level == "ok":
            self.v.bus.publish("resources", "PC load is back to normal.", importance=2, data={"level": level})
        self.v.bus.broadcast({"kind": "resources", **self.latest})

    async def run(self) -> None:
        while True:
            try:
                self.assess()
                self.v.bus.broadcast({"kind": "resources", **self.latest})
            except Exception:
                log.exception("resource check failed")
            await asyncio.sleep(self.interval)
