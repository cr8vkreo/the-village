"""Village family life, added to the God game: friendship hearts, gifts, weddings, homes, children who play
together and bring ideas to their parents, foraging and the Old Mine (stone and gems).

Everything here is plain code except two small AI moments: a child telling a parent an idea (with the
smallest model, lowest priority) and the parent's one-line answer."""
from __future__ import annotations

import json

from ..db import utcnow

GIFT_CHANCE = 0.15            # after cooking, picking berries, fishing or foraging: give some to a friend
GIFT_BOOST = 0.04             # familiarity per gift (10 hearts = familiarity 1.0)
WEDDING_FAMILIARITY = 0.45    # 4.5 hearts: close enough to ask The GOD for a wedding
KID_IDEA_GAP_VM = 1440        # each child shares at most one idea a village day
GEMS = ["amethyst", "quartz", "topaz", "emerald", "ruby", "jade", "opal"]
GIFT_ITEMS = {"cook": "a bowl of stew", "pick_berries": "a basket of berries", "fish": "a fresh fish",
              "forage": "wild mushrooms", "harvest": "fresh vegetables", "flowers": "a bunch of flowers"}


def _first(c: dict) -> str:
    parts = (c.get("name") or "?").split()
    return parts[1] if len(parts) > 1 and parts[0] in ("Supervisor", "Overseer") else parts[0]


class FamilyLife:
    # ---- friendship
    def _pair(self, a: str, b: str) -> tuple[str, str]:
        return tuple(sorted((a, b)))

    def familiarity(self, a: str, b: str) -> float:
        x, y = self._pair(a, b)
        r = self.db.one("SELECT familiarity FROM relationships WHERE a_id=? AND b_id=?", (x, y))
        return float(r["familiarity"]) if r else 0.0

    def befriend(self, a: str, b: str, amount: float) -> float:
        x, y = self._pair(a, b)
        self.db.execute("INSERT INTO relationships(a_id, b_id, familiarity) VALUES (?,?,?) ON CONFLICT(a_id, b_id) "
                        "DO UPDATE SET familiarity=MIN(1.0, familiarity+?)", (x, y, min(1.0, amount), amount))
        return self.familiarity(a, b)

    def best_friend(self, cid: str) -> str | None:
        r = self.db.one("SELECT a_id, b_id FROM relationships WHERE (a_id=? OR b_id=?) ORDER BY familiarity DESC "
                        "LIMIT 1", (cid, cid))
        if not r:
            return None
        other = r["b_id"] if r["a_id"] == cid else r["a_id"]
        c = self.v.engine.characters.get(other)
        return other if c and not c.get("is_overseer") else None

    def relationships(self) -> list[dict]:
        chars = self.v.engine.characters
        married = {self._pair(*m) for m in self.state().get("marriages", [])}
        out = []
        for r in self.db.all("SELECT a_id, b_id, familiarity FROM relationships WHERE familiarity > 0.05 "
                             "ORDER BY familiarity DESC LIMIT 60"):
            if r["a_id"] in chars and r["b_id"] in chars:
                out.append({"a": r["a_id"], "b": r["b_id"], "a_name": chars[r["a_id"]]["name"],
                            "b_name": chars[r["b_id"]]["name"], "hearts": round(float(r["familiarity"]) * 10, 1),
                            "married": (r["a_id"], r["b_id"]) in married})
        return out

    def on_gift_chance(self, char: dict, act: str) -> None:
        if act not in GIFT_ITEMS or self.rng.random() > GIFT_CHANCE:
            return
        friend = self.best_friend(char["id"]) or next(
            (c["id"] for c in self.rng.sample(self.adults(), len(self.adults())) if c["id"] != char["id"]), None)
        if not friend:
            return
        hearts = self.befriend(char["id"], friend, GIFT_BOOST) * 10
        f = self.v.engine.characters[friend]
        self.bus.publish("village", f"{_first(char)} gave {_first(f)} {GIFT_ITEMS[act]} "
                         f"({hearts:.1f} hearts).", actor_id=char["id"], importance=1)

    # ---- marriage and homes
    def spouse(self, cid: str) -> str | None:
        for a, b in self.state().get("marriages", []):
            if cid in (a, b):
                return b if a == cid else a
        return None

    def _card_wedding(self):
        st = self.state()
        taken = {p for m in st.get("marriages", []) for p in m}
        chars = self.v.engine.characters
        for r in self.db.all("SELECT a_id, b_id, familiarity FROM relationships WHERE familiarity >= ? "
                             "ORDER BY familiarity DESC LIMIT 20", (WEDDING_FAMILIARITY,)):
            a, b = chars.get(r["a_id"]), chars.get(r["b_id"])
            if not a or not b or a["id"] in taken or b["id"] in taken:
                continue
            if a.get("is_overseer") or b.get("is_overseer") or "child" in (a.get("role"), b.get("role")):
                continue
            if any(fam for cid, fam in st.get("families", {}).items() if cid in (a["id"], b["id"]) and
                   not fam.get("grown")):
                continue
            n1, n2 = _first(a), _first(b)
            return (f"{n1} and {n2} want to marry",
                    f"{a['name']} and {b['name']} have grown very close ({r['familiarity'] * 10:.1f} hearts) and ask "
                    "for your blessing to marry. Married couples build a home together, and only married couples "
                    "can start a family.",
                    [{"id": "bless", "label": "Bless the wedding", "detail": "A wedding feast; they build a home.",
                      "cost": {"favor": 5, "food": 3}},
                     {"id": "wait", "label": "Not yet", "default": True}],
                    {"a": a["id"], "b": b["id"]})
        return None

    def _do_wedding(self, choice, data):
        chars = self.v.engine.characters
        a, b = chars.get(data.get("a", "")), chars.get(data.get("b", ""))
        if choice != "bless" or not a or not b:
            return "The couple will wait."
        if self.spouse(a["id"]) or self.spouse(b["id"]):
            return "One of them is already married."
        st = self.state()
        st.setdefault("marriages", []).append([a["id"], b["id"]])
        st["festival_until"] = max(st.get("festival_until", 0), self.now_vm() + 60)   # the wedding feast
        self.save(st)
        self.add(mood=12)
        for p, o in ((a, b), (b, a)):
            self.v.work.memory.add("conversation", f"Married {o['name']}",
                                   f"With The GOD's blessing I married {o['name']}.", character_id=p["id"],
                                   importance=4)
        self.plan_building(f"{_first(a)} & {_first(b)}'s Home", f"Home of {a['name']} and {b['name']}",
                           quest_id=f"home:{a['id']}:{b['id']}")
        return f"{a['name']} and {b['name']} are married! A wedding feast in the square, and they'll build a home."

    def on_building_done(self, b: dict) -> None:
        """A family home is finished: the couple (and their children) move in."""
        q = str(b.get("quest_id") or "")
        if not q.startswith("home:"):
            return
        _, a, c = q.split(":", 2)
        family = {a, c} | {cid for cid, f in self.state().get("families", {}).items() if set(f["parents"]) & {a, c}}
        for cid in family:
            self.db.execute("UPDATE characters SET home_room=?, updated_at=? WHERE id=?",
                            ("bld_" + b["id"], utcnow(), cid))
        self.v.engine.sync_characters()

    # ---- children
    def children_of(self, cid: str) -> list[str]:
        return [k for k, f in self.state().get("families", {}).items() if cid in f["parents"] and not f.get("grown")]

    def kid_play_partner(self, kid_id: str) -> dict | None:
        """Another child already playing: join their game (children play together)."""
        life = self.v.engine.life
        for cid, cur in life.current.items():
            if cid == kid_id:
                continue
            c = self.v.engine.characters.get(cid)
            if c and c.get("role") == "child" and cur.get("activity") in ("play_tag", "hide_seek", "sandcastle",
                                                                            "butterflies", "climb_tree"):
                return {"activity": cur["activity"], "target": cur.get("target"), "room": cur.get("room"),
                        "with": c}
        return None

    def maybe_kid_ideas(self) -> None:
        hour = (self.now_vm() % 1440) / 60
        if not 9 <= hour < 19:
            return
        st = self.state()
        for kid, fam in st.get("families", {}).items():
            if fam.get("grown") or kid not in self.v.engine.characters:
                continue
            if self.now_vm() - fam.get("last_idea_vm", -KID_IDEA_GAP_VM) < KID_IDEA_GAP_VM:
                continue
            if self.rng.random() > 0.02:          # sometime during the day, not all at once
                continue
            fam["last_idea_vm"] = self.now_vm()
            self.save(st)
            parent = next((p for p in fam["parents"] if p in self.v.engine.characters), None)
            if parent:
                self.v.work._spawn(f"kid:{kid}", self.v.work.kid_idea(self.v.engine.characters[kid],
                                                                      self.v.engine.characters[parent]))
            return

    # ---- foraging and the Old Mine
    def on_find(self, char: dict, act: str) -> None:
        st = self.state()
        if act == "forage":
            self.spend_food(-2)           # negative spend = add 2 food
            if self.rng.random() < 0.08:
                self._gem(char, st, "in the woods")
        elif act == "mine":
            st["stone"] = st.get("stone", 0) + 2
            self.save(st)
            if self.rng.random() < 0.3:
                self._gem(char, self.state(), "in the Old Mine")

    def _gem(self, char: dict, st: dict, where: str) -> None:
        gem = self.rng.choice(GEMS)
        st.setdefault("gems", {})
        st["gems"][gem] = st["gems"].get(gem, 0) + 1
        self.save(st)
        self.add(favor=2)
        self.bus.publish("god", f"{_first(char)} found a {gem} {where}!", actor_id=char["id"], importance=3)


def install(cls) -> None:
    for name, fn in list(vars(FamilyLife).items()):
        if callable(fn) and not name.startswith("__"):
            setattr(cls, name, fn)
