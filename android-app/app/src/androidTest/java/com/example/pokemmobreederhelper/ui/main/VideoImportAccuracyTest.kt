package com.example.pokemmobreederhelper.ui.main

import android.graphics.RectF
import android.net.Uri
import android.os.ParcelFileDescriptor
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.data.InventoryMediaScanner
import com.example.pokemmobreederhelper.data.PlannerBridge
import java.io.File
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Import-accuracy probe: runs the real InventoryMediaScanner over a pushed
 * screen recording under the live-capture preprocessing variants and writes
 * one JSON line per frame to import-<variant>.jsonl. Skipped without the video.
 */
class VideoImportAccuracyTest {
  private val instrumentation = InstrumentationRegistry.getInstrumentation()
  private fun shell(command: String): ByteArray =
    ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command)).use { it.readBytes() }

  @Test fun importVariants() = runBlocking {
    assumeTrue("no pushed video",
      String(shell("ls $DIR")).lines().map { it.trim() }.contains("video.mp4"))
    val context = instrumentation.targetContext
    val local = File(context.cacheDir, "capture-video.mp4")
    local.writeBytes(shell("cat $DIR/video.mp4"))
    val region = RectF(0.041462373f, 0.11373479f, 0.23102258f, 0.9197627f)
    val variants = listOf(
      Triple("full", null as RectF?, null as Int?))
    for ((variant, variantRegion, variantHeight) in variants) {
      val out = File(context.getExternalFilesDir(null), "import-$variant.jsonl")
      out.writeText("")
      val scanner = InventoryMediaScanner(context, PlannerBridge(context), variantRegion, variantHeight)
      scanner.scan(listOf(Uri.fromFile(local)), video = true) { recognition, _, label, ms, _, _, error ->
        val m = recognition?.material
        out.appendText(JSONObject().apply {
          put("label", label)
          put("ms", if (ms != null) ms else JSONObject.NULL)
          put("error", error ?: JSONObject.NULL)
          put("recognize_ms", scanner.lastRecognizeMs)
          put("frame_w", scanner.lastFrameWidth)
          put("frame_h", scanner.lastFrameHeight)
          put("species", m?.species ?: JSONObject.NULL)
          put("gender", m?.gender ?: JSONObject.NULL)
          put("nature", m?.nature ?: JSONObject.NULL)
          put("ivs", JSONArray(m?.ivs?.map { it ?: JSONObject.NULL } ?: listOf(JSONObject.NULL)))
          put("isAlpha", m?.isAlpha ?: false)
          put("hasHiddenAbility", m?.hasHiddenAbility ?: false)
          put("particles", JSONArray(m?.particles ?: emptyList<String>()))
          put("hasParticles", m?.hasParticles ?: false)
          put("moves", JSONArray(m?.moves ?: emptyList<String>()))
        }.toString() + "\n")
      }
    }
  }

  private companion object { const val DIR = "/data/local/tmp/capture-video" }
}
