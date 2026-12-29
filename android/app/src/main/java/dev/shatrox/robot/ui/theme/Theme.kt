package dev.shatrox.robot.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import dev.shatrox.robot.R
import dev.shatrox.robot.data.ThemeMode

// Core Brand Palette (Tactile Instrument v2)
val Obsidian = Color(0xFF000000)
val WarmInk = Color(0xFF0E0D0A)
val TactileAmber = Color(0xFFF5B82E)
val AmberBright = Color(0xFFFFE08A)
val SignalOrange = Color(0xFFFF7A2F)
val WarmMist = Color(0xFFF4EFE6)
val MutedSand = Color(0xFF9C9486)
val DeepAmber = Color(0xFF5C4A20)
val HudGray = Color(0xFF8E8472)
val BurntAmber = Color(0xFF8F6210)
val SurfaceCardDark = Color(0xFF171511)
val SurfaceHighDark = Color(0xFF221F18)
val HairlineDark = Color(0xFF2E2A21)
val SemanticGreenDark = Color(0xFF4CC38A)
val SemanticGreenLight = Color(0xFF177847)
val SignalOrangeLight = Color(0xFFB03F11)

@Immutable
data class ShatroxColors(
    val isDark: Boolean,
    val canvas: Color,
    val chrome: Color,
    val card: Color,
    val cardElevated: Color,
    val hairline: Color,
    val primary: Color,
    val onPrimary: Color,
    val primaryDim: Color,
    val primaryStroke: Color,
    val amberBright: Color,
    val green: Color,
    val greenDim: Color,
    val orange: Color,
    val orangeDim: Color,
    val onOrange: Color,
    val text: Color,
    val textMuted: Color,
    val textDim: Color,
)

private val DarkShatroxColors = ShatroxColors(
    isDark = true,
    canvas = Obsidian,
    chrome = WarmInk,
    card = SurfaceCardDark,
    cardElevated = SurfaceHighDark,
    hairline = HairlineDark,
    primary = TactileAmber,
    onPrimary = WarmInk,
    primaryDim = Color(0xFF2D2410),
    primaryStroke = Color(0xFF5C4A20),
    amberBright = AmberBright,
    green = SemanticGreenDark,
    greenDim = Color(0xFF142E22),
    orange = SignalOrange,
    orangeDim = Color(0xFF331A0D),
    onOrange = WarmInk,
    text = WarmMist,
    textMuted = MutedSand,
    textDim = Color(0xFF8B8273),
)

private val LightShatroxColors = ShatroxColors(
    isDark = false,
    canvas = WarmMist,
    chrome = Color(0xFFFDFBF7),
    card = Color(0xFFFDFBF7),
    cardElevated = Color(0xFFEFE8D9),
    hairline = Color(0xFFDDD4C2),
    primary = BurntAmber,
    onPrimary = Color(0xFFFDFBF7),
    primaryDim = Color(0xFFFAEEC9),
    primaryStroke = Color(0xFFD8B86A),
    amberBright = Color(0xFFF5B82E),
    green = SemanticGreenLight,
    greenDim = Color(0xFFE2F5EB),
    orange = SignalOrangeLight,
    orangeDim = Color(0xFFFDE8DE),
    onOrange = Color(0xFFFDFBF7),
    text = Color(0xFF14120E),
    textMuted = Color(0xFF5C5446),
    textDim = Color(0xFF6F6658),
)

val LocalShatroxColors = staticCompositionLocalOf { DarkShatroxColors }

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
    primaryContainer = Color(0xFF2D2410),
    onPrimaryContainer = AmberBright,
    secondary = AmberBright,
    onSecondary = WarmInk,
    secondaryContainer = Color(0xFF3A3018),
    onSecondaryContainer = AmberBright,
    tertiary = SemanticGreenDark,
    onTertiary = WarmInk,
    tertiaryContainer = Color(0xFF142E22),
    onTertiaryContainer = SemanticGreenDark,
    background = Obsidian,
    onBackground = WarmMist,
    surface = WarmInk,
    onSurface = WarmMist,
    surfaceVariant = SurfaceCardDark,
    onSurfaceVariant = MutedSand,
    surfaceContainer = WarmInk,
    surfaceContainerHigh = SurfaceCardDark,
    surfaceContainerHighest = SurfaceHighDark,
    outline = HudGray,
    outlineVariant = HairlineDark,
    error = SignalOrange,
    onError = WarmInk,
    errorContainer = Color(0xFF331A0D),
    onErrorContainer = SignalOrange,
)

private val ShatroxLightColorScheme = lightColorScheme(
    primary = BurntAmber,
    onPrimary = Color(0xFFFDFBF7),
    primaryContainer = Color(0xFFFAEEC9),
    onPrimaryContainer = Color(0xFF14120E),
    secondary = DeepAmber,
    onSecondary = Color(0xFFFDFBF7),
    secondaryContainer = Color(0xFFEFE8D9),
    onSecondaryContainer = Color(0xFF14120E),
    tertiary = SemanticGreenLight,
    onTertiary = Color(0xFFFDFBF7),
    tertiaryContainer = Color(0xFFE2F5EB),
    onTertiaryContainer = SemanticGreenLight,
    background = WarmMist,
    onBackground = Color(0xFF14120E),
    surface = Color(0xFFFDFBF7),
    onSurface = Color(0xFF14120E),
    surfaceVariant = Color(0xFFFDFBF7),
    onSurfaceVariant = Color(0xFF5C5446),
    surfaceContainer = Color(0xFFFDFBF7),
    surfaceContainerHigh = Color(0xFFEFE8D9),
    surfaceContainerHighest = Color(0xFFE7DEC9),
    outline = Color(0xFF8C8272),
    outlineVariant = Color(0xFFDDD4C2),
    error = SignalOrangeLight,
    onError = Color(0xFFFDFBF7),
    errorContainer = Color(0xFFFDE8DE),
    onErrorContainer = SignalOrangeLight,
)

private val ShatroxTypography = Typography(
    displayLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.ExtraBold, fontSize = 40.sp, lineHeight = 46.sp,
    ),
    headlineLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Bold, fontSize = 28.sp, lineHeight = 34.sp,
    ),
    headlineMedium = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Bold, fontSize = 24.sp, lineHeight = 30.sp,
    ),
    headlineSmall = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Bold, fontSize = 20.sp, lineHeight = 26.sp,
    ),
    titleLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Bold, fontSize = 18.sp, lineHeight = 24.sp,
    ),
    titleMedium = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, lineHeight = 22.sp,
    ),
    titleSmall = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 20.sp,
    ),
    bodyLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Normal, fontSize = 15.sp, lineHeight = 22.sp,
    ),
    bodyMedium = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Normal, fontSize = 13.5.sp, lineHeight = 19.sp,
    ),
    bodySmall = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.Normal, fontSize = 12.sp, lineHeight = 16.sp,
    ),
    labelLarge = TextStyle(
        fontFamily = SoraFamily, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, lineHeight = 18.sp,
    ),
    labelMedium = TextStyle(
        fontFamily = MonoFamily,
        fontWeight = FontWeight.Medium,
        fontSize = 11.5.sp,
        lineHeight = 15.sp,
        fontFeatureSettings = "tnum",
    ),
    labelSmall = TextStyle(
        fontFamily = MonoFamily,
        fontWeight = FontWeight.Medium,
        fontSize = 10.sp,
        lineHeight = 14.sp,
        fontFeatureSettings = "tnum",
    ),
)

object ShatroxTheme {
    val colors: ShatroxColors
        @Composable
        get() = LocalShatroxColors.current
}

@Composable
fun ShatroxTheme(themeMode: ThemeMode, content: @Composable () -> Unit) {
    val dark = when (themeMode) {
        ThemeMode.SYSTEM -> isSystemInDarkTheme()
        ThemeMode.DARK -> true
        ThemeMode.LIGHT -> false
    }
    val extended = if (dark) DarkShatroxColors else LightShatroxColors
    CompositionLocalProvider(LocalShatroxColors provides extended) {
        MaterialTheme(
            colorScheme = if (dark) ShatroxDarkColorScheme else ShatroxLightColorScheme,
            typography = ShatroxTypography,
            content = content,
        )
    }
}
