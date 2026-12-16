"""Village focus: what residents think about when nobody has given them a task.

The owner sets this in the game (Village focus panel):
  topic     - what idle pairs brainstorm about (default: earning money for the owner)
  brief     - what the owner is looking for, in their own words
  ignore    - problems residents must NOT get stuck on (payments, "we need a wrapper/app first", ...)
  auto_start- when the Overseer rates an idea 4-5 stars, start a first version without waiting
  style     - "brainstorm": short talks that end in something the village can make, or
              "experts": long talks where residents ask what the other is expert at, ask follow-up
              questions, and collect ideas for the owner (talk only, nothing gets carried out)
  talks_at_once - how many pairs may talk at the same time (1-4). Still never more than 2 people per
              talk, and AI requests still share the hard limit of 2 at once (they take turns).
  talk_length - lines per idle talk
  owner_name - what residents call the owner ("The GOD", "boss", ...)
  ask_owner - residents may send the owner questions to understand what he wants
  overseer_review - "daily": ideas wait for the evening meeting, where the Overseer goes through the whole
              day at once (his big model loads once a day); "each": he reviews every idea right away
  meeting_hour - village hour of the evening meeting
  library_trips - residents go on solo research trips to the Library

Stored in the settings table (key "focus"). Everything here only shapes prompts and
quest flow; it never grants any permission.
"""
from __future__ import annotations

PRESETS = [
    {"id": "online_ideas", "label": "Online money ideas (talk only)",
     "topic": "digital and online ways to make money for the owner. Ideas only: we discuss and collect them for "
              "the owner, we don't carry them out",
     "status": "Swapping online money ideas", "style": "experts", "talk_length": 14},
    {"id": "money", "label": "Earn money for me",
     "topic": "ways we can earn money for the owner by making things ourselves, starting now",
     "status": "Thinking up money ideas"},
    {"id": "products", "label": "Digital products to sell",
     "topic": "digital products we can write ourselves that the owner can sell: guides, templates, checklists, "
              "scripts, prompt packs, small code tools",
     "status": "Designing a product to sell"},
    {"id": "business", "label": "Help my business",
     "topic": "things we can make that win customers or save time for the owner's business (see the owner's brief)",
     "status": "Thinking up ideas for the business"},
    {"id": "content", "label": "Content & audience",
     "topic": "posts, guides, video scripts and email series the owner can publish to grow an audience",
     "status": "Planning content"},
    {"id": "custom", "label": "Custom (write your own)", "topic": "", "status": ""},
]
PRESET_IDS = {p["id"]: p for p in PRESETS}

DEFAULT_BRIEF = (
    "I want finished things I can use or sell right away: guides, templates, checklists, scripts, "
    "email and post copy, small code tools, research write-ups. Prefer ideas that are quick to make, cost "
    "nothing to start, and that I can sell to people I already know or post online. Every idea should "
    "start with a first version the village can make itself.")

DEFAULT_IGNORE = (
    "Taking payments, setting up accounts, websites, hosting, legal or tax setup, finding and contacting "
    "customers, and needing an app, \"wrapper\", API or platform before starting. Assume the owner handles "
    "all of that. Our job is to make the actual thing.")

ONLINE_BRIEF = (
    "Ideas only. Things the village can create itself (guides, courses, templates, prompt kits, AI assistant "
    "kits, software tools, services we deliver ourselves). For each idea: exactly what it is, who it's for, a "
    "price, why it's different, and the first thing we'd make. High-value offers; a few well-thought-out ideas "
    "beat many vague ones. Never ask the owner for leads, customers or data: estimate it yourselves.")
ONLINE_IGNORE = (
    "Payments, accounts, legal or tax setup, finding customers, and whether we have the software yet. Assume "
    "the owner sorts those out. No scraping and no fear-based products.")
PRESET_IDS["online_ideas"].update({"brief": ONLINE_BRIEF, "ignore": ONLINE_IGNORE})

_MONEY = PRESET_IDS["money"]
DEFAULT = {"preset": "money", "topic": _MONEY["topic"], "status": _MONEY["status"],
           "brief": DEFAULT_BRIEF, "ignore": DEFAULT_IGNORE, "auto_start": False,
           "style": "brainstorm", "talks_at_once": 1, "talk_length": 6, "owner_name": "the owner",
           "ask_owner": True, "overseer_review": "daily", "meeting_hour": 18, "library_trips": True}

LIMITS = {"topic": 300, "status": 60, "brief": 1500, "ignore": 800, "owner_name": 40}
STYLES = ("brainstorm", "experts")


def load(db) -> dict:
    f = dict(DEFAULT)
    stored = db.get_kv("settings", "focus", None)
    if isinstance(stored, dict):
        f.update({k: v for k, v in stored.items() if k in DEFAULT})
    return f


def update(db, data: dict) -> dict:
    """Validate and save. Raises ValueError with a plain message."""
    f = load(db)
    old_topic = f["topic"]
    if "preset" in data:
        pid = str(data["preset"])
        if pid not in PRESET_IDS:
            raise ValueError("Unknown focus preset.")
        f["preset"] = pid
        p = PRESET_IDS[pid]
        if pid != "custom" and "topic" not in data:
            f["topic"], f["status"] = p["topic"], p["status"]
        if pid != "custom":
            # the preset's own brief/ignore texts, unless the owner has written their own
            for k, default in (("brief", DEFAULT_BRIEF), ("ignore", DEFAULT_IGNORE)):
                preset_texts = {DEFAULT_BRIEF, ONLINE_BRIEF} if k == "brief" else {DEFAULT_IGNORE, ONLINE_IGNORE}
                given = " ".join(str(data.get(k, f[k]) or "").split())
                if given in {" ".join(t.split()) for t in preset_texts} or not given:
                    data = {**data, k: p.get(k, default)}
            f["style"] = data.get("style") or p.get("style", "brainstorm")
            if "talk_length" not in data:
                f["talk_length"] = p.get("talk_length", 6)
    for k, n in LIMITS.items():
        if k in data:
            f[k] = " ".join(str(data[k] or "").split())[:n]
    if "auto_start" in data:
        f["auto_start"] = bool(data["auto_start"])
    if "ask_owner" in data:
        f["ask_owner"] = bool(data["ask_owner"])
    if "library_trips" in data:
        f["library_trips"] = bool(data["library_trips"])
    if "overseer_review" in data:
        if data["overseer_review"] not in ("daily", "each"):
            raise ValueError("Overseer review is 'daily' (at the evening meeting) or 'each' (right away).")
        f["overseer_review"] = data["overseer_review"]
    if "style" in data:
        if data["style"] not in STYLES:
            raise ValueError("Unknown talk style.")
        f["style"] = data["style"]
    for k, lo, hi in (("talks_at_once", 1, 4), ("talk_length", 4, 20), ("meeting_hour", 8, 21)):
        if k in data:
            try:
                f[k] = max(lo, min(hi, int(data[k])))
            except (TypeError, ValueError):
                raise ValueError(f"{k.replace('_', ' ').capitalize()} must be a number.") from None
    if not f["owner_name"]:
        f["owner_name"] = "the owner"
    if len(f["topic"]) < 8:
        raise ValueError("Write what the residents should think about (at least a few words).")
    if not f["status"] or (f["topic"] != old_topic and "status" not in data and f["preset"] == "custom"):
        f["status"] = ("Thinking about: " + f["topic"])[:60]
    db.set_kv("settings", "focus", f)
    return f


def reset(db) -> dict:
    db.set_kv("settings", "focus", dict(DEFAULT))
    return dict(DEFAULT)


def owner(f: dict) -> str:
    return (f or {}).get("owner_name") or "the owner"


def text(f: dict, value: str) -> str:
    """Preset texts say "the owner"; residents use the name the owner chose."""
    name = owner(f)
    return value.replace("the owner", name).replace("The owner", name) if name != "the owner" else value
