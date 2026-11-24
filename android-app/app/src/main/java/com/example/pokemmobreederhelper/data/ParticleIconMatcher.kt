package com.example.pokemmobreederhelper.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Rect
import com.example.pokemmobreederhelper.R
import kotlin.math.*

/**
 * Port of the desktop particle badge matcher (particle_vision.py), adapted to
 * the mobile summary page: the badge slot sits above the name row, right-aligned
 * to the portrait frame, so the ROI is bounded there and normalized to the
 * 24 px template scale (area-averaged downsample, matching cv2 INTER_AREA).
 * Masked SQDIFF over OpenCV-equivalent resizes, a background-composited
 * silhouette correlation, and the winner-margin decision follow the desktop.
 * Weak or ambiguous matches return "" — never "unknown".
 *
 * The desktop relies on cv2.matchTemplate's vectorised scan. This port keeps
 * the same argmin and error values via exact lower bounds: an O(1) sum/moment
 * bound per position (integral images + sliding-window min/max over the
 * non-mask complement), then a distinctiveness-ordered masked SSD whose
 * partial sums prune the rest. Positions skipped this way provably exceed
 * min(best, threshold), so results are identical to a full scan.
 */
internal class ParticleIconMatcher(context: Context) {
  private val entries = ParticleCatalog.entries(context)
  private var lastWinner: String? = null
  private val originals: List<IntArray> = run {
    val atlas = BitmapFactory.decodeResource(context.resources, R.drawable.particle_atlas,
      BitmapFactory.Options().apply { inScaled = false })
    try {
      entries.map { template ->
        val data = IntArray(24 * 24)
        atlas.getPixels(data, 0, 24, template.iconIndex % 7 * 24, template.iconIndex / 7 * 24, 24, 24)
        data
      }
    } finally { atlas.recycle() }
  }
  private val cache = HashMap<Long, Template>()

  /** One resized template: mask data for SQDIFF plus composite terms for CCOEFF. */
  private class Template(
    val maskOrder: IntArray, val maskTr: IntArray, val maskTg: IntArray, val maskTb: IntArray,
    val negatives: IntArray, val negativeCount: Int,
    val terms: DoubleArray, val scale: DoubleArray,
    val sumFF: DoubleArray, val sumFE: DoubleArray, val sumEE: Double,
    val sumT: LongArray, val normT: Double,
  ) { val maskCount get() = maskOrder.size }

  fun recognize(bitmap: Bitmap, lines: List<CaptureLine>): String {
    val region = iconRegion(bitmap, lines) ?: return ""
    val roi = region.first; val h = region.second
    var roiW = roi.width(); var roiH = roi.height()
    if (roiW <= 0 || roiH <= 0) return ""
    var npix = roiW * roiH
    var pixels = IntArray(npix)
    bitmap.getPixels(pixels, 0, roiW, roi.left, roi.top, roiW, roiH)
    // Templates are authored at 24 px; the badge cell is 2.5h, so downscale the
    // ROI to that scale first (area averaging, like cv2 INTER_AREA).
    val cell = 2.5 * h
    val f = 24.0 / cell
    if (f < 1) {
      val nw = max(1, round(roiW * f).toInt()); val nh = max(1, round(roiH * f).toInt())
      pixels = resampleArea(pixels, roiW, roiH, nw, nh)
      roiW = nw; roiH = nh; npix = nw * nh
    }
    val ch = arrayOf(IntArray(npix), IntArray(npix), IntArray(npix))
    var minR = 255; var maxR = 0; var minG = 255; var maxG = 0; var minB = 255; var maxB = 0
    var meanR = 0L; var meanG = 0L; var meanB = 0L
    for (i in 0 until npix) {
      val p = pixels[i]
      val r = (p shr 16) and 255; val g = (p shr 8) and 255; val b = p and 255
      ch[0][i] = r; ch[1][i] = g; ch[2][i] = b
      if (r < minR) minR = r; if (r > maxR) maxR = r
      if (g < minG) minG = g; if (g > maxG) maxG = g
      if (b < minB) minB = b; if (b > maxB) maxB = b
      meanR += r; meanG += g; meanB += b
    }
    if (maxOf(maxR - minR, maxG - minG, maxB - minB) < 20) return ""
    meanR /= npix; meanG /= npix; meanB /= npix
    // Per-channel integral images of p and p² for O(1) window statistics.
    val iw = roiW + 1
    val integ = Array(3) { LongArray(iw * (roiH + 1)) }
    val integSq = Array(3) { LongArray(iw * (roiH + 1)) }
    for (y in 0 until roiH) {
      val src = y * roiW; val dst = (y + 1) * iw + 1; val up = dst - iw
      for (c in 0..2) {
        var acc = 0L; var accSq = 0L
        val plane = ch[c]; val row = integ[c]; val rowSq = integSq[c]
        for (x in 0 until roiW) {
          val v = plane[src + x].toLong()
          acc += v; accSq += v * v
          row[dst + x] = row[up + x] + acc
          rowSq[dst + x] = rowSq[up + x] + accSq
        }
      }
    }
    // At the normalized scale the badge is ~24 px; unscaled it is ~0.83–1.17·cell.
    val sizeMin = if (f < 1) 20 else max(8, round(cell * .83).toInt())
    val sizeMax = if (f < 1) 28 else minOf(round(cell * 1.17).toInt(), roiW, roiH)
    if (sizeMax < sizeMin) return ""
    val scores = ArrayList<Pair<Double, String>>(entries.size)
    for (index in entries.indices) scores += Double.POSITIVE_INFINITY to entries[index].id
    // The decision needs only the best error s0 and whether the runner-up is
    // within s0 + 5, so a template whose error cannot go below
    // min(38, globalBest) + 5 cannot change the outcome. Since
    // error >= sqrt(SSD / (3 * count)), pruning positions whose SSD exceeds
    // limitErr^2 * 3 * count is exact — skipped work could not have produced a
    // decision-relevant score. Trying the previous winner first tightens
    // globalBest early when the same specimen repeats; order changes nothing.
    var globalBest = Double.POSITIVE_INFINITY
    val order = entries.indices.toMutableList()
    lastWinner?.let { winner ->
      val first = entries.indexOfFirst { it.id == winner }
      if (first >= 0) { order.remove(first); order.add(0, first) }
    }
    for (size in sizeMin..sizeMax) {
      val pw = roiW - size + 1; val ph = roiH - size + 1
      if (pw <= 0 || ph <= 0) continue
      val npos = pw * ph
      // Window sums (shared by every template at this size).
      val boxSum = IntArray(npos * 3); val boxSq = IntArray(npos * 3)
      for (c in 0..2) {
        val row = integ[c]; val rowSq = integSq[c]
        var pos = c
        for (y in 0 until ph) {
          val a = y * iw; val b2 = (y + size) * iw
          for (x in 0 until pw) {
            boxSum[pos] = (row[b2 + x + size] - row[a + x + size] - row[b2 + x] + row[a + x]).toInt()
            boxSq[pos] = (rowSq[b2 + x + size] - rowSq[a + x + size] - rowSq[b2 + x] + rowSq[a + x])
              .coerceAtLeast(0).toInt()
            pos += 3
          }
        }
      }
      // Sliding per-channel min/max: the non-mask pixels' sums fall inside
      // [N*min, N*max], so each position yields an exact bound on the masked SSD.
      val winMin = Array(3) { IntArray(npos) }; val winMax = Array(3) { IntArray(npos) }
      for (c in 0..2) {
        val (mn, mx) = slidingMinMax(ch[c], roiW, roiH, size)
        winMin[c] = mn; winMax[c] = mx
      }
      for (index in order) {
        var best = scores[index].first
        for (interp in 0..1) {
          val t = template(index, size, interp == 1)
          val count = t.maskCount
          if (count < 6) continue
          val visit = visitOrder(t, size, roiW, meanR.toInt(), meanG.toInt(), meanB.toInt())
          val nonmask = size * size - count
          // A combo only matters when its error can still drop below
          // min(38, globalBest) + 5 or beat this template's own best.
          val limitErr = minOf(minOf(38.0, globalBest) + 5.0, best)
          val limit = (limitErr * limitErr * count * 3).toLong()
          var value = Long.MAX_VALUE; var bx = 0; var by = 0
          for (pos in 0 until npos) {
            val bound = minOf(value, limit)
            val o = pos * 3
            // Exact Cauchy bound: Σ_mask(p-t)² ≥ Σ_c dist(ΣT_c, I_c)²/count
            // with I_c = [boxSum_c - N*max_c, boxSum_c - N*min_c].
            val boundCount = bound * count
            var distSq = 0L; var pruned = false
            for (c in 0..2) {
              val st = t.sumT[c]
              val lo = boxSum[o + c] - nonmask * winMax[c][pos]
              val hi = boxSum[o + c] - nonmask * winMin[c][pos]
              val d = if (st > hi) st - hi else if (st < lo) lo - st else 0L
              distSq += d * d
              if (distSq > boundCount) { pruned = true; break }
            }
            if (pruned) continue
            // Exact norm bound: ||p_mask||² ≥ Σ_c max(0, boxSq_c - N*max_c²)
            // and ≤ boxSq, so Σ(p-t)² ≥ dist(||t||, [√lo, √box])².
            var eMin = 0.0; var eMax = 0.0
            for (c in 0..2) {
              val mx = winMax[c][pos].toLong()
              val lo = boxSq[o + c] - nonmask * mx * mx
              if (lo > 0) eMin += lo.toDouble()
              eMax += boxSq[o + c].toDouble()
            }
            val loN = sqrt(eMin); val hiN = sqrt(eMax)
            val normD = if (t.normT > hiN) t.normT - hiN else if (t.normT < loN) loN - t.normT else 0.0
            if (normD * normD > bound) continue
            // Masked SQDIFF, distinctive pixels first, early-abandon vs bound.
            val base = (pos / pw) * roiW + pos % pw
            var sum = 0L; var abort = false
            for (k in 0 until count) {
              val p = pixels[base + visit.flat[k]]
              val dr = ((p shr 16) and 255) - visit.tr[k]
              val dg = ((p shr 8) and 255) - visit.tg[k]
              val db = (p and 255) - visit.tb[k]
              sum += dr * dr + dg * dg + db * db
              if (sum > bound) { abort = true; break }
            }
            if (!abort && sum < value) { value = sum; bx = pos % pw; by = pos / pw }
          }
          if (value == Long.MAX_VALUE) continue
          val error = matchError(pixels, roiW, bx, by, size, t, value.toDouble(), count) ?: continue
          if (error < best) best = error
        }
        scores[index] = best to scores[index].second
        if (best < globalBest) globalBest = best
      }
    }
    scores.sortBy { it.first }
    // A weak resemblance is not evidence that a particle exists.
    return if (scores.size >= 2 && scores[0].first <= 38 && scores[1].first - scores[0].first >= 5)
      scores[0].second.also { lastWinner = it } else ""
  }

  /** Mobile badge slot: above the name row, right-aligned to the portrait frame. */
  private fun iconRegion(bitmap: Bitmap, lines: List<CaptureLine>): Pair<Rect, Int>? {
    val name = CapturePanelGeometry.levelLine(lines) ?: return null
    val b = CapturePanelGeometry.box(name)
    val h = max(8, round(b.height().toDouble()).toInt())
    val nameRight = ceil(b.right.toDouble()).toInt()
    // The portrait's persistent vertical frame, searched beside the name row.
    var left = max(0, ceil(nameRight + h.toDouble()).toInt())
    var right = min(bitmap.width, ceil(nameRight + h * 12.0).toInt())
    if (right <= left) return null
    val y0 = max(0, floor(b.top - h * 2.0).toInt())
    val y1 = min(bitmap.height, ceil(b.bottom + h * .3).toInt())
    var edge = -1
    val stripX = left - 1; val stripW = right - stripX; val stripH = y1 - y0
    if (stripW >= 2 && stripH >= 1) {
      val strip = IntArray(stripW * stripH)
      if (stripX >= 0) bitmap.getPixels(strip, 0, stripW, stripX, y0, stripW, stripH)
      else bitmap.getPixels(strip, 1, stripW, 0, y0, stripW - 1, stripH) // virtual black column
      for (c in 0 until stripW - 1) {
        var hits = 0
        for (r in 0 until stripH) {
          val a = strip[r * stripW + c]; val d = strip[r * stripW + c + 1]
          if (maxOf(abs(((a shr 16) and 255) - ((d shr 16) and 255)),
              abs(((a shr 8) and 255) - ((d shr 8) and 255)),
              abs((a and 255) - (d and 255))) >= 10) hits++
        }
        if (hits.toDouble() / stripH >= .85) { edge = c; break }
      }
    }
    val panelEdge = if (edge >= 0) left + edge
      else if (right < bitmap.width) return null else right
    // The badge cell is ~2.5h tall, its right edge ~0.7h left of the frame.
    val cell = 2.5 * h
    val l = max(0, floor(panelEdge - .7 * h - 1.35 * cell).toInt())
    val t = max(0, floor(b.top - 1.15 * cell).toInt())
    val r = min(bitmap.width, panelEdge)
    val bo = min(bitmap.height, ceil(b.top + .1 * h).toInt())
    if (r <= l || bo <= t) return null
    return Rect(l, t, r, bo) to h
  }

  /** Patch checks + silhouette correlation + error for the chosen position. */
  private fun matchError(pixels: IntArray, roiW: Int, bx: Int, by: Int, size: Int,
    t: Template, value: Double, count: Int): Double? {
    val n = size * size
    var minR = 255; var maxR = 0; var minG = 255; var maxG = 0; var minB = 255; var maxB = 0
    for (y in 0 until size) for (x in 0 until size) {
      val p = pixels[(by + y) * roiW + bx + x]
      val r = (p shr 16) and 255; val g = (p shr 8) and 255; val b = p and 255
      if (r < minR) minR = r; if (r > maxR) maxR = r
      if (g < minG) minG = g; if (g > maxG) maxG = g
      if (b < minB) minB = b; if (b > maxB) maxB = b
    }
    if (maxOf(maxR - minR, maxG - minG, maxB - minB) < 20) return null
    if (t.negativeCount < 6) return null
    val background = IntArray(t.negativeCount)
    for (k in 0 until t.negativeCount) {
      val i = t.negatives[k]; background[k] = pixels[(by + i / size) * roiW + bx + i % size]
    }
    // NumPy-style per-channel median over the negative (background) pixels.
    val bg = DoubleArray(3)
    for (c in 0..2) {
      val values = IntArray(t.negativeCount) { (background[it] shr (16 - c * 8)) and 255 }.sorted()
      val m = t.negativeCount / 2
      bg[c] = if (t.negativeCount % 2 == 1) values[m].toDouble() else (values[m - 1] + values[m]) / 2.0
    }
    var spread = 0.0
    for (p in background) for (c in 0..2) {
      val d = ((p shr (16 - c * 8)) and 255) - bg[c]; spread += d * d
    }
    spread /= t.negativeCount * 3
    // CCOEFF_NORMED of the patch vs the template composited over the background:
    // composite_c[i] = A_c[i] + B[i] * bg_c, so only patch dot products are needed.
    var numerator = 0.0; var patchSS = 0.0; var templateSS = 0.0
    for (c in 0..2) {
      var sumP = 0.0; var sumPF = 0.0; var sumPE = 0.0; var sumPP = 0.0
      var i = 0
      for (y in 0 until size) {
        val base = (by + y) * roiW + bx
        for (x in 0 until size) {
          val p = ((pixels[base + x] shr (16 - c * 8)) and 255).toDouble()
          sumP += p; sumPF += p * t.terms[c * n + i]; sumPE += p * t.scale[i]; sumPP += p * p
          i++
        }
      }
      // ΣF = ΣE = 0, so the numerator needs only the patch dot products.
      numerator += sumPF + bg[c] * sumPE
      patchSS += sumPP - sumP * sumP / n
      templateSS += t.sumFF[c] + 2 * bg[c] * t.sumFE[c] + bg[c] * bg[c] * t.sumEE
    }
    val denominator = sqrt(patchSS * templateSS)
    if (denominator <= 0) return null
    if (numerator / denominator < .85) return null
    return sqrt(max(0.0, value) / (count * 3) + 3 * spread)
  }

  /** Resized template cache: key packs (entry, size, linear). */
  private fun template(index: Int, size: Int, linear: Boolean): Template {
    val key = (index.toLong() shl 33) or ((size.toLong() shl 1) or (if (linear) 1L else 0L))
    cache[key]?.let { return it }
    if (cache.size > 384) cache.clear()
    val built = build(index, size, linear)
    cache[key] = built
    return built
  }

  /**
   * Visit order for a combo: the mask pixels most unlike the region mean first
   * (mismatched positions cross the abandon bound within a handful of pixels),
   * the rest in their spread order. The total sum is unchanged, so the argmin
   * and every accepted value stay identical — only the abandon order improves.
   */
  private class Visit(val flat: IntArray, val tr: IntArray, val tg: IntArray, val tb: IntArray)

  private fun visitOrder(t: Template, size: Int, roiW: Int, mr: Int, mg: Int, mb: Int): Visit {
    val count = t.maskCount
    val probe = minOf(24, count)
    val topScore = IntArray(probe) { Int.MIN_VALUE }; val topIdx = IntArray(probe)
    var filled = 0
    for (k in 0 until count) {
      val d = abs(t.maskTr[k] - mr) + abs(t.maskTg[k] - mg) + abs(t.maskTb[k] - mb)
      if (filled < probe) {
        var i = filled++
        while (i > 0 && topScore[i - 1] < d) { topScore[i] = topScore[i - 1]; topIdx[i] = topIdx[i - 1]; i-- }
        topScore[i] = d; topIdx[i] = k
      } else if (d > topScore[probe - 1]) {
        var i = probe - 1
        while (i > 0 && topScore[i - 1] < d) { topScore[i] = topScore[i - 1]; topIdx[i] = topIdx[i - 1]; i-- }
        topScore[i] = d; topIdx[i] = k
      }
    }
    val inProbe = ByteArray(count)
    for (i in 0 until probe) inProbe[topIdx[i]] = 1
    val flat = IntArray(count); val tr = IntArray(count); val tg = IntArray(count); val tb = IntArray(count)
    var probeN = 0; var restN = probe
    for (k in 0 until count) {
      val ti = t.maskOrder[k]
      val slot = if (inProbe[k].toInt() != 0) probeN++ else restN++
      flat[slot] = (ti / size) * roiW + ti % size
      tr[slot] = t.maskTr[k]; tg[slot] = t.maskTg[k]; tb[slot] = t.maskTb[k]
    }
    return Visit(flat, tr, tg, tb)
  }

  /**
   * Per-channel sliding-window minimum and maximum over win×win windows,
   * computed with monotonic deques in O(w*h) per bound.
   */
  private fun slidingMinMax(src: IntArray, w: Int, hgt: Int, win: Int): Pair<IntArray, IntArray> {
    val pw = w - win + 1; val ph = hgt - win + 1
    val rowMin = IntArray(hgt * pw); val rowMax = IntArray(hgt * pw)
    val dq = IntArray(w)
    for (y in 0 until hgt) {
      val base = y * w; val out = y * pw
      var lo = 0; var hi = 0
      for (x in 0 until w) {
        val v = src[base + x]
        while (hi > lo && src[base + dq[hi - 1]] >= v) hi--
        dq[hi++] = x
        if (x >= win - 1) {
          while (dq[lo] <= x - win) lo++
          rowMin[out + x - win + 1] = src[base + dq[lo]]
        }
      }
      lo = 0; hi = 0
      for (x in 0 until w) {
        val v = src[base + x]
        while (hi > lo && src[base + dq[hi - 1]] <= v) hi--
        dq[hi++] = x
        if (x >= win - 1) {
          while (dq[lo] <= x - win) lo++
          rowMax[out + x - win + 1] = src[base + dq[lo]]
        }
      }
    }
    val outMin = IntArray(pw * ph); val outMax = IntArray(pw * ph)
    val dq2 = IntArray(hgt)
    for (x in 0 until pw) {
      var lo = 0; var hi = 0
      for (y in 0 until hgt) {
        val v = rowMin[y * pw + x]
        while (hi > lo && rowMin[dq2[hi - 1] * pw + x] >= v) hi--
        dq2[hi++] = y
        if (y >= win - 1) {
          while (dq2[lo] <= y - win) lo++
          outMin[(y - win + 1) * pw + x] = rowMin[dq2[lo] * pw + x]
        }
      }
      lo = 0; hi = 0
      for (y in 0 until hgt) {
        val v = rowMax[y * pw + x]
        while (hi > lo && rowMax[dq2[hi - 1] * pw + x] <= v) hi--
        dq2[hi++] = y
        if (y >= win - 1) {
          while (dq2[lo] <= y - win) lo++
          outMax[(y - win + 1) * pw + x] = rowMax[dq2[lo] * pw + x]
        }
      }
    }
    return outMin to outMax
  }

  /** cv2 INTER_AREA: each output pixel is the coverage-weighted mean of the
   * source pixels under its footprint, per channel, rounded. */
  private fun resampleArea(src: IntArray, sw: Int, sh: Int, dw: Int, dh: Int): IntArray {
    val xs = sw.toDouble() / dw; val ys = sh.toDouble() / dh
    val dst = IntArray(dw * dh)
    for (y in 0 until dh) {
      val y0 = y * ys; val y1 = y0 + ys
      val sy0 = y0.toInt(); val sy1 = minOf(sh - 1, ceil(y1).toInt() - 1)
      for (x in 0 until dw) {
        val x0 = x * xs; val x1 = x0 + xs
        val sx0 = x0.toInt(); val sx1 = minOf(sw - 1, ceil(x1).toInt() - 1)
        var sr = 0.0; var sg = 0.0; var sb = 0.0; var area = 0.0
        for (sy in sy0..sy1) {
          val wy = minOf(y1, sy + 1.0) - maxOf(y0, sy.toDouble())
          if (wy <= 0) continue
          for (sx in sx0..sx1) {
            val wx = minOf(x1, sx + 1.0) - maxOf(x0, sx.toDouble())
            if (wx <= 0) continue
            val w = wx * wy; val p = src[sy * sw + sx]
            sr += ((p shr 16) and 255) * w; sg += ((p shr 8) and 255) * w; sb += (p and 255) * w
            area += w
          }
        }
        if (area <= 0) continue
        val rr = (sr / area + .5).toInt().coerceIn(0, 255)
        val gg = (sg / area + .5).toInt().coerceIn(0, 255)
        val bb = (sb / area + .5).toInt().coerceIn(0, 255)
        dst[y * dw + x] = (0xFF shl 24) or (rr shl 16) or (gg shl 8) or bb
      }
    }
    return dst
  }

  private fun build(index: Int, size: Int, linear: Boolean): Template {
    val source = originals[index]
    val n = size * size
    val argb = IntArray(n)
    for (y in 0 until size) for (x in 0 until size) {
      argb[y * size + x] = if (!linear) source[(y * 24 / size) * 24 + (x * 24 / size)]
      else {
        // cv2 INTER_LINEAR: half-pixel centres, clamped, all four channels.
        val sx = ((x + .5) * 24 / size - .5).coerceIn(0.0, 23.0)
        val sy = ((y + .5) * 24 / size - .5).coerceIn(0.0, 23.0)
        val x0 = floor(sx).toInt(); val y0 = floor(sy).toInt()
        val x1 = minOf(x0 + 1, 23); val y1 = minOf(y0 + 1, 23)
        val fx = sx - x0; val fy = sy - y0
        var a = 0.0; var r = 0.0; var g = 0.0; var b = 0.0
        for (dy in 0..1) for (dx in 0..1) {
          val c = source[(if (dy == 0) y0 else y1) * 24 + if (dx == 0) x0 else x1]
          val w = (if (dx == 0) 1 - fx else fx) * (if (dy == 0) 1 - fy else fy)
          a += ((c ushr 24) and 255) * w; r += ((c shr 16) and 255) * w
          g += ((c shr 8) and 255) * w; b += (c and 255) * w
        }
        fun byte(v: Double) = (v + .5).toInt().coerceIn(0, 255)
        (byte(a) shl 24) or (byte(r) shl 16) or (byte(g) shl 8) or byte(b)
      }
    }
    val edge = max(1, size / 12)
    val mask = IntArray(n); var maskCount = 0
    val negatives = IntArray(n); var negativeCount = 0
    val terms = DoubleArray(n * 3); val scale = DoubleArray(n)
    for (i in 0 until n) {
      val c = argb[i]; val alpha = (c ushr 24) and 255
      val x = i % size; val y = i / size
      if (alpha > 245) mask[maskCount++] = i
      if (alpha == 0 && x in edge until size - edge && y in edge until size - edge)
        negatives[negativeCount++] = i
      val u = alpha / 255.0
      scale[i] = 1 - u
      terms[i] = ((c shr 16) and 255) * u
      terms[n + i] = ((c shr 8) and 255) * u
      terms[2 * n + i] = (c and 255) * u
    }
    val maskOrder = IntArray(maskCount) { mask[it] }
    // Visit mask pixels spread across the template so mismatches abandon early.
    var step = max(1, maskCount / 4)
    while (step > 1 && gcd(step, maskCount) != 1) step--
    val order = IntArray(maskCount) { maskOrder[(it.toLong() * step % maskCount).toInt()] }
    val maskTr = IntArray(maskCount); val maskTg = IntArray(maskCount); val maskTb = IntArray(maskCount)
    var sumTR = 0L; var sumTG = 0L; var sumTB = 0L; var normSq = 0.0
    for (k in 0 until maskCount) {
      val c = argb[order[k]]
      maskTr[k] = (c shr 16) and 255; maskTg[k] = (c shr 8) and 255; maskTb[k] = c and 255
      sumTR += maskTr[k]; sumTG += maskTg[k]; sumTB += maskTb[k]
      normSq += maskTr[k].toDouble() * maskTr[k] + maskTg[k].toDouble() * maskTg[k] +
        maskTb[k].toDouble() * maskTb[k]
    }
    // Center the composite terms: F_c = A_c - mean(A_c), E = B - mean(B).
    val meanScale = scale.average()
    var i = 0
    while (i < n) { scale[i] -= meanScale; i++ }
    val sumEE = scale.sumOf { it * it }
    val sumFF = DoubleArray(3); val sumFE = DoubleArray(3)
    for (c in 0..2) {
      var mean = 0.0
      for (k in 0 until n) mean += terms[c * n + k]
      mean /= n
      var ff = 0.0; var fe = 0.0
      for (k in 0 until n) {
        val f = terms[c * n + k] - mean
        terms[c * n + k] = f
        ff += f * f; fe += f * scale[k]
      }
      sumFF[c] = ff; sumFE[c] = fe
    }
    return Template(order, maskTr, maskTg, maskTb,
      negatives.copyOf(negativeCount), negativeCount, terms, scale, sumFF, sumFE, sumEE,
      longArrayOf(sumTR, sumTG, sumTB), sqrt(normSq))
  }

  private fun gcd(a: Int, b: Int): Int = if (b == 0) a else gcd(b, a % b)
}
