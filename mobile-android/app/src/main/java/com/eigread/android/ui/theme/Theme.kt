package com.eigread.android.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val ObsidianBg = Color(0xFF0B0C14)
val ObsidianCard = Color(0xFF141625)
val ObsidianBorder = Color(0xFF282C45)
val LavenderAccent = Color(0xFFA5B4FC)
val GoldAccent = Color(0xFFFDE68A)
val IvoryText = Color(0xFFF5F3FF)
val MutedText = Color(0xFF9CA3AF)

private val AetherColorScheme = darkColorScheme(
    primary = LavenderAccent,
    secondary = GoldAccent,
    background = ObsidianBg,
    surface = ObsidianCard,
    onPrimary = ObsidianBg,
    onBackground = IvoryText,
    onSurface = IvoryText,
)

@Composable
fun EigReadTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = AetherColorScheme,
        content = content,
    )
}
