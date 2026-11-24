package com.example.pokemmobreederhelper.ui.main

import android.graphics.*
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.data.*
import kotlin.math.pow
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

/** Synthetic-only Alpha icon and hidden-ability diamond checks; no user frames. */
class CaptureVisualMarksTest {
  private fun level() = Rect(200, 300, 420, 332) // h = 32
  private fun ability() = listOf(Rect(35, 370, 110, 402), Rect(190, 370, 280, 402))

  /** Squarish blob: superellipse pixels, ~60% of the bounding box at e=1.35. */
  private fun blob(image: Bitmap, cx: Int, cy: Int, r: Int, color: Int, e: Double = 1.35) {
    val canvas = Canvas(image)
    val paint = Paint().apply { this.color = color }
    for (dy in -r..r) for (dx in -r..r) {
      if (abs(dx).toDouble().pow(e) + abs(dy).toDouble().pow(e) <= r.toDouble().pow(e))
        canvas.drawPoint((cx + dx).toFloat(), (cy + dy).toFloat(), paint)
    }
  }

  private fun diamond(image: Bitmap, cx: Int, cy: Int, r: Int, color: Int) {
    val canvas = Canvas(image); val paint = Paint().apply { this.color = color }
    for (dy in -r..r) for (dx in -r..r)
      if (abs(dx) + abs(dy) <= r) canvas.drawPoint((cx + dx).toFloat(), (cy + dy).toFloat(), paint)
  }

  private fun page(): Bitmap {
    val image = Bitmap.createBitmap(560, 780, Bitmap.Config.ARGB_8888)
    Canvas(image).drawColor(Color.rgb(70, 80, 90))
    return image
  }

  @Test fun alphaIconAboveLevelLineDetected() {
    val image = page()
    try {
      // ~0.9h squarish red shape, ~60% density, inside the upper-left region.
      blob(image, 75, 115, 15, Color.rgb(210, 45, 30))
      assertTrue(CaptureVisualMarks.alpha(image, level()))
    } finally { image.recycle() }
  }

  @Test fun missingAlphaIsRejected() {
    val image = page()
    try {
      assertFalse(CaptureVisualMarks.alpha(image, level()))
      assertFalse(CaptureVisualMarks.alpha(image, null))
    } finally { image.recycle() }
  }

  @Test fun largeRedSpriteBlobRejected() {
    val image = page()
    try {
      Canvas(image).drawRect(40f, 60f, 180f, 180f, Paint().apply { color = Color.rgb(210, 45, 30) })
      assertFalse(CaptureVisualMarks.alpha(image, level()))
    } finally { image.recycle() }
  }

  @Test fun thinRedLineRejected() {
    val image = page()
    try {
      Canvas(image).drawRect(40f, 120f, 160f, 124f, Paint().apply { color = Color.rgb(210, 45, 30) })
      assertFalse(CaptureVisualMarks.alpha(image, level()))
    } finally { image.recycle() }
  }

  @Test fun hiddenAbilityDiamondAfterValueDetected() {
    val image = page()
    try {
      // ~0.8h cyan diamond just right of the ability value box.
      diamond(image, 310, 386, 13, Color.rgb(40, 180, 220))
      assertTrue(CaptureVisualMarks.hiddenAbility(image, ability()))
    } finally { image.recycle() }
  }

  @Test fun missingDiamondRejected() {
    val image = page()
    try {
      assertFalse(CaptureVisualMarks.hiddenAbility(image, ability()))
      assertFalse(CaptureVisualMarks.hiddenAbility(image, emptyList()))
    } finally { image.recycle() }
  }

  @Test fun longThinCyanBarRejected() {
    val image = page()
    try {
      Canvas(image).drawRect(290f, 380f, 360f, 385f, Paint().apply { color = Color.rgb(40, 180, 220) })
      assertFalse(CaptureVisualMarks.hiddenAbility(image, ability()))
    } finally { image.recycle() }
  }

  @Test fun oversizedCyanBlockRejected() {
    val image = page()
    try {
      Canvas(image).drawRect(290f, 365f, 350f, 420f, Paint().apply { color = Color.rgb(40, 180, 220) })
      assertFalse(CaptureVisualMarks.hiddenAbility(image, ability()))
    } finally { image.recycle() }
  }

  @Test fun endToEndPageSetsBothMarks() = runBlocking {
    val image = Bitmap.createBitmap(560, 820, Bitmap.Config.ARGB_8888)
    val c = Canvas(image); c.drawColor(Color.rgb(70, 80, 90))
    blob(image, 44, 75, 15, Color.rgb(210, 45, 30))
    val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; textSize = 28f;
      typeface = Typeface.create("sans-serif", Typeface.BOLD) }
    c.drawText("Lv.50 伊布", 70f, 280f, p)
    p.color = Color.rgb(232, 94, 201); p.style = Paint.Style.STROKE; p.strokeWidth = 4f
    c.drawOval(250f, 252f, 265f, 270f, p); c.drawLine(257.5f, 270f, 257.5f, 282f, p)
    c.drawLine(251f, 277f, 264f, 277f, p)
    p.style = Paint.Style.FILL; p.color = Color.WHITE
    val rows = listOf("能力值:" to "121/97/66/71/83/99", "个体值:" to "7/31/12/9/31/18",
      "努力值:" to "0/0/0/0/0/0", "性格:" to "胆小(Timid)", "特性:" to "适应力", "标记:" to "")
    rows.forEachIndexed { n, row -> c.drawText(row.first, 35f, 340f + n * 48, p)
      c.drawText(row.second, 190f, 340f + n * 48, p) }
    // The cyan diamond sits just right of the ability value on its row.
    diamond(image, 310, 512, 13, Color.rgb(40, 180, 220))
    val moves = listOf("电" to "十万伏特", "一般" to "守住", "超能力" to "光墙", "一般" to "诱惑")
    moves.forEachIndexed { n, row ->
      p.color = if (n % 2 == 0) Color.rgb(202, 100, 211) else Color.rgb(84, 156, 214)
      c.drawRect(20f, 610f + n * 44, 171f, 648f + n * 44, p)
      p.color = Color.WHITE; c.drawText(row.first, 35f, 640f + n * 44, p)
      c.drawText(row.second, 190f, 640f + n * 44, p)
    }
    try {
      CaptureOcr(PlannerBridge(InstrumentationRegistry.getInstrumentation().targetContext)).use { ocr ->
        val result = ocr.recognize(image).material!!
        assertEquals("伊布", result.species)
        assertTrue(result.isAlpha)
        assertTrue(result.hasHiddenAbility)
      }
    } finally { image.recycle() }
  }

  private fun abs(v: Int) = kotlin.math.abs(v)
}
