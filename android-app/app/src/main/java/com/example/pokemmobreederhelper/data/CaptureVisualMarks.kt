package com.example.pokemmobreederhelper.data

import android.graphics.Bitmap
import android.graphics.Rect
import kotlin.math.*

/**
 * Ports of the desktop visual checks in ocr_engine.py: the red Alpha icon in
 * the upper-left summary area and the cyan hidden-ability diamond beside the
 * ability value. Gender stays in CapturePanelGeometry.
 */
internal object CaptureVisualMarks {

  /** Desktop OCRProcessor._alpha_from_image, reduced to its boolean result. */
  fun alpha(bitmap: Bitmap, level: Rect?): Boolean {
    if (level == null) return false
    val textHeight = max(8.0, level.height().toDouble())
    val right = min(bitmap.width, max(1, (level.left - textHeight * 0.15).toInt()))
    val bottom = min(bitmap.height, max(1, (level.top - textHeight * 1.8).toInt()))
    if (right < 2 || bottom < 2) return false
    val width = right; val height = bottom
    val pixels = IntArray(width * height)
    bitmap.getPixels(pixels, 0, width, 0, 0, width, height)
    val mask = ByteArray(width * height)
    for (i in pixels.indices) {
      val p = pixels[i]
      val red = (p shr 16) and 255; val green = (p shr 8) and 255; val blue = p and 255
      if (red >= 70 && red - green >= 25 && red - blue >= 8) mask[i] = 1
    }
    val visited = ByteArray(width * height)
    val stack = IntArray(width * height)
    val minimumArea = max(20, (textHeight * textHeight * 0.18).toInt())
    var best = 0.0
    for (seed in mask.indices) {
      if (mask[seed].toInt() == 0 || visited[seed].toInt() != 0) continue
      var head = 0; var tail = 0
      stack[tail++] = seed; visited[seed] = 1
      var area = 0
      var minX = seed % width; var maxX = minX; var minY = seed / width; var maxY = minY
      while (head < tail) {
        val current = stack[head++]; val x = current % width; val y = current / width
        area++
        if (x < minX) minX = x; if (x > maxX) maxX = x
        if (y < minY) minY = y; if (y > maxY) maxY = y
        for (dy in -1..1) {
          val ny = y + dy; if (ny < 0 || ny >= height) continue
          for (dx in -1..1) {
            val nx = x + dx; if (dx == 0 && dy == 0 || nx < 0 || nx >= width) continue
            val neighbor = ny * width + nx
            if (mask[neighbor].toInt() != 0 && visited[neighbor].toInt() == 0) {
              visited[neighbor] = 1; stack[tail++] = neighbor
            }
          }
        }
      }
      val componentWidth = maxX - minX + 1; val componentHeight = maxY - minY + 1
      val density = area.toDouble() / (componentWidth * componentHeight)
      val scaleOk = textHeight * 0.65 <= componentWidth && componentWidth <= textHeight * 1.8 &&
        textHeight * 0.65 <= componentHeight && componentHeight <= textHeight * 1.8
      val shapeOk = componentWidth.toDouble() / componentHeight in 0.70..1.45 &&
        density in 0.28..0.82
      if (area >= minimumArea && minX > 1 && scaleOk && shapeOk) {
        val areaScore = min(1.0, area / max(1.0, textHeight * textHeight * 0.70))
        best = max(best, 0.65 + areaScore * 0.35)
      }
    }
    return best >= 0.65
  }

  /** Desktop OCRProcessor._hidden_ability_from_image, reduced to its boolean. */
  fun hiddenAbility(bitmap: Bitmap, ability: List<Rect>): Boolean {
    if (ability.isEmpty()) return false
    val label = ability.first(); val value = ability.last()
    val height = maxOf(9.0, label.height().toDouble(), value.height().toDouble())
    val hasValueItem = ability.size > 1
    val anchorRight = value.right.toDouble()
    val left = max(0, (anchorRight - height * (if (hasValueItem) 0.35 else 0.20)).toInt())
    val top = max(0, (minOf(label.top, value.top) - height * 0.45).toInt())
    val right = min(bitmap.width, (anchorRight + height * (if (hasValueItem) 2.8 else 5.0)).toInt())
    val bottom = min(bitmap.height, (maxOf(label.bottom, value.bottom) + height * 0.45).toInt())
    val width = right - left; val rows = bottom - top
    if (width < 8 || rows < 5) return false
    val pixels = IntArray(width * rows)
    bitmap.getPixels(pixels, 0, width, left, top, width, rows)
    val mask = ByteArray(width * rows)
    for (i in pixels.indices) {
      val p = pixels[i]
      val red = (p shr 16) and 255; val green = (p shr 8) and 255; val blue = p and 255
      if (blue >= 135 && green >= 105 && blue - red >= 30 && green - red >= 20) mask[i] = 1
    }
    val minimumPixels = max(4, round(height * 0.18).toInt())
    val maximumDimension = max(8, round(height * 1.25).toInt())
    val visited = ByteArray(width * rows)
    val stack = IntArray(width * rows)
    var bestScore = 0.0
    for (seed in mask.indices) {
      if (mask[seed].toInt() == 0 || visited[seed].toInt() != 0) continue
      var head = 0; var tail = 0
      stack[tail++] = seed; visited[seed] = 1
      var area = 0
      var minX = seed % width; var maxX = minX; var minY = seed / width; var maxY = minY
      while (head < tail) {
        val current = stack[head++]; val x = current % width; val y = current / width
        area++
        if (x < minX) minX = x; if (x > maxX) maxX = x
        if (y < minY) minY = y; if (y > maxY) maxY = y
        for (dy in -1..1) {
          val ny = y + dy; if (ny < 0 || ny >= rows) continue
          for (dx in -1..1) {
            val nx = x + dx; if (dx == 0 && dy == 0 || nx < 0 || nx >= width) continue
            val neighbor = ny * width + nx
            if (mask[neighbor].toInt() != 0 && visited[neighbor].toInt() == 0) {
              visited[neighbor] = 1; stack[tail++] = neighbor
            }
          }
        }
      }
      if (area < minimumPixels) continue
      val componentWidth = maxX - minX + 1; val componentHeight = maxY - minY + 1
      if (minOf(componentWidth, componentHeight) < 3 ||
        maxOf(componentWidth, componentHeight) > maximumDimension) continue
      val aspect = componentWidth.toDouble() / componentHeight
      val density = area.toDouble() / (componentWidth * componentHeight)
      if (aspect !in 0.5..2.0 || density < 0.24) continue
      val sizeScore = min(1.0, area.toDouble() / max(1, minimumPixels * 4))
      val shapeScore = 1.0 - min(1.0, abs(1.0 - aspect))
      val densityScore = min(1.0, density / 0.45)
      bestScore = max(bestScore, 0.45 * sizeScore + 0.30 * shapeScore + 0.25 * densityScore)
    }
    return bestScore > 0.0
  }
}
