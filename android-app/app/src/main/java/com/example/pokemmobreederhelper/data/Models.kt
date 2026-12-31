package com.example.pokemmobreederhelper.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

val BREEDABLE_EGG_GROUPS = listOf(
  "怪兽", "水中1", "虫", "飞行", "陆上", "妖精", "植物",
  "人型", "水中3", "矿物", "不定形", "水中2", "龙",
)

@Serializable
data class MonsterRecord(
  val id: String = "",
  val species: String = "",
  val gender: String = "",
  val nature: String = "",
  val ivs: List<Int?> = List(6) { null },
  val ability: String = "",
  @SerialName("held_item") val heldItem: String = "",
  val moves: List<String> = emptyList(),
  @SerialName("egg_groups") val eggGroups: List<String> = emptyList(),
  @SerialName("is_alpha") val isAlpha: Boolean = false,
  @SerialName("has_hidden_ability") val hasHiddenAbility: Boolean = false,
  @SerialName("has_particles") val hasParticles: Boolean = false,
  val particles: List<String> = emptyList(),
  @SerialName("is_costume") val isCostume: Boolean = false,
  @SerialName("costume_id") val costumeId: String = "",
  @SerialName("costume_lineage") val costumeLineage: String = "",
  val account: String = "主账号",
  val page: String = "",
  val slot: String = "",
  val source: String = "",
  val confidence: Double? = null,
  val notes: String = "",
  @SerialName("breeding_target_key") val breedingTargetKey: String = "",
  @SerialName("breeding_role") val breedingRole: String = "",
  @SerialName("nature_attempt_level") val natureAttemptLevel: Int = 0,
  @SerialName("nature_attempt_result") val natureAttemptResult: String = "",
  @SerialName("gender_unconfirmed") val genderUnconfirmed: Boolean = false,
  val verified: Boolean = true,
  @SerialName("usable_unreviewed") val usableUnreviewed: Boolean = false,
  @SerialName("unreviewed_fields") val unreviewedFields: List<String> = emptyList(),
  @SerialName("scan_fingerprint") val scanFingerprint: String = "",
  @SerialName("created_at") val createdAt: String = "",
  @SerialName("updated_at") val updatedAt: String = "",
) {
  val ivText: String
    get() = ivs.take(6).joinToString("/") { it?.toString() ?: "X" }

  val cosmeticText: String
    get() = listOfNotNull(if (isCostume) "时装" else null,
      if (particles.isNotEmpty()) ParticleCatalog.names(particles) else if (hasParticles) "带粒子" else null).joinToString(" · ")

  val perfectIvCount: Int
    get() = ivs.count { it == 31 }

  val positionLabel: String
    get() {
      val pageValue = page.trim()
      val slotValue = slot.toIntOrNull() ?: return ""
      if (pageValue.isBlank() || slotValue < 1) return ""
      val row = (slotValue - 1) / 10 + 1
      val column = (slotValue - 1) % 10 + 1
      return "$pageValue-$row,$column"
    }
}

@Serializable
data class SpeciesSuggestion(
  val id: Int,
  @SerialName("display_name") val displayName: String,
  val identifier: String = "",
  @SerialName("egg_moves") val eggMoves: List<String> = emptyList(),
  @SerialName("egg_groups") val eggGroups: List<String> = emptyList(),
  @SerialName("allowed_genders") val allowedGenders: List<String> = emptyList(),
  @SerialName("female_percent") val femalePercent: Double? = null,
  @SerialName("required_gender") val requiredGender: String = "",
  @SerialName("offspring_species") val offspringSpecies: String = "",
)

@Serializable
data class SpeciesSearchResponse(val items: List<SpeciesSuggestion> = emptyList())

@Serializable
data class CostSettings(
  @SerialName("include_inventory_value") val includeInventoryValue: Boolean = false,
  @SerialName("require_market_availability") val requireMarketAvailability: Boolean = false,
  val brace: Long = 10000,
  val gender: Long = 5000,
  val everstone: Long? = null,
  val prices: Map<String, Long> = emptyMap(),
  @SerialName("gender_overrides") val genderOverrides: Map<String, Long> = emptyMap(),
)

@Serializable
data class SkillPreparation(
  @SerialName("parent_id") val parentId: String = "",
  val species: String = "",
  val move: String = "",
  val method: String = "",
)

@Serializable
data class PlanRequest(
  val species: String,
  @SerialName("nature_strategy") val natureStrategy: String = "late",
  @SerialName("intermediate_gender_strategy") val intermediateGenderStrategy: String = "lock_all",
  val nature: String = "",
  val ivs: List<String> = List(6) { "X" },
  @SerialName("target_alpha") val targetAlpha: Boolean = false,
  @SerialName("allow_ditto") val allowDitto: Boolean = true,
  val strategy: String = "inventory",
  @SerialName("max_purchase_v") val maxPurchaseV: Int? = null,
  @SerialName("cost_pricing") val costPricing: CostSettings = CostSettings(),
  @SerialName("allow_alpha_materials") val allowAlphaMaterials: Boolean = false,
  @SerialName("need_hidden_ability") val needHiddenAbility: Boolean = false,
  @SerialName("convert_maternal_with_ditto") val convertMaternalWithDitto: Boolean = false,
  @SerialName("lock_gender") val lockGender: Boolean = false,
  @SerialName("target_gender") val targetGender: String = "",
  @SerialName("excluded_ids") val excludedIds: Set<String> = emptySet(),
  @SerialName("preferred_material_ids") val preferredMaterialIds: Set<String> = emptySet(),
  @SerialName("target_moves") val targetMoves: List<String> = emptyList(),
  @SerialName("particle_mode") val particleMode: String = "protect",
  @SerialName("target_particles") val targetParticles: List<String> = emptyList(),
  @SerialName("target_costume") val targetCostume: Boolean = false,
  @SerialName("costume_lineage") val costumeLineage: String = "",
  @SerialName("min_inventory_v") val minInventoryV: Int = 0,
  @SerialName("min_purchase_v") val minPurchaseV: Int = 0,
  @SerialName("allow_lower_ditto") val allowLowerDitto: Boolean = false,
  @SerialName("target_egg_group") val targetEggGroup: String = "",
  @SerialName("allow_cross_group") val allowCrossGroup: Boolean = true,
)

@Serializable
data class ExecutionStepRecord(
  val number: Int,
  @SerialName("parent_a_id") val parentAId: String,
  @SerialName("parent_b_id") val parentBId: String,
  @SerialName("parent_a_label") val parentALabel: String = "",
  @SerialName("parent_b_label") val parentBLabel: String = "",
  @SerialName("parent_a_species") val parentASpecies: String = "",
  @SerialName("parent_b_species") val parentBSpecies: String = "",
  @SerialName("parent_a_species_id") val parentASpeciesId: Int? = null,
  @SerialName("parent_b_species_id") val parentBSpeciesId: Int? = null,
  val child: MonsterRecord,
  @SerialName("child_species_id") val childSpeciesId: Int? = null,
  @SerialName("item_a") val itemA: String = "",
  @SerialName("item_b") val itemB: String = "",
  val completed: Boolean = false,
  @SerialName("planned_gender") val plannedGender: String = "",
  @SerialName("gender_policy") val genderPolicy: String = "locked",
  @SerialName("gender_override") val genderOverride: String = "",
  @SerialName("in_progress") val inProgress: Boolean = false,
  @SerialName("nature_check_role") val natureCheckRole: String = "",
  @SerialName("gender_instruction") val genderInstruction: String = "",
  val preparations: List<SkillPreparation> = emptyList(),
  @SerialName("requires_purchase") val requiresPurchase: Boolean = false,
  @SerialName("needs_mother_species") val needsMotherSpecies: Boolean = false,
  @SerialName("should_check_nature") val shouldCheckNature: Boolean = false,
  @SerialName("can_record_early_nature") val canRecordEarlyNature: Boolean = false,
  @SerialName("is_final") val isFinal: Boolean = false,
  val dependencies: List<String> = emptyList(),
  @SerialName("route_role") val routeRole: String = "iv",
  @SerialName("route_moves") val routeMoves: List<String> = emptyList(),
  @SerialName("display_gender") val displayGender: String = "",
  @SerialName("parent_a_record") val parentARecord: MonsterRecord? = null,
  @SerialName("parent_b_record") val parentBRecord: MonsterRecord? = null,
  @SerialName("parent_a_role") val parentARole: String = "iv",
  @SerialName("parent_b_role") val parentBRole: String = "iv",
  @SerialName("parent_a_moves") val parentAMoves: List<String> = emptyList(),
  @SerialName("parent_b_moves") val parentBMoves: List<String> = emptyList(),
) {
  val itemText: String
    get() = listOf(itemA, itemB).filter { it.isNotBlank() }.joinToString("、").ifBlank { "无锁定道具" }
}

@Serializable
data class ExecutionPlanRecord(
  val id: String,
  @SerialName("target_species") val targetSpecies: String = "",
  val steps: List<ExecutionStepRecord> = emptyList(),
  @SerialName("purchase_requirements") val purchaseRequirements: List<String> = emptyList(),
  @SerialName("target_nature") val targetNature: String = "",
  @SerialName("target_iv_count") val targetIvCount: Int = 0,
  @SerialName("target_gender") val targetGender: String = "",
  @SerialName("nature_phase") val naturePhase: String = "",
  @SerialName("status_text") val statusText: String = "",
  @SerialName("candidate_description") val candidateDescription: String = "",
  @SerialName("inventory_used_count") val inventoryUsedCount: Int = 0,
  @SerialName("adaptive_nature") val adaptiveNature: Boolean = false,
  @SerialName("gender_strategy") val genderStrategy: String = "lock_all",
  @SerialName("nature_target_key") val natureTargetKey: String = "",
  @SerialName("nature_attempt_level") val natureAttemptLevel: Int = 0,
  @SerialName("maternal_nature_min_ivs") val maternalNatureMinIvs: Int = 0,
  @SerialName("cost_summary") val costSummary: String = "",
  @SerialName("candidate_snapshot") val candidateSnapshot: JsonObject = JsonObject(emptyMap()),
  val materials: JsonObject = JsonObject(emptyMap()),
  @SerialName("planning_options") val planningOptions: PlanRequest? = null,
  @SerialName("needs_replan") val needsReplan: Boolean = false,
  @SerialName("replan_reason") val replanReason: String = "",
  @SerialName("retained_materials") val retainedMaterials: List<MonsterRecord> = emptyList(),
  @SerialName("final_target") val finalTarget: MonsterRecord? = null,
  @SerialName("final_target_species_id") val finalTargetSpeciesId: Int? = null,
  @SerialName("phase_label") val phaseLabel: String = "",
  @SerialName("target_egg_group") val targetEggGroup: String = "",
  @SerialName("allow_cross_group") val allowCrossGroup: Boolean = true,
  @SerialName("predicted_species") val predictedSpecies: String = "",
  @SerialName("predicted_species_id") val predictedSpeciesId: Int? = null,
  @SerialName("cross_group_materials") val crossGroupMaterials: List<MonsterRecord> = emptyList(),
  @SerialName("virtual_mother_steps") val virtualMotherSteps: List<Int> = emptyList(),
)

@Serializable
data class PlannerResponse(
  val ok: Boolean = false,
  val error: String = "",
  val report: String = "",
  @SerialName("candidate_count") val candidateCount: Int = 0,
  val plan: ExecutionPlanRecord? = null,
  val debug: String = "",
  @SerialName("rules_version") val rulesVersion: String = "",
)

@Serializable
data class SavedPlanSession(
  val response: PlannerResponse,
  val completedChildIds: Set<String> = emptySet(),
  val request: PlanRequest? = null,
)

@Serializable
data class WorkspaceSnapshot(
  val inventory: List<MonsterRecord> = emptyList(),
  val session: SavedPlanSession? = null,
  val target: PlanRequest? = null,
)

@Serializable
data class MobileWorkspace(
  val current: WorkspaceSnapshot = WorkspaceSnapshot(),
  val undo: WorkspaceSnapshot? = null,
)

@Serializable
data class StepOutcome(
  val number: Int,
  val gender: String = "",
  @SerialName("nature_hit") val natureHit: Boolean? = null,
  @SerialName("preparations_confirmed") val preparationsConfirmed: Boolean = false,
  @SerialName("actual_mother_species") val actualMotherSpecies: String = "",
)

@Serializable
data class MotherSpeciesOption(
  val id: Int = 0,
  val species: String = "",
  val offspring: String = "",
  @SerialName("egg_groups") val eggGroups: List<String> = emptyList(),
  @SerialName("female_percent") val femalePercent: Double? = null,
  @SerialName("needs_baby_evolution") val needsBabyEvolution: Boolean = false,
  val hint: String = "",
)

@Serializable
data class ValidMotherSpeciesResponse(
  val ok: Boolean = false,
  val items: List<MotherSpeciesOption> = emptyList(),
  val error: String = "",
)

@Serializable
data class AssignMotherSpeciesResponse(
  val ok: Boolean = false,
  val error: String = "",
  val warnings: List<String> = emptyList(),
  @SerialName("cost_summary") val costSummary: String = "",
  val response: PlannerResponse? = null,
)

@Serializable
data class CompletionResponse(
  val ok: Boolean = false,
  val error: String = "",
  val message: String = "",
  val inventory: List<MonsterRecord> = emptyList(),
  val response: PlannerResponse? = null,
)

data class ImportSummary(val count: Int, val accountCount: Int, val verifiedCount: Int)

fun genderLabel(gender: String): String =
  when (gender.uppercase()) {
    "M" -> "公"
    "F" -> "母"
    "N" -> "无性别"
    else -> "性别未知"
  }
