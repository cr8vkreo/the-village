"""Static checks on the Windows start file (it can't be run on Linux, so check its structure)."""
import re
from pathlib import Path

BAT = Path(__file__).resolve().parent.parent / "Start Vault.bat"


def test_every_goto_and_call_has_a_label():
    text = BAT.read_bytes().decode()
    labels = {m.lower() for m in re.findall(r"^:(\w+)\s*$", text, re.M)}
    targets = {m.lower() for m in re.findall(r"(?:goto|call)\s+:(\w+)", text, re.I)}
    assert targets - {"eof"} <= labels, f"missing labels: {targets - labels}"


def test_windows_line_endings_and_key_steps():
    raw = BAT.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    text = raw.decode()
    for needed in (":launch", "launcher.py", "-m venv .venv", "pip install", "installed.ok", "pause"):
        assert needed in text, needed
    # the setup must come before the launch, and the first-run check must skip to the launch
    assert text.index("-m venv .venv") < text.index("\r\n:launch\r\n")
    assert 'goto :launch' in text
