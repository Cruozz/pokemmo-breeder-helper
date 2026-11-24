package com.example.pokemmobreederhelper.ui.main

import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import com.example.pokemmobreederhelper.capture.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

class OverlayAppearanceTest {
  @get:Rule val rule=createComposeRule()
  private val context=InstrumentationRegistry.getInstrumentation().targetContext
  @Test fun appearanceControlsPersistAndRestoreDefaults() {
    OverlayAppearance().save(context)
    rule.setContent { MaterialTheme { OverlayAppearanceSettings {} } }
    rule.onNodeWithText("浮窗外观").assertIsDisplayed()
    rule.onAllNodes(SemanticsMatcher.keyIsDefined(androidx.compose.ui.semantics.SemanticsProperties.ProgressBarRangeInfo))[1].performSemanticsAction(SemanticsActions.SetProgress) { it(14f) }
    rule.waitForIdle();assertEquals(14f,OverlayAppearance.load(context).fontSp)
    rule.onNode(isToggleable()).performClick()
    rule.onNodeWithText("宽度 264 dp").performScrollTo().assertIsDisplayed()
    assertFalse(OverlayAppearance.load(context).autoSize)
    rule.onNodeWithText("恢复默认").performClick()
    rule.waitForIdle();assertEquals(OverlayAppearance(),OverlayAppearance.load(context))
    rule.onNodeWithText("字体大小 10 sp").performScrollTo().assertIsDisplayed()
    InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot()?.let { bitmap ->
      java.io.File(context.getExternalFilesDir(null),"appearance-settings.png").outputStream().use {
        bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it)
      };bitmap.recycle()
    }
  }
}
