"""PokeMMO's server clock, derived from UTC; the player's own clock and time zone do not matter.

One real hour is four game hours, so a game day lasts six real hours and starts at 00:00, 06:00,
12:00 and 18:00 UTC. Morning (清晨) is 04:00-10:59, day (白天) 11:00-20:59 and night (夜晚)
21:00-03:59 game time. The season follows the UTC month: January, May and September are spring,
then summer, autumn and winter in turn. Events such as Shiny Wars rotate seasons faster; that is
not modelled, so the season can be wrong while such an event runs.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

PERIOD_STARTS = (("清晨", 4 * 60), ("白天", 11 * 60), ("夜晚", 21 * 60))  # game minutes after 00:00
SEASONS = ("春", "夏", "秋", "冬")
GAME_MINUTES_PER_REAL_MINUTE = 4


@dataclass(frozen=True)
class GameClock:
    hour: int
    minute: int
    period: str
    season: str
    next_period: str
    real_minutes_left: float  # until next_period begins

    @property
    def key(self) -> tuple[str, str]:
        """The (season, period) pair used by the encounter tables."""
        return self.season, self.period

    def summary(self) -> str:
        left = max(1, round(self.real_minutes_left))
        wait = f"{left // 60} 小时 {left % 60} 分钟" if left >= 60 else f"{left} 分钟"
        return (f"游戏时间 {self.hour:02d}:{self.minute:02d} · {self.period} · {self.season}季"
                f"｜约 {wait}后进入{self.next_period}")


def game_clock(now: datetime | None = None) -> GameClock:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    seconds = now.hour * 3600 + now.minute * 60 + now.second + now.microsecond / 1_000_000
    game = seconds * GAME_MINUTES_PER_REAL_MINUTE / 60 % 1440
    period = next((name for name, start in reversed(PERIOD_STARTS) if game >= start), PERIOD_STARTS[-1][0])
    upcoming = next(((name, start) for name, start in PERIOD_STARTS if start > game), None)
    next_name, next_start = upcoming or (PERIOD_STARTS[0][0], PERIOD_STARTS[0][1] + 1440)
    return GameClock(int(game // 60), int(game % 60), period, SEASONS[(now.month - 1) % 4], next_name,
                     (next_start - game) / GAME_MINUTES_PER_REAL_MINUTE)


def unavailable_hint(conditions, now: tuple[str, str]) -> str:
    """'' when (season, period) `now` is among `conditions`, else when it can be met instead."""
    conditions = frozenset(conditions)
    if now in conditions or not conditions:
        return ""
    season = now[0]
    periods = [name for name, _start in PERIOD_STARTS if (season, name) in conditions]
    if periods:
        return "/".join(periods) + "才有"
    return "/".join(name for name in SEASONS if any(pair[0] == name for pair in conditions)) + "季才有"
