"""Launcher: never two backends, never two games, finds the right Godot."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import launcher  # noqa: E402


class FakeProc:
    def __init__(self, name, cmdline):
        self.info = {"name": name, "cmdline": cmdline}


def fake_psutil(procs):
    return types.SimpleNamespace(process_iter=lambda attrs: procs)


def test_game_running_detects_only_the_vault_game(monkeypatch):
    game = str(launcher.GAME)
    cases = [
        ([FakeProc("Godot_v4.8-stable_win64.exe", ["godot.exe", "--path", game])], True),
        ([FakeProc("Godot_v4.8-stable_win64.exe", ["godot.exe", "--path", game + "-3d"])], False),
        ([FakeProc("Godot_v4.8-stable_win64.exe", ["godot.exe", "--editor", "--path", game])], False),  # editor only
        ([FakeProc("Godot_v4.8-stable_win64.exe", ["godot.exe", "--path", "C:/other/project"])], False),
        ([FakeProc("python.exe", ["python", "-m", "vault_server"])], False),
    ]
    for procs, expected in cases:
        monkeypatch.setitem(sys.modules, "psutil", fake_psutil(procs))
        assert launcher.game_running() is expected


def test_backend_reused_when_already_up(monkeypatch):
    started = []
    monkeypatch.setattr(launcher, "backend_up", lambda p: True)
    monkeypatch.setattr(launcher, "start_backend", lambda p: started.append(p))
    monkeypatch.setattr(launcher, "game_running", lambda: True)
    assert launcher.main() == 0
    assert started == []


def test_game_not_started_twice(monkeypatch):
    launched = []
    monkeypatch.setattr(launcher, "backend_up", lambda p: True)
    monkeypatch.setattr(launcher, "game_running", lambda: True)
    monkeypatch.setattr(launcher, "start_game", lambda g: launched.append(g))
    launcher.main()
    assert launched == []


def test_find_godot_prefers_newest_4x_and_skips_console(tmp_path, monkeypatch):
    for name in ["Godot_v4.6-stable_win64.exe", "Godot_v4.8-stable_win64.exe",
                 "Godot_v4.8-stable_win64_console.exe", "Godot_v3.5-stable_win64.exe"]:
        (tmp_path / "Downloads" / "godot").mkdir(parents=True, exist_ok=True)
        (tmp_path / "Downloads" / "godot" / name).write_text("x")
    monkeypatch.setattr(launcher, "IS_WIN", True)
    monkeypatch.setattr(launcher, "IS_MAC", False)
    monkeypatch.setattr(launcher.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(launcher, "GODOT_FILE", tmp_path / "godot_path.txt")
    monkeypatch.setattr(launcher, "ROOT", tmp_path / "nowhere" / "x")
    found = launcher.find_godot()
    assert found.name == "Godot_v4.8-stable_win64.exe"
    assert (tmp_path / "godot_path.txt").read_text().endswith("Godot_v4.8-stable_win64.exe")
    # remembered choice is used next time without searching
    assert launcher.find_godot() == found


def test_windows_backend_starts_python_directly(monkeypatch):
    calls = []
    monkeypatch.setattr(launcher, "IS_WIN", True)
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    monkeypatch.setattr(launcher, "backend_up", lambda p: len(calls) > 0)
    launcher.start_backend(8420)
    args, kw = calls[0]
    assert args[0] == launcher.sys.executable and args[1:] == ["-m", "vault_server"]  # no cmd.exe, no quoting
    assert kw["env"]["VAULT_KEEP_OPEN"] == "1" and kw["cwd"] == launcher.ROOT
