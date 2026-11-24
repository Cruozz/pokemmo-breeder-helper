package com.example.pokemmobreederhelper.data

import android.graphics.Bitmap
import android.os.SystemClock
import android.util.Log
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.Text
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.serialization.encodeToString
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.suspendCoroutine
import kotlin.math.roundToInt

/** One recognizer per scanner; a task retains its bitmap until ML Kit has actually finished. */
class CaptureOcr(private val bridge: PlannerBridge) : AutoCloseable {
  /** Diagnostics for the accuracy harness: set on every recognize call. */
  internal var lastParticleMs = -1L
  internal var lastLevelLine: String? = null
  /** First-pass ML Kit lines and elements, before any retry crop replaces them. */
  internal var lastFirstPassLines: List<CaptureLine> = emptyList()
  internal var lastFirstPassElements: List<CaptureLine> = emptyList()
  private val particleMatcher = ParticleIconMatcher(bridge.applicationContext)
  private val recognizer = TextRecognition.getClient(ChineseTextRecognizerOptions.Builder().build())
  private suspend fun read(bitmap: Bitmap): Text {
    val text = suspendCoroutine { continuation ->
      recognizer.process(InputImage.fromBitmap(bitmap, 0))
        .addOnSuccessListener { continuation.resume(it) }
        .addOnFailureListener { continuation.resumeWithException(it) }
        .addOnCanceledListener { continuation.resumeWithException(java.util.concurrent.CancellationException()) }
    }
    currentCoroutineContext().ensureActive()
    return text
  }
  private fun line(text: String, box: android.graphics.Rect) = CaptureLine(text,
    listOf(listOf(box.left,box.top),listOf(box.right,box.top),listOf(box.right,box.bottom),listOf(box.left,box.bottom)))
  suspend fun recognize(bitmap: Bitmap): CaptureRecognition {
    var retryPasses=0; var retryMs=0L; var parseMs=0L
    var t0=SystemClock.elapsedRealtime()
    val text=read(bitmap)
    val ocrMs=SystemClock.elapsedRealtime()-t0
    var lines=text.textBlocks.flatMap { it.lines }.mapNotNull { it.boundingBox?.let { b -> line(it.text,b) } }
    val elements=text.textBlocks.flatMap { it.lines }.flatMap { it.elements }
      .mapNotNull { it.boundingBox?.let { b -> line(it.text,b) } }
    lastFirstPassLines=lines
    lastFirstPassElements=elements
    val gender=CapturePanelGeometry.gender(bitmap,lines)
    t0=SystemClock.elapsedRealtime()
    val particle=particleMatcher.recognize(bitmap,lines)
    val particleMs=SystemClock.elapsedRealtime()-t0
    lastParticleMs=particleMs
    lastLevelLine=CapturePanelGeometry.levelLine(lines)?.text
    val region=CapturePanelGeometry.movesRegion(lines,elements,bitmap.width,bitmap.height)
    if(region!=null) {
      // Read only the move names, excluding the colorful type badges to their left.
      val crop=enlargedCrop(bitmap,region,if(region.height()<160) 3f else 2f)
      if(crop!=null) {
        val(enlarged,scale)=crop
        try {
        t0=SystemClock.elapsedRealtime()
        val moves=read(enlarged).textBlocks.flatMap { it.lines }.mapNotNull { item ->
          item.boundingBox?.let { b -> line(item.text,android.graphics.Rect(
            region.left+(b.left/scale).roundToInt(),region.top+(b.top/scale).roundToInt(),
            region.left+(b.right/scale).roundToInt(),region.top+(b.bottom/scale).roundToInt())).let { refined ->
              val rb=CapturePanelGeometry.box(refined)
              refined.copy(alternatives=lines.filter {
                val old=CapturePanelGeometry.box(it)
                kotlin.math.abs(old.centerY()-rb.centerY())<=rb.height()*.6f && old.left>=region.left
              }.map { it.text }.distinct())
            } }
        }
        if(moves.isNotEmpty()) lines=lines.filterNot {
          val b=CapturePanelGeometry.box(it);b.centerY() in region.top..region.bottom
        }+moves
        retryPasses++;retryMs+=SystemClock.elapsedRealtime()-t0
        } finally { enlarged.recycle() }
      }
    }
    t0=SystemClock.elapsedRealtime()
    var result=bridge.parseCapture(AppJson.codec.encodeToString(lines),gender,particle)
    parseMs+=SystemClock.elapsedRealtime()-t0
    fun finish(parsed: CaptureRecognition): CaptureRecognition {
      val material=parsed.material ?: return parsed
      // Alpha and the hidden-ability diamond are image checks the parser cannot
      // see; the parser only reports which OCR boxes to inspect.
      return parsed.copy(material=material.copy(
        isAlpha=CaptureVisualMarks.alpha(bitmap,parsed.marks?.levelRect()),
        hasHiddenAbility=CaptureVisualMarks.hiddenAbility(bitmap,parsed.marks?.abilityRects() ?: emptyList())))
    }
    if(result.material?.ivs?.any { it==null }==true) {
      val label=lines.firstOrNull { Regex("个[体休][值直慎]|個[體休][值直慎]|(?i)\\bivs?\\b").containsMatchIn(it.text.filterNot(Char::isWhitespace)) }
      if(label!=null) {
        val b=CapturePanelGeometry.box(label); val h=b.height().coerceAtLeast(8)
        val region=android.graphics.Rect(b.left-h/3,b.top-h/2,
          minOf(bitmap.width,b.right+h*20),b.bottom+h/2)
        if(region.intersect(0,0,bitmap.width,bitmap.height)) {
          val crop=enlargedCrop(bitmap,region,3f)
          if(crop!=null) {
            val(enlarged,scale)=crop
            try {
            t0=SystemClock.elapsedRealtime()
            val retry=read(enlarged).textBlocks.flatMap { it.lines }.mapNotNull { row -> row.boundingBox?.let { box ->
              line(row.text,android.graphics.Rect(region.left+(box.left/scale).roundToInt(),region.top+(box.top/scale).roundToInt(),
                region.left+(box.right/scale).roundToInt(),region.top+(box.bottom/scale).roundToInt()))
            } }
            retryPasses++;retryMs+=SystemClock.elapsedRealtime()-t0
            val revised=lines.filterNot { CapturePanelGeometry.box(it).centerY() in region.top..region.bottom }+retry
            t0=SystemClock.elapsedRealtime()
            val improved=bridge.parseCapture(AppJson.codec.encodeToString(revised),gender,particle)
            parseMs+=SystemClock.elapsedRealtime()-t0
            if((improved.material?.ivs?.count { it!=null } ?: 0) > (result.material?.ivs?.count { it!=null } ?: 0)) {
              lines=revised; result=improved
            }
            } finally { enlarged.recycle() }
          }
        }
      }
    }
    if(result.material?.species?.isBlank()==true) {
      // Retry just the small name row once. Exact-frame caching must not freeze
      // a missed glyph forever, and a full-screen upscale would waste work.
      val anchor=CapturePanelGeometry.levelLine(lines)
      if(anchor!=null) {
        val b=CapturePanelGeometry.box(anchor);val h=b.height().coerceAtLeast(8)
        val cropBox=android.graphics.Rect(b.left-h,b.top-h/2,b.right+h*2,b.bottom+h/2)
        if(cropBox.intersect(0,0,bitmap.width,bitmap.height)) {
          val crop=enlargedCrop(bitmap,cropBox,2f)
          if(crop!=null) {
            val(enlarged,scale)=crop
            try {
            t0=SystemClock.elapsedRealtime()
            val retry=read(enlarged).textBlocks.flatMap { it.lines }.mapNotNull { item -> item.boundingBox?.let { bb ->
              line(item.text,android.graphics.Rect(cropBox.left+(bb.left/scale).roundToInt(),cropBox.top+(bb.top/scale).roundToInt(),
                cropBox.left+(bb.right/scale).roundToInt(),cropBox.top+(bb.bottom/scale).roundToInt()))
            } }
            retryPasses++;retryMs+=SystemClock.elapsedRealtime()-t0
            val replacement=retry.firstOrNull { CapturePanelGeometry.levelLine(listOf(it))!=null }
            if(replacement!=null) {
              val revised=lines.map { if(it===anchor) replacement else it }
              t0=SystemClock.elapsedRealtime()
              val improved=bridge.parseCapture(AppJson.codec.encodeToString(revised),gender,particle)
              parseMs+=SystemClock.elapsedRealtime()-t0
              if(improved.material?.species?.isNotBlank()==true)return finish(improved).also {
                Log.i("CaptureTiming","recognize ocr_ms=$ocrMs particle_ms=$particleMs retry_passes=$retryPasses retry_ms=$retryMs parse_ms=$parseMs") }
            }
            } finally { enlarged.recycle() }
          }
        }
      }
    }
    return finish(result).also {
      Log.i("CaptureTiming","recognize ocr_ms=$ocrMs particle_ms=$particleMs retry_passes=$retryPasses retry_ms=$retryMs parse_ms=$parseMs") }
  }

  /** A retry read needs >=32 px on both InputImage sides or ML Kit throws; the
   * returned scale can therefore exceed the requested one. Crops <4 px are
   * too small to be worth a pass. */
  private fun enlargedCrop(bitmap: Bitmap,region: android.graphics.Rect,scale: Float): Pair<Bitmap,Float>? {
    if(region.width()<4||region.height()<4) return null
    val crop=Bitmap.createBitmap(bitmap,region.left,region.top,region.width(),region.height())
    val s=maxOf(scale,32f/minOf(crop.width,crop.height))
    val enlarged=Bitmap.createScaledBitmap(crop,(crop.width*s).roundToInt(),(crop.height*s).roundToInt(),true)
    crop.recycle()
    return enlarged to s
  }
  override fun close() = recognizer.close()
}
