import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from vault_server.characters.repo import CharacterRepo  # noqa: E402
from vault_server.config import load_config  # noqa: E402
from vault_server.db import Database  # noqa: E402
from vault_server.events import EventBus  # noqa: E402
from vault_server.sim.engine import SimulationEngine  # noqa: E402
from vault_server.world.layout import Layout  # noqa: E402


@pytest.fixture
def cfg(tmp_path):
    return load_config(path=tmp_path / "none.toml", overrides={
        "database": {"path": str(tmp_path / "vault.db"), "backup_dir": str(tmp_path / "backups")},
        "simulation": {"seed": 1234, "minutes_per_real_second": 1.0, "save_every_ticks": 5,
                       "time_mode": "fast"},
        "ollama": {"base_url": "http://127.0.0.1:1", "timeout_seconds": 5},
        "cloud": {"secrets_path": str(tmp_path / "secrets.json")},
        "files": {"root": str(tmp_path / "Village Files")},
        "hardware": {"auto_package": False},
        "tools": {"web": False},          # tests never go on the internet (tests/test_tools.py turns it on)
    })


def build_world(cfg):
    db = Database(cfg["database"]["path"], cfg["database"]["backup_dir"])
    layout = Layout.load()
    repo = CharacterRepo(db, layout)
    holder = {}
    bus = EventBus(db, clock_fn=lambda: holder["engine"].clock.minutes if "engine" in holder else 0.0)
    engine = SimulationEngine(db, layout, repo, bus, cfg)
    holder["engine"] = engine
    return db, layout, repo, bus, engine


@pytest.fixture
def world(cfg):
    db, layout, repo, bus, engine = build_world(cfg)
    repo.seed_if_empty()
    engine.load()
    yield db, layout, repo, bus, engine
    db.close()


def run_ticks(engine, seconds: float, dt: float = 0.5):
    for _ in range(int(seconds / dt)):
        engine.tick(dt)
