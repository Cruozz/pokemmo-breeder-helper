package com.example.pokemmobreederhelper.data

import kotlinx.serialization.encodeToString
import org.junit.Assert.*
import org.junit.Test

class PlanningCompatibilityTest {
  @Test fun persistedRouteKeepsNatureCheckpointAndSkillPreparation() {
    val step = ExecutionStepRecord(1, "a", "b", "A", "B", child = MonsterRecord(id = "child"),
      preparations = listOf(SkillPreparation("a", "伊布", "祈愿", "回忆")))
    val route = ExecutionPlanRecord(id = "route", steps = listOf(step), maternalNatureMinIvs = 5,
      costSummary = "待报价", planningOptions = PlanRequest("伊布", maxPurchaseV = 3,
        minInventoryV = 3, minPurchaseV = 2, convertMaternalWithDitto = true, allowLowerDitto = true,
        costPricing = CostSettings(everstone = 8000, requireMarketAvailability = true)))
    val restored = AppJson.codec.decodeFromString<ExecutionPlanRecord>(AppJson.codec.encodeToString(route))
    assertEquals(route, restored)
    assertEquals(5, restored.maternalNatureMinIvs)
    assertEquals("回忆", restored.steps.single().preparations.single().method)
  }

  @Test fun legacyTargetAndRouteRemainReadable() {
    val old = AppJson.codec.decodeFromString<ExecutionPlanRecord>("""{"id":"old","target_species":"伊布"}""")
    assertEquals(0, old.maternalNatureMinIvs)
    val target = AppJson.codec.decodeFromString<PlanRequest>("""{"species":"伊布"}""")
    assertNull(target.maxPurchaseV)
    assertEquals(0, target.minInventoryV)
    assertEquals(0, target.minPurchaseV)
    assertFalse(target.allowLowerDitto)
    assertFalse(target.costPricing.includeInventoryValue)
    assertEquals("", target.targetEggGroup)
    assertTrue(target.allowCrossGroup)
  }

  @Test fun eggGroupPlanAndRequestRoundTripCleanly() {
    val request = PlanRequest(
      species = "",
      targetEggGroup = "陆上",
      allowCrossGroup = false,
      targetGender = "F",
      ivs = listOf("31", "31", "31", "X", "31", "31"),
    )
    val route = ExecutionPlanRecord(
      id = "egg-group-route",
      targetSpecies = "陆上组",
      targetEggGroup = "陆上",
      allowCrossGroup = false,
      crossGroupMaterials = listOf(MonsterRecord(id = "cg1", species = "妙蛙种子", eggGroups = listOf("怪兽", "植物"))),
      virtualMotherSteps = listOf(1),
      planningOptions = request,
    )
    val restored = AppJson.codec.decodeFromString<ExecutionPlanRecord>(AppJson.codec.encodeToString(route))
    assertEquals(route, restored)
    assertEquals("陆上", restored.targetEggGroup)
    assertFalse(restored.allowCrossGroup)
    assertEquals(1, restored.virtualMotherSteps.single())
  }
}
