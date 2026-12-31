package com.example.pokemmobreederhelper.data

import java.time.Instant
import java.time.ZoneOffset
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * PokeMMO's server clock (same rules as game_clock.py on Windows): one real hour is four game hours,
 * game days start at 00/06/12/18 UTC; 清晨 04:00–10:59, 白天 11:00–20:59, 夜晚 21:00–03:59 game time.
 * The season follows the UTC month (Jan/May/Sep spring, then summer, autumn, winter). Events such as
 * Shiny Wars rotate seasons faster and are not modelled.
 */
data class GameClock(val hour: Int, val minute: Int, val period: String, val season: String, val nextPeriod: String,
  val realMinutesLeft: Double) {
  val key: List<String> get() = listOf(season, period)

  fun summary(): String {
    val left = max(1, realMinutesLeft.roundToInt())
    val wait = if (left >= 60) "${left / 60} 小时 ${left % 60} 分钟" else "$left 分钟"
    return "游戏时间 %02d:%02d · %s · %s季｜约 %s后进入%s".format(hour, minute, period, season, wait, nextPeriod)
  }

  companion object {
    val PERIODS = listOf("清晨" to 4 * 60, "白天" to 11 * 60, "夜晚" to 21 * 60)
    val SEASONS = listOf("春", "夏", "秋", "冬")

    fun at(instant: Instant = Instant.now()): GameClock {
      val utc = instant.atOffset(ZoneOffset.UTC)
      val seconds = utc.hour * 3600 + utc.minute * 60 + utc.second + utc.nano / 1e9
      val game = seconds * 4 / 60 % 1440
      val period = PERIODS.lastOrNull { game >= it.second }?.first ?: PERIODS.last().first
      val upcoming = PERIODS.firstOrNull { it.second > game } ?: (PERIODS.first().first to PERIODS.first().second + 1440)
      return GameClock((game / 60).toInt(), (game % 60).toInt(), period, SEASONS[(utc.monthValue - 1) % 4],
        upcoming.first, (upcoming.second - game) / 4)
    }

    /** "" when [now] is among [conditions] (or there are none), else when it can be met instead. */
    fun unavailableHint(conditions: List<List<String>>, now: List<String>): String {
      if (conditions.isEmpty() || conditions.any { it == now }) return ""
      val periods = PERIODS.map { it.first }.filter { period -> conditions.any { it == listOf(now[0], period) } }
      if (periods.isNotEmpty()) return periods.joinToString("/") + "才有"
      return SEASONS.filter { season -> conditions.any { it.firstOrNull() == season } }.joinToString("/") + "季才有"
    }
  }
}
