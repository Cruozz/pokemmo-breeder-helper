package com.example.pokemmobreederhelper.ui.reference

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuAnchorType
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.res.imageResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.graphics.toColorInt
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.pokemmobreederhelper.R
import com.example.pokemmobreederhelper.data.DexCard
import com.example.pokemmobreederhelper.data.DexDetail
import com.example.pokemmobreederhelper.data.EffortSpot
import com.example.pokemmobreederhelper.data.GameClock
import com.example.pokemmobreederhelper.data.HordeLocation
import com.example.pokemmobreederhelper.data.HordeRequest
import com.example.pokemmobreederhelper.data.HordeSpeciesDetail
import com.example.pokemmobreederhelper.data.RefChip
import com.example.pokemmobreederhelper.data.RefPlace
import com.example.pokemmobreederhelper.theme.PixelFrame
import com.example.pokemmobreederhelper.theme.PixelInfoSoft
import com.example.pokemmobreederhelper.theme.PixelInkBlue
import com.example.pokemmobreederhelper.theme.PixelMuted
import com.example.pokemmobreederhelper.theme.PixelSelected
import com.example.pokemmobreederhelper.theme.PixelSurface
import com.example.pokemmobreederhelper.theme.PixelYellow
import kotlinx.coroutines.delay

private val PERIOD_COLORS = mapOf("清晨" to Color(0xFFF8A858), "白天" to Color(0xFFF8D030), "夜晚" to Color(0xFF6870C8))
private val PERIOD_SHORT = mapOf("清晨" to "晨", "白天" to "昼", "夜晚" to "夜")
private val NOW_RING = Color(0xFFD83020)
private val UNLIT = Color(0xFFF0F0F4)
private val CAN_MEET = Color(0xFF206838)
private val GENDER = listOf(Color(0xFF4078C8), Color(0xFFE8458B))

/** One decoded sprite atlas for the whole page (imageResource would decode it again in every card). */
private val LocalAtlas = staticCompositionLocalOf<ImageBitmap?> { null }

private fun hex(value: String?): Color = runCatching { Color(value!!.toColorInt()) }.getOrDefault(Color(0xFFA8A8B0))

@Composable
internal fun ReferenceScreen(vm: ReferenceViewModel) {
  val state by vm.state.collectAsStateWithLifecycle()
  var clock by remember { mutableStateOf(GameClock.at()) }
  LaunchedEffect(Unit) { while (true) { delay(15_000); clock = GameClock.at() } }  // one game minute
  val atlas = ImageBitmap.imageResource(R.drawable.pokemon_atlas)
  CompositionLocalProvider(LocalAtlas provides atlas) {
    Column(Modifier.fillMaxSize()) {
      ClockBanner(clock)
      Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        RefPage.entries.forEach { page ->
          FilterChip(selected = state.page == page, onClick = { vm.selectPage(page) }, label = { Text(page.title) },
            modifier = Modifier.heightIn(min = 44.dp))
        }
      }
      when {
        state.loading -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
          Column(horizontalAlignment = Alignment.CenterHorizontally) { CircularProgressIndicator(); Spacer(Modifier.height(8.dp)); Text("正在读取本地查询资料…") }
        }
        state.error.isNotEmpty() -> Text(state.error, Modifier.padding(16.dp), color = MaterialTheme.colorScheme.error)
        state.page == RefPage.Dex -> DexPage(state, vm)
        state.page == RefPage.Hordes -> HordePage(state, vm, clock.key)
        else -> EffortPage(state, vm, clock.key)
      }
    }
    state.dexDetail?.let { DexDetailDialog(it, clock.key, vm) }
    state.hordeDetail?.let { HordeDetailDialog(it, clock.key, vm) }
  }
}

@Composable
private fun ClockBanner(clock: GameClock) {
  Surface(color = PixelInfoSoft, modifier = Modifier.fillMaxWidth().padding(12.dp, 8.dp).border(2.dp, PixelFrame)) {
    Column(Modifier.padding(10.dp, 6.dp)) {
      Text(clock.summary(), style = MaterialTheme.typography.titleSmall, color = PixelInkBlue)
      Text("按服务器 UTC 时间推算（现实 1 小时＝游戏 4 小时，季节按月轮换；闪光大赛等活动期间季节可能加快）。小方格里红框是现在，灰掉的卡片现在遇不到。",
        style = MaterialTheme.typography.bodySmall, color = PixelMuted)
    }
  }
}

// ---------------------------------------------------------------- shared pieces
@Composable
internal fun Sprite(id: Int, size: Dp, modifier: Modifier = Modifier, tone: String? = null) {
  val atlas = LocalAtlas.current
  Box(modifier.size(size), contentAlignment = Alignment.Center) {
    if (tone != null) Box(Modifier.size(size * 0.82f).background(hex(tone).copy(alpha = 0.22f), CircleShape))
    Canvas(Modifier.size(size)) {
      if (atlas != null && id in 1..649) {
        drawImage(atlas, srcOffset = IntOffset((id - 1) % 16 * 96, (id - 1) / 16 * 96), srcSize = IntSize(96, 96),
          dstSize = IntSize(this.size.width.toInt(), this.size.height.toInt()), filterQuality = FilterQuality.None)
      }
    }
  }
}

@Composable
private fun Chip(chip: RefChip, modifier: Modifier = Modifier) {
  val background = hex(chip.color)
  val ink = chip.ink?.let(::hex) ?: if (background.luminance() > 0.55f) PixelFrame else Color.White
  Text(chip.text, modifier.background(background).border(1.dp, PixelFrame.copy(alpha = 0.6f)).padding(horizontal = 5.dp, vertical = 1.dp),
    color = ink, style = MaterialTheme.typography.labelSmall, maxLines = 1)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Chips(chips: List<RefChip>, empty: String = "") {
  if (chips.isEmpty()) { if (empty.isNotEmpty()) Text(empty, style = MaterialTheme.typography.bodySmall, color = PixelMuted); return }
  FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) { chips.forEach { Chip(it) } }
}

/** Seasons across, 晨/昼/夜 down — the same 4×3 grid as Windows; the red frame is the current season and time. */
@Composable
private fun ConditionGrid(conditions: List<List<String>>, now: List<String>) {
  val lit = conditions.toSet()
  Column(Modifier.semantics { contentDescription = "出现季节与时段" }) {
    Row {
      Spacer(Modifier.width(14.dp))
      GameClock.SEASONS.forEach { Text(it, Modifier.width(13.dp), fontSize = 9.sp, color = PixelMuted, maxLines = 1) }
    }
    GameClock.PERIODS.forEach { (period, _) ->
      Row(verticalAlignment = Alignment.CenterVertically) {
        Text(PERIOD_SHORT.getValue(period), Modifier.width(14.dp), fontSize = 9.sp, color = PixelMuted)
        GameClock.SEASONS.forEach { season ->
          val key = listOf(season, period)
          Box(Modifier.padding(1.dp).size(11.dp)
            .background(if (key in lit) PERIOD_COLORS.getValue(period) else UNLIT)
            .border(if (key == now) 2.dp else 1.dp, if (key == now) NOW_RING else PixelFrame.copy(alpha = 0.35f)))
        }
      }
    }
  }
}

@Composable
private fun NowMark(conditions: List<List<String>>, now: List<String>, short: Boolean = false) {
  if (conditions.isEmpty()) return
  val hint = GameClock.unavailableHint(conditions, now)
  val text = if (hint.isEmpty()) "现在可遇" else if (short) "现在遇不到" else "现在遇不到 · $hint"
  Text(text, Modifier.border(1.dp, if (hint.isEmpty()) CAN_MEET else NOW_RING).padding(horizontal = 4.dp),
    color = if (hint.isEmpty()) CAN_MEET else NOW_RING, style = MaterialTheme.typography.labelSmall, maxLines = 1)
}

/** Pixel window; cards that cannot be met right now are greyed like on Windows. */
@Composable
private fun PixelCard(modifier: Modifier = Modifier, accent: Color? = null, selected: Boolean = false, dimmed: Boolean = false,
                      onClick: (() -> Unit)? = null, content: @Composable () -> Unit) {
  OutlinedCard(
    modifier = modifier.then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier),
    shape = RectangleShape, border = BorderStroke(2.dp, PixelFrame),
    colors = androidx.compose.material3.CardDefaults.outlinedCardColors(containerColor = if (selected) PixelSelected else PixelSurface),
  ) {
    Box {
      Box(Modifier
        .drawBehind { if (accent != null) drawRect(accent, size = Size(5.dp.toPx(), size.height)) }
        .padding(start = if (accent != null) 13.dp else 8.dp, top = 8.dp, end = 8.dp, bottom = 8.dp)) { content() }
      if (dimmed) Box(Modifier.matchParentSize().background(Color(0x96F0F0F4)))
    }
  }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Dropdown(label: String, value: String, options: List<String>, onSelect: (String) -> Unit, modifier: Modifier = Modifier) {
  var expanded by rememberSaveable { mutableStateOf(false) }
  ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = it }, modifier = modifier) {
    OutlinedTextField(value = value, onValueChange = {}, readOnly = true, singleLine = true, label = { Text(label) },
      trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) }, textStyle = MaterialTheme.typography.bodyMedium,
      modifier = Modifier.menuAnchor(ExposedDropdownMenuAnchorType.PrimaryNotEditable).widthIn(min = 120.dp, max = 168.dp))
    ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
      options.forEach { option -> DropdownMenuItem(text = { Text(option) }, onClick = { onSelect(option); expanded = false }) }
    }
  }
}

@Composable
private fun SearchRow(query: String, placeholder: String, count: String, filtersOpen: Boolean, onQuery: (String) -> Unit, onToggle: () -> Unit) {
  Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
    OutlinedTextField(value = query, onValueChange = onQuery, singleLine = true, placeholder = { Text(placeholder) },
      modifier = Modifier.weight(1f))
    Spacer(Modifier.width(6.dp))
    OutlinedButton(onClick = onToggle, modifier = Modifier.heightIn(min = 48.dp)) { Text(if (filtersOpen) "收起" else "筛选") }
  }
  Text(count, Modifier.padding(horizontal = 14.dp), style = MaterialTheme.typography.labelMedium, color = PixelMuted)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun HordeFilters(request: HordeRequest, state: ReferenceUiState, withMethod: Boolean, onChange: (HordeRequest) -> Unit, onReset: () -> Unit) {
  val o = state.options
  FlowRow(Modifier.padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Dropdown("地区", request.region, o.regions, { onChange(request.copy(region = it)) })
    Dropdown("季节", request.season, o.seasons, { onChange(request.copy(season = it)) })
    Dropdown("时段", request.period, o.periods, { onChange(request.copy(period = it)) })
    Dropdown("数量", request.quantity, o.quantities, { onChange(request.copy(quantity = it)) })
    if (withMethod) Dropdown("方式", request.method, o.methods, { onChange(request.copy(method = it)) })
    TextButton(onClick = onReset, modifier = Modifier.heightIn(min = 48.dp)) { Text("清空筛选") }
  }
}

@Composable
private fun SpeciesCard(card: DexCard, now: List<String>?, onClick: () -> Unit) {
  val hint = if (now != null && card.conditions.isNotEmpty()) GameClock.unavailableHint(card.conditions, now) else ""
  PixelCard(Modifier.fillMaxWidth(), dimmed = hint.isNotEmpty(), onClick = onClick) {
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
      Box {
        Sprite(card.id, 64.dp, tone = card.tone)
        if (card.badge.isNotEmpty()) Chip(RefChip(card.badge, "#F8C030", "#283040"), Modifier.align(Alignment.TopEnd))
      }
      Text("No.%03d".format(card.id), style = MaterialTheme.typography.labelSmall, color = PixelMuted)
      Text(card.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
      Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) { card.types.forEach { Chip(it) } }
      val extra = listOfNotNull(card.value?.toString(), card.note.takeIf { it.isNotEmpty() }).joinToString(" · ")
      if (extra.isNotEmpty()) Text(extra, style = MaterialTheme.typography.labelSmall, color = PixelInkBlue)
      if (now != null) NowMark(card.conditions, now, short = true)
    }
  }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlaceCard(place: RefPlace, now: List<String>, onCompanion: ((Int) -> Unit)? = null) {
  val hint = GameClock.unavailableHint(place.conditions, now)
  PixelCard(Modifier.fillMaxWidth(), accent = hex(place.regionColor), dimmed = hint.isNotEmpty()) {
    Row(Modifier.fillMaxWidth()) {
      Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
          Chip(RefChip(place.region, place.regionColor)); Spacer(Modifier.width(6.dp))
          Text(place.location, style = MaterialTheme.typography.titleSmall)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
          Chip(RefChip(place.method, place.methodColor))
          if (place.quantity.isNotEmpty()) Chip(RefChip(place.quantity, if (place.horde || place.quantity.startsWith("×")) "#F8C030" else "#E4E4EC", "#283040"))
          Text(place.level, style = MaterialTheme.typography.labelMedium, color = PixelInkBlue)
        }
        if (place.chances.isNotEmpty()) Text(place.chances, style = MaterialTheme.typography.bodySmall, color = PixelMuted)
        NowMark(place.conditions, now)
        if (place.companions.isNotEmpty() && onCompanion != null) {
          FlowRow(verticalArrangement = Arrangement.Center, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            Text("同群", Modifier.align(Alignment.CenterVertically), style = MaterialTheme.typography.labelSmall, color = PixelMuted)
            place.companions.forEach { id -> Sprite(id, 40.dp, modifier = Modifier.clickable { onCompanion(id) }) }
          }
        }
      }
      ConditionGrid(place.conditions, now)
    }
  }
}

@Composable
private fun DetailFrame(title: String, onClose: () -> Unit, content: @Composable () -> Unit) {
  Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
      Column {
        Row(Modifier.fillMaxWidth().background(com.example.pokemmobreederhelper.theme.PixelTitleBar).padding(horizontal = 12.dp, vertical = 4.dp),
          verticalAlignment = Alignment.CenterVertically) {
          Text(title, Modifier.weight(1f), color = Color.White, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
          TextButton(onClick = onClose, modifier = Modifier.heightIn(min = 48.dp)) { Text("关闭", color = Color.White) }
        }
        content()
      }
    }
  }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
  PixelCard(Modifier.fillMaxWidth()) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
      Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(9.dp).background(com.example.pokemmobreederhelper.theme.PixelAccent)); Spacer(Modifier.width(6.dp))
        Text(title, style = MaterialTheme.typography.titleSmall, color = PixelMuted)
      }
      content()
    }
  }
}

// ---------------------------------------------------------------- 精灵图鉴
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DexPage(state: ReferenceUiState, vm: ReferenceViewModel) {
  var filters by rememberSaveable { mutableStateOf(false) }
  val request = state.dex
  SearchRow(request.query, "搜索中文名、英文名或编号", state.dexCards.count, filters,
    { vm.updateDex(request.copy(query = it), debounce = true) }, { filters = !filters })
  if (filters) {
    FlowRow(Modifier.padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
      Dropdown("世代", state.options.generations.getOrElse(request.generation) { "全部世代" }, state.options.generations,
        { vm.updateDex(request.copy(generation = state.options.generations.indexOf(it).coerceAtLeast(0))) })
      Dropdown("蛋组", request.eggGroup, state.options.eggGroups, { vm.updateDex(request.copy(eggGroup = it)) })
      Dropdown("排序", request.sort, state.options.sorts, { vm.updateDex(request.copy(sort = it)) })
      OutlinedTextField(request.ability, { vm.updateDex(request.copy(ability = it), debounce = true) }, singleLine = true,
        label = { Text("特性关键词") }, modifier = Modifier.widthIn(min = 120.dp, max = 168.dp))
      TextButton(onClick = vm::resetFilters, modifier = Modifier.heightIn(min = 48.dp)) { Text("清空筛选") }
    }
    FlowRow(Modifier.padding(12.dp, 4.dp), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
      state.options.types.forEach { type ->
        val on = type.key in request.types
        FilterChip(selected = on, label = { Text(type.label) },
          colors = FilterChipDefaults.filterChipColors(selectedContainerColor = hex(type.color), selectedLabelColor = Color.White),
          onClick = { vm.updateDex(request.copy(types = if (on) request.types - type.key else (request.types + type.key).takeLast(2))) })
      }
    }
  }
  if (state.dexCards.items.isEmpty()) Text("没有符合条件的精灵；试试清空关键词或属性。", Modifier.padding(16.dp), color = PixelMuted)
  LazyVerticalGrid(GridCells.Adaptive(104.dp), contentPadding = PaddingValues(12.dp), modifier = Modifier.fillMaxSize(),
    horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
    items(state.dexCards.items, key = { it.id }) { card -> SpeciesCard(card, null) { vm.openDex(card.id) } }
  }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DexDetailDialog(detail: DexDetail, now: List<String>, vm: ReferenceViewModel) {
  var moveTab by rememberSaveable(detail.id) { mutableStateOf(0) }
  DetailFrame("No.%03d %s".format(detail.id, detail.name), vm::closeDetail) {
    LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
      item {
        PixelCard(Modifier.fillMaxWidth()) {
          Column {
            Row(Modifier.fillMaxWidth()) {
              TextButton(onClick = { vm.stepDex(-1) }, modifier = Modifier.heightIn(min = 44.dp)) { Text("◀ 上一只") }
              Spacer(Modifier.weight(1f))
              TextButton(onClick = { vm.stepDex(1) }, modifier = Modifier.heightIn(min = 44.dp)) { Text("下一只 ▶") }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
              Sprite(detail.id, 120.dp, tone = detail.tone)
              Spacer(Modifier.width(10.dp))
              Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("No.%03d".format(detail.id), color = PixelMuted, style = MaterialTheme.typography.labelMedium)
                Text(detail.name, style = MaterialTheme.typography.headlineSmall)
                if (detail.english.isNotEmpty()) Text(detail.english, color = PixelMuted, style = MaterialTheme.typography.bodySmall)
                Chips(detail.types)
                OutlinedButton(onClick = { vm.showHordesOf(detail.id) }, enabled = detail.hasHordes, modifier = Modifier.heightIn(min = 44.dp)) {
                  Text(if (detail.hasHordes) "查看群怪分布" else "没有群怪记录")
                }
              }
            }
          }
        }
      }
      item {
        Section("基本资料") {
          Field("蛋组") { Chips(detail.eggGroups.map { RefChip(it, "#D8E0F0", "#283850") }) }
          Field("性别") { GenderBar(detail.gender) }
          Field("特性") { Text(detail.abilities) }
          Field("隐藏特性") { Text(detail.hidden) }
          Field("捕获度") { Text(detail.catchRate.toString()) }
          Field("击倒努力值") { Chips(detail.ev, "无") }
        }
      }
      item {
        Section("种族值 · 合计 ${detail.statTotal}") {
          detail.stats.forEach { stat ->
            Row(verticalAlignment = Alignment.CenterVertically) {
              Text(stat.label, Modifier.width(40.dp), style = MaterialTheme.typography.labelMedium)
              Text(stat.value.toString(), Modifier.width(34.dp), style = MaterialTheme.typography.labelMedium)
              Box(Modifier.weight(1f).height(10.dp).background(Color(0xFF506070)).border(1.dp, PixelFrame)) {
                Box(Modifier.fillMaxWidth((stat.value / 255f).coerceIn(0f, 1f)).fillMaxHeight().background(hex(stat.color)))
              }
            }
          }
        }
      }
      if (detail.matchups.isNotEmpty()) item {
        Section("属性相性") {
          detail.matchups.forEach { group -> Field(group.label) { Chips(group.types) } }
          Text("受到攻击时的属性倍率（第五世代相性，无妖精属性）；未计入漂浮、引火等特性。", style = MaterialTheme.typography.bodySmall, color = PixelMuted)
        }
      }
      if (detail.evolution.size > 1) item {
        Section("进化") {
          detail.evolution.forEachIndexed { index, stage ->
            if (index > 0) Text("▼", Modifier.fillMaxWidth(), color = PixelMuted, style = MaterialTheme.typography.labelSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
              stage.forEach { node ->
                Column(Modifier.widthIn(min = 76.dp, max = 120.dp).clickable { vm.openDex(node.id) }
                  .then(if (node.id == detail.id) Modifier.border(2.dp, com.example.pokemmobreederhelper.theme.PixelAccent) else Modifier).padding(4.dp),
                  horizontalAlignment = Alignment.CenterHorizontally) {
                  Sprite(node.id, 52.dp)
                  Text(node.name, style = MaterialTheme.typography.labelMedium, maxLines = 1)
                  if (node.condition.isNotEmpty()) Text(node.condition, style = MaterialTheme.typography.labelSmall, color = PixelInkBlue)
                }
              }
            }
          }
        }
      }
      item {
        Section("招式") {
          FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            detail.moves.forEachIndexed { index, group ->
              FilterChip(selected = moveTab == index, onClick = { moveTab = index }, label = { Text("${group.label} ${group.items.size}") })
            }
          }
          val group = detail.moves.getOrNull(moveTab)
          Chips(group?.items.orEmpty().map { RefChip(it, if (group?.label == "升级") "#E8F0FF" else "#F4F4F8", "#283040") },
            "没有${group?.label.orEmpty()}招式记录")
        }
      }
      item { Section("野外分布") { if (detail.wild.isEmpty()) Text("暂无普通野外遭遇记录；不代表无法通过其他方式获取。", color = PixelMuted) } }
      items(detail.wild) { PlaceCard(it, now) }
    }
  }
}

@Composable
private fun Field(label: String, content: @Composable () -> Unit) {
  Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
    Text(label, Modifier.width(78.dp), style = MaterialTheme.typography.labelMedium, color = PixelMuted)
    Box(Modifier.weight(1f)) { content() }
  }
}

@Composable
private fun GenderBar(split: List<Double>?) {
  if (split == null || split.size < 2) { Text("无性别"); return }
  Column {
    Row(Modifier.fillMaxWidth().height(10.dp).border(1.dp, PixelFrame)) {
      if (split[0] > 0) Box(Modifier.weight(split[0].toFloat()).fillMaxHeight().background(GENDER[0]))
      if (split[1] > 0) Box(Modifier.weight(split[1].toFloat()).fillMaxHeight().background(GENDER[1]))
    }
    Text("♂ ${split[0]}% · ♀ ${split[1]}%", style = MaterialTheme.typography.labelSmall)
  }
}

// ---------------------------------------------------------------- 群怪分布
@Composable
private fun HordePage(state: ReferenceUiState, vm: ReferenceViewModel, now: List<String>) {
  var filters by rememberSaveable { mutableStateOf(false) }
  var expanded by rememberSaveable { mutableStateOf("") }
  Row(Modifier.padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
    FilterChip(selected = !state.byLocation, onClick = { vm.setByLocation(false) }, label = { Text("按精灵") })
    FilterChip(selected = state.byLocation, onClick = { vm.setByLocation(true) }, label = { Text("按地点") })
  }
  SearchRow(state.horde.query, "搜索精灵或地点", if (state.byLocation) state.hordeLocations.count else state.hordeSpecies.count, filters,
    { vm.updateHorde(state.horde.copy(query = it), debounce = true) }, { filters = !filters })
  if (filters) {
    HordeFilters(state.horde, state, withMethod = true, onChange = vm::updateHorde, onReset = vm::resetFilters)
    Text("小方格：横向春夏秋冬、纵向清晨／白天／夜晚，亮格表示会出现。", Modifier.padding(horizontal = 14.dp),
      style = MaterialTheme.typography.bodySmall, color = PixelMuted)
  }
  if (!state.byLocation) {
    if (state.hordeSpecies.items.isEmpty()) Text("没有符合条件的群怪；试试清空关键词或放宽季节、时段。", Modifier.padding(16.dp), color = PixelMuted)
    LazyVerticalGrid(GridCells.Adaptive(104.dp), contentPadding = PaddingValues(12.dp), modifier = Modifier.fillMaxSize(),
      horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
      items(state.hordeSpecies.items, key = { it.id }) { card -> SpeciesCard(card, now) { vm.openHordeSpecies(card.id) } }
    }
  } else {
    if (state.hordeLocations.items.isEmpty()) Text("没有符合条件的群怪地点；试试清空关键词或放宽季节、时段。", Modifier.padding(16.dp), color = PixelMuted)
    LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxSize()) {
      items(state.hordeLocations.items, key = { it.region + "|" + it.location + "|" + it.method }) { spot ->
        val id = spot.region + "|" + spot.location + "|" + spot.method
        LocationCard(spot, now, expanded == id, { expanded = if (expanded == id) "" else id }, vm::openHordeSpecies)
      }
    }
  }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LocationCard(spot: HordeLocation, now: List<String>, expanded: Boolean, onToggle: () -> Unit, onMember: (Int) -> Unit) {
  val hint = GameClock.unavailableHint(spot.conditions, now)
  PixelCard(Modifier.fillMaxWidth(), accent = hex(spot.regionColor), selected = expanded, dimmed = hint.isNotEmpty() && !expanded, onClick = onToggle) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
      Row(verticalAlignment = Alignment.CenterVertically) {
        Chip(RefChip(spot.region, spot.regionColor)); Spacer(Modifier.width(6.dp))
        Text(spot.location, style = MaterialTheme.typography.titleSmall)
      }
      FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Chip(RefChip(spot.method, spot.methodColor)); Chip(RefChip(spot.quantity, "#F8C030", "#283040"))
        Text("${spot.members.size} 种群怪", style = MaterialTheme.typography.labelMedium, color = PixelMuted)
        NowMark(spot.conditions, now)
      }
      if (!expanded) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(2.dp)) { spot.members.forEach { Sprite(it.id, 36.dp) } }
      } else {
        Chip(RefChip(spot.summary, "#E4E4EC", "#283040"))
        Text("每张卡片是一种会成群出现的精灵，努力值按整群计算；点精灵查看它的所有群怪地点。", style = MaterialTheme.typography.bodySmall, color = PixelMuted)
        spot.members.forEach { member ->
          val memberHint = GameClock.unavailableHint(member.conditions, now)
          PixelCard(Modifier.fillMaxWidth(), accent = if (member.highlighted) PixelYellow else null, dimmed = memberHint.isNotEmpty(),
            onClick = { onMember(member.id) }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
              Sprite(member.id, 52.dp, tone = member.tone)
              Column(Modifier.weight(1f).padding(start = 6.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                  Text(member.name, style = MaterialTheme.typography.titleSmall); Spacer(Modifier.width(4.dp))
                  member.types.forEach { Chip(it, Modifier.padding(end = 2.dp)) }
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(3.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                  Chip(RefChip(member.quantity, "#F8C030", "#283040")); member.ev.forEach { Chip(it) }
                  Text(member.level, style = MaterialTheme.typography.labelMedium, color = PixelInkBlue)
                }
                NowMark(member.conditions, now)
              }
              ConditionGrid(member.conditions, now)
            }
          }
        }
      }
    }
  }
}

@Composable
private fun HordeDetailDialog(detail: HordeSpeciesDetail, now: List<String>, vm: ReferenceViewModel) {
  DetailFrame("No.%03d %s · 群怪地点".format(detail.id, detail.name), vm::closeDetail) {
    LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
      item {
        PixelCard(Modifier.fillMaxWidth()) {
          Row(verticalAlignment = Alignment.CenterVertically) {
            Sprite(detail.id, 96.dp, tone = detail.tone)
            Spacer(Modifier.width(8.dp))
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
              Text("No.%03d %s".format(detail.id, detail.name), style = MaterialTheme.typography.titleMedium)
              Chips(detail.types)
              Chips(detail.ev)
              OutlinedButton(onClick = { vm.showDexOf(detail.id) }, modifier = Modifier.heightIn(min = 44.dp)) { Text("查看精灵图鉴") }
            }
          }
        }
      }
      item { Text(detail.note, style = MaterialTheme.typography.bodySmall, color = PixelMuted) }
      items(detail.spots) { PlaceCard(it, now, onCompanion = vm::openHordeSpecies) }
    }
  }
}

// ---------------------------------------------------------------- 努力值
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EffortPage(state: ReferenceUiState, vm: ReferenceViewModel, now: List<String>) {
  var filters by rememberSaveable { mutableStateOf(false) }
  Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
    state.options.stats.forEach { stat ->
      FilterChip(selected = state.effortStat == stat.key, onClick = { vm.setEffortStat(stat.key) }, label = { Text(stat.label) },
        colors = FilterChipDefaults.filterChipColors(selectedContainerColor = hex(stat.color), selectedLabelColor = PixelFrame),
        modifier = Modifier.heightIn(min = 44.dp))
    }
  }
  SearchRow(state.effort.query, "搜索精灵或地点", state.effortSpots.count, filters,
    { vm.updateEffort(state.effort.copy(query = it), debounce = true) }, { filters = !filters })
  if (filters) HordeFilters(state.effort, state, withMethod = false, onChange = vm::updateEffort, onReset = vm::resetFilters)
  Text("纯点：亮格对应的季节／时段里，这个地点所有群怪都只给这一项努力值。按每群可得努力值从高到低排列；点精灵查看图鉴。",
    Modifier.padding(horizontal = 14.dp), style = MaterialTheme.typography.bodySmall, color = PixelMuted)
  val label = state.options.stats.firstOrNull { it.key == state.effortStat }?.label.orEmpty()
  if (state.effortSpots.items.isEmpty()) Text("没有符合条件的纯点；请清空关键词或放宽地区、季节、时段筛选。", Modifier.padding(16.dp), color = PixelMuted)
  LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxSize()) {
    items(state.effortSpots.items) { spot -> EffortCard(spot, hex(state.effortSpots.color), label, now, vm::showDexOf) }
  }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EffortCard(spot: EffortSpot, color: Color, stat: String, now: List<String>, onMember: (Int) -> Unit) {
  val hint = GameClock.unavailableHint(spot.conditions, now)
  PixelCard(Modifier.fillMaxWidth(), dimmed = hint.isNotEmpty()) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
      Row {
        Column(Modifier.width(72.dp).background(color).border(2.dp, PixelFrame).padding(4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
          Text("+${spot.best}", style = MaterialTheme.typography.headlineSmall, color = PixelFrame, fontWeight = FontWeight.Bold)
          Text(spot.badge.ifEmpty { "$stat/群" }, style = MaterialTheme.typography.labelSmall, color = PixelFrame, maxLines = 1)
        }
        Column(Modifier.weight(1f).padding(horizontal = 8.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
          FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) { Chip(RefChip(spot.region, spot.regionColor)); Chip(RefChip(spot.method, spot.methodColor)) }
          Text(spot.location, style = MaterialTheme.typography.titleSmall)
          NowMark(spot.conditions, now)
        }
        ConditionGrid(spot.conditions, now)
      }
      FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        spot.members.forEach { member ->
          Row(Modifier.clickable { onMember(member.id) }.padding(2.dp), verticalAlignment = Alignment.CenterVertically) {
            Sprite(member.id, 40.dp)
            Column {
              Text(member.name, style = MaterialTheme.typography.labelLarge)
              Text(member.label, style = MaterialTheme.typography.labelSmall, color = PixelInkBlue)
            }
          }
        }
      }
    }
  }
}
