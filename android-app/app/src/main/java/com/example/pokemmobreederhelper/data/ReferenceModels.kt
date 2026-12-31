package com.example.pokemmobreederhelper.data

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString

/** Coloured label; colours come from the shared dex_data tables used by the Windows pages. */
@Serializable data class RefChip(val text: String = "", val color: String = "#A8A8B0", val ink: String? = null)
@Serializable data class RefOption(val key: String = "", val label: String = "", val color: String = "#A8A8B0")

@Serializable
data class ReferenceOptions(
  val speciesCount: Int = 0,
  val generations: List<String> = emptyList(),
  val eggGroups: List<String> = emptyList(),
  val types: List<RefOption> = emptyList(),
  val sorts: List<String> = emptyList(),
  val regions: List<String> = emptyList(),
  val seasons: List<String> = emptyList(),
  val periods: List<String> = emptyList(),
  val quantities: List<String> = emptyList(),
  val methods: List<String> = emptyList(),
  val stats: List<RefOption> = emptyList(),
)

@Serializable
data class DexRequest(val query: String = "", val generation: Int = 0, val eggGroup: String = "全部蛋组",
  val ability: String = "", val types: List<String> = emptyList(), val sort: String = "图鉴编号")

/** Filters shared by 群怪分布 and 努力值 (努力值 ignores method). */
@Serializable
data class HordeRequest(val query: String = "", val region: String = "全部地区", val season: String = "全部季节",
  val period: String = "全部时段", val quantity: String = "全部群怪", val method: String = "全部方式")

@Serializable
data class DexCard(val id: Int = 0, val name: String = "", val types: List<RefChip> = emptyList(), val tone: String = "#A8A878",
  val value: Int? = null, val note: String = "", val badge: String = "", val conditions: List<List<String>> = emptyList())

@Serializable data class CardList(val items: List<DexCard> = emptyList(), val count: String = "")

@Serializable data class RefStat(val label: String = "", val value: Int = 0, val color: String = "#A8A8B0")
@Serializable data class RefMatchup(val label: String = "", val types: List<RefChip> = emptyList())
@Serializable data class RefEvolution(val id: Int = 0, val name: String = "", val condition: String = "")
@Serializable data class RefMoves(val label: String = "", val items: List<String> = emptyList())

@Serializable
data class RefPlace(val region: String = "", val regionColor: String = "#A8A8B0", val location: String = "",
  val method: String = "", val methodColor: String = "#A8A8B0", val quantity: String = "", val level: String = "",
  val chances: String = "", val horde: Boolean = false, val conditions: List<List<String>> = emptyList(),
  val companions: List<Int> = emptyList())

@Serializable
data class DexDetail(
  val ok: Boolean = false, val id: Int = 0, val name: String = "", val english: String = "",
  val types: List<RefChip> = emptyList(), val tone: String = "#A8A878", val eggGroups: List<String> = emptyList(),
  val gender: List<Double>? = null, val abilities: String = "", val hidden: String = "", val catchRate: Int = 0,
  val ev: List<RefChip> = emptyList(), val stats: List<RefStat> = emptyList(), val statTotal: Int = 0,
  val matchups: List<RefMatchup> = emptyList(), val evolution: List<List<RefEvolution>> = emptyList(),
  val moves: List<RefMoves> = emptyList(), val wild: List<RefPlace> = emptyList(), val hasHordes: Boolean = false,
)

@Serializable
data class HordeSpeciesDetail(val ok: Boolean = false, val id: Int = 0, val name: String = "", val types: List<RefChip> = emptyList(),
  val tone: String = "#A8A878", val ev: List<RefChip> = emptyList(), val note: String = "", val spots: List<RefPlace> = emptyList())

@Serializable
data class HordeMember(val id: Int = 0, val name: String = "", val types: List<RefChip> = emptyList(), val tone: String = "#A8A878",
  val quantity: String = "", val level: String = "", val ev: List<RefChip> = emptyList(), val highlighted: Boolean = false,
  val conditions: List<List<String>> = emptyList())

@Serializable
data class HordeLocation(val region: String = "", val regionColor: String = "#A8A8B0", val location: String = "",
  val method: String = "", val methodColor: String = "#A8A8B0", val quantity: String = "", val summary: String = "",
  val conditions: List<List<String>> = emptyList(), val members: List<HordeMember> = emptyList())

@Serializable data class HordeLocations(val items: List<HordeLocation> = emptyList(), val count: String = "")

@Serializable data class EffortMember(val id: Int = 0, val name: String = "", val label: String = "")

@Serializable
data class EffortSpot(val region: String = "", val regionColor: String = "#A8A8B0", val location: String = "",
  val method: String = "", val methodColor: String = "#A8A8B0", val best: Int = 0, val lowest: Int = 0,
  val badge: String = "", val conditions: List<List<String>> = emptyList(), val members: List<EffortMember> = emptyList())

@Serializable data class EffortSpots(val items: List<EffortSpot> = emptyList(), val color: String = "#FF5959", val count: String = "")

/** Calls android-app/app/src/main/python/mobile_reference.py (bundled guide.json.gz snapshot). */
class ReferenceBridge(context: Context) {
  private val module by lazy {
    synchronized(PlannerBridge.startupLock) {
      if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
    }
    Python.getInstance().getModule("mobile_reference")
  }
  private inline fun <reified T> call(name: String, vararg args: Any): T =
    AppJson.codec.decodeFromString(module.callAttr(name, *args).toString())

  fun options(): ReferenceOptions = call("reference_options")
  fun dexList(request: DexRequest): CardList = call("dex_list", AppJson.codec.encodeToString(request))
  fun dexDetail(id: Int): DexDetail = call("dex_detail", id)
  fun hordeSpecies(request: HordeRequest): CardList = call("horde_species", AppJson.codec.encodeToString(request))
  fun hordeSpeciesDetail(id: Int, request: HordeRequest): HordeSpeciesDetail =
    call("horde_species_detail", id, AppJson.codec.encodeToString(request))
  fun hordeLocations(request: HordeRequest): HordeLocations = call("horde_locations", AppJson.codec.encodeToString(request))
  fun effortSpots(stat: String, request: HordeRequest): EffortSpots = call("effort_spots", stat, AppJson.codec.encodeToString(request))
}
