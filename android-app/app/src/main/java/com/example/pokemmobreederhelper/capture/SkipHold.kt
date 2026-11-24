package com.example.pokemmobreederhelper.capture

import com.example.pokemmobreederhelper.data.MonsterRecord

/** Identity remembered when 「跳过」 drafts a specimen; matching frames stay suppressed. */
internal data class SkipHold(
  val species: String,
  val gender: String,
  val nature: String,
  val levelLine: String?,
  val ivs: List<Int?>,
) {
  /** True only when every field known on both sides is equal. */
  fun matches(material: MonsterRecord?, levelLine: String?): Boolean {
    if (material == null) return false
    if (species.isNotBlank() && material.species.isNotBlank() && material.species != species) return false
    if (gender.isNotBlank() && material.gender.isNotBlank() && material.gender != gender) return false
    if (nature.isNotBlank() && material.nature.isNotBlank() && material.nature != nature) return false
    if (!this.levelLine.isNullOrBlank() && !levelLine.isNullOrBlank() && levelLine != this.levelLine) return false
    for (index in 0 until minOf(ivs.size, material.ivs.size)) {
      val held = ivs[index]
      val seen = material.ivs[index]
      if (held != null && seen != null && held != seen) return false
    }
    return true
  }
}
