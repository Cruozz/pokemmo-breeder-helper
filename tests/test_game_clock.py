from datetime import datetime, timedelta, timezone

import pytest

from game_clock import game_clock, unavailable_hint

BEIJING = timezone(timedelta(hours=8))


@pytest.mark.parametrize(("utc", "clock", "period"), [
    ((0, 0), (0, 0), "夜晚"),
    ((1, 0), (4, 0), "清晨"),
    ((2, 45), (11, 0), "白天"),
    ((5, 15), (21, 0), "夜晚"),
    ((5, 59), (23, 56), "夜晚"),
    ((6, 0), (0, 0), "夜晚"),   # a new game day every six real hours
    ((9, 31), (14, 4), "白天"),
])
def test_game_time_is_four_times_utc(utc, clock, period):
    value = game_clock(datetime(2026, 12, 4, *utc, tzinfo=timezone.utc))
    assert (value.hour, value.minute) == clock
    assert value.period == period


def test_player_time_zone_does_not_matter():
    # Forum table (Beijing time): day 4:45-7:15, night 7:15-9:00, morning 9:00-10:45.
    assert game_clock(datetime(2026, 12, 4, 4, 45, tzinfo=BEIJING)).period == "白天"
    assert game_clock(datetime(2026, 12, 4, 7, 15, tzinfo=BEIJING)).period == "夜晚"
    assert game_clock(datetime(2026, 12, 4, 9, 0, tzinfo=BEIJING)).period == "清晨"


@pytest.mark.parametrize(("month", "season"), [(1, "春"), (2, "夏"), (3, "秋"), (4, "冬"), (5, "春"), (9, "春"), (12, "冬")])
def test_season_follows_the_utc_month(month, season):
    assert game_clock(datetime(2026, month, 15, 12, tzinfo=timezone.utc)).season == season


def test_season_changes_at_utc_midnight_not_local_midnight():
    # 1 December 07:00 in Beijing is still 30 November (autumn) in UTC.
    assert game_clock(datetime(2026, 12, 1, 7, 0, tzinfo=BEIJING)).season == "秋"


def test_next_period_and_real_minutes_left():
    value = game_clock(datetime(2026, 12, 4, 2, 45, tzinfo=timezone.utc))  # 11:00, day just began
    assert (value.next_period, value.real_minutes_left) == ("夜晚", 150)
    night = game_clock(datetime(2026, 12, 4, 5, 30, tzinfo=timezone.utc))  # 22:00
    assert night.next_period == "清晨" and night.real_minutes_left == 90
    assert "游戏时间 22:00 · 夜晚 · 冬季" in night.summary() and "1 小时 30 分钟后进入清晨" in night.summary()


def test_unavailable_hint_names_the_missing_period_or_season():
    night_only = {(season, "夜晚") for season in "春夏秋冬"}
    assert unavailable_hint(night_only, ("冬", "夜晚")) == ""
    assert unavailable_hint(night_only, ("冬", "白天")) == "夜晚才有"
    winter = {("冬", period) for period in ("清晨", "白天", "夜晚")}
    assert unavailable_hint(winter, ("夏", "白天")) == "冬季才有"
    assert unavailable_hint({("春", "清晨"), ("秋", "白天")}, ("夏", "夜晚")) == "春/秋季才有"
    assert unavailable_hint(set(), ("夏", "夜晚")) == ""
