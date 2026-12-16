"""First-run AI setup for the start scripts (Mac and Linux): where does the village's AI run?

    python -m vault_server.setup_ai [--os mac|mac-old|linux] [--ask]

- Ollama reachable at the configured address: fine. On a computer without a graphics card (old Intel
  MacBook, most laptops on Linux) it switches the village to processor-friendly settings once: one AI
  request at a time and a small model. If the chosen model isn't downloaded, it offers to download it
  (with its size) and only does so if you say yes.
- Not reachable: offers to use Ollama on another computer on your network (for example your Windows PC
  with a graphics card), tests the address, and saves it in config/vault.toml.

Everything it changes is in config/vault.toml and can be changed later (Accounts → AI computer).
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import sys
import urllib.request
from pathlib import Path

from .config import PROJECT_ROOT

TOML = PROJECT_ROOT / "config" / "vault.toml"
EXAMPLE = PROJECT_ROOT / "config" / "vault.example.toml"
STATE = PROJECT_ROOT / "data" / "ai_setup.json"
CPU_MODEL = ("qwen3.5:4b", 3.3)


# ---------------------------------------------------------------- config file (keeps comments)
def set_toml(path: Path, section: str, key: str, value) -> None:
    """Set one value in a TOML file, keeping everything else (comments included) as it is."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    val = json.dumps(value) if isinstance(value, str) else str(value).lower() if isinstance(value, bool) else str(value)
    cur, insert_at = None, None
    for i, line in enumerate(lines):
        m = re.match(r"\s*\[([^\]]+)\]\s*$", line)
        if m:
            cur = m.group(1).strip()
            if cur == section:
                insert_at = i + 1
            continue
        if cur == section and re.match(rf"\s*{re.escape(key)}\s*=", line):
            lines[i] = f"{key} = {val}"
            break
    else:
        if insert_at is not None:
            lines.insert(insert_at, f"{key} = {val}")
        else:
            lines += ["", f"[{section}]", f"{key} = {val}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_config() -> dict:
    import tomllib
    try:
        return tomllib.loads(TOML.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_state(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- Ollama
def ollama_version(url: str, timeout: float = 3) -> str | None:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/version", timeout=timeout) as r:
            return json.loads(r.read()).get("version", "?")
    except Exception:  # noqa: BLE001
        return None


def installed_models(url: str) -> list[str]:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=5) as r:
            return [m["name"] for m in json.loads(r.read()).get("models", [])]
    except Exception:  # noqa: BLE001
        return []


def is_local(url: str) -> bool:
    from urllib.parse import urlparse
    return (urlparse(url).hostname or "") in ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def has_graphics_card() -> bool:
    if sys.platform == "darwin":
        return platform.machine() == "arm64"          # Apple Silicon; Intel Macs run Ollama on the processor
    return bool(shutil.which("nvidia-smi"))           # NVIDIA on Linux (AMD cards work too but aren't detected)


def normalise(addr: str) -> str:
    addr = addr.strip().rstrip("/")
    if not addr.startswith(("http://", "https://")):
        addr = "http://" + addr
    if not re.search(r":\d+$", addr.split("//", 1)[1]):
        addr += ":11434"
    return addr


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""


def pull(url: str, name: str) -> bool:
    req = urllib.request.Request(url.rstrip("/") + "/api/pull", data=json.dumps({"model": name}).encode(),
                                 headers={"Content-Type": "application/json"})
    last = -10
    try:
        with urllib.request.urlopen(req, timeout=3600) as r:
            for raw in r:
                line = json.loads(raw or b"{}")
                if line.get("error"):
                    print(f"\n  Download failed: {line['error']}")
                    return False
                if line.get("total"):
                    pct = int(100 * line.get("completed", 0) / line["total"])
                    if pct >= last + 5:
                        print(f"\r  Downloading {name}: {pct}%   ", end="", flush=True)
                        last = pct
                if line.get("status") == "success":
                    print(f"\r  Downloaded {name}.              ")
                    return True
    except Exception as e:  # noqa: BLE001
        print(f"\n  Download failed: {e}")
    return False


# ---------------------------------------------------------------- the steps
REMOTE_HELP = """
  To use the AI on your Windows PC from this computer:
    1. On the PC, open Ollama's settings (Ollama icon by the clock → Settings) and turn on
       "Expose Ollama to the network". If Windows Firewall asks, allow it on private networks.
    2. On the PC, find its address: press Windows key, type cmd, Enter, then type: ipconfig
       and look for "IPv4 Address" (something like 192.168.1.50).
    3. Both computers must be on the same Wi-Fi or network, and the PC must be on.
"""


def ask_remote(st: dict) -> str | None:
    print(REMOTE_HELP)
    for _ in range(3):
        addr = ask("  Address of the computer running Ollama (e.g. 192.168.1.50), or Enter to skip: ")
        if not addr:
            st["remote_skipped"] = True
            save_state(st)
            print("  Skipped. The village starts without AI; residents wait until it's connected.\n"
                  "  You can set it later in the game: Accounts → AI computer.")
            return None
        url = normalise(addr)
        v = ollama_version(url, timeout=5)
        if v:
            set_toml(TOML, "ollama", "base_url", url)
            models = installed_models(url)
            print(f"  Connected to Ollama {v} at {url}. Models there: {', '.join(models) or 'none yet'}")
            st["remote"] = url
            save_state(st)
            return url
        print(f"  Couldn't reach Ollama at {url}. Check step 1-3 above and try again.")
    return None


def cpu_defaults(url: str, st: dict) -> None:
    """Once: settings that suit a computer without a graphics card."""
    if st.get("cpu_defaults"):
        return
    name, size = CPU_MODEL
    set_toml(TOML, "inference", "max_concurrent", 1)
    set_toml(TOML, "models", "overseer", name)
    set_toml(TOML, "models", "worker", name)
    st["cpu_defaults"] = True
    save_state(st)
    print(f"  No graphics card here, so the AI runs on the processor. Set the village to one AI request at a\n"
          f"  time and the small model {name}. (Change it later in Residents.)")


def offer_models(url: str, st: dict) -> None:
    cfg = read_config()
    wanted = {cfg.get("models", {}).get("overseer"), cfg.get("models", {}).get("worker")} - {None}
    have = installed_models(url)
    from .inference.brains import CATALOG, same_model
    sizes = {m["name"]: m["size_gb"] for m in CATALOG}
    missing = [m for m in wanted if not any(same_model(m, h) for h in have)]
    if not missing or st.get("declined_pull") == sorted(missing):
        return
    for name in missing:
        size = sizes.get(name)
        a = ask(f"  The village uses the model {name}" + (f" ({size} GB download)" if size else "")
                + " and it isn't downloaded yet. Download it now? [Y/n] ")
        if a.lower() in ("", "y", "yes"):
            pull(url, name)
        else:
            st["declined_pull"] = sorted(missing)
            save_state(st)
            print("  OK. You can download models later in the game: Residents → Brain.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--os", default="linux", choices=["mac", "mac-old", "linux"])
    ap.add_argument("--ask", action="store_true", help="ask for an AI computer even if skipped before")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args(argv)
    if not TOML.exists() and EXAMPLE.exists():
        TOML.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    cfg = read_config()
    url = cfg.get("ollama", {}).get("base_url", "http://localhost:11434")
    st = state()
    v = ollama_version(url)
    if a.status:
        print(f"ollama={url} reachable={bool(v)} local={is_local(url)} gpu={has_graphics_card()}")
        return 0
    interactive = sys.stdin.isatty()
    if v:
        print(f"  AI: Ollama {v} at {url}" + ("" if is_local(url) else " (another computer)"))
        if is_local(url) and not has_graphics_card():
            cpu_defaults(url, st)
        if interactive:
            offer_models(url, st)
        return 0
    if not interactive:
        print(f"  AI: Ollama isn't reachable at {url}. The village starts anyway.")
        return 0
    if is_local(url) and a.os != "mac-old" and not a.ask:
        print(f"  AI: Ollama isn't running on this computer yet ({url}).")
        if st.get("remote_skipped"):
            return 0
        if ask("  Use the AI on another computer on your network instead? [y/N] ").lower() not in ("y", "yes"):
            st["remote_skipped"] = True
            save_state(st)
            return 0
    elif a.os == "mac-old" and not a.ask:
        print("  This Mac's macOS is too old for Ollama (it needs macOS 14 Sonoma), so the village's AI has to\n"
              "  run on another computer, like your Windows PC.")
        if st.get("remote_skipped"):
            print("  (Skipped before. Set it in the game: Accounts → AI computer.)")
            return 0
    new = ask_remote(st)
    if new:
        offer_models(new, st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
