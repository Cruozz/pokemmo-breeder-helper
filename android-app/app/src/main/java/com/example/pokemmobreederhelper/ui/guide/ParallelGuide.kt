package com.example.pokemmobreederhelper.ui.guide

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.view.ViewGroup
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import com.example.pokemmobreederhelper.R
import java.io.ByteArrayInputStream
import java.io.IOException

/** The offline 平行五通 guide shared with Windows, served from the APK under a fixed https origin
 * so the reader's localStorage progress survives app restarts. Only bundled files are reachable. */
internal object GuideAssets {
  const val HOST = "appassets.androidplatform.net"
  const val ROOT = "parallel-guide/"
  const val URL = "https://$HOST/${ROOT}index.html?embedded=1&platform=android"
  private const val FONT = "${ROOT}assets/fonts/fusion-pixel.ttf"
  private val TYPES = mapOf(
    "html" to "text/html", "js" to "text/javascript", "css" to "text/css", "json" to "application/json",
    "webp" to "image/webp", "png" to "image/png", "jpg" to "image/jpeg", "svg" to "image/svg+xml",
    "ttf" to "font/ttf", "md" to "text/markdown", "txt" to "text/plain",
  )
  private val TEXT = setOf("html", "js", "css", "json", "md", "txt", "svg")

  fun mimeType(path: String): String = TYPES[path.substringAfterLast('.', "").lowercase()] ?: "application/octet-stream"

  /** Asset path for a guide request, or null when it is not a file of the bundled guide. */
  fun assetPath(scheme: String?, host: String?, path: String?): String? {
    if (scheme != "https" || host != HOST) return null
    val relative = path?.trimStart('/') ?: return null
    return relative.takeIf { it.startsWith(ROOT) && it.length > ROOT.length && ".." !in it.split('/') }
  }

  private val headers = mapOf("Access-Control-Allow-Origin" to "https://$HOST", "Cache-Control" to "no-cache")

  fun notFound() = WebResourceResponse("text/plain", "utf-8", 404, "Not Found", headers, ByteArrayInputStream(ByteArray(0)))

  // res/font files are stored as plain files, so the app's pixel font can be streamed like a raw resource.
  @SuppressLint("ResourceType")
  fun open(context: Context, path: String): WebResourceResponse {
    val extension = path.substringAfterLast('.', "").lowercase()
    return try {
      val stream = if (path == FONT) context.resources.openRawResource(R.font.fusion_pixel) else context.assets.open(path)
      WebResourceResponse(mimeType(path), if (extension in TEXT) "utf-8" else null, 200, "OK", headers, stream)
    } catch (_: IOException) {
      notFound()
    }
  }

  fun respond(context: Context, uri: Uri): WebResourceResponse? {
    if (uri.host != HOST) return null
    return assetPath(uri.scheme, uri.host, uri.path)?.let { open(context, it) } ?: notFound()
  }
}

/** One WebView per screen so switching tabs keeps the open phase and scroll position. */
internal class ParallelGuideView(context: Context) {
  @SuppressLint("SetJavaScriptEnabled")
  val webView: WebView = WebView(context).apply {
    settings.javaScriptEnabled = true
    settings.domStorageEnabled = true
    settings.allowFileAccess = false
    settings.allowContentAccess = false
    settings.setSupportZoom(true)
    settings.builtInZoomControls = true
    settings.displayZoomControls = false
    webViewClient = object : WebViewClient() {
      override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
        GuideAssets.respond(view.context, request.url)

      override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
        if (request.url.host == GuideAssets.HOST) return false
        if (request.url.scheme in setOf("http", "https")) {
          try { view.context.startActivity(Intent(Intent.ACTION_VIEW, request.url).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
          catch (_: ActivityNotFoundException) { }
        }
        return true
      }
    }
    loadUrl(GuideAssets.URL)
  }

  /** Closes the menu / an enlarged picture, leaves search, then returns to the overview; otherwise [onUnhandled]. */
  fun back(onUnhandled: () -> Unit) {
    webView.evaluateJavascript("window.guideBack ? window.guideBack() : false") { handled ->
      if (handled != "true") onUnhandled()
    }
  }

  fun destroy() {
    (webView.parent as? ViewGroup)?.removeView(webView)
    webView.destroy()
  }
}

/** Creates the guide WebView on first use and keeps it for the rest of the screen's life. */
internal class ParallelGuideHolder {
  var view: ParallelGuideView? = null
    private set

  fun get(context: Context): ParallelGuideView = view ?: ParallelGuideView(context).also { view = it }

  fun destroy() { view?.destroy(); view = null }
}

@Composable
internal fun ParallelGuideScreen(guide: ParallelGuideView, modifier: Modifier = Modifier) {
  AndroidView(
    factory = { guide.webView.also { (it.parent as? ViewGroup)?.removeView(it) } },
    modifier = modifier.fillMaxSize(),
  )
}
