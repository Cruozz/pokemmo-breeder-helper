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
    val gender=CapturePanelGeometry.gender(bitmap,lines)
    t0=SystemClock.elapsedRealtime()
    val particle=particleMatcher.recognize(bitmap,lines)
    val particleMs=SystemClock.elapsedRealtime()-t0
    val region=CapturePanelGeometry.movesRegion(lines,elements,bitmap.width,bitmap.height)
    if(region!=null) {
      // Read only the move names, excluding the colorful type badges to their left.
      val crop=Bitmap.createBitmap(bitmap,region.left,region.top,region.width(),region.height())
      val scale=if(region.height()<160) 3f else 2f
      val enlarged=Bitmap.createScaledBitmap(crop,(crop.width*scale).roundToInt(),(crop.height*scale).roundToInt(),true)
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
      } finally { if(enlarged!==crop)enlarged.recycle();if(crop!==bitmap)crop.recycle() }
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
          val crop=Bitmap.createBitmap(bitmap,region.left,region.top,region.width(),region.height())
          val enlarged=Bitmap.createScaledBitmap(crop,crop.width*3,crop.height*3,true)
          try {
            t0=SystemClock.elapsedRealtime()
            val retry=read(enlarged).textBlocks.flatMap { it.lines }.mapNotNull { row -> row.boundingBox?.let { box ->
              line(row.text,android.graphics.Rect(region.left+box.left/3,region.top+box.top/3,
                region.left+box.right/3,region.top+box.bottom/3))
            } }
            retryPasses++;retryMs+=SystemClock.elapsedRealtime()-t0
            val revised=lines.filterNot { CapturePanelGeometry.box(it).centerY() in region.top..region.bottom }+retry
            t0=SystemClock.elapsedRealtime()
            val improved=bridge.parseCapture(AppJson.codec.encodeToString(revised),gender,particle)
            parseMs+=SystemClock.elapsedRealtime()-t0
            if((improved.material?.ivs?.count { it!=null } ?: 0) > (result.material?.ivs?.count { it!=null } ?: 0)) {
              lines=revised; result=improved
            }
          } finally { enlarged.recycle(); if(crop!==bitmap)crop.recycle() }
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
          val crop=Bitmap.createBitmap(bitmap,cropBox.left,cropBox.top,cropBox.width(),cropBox.height())
          val enlarged=Bitmap.createScaledBitmap(crop,crop.width*2,crop.height*2,true)
          try {
            t0=SystemClock.elapsedRealtime()
            val retry=read(enlarged).textBlocks.flatMap { it.lines }.mapNotNull { item -> item.boundingBox?.let { bb ->
              line(item.text,android.graphics.Rect(cropBox.left+bb.left/2,cropBox.top+bb.top/2,cropBox.left+bb.right/2,cropBox.top+bb.bottom/2))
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
          } finally { enlarged.recycle();if(crop!==bitmap)crop.recycle() }
        }
      }
    }
    return finish(result).also {
      Log.i("CaptureTiming","recognize ocr_ms=$ocrMs particle_ms=$particleMs retry_passes=$retryPasses retry_ms=$retryMs parse_ms=$parseMs") }
  }
  override fun close() = recognizer.close()
}
