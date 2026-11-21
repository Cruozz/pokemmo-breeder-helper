package com.example.pokemmobreederhelper.theme

import androidx.compose.material3.Typography
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.example.pokemmobreederhelper.R

val PixelFontFamily = FontFamily(
  Font(R.font.fusion_pixel, FontWeight.Normal),
  Font(R.font.fusion_pixel, FontWeight.Medium),
  Font(R.font.fusion_pixel, FontWeight.SemiBold),
  Font(R.font.fusion_pixel, FontWeight.Bold),
  Font(R.font.fusion_pixel, FontWeight.ExtraBold),
)

private fun pixel(size: Int, line: Int, weight: FontWeight = FontWeight.Normal) = TextStyle(
  fontFamily = PixelFontFamily,
  fontWeight = weight,
  fontSize = size.sp,
  lineHeight = line.sp,
  letterSpacing = 0.sp,
)

val Typography = Typography(
  displayLarge = pixel(32, 40, FontWeight.Bold),
  displayMedium = pixel(28, 36, FontWeight.Bold),
  displaySmall = pixel(24, 32, FontWeight.Bold),
  headlineLarge = pixel(24, 32, FontWeight.Bold),
  headlineMedium = pixel(20, 28, FontWeight.Bold),
  headlineSmall = pixel(18, 24, FontWeight.Bold),
  titleLarge = pixel(18, 24, FontWeight.Bold),
  titleMedium = pixel(15, 22, FontWeight.SemiBold),
  titleSmall = pixel(13, 18, FontWeight.Medium),
  bodyLarge = pixel(14, 21),
  bodyMedium = pixel(13, 19),
  bodySmall = pixel(12, 17),
  labelLarge = pixel(13, 18, FontWeight.Medium),
  labelMedium = pixel(12, 16, FontWeight.Medium),
  labelSmall = pixel(11, 15, FontWeight.Medium),
)
