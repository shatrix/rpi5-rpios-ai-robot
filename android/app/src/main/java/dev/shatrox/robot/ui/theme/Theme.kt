package dev.shatrox.robot.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import dev.shatrox.robot.R
import dev.shatrox.robot.data.ThemeMode

val Obsidian = Color(0xFF000000)
val WarmInk = Color(0xFF0E0D0A)
val TactileAmber = Color(0xFFF5B82E)
val AmberBright = Color(0xFFFFE08A)
val SignalOrange = Color(0xFFFF7A2F)
val WarmMist = Color(0xFFF4EFE6)
val MutedSand = Color(0xFF9C9486)
val DeepAmber = Color(0xFF5C4A20)
val HudGray = Color(0xFF8E8472)
val BurntAmber = Color(0xFFB8841E)
val SurfaceRaised = Color(0xFF1A1813)
val SurfaceHigh = Color(0xFF24211A)

val SoraFamily = FontFamily(
    Font(R.font.sora_regular, FontWeight.Normal),
    Font(R.font.sora_semibold, FontWeight.SemiBold),
    Font(R.font.sora_bold, FontWeight.Bold),
    Font(R.font.sora_extrabold, FontWeight.ExtraBold),
)

val MonoFamily = FontFamily(
    Font(R.font.ibmplexmono_medium, FontWeight.Medium),
)

private val ShatroxDarkColorScheme = darkColorScheme(
    primary = TactileAmber,
    onPrimary = WarmInk,
    primaryContainer = DeepAmber,
    onPrimaryContainer = WarmMist,
    secondary = AmberBright,
    onSecondary = WarmInk,
    secondaryContainer = Color(0xFF3A3018),
    onSecondaryContainer = AmberBright,
    tertiary = SignalOrange,
    onTertiary = WarmInk,
    background = Obsidian,
    onBackground = WarmMist,
    surface = WarmInk,
    onSurface = WarmMist,
    surfaceVariant = SurfaceRaised,
    onSurfaceVariant = MutedSand,
    surfaceContainer = WarmInk,
    surfaceContainerHigh = SurfaceRaised,
    surfaceContainerHighest = SurfaceHigh,
    outline = HudGray,
    outlineVariant = Color(0xFF3A352C),
    error = SignalOrange,
    onError = WarmInk,
    errorContainer = Color(0xFF3D1F10),
    onErrorContainer = SignalOrange,
)

private val ShatroxLightColorScheme = lightColorScheme(
    primary = BurntAmber,
    onPrimary = WarmInk,
    primaryContainer = AmberBright,
    onPrimaryContainer = WarmInk,
    secondary = DeepAmber,
    onSecondary = WarmMist,
    secondaryContainer = WarmMist,
    onSecondaryContainer = DeepAmber,
    tertiary = SignalOrange,
    onTertiary = WarmInk,
    background = WarmMist,
    onBackground = WarmInk,
    surface = Color.White,
    onSurface = WarmInk,
    surfaceVariant = Color.White,
    onSurfaceVariant = DeepAmber,
    surfaceContainer = Color.White,
    surfaceContainerHigh = WarmMist,
    surfaceContainerHighest = AmberBright,
    outline = HudGray,
    outlineVariant = MutedSand,
    error = SignalOrange,
    onError = WarmInk,
    errorContainer = Color(0xFFFFE4D3),
    onErrorContainer = DeepAmber,
)

private val ShatroxTypography = Typography(
    displayLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.ExtraBold, fontSize = 44.sp, lineHeight = 50.sp,
    ),
    headlineLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Bold, fontSize = 30.sp, lineHeight = 36.sp,
    ),
    headlineMedium = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Bold, fontSize = 25.sp, lineHeight = 31.sp,
    ),
    headlineSmall = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 22.sp, lineHeight = 28.sp,
    ),
    titleLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 20.sp, lineHeight = 26.sp,
    ),
    titleMedium = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, lineHeight = 22.sp,
    ),
    titleSmall = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 20.sp,
    ),
    bodyLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Normal, fontSize = 16.sp, lineHeight = 24.sp,
    ),
    bodyMedium = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 20.sp,
    ),
    bodySmall = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Normal, fontSize = 12.sp, lineHeight = 17.sp,
    ),
    labelLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 20.sp,
    ),
    labelMedium = TextStyle(
        fontFamily = MonoFamily, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp,
    ),
    labelSmall = TextStyle(
        fontFamily = MonoFamily, fontWeight = FontWeight.Medium, fontSize = 11.sp, lineHeight = 15.sp,
    ),
)

@Composable
fun ShatroxTheme(themeMode: ThemeMode, content: @Composable () -> Unit) {
    val dark = when (themeMode) {
        ThemeMode.SYSTEM -> isSystemInDarkTheme()
        ThemeMode.DARK -> true
        ThemeMode.LIGHT -> false
    }
    MaterialTheme(
        colorScheme = if (dark) ShatroxDarkColorScheme else ShatroxLightColorScheme,
        typography = ShatroxTypography,
        content = content,
    )
}
