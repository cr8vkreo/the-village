#!/bin/bash
# AI AGENT REALMS backend for macOS. Started by the launcher in its own Terminal window.
# Close this window (or press Ctrl+C) to stop the village.
cd "$(dirname "$0")/.." || exit 1
printf '\033]0;AI AGENT REALMS - backend\007'
export VAULT_KEEP_OPEN=1
exec ./.venv/bin/python -m vault_server
