package com.example.pokemmobreederhelper.ui.main

import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.util.TypedValue
import android.widget.TextView
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.capture.*
import com.example.pokemmobreederhelper.data.MonsterRecord
import org.junit.Assert.*
import org.junit.Test

class CaptureResultViewTest {
  private val context=InstrumentationRegistry.getInstrumentation().targetContext
  @Test fun coloredResultsDistinguishGenderAndOnlyPerfectIvs() {
    InstrumentationRegistry.getInstrumentation().runOnMainSync {
      val view=CaptureResultView(context,includeMoves=true);view.font(10f)
      val pet=MonsterRecord(species="皮卡丘",gender="M",nature="固执",ivs=listOf(31,30,0,31,5,6))
      fun colors(index:Int) = ((view.getChildAt(index) as TextView).text as Spanned).let {
        it.getSpans(0,it.length,ForegroundColorSpan::class.java).map { span ->
          span.foregroundColor to it.subSequence(it.getSpanStart(span),it.getSpanEnd(span)).toString()
        }
      }
      val dm=context.resources.displayMetrics
      val detailPx=TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP,9f,dm)
      val titlePx=TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP,10f,dm)
      assertEquals(titlePx,(view.getChildAt(0) as TextView).textSize,0.5f)
      for(index in 1..3) assertEquals(detailPx,(view.getChildAt(index) as TextView).textSize,0.5f)
      view.show(pet)
      assertEquals(listOf(CaptureColors.male to "公"),colors(0))
      assertEquals(listOf(CaptureColors.perfect to "31",CaptureColors.perfect to "31"),colors(1))
      view.show(pet.copy(hasHiddenAbility=true))
      assertEquals(listOf(CaptureColors.hidden to "梦特",CaptureColors.muted to "无粒子"),colors(2))
      view.show(pet.copy(particles=listOf("lotus_field")))
      assertEquals(listOf(CaptureColors.muted to "非梦特",CaptureColors.particle to "粒子：白莲花"),colors(2))
      view.show(pet.copy(isAlpha=true,hasHiddenAbility=true))
      assertEquals(listOf(CaptureColors.accent to "头目",CaptureColors.hidden to "梦特",CaptureColors.muted to "无粒子"),colors(2))
      view.show(pet.copy(gender="F"));assertEquals(listOf(CaptureColors.female to "母"),colors(0))
      view.show(pet.copy(gender="",nature=""));assertTrue(view.contentDescription.toString().contains("性别待确认"))
      assertTrue(view.contentDescription.toString().contains("性格待确认"))
    }
  }
}
