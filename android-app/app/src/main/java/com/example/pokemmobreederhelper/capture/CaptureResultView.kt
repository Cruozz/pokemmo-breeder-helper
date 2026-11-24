package com.example.pokemmobreederhelper.capture

import android.content.Context
import android.graphics.Typeface
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.widget.LinearLayout
import android.widget.TextView
import com.example.pokemmobreederhelper.data.MonsterRecord
import com.example.pokemmobreederhelper.data.ParticleCatalog

/** Shared rendering for the manual preview and the transient automatic result. */
internal class CaptureResultView(context: Context, private val includeMoves: Boolean = false) : LinearLayout(context) {
  private val title = TextView(context).apply { setTextColor(CaptureColors.ink); setTypeface(typeface, Typeface.BOLD) }
  private val values = TextView(context).apply { setTextColor(CaptureColors.ink) }
  private val marks = TextView(context).apply { setTextColor(CaptureColors.muted) }
  private val moves = TextView(context).apply { setTextColor(CaptureColors.muted); visibility = GONE }
  init {
    orientation = VERTICAL
    addView(title, LayoutParams(-1, -2)); addView(values, LayoutParams(-1, -2))
    addView(marks, LayoutParams(-1, -2)); addView(moves, LayoutParams(-1, -2))
    importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_YES
  }
  fun font(size: Float) {
    val detail = (size - 1).coerceAtLeast(8f)
    title.textSize = size
    values.textSize = detail
    marks.textSize = detail
    moves.textSize = detail
  }
  fun show(material: MonsterRecord) {
    val label = when (material.gender) { "M" -> "公"; "F" -> "母"; "N" -> "无性别"; else -> "性别待确认" }
    val color = when (material.gender) { "M" -> CaptureColors.male; "F" -> CaptureColors.female; else -> CaptureColors.muted }
    val heading = SpannableStringBuilder().append(material.species.ifBlank { "名称待确认" }).append("  ")
    val start = heading.length
    heading.append(label)
    heading.setSpan(ForegroundColorSpan(color), start, heading.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    heading.setSpan(StyleSpan(Typeface.BOLD), start, heading.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    heading.append(" · ").append(material.nature.ifBlank { "性格待确认" })
    title.text = heading
    val line = SpannableStringBuilder()
    for (index in 0 until 6) {
      if (index > 0) line.append("/")
      val value = material.ivs.getOrNull(index)
      val from = line.length
      line.append(value?.toString() ?: "?")
      if (value == 31) line.setSpan(ForegroundColorSpan(CaptureColors.perfect), from, line.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    }
    values.text = line
    val marksLine = SpannableStringBuilder()
    fun mark(text: String, color: Int) {
      if (marksLine.isNotEmpty()) marksLine.append("  ·  ")
      val from = marksLine.length
      marksLine.append(text)
      marksLine.setSpan(ForegroundColorSpan(color), from, marksLine.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    }
    if (material.isAlpha) mark("头目", CaptureColors.accent)
    if (material.hasHiddenAbility) mark("梦特", CaptureColors.hidden) else mark("非梦特", CaptureColors.muted)
    when {
      material.particles.isNotEmpty() -> {
        ParticleCatalog.entries(context)
        mark("粒子：" + ParticleCatalog.names(material.particles), CaptureColors.particle)
      }
      material.hasParticles -> mark("带粒子（未识别）", CaptureColors.particle)
      else -> mark("无粒子", CaptureColors.muted)
    }
    marks.text = marksLine
    moves.text = "技能：" + material.moves.joinToString(" · ")
    moves.visibility = if(includeMoves && material.moves.isNotEmpty()) VISIBLE else GONE
    contentDescription = heading.toString() + " · " + line.toString() + " · " + marksLine.toString() +
      if(moves.visibility == VISIBLE) " · " + moves.text else ""
  }
}
