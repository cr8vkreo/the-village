"""Vault time. Counted in vault minutes since the Vault was founded (Day 1, 00:00)."""
from __future__ import annotations

MINUTES_PER_DAY = 24 * 60


class VaultClock:
    def __init__(self, minutes: float = 7 * 60.0):  # a new Vault starts on Day 1 at 07:00
        self.minutes = float(minutes)

    def advance(self, real_seconds: float, minutes_per_real_second: float) -> None:
        self.minutes += real_seconds * minutes_per_real_second

    @property
    def day(self) -> int:
        return int(self.minutes // MINUTES_PER_DAY) + 1

    @property
    def minute_of_day(self) -> float:
        return self.minutes % MINUTES_PER_DAY

    def label(self) -> str:
        m = int(self.minute_of_day)
        return f"Day {self.day}, {m // 60:02d}:{m % 60:02d}"

    def to_dict(self) -> dict:
        return {"minutes": round(self.minutes, 2), "day": self.day, "minute_of_day": round(self.minute_of_day, 2),
                "label": self.label()}
