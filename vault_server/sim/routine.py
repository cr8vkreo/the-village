"""Daily routines: turns a character's schedule + the clock into an Intent.

This is deliberately plain code, not an AI model. It runs every tick for
every character at almost no cost. Controlled randomness:
  * each character's block changes are shifted by up to +/-12 vault minutes,
    differently each day, so the Vault doesn't move in lockstep;
  * free/social time picks a room by the character's weighted preferences.
Both are seeded, so the same Vault behaves the same way in tests.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

from ..characters.repo import parse_hhmm
from .states import CharState, Priority

JITTER_MINUTES = 12


@dataclass
class Intent:
    key: str                 # identifies this particular plan; a new key means "re-plan"
    priority: int
    room_id: str
    kind: str                # work | break | rest | free | social | assignment ...
    state_on_arrival: str
    activity: str
    reason: str
    target: list | None = None   # exact place to stand (x, y); None = any free spot in the room


def _stable_rand(*parts) -> random.Random:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


def block_starts(character: dict, day: int) -> list[tuple[float, dict]]:
    """Schedule blocks with their (jittered) start minute for the given day."""
    blocks = sorted(character["schedule"], key=lambda b: parse_hhmm(b["start"]))
    out = []
    for b in blocks:
        start = parse_hhmm(b["start"])
        if start > 0 and len(blocks) > 1:
            start += _stable_rand(character["id"], day, b["start"]).uniform(-JITTER_MINUTES, JITTER_MINUTES)
        out.append((start, b))
    return out


def current_block(character: dict, day: int, minute_of_day: float) -> tuple[float, dict]:
    starts = block_starts(character, day)
    chosen = starts[0]
    for start, block in starts:
        if start <= minute_of_day:
            chosen = (start, block)
    return chosen


def resolve_room(character: dict, block: dict, key: str) -> str:
    room = block["room"]
    if room == "@home":
        return character["home_room"]
    if room == "@work":
        return character["work_room"]
    if room == "@preferred":
        prefs = character.get("room_preferences") or {character["work_room"]: 1}
        rng = _stable_rand(character["id"], key)
        rooms, weights = zip(*sorted(prefs.items()))
        return rng.choices(rooms, weights=weights, k=1)[0]
    return room


ROOM_PHRASE = {"cafeteria": "the Cafeteria", "quarters": "the Living Quarters"}


def routine_intent(character: dict, day: int, minute_of_day: float, room_names: dict[str, str]) -> Intent:
    start, block = current_block(character, day, minute_of_day)
    key = f"routine:{day}:{block['start']}"
    room_id = resolve_room(character, block, key)
    room_name = room_names.get(room_id, room_id)
    kind = block["kind"]
    if kind == "work":
        if character["is_overseer"]:
            state, activity, reason = CharState.IDLE, "In office, awaiting owner instructions", "on duty"
        else:
            state, activity, reason = (CharState.WAITING_FOR_ASSIGNMENT,
                                       "At workstation, no assignment yet", "start of work period")
    elif kind == "break":
        state, activity, reason = CharState.TAKING_BREAK, f"On a break in {room_name}", "break time"
    elif kind == "rest":
        state, activity, reason = CharState.IDLE, "Off duty, resting", "end of day"
    elif kind == "social":
        state, activity, reason = CharState.IDLE, f"Social time in {room_name}", "social period"
    else:
        state, activity, reason = CharState.IDLE, f"Free time in {room_name}", "free time"
    priority = Priority.ROUTINE if kind in ("work", "break", "rest") else Priority.SOCIAL
    return Intent(key=key, priority=int(priority), room_id=room_id, kind=kind,
                  state_on_arrival=str(state), activity=activity, reason=reason)
