package com.example.pokemmobreederhelper.ui.main

import android.graphics.BitmapFactory
import android.os.ParcelFileDescriptor
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.data.CaptureOcr
import com.example.pokemmobreederhelper.data.PlannerBridge
import java.io.File
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Accuracy probe on real device frames. Frames are pushed by the developer to
 * /data/local/tmp/capture-bench2 and never bundled; without them the test is
 * skipped. Writes one JSON line per image to particle-real.jsonl.
 */
class ParticleRealFrameTest {
  private val instrumentation = InstrumentationRegistry.getInstrumentation()
  private fun shell(command: String): ByteArray =
    ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command)).use { it.readBytes() }

  @Test fun particleScanOnPushedFrames() = runBlocking {
    val names = String(shell("ls $DIR")).lines().map { it.trim() }
      .filter { it.endsWith(".jpg") || it.endsWith(".png") }
    assumeTrue("no pushed frames", names.isNotEmpty())
    val context = instrumentation.targetContext
    val out = File(context.getExternalFilesDir(null), "particle-real.jsonl")
    out.writeText("")
    CaptureOcr(PlannerBridge(context)).use { ocr ->
      for (name in names) {
        val bytes = shell("cat $DIR/$name")
        val image = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: continue
        try {
          val material = ocr.recognize(image).material
          out.appendText(JSONObject().apply {
            put("name", name)
            put("particle_ms", ocr.lastParticleMs)
            put("particles", JSONArray(material?.particles ?: emptyList<String>()))
            put("level_line_text", ocr.lastLevelLine ?: JSONObject.NULL)
          }.toString() + "\n")
        } finally { image.recycle() }
      }
    }
  }

  private companion object { const val DIR = "/data/local/tmp/capture-bench2" }
}
