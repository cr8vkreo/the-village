"""What this computer can run, and the package of AI models that fits it.

On first start the village measures the PC (memory, graphics card or Apple Silicon, processor) and recommends
a package: which model the villagers use, which one the Overseer uses, the children's small model, the
"eyes" (a model that can see pictures), and how many villagers keep an AI brain (the AI roster). Nothing is
downloaded until the owner says yes; then the downloads start by themselves. When the PC gets better (more
memory, a new graphics card), the village notices and offers the upgrade.

Packages (sizes are the download, roughly):
  tiny     - an old laptop (4 or fewer processor cores, or 8 GB memory or less, no graphics card):
             everyone (the Overseer too) on Qwen 3.5 0.8B (about 1 GB, one model loaded = less memory and
             no model swapping), 4 AI villagers, one AI request at a time so the laptop stays cool.
             It is applied by itself on the first start, since it is the only package such a laptop runs well.
  starter  - no graphics card, under 12 GB memory: everyone small, 4 AI villagers.
  standard - no graphics card with 12+ GB, or an 8 GB Apple Silicon Mac: 6 AI villagers.
  strong   - a 6-11 GB graphics card, or a 16-24 GB Mac: the Overseer gets a 9B model, 8 AI villagers.
  power    - a 12-20 GB graphics card, or a 32+ GB Mac: bigger villagers too, 12 AI villagers.
  ultra    - 24 GB+ graphics card or 64 GB+ Mac: 20 AI villagers."""
from __future__ import annotations

import os
import platform

import psutil

from .system.monitor import apple_silicon_gpu

PACKAGES = {
    "tiny": {"worker": "qwen3.5:0.8b", "overseer": "qwen3.5:0.8b", "child": None, "vision": None,
             "mid": None, "roster": 4, "overseer_on_cpu": False, "slots": 1},
    "starter": {"worker": "qwen3.5:0.8b", "overseer": "qwen3.5:2b", "child": "qwen3.5:0.8b", "vision": None,
                "mid": None, "roster": 4, "overseer_on_cpu": False},
    "standard": {"worker": "qwen3.5:2b", "overseer": "qwen3.5:4b", "child": "qwen3.5:0.8b", "vision": None,
                 "mid": None, "roster": 6, "overseer_on_cpu": False},
    "strong": {"worker": "qwen3.5:2b", "overseer": "qwen3.5:9b", "child": "qwen3.5:0.8b", "vision": "gemma4:e4b",
               "mid": "qwen3.5:4b", "roster": 8, "overseer_on_cpu": True},
    "power": {"worker": "qwen3.5:4b", "overseer": "qwen3.5:9b", "child": "qwen3.5:0.8b", "vision": "gemma4:e4b",
              "mid": "qwen3.5:9b", "roster": 12, "overseer_on_cpu": False},
    "ultra": {"worker": "qwen3.5:9b", "overseer": "qwen3:14b", "child": "qwen3.5:2b", "vision": "gemma4:12b-it-qat",
              "mid": "qwen3:14b", "roster": 20, "overseer_on_cpu": False},
}
ORDER = list(PACKAGES)


def measure(gpu: dict | None = None) -> dict:
    vm = psutil.virtual_memory()
    apple = apple_silicon_gpu()
    return {"os": platform.system(), "arch": platform.machine(), "cpu_cores": os.cpu_count() or 1,
            "ram_gb": round(vm.total / 1024 ** 3, 1),
            "gpu": (gpu or {}).get("name") or (apple or {}).get("name"),
            "vram_gb": round(((gpu or {}).get("mem_total_mb") or 0) / 1024, 1) or None,
            "apple_silicon": bool(apple)}


def choose(spec: dict) -> str:
    ram, vram = spec["ram_gb"], spec.get("vram_gb") or 0
    if spec.get("apple_silicon"):
        return "ultra" if ram >= 60 else "power" if ram >= 30 else "strong" if ram >= 15 else "standard"
    if vram >= 22:
        return "ultra"
    if vram >= 11.5:
        return "power"
    if vram >= 5.5:
        return "strong" if ram >= 16 else "standard"
    if ram <= 8.5 or spec.get("cpu_cores", 8) <= 4:
        return "tiny"
    return "standard" if ram >= 12 else "starter"


class Hardware:
    def __init__(self, vault):
        self.v = vault
        self.db = vault.db

    def spec(self) -> dict:
        gpu = None
        try:
            gpu = self.v.monitor.gpu_info()
        except Exception:  # noqa: BLE001
            pass
        return measure(gpu)

    def tier(self) -> dict:
        name = self.db.get_kv("settings", "package", None) or choose(self.spec())
        return {"name": name, **PACKAGES.get(name, PACKAGES["standard"])}

    def report(self, installed: set | None = None) -> dict:
        spec = self.spec()
        best = choose(spec)
        current = self.db.get_kv("settings", "package", None)
        pkg = PACKAGES[best]
        wanted = sorted({m for k, m in pkg.items() if k in ("worker", "overseer", "child", "vision", "mid") and m})
        missing = [m for m in wanted if installed is not None and m not in installed]
        upgrade = bool(current) and ORDER.index(best) > ORDER.index(current)
        return {"spec": spec, "recommended": best, "current": current, "package": pkg, "models": wanted,
                "missing": missing, "upgrade_available": upgrade, "packages": PACKAGES}

    def apply(self, name: str) -> dict:
        """Switch to a package: models for everyone, the roster size, and approve its downloads."""
        if name not in PACKAGES:
            raise ValueError(f"Unknown package. One of: {', '.join(PACKAGES)}")
        pkg = PACKAGES[name]
        models = dict(self.db.get_kv("settings", "models", {}) or {})
        for k in ("worker", "overseer", "child", "vision", "mid"):
            if pkg[k]:
                models[k] = pkg[k]
            else:
                models.pop(k, None)
        self.db.set_kv("settings", "models", models)
        cpu = [pkg["overseer"]] if pkg["overseer_on_cpu"] else []
        self.db.set_kv("settings", "cpu_models", cpu)
        self.db.set_kv("settings", "ai_roster_size", pkg["roster"])
        slots = int(pkg.get("slots", 2))
        self.db.set_kv("settings", "ai_slots", slots)
        try:
            self.v.gateway.set_slots(slots)
        except Exception:  # noqa: BLE001 - takes effect on the next start then
            pass
        approved = set(self.db.get_kv("settings", "approved_downloads", []) or [])
        approved |= {m for m in models.values() if m}
        self.db.set_kv("settings", "approved_downloads", sorted(approved))
        self.db.set_kv("settings", "package", name)
        self.v.bus.publish("models", f"Switched to the {name} package: villagers use {pkg['worker']}, the Overseer "
                           f"{pkg['overseer']}, {pkg['roster']} villagers keep an AI brain. Missing models download "
                           "by themselves.", importance=4)
        roster = getattr(self.v, "roster", None)
        if roster:
            roster.rerank()
        return {"package": name, **pkg}

    def first_start_check(self) -> None:
        if self.db.get_kv("settings", "hardware_checked", False):
            r = self.report()
            if r["upgrade_available"] and self.db.get_kv("settings", "upgrade_offered", None) != r["recommended"]:
                self.db.set_kv("settings", "upgrade_offered", r["recommended"])
                self.v.bus.publish("models", f"This PC can now run the {r['recommended']} package (better models). "
                                   "Open the Command Center to upgrade.", importance=4)
            return
        self.db.set_kv("settings", "hardware_checked", True)
        r = self.report()
        s = r["spec"]
        if r["recommended"] == "tiny" and (self.v.config.get("hardware") or {}).get("auto_package", True):
            self.apply("tiny")          # an old laptop: small models are the only ones that run well
            self.v.bus.publish("models", f"This is a small computer ({s['ram_gb']} GB memory, {s['cpu_cores']} "
                               "processor cores), so everyone uses the small Qwen 3.5 0.8B model (about 1 GB, "
                               "downloading now) and one AI request runs at a time. Change it in the Command "
                               "Center any time.", importance=4)
            return
        gpu = s["gpu"] or "no graphics card"
        if s.get("vram_gb"):
            gpu += f" ({s['vram_gb']} GB)"
        self.v.bus.publish("models", f"Checked this PC: {s['ram_gb']} GB memory, {gpu}. Recommended package: "
                           f"{r['recommended']}. Open the Command Center to apply it.", importance=4)
