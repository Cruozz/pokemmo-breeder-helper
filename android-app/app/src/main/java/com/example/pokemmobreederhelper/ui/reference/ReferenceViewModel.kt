package com.example.pokemmobreederhelper.ui.reference

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.pokemmobreederhelper.data.CardList
import com.example.pokemmobreederhelper.data.DexDetail
import com.example.pokemmobreederhelper.data.DexRequest
import com.example.pokemmobreederhelper.data.EffortSpots
import com.example.pokemmobreederhelper.data.HordeLocations
import com.example.pokemmobreederhelper.data.HordeRequest
import com.example.pokemmobreederhelper.data.HordeSpeciesDetail
import com.example.pokemmobreederhelper.data.ReferenceBridge
import com.example.pokemmobreederhelper.data.ReferenceOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class RefPage(val title: String) { Dex("精灵图鉴"), Hordes("群怪分布"), Effort("努力值") }

data class ReferenceUiState(
  val loading: Boolean = true,
  val error: String = "",
  val options: ReferenceOptions = ReferenceOptions(),
  val page: RefPage = RefPage.Dex,
  val dex: DexRequest = DexRequest(),
  val dexCards: CardList = CardList(),
  val byLocation: Boolean = false,
  val horde: HordeRequest = HordeRequest(),
  val hordeSpecies: CardList = CardList(),
  val hordeLocations: HordeLocations = HordeLocations(),
  val effortStat: String = "hp",
  val effort: HordeRequest = HordeRequest(),
  val effortSpots: EffortSpots = EffortSpots(),
  val dexDetail: DexDetail? = null,
  val hordeDetail: HordeSpeciesDetail? = null,
)

/** The Windows 资料 pages (图鉴 / 群怪分布 / 努力值) on Android; data and rules come from mobile_reference.py. */
@OptIn(ExperimentalCoroutinesApi::class)
class ReferenceViewModel(application: Application) : AndroidViewModel(application) {
  private val bridge = ReferenceBridge(application)
  private val python = Dispatchers.IO.limitedParallelism(1)
  private val _state = MutableStateFlow(ReferenceUiState())
  val state: StateFlow<ReferenceUiState> = _state.asStateFlow()
  private var refreshJob: Job? = null

  init {
    viewModelScope.launch {
      val result = withContext(python) { runCatching { bridge.options() to bridge.dexList(DexRequest()) } }
      result.onSuccess { (options, cards) -> _state.update { it.copy(loading = false, options = options, dexCards = cards) } }
        .onFailure { error -> _state.update { it.copy(loading = false, error = "本地资料读取失败：${error.message}。库存与孵蛋功能不受影响。") } }
    }
  }

  fun selectPage(page: RefPage) {
    _state.update { it.copy(page = page) }
    refresh(0)
  }

  fun updateDex(request: DexRequest, debounce: Boolean = false) {
    _state.update { it.copy(dex = request) }
    refresh(if (debounce) 220 else 0)
  }

  fun updateHorde(request: HordeRequest, debounce: Boolean = false) {
    _state.update { it.copy(horde = request) }
    refresh(if (debounce) 220 else 0)
  }

  fun setByLocation(value: Boolean) {
    _state.update { it.copy(byLocation = value) }
    refresh(0)
  }

  fun setEffortStat(stat: String) {
    _state.update { it.copy(effortStat = stat) }
    refresh(0)
  }

  fun updateEffort(request: HordeRequest, debounce: Boolean = false) {
    _state.update { it.copy(effort = request) }
    refresh(if (debounce) 220 else 0)
  }

  private fun refresh(delayMs: Long) {
    refreshJob?.cancel()
    refreshJob = viewModelScope.launch {
      if (delayMs > 0) delay(delayMs)
      val current = _state.value
      if (current.loading || current.error.isNotEmpty()) return@launch
      val result: Result<(ReferenceUiState) -> ReferenceUiState> = withContext(python) {
        runCatching {
          when {
            current.page == RefPage.Dex -> {
              val cards = bridge.dexList(current.dex)
              val apply: (ReferenceUiState) -> ReferenceUiState = { it.copy(dexCards = cards) }
              apply
            }
            current.page == RefPage.Effort -> {
              val spots = bridge.effortSpots(current.effortStat, current.effort)
              val apply: (ReferenceUiState) -> ReferenceUiState = { it.copy(effortSpots = spots) }
              apply
            }
            current.byLocation -> {
              val locations = bridge.hordeLocations(current.horde)
              val apply: (ReferenceUiState) -> ReferenceUiState = { it.copy(hordeLocations = locations) }
              apply
            }
            else -> {
              val species = bridge.hordeSpecies(current.horde)
              val apply: (ReferenceUiState) -> ReferenceUiState = { it.copy(hordeSpecies = species) }
              apply
            }
          }
        }
      }
      result.onSuccess { apply -> _state.update(apply) }
    }
  }

  fun openDex(id: Int) {
    viewModelScope.launch {
      val detail = withContext(python) { runCatching { bridge.dexDetail(id) }.getOrNull() }
      if (detail?.ok == true) _state.update { it.copy(dexDetail = detail, hordeDetail = null) }
    }
  }

  /** Neighbour in the current dex list (wraps), like the ◀ ▶ buttons on Windows. */
  fun stepDex(offset: Int) {
    val items = _state.value.dexCards.items
    val index = items.indexOfFirst { it.id == _state.value.dexDetail?.id }
    if (index >= 0 && items.size > 1) openDex(items[(index + offset + items.size) % items.size].id)
  }

  fun openHordeSpecies(id: Int) {
    viewModelScope.launch {
      val request = _state.value.horde
      val detail = withContext(python) { runCatching { bridge.hordeSpeciesDetail(id, request) }.getOrNull() }
      if (detail?.ok == true) _state.update { it.copy(hordeDetail = detail, dexDetail = null) }
    }
  }

  /** 查看群怪分布 from the Pokédex: clear the horde filters and open that species. */
  fun showHordesOf(id: Int) {
    _state.update { it.copy(page = RefPage.Hordes, byLocation = false, horde = HordeRequest(), dexDetail = null) }
    refresh(0)
    openHordeSpecies(id)
  }

  /** 查看精灵图鉴 from a horde or EV card. */
  fun showDexOf(id: Int) = openDex(id)

  fun closeDetail() = _state.update { it.copy(dexDetail = null, hordeDetail = null) }

  fun resetFilters() {
    _state.update {
      when (it.page) {
        RefPage.Dex -> it.copy(dex = DexRequest())
        RefPage.Hordes -> it.copy(horde = HordeRequest())
        RefPage.Effort -> it.copy(effort = HordeRequest())
      }
    }
    refresh(0)
  }
}
