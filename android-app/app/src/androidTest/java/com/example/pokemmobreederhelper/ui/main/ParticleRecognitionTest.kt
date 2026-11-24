package com.example.pokemmobreederhelper.ui.main

import android.graphics.*
import android.os.SystemClock
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.R
import com.example.pokemmobreederhelper.data.*
import kotlin.math.roundToInt
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

/** Ports of tests/test_particle_vision.py; synthetic geometry, no user frames. */
class ParticleRecognitionTest {
  private val context get() = InstrumentationRegistry.getInstrumentation().targetContext

  private fun atlas() = BitmapFactory.decodeResource(context.resources, R.drawable.particle_atlas,
    BitmapFactory.Options().apply { inScaled = false })

  private fun summary(scale: Float = 1f, nameRight: Int = 280): Pair<Bitmap, List<CaptureLine>> {
    val image = Bitmap.createBitmap((400 * scale).toInt(), (380 * scale).toInt(), Bitmap.Config.ARGB_8888)
    val canvas = Canvas(image)
    canvas.drawColor(Color.rgb(29, 36, 39))
    canvas.drawRect(397f * scale, 0f, 400f * scale, 380f * scale, Paint().apply { color = Color.BLACK })
    val lines = listOf(CaptureLine("Lv.100 伊布", listOf(
      listOf((90 * scale).toInt(), (300 * scale).toInt()),
      listOf((nameRight * scale).toInt(), (300 * scale).toInt()),
      listOf((nameRight * scale).toInt(), (320 * scale).toInt()),
      listOf((90 * scale).toInt(), (320 * scale).toInt()))))
    return image to lines
  }

  private fun iconIndex(id: String) = ParticleCatalog.entries(context).first { it.id == id }.iconIndex

  private fun pasteIcon(image: Bitmap, atlas: Bitmap, index: Int, x: Int, y: Int, size: Int,
    filtered: Boolean = false) {
    Canvas(image).drawBitmap(atlas, Rect(index % 7 * 24, index / 7 * 24, index % 7 * 24 + 24, index / 7 * 24 + 24),
      Rect(x, y, x + size, y + size), Paint(Paint.ANTI_ALIAS_FLAG).apply { isFilterBitmap = filtered })
  }

  @Test fun catalogueIconsRecognizeAtDesktopAndMobileScales() {
    val matcher = ParticleIconMatcher(context)
    val atlas = atlas()
    val entries = ParticleCatalog.entries(context)
    val failures = mutableListOf<String>()
    val start = SystemClock.elapsedRealtime()
    try {
      for (entry in entries) for (scale in listOf(1, 2)) for (filtered in listOf(false, true)) {
        val (image, lines) = summary(scale.toFloat())
        pasteIcon(image, atlas, entry.iconIndex, 360 * scale, 289 * scale, 24 * scale, filtered)
        val actual = matcher.recognize(image, lines)
        if (actual != entry.id) failures += "${entry.id} scale=$scale filtered=$filtered -> $actual"
        image.recycle()
      }
    } finally { atlas.recycle() }
    Log.i(TAG, "${entries.size * 4} icon matches took ${SystemClock.elapsedRealtime() - start} ms")
    assertTrue(failures.joinToString("\n"), failures.isEmpty())
  }

  @Test fun missingAnchorAndEmptyBandDoNotGuessNames() {
    val matcher = ParticleIconMatcher(context)
    val (image, lines) = summary()
    try {
      assertEquals("", matcher.recognize(image, emptyList()))
      assertEquals("", matcher.recognize(image, lines))
    } finally { image.recycle() }
  }

  @Test fun iconsInSpriteBackgroundGenderStatsOrNeighborAreIgnored() {
    val atlas = atlas()
    val matcher = ParticleIconMatcher(context)
    val (panel, lines) = summary()
    val failures = mutableListOf<String>()
    try {
      for (id in listOf("bats", "phantom", "sarcophagus", "lotus_field"))
        for (position in listOf(275 to 220, 365 to 180, 280 to 294, 365 to 345, 410 to 289)) {
          val image = Bitmap.createBitmap(650, 400, Bitmap.Config.ARGB_8888)
          Canvas(image).apply {
            drawColor(Color.rgb(29, 36, 39)); drawBitmap(panel, 0f, 0f, null)
          }
          pasteIcon(image, atlas, iconIndex(id), position.first, position.second, 24)
          val actual = matcher.recognize(image, lines)
          if (actual != "") failures += "$id at $position -> $actual"
          image.recycle()
        }
    } finally { panel.recycle(); atlas.recycle() }
    assertTrue(failures.joinToString("\n"), failures.isEmpty())
  }

  @Test fun scaledOffsetPanelAndShortNameKeepTheRightCorner() {
    val atlas = atlas()
    val matcher = ParticleIconMatcher(context)
    val failures = mutableListOf<String>()
    try {
      for (scale in listOf(1f, 1.25f, 1.5f, 2f)) {
        val (panel, base) = summary(1f, 220)
        pasteIcon(panel, atlas, iconIndex("sarcophagus"), 360, 289, 24)
        val big = Bitmap.createBitmap(700, 500, Bitmap.Config.ARGB_8888)
        Canvas(big).apply { drawColor(Color.rgb(90, 100, 110)); drawBitmap(panel, 63f, 41f, null) }
        panel.recycle()
        val image = Bitmap.createScaledBitmap(big, (700 * scale).roundToInt(), (500 * scale).roundToInt(), true)
        big.recycle()
        val lines = base.map { line -> line.copy(box = line.box.map { p ->
          listOf(((p[0] + 63) * scale).roundToInt(), ((p[1] + 41) * scale).roundToInt()) }) }
        val actual = matcher.recognize(image, lines)
        if (actual != "sarcophagus") failures += "scale=$scale -> $actual"
        image.recycle()
      }
    } finally { atlas.recycle() }
    assertTrue(failures.joinToString("\n"), failures.isEmpty())
  }

  @Test fun missingPanelEdgeInLargeFrameDoesNotScanOtherColumns() {
    val atlas = atlas()
    val matcher = ParticleIconMatcher(context)
    val (panel, lines) = summary(1f, 220)
    panel.recycle()
    val image = Bitmap.createBitmap(700, 500, Bitmap.Config.ARGB_8888)
    try {
      Canvas(image).drawColor(Color.rgb(29, 36, 39))
      pasteIcon(image, atlas, iconIndex("lotus_field"), 400, 289, 24)
      assertEquals("", matcher.recognize(image, lines))
    } finally { image.recycle(); atlas.recycle() }
  }

  @Test fun unconfirmedGraphicsDoNotSetHasParticles() {
    val atlas = atlas()
    val matcher = ParticleIconMatcher(context)
    val failures = mutableListOf<String>()
    try {
      for (kind in listOf("noise", "stripes", "partial", "wrong_color")) {
        val (image, lines) = summary()
        when (kind) {
          "noise" -> {
            val random = Random(17)
            val noise = IntArray(56 * 35) {
              Color.rgb(random.nextInt(256), random.nextInt(256), random.nextInt(256)) }
            image.setPixels(noise, 0, 56, 341, 288, 56, 35)
          }
          "stripes" -> {
            val canvas = Canvas(image)
            val paint = Paint().apply { color = Color.rgb(50, 150, 220) }
            for (x in 342 until 395 step 6) canvas.drawRect(x.toFloat(), 290f, x + 3f, 316f, paint)
          }
          "partial" -> pasteIcon(image, atlas, iconIndex("sarcophagus"), 388, 289, 24)
          else -> {
            pasteIcon(image, atlas, iconIndex("lotus_field"), 360, 289, 24)
            val patch = IntArray(24 * 24)
            image.getPixels(patch, 0, 24, 360, 289, 24, 24)
            for (i in patch.indices) patch[i] = patch[i] xor 0x00FFFFFF
            image.setPixels(patch, 0, 24, 360, 289, 24, 24)
          }
        }
        val actual = matcher.recognize(image, lines)
        if (actual != "") failures += "$kind -> $actual"
        image.recycle()
      }
    } finally { atlas.recycle() }
    assertTrue(failures.joinToString("\n"), failures.isEmpty())
  }

  private companion object { const val TAG = "ParticleRecognitionTest" }
}
