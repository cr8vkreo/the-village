"""The Claude desk: a two-way folder between the village and Claude (used by hand, from time to time).

Village Files/Claude Desk/
  For Claude/   - a digest the village writes (button in the Command Center, and every Sunday night):
                  the mission, who's who, the ideas and how they were rated, what the talks concluded, the
                  night reports, the owner's answers, tool use and anything that went wrong. Give this file to
                  Claude and ask how to make the villagers better.
  From Claude/  - put the guides, checklists or instructions Claude writes back in here. The receptionist
                  files them into Library/Guides from Claude, and every villager remembers the new guide, so
                  it shapes their talks and work from then on.
Nothing leaves the PC by itself: the owner carries the file."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .db import utcnow

DESK = "Claude Desk"
OUT = "For Claude"
IN = "From Claude"


class ClaudeDesk:
    def __init__(self, vault):
        self.v = vault
        self.db = vault.db

    @property
    def root(self) -> Path:
        r = Path(self.v.library.root) / DESK
        (r / OUT).mkdir(parents=True, exist_ok=True)
        (r / IN).mkdir(parents=True, exist_ok=True)
        readme = r / "READ ME.txt"
        if not readme.exists():
            readme.write_text(__doc__ or "", encoding="utf-8")
        return r

    def export(self, days: int = 3) -> str:
        v = self.v
        focus = v.work.focus()
        lines = [f"# Village digest for Claude: {v.village.get('name', 'The Village')}",
                 f"Written {datetime.now().strftime('%Y-%m-%d %H:%M')} (village time {v.engine.clock.label()}).", "",
                 "Please read this and suggest concrete improvements: guides or checklists the villagers should "
                 "follow, better ideas to explore, and what to stop doing. Write your answer as one or more markdown "
                 "files the owner can drop into the 'From Claude' folder.", "",
                 "## Mission", f"{focus.get('topic', '')}", "", f"What the owner wants: {focus.get('brief', '')}", "",
                 "## Villagers"]
        npcs = v.roster.npcs() if getattr(v, "roster", None) else set()
        coins = v.economy.wallets() if getattr(v, "economy", None) else {}
        for c in v.repo.list():
            money = f" | {coins[c['id']]} coins" if c["id"] in coins else ""
            npc = ", NPC" if c["id"] in npcs else ""
            lines.append(f"- {c['name']} ({c['role']}{npc}): {c.get('specialty', '')}{money}")
        since = datetime.now(timezone.utc).timestamp() - days * 86400
        cutoff = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%d")
        lines += ["", f"## Ideas (last {days} days)"]
        for q in self.db.all("SELECT title, idea, status, overseer_score, overseer_notes, owner_note FROM quests "
                             "WHERE created_at >= ? ORDER BY created_at DESC LIMIT 40", (cutoff,)):
            lines.append(f"- **{q['title']}** [{q['status']}, {q['overseer_score'] or '-'} stars] {q['idea'][:300]}"
                         + (f" | Overseer: {q['overseer_notes'][:200]}" if q["overseer_notes"] else "")
                         + (f" | Owner: {q['owner_note'][:200]}" if q["owner_note"] else ""))
        lines += ["", "## What the talks concluded"]
        for r in self.db.all("SELECT topic, outcome, end_reason FROM conversations WHERE started_at >= ? AND outcome "
                             "IS NOT NULL ORDER BY started_at DESC LIMIT 25", (cutoff,)):
            try:
                o = json.loads(r["outcome"])
            except ValueError:
                o = {}
            lines.append(f"- {r['topic'][:80]}: {str(o.get('summary', ''))[:300]} ({r['end_reason']})")
        lines += ["", "## The owner's answers to their questions"]
        lines += [f"- Q: {r['question']} A: {r['answer']}" for r in self.db.all(
            "SELECT question, answer FROM owner_questions WHERE status='answered' ORDER BY answered_at DESC LIMIT 15")]
        lines += ["", "## Night reports"]
        nr = Path(v.library.root) / "Finished Work" / "Night Reports"
        for p in sorted(nr.glob("*.md"))[-days:] if nr.exists() else []:
            lines.append(p.read_text(encoding="utf-8", errors="replace")[:1500])
        lines += ["", "## Problems"]
        for r in self.db.all("SELECT topic, end_reason FROM conversations WHERE status='failed' AND started_at >= ? "
                             "ORDER BY started_at DESC LIMIT 10", (cutoff,)):
            lines.append(f"- Talk failed: {r['topic'][:60]}: {r['end_reason']}")
        for e in (v.tools.log(80) if getattr(v, "tools", None) else []):
            if e["result"].startswith(("refused", "failed")):
                lines.append(f"- Tool {e['tool']} by {e['who']}: {e['result']}")
        name = f"{datetime.now().strftime('%Y-%m-%d')} {v.village.get('name', 'Village')} digest.md"
        p = self.root / OUT / name.replace("/", "-")
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.v.bus.publish("files", f"Wrote a digest for Claude: {DESK}/{OUT}/{p.name}", importance=3)
        return v.library.rel(p)

    def take_in_guides(self) -> list[str]:
        """New files in 'From Claude': file them in the Library and let every villager know."""
        lib = self.v.library
        dest = Path(lib.root) / "Library" / "Guides from Claude"
        taken = []
        for f in sorted((self.root / IN).iterdir()):
            if not f.is_file() or f.name.startswith(".") or f.suffix.lower() not in (".md", ".txt"):
                continue
            dest.mkdir(parents=True, exist_ok=True)
            target = dest / f.name
            n = 2
            while target.exists():
                target = dest / f"{f.stem} ({n}){f.suffix}"
                n += 1
            shutil.move(str(f), target)
            text = target.read_text(encoding="utf-8", errors="replace")
            self.v.work.memory.add("owner_feedback", f"New guide from Claude: {target.stem}",
                                   f"A guide everyone should follow (Library/Guides from Claude/{target.name}): "
                                   f"{text[:1200]}", importance=5)
            self.v.bus.publish("files", f"New guide from Claude filed in the Library: {target.name}. Every villager "
                               "has read it.", importance=4)
            taken.append(lib.rel(target))
        if taken:
            self.db.set_kv("world_state", "claude_guides_at", utcnow())
        return taken
