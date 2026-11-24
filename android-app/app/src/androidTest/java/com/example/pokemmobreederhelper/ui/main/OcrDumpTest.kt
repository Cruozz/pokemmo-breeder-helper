package com.example.pokemmobreederhelper.ui.main

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Rect
import android.graphics.RectF
import android.os.ParcelFileDescriptor
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.data.CaptureLine
import com.example.pokemmobreederhelper.data.CaptureOcr
import com.example.pokemmobreederhelper.data.CapturePanelGeometry
import com.example.pokemmobreederhelper.data.PlannerBridge
import java.io.File
import kotlin.math.roundToInt
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * OCR diagnostics for the video-import accuracy problem: dumps the raw
 * first-pass ML Kit output for pushed frames so the nature/species/ability
 * misses on 1600x720 video frames can be compared against live crops.
 * Writes one JSON object per image+variant to ocr-dump.jsonl.
 */
class OcrDumpTest {
  private val instrumentation = InstrumentationRegistry.getInstrumentation()
  private fun shell(command: String): ByteArray =
    ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command)).use { it.readBytes() }

  private fun boxOf(l: CaptureLine): Rect {
    val b = CapturePanelGeometry.box(l)
    return Rect(b.left, b.top, b.right, b.bottom)
  }

  private fun lineJson(l: CaptureLine): JSONObject {
    val b = boxOf(l)
    return JSONObject().put("text", l.text)
      .put("box", JSONArray(listOf(b.left, b.top, b.right, b.bottom)))
  }

  private fun elementsInside(line: CaptureLine, elements: List<CaptureLine>): JSONArray {
    val box = boxOf(line).apply { inset(-2, -2) }
    val inside = elements.filter {
      val e = boxOf(it)
      box.contains(e.centerX(), e.centerY())
    }
    return JSONArray(inside.map(::lineJson))
  }

  private suspend fun dumpObject(name: String, variant: String, image: Bitmap, ocr: CaptureOcr): String {
    val recognition = ocr.recognize(image)
    val lines = ocr.lastFirstPassLines
    val elements = ocr.lastFirstPassElements
    val levelLine = CapturePanelGeometry.levelLine(lines)
    val natureRow = lines.firstOrNull {
      val c = it.text.filterNot(Char::isWhitespace)
      "性格" in c || "nature" in c
    }
    val abilityRow = lines.firstOrNull {
      val c = it.text.filterNot(Char::isWhitespace)
      "特性" in c || "ability" in c
    }
    val m = recognition.material
    val marks = recognition.marks
    return JSONObject().apply {
      put("name", name)
      put("variant", variant)
      put("width", image.width)
      put("height", image.height)
      put("lines", JSONArray(lines.map(::lineJson)))
      put("level_line", levelLine?.let(::lineJson) ?: JSONObject.NULL)
      put("level_elements", levelLine?.let { elementsInside(it, elements) } ?: JSONArray())
      put("nature_row", natureRow?.let(::lineJson) ?: JSONObject.NULL)
      put("nature_elements", natureRow?.let { elementsInside(it, elements) } ?: JSONArray())
      put("ability_row", abilityRow?.let(::lineJson) ?: JSONObject.NULL)
      put("ability_elements", abilityRow?.let { elementsInside(it, elements) } ?: JSONArray())
      put("recognition", JSONObject().apply {
        put("raw_text", recognition.rawText)
        put("warnings", JSONArray(recognition.warnings))
        put("species", m?.species ?: JSONObject.NULL)
        put("nature", m?.nature ?: JSONObject.NULL)
        put("ivs", JSONArray(m?.ivs?.map { it ?: JSONObject.NULL } ?: emptyList<Any>()))
        put("ability", m?.ability ?: JSONObject.NULL)
        put("has_hidden_ability", m?.hasHiddenAbility ?: false)
      })
      put("marks", JSONObject().apply {
        put("level", marks?.levelRect()?.let { JSONArray(listOf(it.left, it.top, it.right, it.bottom)) } ?: JSONObject.NULL)
        put("ability", JSONArray(marks?.abilityRects()?.map { JSONArray(listOf(it.left, it.top, it.right, it.bottom)) } ?: emptyList<JSONArray>()))
      })
    }.toString() + "\n"
  }

  @Test fun dumpOcrForPushedFrames() = runBlocking {
    val names = String(shell("ls $DIR")).lines().map { it.trim() }
    assumeTrue("no pushed frames", names.isNotEmpty())
    val region = RectF(0.041462373f, 0.11373479f, 0.23102258f, 0.9197627f)
    val jobs = mutableListOf<Triple<String, String, RectF?>>()  // name, variant, region
    for (frame in VIDEO_FRAMES) {
      jobs += Triple("$frame.png", "full", null)
      jobs += Triple("$frame.png", "crop", region)
    }
    jobs += Triple("Screenshot_20261124_103112_eu.pokemmo.client.jpg", "full", null)
    jobs += Triple("Screenshot_20261124_163945_eu.pokemmo.client.jpg", "full", null)
    jobs += Triple("Screenshot_20261124_163945_eu.pokemmo.client.jpg", "crop", region)
    val context = instrumentation.targetContext
    val out = File(context.getExternalFilesDir(null), "ocr-dump.jsonl")
    out.writeText("")
    CaptureOcr(PlannerBridge(context)).use { ocr ->
      for ((name, variant, crop) in jobs) {
        val bytes = shell("cat $DIR/$name")
        if (bytes.isEmpty()) continue
        val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: continue
        val image = crop?.let {
          Bitmap.createBitmap(decoded,
            (it.left * decoded.width).roundToInt(),
            (it.top * decoded.height).roundToInt(),
            (it.width() * decoded.width).roundToInt(),
            (it.height() * decoded.height).roundToInt())
        } ?: decoded
        try {
          out.appendText(dumpObject(name, variant, image, ocr))
          // 梦妖 flicker probe: 10 consecutive recognizes on the same crop.
          if (name.startsWith("Screenshot_20261124_163945") && variant == "crop") {
            for (i in 1..10) out.appendText(dumpObject(name, "crop_$i", image, ocr))
          }
        } finally {
          if (image !== decoded) image.recycle()
          decoded.recycle()
        }
      }
    }
  }

  private companion object {
    const val DIR = "/data/local/tmp/capture-bench2"
    val VIDEO_FRAMES = listOf("frame_00", "frame_01", "frame_05", "frame_08", "frame_13", "frame_24", "frame_37")
  }
}
