package com.example.pokemmobreederhelper.ui.main

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.data.*
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.Text
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions
import java.nio.ByteBuffer
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.suspendCoroutine
import kotlinx.coroutines.runBlocking
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Local timing probe. Frames are pushed by the developer to /data/local/tmp/capture-bench
 * and never bundled; without that folder the test is skipped.
 */
class CaptureBenchmarkTest {
  private val instrumentation = InstrumentationRegistry.getInstrumentation()
  private fun shell(command: String): ByteArray =
    ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command)).use { it.readBytes() }
  private fun log(text: String) { Log.w(TAG, text); java.io.File(instrumentation.targetContext.getExternalFilesDir(null), "capture-bench.txt").appendText(text + "\n") }
  private suspend fun read(recognizer: com.google.mlkit.vision.text.TextRecognizer, bitmap: Bitmap): Text =
    suspendCoroutine { c -> recognizer.process(InputImage.fromBitmap(bitmap, 0))
      .addOnSuccessListener { c.resume(it) }.addOnFailureListener { c.resumeWithException(it) } }
  private fun summary(m: MonsterRecord?) = if (m == null) "null" else
    "${m.species}|${m.gender}|${m.nature}|${m.ivs.joinToString(",") { it?.toString() ?: "?" }}|alpha=${m.isAlpha}|ha=${m.hasHiddenAbility}|moves=${m.moves.size}"
  private fun median(values: List<Long>) = values.sorted()[values.size / 2]

  @Test fun timeRecognitionStages() = runBlocking {
    val names = String(shell("ls $DIR")).lines().map { it.trim() }
      .filter { it.endsWith(".jpg") || it.endsWith(".png") }
    assumeTrue("no local benchmark frames", names.isNotEmpty())
    val context = instrumentation.targetContext
    val bridge = PlannerBridge(context)
    val recognizer = TextRecognition.getClient(ChineseTextRecognizerOptions.Builder().build())
    CaptureOcr(bridge).use { ocr ->
      for (name in names) {
        val bytes = shell("cat $DIR/$name")
        val image = BitmapFactory.decodeByteArray(bytes, 0, bytes.size).copy(Bitmap.Config.ARGB_8888, false)
        repeat(2) { ocr.recognize(image) }
        val full = mutableListOf<Long>(); val raw = mutableListOf<Long>(); val parse = mutableListOf<Long>()
        var result: CaptureRecognition? = null
        repeat(RUNS) {
          var t = SystemClock.elapsedRealtimeNanos(); result = ocr.recognize(image)
          full += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
          t = SystemClock.elapsedRealtimeNanos(); val text = read(recognizer, image)
          raw += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
          val lines = text.textBlocks.flatMap { it.lines }.mapNotNull { l -> l.boundingBox?.let { b ->
            CaptureLine(l.text, listOf(listOf(b.left, b.top), listOf(b.right, b.top), listOf(b.right, b.bottom), listOf(b.left, b.bottom))) } }
          val json = AppJson.codec.encodeToString(kotlinx.serialization.builtins.ListSerializer(CaptureLine.serializer()), lines)
          t = SystemClock.elapsedRealtimeNanos(); bridge.parseCapture(json, "", "")
          parse += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
        }
        val stageText = read(recognizer, image)
        val stageLines = stageText.textBlocks.flatMap { it.lines }.mapNotNull { l -> l.boundingBox?.let { b ->
          CaptureLine(l.text, listOf(listOf(b.left, b.top), listOf(b.right, b.top), listOf(b.right, b.bottom), listOf(b.left, b.bottom))) } }
        val stageElements = stageText.textBlocks.flatMap { it.lines }.flatMap { it.elements }.mapNotNull { l -> l.boundingBox?.let { b ->
          CaptureLine(l.text, listOf(listOf(b.left, b.top), listOf(b.right, b.top), listOf(b.right, b.bottom), listOf(b.left, b.bottom))) } }
        val matcher = ParticleIconMatcher(context)
        var t0 = SystemClock.elapsedRealtimeNanos(); val particle = matcher.recognize(image, stageLines)
        val particleMs = (SystemClock.elapsedRealtimeNanos() - t0) / 1_000_000
        t0 = SystemClock.elapsedRealtimeNanos(); val gender = CapturePanelGeometry.gender(image, stageLines)
        val genderMs = (SystemClock.elapsedRealtimeNanos() - t0) / 1_000_000
        t0 = SystemClock.elapsedRealtimeNanos()
        val alpha = result?.marks?.let { CaptureVisualMarks.alpha(image, it.levelRect()) } ?: false
        val alphaMs = (SystemClock.elapsedRealtimeNanos() - t0) / 1_000_000
        t0 = SystemClock.elapsedRealtimeNanos()
        val ha = result?.marks?.let { CaptureVisualMarks.hiddenAbility(image, it.abilityRects()) } ?: false
        val haMs = (SystemClock.elapsedRealtimeNanos() - t0) / 1_000_000
        val region = CapturePanelGeometry.movesRegion(stageLines, stageElements, image.width, image.height)
        var movesMs = -1L
        if (region != null) {
          val crop = Bitmap.createBitmap(image, region.left, region.top, region.width(), region.height())
          val scale = if (region.height() < 160) 3f else 2f
          val enlarged = Bitmap.createScaledBitmap(crop, (crop.width * scale).toInt(), (crop.height * scale).toInt(), true)
          t0 = SystemClock.elapsedRealtimeNanos(); read(recognizer, enlarged)
          movesMs = (SystemClock.elapsedRealtimeNanos() - t0) / 1_000_000
          enlarged.recycle(); crop.recycle()
        }
        log("frame=$name stages particle_ms=$particleMs particle='$particle' gender_ms=$genderMs gender='$gender' " +
          "alpha_ms=$alphaMs alpha=$alpha ha_ms=$haMs ha=$ha " +
          "moves_pass_ms=$movesMs level_line='${CapturePanelGeometry.levelLine(stageLines)?.text}'")
        log("frame=$name size=${image.width}x${image.height} recognize_ms=${median(full)} (all=$full) " +
          "mlkit_single_pass_ms=${median(raw)} python_parse_ms=${median(parse)} result=${summary(result?.material)} " +
          "warnings=${result?.warnings}")
        for (scale in listOf(0.75f, 0.5f)) {
          val small = Bitmap.createScaledBitmap(image, (image.width * scale).toInt(), (image.height * scale).toInt(), true)
          repeat(1) { ocr.recognize(small) }
          val times = mutableListOf<Long>(); var scaled: CaptureRecognition? = null
          repeat(RUNS) {
            val t = SystemClock.elapsedRealtimeNanos(); scaled = ocr.recognize(small)
            times += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
          }
          val same = summary(scaled?.material) == summary(result?.material)
          log("frame=$name scale=$scale recognize_ms=${median(times)} same_as_full=$same result=${summary(scaled?.material)}")
          small.recycle()
        }
        image.recycle()
      }
    }
    recognizer.close()
  }

  /** Cost of the per-tick buffer handling in InventoryCaptureService at this phone's full resolution. */
  @Test fun timeFrameCopies() {
    assumeTrue("no local benchmark frames", String(shell("ls $DIR")).isNotBlank())
    val width = 2800; val height = 1260
    val buffer = ByteBuffer.allocateDirect(width * height * 4)
    val copy = mutableListOf<Long>(); val crop = mutableListOf<Long>(); val same = mutableListOf<Long>()
    repeat(12) {
      var t = SystemClock.elapsedRealtimeNanos()
      val padded = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
      buffer.rewind(); padded.copyPixelsFromBuffer(buffer)
      val preview = padded.copy(Bitmap.Config.ARGB_8888, false)
      copy += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
      t = SystemClock.elapsedRealtimeNanos()
      val region = Bitmap.createBitmap(padded, 116, 143, 530, 1015)
      crop += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
      val cached = region.copy(Bitmap.Config.ARGB_8888, false)
      t = SystemClock.elapsedRealtimeNanos(); region.sameAs(cached)
      same += (SystemClock.elapsedRealtimeNanos() - t) / 1_000_000
      padded.recycle(); preview.recycle(); region.recycle(); cached.recycle()
    }
    log("frame_copy full=${width}x$height buffer+preview_ms=${median(copy)} crop_ms=${median(crop)} sameAs_ms=${median(same)}")
  }

  private companion object {
    const val TAG = "CaptureBench"
    const val DIR = "/data/local/tmp/capture-bench"
    const val RUNS = 5
  }
}
