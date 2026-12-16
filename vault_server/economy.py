"""The village economy. Every villager has a wallet of coins (◎).

Earning (good ideas pay):
  an idea reaches the meeting      +5  (to everyone who came up with it)
  the Overseer's rating            +4 per star
  The GOD approves it              +40 (split between its authors)
  the work gets finished           +80 (split)
  standout in the night review     +15
  a kept creature or gem           +10 to its finder
  Bless                            +25 (a bonus from The GOD)
Paying (every night):
  rent 5 (home), food 3; Rebuke is a fine of 25.
Brain time:
  thinking with a bigger model than their own costs coins per answer (the model router checks the wallet).
A share of every earning (10%) goes to the village treasury, which pays for new buildings and festivals.

Villagers who are broke and unproductive end up at the bottom of the ranking and become NPCs (see roster.py).
Plain bookkeeping, no AI."""
from __future__ import annotations

import json

TAX = 0.10
RENT, FOOD = 5, 3
START_COINS = 50
REWARDS = {"idea": 5, "per_star": 4, "approved": 40, "done": 80, "standout": 15, "find": 10, "bless": 25}
FINE = 25
BRAIN_COST = {"bigger": 4, "biggest": 10}


class Economy:
    def __init__(self, vault):
        self.v = vault
        self.db = vault.db
        self.bus = vault.bus

    # ---- state
    def state(self) -> dict:
        st = self.db.get_kv("world_state", "economy", None)
        if not isinstance(st, dict):
            st = {"wallets": {}, "treasury": 100, "earned_today": {}, "history": []}
        return st

    def save(self, st: dict) -> None:
        self.db.set_kv("world_state", "economy", st)
        self.bus.broadcast({"kind": "economy_changed"})

    def coins(self, cid: str) -> int:
        return int(self.state()["wallets"].get(cid, START_COINS))

    def wallets(self) -> dict:
        st = self.state()
        out = {}
        for c in self.v.engine.characters.values():
            if not c.get("is_overseer"):
                out[c["id"]] = int(st["wallets"].get(c["id"], START_COINS))
        return out

    def _log(self, st: dict, text: str) -> None:
        st["history"] = ([{"vm": round(self.v.engine.clock.minutes), "text": text}] + st.get("history", []))[:60]

    # ---- money moves
    def pay(self, cid: str, amount: int, why: str, quiet: bool = False) -> int:
        """Pay a villager (positive) or charge them (negative). Earnings are taxed for the treasury."""
        st = self.state()
        bal = int(st["wallets"].get(cid, START_COINS))
        if amount > 0:
            tax = max(1, round(amount * TAX)) if amount >= 5 else 0
            st["treasury"] = st.get("treasury", 0) + tax
            amount -= tax
            st["earned_today"][cid] = st["earned_today"].get(cid, 0) + amount
        st["wallets"][cid] = bal + amount
        c = self.v.engine.characters.get(cid, {})
        self._log(st, f"{c.get('name', cid).split()[0]} {'+' if amount >= 0 else ''}{amount} ◎ ({why})")
        self.save(st)
        if not quiet and abs(amount) >= 10:
            self.bus.publish("economy", f"{c.get('name', cid)} {'earned' if amount > 0 else 'paid'} {abs(amount)} ◎: "
                             f"{why}.", actor_id=cid, importance=2)
        return st["wallets"][cid]

    def split(self, ids: list[str], amount: int, why: str) -> None:
        ids = [i for i in ids if i in self.v.engine.characters]
        for cid in ids:
            self.pay(cid, max(1, amount // max(1, len(ids))), why)

    def treasury_spend(self, amount: int, why: str) -> bool:
        st = self.state()
        if st.get("treasury", 0) < amount:
            return False
        st["treasury"] -= amount
        self._log(st, f"Treasury -{amount} ◎ ({why})")
        self.save(st)
        return True

    # ---- hooks from the rest of the village
    def on_idea(self, quest: dict) -> None:
        self.split(json.loads(quest["proposed_by"]) if isinstance(quest.get("proposed_by"), str)
                   else list(quest.get("proposed_by") or []), REWARDS["idea"], f"idea \"{quest['title'][:40]}\"")

    def on_rating(self, quest: dict, stars: int) -> None:
        if stars:
            self.split(self._authors(quest), REWARDS["per_star"] * int(stars),
                       f"the Overseer gave \"{quest['title'][:40]}\" {stars} stars")

    def on_approved(self, quest: dict) -> None:
        self.split(self._authors(quest), REWARDS["approved"], f"The GOD approved \"{quest['title'][:40]}\"")

    def on_done(self, quest: dict) -> None:
        self.split(self._authors(quest), REWARDS["done"], f"\"{quest['title'][:40]}\" was finished")

    def _authors(self, quest: dict) -> list[str]:
        p = quest.get("proposed_by") or []
        return json.loads(p) if isinstance(p, str) else list(p)

    def reward_standouts(self, names: list[str]) -> None:
        for c in self.v.engine.characters.values():
            first = c["name"].split()[-1] if c["name"].startswith(("Supervisor", "Overseer")) else c["name"].split()[0]
            if not c.get("is_overseer") and any(first.lower() in str(n).lower() for n in names):
                self.pay(c["id"], REWARDS["standout"], "a standout in the night review")

    # ---- brain time (the model router asks before using a bigger model)
    def can_afford(self, cid: str, tier: str) -> bool:
        return self.coins(cid) >= BRAIN_COST.get(tier, 0)

    def charge_brain(self, cid: str, tier: str) -> None:
        cost = BRAIN_COST.get(tier, 0)
        if cost:
            self.pay(cid, -cost, f"brain time ({tier} model)", quiet=True)

    # ---- every night
    def nightly(self) -> dict:
        st = self.state()
        paid = 0
        for cid, c in self.v.engine.characters.items():
            if c.get("is_overseer") or c.get("role") == "child":
                continue
            bal = int(st["wallets"].get(cid, START_COINS))
            st["wallets"][cid] = bal - RENT - FOOD
            paid += RENT + FOOD
        st["treasury"] = st.get("treasury", 0) + paid // 2          # half the rent keeps the village up
        day_best = max(st["earned_today"].items(), key=lambda kv: kv[1], default=(None, 0))
        st["last_day"] = {"best": day_best[0], "best_amount": day_best[1], "earned": dict(st["earned_today"])}
        st["earned_today"] = {}
        self._log(st, f"Nightly books: rent and food {paid} ◎")
        self.save(st)
        if day_best[0]:
            c = self.v.engine.characters.get(day_best[0], {})
            self.bus.publish("economy", f"Nightly books done. Top earner today: {c.get('name', '?')} "
                             f"({day_best[1]} ◎).", importance=2)
        return st["last_day"]

    def summary(self) -> dict:
        st = self.state()
        w = self.wallets()
        names = {c["id"]: c["name"] for c in self.v.engine.characters.values()}
        return {"treasury": st.get("treasury", 0), "total": sum(w.values()),
                "wallets": sorted(({"id": k, "name": names.get(k, k), "coins": v} for k, v in w.items()),
                                  key=lambda x: -x["coins"]),
                "last_day": st.get("last_day", {}), "history": st.get("history", [])[:20]}
