"""Creatures and gems found on Library research trips, and the librarian's "should this file go?" cards.

When a villager comes back from the Library with an idea, sometimes something comes back with them:
  - a creature: a little being that embodies the idea (its element follows the idea's subject), or
  - a gem of insight: the idea crystallised, something they want to keep working on.
The owner keeps or releases it. A kept creature follows its finder around the village, cheers everyone up
and earns a little Favor; a kept gem marks the idea as one The GOD wants explored (the Overseer hears it).
Plain code: names and looks are generated, not asked of the AI."""
from __future__ import annotations

import uuid

FIND_CHANCE = 0.4
ELEMENTS = [  # element, words that point to it, colours (body, belly), name parts
    ("lore", ("guide", "book", "course", "learn", "research", "write", "ebook", "teach"), ("6a7fd8", "c7d0ff"),
     ["Pagelet", "Inkling", "Scrollet", "Tomeling"]),
    ("gold", ("sell", "shop", "price", "money", "sales", "offer", "store", "income", "freelanc"), ("e0b23a", "fff0b0"),
     ["Coinling", "Glintlet", "Nuggy", "Pennywisp"]),
    ("craft", ("build", "template", "tool", "automation", "app", "code", "script", "kit"), ("d0743a", "ffd0a8"),
     ["Gearlet", "Tinkerling", "Boltbug", "Cogsprite"]),
    ("spirit", ("community", "social", "content", "audience", "newsletter", "video", "post"), ("c06ac8", "f5c8ff"),
     ["Echolet", "Chirpling", "Buzzlet", "Murmur"]),
    ("insight", ("audit", "review", "analysis", "seo", "check", "data", "report"), ("3aa8a0", "b8f0ea"),
     ["Lenslet", "Peekling", "Glimmeye", "Owlet"]),
    ("spark", (), ("e8605a", "ffd0c8"), ["Sparkling", "Emberlet", "Flicker", "Zappet"]),
]
RARITY = [("common", 70), ("rare", 25), ("legendary", 5)]
GEM_FOR = {"lore": "sapphire", "gold": "topaz", "craft": "garnet", "spirit": "amethyst", "insight": "emerald",
           "spark": "ruby"}


def element_for(text: str) -> tuple:
    t = (text or "").lower()
    for e in ELEMENTS:
        if any(w in t for w in e[1]):
            return e
    return ELEMENTS[-1]


class Creatures:
    # ---- finds on research trips
    def on_trip_find(self, finder: dict, quest: dict) -> None:
        if self.rng.random() > FIND_CHANCE:
            return
        self.maybe_new_event(force_kind="find", data_hint={"finder": finder["id"], "quest": quest})

    def _card_find(self, hint: dict | None = None):
        if not hint:
            return None
        finder = self.v.engine.characters.get(hint.get("finder", ""))
        q = hint.get("quest") or {}
        if not finder or not q:
            return None
        elem, _, colors, names = element_for(f"{q.get('title', '')} {q.get('idea', '')}")
        n = finder["name"].split()[0]
        if self.rng.random() < 0.6:
            rarity = self.rng.choices([r for r, _ in RARITY], weights=[w for _, w in RARITY])[0]
            name = self.rng.choice(names)
            text = (f"{n} came back from the Library with a little {rarity} {elem} creature, a {name}, that seems to "
                    f"have grown out of the idea \"{q.get('title', '')}\". It follows {n} everywhere.")
            data = {"type": "creature", "finder": finder["id"], "quest_id": q.get("id"), "idea": q.get("title", ""),
                    "species": name, "element": elem, "rarity": rarity, "color": colors[0], "belly": colors[1]}
            opts = [{"id": "keep", "label": f"Keep the {name}", "detail": "It follows its finder, cheers the village "
                                                                          "up and earns a little Favor."},
                    {"id": "release", "label": "Release it", "detail": "It goes back into the Library.",
                     "default": True}]
            return (f"{n} found a creature!", text, opts, data)
        gem = GEM_FOR[elem]
        text = (f"In the stacks, {n} found a {gem} of insight: the idea \"{q.get('title', '')}\" crystallised. {n} "
                "would love to keep working on it.")
        data = {"type": "gem", "finder": finder["id"], "quest_id": q.get("id"), "idea": q.get("title", ""),
                "gem": gem, "element": elem}
        opts = [{"id": "keep", "label": f"Keep the {gem}", "detail": "The village treats this idea as one you want "
                                                                     "explored (the Overseer hears about it)."},
                {"id": "release", "label": "Let it go", "detail": "Just a passing idea.", "default": True}]
        return (f"{n} found a {gem} of insight", text, opts, data)

    def _do_find(self, choice, data):
        finder = self.v.engine.characters.get(data.get("finder", ""))
        n = finder["name"].split()[0] if finder else "The finder"
        if choice != "keep":
            return f"{n} let it go."
        econ = getattr(self.v, "economy", None)
        if econ and finder:
            econ.pay(finder["id"], 10, "found something The GOD kept")
        st = self.state()
        if data["type"] == "creature":
            c = {"id": "cr" + uuid.uuid4().hex[:6], **{k: data[k] for k in ("species", "element", "rarity", "color",
                                                                          "belly", "idea", "finder")},
                 "name": data["species"], "born_vm": self.now_vm()}
            st.setdefault("creatures", []).append(c)
            self.save(st)
            self.add(mood=4)
            return f"{n} keeps the {data['species']}. It already has a favourite spot on {n}'s shoulder."
        st.setdefault("insight_gems", []).append({"gem": data["gem"], "idea": data["idea"], "finder": data["finder"],
                                                 "quest_id": data.get("quest_id"), "vm": self.now_vm()})
        st.setdefault("gems", {})
        st["gems"][data["gem"]] = st["gems"].get(data["gem"], 0) + 1
        self.save(st)
        self.v.work.memory.add("owner_feedback", f"The GOD kept the {data['gem']} of insight",
                               f"The GOD wants the idea \"{data['idea']}\" explored further.", importance=4)
        return f"The {data['gem']} sits in the Library now. The village will keep working on \"{data['idea']}\"."

    def creatures(self) -> list[dict]:
        return self.state().get("creatures", [])

    def creature_income(self) -> None:
        """Each kept creature earns a little Favor once a village day (rarer ones more)."""
        st = self.state()
        day = int(self.now_vm() // 1440)
        if st.get("creature_day") == day or not st.get("creatures"):
            return
        st["creature_day"] = day
        self.save(st)
        self.add(favor=sum({"common": 1, "rare": 2, "legendary": 4}.get(c["rarity"], 1) for c in st["creatures"]))

    # ---- the librarian asks before moving a file out
    def propose_retire(self, rec: dict, doc: dict, reason: str) -> None:
        self.maybe_new_event(force_kind="retire", data_hint={"rec": rec["id"], "doc": dict(doc), "reason": reason})

    def _card_retire(self, hint: dict | None = None):
        if not hint:
            return None
        rec = self.v.engine.characters.get(hint["rec"], {"name": "The receptionist"})
        d = hint["doc"]
        n = rec["name"].split()[0]
        return (f"{n} thinks a Library file isn't useful",
                f"{n} re-read \"{d['path']}\" and doesn't think it helps with what you want: {hint['reason']} "
                "Should it be moved out of the Library? (It goes to Archive/Removed from Library: nothing is deleted, "
                "and you can move it back any time.)",
                [{"id": "keep", "label": "Keep it in the Library", "default": True},
                 {"id": "retire", "label": "Move it to the Archive"}],
                {"doc_id": d["id"], "path": d["path"], "rec": hint["rec"]})

    def _do_retire(self, choice, data):
        if choice != "retire":
            return f"\"{data['path']}\" stays in the Library."
        lib = getattr(self.v, "library", None)
        if not lib:
            return "The Library isn't available."
        try:
            new = lib.retire(data["doc_id"])
        except (ValueError, OSError) as e:
            return f"Couldn't move it: {e}"
        self.bus.broadcast({"kind": "files_changed"})
        return f"Moved \"{data['path']}\" to {new}."


def install(cls) -> None:
    for name, fn in list(vars(Creatures).items()):
        if callable(fn) and not name.startswith("__"):
            setattr(cls, name, fn)
