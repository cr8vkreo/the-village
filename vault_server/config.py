"""Configuration loading.

Settings come from three layers (later layers win):
  1. Built-in defaults (below)
  2. config/vault.toml (copy config/vault.example.toml to create it)
  3. Environment variables (VAULT_*), handy for Docker
Some values (model names, Ollama URL) can also be changed at runtime from the
UI; those are stored in the database `settings` table and applied on top.
"""
from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Hard ceiling for simultaneous model requests. The config may LOWER this to 1,
# but nothing (config, UI, or a model) can raise it above 2.
HARD_MAX_CONCURRENT_INFERENCE = 2

DEFAULTS: dict = {
    "server": {"host": "127.0.0.1", "port": 8420, "web_dashboard": False, "console_detail": 2},
    "database": {"path": "data/vault.db", "backup_dir": "data/backups"},
    "simulation": {
        "tick_seconds": 0.5,
        # Vault clock speed: vault minutes that pass per real second.
        # 1.0 => one vault day lasts 24 real minutes.
        "minutes_per_real_second": 1.0,
        # "real": the village keeps the computer's real clock (a village day is a real day);
        # "fast": minutes_per_real_second applies. The owner can switch in the game (Focus panel).
        "time_mode": "real",
        "save_every_ticks": 10,
        "seed": None,
        # Everyday village life (planting, cooking, fishing...) when residents have no task.
        "village_life": True,
    },
    "ollama": {
        "base_url": "http://localhost:11434",
        "timeout_seconds": 600,
        "keep_alive": "30m",
    },
    "models": {"overseer": "gemma4:e4b", "worker": "gemma4:e4b"},
    "inference": {"max_concurrent": 2},
    # On the first start an old laptop switches itself to the 'tiny' package (see hardware.py).
    "hardware": {"auto_package": True},
    # API keys for cloud brains (Claude) live in this file on this PC only.
    "cloud": {"secrets_path": "config/secrets.json"},
    # The owner's files: Inbox, Library, My Businesses, Objectives.md, Finished Work, Archive.
    "files": {"root": "Village Files"},
    # Real-world tools (read-only web research, the workshop sandbox, night pictures). See tools.py.
    "tools": {"web": True, "workshop": True, "image_gen": True},
}

ENV_OVERRIDES = {
    "VAULT_HOST": ("server", "host", str),
    "VAULT_PORT": ("server", "port", int),
    "VAULT_DB": ("database", "path", str),
    "VAULT_OLLAMA_URL": ("ollama", "base_url", str),
    "VAULT_OVERSEER_MODEL": ("models", "overseer", str),
    "VAULT_WORKER_MODEL": ("models", "worker", str),
    "VAULT_CLOCK_SPEED": ("simulation", "minutes_per_real_second", float),
}


def _merge(base: dict, extra: dict) -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(path: str | os.PathLike | None = None, overrides: dict | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    cfg_path = Path(path or os.environ.get("VAULT_CONFIG", PROJECT_ROOT / "config" / "vault.toml"))
    if cfg_path.exists():
        with open(cfg_path, "rb") as fh:
            _merge(cfg, tomllib.load(fh))
    for env, (section, key, cast) in ENV_OVERRIDES.items():
        if env in os.environ:
            cfg[section][key] = cast(os.environ[env])
    if overrides:
        _merge(cfg, overrides)
    cfg["inference"]["max_concurrent"] = clamp_concurrency(cfg["inference"]["max_concurrent"])
    db_path = Path(cfg["database"]["path"])
    if not db_path.is_absolute() and str(db_path) != ":memory:":
        cfg["database"]["path"] = str(PROJECT_ROOT / db_path)
    backup = Path(cfg["database"]["backup_dir"])
    if not backup.is_absolute():
        cfg["database"]["backup_dir"] = str(PROJECT_ROOT / backup)
    fr = Path(cfg["files"]["root"])
    if not fr.is_absolute():
        cfg["files"]["root"] = str(PROJECT_ROOT / fr)
    sp = Path(cfg["cloud"]["secrets_path"])
    if not sp.is_absolute():
        cfg["cloud"]["secrets_path"] = str(PROJECT_ROOT / sp)
    return cfg


def clamp_concurrency(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = HARD_MAX_CONCURRENT_INFERENCE
    return max(1, min(HARD_MAX_CONCURRENT_INFERENCE, value))
