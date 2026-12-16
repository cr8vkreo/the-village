"""The Mac pieces: finding Godot.app, the Apple Silicon memory estimate, and the start scripts."""
import os
import sys

import pytest
import subprocess
from pathlib import Path

import launcher
from vault_server.system import monitor


def test_finds_newest_godot_app(tmp_path, monkeypatch):
    for name in ("Godot_v4.6-stable.app", "Godot_v4.8-stable.app", "Godot_mono.app"):
        exe = tmp_path / "Applications" / name / "Contents" / "MacOS" / "Godot"
        exe.parent.mkdir(parents=True)
        exe.write_text("")
    monkeypatch.setattr(launcher, "GODOT_FILE", tmp_path / "godot_path.txt")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    found = launcher.find_godot_mac()
    assert found and "4.8" in str(found) and found.name == "Godot"
    assert (tmp_path / "godot_path.txt").read_text().endswith("Godot")


def test_apple_silicon_memory_estimate():
    g = monitor.apple_silicon_gpu()
    assert g["gpus"][0]["shared"] and g["gpus"][0]["mem_total_mb"] > 0


@pytest.mark.skipif(sys.platform == "win32", reason="Mac/Linux start scripts are checked on Mac and Linux")
def test_mac_scripts_are_valid_and_executable():
    root = Path(launcher.__file__).parent
    for f in (root / "Start Vault.command", root / "scripts" / "backend.command"):
        assert os.access(f, os.X_OK), f
        assert subprocess.run(["bash", "-n", str(f)]).returncode == 0
        assert "\r\n" not in f.read_text()


def test_set_toml_keeps_comments_and_adds_missing_keys(tmp_path):
    import tomllib
    from vault_server.setup_ai import normalise, set_toml
    p = tmp_path / "v.toml"
    p.write_text(Path(launcher.__file__).parent.joinpath("config", "vault.example.toml").read_text())
    set_toml(p, "ollama", "base_url", "http://192.168.1.50:11434")
    set_toml(p, "inference", "max_concurrent", 1)
    set_toml(p, "models", "worker", "qwen3.5:4b")
    set_toml(p, "focus", "x", True)
    d = tomllib.loads(p.read_text())
    assert d["ollama"]["base_url"] == "http://192.168.1.50:11434" and d["ollama"]["keep_alive"] == "30m"
    assert d["inference"]["max_concurrent"] == 1 and d["models"]["worker"] == "qwen3.5:4b"
    assert d["models"]["overseer"] == "gemma4:e4b" and d["focus"]["x"] is True
    assert "# Remote inference mode" in p.read_text()
    assert normalise("192.168.1.50") == "http://192.168.1.50:11434"
    assert normalise("http://pc.local:11434/") == "http://pc.local:11434"


def test_setup_ai_switches_a_computer_without_graphics_card_to_cpu_settings(tmp_path, monkeypatch, capsys):
    import tomllib
    from fake_ollama import FakeOllama
    from vault_server import setup_ai as S
    root = Path(launcher.__file__).parent
    toml = tmp_path / "vault.toml"
    toml.write_text((root / "config" / "vault.example.toml").read_text())
    monkeypatch.setattr(S, "TOML", toml)
    monkeypatch.setattr(S, "STATE", tmp_path / "ai_setup.json")
    monkeypatch.setattr(S, "has_graphics_card", lambda: False)
    with FakeOllama() as fake:
        S.set_toml(toml, "ollama", "base_url", fake.url.replace("127.0.0.1", "localhost"))
        assert S.main(["--os", "linux"]) == 0
    d = tomllib.loads(toml.read_text())
    assert d["inference"]["max_concurrent"] == 1 and d["models"]["worker"] == "qwen3.5:4b"
    assert "processor" in capsys.readouterr().out
    # unreachable, nobody at the keyboard: starts anyway, changes nothing
    S.set_toml(toml, "ollama", "base_url", "http://127.0.0.1:9")
    assert S.main(["--os", "mac-old"]) == 0
    assert "starts anyway" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no 'executable' file permission")
def test_linux_godot_finder_ignores_zips_and_scripts(tmp_path, monkeypatch):
    d = tmp_path / "Downloads"
    d.mkdir()
    for n in ("Godot_v4.8-stable_linux.x86_64.zip", "godot-stub.sh"):
        (d / n).write_text("")
    monkeypatch.setattr(launcher, "GODOT_FILE", tmp_path / "godot_path.txt")
    monkeypatch.setattr(launcher, "IS_MAC", False)
    monkeypatch.setattr(launcher, "ROOT", tmp_path / "x" / "y" / "vault")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert launcher.find_godot() is None
    exe = tmp_path / "Godot" / "Godot_v4.8-stable_linux.x86_64"
    exe.parent.mkdir()
    exe.write_text("")
    assert launcher.find_godot() is None          # not executable yet
    exe.chmod(0o755)
    assert launcher.find_godot() == exe
