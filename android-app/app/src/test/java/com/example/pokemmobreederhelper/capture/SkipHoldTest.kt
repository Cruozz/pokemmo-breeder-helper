package com.example.pokemmobreederhelper.capture

import com.example.pokemmobreederhelper.data.MonsterRecord
import org.junit.Assert.*
import org.junit.Test

class SkipHoldTest {
  private val hold = SkipHold(species="梦妖", gender="F", nature="温顺",
    levelLine="Lv. 30 梦妖", ivs=listOf(0,8,15,31,29,29))

  @Test fun identicalPageIsSuppressed() {
    val material = MonsterRecord(species="梦妖", gender="F", nature="温顺", ivs=listOf(0,8,15,31,29,29))
    assertTrue(hold.matches(material, "Lv. 30 梦妖"))
  }

  @Test fun differentNatureReleasesTheHold() {
    val material = MonsterRecord(species="梦妖", gender="F", nature="浮躁", ivs=listOf(0,8,15,31,29,29))
    assertFalse(hold.matches(material, "Lv. 30 梦妖"))
  }

  @Test fun differentLevelLineReleasesTheHold() {
    val material = MonsterRecord(species="梦妖", gender="F", nature="温顺", ivs=listOf(0,8,15,31,29,29))
    assertFalse(hold.matches(material, "Lv. 41 梦妖"))
  }

  @Test fun skippedUnknownIvsStillSuppressAnEqualPage() {
    val allUnknown = hold.copy(ivs=List(6){null})
    val material = MonsterRecord(species="梦妖", gender="F", nature="温顺", ivs=listOf(0,8,15,31,29,29))
    assertTrue(allUnknown.matches(material, "Lv. 30 梦妖"))
  }

  @Test fun conflictingKnownIvReleasesTheHold() {
    val material = MonsterRecord(species="梦妖", gender="F", nature="温顺", ivs=listOf(0,8,15,25,29,29))
    assertFalse(hold.matches(material, "Lv. 30 梦妖"))
  }

  @Test fun nullMaterialNeverMatches() {
    assertFalse(hold.matches(null, "Lv. 30 梦妖"))
  }
}
