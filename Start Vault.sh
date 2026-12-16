#!/bin/bash
# AI AGENT REALMS for Ubuntu (and other Linux).
# First time: right-click this file -> "Run as a Program" (Ubuntu's Files app never runs scripts on a
# double-click; it opens them in the text editor). Or in a terminal: bash "Start Vault.sh"
# It sets everything up and adds "The Village" to your app list, so after that you start it from there.
SELF="$(readlink -f "$0")"
cd "$(dirname "$SELF")" || exit 1

# Started from the Files app (right-click -> Run as a Program) there is no window to show messages or
# answer questions in, so open one and run there.
if [ ! -t 0 ] && [ -z "$VAULT_IN_TERMINAL" ] && { [ -n "$DISPLAY" ] || [ -n "$WAYLAND_DISPLAY" ]; }; then
  export VAULT_IN_TERMINAL=1
  if command -v gnome-terminal >/dev/null 2>&1; then exec gnome-terminal --title="AI AGENT REALMS" -- bash "$SELF"
  elif command -v konsole >/dev/null 2>&1; then exec konsole -e bash "$SELF"
  elif command -v xfce4-terminal >/dev/null 2>&1; then exec xfce4-terminal --title="AI AGENT REALMS" -x bash "$SELF"
  elif command -v x-terminal-emulator >/dev/null 2>&1; then exec x-terminal-emulator -e bash "$SELF"
  elif command -v xterm >/dev/null 2>&1; then exec xterm -T "AI AGENT REALMS" -e bash "$SELF"
  fi
fi
echo ""
echo "  AI AGENT REALMS - starting up"
echo "  ======================="
echo ""

fail() {
  echo ""
  echo "  Something went wrong (see above). Copy the message and send it to Claude."
  read -r -p "  Press Enter to close this window. " _
  exit 1
}
yes_no() {  # yes_no "question" -> 0 for yes (Enter = yes)
  read -r -p "$1 [Y/n] " a
  case "$a" in ""|y|Y|yes|Yes) return 0 ;; *) return 1 ;; esac
}

[ -f vault_server/__main__.py ] || { echo "  The vault_server folder is missing. Unzip the whole download first."; fail; }

# --- 1. Python 3.11 or newer (Ubuntu 24.04 has 3.12)
PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "  Python 3.11 or newer isn't installed (Ubuntu 24.04 or newer has it built in)."
  echo "  Easiest fix: install Ubuntu 24.04 LTS or newer. On an older Ubuntu I can try apt:"
  if yes_no "  Try installing a newer Python with apt now (asks for your password)?"; then
    sudo apt update
    for v in 3.13 3.12 3.11; do
      if apt-cache show "python$v" >/dev/null 2>&1 && sudo apt install -y "python$v" "python$v-venv"; then
        PY="python$v"; break
      fi
    done
    [ -n "$PY" ] || echo "  apt has no Python 3.11+ for this Ubuntu version. Please upgrade to Ubuntu 24.04 or newer."
  fi
  [ -n "$PY" ] || fail
fi
echo "  Found Python: $("$PY" --version)"

# --- 2. First run only: private Python environment + a few small packages (needs internet once)
if [ ! -f .venv/installed.ok ]; then
  if ! "$PY" -c 'import ensurepip' >/dev/null 2>&1; then
    VER=$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
    echo "  Ubuntu needs one more package to make Python environments: python$VER-venv"
    if yes_no "  Install it with apt now (asks for your password)?"; then
      sudo apt install -y "python$VER-venv" || fail
    else
      fail
    fi
  fi
  echo "  First run: installing what the Vault needs. This takes about a minute..."
  rm -rf .venv
  "$PY" -m venv .venv || fail
  ./.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt || { rm -rf .venv; fail; }
  echo ok > .venv/installed.ok
  echo "  Setup complete."
fi
[ -f config/vault.toml ] || cp config/vault.example.toml config/vault.toml
mkdir -p data

# --- 3. Add "The Village" to the app list (once), so you can start it with a click from now on
DESK="$HOME/.local/share/applications/the-village.desktop"
if [ ! -f "$DESK" ] || ! grep -q "$(pwd)" "$DESK"; then
  mkdir -p "$(dirname "$DESK")"
  cat > "$DESK" <<DESKTOP
[Desktop Entry]
Type=Application
Name=The Village
Comment=AI AGENT REALMS: your local AI village
Exec=bash "$(pwd)/Start Vault.sh"
Path=$(pwd)
Icon=$(pwd)/game/icon.png
Terminal=true
Categories=Utility;
DESKTOP
  chmod +x "$DESK"
  echo "  Added 'The Village' to your apps (press the Super key and type Village)."
fi

# --- 4. The local AI (Ollama). On a laptop without a graphics card it runs on the processor: slower,
#        but it works offline. Or use Ollama on another computer (your Windows PC) over the network.
if ! curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1 && ! command -v ollama >/dev/null 2>&1 \
   && [ ! -f data/ai_setup.json ]; then
  echo ""
  echo "  Where should the village's AI run?"
  echo "    1) On this computer: install Ollama (official installer, asks for your password)."
  echo "       Without a graphics card it uses the processor: slow but private and offline."
  echo "    2) On another computer on your network that already runs Ollama (like your Windows PC)."
  echo "    3) Decide later."
  read -r -p "  Choose 1, 2 or 3: " choice
  case "$choice" in
    1)
      command -v curl >/dev/null 2>&1 || sudo apt install -y curl
      curl -fsSL https://ollama.com/install.sh | sh || echo "  Ollama didn't install (see above)."
      sleep 3 ;;
    2) ./.venv/bin/python -m vault_server.setup_ai --os linux --ask ;;
    *) echo "{}" > data/ai_setup.json ;;
  esac
elif command -v ollama >/dev/null 2>&1 && ! curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  (ollama serve >/dev/null 2>&1 &) ; sleep 3
fi
./.venv/bin/python -m vault_server.setup_ai --os linux

# --- 4b. A Mac running Ubuntu: Ubuntu doesn't drive a MacBook's fans well by itself, so it runs hot while the
#          AI thinks. The small "mbpfan" helper fixes that (asked once).
if grep -qi apple /sys/class/dmi/id/sys_vendor 2>/dev/null && ! command -v mbpfan >/dev/null 2>&1 \
   && [ ! -f .mbpfan_asked ]; then
  touch .mbpfan_asked
  echo ""
  echo "  This is a Mac running Linux. Linux doesn't speed up a MacBook's fans properly on its own, so the"
  echo "  laptop gets hot while the AI works. The free helper 'mbpfan' (from Ubuntu's own apps) fixes that."
  if yes_no "  Install the Mac fan helper now (asks for your password)?"; then
    sudo apt install -y mbpfan lm-sensors && sudo systemctl enable --now mbpfan \
      && echo "  Fan helper installed and running." || echo "  Couldn't install it now; the village still works."
  fi
fi

# --- 5. Start the backend (once, in its own window) and the game (once)
chmod +x scripts/backend.command 2>/dev/null
./.venv/bin/python launcher.py || fail
echo ""
echo "  Done. The backend runs in the 'AI AGENT REALMS - backend' window (close it to stop the village)."
sleep 4
