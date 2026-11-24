package com.example.pokemmobreederhelper.capture

import com.example.pokemmobreederhelper.data.MonsterRecord

/** A confirmed/previewed specimen stays excluded until a different complete result settles. */
internal class LiveCaptureGate(private val settleMs: Long = 240L) {
  private var candidate = ""
  private var since = 0L
  private var observations = 0
  private var last: MonsterRecord? = null
  private var pending = false
  /** Previous observation of the current candidate, for merged accepting. */
  private var previous: MonsterRecord? = null
  private var merged: MonsterRecord? = null

  /** Elapsed-realtime when the current candidate was first observed. */
  fun since() = since
  fun isCurrentCandidate(material: MonsterRecord?) = key(material) == candidate
  fun observe(material: MonsterRecord?, now: Long): Boolean {
    val key = key(material)
    if (key == null || material == null) { resetObservation(); return false }
    if (key != candidate) { candidate = key; since = now; observations = 1; previous = material; return false }
    val prev = previous
    previous = material
    observations++
    if (pending || observations < 2 || now - since < settleMs) return false
    if (sameSpecimen(last, material)) return false
    pending = true
    merged = merge(prev, material)
    return true
  }
  /** The merged material of the accepted observation; valid right after observe() returned true. */
  fun accepted() = merged
  fun committed(material: MonsterRecord) { last = material; pending = false }
  fun failed() { resetObservation() }
  fun resetObservation() { candidate = ""; observations = 0; pending = false; previous = null; merged = null }
  // Next, pause, rotation and blank transition frames must not erase the previous specimen.
  fun next() { resetObservation() }
  fun isPrevious(material: MonsterRecord?) = sameSpecimen(last, material)

  companion object {
    fun key(material: MonsterRecord?): String? = material?.takeIf {
      it.species.isNotBlank() && it.ivs.size == 6 && it.ivs.all { value -> value != null && value in 0..31 }
    }?.let {
      listOf(it.species, it.gender, it.nature, it.ivs.joinToString(",")).joinToString("|")
    }
    // Missing optional OCR fields must not turn a late recognition into a second inventory entry.
    fun sameSpecimen(a: MonsterRecord?, b: MonsterRecord?): Boolean {
      if (a == null || b == null || a.species != b.species || a.ivs != b.ivs) return false
      fun compatible(x: String, y: String) = x.isBlank() || y.isBlank() || x == y
      return compatible(a.gender, b.gender) && compatible(a.nature, b.nature)
    }
    /** Flickery fields merge conservatively; everything else follows the current frame. */
    fun merge(prev: MonsterRecord?, cur: MonsterRecord): MonsterRecord {
      if (prev == null) return cur
      val sameParticles = prev.hasParticles == cur.hasParticles && prev.particles.toSet() == cur.particles.toSet()
      return cur.copy(
        isAlpha = prev.isAlpha && cur.isAlpha,
        hasHiddenAbility = prev.hasHiddenAbility && cur.hasHiddenAbility,
        particles = if (sameParticles) cur.particles else emptyList(),
        hasParticles = if (sameParticles) cur.hasParticles else false,
        moves = if (prev.moves == cur.moves || cur.moves.size >= prev.moves.size) cur.moves else prev.moves)
    }
  }
}

/** Incomplete but stable detail pages become one review draft, never inventory. */
internal class PartialCaptureGate(private val settleMs: Long = 1800L) {
  private var candidate = ""
  private var since = 0L
  private var count = 0
  private var lastSaved = ""
  fun observe(key: String, now: Long): Boolean {
    if (key.isBlank()) { candidate = ""; count = 0; return false }
    if (key == lastSaved) return false
    if (key != candidate) { candidate = key; since = now; count = 1; return false }
    count++
    return count >= 3 && now-since >= settleMs
  }
  fun committed(key: String) { lastSaved = key; candidate = ""; count = 0 }
}

internal data class CapturePosition(val account: String, val box: Int, val slot: Int, val slotsPerBox: Int = 60) {
  init { require(account.isNotBlank() && box > 0 && slotsPerBox in 1..999 && slot in 1..slotsPerBox) }
  fun next() = if (slot == slotsPerBox) copy(box = box + 1, slot = 1) else copy(slot = slot + 1)
}
