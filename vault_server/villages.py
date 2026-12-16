"""Several villages, each with its own purpose, residents, memories, files and map.

The first village ("home") keeps the original places (data/vault.db and the Village Files folder). Every
other village lives in villages/<slug>/ with its own database and its own Village Files. One village runs at
a time; switching saves the current one and wakes the other up (residents, time and all).

Residents can travel between villages as envoys: they leave their village, carrying their memories and the
village's best ideas, and arrive in the other one (with a letter of ideas in its Inbox) the next time it's
opened. Everything here is plain code."""
from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path

from .config import PROJECT_ROOT

REGISTRY = PROJECT_ROOT / "config" / "villages.json"
VILLAGES_DIR = PROJECT_ROOT / "villages"
THEMES = {
    "village": "A country village: fields, woods and cottages.",
    "city": "A busy little city: paved streets, plazas and lamp posts.",
    "vault": "An underground vault: metal floors, glowing lines and crystal pillars.",
}
FIRST = ["Ari", "Bea", "Cal", "Dev", "Eli", "Fay", "Gus", "Hana", "Ivo", "Jade", "Kai", "Lena", "Max", "Nora",
         "Omar", "Pia", "Quinn", "Ravi", "Sara", "Tomas", "Uma", "Vic", "Wren", "Yara", "Zed"]
LAST = ["Ashby", "Bell", "Cruz", "Dale", "Ennis", "Ford", "Gale", "Hart", "Ives", "Jansen", "Kerr", "Lowe", "Marsh",
        "Noble", "Orr", "Price", "Quill", "Reed", "Stone", "Thorne", "Underhill", "Vance", "West", "York"]


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40]
    return s or "village"


def load() -> dict:
    try:
        reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        reg = {}
    reg.setdefault("current", "home")
    reg.setdefault("villages", [])
    if not any(v["slug"] == "home" for v in reg["villages"]):
        reg["villages"].insert(0, {"slug": "home", "name": "The Village", "theme": "village",
                                   "purpose": "The first village."})
    return reg


def save(reg: dict) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(json.dumps(reg, indent=2), encoding="utf-8")


def get(slug: str) -> dict | None:
    return next((v for v in load()["villages"] if v["slug"] == slug), None)


def config_for(base: dict, slug: str) -> dict:
    """The backend settings for one village: same AI and server, its own database and Village Files."""
    cfg = copy.deepcopy(base)
    if slug != "home":
        d = VILLAGES_DIR / slug
        cfg["database"]["path"] = str(d / "data" / "vault.db")
        cfg["database"]["backup_dir"] = str(d / "data" / "backups")
        cfg["files"]["root"] = str(d / "Village Files")
    v = get(slug) or {}
    cfg["village"] = {"slug": slug, "name": v.get("name", "The Village"), "theme": v.get("theme", "village"),
                      "purpose": v.get("purpose", "")}
    return cfg


def create(name: str, theme: str, purpose: str) -> dict:
    name = " ".join(str(name or "").split())[:40]
    purpose = " ".join(str(purpose or "").split())[:500]
    if len(name) < 2:
        raise ValueError("Give the new village a name.")
    if theme not in THEMES:
        raise ValueError(f"Theme must be one of: {', '.join(THEMES)}")
    if len(purpose) < 5:
        raise ValueError("Say what this village is for (its mission).")
    reg = load()
    slug = slugify(name)
    base = slug
    n = 2
    while any(v["slug"] == slug for v in reg["villages"]) or slug == "home":
        slug = f"{base}-{n}"
        n += 1
    v = {"slug": slug, "name": name, "theme": theme, "purpose": purpose, "new": True}
    reg["villages"].append(v)
    save(reg)
    (VILLAGES_DIR / slug / "data").mkdir(parents=True, exist_ok=True)
    return v


def set_current(slug: str) -> None:
    reg = load()
    if not any(v["slug"] == slug for v in reg["villages"]):
        raise KeyError(slug)
    reg["current"] = slug
    save(reg)


def mark_founded(slug: str) -> None:
    reg = load()
    for v in reg["villages"]:
        if v["slug"] == slug:
            v.pop("new", None)
    save(reg)


def found(vault, info: dict) -> None:
    """First start of a new village: new names for the residents, and its mission as the village focus."""
    rng = random.Random(info["slug"])
    used = set()
    for c in vault.repo.list():
        if c["is_overseer"] or c["role"] == "child":
            continue
        while True:
            full = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            if full not in used:
                used.add(full)
                break
        name = f"Supervisor {full}" if c["role"] == "supervisor" else full
        vault.repo.update(c["id"], {"name": name})
    from .work import focus as focus_mod
    focus_mod.update(vault.db, {"preset": "custom", "topic": info["purpose"], "status": f"Working on: {info['purpose']}"[:80]})
    vault.engine.sync_characters()
    mark_founded(info["slug"])


# ---------------------------------------------------------------- envoys: residents travelling between villages
def arrivals_file(cfg: dict) -> Path:
    """Travellers waiting to walk into a village: next to that village's database."""
    return Path(cfg["database"]["path"]).parent / "arrivals.json"


def send_envoy(vault, cid: str, to_slug: str) -> dict:
    here = vault.config.get("village", {}).get("slug", "home")
    if to_slug == here:
        raise ValueError("They're already in that village.")
    dest = get(to_slug)
    if not dest:
        raise KeyError(to_slug)
    c = vault.repo.get(cid)
    if not c or c["is_overseer"] or c["role"] in ("supervisor", "receptionist", "child"):
        raise ValueError("The Overseer, the Supervisor, the receptionist and children stay home.")
    mems = vault.db.all("SELECT title, text FROM memories WHERE character_id=? ORDER BY importance DESC, created_at "
                        "DESC LIMIT 8", (cid,))
    quests = vault.db.all("SELECT title, idea, status FROM quests WHERE status IN ('approved','done','pending',"
                          "'collected') ORDER BY created_at DESC LIMIT 8")
    traveller = {k: c[k] for k in ("name", "role", "personality", "communication_style", "backstory", "interests",
                                   "appearance", "specialty") if k in c}
    letter = {"from": vault.config.get("village", {}).get("name", "another village"), "from_slug": here,
              "traveller": traveller, "memories": [dict(m) for m in mems], "ideas": [dict(q) for q in quests]}
    base = getattr(vault, "base_config", None) or vault.config
    f = arrivals_file(config_for(base, to_slug))
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        pending = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pending = []
    pending.append(letter)
    f.write_text(json.dumps(pending, indent=2), encoding="utf-8")
    vault.work.end_owner_chat(cid)
    vault.repo.delete(cid)
    vault.engine.sync_characters()
    vault.bus.publish("god", f"{c['name']} set off for {dest['name']}, carrying {len(quests)} of our ideas.",
                      importance=4)
    return {"sent": c["name"], "to": dest["name"]}


def receive_envoys(vault) -> list[str]:
    """Called when a village starts: travellers who were sent here walk in, and their letter goes in the Inbox."""
    f = arrivals_file(vault.config)
    try:
        pending = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    arrived = []
    for letter in pending:
        t = letter["traveller"]
        try:
            role = t["role"] if t["role"] in vault.repo.role_names() else "researcher"
            new = vault.repo.create({**{k: v for k, v in t.items() if k != "role"}, "role": role,
                                     "backstory": (t.get("backstory", "") + f" Came here as an envoy from "
                                                   f"{letter['from']}.").strip()})
        except Exception:  # noqa: BLE001
            continue
        for m in letter.get("memories", []):
            vault.work.memory.add("conversation", m["title"], m["text"], character_id=new["id"], importance=2)
        lines = [f"# Ideas from {letter['from']}", "", f"Brought by {t['name']}, an envoy from {letter['from']}.", ""]
        for q in letter.get("ideas", []):
            lines += [f"## {q['title']} ({q['status']})", q["idea"], ""]
        inbox = Path(vault.config["files"]["root"]) / "Inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / f"Ideas from {letter['from']}.md".replace("/", "-")).write_text("\n".join(lines), encoding="utf-8")
        vault.bus.publish("god", f"{t['name']} arrived from {letter['from']} with {len(letter.get('ideas', []))} "
                          "ideas (the letter is in the Inbox).", importance=4)
        arrived.append(t["name"])
    f.unlink(missing_ok=True)
    vault.engine.sync_characters()
    return arrived
