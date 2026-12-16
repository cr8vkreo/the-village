#!/bin/bash
# AI AGENT REALMS for macOS: double-click this file to start the village.
# (The first time, macOS may block it: right-click it, choose Open, then Open again.)
cd "$(dirname "$0")" || exit 1
printf '\033]0;AI AGENT REALMS\007'
echo ""
echo "  AI AGENT REALMS - starting up"
echo "  ======================="
echo ""

# Files downloaded from the internet are marked "quarantined"; clear that for this folder only,
# so the backend window and the game can open without more warnings.
xattr -dr com.apple.quarantine . 2>/dev/null

fail() {
  echo ""
  echo "  Something went wrong (see above). Copy the message and send it to Claude."
  echo "  Press Enter to close this window."
  read -r _
  exit 1
}

if [ ! -f vault_server/__main__.py ]; then
  echo "  The vault_server folder is missing. Unzip the whole download and run this file from inside it."
  fail
fi

# --- 1. Python 3.11 or newer (the python3 that comes with macOS is too old)
PY=""
for c in python3.13 python3.12 python3.11 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "  Python 3.11 or newer is not installed. Opening the Python download page."
  echo "  Install the macOS version, then double-click 'Start Vault.command' again."
  open "https://www.python.org/downloads/macos/"
  fail
fi
echo "  Found Python: $("$PY" --version)"

# --- 2. First run only: private Python environment + a few small packages (needs internet once)
if [ ! -f .venv/installed.ok ]; then
  echo "  First run: installing what the Vault needs. This takes about a minute..."
  rm -rf .venv
  "$PY" -m venv .venv || fail
  ./.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt || { rm -rf .venv; fail; }
  echo ok > .venv/installed.ok
  echo "  Setup complete."
fi
[ -f config/vault.toml ] || cp config/vault.example.toml config/vault.toml

# --- 3. The local AI (Ollama). Its Mac app needs macOS 14 Sonoma or newer. Older Macs (like a 2013
#        MacBook Pro, which stops at Big Sur) use Ollama on another computer instead, e.g. your Windows PC.
MACOS_MAJOR=$(sw_vers -productVersion | cut -d. -f1)
OSKIND=mac
if [ "$MACOS_MAJOR" -lt 14 ]; then OSKIND=mac-old; fi
if [ "$OSKIND" = mac ] && ! curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  if [ -d /Applications/Ollama.app ]; then
    echo "  Starting Ollama..."
    open -a Ollama
    sleep 5
  elif [ ! -f data/ai_setup.json ]; then
    echo "  Ollama (the local AI) isn't installed. Opening ollama.com: download it for macOS,"
    echo "  move it to Applications and open it. The village starts anyway and connects when it's ready."
    open "https://ollama.com/download/mac"
  fi
fi
./.venv/bin/python -m vault_server.setup_ai --os "$OSKIND"

# --- 4. Start the backend (once, in its own window) and the game (once)
chmod +x scripts/backend.command 2>/dev/null
./.venv/bin/python launcher.py || fail
echo ""
echo "  Done. The backend runs in the 'AI AGENT REALMS - backend' window (close it to stop the village)."
echo "  You can close this window."
sleep 4
