"""Server Room data: host resources, GPU, Ollama status, database, queue.

Ollama is checked every few seconds in the background (cheap HTTP calls, no
model inference), so the UI can show status without waiting.
"""
from __future__ import annotations

import asyncio
import logging
import platform
import shutil
import subprocess
import sys
import time

import psutil

from ..db import Database
from ..inference.gateway import InferenceGateway
from ..inference.ollama_client import OllamaClient, OllamaError, OllamaUnavailable

log = logging.getLogger("vault.monitor")


class SystemMonitor:
    def __init__(self, db: Database, client_fn, gateway: InferenceGateway, models_fn, interval: float = 5.0):
        self.db = db
        self.client_fn = client_fn        # returns the current OllamaClient (URL can change at runtime)
        self.gateway = gateway
        self.models_fn = models_fn        # returns {"overseer": ..., "worker": ...}
        self.interval = interval
        self.ollama: dict = {"reachable": None, "checked_at": None}
        self.gpu: dict | None = None
        self._gpu_checked = 0.0
        self._proc = psutil.Process()
        psutil.cpu_percent(None)
        self.listeners: list = []
        self._was_reachable: bool | None = None

    async def check_ollama(self) -> dict:
        client: OllamaClient = self.client_fn()
        status = {"base_url": client.base_url, "checked_at": time.time()}
        t0 = time.monotonic()
        try:
            status["version"] = await client.version()
            status["latency_ms"] = round((time.monotonic() - t0) * 1000)
            models = await client.tags()
            status["models"] = [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 2),
                                 "family": m.get("details", {}).get("family"),
                                 "parameters": m.get("details", {}).get("parameter_size"),
                                 "quantization": m.get("details", {}).get("quantization_level")} for m in models]
            loaded = await client.ps()
            status["loaded"] = [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 2),
                                 "vram_gb": round(m.get("size_vram", 0) / 1e9, 2), "expires_at": m.get("expires_at")}
                                for m in loaded]
            status["reachable"] = True
        except (OllamaUnavailable, OllamaError) as e:
            status["reachable"] = False
            status["error"] = str(e)
        names = {m["name"] for m in status.get("models", [])}
        status["configured"] = {role: {"model": name,
                                       "installed": _installed(name, names) if status["reachable"] else None}
                                for role, name in self.models_fn().items()}
        self.ollama = status
        if self._was_reachable is not None and status["reachable"] != self._was_reachable:
            for fn in self.listeners:
                fn("ollama_up" if status["reachable"] else "ollama_down", status)
        self._was_reachable = status["reachable"]
        return status

    def gpu_info(self) -> dict | None:
        if time.time() - self._gpu_checked < 15:
            return self.gpu
        self._gpu_checked = time.time()
        if sys.platform == "darwin" and platform.machine() == "arm64":
            self.gpu = apple_silicon_gpu()
            return self.gpu
        if not shutil.which("nvidia-smi"):
            self.gpu = None
            return None
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                 "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5).stdout.strip()
            gpus = []
            for line in out.splitlines():
                name, used, total, util, temp = [p.strip() for p in line.split(",")]
                gpus.append({"name": name, "mem_used_mb": int(used), "mem_total_mb": int(total),
                             "util_pct": int(util), "temp_c": int(temp)})
            self.gpu = {"gpus": gpus}
        except Exception as e:
            self.gpu = {"error": str(e)}
        return self.gpu

    def snapshot(self) -> dict:
        vm = psutil.virtual_memory()
        return {
            "host": {"platform": platform.platform(), "python": sys.version.split()[0],
                     "cpu_count": psutil.cpu_count(), "cpu_pct": psutil.cpu_percent(None),
                     "ram_total_gb": round(vm.total / 1e9, 1), "ram_used_gb": round(vm.used / 1e9, 1),
                     "ram_pct": vm.percent, "vault_process_mb": round(self._proc.memory_info().rss / 1e6, 1)},
            "gpu": self.gpu_info(),
            "ollama": self.ollama,
            "inference": self.gateway.stats(),
            "database": {"path": self.db.path, "size_mb": round(self.db.size_bytes() / 1e6, 2),
                         "schema_version": self.db.schema_version(),
                         "events": self.db.one("SELECT COUNT(*) n FROM events")["n"]},
        }

    async def run(self) -> None:
        while True:
            try:
                await self.check_ollama()
            except Exception:
                log.exception("Ollama check failed unexpectedly")
            await asyncio.sleep(self.interval)


def apple_silicon_gpu() -> dict | None:
    """Apple Silicon Macs share one pool of memory between CPU and GPU. macOS lets the GPU use about
    two thirds of it (three quarters above 36 GB), which is what decides which models fit."""
    try:
        import psutil
        vm = psutil.virtual_memory()
        total_mb = vm.total // (1024 * 1024)
        share = 0.75 if total_mb > 36 * 1024 else 0.67
        try:
            chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True,
                                  timeout=3).stdout.strip() or "Apple Silicon"
        except Exception:
            chip = "Apple Silicon"
        gpu_mb = int(total_mb * share)
        return {"gpus": [{"name": f"{chip} (shared memory)", "mem_used_mb": min(gpu_mb, vm.used // (1024 * 1024)),
                          "mem_total_mb": gpu_mb, "util_pct": 0, "temp_c": 0, "shared": True}]}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _installed(name: str, names: set[str]) -> bool:
    if name in names:
        return True
    return ":" not in name and f"{name}:latest" in names
