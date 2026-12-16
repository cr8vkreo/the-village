"""Time of day, seasons and weather.

Time: by default the village keeps the owner's real clock (morning in the village is morning at home). The
owner can switch to "fast" time (a village day in 24 real minutes) for watching things happen.

Weather: decided once per village hour from the season and the last hour's weather (so it changes gradually:
a clear morning clouds over, rains for a few hours, clears again). Pure code, no AI.
"""
from __future__ import annotations

import datetime as dt
import random

MINUTES_PER_DAY = 1440
SEASONS = ["spring", "summer", "autumn", "winter"]
KINDS = ["clear", "cloudy", "rain", "storm", "snow", "fog"]
# chance of the next hour's weather, given this hour's, per season
_TRANSITIONS = {
    "spring": {"clear": {"clear": 70, "cloudy": 22, "fog": 3, "rain": 5},
               "cloudy": {"clear": 30, "cloudy": 40, "rain": 27, "fog": 3},
               "rain": {"rain": 55, "cloudy": 35, "storm": 7, "clear": 3},
               "storm": {"storm": 40, "rain": 60}, "fog": {"fog": 40, "cloudy": 30, "clear": 30},
               "snow": {"cloudy": 100}},
    "summer": {"clear": {"clear": 82, "cloudy": 15, "storm": 3},
               "cloudy": {"clear": 45, "cloudy": 35, "rain": 15, "storm": 5},
               "rain": {"rain": 40, "cloudy": 45, "clear": 10, "storm": 5},
               "storm": {"storm": 35, "rain": 50, "cloudy": 15}, "fog": {"clear": 100}, "snow": {"clear": 100}},
    "autumn": {"clear": {"clear": 58, "cloudy": 30, "fog": 7, "rain": 5},
               "cloudy": {"clear": 22, "cloudy": 43, "rain": 30, "fog": 5},
               "rain": {"rain": 58, "cloudy": 30, "storm": 10, "clear": 2},
               "storm": {"storm": 40, "rain": 60}, "fog": {"fog": 50, "cloudy": 35, "clear": 15},
               "snow": {"cloudy": 100}},
    "winter": {"clear": {"clear": 60, "cloudy": 30, "fog": 5, "snow": 5},
               "cloudy": {"clear": 25, "cloudy": 40, "snow": 30, "rain": 5},
               "snow": {"snow": 60, "cloudy": 37, "clear": 3},
               "rain": {"rain": 40, "cloudy": 50, "snow": 10}, "storm": {"rain": 60, "snow": 40},
               "fog": {"fog": 45, "cloudy": 35, "clear": 20}},
}
LABELS = {"clear": "Clear", "cloudy": "Cloudy", "rain": "Rain", "storm": "Thunderstorm", "snow": "Snow",
          "fog": "Fog"}
WET = {"rain", "storm"}
ROUGH = {"storm", "snow"}


def season_of(month: int) -> str:
    return SEASONS[((month - 3) % 12) // 3]          # Mar-May spring, Jun-Aug summer, Sep-Nov autumn, Dec-Feb winter


def local_minute_of_day(now: dt.datetime | None = None) -> float:
    now = now or dt.datetime.now()
    return now.hour * 60 + now.minute + now.second / 60


def real_clock_target(clock_minutes: float, now: dt.datetime | None = None) -> float:
    """Where a real-time village clock should be: same day count, today's real time of day. Never goes back:
    if the real time is earlier than the village time (just switched, or past midnight) it's the next day."""
    day = int(clock_minutes // MINUTES_PER_DAY)
    target = day * MINUTES_PER_DAY + local_minute_of_day(now)
    if target < clock_minutes - 0.5:
        target += MINUTES_PER_DAY
    return target


def daylight(minute_of_day: float) -> float:
    """0 = night, 1 = full day; dawn 5:30-7:30, dusk 18:00-20:30."""
    h = minute_of_day / 60
    if h < 5.5 or h >= 20.5:
        return 0.0
    if h < 7.5:
        return (h - 5.5) / 2
    if h < 18:
        return 1.0
    return max(0.0, 1 - (h - 18) / 2.5)


class Sky:
    def __init__(self, db, rng: random.Random | None = None):
        self.db = db
        self.rng = rng or random.Random()

    # ---- time
    def time_mode(self) -> str:
        return self.db.get_kv("settings", "time_mode", "real")

    def set_time_mode(self, mode: str) -> str:
        if mode not in ("real", "fast"):
            raise ValueError("time mode is 'real' or 'fast'")
        self.db.set_kv("settings", "time_mode", mode)
        return mode

    def season(self, clock_minutes: float) -> str:
        if self.time_mode() == "real":
            return season_of(dt.date.today().month)
        return SEASONS[(int(clock_minutes // MINUTES_PER_DAY) // 7) % 4]    # fast time: a week per season

    # ---- weather
    def weather(self) -> dict:
        w = self.db.get_kv("world_state", "weather", None)
        return w if isinstance(w, dict) else {"kind": "clear", "hour": -1}

    def update(self, clock_minutes: float) -> dict | None:
        """Call often; changes the weather at most once per village hour. Returns the new weather when it
        changed (kind), else None."""
        hour = int(clock_minutes // 60)
        w = self.weather()
        if w.get("hour") == hour:
            return None
        season = self.season(clock_minutes)
        table = _TRANSITIONS[season].get(w.get("kind", "clear"), {"clear": 100})
        kinds, weights = zip(*table.items())
        kind = self.rng.choices(kinds, weights=weights)[0]
        if season == "winter" and kind == "rain" and self.rng.random() < 0.5:
            kind = "snow"
        old = w.get("kind")
        new = {"kind": kind, "hour": hour, "season": season, "since": w.get("since", hour) if kind == old else hour}
        self.db.set_kv("world_state", "weather", new)
        return new if kind != old else None

    def describe(self, clock_minutes: float) -> dict:
        w = self.weather()
        mod = clock_minutes % MINUTES_PER_DAY
        return {"kind": w.get("kind", "clear"), "label": LABELS.get(w.get("kind", "clear"), "Clear"),
                "season": self.season(clock_minutes), "daylight": round(daylight(mod), 3),
                "time_mode": self.time_mode()}
