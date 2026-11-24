package com.example.pokemmobreederhelper.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.graphics.RectF
import androidx.exifinterface.media.ExifInterface
import androidx.core.graphics.scale
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.util.DisplayMetrics
import android.view.WindowManager
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext

class InventoryMediaScanner(private val context: Context, private val bridge: PlannerBridge,
  private val region: RectF? = null, private val targetHeight: Int? = null) {
  /** Diagnostics for the accuracy harness: ms of the last frame's recognize. */
  internal var lastRecognizeMs = -1L
  /** Decoded bitmap size of the last frame, before prepare() crop/upscale. */
  internal var lastFrameWidth = 0
  internal var lastFrameHeight = 0
  suspend fun scan(
    uris: List<Uri>, video: Boolean,
    onFrame: suspend (CaptureRecognition?, Bitmap?, String, Long?, Int, Int, String?) -> Unit,
  ) = withContext(Dispatchers.IO) {
    val recognizer = CaptureOcr(bridge)
    suspend fun frame(bitmap: Bitmap?, label: String, ms: Long?, done: Int, total: Int) {
      lastFrameWidth = bitmap?.width ?: 0
      lastFrameHeight = bitmap?.height ?: 0
      if (bitmap == null) {
        onFrame(null, null, label, ms, done, total, "无法解码画面，可重新截图后导入。")
        return
      }
      val prepared = prepare(bitmap)
      try {
        currentCoroutineContext().ensureActive()
        // Consumer failures (e.g. full disk) must stop the scan, not be reported as an OCR miss.
        val recognizeStart = SystemClock.elapsedRealtime()
        val recognition = try { recognizer.recognize(prepared) }
        catch (cancelled: kotlinx.coroutines.CancellationException) { throw cancelled }
        catch (error: Exception) {
          onFrame(null, null, label, ms, done, total, "识别失败：${error.message}")
          return
        }
        lastRecognizeMs = SystemClock.elapsedRealtime() - recognizeStart
        onFrame(recognition, prepared, label, ms, done, total, null)
      } finally { prepared.recycle() }
    }
    try {
      if (video) {
        require(uris.size == 1) { "每次请选择一段录屏。" }
        val retriever = MediaMetadataRetriever()
        try {
          retriever.setDataSource(context, uris.single())
          val duration = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
          val times = CaptureLimits.videoTimes(duration)
          val width = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: 1920
          val height = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: 1080
          // Portrait-coded video is rotated on playback; the dst size of
          // getScaledFrameAtTime is the rotated (display) size.
          val rotation = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0
          val displayWidth = if (rotation == 90 || rotation == 270) height else width
          val displayHeight = if (rotation == 90 || rotation == 270) width else height
          require(Build.VERSION.SDK_INT >= 27 || width.toLong() * height <= 8_294_400L) { "Android 8.0 请导入 4K 以下录屏，或先导出较低分辨率。" }
          val scale = minOf(1.0, CaptureLimits.MAX_IMAGE_EDGE.toDouble() / maxOf(displayWidth, displayHeight).coerceAtLeast(1))
          for ((index, ms) in times.withIndex()) {
            currentCoroutineContext().ensureActive()
            val bitmap = try {
              if (Build.VERSION.SDK_INT >= 27) retriever.getScaledFrameAtTime(ms * 1000L, MediaMetadataRetriever.OPTION_CLOSEST,
                (displayWidth * scale).toInt().coerceAtLeast(1), (displayHeight * scale).toInt().coerceAtLeast(1))
              else retriever.getFrameAtTime(ms * 1000L, MediaMetadataRetriever.OPTION_CLOSEST)?.let { original ->
                if (scale < 1.0) original.scale((original.width * scale).toInt().coerceAtLeast(1),
                  (original.height * scale).toInt().coerceAtLeast(1)).also { if (it !== original) original.recycle() }
                else original
              }
            }
              catch (_: RuntimeException) { null }
            frame(bitmap, "录屏 ${ms / 1000} 秒", ms, index + 1, times.size)
          }
        } finally { retriever.release() }
      } else {
        require(uris.size in 1..CaptureLimits.MAX_IMAGES) { "每批最多导入 20 张截图。" }
        for ((index, uri) in uris.withIndex()) {
          currentCoroutineContext().ensureActive()
          val bitmap = try { decodeImage(uri) } catch (_: Exception) { null }
          frame(bitmap, "截图 ${index + 1}", null, index + 1, uris.size)
        }
      }
    } finally { recognizer.close() }
  }

  /** Mimic live capture: crop to the calibrated screen region, then upscale to
   * the live frame height when the source is much smaller. */
  private fun prepare(bitmap: Bitmap): Bitmap {
    var out = bitmap
    val region = region
    if (region != null) {
      val screenAspect = landscapeAspect()
      val imageAspect = bitmap.width.toFloat() / bitmap.height
      if (screenAspect != null && kotlin.math.abs(imageAspect / screenAspect - 1f) <= .03f) {
        val l = (region.left * bitmap.width).toInt().coerceIn(0, bitmap.width - 1)
        val t = (region.top * bitmap.height).toInt().coerceIn(0, bitmap.height - 1)
        val r = (region.right * bitmap.width).toInt().coerceIn(l + 1, bitmap.width)
        val b = (region.bottom * bitmap.height).toInt().coerceIn(t + 1, bitmap.height)
        out = Bitmap.createBitmap(bitmap, l, t, r - l, b - t)
      }
    }
    val targetHeight = targetHeight
    if (targetHeight != null && out.height < targetHeight * .9f) {
      val scaled = out.scale((out.width * targetHeight.toFloat() / out.height).roundToInt(), targetHeight)
      if (out !== bitmap) out.recycle()
      out = scaled
    }
    if (out !== bitmap) bitmap.recycle()
    return out
  }

  private fun landscapeAspect(): Float? {
    val manager = context.getSystemService(Context.WINDOW_SERVICE) as? WindowManager ?: return null
    val metrics = DisplayMetrics()
    @Suppress("DEPRECATION")
    manager.defaultDisplay.getRealMetrics(metrics)
    if (metrics.widthPixels <= 0 || metrics.heightPixels <= 0) return null
    return maxOf(metrics.widthPixels, metrics.heightPixels).toFloat() /
      minOf(metrics.widthPixels, metrics.heightPixels)
  }

  private fun decodeImage(uri: Uri): Bitmap? {
    if (Build.VERSION.SDK_INT >= 28) {
      return ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, uri)) { decoder, info, _ ->
        val scale = minOf(1.0, CaptureLimits.MAX_IMAGE_EDGE.toDouble() / maxOf(info.size.width, info.size.height))
        decoder.setTargetSize((info.size.width * scale).toInt().coerceAtLeast(1), (info.size.height * scale).toInt().coerceAtLeast(1))
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
      }
    }
    val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) }
    require(options.outWidth > 0 && options.outHeight > 0) { "无法读取截图。" }
    var sample = 1
    while (maxOf(options.outWidth, options.outHeight) / sample > CaptureLimits.MAX_IMAGE_EDGE) sample *= 2
    options.inJustDecodeBounds = false
    options.inSampleSize = sample
    val bitmap = context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) } ?: return null
    val orientation = runCatching { context.contentResolver.openInputStream(uri)?.use {
      ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
    } }.getOrNull()
    val matrix = Matrix().apply {
      when (orientation) {
        ExifInterface.ORIENTATION_ROTATE_90 -> postRotate(90f)
        ExifInterface.ORIENTATION_ROTATE_180 -> postRotate(180f)
        ExifInterface.ORIENTATION_ROTATE_270 -> postRotate(270f)
        ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> postScale(-1f, 1f)
        ExifInterface.ORIENTATION_FLIP_VERTICAL -> postScale(1f, -1f)
        ExifInterface.ORIENTATION_TRANSPOSE -> { postRotate(90f); postScale(-1f, 1f) }
        ExifInterface.ORIENTATION_TRANSVERSE -> { postRotate(270f); postScale(-1f, 1f) }
      }
    }
    val rotated = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
    if (rotated !== bitmap) bitmap.recycle()
    return rotated
  }
}
