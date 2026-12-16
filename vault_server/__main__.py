"""Start the Vault backend:  python -m vault_server

This terminal window is the Vault's control box: it shows startup checks and
important events in plain text. The AI Agent Realms game is the only screen you need.
"""
import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime

import uvicorn

from .api.app import create_app
from .config import load_config
from .vault import Vault

BAR = "=" * 64


def say(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def keep_window_open() -> None:
    """When started by the launcher in its own window, don't let the window vanish with the message."""
    if os.environ.get("VAULT_KEEP_OPEN"):
        try:
            input("\nPress Enter to close this window...")
        except (EOFError, KeyboardInterrupt):
            pass


def main() -> None:
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW("AI AGENT REALMS - backend")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="AI Agent Realms - local-first AI agent worlds")
    parser.add_argument("--config", help="Path to vault.toml")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--open", action="store_true", help="Open the browser dashboard (only if it is enabled)")
    args = parser.parse_args()

    try:  # make sure the terminal can print every character in names and events
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    base_cfg = load_config(args.config)
    from . import villages
    current = villages.load()["current"]
    cfg = villages.config_for(base_cfg, current if villages.get(current) else "home")
    host = args.host or cfg["server"]["host"]
    port = args.port or cfg["server"]["port"]
    detail = int(cfg["server"].get("console_detail", 2))

    vault = Vault(cfg)
    vault.base_config = base_cfg
    vault.console = say

    def print_event(ev: dict) -> None:
        if ev["importance"] < detail:
            return
        m = int(ev["vault_time"]) % 1440
        t, s = ev["type"], ev["summary"]
        if t == "message":
            print(f"        {s}", flush=True)               # a line of dialogue
        elif t == "conversation":
            say(f"  -- {s}")
        elif t in ("mission", "task", "review", "suggestion"):
            say(f"[{t.upper()}] {s}")
        else:
            flag = "!! " if ev["importance"] >= 4 else ""
            say(f"{flag}Vault {m // 60:02d}:{m % 60:02d}  {s}")

    vault.bus.listeners.append(print_event)

    async def startup_report() -> None:
        await asyncio.sleep(1.5)
        try:
            checks = await vault.setup_checks()
        except Exception as e:  # never let the report stop the Vault
            say(f"Startup checks failed to run: {e}")
            return
        print(BAR, flush=True)
        print("  STARTUP CHECKS", flush=True)
        for c in checks:
            mark = {"ok": "[ OK ]", "warn": "[WARN]", "fail": "[FAIL]"}.get(c["status"], "[INFO]")
            print(f"  {mark} {c['label']}: {c['detail']}", flush=True)
            if c.get("fix") and c["status"] in ("warn", "fail"):
                print(f"         -> {c['fix']}", flush=True)
        print(BAR, flush=True)

    app = create_app(vault)
    orig_lifespan = app.router.lifespan_context

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(a):
        async with orig_lifespan(a):
            asyncio.get_running_loop().create_task(startup_report())
            yield

    app.router.lifespan_context = lifespan

    print(BAR, flush=True)
    print("  AI AGENT REALMS - backend", flush=True)
    print(f"  Running on http://{host}:{port}  (the Vault game connects here)", flush=True)
    print("  Keep this window open while you use the Vault. Closing the game is fine:", flush=True)
    print("  the Vault keeps running. Press Ctrl+C here to shut it down cleanly.", flush=True)
    print(BAR, flush=True)
    if args.open and cfg["server"].get("web_dashboard"):
        import threading
        import webbrowser
        threading.Timer(3.0, webbrowser.open, [f"http://localhost:{port}"]).start()
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    except OSError as e:
        say(f"Could not start on port {port}: {e}. Is the Vault already running in another window?")
        sys.exit(1)
    say("Vault shut down.")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        keep_window_open()
        raise
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"\nThe AI Agent Realms backend stopped because of an error: {exc}")
        keep_window_open()
        sys.exit(1)
    else:
        keep_window_open()
