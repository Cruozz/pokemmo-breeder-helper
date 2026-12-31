package com.example.pokemmobreederhelper.ui.main

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.pokemmobreederhelper.data.AppJson
import kotlinx.serialization.encodeToString
import com.example.pokemmobreederhelper.data.CostSettings
import com.example.pokemmobreederhelper.data.ExecutionStepRecord
import com.example.pokemmobreederhelper.BuildConfig
import com.example.pokemmobreederhelper.data.InventoryRepository
import com.example.pokemmobreederhelper.data.MonsterRecord
import com.example.pokemmobreederhelper.data.MotherSpeciesOption
import com.example.pokemmobreederhelper.data.PlanRequest
import com.example.pokemmobreederhelper.data.PlannerBridge
import com.example.pokemmobreederhelper.data.PlannerResponse
import com.example.pokemmobreederhelper.data.SavedPlanSession
import com.example.pokemmobreederhelper.data.SpeciesSuggestion
import com.example.pokemmobreederhelper.data.WorkspaceSnapshot
import com.example.pokemmobreederhelper.data.StepOutcome
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class MainTab { Inventory, Planner, Reference, Guide }

data class MainScreenUiState(
  val tab: MainTab = MainTab.Inventory,
  val inventory: List<MonsterRecord> = emptyList(),
  val inventoryQuery: String = "",
  val accountFilter: String = "全部账号",
  val speciesQuery: String = "",
  val speciesSuggestions: List<SpeciesSuggestion> = emptyList(),
  val selectedSpecies: SpeciesSuggestion? = null,
  val targetEggGroup: String = "",
  val allowCrossGroup: Boolean = true,
  val nature: String = "",
  val natureStrategy: String = "late",
  val intermediateGenderStrategy: String = "lock_all",
  val targetMoves: List<String> = emptyList(),
  val particleMode: String = "protect",
  val targetParticles: List<String> = emptyList(),
  val targetCostume: Boolean = false,
  val availableMoves: List<String> = emptyList(),
  val ivs: List<String> = List(6) { "X" },
  val strategy: String = "inventory",
  val maxPurchaseV: Int? = null,
  val minInventoryV: Int = 0,
  val minPurchaseV: Int = 0,
  val allowLowerDitto: Boolean = false,
  val bracePrice: String = "10000",
  val genderPrice: String = "5000",
  val everstonePrice: String = "",
  val costPricing: CostSettings = CostSettings(requireMarketAvailability = true),
  val targetAlpha: Boolean = false,
  val allowDitto: Boolean = true,
  val allowAlphaMaterials: Boolean = false,
  val needHiddenAbility: Boolean = false,
  val convertMaternalWithDitto: Boolean = true,
  val lockGender: Boolean = false,
  val targetGender: String = "F",
  val isPlanning: Boolean = false,
  val plannerResponse: PlannerResponse? = null,
  val completedChildIds: Set<String> = emptySet(),
  val message: String = "",
  val error: String = "",
  val pendingResponse: PlannerResponse? = null,
  val previewRequest: PlanRequest? = null,
  val showingSuggestion: Boolean = false,
  val planningFailure: PlannerResponse? = null,
  val pendingStep: ExecutionStepRecord? = null,
  val canUndo: Boolean = false,
  val editingMaterial: MonsterRecord? = null,
  val materialError: String = "",
  val duplicateGroups: List<List<String>>? = null,
  val speciesIcons: Map<String, Int> = emptyMap(),
  val referenceLines: List<String>? = null,
  val motherPickerStep: Int? = null,
  val motherPickerPreview: Boolean = false,
  val motherPickerOptions: List<MotherSpeciesOption> = emptyList(),
  val completionMotherOptions: List<MotherSpeciesOption> = emptyList(),
)

private fun MainScreenUiState.withRequest(request: PlanRequest): MainScreenUiState = copy(
  speciesQuery = if (request.targetEggGroup.isNotBlank()) "" else request.species,
  selectedSpecies = null, speciesSuggestions = emptyList(),
  targetEggGroup = request.targetEggGroup, allowCrossGroup = request.allowCrossGroup,
  nature = request.nature, ivs = request.ivs,
  strategy = request.strategy, targetAlpha = request.targetAlpha, allowDitto = request.allowDitto,
  maxPurchaseV = request.maxPurchaseV, costPricing = request.costPricing,
  minInventoryV = request.minInventoryV, minPurchaseV = request.minPurchaseV, allowLowerDitto = request.allowLowerDitto,
  bracePrice = request.costPricing.brace.toString(), genderPrice = request.costPricing.gender.toString(),
  everstonePrice = request.costPricing.everstone?.toString().orEmpty(),
  allowAlphaMaterials = request.allowAlphaMaterials, needHiddenAbility = request.needHiddenAbility,
  convertMaternalWithDitto = request.convertMaternalWithDitto, lockGender = request.lockGender,
  targetGender = request.targetGender, targetMoves = request.targetMoves,
  particleMode = request.particleMode, targetParticles = request.targetParticles, targetCostume = request.targetCostume,
  natureStrategy = request.natureStrategy, intermediateGenderStrategy = request.intermediateGenderStrategy,
)

internal fun MainScreenUiState.defaultPurchaseLimit(): Int =
  maxOf(minPurchaseV, if (targetAlpha) 2 else 1, ivs.count { it == "31" } - 2)

internal fun MainScreenUiState.costSettings(): CostSettings {
  fun price(value: String, label: String): Long {
    val amount = value.toLongOrNull()
    require(amount != null && amount in 0..1_000_000_000_000L) { "$label 请填写 0–1,000,000,000,000 的整数。" }
    return amount
  }
  return costPricing.copy(brace = price(bracePrice, "护腕价格"), gender = price(genderPrice, "指定性别费用"),
    everstone = if (everstonePrice.isBlank()) null else price(everstonePrice, "不变之石价格"),
    requireMarketAvailability = false)
}

class MainScreenViewModel(application: Application) : AndroidViewModel(application) {
  private val repository = InventoryRepository(application.applicationContext)
  private val plannerBridge by lazy { PlannerBridge(application.applicationContext) }
  private var speciesSearchJob: Job? = null
  private var planningGeneration = 0
  private var planningJob: Job? = null
  private var lastPlanningRequest: PlanRequest? = null
  private val restoredSession = repository.loadPlanSession()
  private val _uiState =
    MutableStateFlow(
      MainScreenUiState(
        inventory = repository.inventory.value,
        plannerResponse = restoredSession?.response,
        completedChildIds = restoredSession?.completedChildIds.orEmpty(),
        canUndo = repository.canUndo,
        error = repository.loadError,
      ).let { state -> repository.loadTarget()?.let { state.withRequest(it) } ?: state }
    )
  val uiState: StateFlow<MainScreenUiState> = _uiState.asStateFlow()

  init {
    viewModelScope.launch {
      repository.inventory.collect { items ->
        _uiState.update { it.copy(inventory = items, canUndo = repository.canUndo) }
      }
    }
    viewModelScope.launch {
      val icons = withContext(Dispatchers.Default) { runCatching { com.example.pokemmobreederhelper.data.ParticleCatalog.entries(getApplication<Application>()); plannerBridge.speciesIcons() }.getOrDefault(emptyMap()) }
      _uiState.update { it.copy(speciesIcons = icons) }
    }
    val species = _uiState.value.speciesQuery
    if (species.isNotBlank()) viewModelScope.launch {
      val match = withContext(Dispatchers.Default) {
        runCatching { plannerBridge.searchSpecies(species).firstOrNull { it.displayName == species } }.getOrNull()
      }
      if (match != null && _uiState.value.speciesQuery == species) {
        _uiState.update { it.copy(selectedSpecies = match, availableMoves = match.eggMoves) }
      }
    }
  }

  fun selectTab(tab: MainTab) = _uiState.update { it.copy(tab = tab) }
  fun setParticleMode(value: String) = _uiState.update { it.copy(particleMode = value) }
  fun setTargetParticles(value: List<String>) = _uiState.update { it.copy(targetParticles = value) }
  fun setTargetCostume(value: Boolean) = _uiState.update { it.copy(targetCostume = value) }

  fun editMaterial(material: MonsterRecord? = null) {
    if (_uiState.value.isPlanning) return
    _uiState.update { it.copy(editingMaterial = material ?: MonsterRecord(id = java.util.UUID.randomUUID().toString()), materialError = "") }
  }

  suspend fun searchMaterialSpecies(query: String): List<SpeciesSuggestion> = withContext(Dispatchers.Default) {
    if (query.isBlank()) emptyList() else plannerBridge.searchSpecies(query, 6)
  }

  fun dismissMaterialEditor() {
    if (!_uiState.value.isPlanning) _uiState.update { it.copy(editingMaterial = null, materialError = "") }
  }

  fun saveMaterial(material: MonsterRecord) {
    val state = _uiState.value
    if (state.isPlanning || state.editingMaterial?.id != material.id) return
    _uiState.update { it.copy(isPlanning = true, materialError = "") }
    viewModelScope.launch {
      runCatching {
        val validated = withContext(Dispatchers.Default) { plannerBridge.validateMaterial(material) }
        withContext(Dispatchers.IO) { repository.updateInventory { current ->
          val items = current.toMutableList()
          val index = items.indexOfFirst { it.id == validated.id }
          if (index < 0) items.add(validated) else items[index] = validated
          items
        } }
        refreshInventoryState("素材已保存")
      }.onFailure { error -> _uiState.update { it.copy(isPlanning = false, materialError = error.message ?: "保存失败") } }
    }
  }

  fun deleteMaterials(ids: Set<String>) = changeInventory("已删除 ${ids.size} 只素材") { items -> items.filterNot { it.id in ids } }
  fun clearInventory() = changeInventory("素材库已清空，可撤销恢复") { emptyList() }
  fun verifyMaterials(ids: Set<String>) = changeInventory("选中素材已确认") { items -> items.map { if (it.id in ids) it.copy(verified = true) else it } }

  private fun changeInventory(message: String, transform: (List<MonsterRecord>) -> List<MonsterRecord>) {
    if (_uiState.value.isPlanning) return
    val items = transform(_uiState.value.inventory)
    if (items == _uiState.value.inventory) return
    _uiState.update { it.copy(isPlanning = true) }
    viewModelScope.launch {
      runCatching { withContext(Dispatchers.IO) { repository.updateInventory(transform) }; refreshInventoryState(message) }
        .onFailure { fail(it) }
    }
  }

  private fun refreshInventoryState(message: String) {
    val session = repository.loadPlanSession()
    lastPlanningRequest = null
    _uiState.update { it.copy(inventory = repository.inventory.value, plannerResponse = session?.response,
      completedChildIds = session?.completedChildIds.orEmpty(), canUndo = repository.canUndo,
      pendingResponse = null, previewRequest = null, showingSuggestion = false, planningFailure = null,
      pendingStep = null, editingMaterial = null, duplicateGroups = null, materialError = "",
      isPlanning = false, message = message, error = "") }
  }

  fun checkDuplicates() {
    if (_uiState.value.isPlanning) return
    val inventory = repository.inventoryJson()
    _uiState.update { it.copy(isPlanning = true) }
    viewModelScope.launch {
      runCatching { withContext(Dispatchers.Default) { plannerBridge.duplicateGroups(inventory) } }
        .onSuccess { groups -> _uiState.update { it.copy(duplicateGroups = groups, isPlanning = false) } }
        .onFailure { fail(it) }
    }
  }

  fun dismissDuplicates() = _uiState.update { it.copy(duplicateGroups = null) }
  fun dismissReference() = _uiState.update { it.copy(referenceLines = null) }
  fun showSpeciesReference() {
    val species = _uiState.value.selectedSpecies?.displayName ?: _uiState.value.speciesQuery
    viewModelScope.launch {
      runCatching { withContext(Dispatchers.Default) { plannerBridge.speciesReference(species) } }
        .onSuccess { lines -> _uiState.update { it.copy(referenceLines = lines) } }
        .onFailure { error -> _uiState.update { it.copy(error = error.message ?: "资料读取失败") } }
    }
  }

  fun toggleInProgress(step: ExecutionStepRecord) {
    toggleStep(step)
    if (_uiState.value.pendingStep?.child?.id == step.child.id) markInProgress()
  }

  fun setInventoryQuery(value: String) = _uiState.update { it.copy(inventoryQuery = value) }

  fun setAccountFilter(value: String) = _uiState.update { it.copy(accountFilter = value) }

  fun importInventory(uri: Uri) {
    if (_uiState.value.isPlanning) return
    _uiState.update { it.copy(isPlanning = true) }
    viewModelScope.launch {
      runCatching {
        val raw = withContext(Dispatchers.IO) {
          getApplication<Application>().contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
            ?: throw IOException("无法读取所选文件。")
        }
        withContext(Dispatchers.IO) { repository.importInventory(raw) }
      }.onSuccess { summary ->
        _uiState.update {
          it.copy(
            inventory = repository.inventory.value,
            plannerResponse = null,
            completedChildIds = emptySet(),
            message = "已导入 ${summary.count} 只素材，${summary.accountCount} 个账号；已确认 ${summary.verifiedCount} 只。",
            error = "",
            pendingResponse = null, previewRequest = null, showingSuggestion = false,
            planningFailure = null, isPlanning = false, canUndo = repository.canUndo,
          )
        }
      }.onFailure { throwable ->
        _uiState.update { it.copy(error = "导入失败：${throwable.message ?: "JSON 格式不正确"}", message = "", isPlanning = false) }
      }
    }
  }

  fun setSpeciesQuery(value: String) {
    _uiState.update {
      it.copy(
        speciesQuery = value,
        targetMoves = if (value == it.speciesQuery) it.targetMoves else emptyList(),
        availableMoves = if (value == it.speciesQuery) it.availableMoves else emptyList(),
        selectedSpecies = it.selectedSpecies?.takeIf { selected -> selected.displayName == value },
        speciesSuggestions = if (value.isBlank()) emptyList() else it.speciesSuggestions,
      )
    }
    speciesSearchJob?.cancel()
    if (value.isBlank()) return
    speciesSearchJob = viewModelScope.launch {
      delay(250)
      val suggestions = runCatching {
        withContext(Dispatchers.Default) { plannerBridge.searchSpecies(value) }
      }.getOrElse { emptyList() }
      if (_uiState.value.speciesQuery == value) {
        _uiState.update { it.copy(speciesSuggestions = suggestions) }
      }
    }
  }

  fun chooseSpecies(value: SpeciesSuggestion) {
    _uiState.update {
      it.copy(speciesQuery = value.displayName, selectedSpecies = value, speciesSuggestions = emptyList(),
        availableMoves = value.eggMoves, targetMoves = if (it.speciesQuery == value.displayName) it.targetMoves.filter { move -> move in value.eggMoves } else emptyList())
    }
  }

  fun toggleTargetMove(move: String) {
    _uiState.update { state ->
      when {
        move in state.targetMoves -> state.copy(targetMoves = state.targetMoves - move)
        move !in state.availableMoves -> state
        state.targetMoves.size >= 4 -> state.copy(error = "最多选择 4 个遗传技能。")
        else -> state.copy(targetMoves = state.targetMoves + move, error = "")
      }
    }
  }

  fun clearPlanning() {
    // Completion/import writes must finish; only a pure search can be invalidated.
    if (_uiState.value.isPlanning && planningJob == null) return
    val state = _uiState.value
    val pricing = runCatching { state.costSettings() }.getOrElse { fail(it); return }
    val target = PlanRequest(
      minInventoryV = state.minInventoryV, minPurchaseV = state.minPurchaseV, allowLowerDitto = state.allowLowerDitto,
      particleMode = state.particleMode, targetParticles = state.targetParticles, targetCostume = if (state.targetEggGroup.isNotBlank()) false else state.targetCostume,
      maxPurchaseV = state.maxPurchaseV, costPricing = pricing,
      species = if (state.targetEggGroup.isNotBlank()) "${state.targetEggGroup}组" else state.speciesQuery,
      targetEggGroup = state.targetEggGroup, allowCrossGroup = state.allowCrossGroup,
      nature = state.nature, ivs = state.ivs,
      strategy = state.strategy, targetAlpha = state.targetAlpha, allowDitto = state.allowDitto,
      allowAlphaMaterials = state.allowAlphaMaterials,
      needHiddenAbility = if (state.targetEggGroup.isNotBlank()) false else state.needHiddenAbility,
      convertMaternalWithDitto = state.convertMaternalWithDitto, lockGender = state.lockGender,
      targetGender = state.targetGender, targetMoves = if (state.targetEggGroup.isNotBlank()) emptyList() else state.targetMoves)
      .copy(natureStrategy = state.natureStrategy, intermediateGenderStrategy = state.intermediateGenderStrategy)
    runCatching { repository.clearPlanSession(target) }.onSuccess {
      planningGeneration++
      planningJob?.cancel()
      planningJob = null
      lastPlanningRequest = null
      _uiState.update { it.copy(plannerResponse = null, pendingResponse = null,
        previewRequest = null, showingSuggestion = false,
        planningFailure = null, pendingStep = null, completedChildIds = emptySet(),
        isPlanning = false, canUndo = repository.canUndo, error = "",
        message = "当前规划与路线已清除，库存和已完成子代保留。") }
    }.onFailure { fail(it) }
  }

  fun setTargetMode(eggGroupMode: Boolean) = _uiState.update { state ->
    if (eggGroupMode) {
      state.copy(
        targetEggGroup = state.targetEggGroup.ifBlank { "陆上" },
        speciesSuggestions = emptyList(),
        needHiddenAbility = false,
        targetMoves = emptyList(),
        targetCostume = false,
        error = "",
      )
    } else {
      state.copy(targetEggGroup = "", error = "")
    }
  }
  fun setTargetEggGroup(group: String) = _uiState.update { it.copy(targetEggGroup = group, error = "") }
  fun setAllowCrossGroup(value: Boolean) = _uiState.update { it.copy(allowCrossGroup = value) }
  fun setEggGroupGender(value: String) = _uiState.update {
    when (value) {
      "M", "F" -> it.copy(lockGender = true, targetGender = value)
      else -> it.copy(lockGender = false, targetGender = "")
    }
  }
  fun setNature(value: String) = _uiState.update { it.copy(nature = value) }
  fun setNatureStrategy(value: String) = _uiState.update { it.copy(natureStrategy = value) }
  fun setIntermediateGenderStrategy(value: String) = _uiState.update { it.copy(intermediateGenderStrategy = value) }

  fun setIv(index: Int, value: String) {
    if (index !in 0..5) return
    val normalized = value.uppercase().take(2)
    _uiState.update { state ->
      state.copy(ivs = state.ivs.toMutableList().also { it[index] = normalized })
    }
  }

  fun setIvPreset(values: List<String>) {
    if (values.size != 6 || values.any { it !in listOf("31", "X") }) return
    _uiState.update { it.copy(ivs = values.toList()) }
  }

  fun setDittoMode(allow: Boolean, convert: Boolean) = _uiState.update {
    it.copy(allowDitto = allow, convertMaternalWithDitto = convert)
  }

  fun setStrategy(value: String) = _uiState.update { it.copy(strategy = value) }
  fun setMinInventoryV(value: Int) {
    if (value in 0..6) _uiState.update { it.copy(minInventoryV = value) }
  }
  fun setMinPurchaseV(value: Int) {
    if (value in 0..6) _uiState.update { it.copy(minPurchaseV = value) }
  }
  fun setAllowLowerDitto(value: Boolean) = _uiState.update { it.copy(allowLowerDitto = value) }
  fun setMaxPurchaseV(value: Int?) {
    if (value != null && value !in 1..6) return
    _uiState.update { it.copy(maxPurchaseV = value) }
  }
  fun setBracePrice(value: String) = _uiState.update { it.copy(bracePrice = value) }
  fun setGenderPrice(value: String) = _uiState.update { it.copy(genderPrice = value) }
  fun setEverstonePrice(value: String) = _uiState.update { it.copy(everstonePrice = value) }
  fun setTargetAlpha(value: Boolean) = _uiState.update { it.copy(targetAlpha = value) }
  fun setAllowDitto(value: Boolean) = _uiState.update { it.copy(allowDitto = value) }
  fun setAllowAlphaMaterials(value: Boolean) = _uiState.update { it.copy(allowAlphaMaterials = value) }
  fun setNeedHiddenAbility(value: Boolean) = _uiState.update { it.copy(needHiddenAbility = value) }
  fun setConvertMaternal(value: Boolean) = _uiState.update { it.copy(convertMaternalWithDitto = value) }
  fun setLockGender(value: Boolean) = _uiState.update { it.copy(lockGender = value) }
  fun setTargetGender(value: String) = _uiState.update { it.copy(targetGender = value) }

  fun generatePlan() {
    val state = _uiState.value
    if (state.isPlanning) return
    val eggGroup = state.targetEggGroup.trim()
    val species = if (eggGroup.isNotBlank()) "${eggGroup}组" else (state.selectedSpecies?.displayName ?: state.speciesQuery.trim())
    if (eggGroup.isBlank() && species.isBlank()) {
      _uiState.update { it.copy(error = "请先输入并选择目标精灵。") }
      return
    }
    val invalidIv = state.ivs.firstOrNull { value ->
      value.isNotBlank() && value.uppercase() != "X" && value.toIntOrNull()?.let { it !in 0..31 } != false
    }
    if (invalidIv != null) {
      _uiState.update { it.copy(error = "个体值只能填写 0–31 或 X。") }
      return
    }
    val pricing = runCatching { state.costSettings() }.getOrElse { fail(it); return }
    if (state.maxPurchaseV != null && state.minPurchaseV > state.maxPurchaseV) {
      _uiState.update { it.copy(error = "补购最低 V 数不能高于补购最高 V 数。请调高上限，或选自动。") }
      return
    }
    val request =
      PlanRequest(
        maxPurchaseV = state.maxPurchaseV ?: state.defaultPurchaseLimit(),
        minInventoryV = state.minInventoryV, minPurchaseV = state.minPurchaseV, allowLowerDitto = state.allowLowerDitto,
        costPricing = pricing,
        species = species,
        targetEggGroup = eggGroup,
        allowCrossGroup = state.allowCrossGroup,
        particleMode = state.particleMode, targetParticles = state.targetParticles,
        targetCostume = if (eggGroup.isNotBlank()) false else state.targetCostume,
        natureStrategy = state.natureStrategy,
        intermediateGenderStrategy = state.intermediateGenderStrategy,
        nature = state.nature.trim(),
        ivs = state.ivs.map { it.ifBlank { "X" } },
        targetAlpha = state.targetAlpha,
        allowDitto = state.allowDitto,
        strategy = state.strategy,
        allowAlphaMaterials = state.allowAlphaMaterials,
        needHiddenAbility = if (eggGroup.isNotBlank()) false else state.needHiddenAbility,
        convertMaternalWithDitto = state.convertMaternalWithDitto,
        lockGender = state.lockGender,
        targetGender = state.targetGender,
        preferredMaterialIds = state.plannerResponse?.plan?.planningOptions?.preferredMaterialIds.orEmpty(),
        excludedIds = (state.previewRequest ?: state.plannerResponse?.plan?.planningOptions)
          ?.takeIf { if (eggGroup.isNotBlank()) it.targetEggGroup == eggGroup else it.species == species }?.excludedIds.orEmpty(),
        targetMoves = if (eggGroup.isNotBlank()) emptyList() else state.targetMoves,
      )
    startPlanning(request)
  }

  private fun startPlanning(request: PlanRequest, afterCompletion: Boolean = false) {
    if (_uiState.value.isPlanning && !afterCompletion) return
    val generation = ++planningGeneration
    val inventoryJson = repository.inventoryJson()
    lastPlanningRequest = request
    _uiState.update { it.copy(isPlanning = true, error = "", message = "", speciesSuggestions = emptyList(),
      pendingResponse = null, planningFailure = null, pendingStep = null,
      previewRequest = request, showingSuggestion = true) }
    planningJob = viewModelScope.launch {
      val response = runCatching {
        withContext(Dispatchers.Default) { plannerBridge.generatePlan(inventoryJson, request) }
      }.getOrElse { throwable ->
        PlannerResponse(error = throwable.message ?: "规划器运行失败")
      }
      if (generation != planningGeneration) return@launch
      planningJob = null
      _uiState.update {
        it.copy(
          isPlanning = false,
          pendingResponse = response.takeIf { result -> result.ok },
          planningFailure = response.takeUnless { result -> result.ok },
          error = if (response.ok) "" else response.error.ifBlank { "没有找到可执行路线。" },
          message = "",
        )
      }
    }
  }

  private fun continuationRequest(saved: PlanRequest) = saved.copy(
    maxPurchaseV = saved.maxPurchaseV ?: maxOf(saved.minPurchaseV, if (saved.targetAlpha) 2 else 1, saved.ivs.count { it == "31" } - 2),
    costPricing = saved.costPricing.copy(requireMarketAvailability = false),
  )

  fun suggestNext() {
    if (_uiState.value.isPlanning) return
    val saved = _uiState.value.plannerResponse?.plan?.planningOptions
    val request = saved?.let(::continuationRequest)
    if (request != null) {
      _uiState.update { it.withRequest(request) }
      startPlanning(request)
    } else generatePlan()
  }

  fun retryPlanning() {
    lastPlanningRequest?.let { startPlanning(it) } ?: suggestNext()
  }

  fun showSuggestion(value: Boolean) = _uiState.update { it.copy(showingSuggestion = value, pendingStep = null) }

  fun excludePreviewMaterial(id: String) {
    val state = _uiState.value
    if (state.isPlanning || !state.showingSuggestion) return
    val plan = state.pendingResponse?.plan ?: return
    val request = state.previewRequest ?: return
    val used = plan.steps.any { it.parentAId == id || it.parentBId == id }
    if (!used || state.inventory.none { it.id == id }) return
    startPlanning(request.copy(excludedIds = request.excludedIds + id))
  }

  fun restorePreviewMaterials() {
    val state = _uiState.value
    if (state.isPlanning || !state.showingSuggestion) return
    val request = state.previewRequest ?: return
    startPlanning(request.copy(excludedIds = emptySet()))
  }

  fun dismissSuggestion() {
    if (_uiState.value.isPlanning) return
    lastPlanningRequest = null
    _uiState.update { it.copy(pendingResponse = null, previewRequest = null,
      showingSuggestion = false, planningFailure = null, error = "") }
  }

  fun activateSuggestion() {
    val state = _uiState.value
    if (state.isPlanning) return
    val response = state.pendingResponse ?: return
    runCatching {
      repository.savePlanSession(SavedPlanSession(response, request = response.plan?.planningOptions))
    }.onSuccess {
      _uiState.update { it.copy(plannerResponse = response, completedChildIds = emptySet(),
        previewRequest = null, showingSuggestion = false,
        pendingResponse = null, canUndo = repository.canUndo, error = "", message = "新路线已启用；点击可执行节点核对并完成。")
        .let { updated -> response.plan?.planningOptions?.let { request -> updated.withRequest(request) } ?: updated } }
    }.onFailure { fail(it) }
  }

  fun toggleStep(step: ExecutionStepRecord) {
    val state = _uiState.value
    if (state.isPlanning || state.showingSuggestion) return
    val activeStep = state.plannerResponse?.plan?.steps?.firstOrNull {
      it.child.id == step.child.id && it.number == step.number
    } ?: return
    if (state.plannerResponse.rulesVersion != BuildConfig.PLANNER_RULES_VERSION) {
      _uiState.update { it.copy(error = "请重新生成并启用路线。") }; return
    }
    if (state.plannerResponse.plan.needsReplan || activeStep.child.id in state.completedChildIds ||
      !state.completedChildIds.containsAll(activeStep.dependencies)) return
    _uiState.update { it.copy(pendingStep = activeStep, completionMotherOptions = emptyList()) }
    if (activeStep.needsMotherSpecies) {
      val resp = state.plannerResponse
      viewModelScope.launch {
        val loaded = runCatching {
          withContext(Dispatchers.Default) { plannerBridge.validMotherSpecies(resp, activeStep.number) }
        }.getOrNull()
        if (loaded != null && loaded.ok && _uiState.value.pendingStep?.number == activeStep.number) {
          _uiState.update { it.copy(completionMotherOptions = loaded.items) }
        }
      }
    }
  }

  fun dismissCompletion() = _uiState.update { it.copy(pendingStep = null, completionMotherOptions = emptyList()) }

  fun openMotherSpeciesPicker(stepNumber: Int, preview: Boolean) {
    val state = _uiState.value
    if (state.isPlanning) return
    val targetResponse = (if (preview) state.pendingResponse else state.plannerResponse) ?: return
    viewModelScope.launch {
      val res = runCatching {
        withContext(Dispatchers.Default) { plannerBridge.validMotherSpecies(targetResponse, stepNumber) }
      }.getOrElse { fail(it); return@launch }
      if (!res.ok) {
        _uiState.update { it.copy(error = res.error.ifBlank { "读取合法母体物种失败" }) }
        return@launch
      }
      _uiState.update { it.copy(motherPickerStep = stepNumber, motherPickerPreview = preview, motherPickerOptions = res.items, error = "") }
    }
  }

  fun dismissMotherSpeciesPicker() = _uiState.update {
    it.copy(motherPickerStep = null, motherPickerOptions = emptyList())
  }

  fun assignMotherSpecies(species: String) {
    val state = _uiState.value
    val stepNumber = state.motherPickerStep ?: return
    val preview = state.motherPickerPreview
    val targetResponse = (if (preview) state.pendingResponse else state.plannerResponse) ?: return
    if (state.isPlanning) return
    _uiState.update { it.copy(isPlanning = true, motherPickerStep = null, motherPickerOptions = emptyList()) }
    viewModelScope.launch {
      runCatching {
        val invJson = repository.inventoryJson()
        val result = withContext(Dispatchers.Default) {
          plannerBridge.assignMotherSpecies(invJson, targetResponse, stepNumber, species)
        }
        check(result.ok) { result.error.ifBlank { "补购母体物种不兼容" } }
        val updated = checkNotNull(result.response)
        if (!preview) {
          withContext(Dispatchers.IO) {
            repository.replace(
              WorkspaceSnapshot(state.inventory, SavedPlanSession(updated, state.completedChildIds, updated.plan?.planningOptions)),
              checkpoint = false, expectedInventory = state.inventory,
            )
          }
        }
        val warningText = if (result.warnings.isNotEmpty()) "；提示：" + result.warnings.joinToString("；") else ""
        _uiState.update {
          it.copy(
            isPlanning = false,
            pendingResponse = if (preview) updated else it.pendingResponse,
            plannerResponse = if (!preview) updated else it.plannerResponse,
            message = "已将步骤 $stepNumber 补购母体确认为 $species，后续路线和费用已重新校验$warningText",
            error = "",
          )
        }
      }.onFailure { fail(it) }
    }
  }

  fun completeStep(gender: String, natureHit: Boolean?, preparationsConfirmed: Boolean = false, actualMotherSpecies: String = "") {
    val state = _uiState.value
    if (state.isPlanning) return
    val step = state.pendingStep ?: return
    val response = state.plannerResponse ?: return
    _uiState.update { it.copy(isPlanning = true, pendingStep = null, completionMotherOptions = emptyList()) }
    viewModelScope.launch {
      runCatching {
        val sourceInventory = repository.inventory.value
        val result = withContext(Dispatchers.Default) {
          plannerBridge.completeStep(
            AppJson.codec.encodeToString(sourceInventory),
            response,
            StepOutcome(step.number, gender, natureHit, preparationsConfirmed, actualMotherSpecies),
          )
        }
        check(result.ok) { result.error }
        val next = checkNotNull(result.response)
        val completed = next.plan?.steps.orEmpty().filter { it.completed }.map { it.child.id }.toSet()
        withContext(Dispatchers.IO) {
          repository.replace(WorkspaceSnapshot(result.inventory, SavedPlanSession(next, completed, next.plan?.planningOptions)),
            expectedInventory = sourceInventory)
        }
        val continuation = next.plan?.takeIf { it.needsReplan }?.planningOptions?.let(::continuationRequest)
        _uiState.update { it.copy(inventory = result.inventory, plannerResponse = next,
          previewRequest = null, showingSuggestion = false,
          completedChildIds = completed, pendingResponse = null, planningFailure = null, isPlanning = continuation != null,
          canUndo = repository.canUndo, message = result.message, error = "") }
        // Save the completed egg first. Suggestion generation must not replace
        // the active route or overwrite the completion's undo checkpoint.
        // Do not expose an idle state between egg completion and its automatic suggestion.
        if (continuation != null) startPlanning(continuation, afterCompletion = true)
        else if (next.plan?.needsReplan == true) suggestNext()
      }.onFailure { fail(it) }
    }
  }

  fun markInProgress() {
    val state = _uiState.value
    val step = state.pendingStep ?: return
    val response = state.plannerResponse ?: return
    val plan = response.plan ?: return
    val updated = response.copy(plan = plan.copy(steps = plan.steps.map {
      if (it.child.id == step.child.id) it.copy(inProgress = !it.inProgress) else it
    }))
    runCatching {
      repository.replace(WorkspaceSnapshot(state.inventory,
        SavedPlanSession(updated, state.completedChildIds, plan.planningOptions)), checkpoint = false, expectedInventory = state.inventory)
      _uiState.update { it.copy(plannerResponse = updated, pendingStep = null,
        message = "孵化中标记仅作备忘，不核销、不解锁上层。") }
    }.onFailure { fail(it) }
  }

  fun undoLastAction() {
    if (_uiState.value.isPlanning) return
    runCatching {
      if (repository.undo()) {
        val session = repository.loadPlanSession()
        _uiState.update { it.copy(inventory = repository.inventory.value,
          plannerResponse = session?.response, completedChildIds = session?.completedChildIds.orEmpty(),
          pendingResponse = null, planningFailure = null, pendingStep = null, canUndo = repository.canUndo,
          previewRequest = null, showingSuggestion = false,
          message = "已恢复上次操作前的库存与路线。", error = "")
          .let { updated -> session?.request?.let { updated.withRequest(it) } ?: updated } }
      }
    }.onFailure { fail(it) }
  }

  fun exportInventory(uri: Uri) {
    if (_uiState.value.isPlanning) return
    viewModelScope.launch {
      runCatching {
        val raw = repository.inventoryJson()
        withContext(Dispatchers.IO) {
          getApplication<Application>().contentResolver.openOutputStream(uri, "wt")?.bufferedWriter(Charsets.UTF_8)?.use { it.write(raw) }
            ?: throw IOException("无法写入所选文件。")
        }
        _uiState.update { it.copy(message = "当前库存已导出，可备份或传回电脑。", error = "") }
      }.onFailure { fail(it) }
    }
  }

  private fun fail(error: Throwable) {
    _uiState.update { it.copy(isPlanning = false, error = error.message ?: "操作失败，原数据保留。", message = "") }
  }

  fun clearMessage() = _uiState.update { it.copy(message = "", error = "") }
}
