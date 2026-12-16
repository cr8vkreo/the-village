"""The Vault: wires database, world, characters, simulation, inference and monitoring together."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from pathlib import Path

from .characters.repo import CharacterRepo
from .inference import brains
from .art.service import ArtService
from .art import characters as looks
from .inference.cloud import CloudBrains
from .secrets_store import Secrets
from .work.library import Library
from .sim.godgame import GodGame
from .system.resources import ResourceWatch
from .config import PROJECT_ROOT, load_config
from .db import Database
from .events import EventBus
from .inference.gateway import InferenceGateway
from .inference.ollama_client import OllamaClient
from .inference.probe import probe_model
from .sim.engine import SimulationEngine
from .system.monitor import SystemMonitor
from .world.layout import Layout
from .work.manager import WorkManager

log = logging.getLogger("vault")
WEB_DIST = PROJECT_ROOT / "web" / "dist" / "app.js"


class Vault:
    def __init__(self, config: dict | None = None):
        self.config = config or load_config()
        self.db = Database(self.config["database"]["path"], self.config["database"]["backup_dir"])
        self.layout = Layout.load()
        self.village = self.config.get("village") or {"slug": "home", "name": "The Village", "theme": "village"}
        self.layout.data["theme"] = self.village.get("theme", "village")
        self.repo = CharacterRepo(self.db, self.layout)
        self.bus = EventBus(self.db, clock_fn=lambda: self.engine.clock.minutes if hasattr(self, "engine") else 0.0)
        self.engine = SimulationEngine(self.db, self.layout, self.repo, self.bus, self.config)
        self.gateway = InferenceGateway(self._saved_slots() or self.config["inference"]["max_concurrent"],
                                        job_timeout=self.config["ollama"]["timeout_seconds"] + 30)
        self._client: OllamaClient | None = None
        self.monitor = SystemMonitor(self.db, lambda: self.client, self.gateway, self.models)
        self.monitor.listeners.append(self._on_ollama_change)
        self.gateway.listeners.append(lambda stats: self.bus.broadcast({"kind": "inference", "stats": stats}))
        self.library = Library(self.db, Path(self.config["files"]["root"]))
        try:
            self.library.ensure()
        except OSError as e:
            log.warning("Couldn't create the Village Files folder: %s", e)
        self.work = WorkManager(self)
        self.engine.life.idle_label = self.work.focus()["status"]
        from .economy import Economy
        from .tools import Tools
        self.economy = Economy(self)
        self.tools = Tools(self)
        self.god = GodGame(self)
        from .roster import Roster
        from .hardware import Hardware
        from .claude_desk import ClaudeDesk
        self.roster = Roster(self)
        self.hardware = Hardware(self)
        self.claude_desk = ClaudeDesk(self)
        self.god.restore()                     # explored lands and finished buildings back on the map
        self.engine.life.god = self.god
        self.downloads = brains.Downloads(lambda: self.client, self._on_download)
        self.resources = ResourceWatch(self)
        self.secrets = Secrets(Path(self.config["cloud"]["secrets_path"]))
        self.cloud = CloudBrains(self)
        self.art = ArtService(Path(self.db.path).parent / "art", self.layout.data)
        self._tasks: list[asyncio.Task] = []
        self.started = False
        self.viewers = 0
        self.console = None  # set by __main__ to print to the terminal

    # ---------- runtime-adjustable settings ----------
    def models(self) -> dict:
        saved = self.db.get_kv("settings", "models", {})
        return {**self.config["models"], **saved}

    def ollama_url(self) -> str:
        return self.db.get_kv("settings", "ollama_url", None) or self.config["ollama"]["base_url"]

    @property
    def client(self) -> OllamaClient:
        url = self.ollama_url()
        if self._client is None or self._client.base_url != url.rstrip("/"):
            o = self.config["ollama"]
            self._client = OllamaClient(url, timeout=o["timeout_seconds"], keep_alive=o["keep_alive"])
        self._client.cpu_models = set(self.cpu_models())
        return self._client

    def assign_model(self, model: str, group: str) -> dict:
        """Give a whole group the same local model: 'residents' (everyone but the Overseer) or 'overseer'.
        Sets the default for that group and clears personal local-model choices in it, so they all follow
        the default. Residents on a cloud brain (Claude) keep it."""
        model = (model or "").strip()
        if group not in ("residents", "overseer") or not model or len(model) > 120:
            raise ValueError("Pick a model and who gets it (residents or overseer).")
        self.update_model_settings(model if group == "overseer" else None, model if group == "residents" else None,
                                   None)
        changed = []
        for c in self.repo.list():
            if bool(c.get("is_overseer")) != (group == "overseer"):
                continue
            if (c.get("provider") or "ollama") == "ollama" and c.get("model"):
                self.repo.update(c["id"], {"model": ""})     # "" = follow the default
                changed.append(c["name"])
        self.engine.sync_characters()
        self.bus.broadcast({"kind": "characters_changed"})
        who = "the Overseer" if group == "overseer" else "all residents"
        self.bus.publish("models", f"{who.capitalize()} now think with {model}.", importance=3)
        return {"models": self.models(), "reset": changed}

    def _saved_slots(self) -> int | None:
        """The AI-slot count the hardware package chose (1 on old laptops), if any."""
        try:
            return self.db.get_kv("settings", "ai_slots", None)
        except Exception:  # noqa: BLE001 - a brand-new database has no settings yet
            return None

    def cpu_models(self) -> list[str]:
        """Models the owner chose to run on the processor (keeps the graphics card free for the others)."""
        return list(self.db.get_kv("settings", "cpu_models", []) or [])

    def set_model_placement(self, model: str, on_processor: bool) -> dict:
        model = (model or "").strip()
        if not model or len(model) > 120:
            raise ValueError("Which model?")
        cur = [m for m in self.cpu_models() if m != model]
        if on_processor:
            cur.append(model)
        self.db.set_kv("settings", "cpu_models", cur)
        # it's loaded with the old placement: free it so the next request loads it the new way
        with contextlib.suppress(Exception):
            self.client.unload_sync(model)
        self.bus.publish("models", f"{model} now runs on the {'processor' if on_processor else 'graphics card'}.",
                         importance=2)
        return {"cpu_models": cur}

    def update_model_settings(self, overseer: str | None, worker: str | None, ollama_url: str | None) -> dict:
        models = self.db.get_kv("settings", "models", {})
        if overseer:
            models["overseer"] = overseer.strip()
        if worker:
            models["worker"] = worker.strip()
        self.db.set_kv("settings", "models", models)
        if ollama_url:
            url = ollama_url.strip()
            if not url.startswith(("http://", "https://")):
                raise ValueError("Ollama URL must start with http:// or https://")
            self.db.set_kv("settings", "ollama_url", url)
        self.bus.publish("settings", f"Model settings changed: {self.models()} at {self.ollama_url()}", importance=2)
        return {"models": self.models(), "ollama_url": self.ollama_url()}

    # ---------- brains: model catalog, downloads, test lines ----------
    def ollama_is_local(self) -> bool:
        from urllib.parse import urlparse
        host = (urlparse(self.ollama_url()).hostname or "").lower()
        return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "")

    def ai_mode(self) -> str:
        """Where the local AI runs: 'gpu' (this computer's graphics card), 'cpu' (this computer's processor,
        no usable graphics card) or 'remote' (Ollama on another computer)."""
        if not self.ollama_is_local():
            return "remote"
        return "gpu" if self.vram_gb() else "cpu"

    def vram_gb(self) -> float | None:
        g = self.monitor.gpu_info() or {}
        gpus = g.get("gpus") or []
        return round(max(x["mem_total_mb"] for x in gpus) / 1024, 1) if gpus else None

    async def model_catalog(self) -> dict:
        status = await self.monitor.check_ollama()
        reachable = bool(status.get("reachable"))
        installed = {m["name"]: m for m in status.get("models", [])} if reachable else {}
        vram = self.vram_gb()
        mode = self.ai_mode()
        import psutil
        ram_gb = round(psutil.virtual_memory().total / 1e9, 1)

        def fit(size):
            if mode == "remote":
                return {"fit": "unknown", "fit_label": "Runs on the AI computer"}
            return brains.fit_cpu(size, ram_gb) if mode == "cpu" else brains.fit(size, vram)

        def is_installed(name):
            return any(brains.same_model(name, n) for n in installed) if reachable else None

        recommended = [{**m, **fit(m["size_gb"]), "installed": is_installed(m["name"]),
                        "download": self.downloads.status.get(m["name"])} for m in brains.CATALOG]
        others = [{"name": n, "label": n, "size_gb": m.get("size_gb"), **fit(m.get("size_gb")),
                   "installed": True, "good_for": f"{m.get('parameters', '?')} model already on this PC"}
                  for n, m in installed.items() if not any(brains.same_model(n, c) for c in brains.CATALOG_NAMES)]
        users = {}
        for c in self.repo.list():
            prov, model = brains.resolve(c, self.models())
            users.setdefault(model, []).append(c["name"])
        return {"providers": brains.providers(), "defaults": self.models(), "vram_gb": vram, "ai_mode": mode,
                "ram_gb": ram_gb, "cpu_models": self.cpu_models(),
                "cloud_models": {p: m for p, m in brains.CLOUD_MODELS.items() if p in brains.CONNECTED},
                "ollama_reachable": reachable, "recommended": recommended, "other_installed": others,
                "used_by": users, "downloads": list(self.downloads.status.values()),
                "note": {"cpu": "No graphics card found: the AI runs on the processor. Small models (Qwen 3.5 "
                                "4B or 2B) and one model for everyone work best.",
                         "remote": "The AI runs on another computer (Accounts → AI computer). Sizes and fit "
                                   "depend on that computer.",
                         }.get(mode, "Every brain on the same model is fastest: switching models on an 8 GB card "
                                     "means reloading from disk.")}

    def start_download(self, name: str, confirmed: bool) -> dict:
        name = (name or "").strip()
        if not name or any(ch in name for ch in " \\\"'"):
            raise ValueError("That is not a valid model name")
        if not confirmed:
            raise ValueError("Downloads need the owner's confirmation (confirm: true). Models are several GB.")
        entry = next((m for m in brains.CATALOG if m["name"] == name), None)
        size = f"{entry['size_gb']} GB" if entry else "unknown size"
        self.bus.publish("models", f"Owner approved downloading {name} ({size}).", importance=3)
        return self.downloads.start(name)

    def _on_download(self, name: str, st: dict) -> None:
        def publish():
            if st["state"] == "downloading":
                self.bus.broadcast({"kind": "download", "status": st})
            else:
                text = (f"Model {name} downloaded and ready." if st["state"] == "done"
                        else f"Download of {name} failed: {st['error']}")
                self.bus.publish("models", text, importance=4, data={"download": st})
                self.bus.broadcast({"kind": "download", "status": st})
                asyncio.ensure_future(self.monitor.check_ollama())
        if getattr(self, "loop", None):
            self.loop.call_soon_threadsafe(publish)

    async def test_character(self, cid: str, provider: str | None = None, model: str | None = None) -> dict:
        """One short line in the character's voice, using their brain (or one being tried out)."""
        c = self.work.chars().get(cid) or self.repo.get(cid)
        if not c:
            raise ValueError(f"No character '{cid}'")
        if model:
            c = {**c, "provider": provider or "ollama", "model": model}
        prov, mdl = brains.resolve(c, self.models())
        import time as _t
        t0 = _t.monotonic()
        out = await self.work.ask(
            speaker=c, schema={"type": "object", "properties": {"line": {"type": "string"}}, "required": ["line"]},
            prompt="The owner is checking in on you. Say hello and tell them in one or two sentences what you do "
                   "and what's on your mind today. Speak in your own voice.",
            priority=2, purpose=f"test:{cid}", temperature=0.8, max_tokens=150)
        return {"line": str(out.get("line", "")).strip(), "provider": prov, "model": mdl,
                "seconds": round(_t.monotonic() - t0, 1)}

    # ---------- lifecycle ----------
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        clean = self.db.get_kv("world_state", "clean_shutdown", True)
        seeded = self.repo.seed_if_empty()
        self.engine.load()
        self.db.set_kv("world_state", "clean_shutdown", False)
        from . import villages
        info = villages.get(self.village.get("slug", "home")) or {}
        if info.get("new"):
            villages.found(self, info)
            self.bus.publish("system", f"{info['name']} founded: {info['purpose']}", importance=4)
        villages.receive_envoys(self)
        try:
            self.hardware.first_start_check()
        except Exception as e:  # noqa: BLE001
            log.info("hardware check failed: %s", e)
        if seeded:
            self.bus.publish("system", f"New village founded with {seeded} residents.", importance=3)
        elif not clean:
            self.bus.publish("system", "Village recovered after an unexpected stop. State restored from the last save.",
                             importance=4)
        else:
            self.bus.publish("system", f"Village online. Resuming at {self.engine.clock.label()}.", importance=2)
        if self.engine.paused:
            self.gateway.pause()
        self.gateway.start()
        self._tasks = [asyncio.create_task(self.engine.run(), name="simulation"),
                       asyncio.create_task(self.monitor.run(), name="monitor"),
                       asyncio.create_task(self.work.run(), name="work"),
                       asyncio.create_task(self.resources.run(), name="resources")]
        self.started = True

    async def stop(self) -> None:
        for t in list(self.work.running.values()):
            t.cancel()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self.engine.stop()
        await self.gateway.shutdown()
        self.bus.publish("system", "Vault shut down cleanly.", importance=2)
        self.db.set_kv("world_state", "clean_shutdown", True)
        self.db.close()
        self.started = False

    def viewer_changed(self, delta: int) -> None:
        self.viewers = max(0, self.viewers + delta)
        if self.console:
            self.console(("Game connected" if delta > 0 else "Game disconnected (the Vault keeps running)")
                         + f". Viewers: {self.viewers}")

    # ---------- owner controls ----------
    def pause(self) -> None:
        self.engine.set_paused(True, "owner paused the Vault")
        self.gateway.pause()

    def resume(self) -> None:
        self.engine.set_paused(False, "owner resumed the Vault")
        self.gateway.resume()

    def emergency_stop(self) -> dict:
        cancelled = self.gateway.stop_all("owner emergency stop")
        self.engine.set_paused(True, "EMERGENCY STOP")
        self.bus.publish("control", f"EMERGENCY STOP by owner. Simulation frozen, {cancelled} queued model request(s) cancelled.",
                         importance=5)
        return {"cancelled_requests": cancelled}

    def control_status(self) -> dict:
        return {"simulation_paused": self.engine.paused, "inference_paused": self.gateway.paused}

    async def probe(self, model: str | None = None) -> dict:
        model = model or self.models()["overseer"]
        report = await probe_model(self.client, self.gateway, model)
        self.bus.publish("system", f"Model test for {model}: {report.get('verdict')}", importance=3,
                         data={"model": model, "tests": {k: v.get("passed") for k, v in report.get("tests", {}).items()}})
        return report

    # ---------- setup screen ----------
    async def setup_checks(self) -> list[dict]:
        checks = []

        def add(cid, label, status, detail, fix=""):
            checks.append({"id": cid, "label": label, "status": status, "detail": detail, "fix": fix})

        py_ok = sys.version_info >= (3, 11)
        add("python", "Python 3.11+", "ok" if py_ok else "fail", sys.version.split()[0],
            "" if py_ok else "Install Python 3.11 or newer.")
        add("database", "Database", "ok", f"{self.db.path} (schema {self.db.schema_version()})")
        game = PROJECT_ROOT / "game"
        game_ok = (game / "project.godot").exists()
        assets_ok = (game / "assets" / "pixel" / "vault_map.png").exists() if game_ok else False
        add("game", "Vault game (Godot)", "ok" if game_ok and assets_ok else "fail",
            str(game) if game_ok and assets_ok else ("game folder missing" if not game_ok else "pixel art missing"),
            "" if game_ok and assets_ok else "Re-extract the Vault download: the game folder is incomplete.")
        if self.config["server"].get("web_dashboard"):
            add("web", "Browser dashboard", "ok" if WEB_DIST.exists() else "fail", str(WEB_DIST))
        status = await self.monitor.check_ollama()
        if status["reachable"]:
            add("ollama", "Ollama reachable", "ok", f"{status['base_url']} - version {status.get('version')}, "
                f"{len(status.get('models', []))} model(s) installed")
        else:
            add("ollama", "Ollama reachable", "fail", status.get("error", "unreachable"),
                "Start Ollama, or set the right address in config/vault.toml under [ollama] base_url "
                "(e.g. http://<windows-pc-ip>:11434), then restart the Vault. "
                "On the Windows PC set OLLAMA_HOST=0.0.0.0 so other machines can connect.")
        installed = [m["name"] for m in status.get("models", [])]
        for role, info in status.get("configured", {}).items():
            if not status["reachable"]:
                add(f"model_{role}", f"{role.title()} model: {info['model']}", "unknown",
                    "Can't check until Ollama is reachable.")
            elif info["installed"]:
                add(f"model_{role}", f"{role.title()} model: {info['model']}", "ok", "Installed.")
            else:
                add(f"model_{role}", f"{role.title()} model: {info['model']}", "warn",
                    "Not installed on this Ollama server. Installed: " + (", ".join(installed) or "none"),
                    f"Download it yourself with: ollama pull {info['model']} (the Vault never downloads large models "
                    "without asking), or put an installed model in config/vault.toml under [models] and restart.")
        gpu = self.monitor.gpu_info()
        add("gpu", "NVIDIA GPU on this machine", "ok" if gpu and gpu.get("gpus") else "info",
            ", ".join(g["name"] for g in gpu["gpus"]) if gpu and gpu.get("gpus") else
            "None detected here. Fine if Ollama runs on another machine (remote inference mode).")
        add("concurrency", "Inference limit", "ok",
            f"At most {self.gateway.max_concurrent} model request(s) at once (hard cap {self.gateway.stats()['hard_limit']}).")
        return checks

    def _on_ollama_change(self, what: str, status: dict) -> None:
        if what == "ollama_down":
            self.bus.publish("system", f"Ollama became unreachable at {status['base_url']}. The Vault keeps running; "
                             "model work will wait.", importance=4)
        else:
            self.bus.publish("system", f"Ollama is reachable again at {status['base_url']}.", importance=3)
