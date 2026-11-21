package com.example.pokemmobreederhelper.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

private val LightColorScheme = lightColorScheme(
  primary = PixelTitleBar,
  onPrimary = Color.White,
  primaryContainer = PixelSelected,
  onPrimaryContainer = PixelInk,
  secondary = PixelBlue,
  onSecondary = Color.White,
  secondaryContainer = PixelInfoSoft,
  onSecondaryContainer = PixelInkBlue,
  tertiary = WarningOrange,
  onTertiary = Color.White,
  tertiaryContainer = WarningContainer,
  onTertiaryContainer = OnWarningContainer,
  error = Color(0xFFB42318),
  onError = Color.White,
  errorContainer = Color(0xFFFFE8E8),
  onErrorContainer = Color(0xFF8C1D18),
  background = PixelBackground,
  onBackground = PixelInk,
  surface = PixelSurface,
  onSurface = PixelInk,
  surfaceContainerLow = PixelSurfaceLow,
  surfaceContainer = PixelSurfaceContainer,
  surfaceContainerHigh = PixelSurfaceHigh,
  surfaceContainerHighest = PixelSurfaceHighest,
  surfaceVariant = Color(0xFFEAF0F6),
  onSurfaceVariant = PixelMuted,
  outline = PixelFrame,
  outlineVariant = PixelRing,
)

private val DarkColorScheme = darkColorScheme(
  primary = Color(0xFFFFB4A4),
  onPrimary = Color(0xFF561810),
  primaryContainer = Color(0xFF7A281C),
  onPrimaryContainer = Color(0xFFFFE4DE),
  secondary = Color(0xFFABC7FF),
  onSecondary = Color(0xFF142E58),
  secondaryContainer = Color(0xFF284474),
  onSecondaryContainer = PixelInfoSoft,
  tertiary = Color(0xFFF8D078),
  onTertiary = Color(0xFF4A2E00),
  background = DarkBackground,
  onBackground = Color(0xFFF0F4F8),
  surface = DarkSurface,
  onSurface = Color(0xFFF0F4F8),
  onSurfaceVariant = Color(0xFFC4CEDE),
  outlineVariant = Color(0xFF546480),
)

private val PixelShapes = Shapes(
  extraSmall = RoundedCornerShape(2.dp),
  small = RoundedCornerShape(2.dp),
  medium = RoundedCornerShape(4.dp),
  large = RoundedCornerShape(4.dp),
  extraLarge = RoundedCornerShape(6.dp),
)

/** Always defaults to the light GBA pixel theme (non-dark-green) matching desktop & overlay. */
@Composable
fun PokeMMOBreederHelperTheme(darkTheme: Boolean = false, content: @Composable () -> Unit) {
  MaterialTheme(
    colorScheme = if (darkTheme) DarkColorScheme else LightColorScheme,
    typography = Typography,
    shapes = PixelShapes,
    content = content,
  )
}
