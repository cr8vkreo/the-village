#!/usr/bin/env sh
# Start the Vault (Linux/macOS). First run creates a private Python environment in .venv.
set -e
cd "$(dirname "$0")/.."
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip >/dev/null
  .venv/bin/pip install -r requirements.txt
fi
[ -f config/vault.toml ] || cp config/vault.example.toml config/vault.toml
exec .venv/bin/python -m vault_server "$@"
