package com.example.pokemmobreederhelper.ui.guide

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class GuideAssetsTest {
  @Test fun onlyBundledGuideFilesAreServed() {
    val host = GuideAssets.HOST
    assertEquals("parallel-guide/index.html", GuideAssets.assetPath("https", host, "/parallel-guide/index.html"))
    assertEquals("parallel-guide/assets/docx/image1.webp", GuideAssets.assetPath("https", host, "/parallel-guide/assets/docx/image1.webp"))
    assertNull(GuideAssets.assetPath("http", host, "/parallel-guide/index.html"))
    assertNull(GuideAssets.assetPath("https", "example.com", "/parallel-guide/index.html"))
    assertNull(GuideAssets.assetPath("https", host, "/python/mobile_bridge.py"))
    assertNull(GuideAssets.assetPath("https", host, "/parallel-guide/../chaquopy/app.imy"))
    assertNull(GuideAssets.assetPath("https", host, "/parallel-guide/"))
  }

  @Test fun guideFilesGetBrowserTypes() {
    assertEquals("image/webp", GuideAssets.mimeType("a/b.webp"))
    assertEquals("text/javascript", GuideAssets.mimeType("reader-data.js"))
    assertEquals("font/ttf", GuideAssets.mimeType("assets/fonts/fusion-pixel.ttf"))
    assertEquals("application/octet-stream", GuideAssets.mimeType("README"))
  }
}
