package com.example.pokemmobreederhelper.data

import java.time.OffsetDateTime
import java.time.ZoneOffset
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Same reference values as tests/test_game_clock.py so both apps show the same game time. */
class GameClockTest {
  private fun utc(month: Int, day: Int, hour: Int, minute: Int) =
    OffsetDateTime.of(2026, month, day, hour, minute, 0, 0, ZoneOffset.UTC).toInstant()
  private fun beijing(month: Int, day: Int, hour: Int, minute: Int) =
    OffsetDateTime.of(2026, month, day, hour, minute, 0, 0, ZoneOffset.ofHours(8)).toInstant()

  @Test fun gameTimeIsFourTimesUtc() {
    val cases = listOf(
      listOf(0, 0, 0, 0) to "夜晚", listOf(1, 0, 4, 0) to "清晨", listOf(2, 45, 11, 0) to "白天",
      listOf(5, 15, 21, 0) to "夜晚", listOf(5, 59, 23, 56) to "夜晚", listOf(6, 0, 0, 0) to "夜晚", listOf(9, 31, 14, 4) to "白天",
    )
    for ((times, period) in cases) {
      val clock = GameClock.at(utc(12, 4, times[0], times[1]))
      assertEquals(times.toString(), listOf(times[2], times[3]), listOf(clock.hour, clock.minute))
      assertEquals(times.toString(), period, clock.period)
    }
  }

  @Test fun playerTimeZoneDoesNotMatter() {
    assertEquals("白天", GameClock.at(beijing(12, 4, 4, 45)).period)
    assertEquals("夜晚", GameClock.at(beijing(12, 4, 7, 15)).period)
    assertEquals("清晨", GameClock.at(beijing(12, 4, 9, 0)).period)
  }

  @Test fun seasonFollowsTheUtcMonth() {
    val seasons = mapOf(1 to "春", 2 to "夏", 3 to "秋", 4 to "冬", 5 to "春", 9 to "春", 12 to "冬")
    for ((month, season) in seasons) assertEquals(season, GameClock.at(utc(month, 15, 12, 0)).season)
    assertEquals("秋", GameClock.at(beijing(12, 1, 7, 0)).season)
  }

  @Test fun nextPeriodAndSummary() {
    val day = GameClock.at(utc(12, 4, 2, 45))
    assertEquals("夜晚", day.nextPeriod)
    assertEquals(150.0, day.realMinutesLeft, 1e-6)
    val night = GameClock.at(utc(12, 4, 5, 30))
    assertEquals("清晨", night.nextPeriod)
    assertEquals(90.0, night.realMinutesLeft, 1e-6)
    assertTrue(night.summary().contains("游戏时间 22:00 · 夜晚 · 冬季"))
    assertTrue(night.summary().contains("1 小时 30 分钟后进入清晨"))
  }

  @Test fun unavailableHintNamesTheMissingPeriodOrSeason() {
    val nightOnly = GameClock.SEASONS.map { listOf(it, "夜晚") }
    assertEquals("", GameClock.unavailableHint(nightOnly, listOf("冬", "夜晚")))
    assertEquals("夜晚才有", GameClock.unavailableHint(nightOnly, listOf("冬", "白天")))
    val winter = listOf("清晨", "白天", "夜晚").map { listOf("冬", it) }
    assertEquals("冬季才有", GameClock.unavailableHint(winter, listOf("夏", "白天")))
    assertEquals("春/秋季才有", GameClock.unavailableHint(listOf(listOf("春", "清晨"), listOf("秋", "白天")), listOf("夏", "夜晚")))
    assertEquals("", GameClock.unavailableHint(emptyList(), listOf("夏", "夜晚")))
  }
}
