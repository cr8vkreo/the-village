"""AI AGENT REALMS launcher: starts the backend (once) and the game (once).

- If the Vault backend is already running, it is reused, never started twice.
- The backend runs in its own terminal window ("AI AGENT REALMS - backend").
- If the game is already open, a second copy is not started.
- Godot is found automatically the first time (or you pick it once); the choice
  is remembered in config/godot_path.txt.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAME = ROOT / "game"
GODOT_FILE = ROOT / "config" / "godot_path.txt"
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
GODOT_MAC_URL = "https://godotengine.org/download/macos/"
GODOT_VERSION = "4.8-stable"
GODOT_LINUX_ZIP = (f"https://github.com/godotengine/godot-builds/releases/download/{GODOT_VERSION}/"
                   f"Godot_v{GODOT_VERSION}_linux.x86_64.zip")
GODOT_LINUX_PAGE = "https://godotengine.org/download/linux/"
_GODOT_BASE = f"https://github.com/godotengine/godot-builds/releases/download/{GODOT_VERSION}/Godot_v{GODOT_VERSION}_"
# One download per system. The macOS one is "universal": it runs on Intel Macs and on Apple Silicon (M1 and later).
GODOT_ZIPS = {"win": _GODOT_BASE + "win64.exe.zip", "mac": _GODOT_BASE + "macos.universal.zip",
              "linux": GODOT_LINUX_ZIP}


def port() -> int:
    try:
        import tomllib
        cfg = tomllib.loads((ROOT / "config" / "vault.toml").read_text(encoding="utf-8"))
        return int(cfg.get("server", {}).get("port", 8420))
    except Exception:
        return 8420


def backend_up(p: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/control/status", timeout=2) as r:
            return "simulation_paused" in json.loads(r.read())
    except Exception:
        return False


def start_backend(p: int) -> None:
    py = sys.executable
    if IS_WIN:
        # Start Python directly in its own console window (no cmd.exe, so no quoting problems).
        # VAULT_KEEP_OPEN makes the window wait for Enter if the backend ever stops, so errors stay readable.
        env = dict(os.environ, VAULT_KEEP_OPEN="1")
        subprocess.Popen([py, "-m", "vault_server"], cwd=ROOT, env=env,
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10))
    elif IS_MAC:
        # Its own Terminal window, like on Windows: close that window to stop the village.
        script = ROOT / "scripts" / "backend.command"
        script.chmod(0o755)
        subprocess.Popen(["open", "-a", "Terminal", str(script)])
    elif linux_terminal():
        # Its own terminal window, like on Windows and Mac: close it to stop the village.
        script = ROOT / "scripts" / "backend.command"
        script.chmod(0o755)
        subprocess.Popen(linux_terminal() + [str(script)], cwd=ROOT, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        (ROOT / "data").mkdir(exist_ok=True)
        log = open(ROOT / "data" / "backend.log", "a")
        subprocess.Popen([py, "-m", "vault_server"], cwd=ROOT, stdout=log, stderr=log, start_new_session=True)
    for i in range(60):
        if backend_up(p):
            return
        time.sleep(0.5)
    raise RuntimeError("The AI Agent Realms backend did not start. Look at the 'AI AGENT REALMS - backend' window for the error.")


def linux_terminal() -> list[str] | None:
    """A command that opens a new terminal window running the program given after it (Linux desktop)."""
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return None
    import shutil
    if shutil.which("gnome-terminal"):
        return ["gnome-terminal", "--title=AI AGENT REALMS - backend", "--"]
    if shutil.which("konsole"):
        return ["konsole", "-e"]
    if shutil.which("xfce4-terminal"):
        return ["xfce4-terminal", "--title=AI AGENT REALMS - backend", "-x"]
    if shutil.which("x-terminal-emulator"):
        return ["x-terminal-emulator", "-e"]
    if shutil.which("xterm"):
        return ["xterm", "-T", "AI AGENT REALMS - backend", "-e"]
    return None


def _version_key(path: Path) -> tuple:
    m = re.search(r"v(\d+)\.(\d+)(?:\.(\d+))?", path.name)
    return tuple(int(x or 0) for x in m.groups()) if m else (0, 0, 0)


def find_godot_mac() -> Path | None:
    """Godot on a Mac is an app bundle (Godot.app); the program inside it is what we run."""
    home = Path.home()
    apps: list[Path] = []
    for base in (Path("/Applications"), home / "Applications", home / "Godot", home / "Downloads", home / "Desktop",
                 ROOT.parent, ROOT.parent.parent):
        if base.exists():
            apps += [a for a in base.glob("Godot*.app") if "mono" not in a.name.lower()]
            apps += [a for a in base.glob("*/Godot*.app") if "mono" not in a.name.lower()]
    exes = [a / "Contents" / "MacOS" / "Godot" for a in apps]
    exes = [e for e in exes if e.exists()]
    if not exes:
        return None
    best = max(exes, key=lambda e: _version_key(e.parent.parent.parent))
    remember(best)
    return best


def find_godot() -> Path | None:
    if GODOT_FILE.exists():
        p = Path(GODOT_FILE.read_text(encoding="utf-8").strip())
        if p.exists():
            return p
    if IS_MAC:
        return find_godot_mac()
    home = Path.home()
    roots = [home / d for d in ("Desktop", "Downloads", "Documents", "OneDrive/Desktop", "OneDrive/Documents",
                                "AppData/Local/Programs")]
    roots += [home / "Godot", home / ".local" / "bin", Path("/opt"), Path("C:/Godot"), Path("C:/Program Files"), Path("C:/Program Files (x86)/Steam/steamapps/common"),
              ROOT.parent, ROOT.parent.parent]
    # Windows: Godot_v4.8-stable_win64.exe. Linux: Godot_v4.8-stable_linux.x86_64 or a plain "godot".
    pattern = re.compile(r"^godot.*\.exe$" if IS_WIN else r"^(godot4?|godot_v4[\w.\-]*\.(x86_64|arm64|64))$", re.I)
    found: list[Path] = []
    for base in roots:
        if not base.exists():
            continue
        base_depth = len(base.parts)
        for dirpath, dirnames, filenames in os.walk(base):
            if len(Path(dirpath).parts) - base_depth >= 4:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", ".venv")]
            for f in filenames:
                if pattern.match(f) and "console" not in f.lower() and "mono" not in f.lower() and \
                        (IS_WIN or os.access(Path(dirpath) / f, os.X_OK)):
                    found.append(Path(dirpath) / f)
    four = [f for f in found if _version_key(f)[0] == 4] or found
    if four:
        best = max(four, key=_version_key)
        remember(best)
        return best
    return None


def download_godot() -> Path | None:
    """Godot is free and small (about 70-150 MB). With the owner's OK, download the official build for this
    computer into ~/Godot: Windows, Linux, or macOS (one build for both Intel and Apple Silicon Macs)."""
    if not sys.stdin.isatty():
        return None
    system = "win" if IS_WIN else "mac" if IS_MAC else "linux"
    label = {"win": "Windows", "mac": "macOS (Intel and Apple Silicon)", "linux": "Linux"}[system]
    dest = Path.home() / "Godot"
    a = input(f"  Godot (the game engine) isn't installed. Download Godot {GODOT_VERSION} for {label}\n"
              f"  from the official Godot releases into {dest}? [Y/n] ").strip().lower()
    if a not in ("", "y", "yes"):
        return None
    import tempfile
    import zipfile
    try:
        print("  - Downloading Godot (a minute or two)...")
        dest.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp()) / "godot.zip"
        with urllib.request.urlopen(GODOT_ZIPS[system], timeout=600) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        if system == "mac":
            # ditto keeps the app's permissions and signature (Python's zip module would not)
            subprocess.run(["ditto", "-x", "-k", str(tmp), str(dest)], check=True)
            exe = dest / "Godot.app" / "Contents" / "MacOS" / "Godot"
        else:
            with zipfile.ZipFile(tmp) as z:
                names = [n for n in z.namelist() if "console" not in n.lower() and
                         (n.lower().endswith(".exe") if system == "win" else n.endswith("x86_64"))]
                z.extract(names[0], dest)
            exe = dest / names[0]
            if system == "linux":
                exe.chmod(0o755)
        tmp.unlink(missing_ok=True)
        remember(exe)
        print(f"  - Godot saved to {exe}")
        return exe
    except Exception as e:  # noqa: BLE001
        page = {"win": "https://godotengine.org/download/windows/", "mac": GODOT_MAC_URL, "linux": GODOT_LINUX_PAGE}
        print(f"  - Couldn't download Godot ({e}). Opening the download page instead: download Godot {GODOT_VERSION},\n"
              f"    unzip it into {dest}, then start the village again.")
        opener = ["cmd", "/c", "start", ""] if IS_WIN else ["open"] if IS_MAC else ["xdg-open"]
        subprocess.run(opener + [page[system]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return None


download_godot_linux = download_godot      # older name


def ask_for_godot() -> Path | None:
    got = download_godot()
    if got:
        return got
    if IS_MAC:
        print("  - Godot 4 isn't installed. Opening its download page: download Godot for macOS, drag Godot\n"
              "    into your Applications folder, open it once, then double-click 'Start Vault.command' again.")
        subprocess.run(["open", GODOT_MAC_URL])
        return None
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("AI AGENT REALMS", "I couldn't find Godot 4 on this PC.\nPlease select the Godot program "
                                         "(for example Godot_v4.8-stable_win64.exe). You only need to do this once.")
        chosen = filedialog.askopenfilename(title="Select Godot 4",
                                            filetypes=[("Godot", "*.exe" if IS_WIN else "*"), ("All files", "*")])
        root.destroy()
        if chosen:
            remember(Path(chosen))
            return Path(chosen)
    except Exception as e:
        print(f"  (Could not open a file picker: {e})")
    return None


def remember(p: Path) -> None:
    GODOT_FILE.parent.mkdir(parents=True, exist_ok=True)
    GODOT_FILE.write_text(str(p), encoding="utf-8")


def game_running() -> bool:
    try:
        import psutil
    except ImportError:
        return False
    game = str(GAME).lower().replace("\\", "/")
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            name = (proc.info["name"] or "").lower()
            cmd = " ".join(proc.info["cmdline"] or []).lower().replace("\\", "/")
        except Exception:
            continue
        at = cmd.find(game)
        ends = at >= 0 and cmd[at + len(game):at + len(game) + 1] in ("", " ", "/", '"')
        if "godot" in name and ends and "--editor" not in cmd and " -e " not in f" {cmd} ":
            return True
    return False


def prepare_game(godot: Path) -> None:
    """First run of a new game version: let Godot import the art once (about a minute)."""
    if (GAME / ".godot" / "imported").exists():
        return
    print("  - Preparing the game's pixel art for first use (about a minute)...")
    try:
        subprocess.run([str(godot), "--headless", "--import", "--path", str(GAME)], cwd=GAME, timeout=600,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW if IS_WIN else 0)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"    (import step didn't finish: {e}; the game will import as it opens)")


def start_game(godot: Path) -> None:
    prepare_game(godot)
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if IS_WIN else 0
    subprocess.Popen([str(godot), "--path", str(GAME)], cwd=GAME, creationflags=flags,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not IS_WIN)


def main() -> int:
    p = port()
    print("  AI AGENT REALMS launcher")
    if backend_up(p):
        print("  - Vault backend is already running. Reusing it.")
    else:
        print("  - Starting the Vault backend (its own window)...")
        start_backend(p)
        print("  - Vault backend is up.")
    if game_running():
        print("  - The AI Agent Realms game is already open. Not starting a second copy.")
        return 0
    godot = find_godot() or ask_for_godot()
    if not godot:
        print("  - No Godot selected, so the game can't open. The backend is still running.")
        return 2
    print(f"  - Opening the Vault game with {godot.name}...")
    start_game(godot)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"\n  ERROR: {e}")
        sys.exit(1)
