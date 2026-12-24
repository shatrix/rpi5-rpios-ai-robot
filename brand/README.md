# Shatrox Visual Identity

![Shatrox visual identity](brand-sheet.png)

**v1.3 - Rox the Rover Kid.** The complete logo is always **[Rox] + Shatrox**:
the mascot sits on the left of the wordmark, and there is no wordmark-only
logo asset. Rox is also the small mark (app icon, avatar, favicon, boot badge).
The old fused OX Rover glyph is retired.

## The idea

`Shatrox = Shatr + OX`: founder heritage on the left, the robot on the right.

- **O = Observe.** The O in the wordmark is the robot's own eye from
  `qml/shatrox-display.qml`: a 156:148 squircle with a 28%-of-width corner
  radius and a centered 45% W x 16% H horizontal capsule pupil (the ox eye and
  the camera slit). It is a true cut-out, not a painted patch.
- **X = eXplore.** The X is the four mecanum wheels and their diagonal drive
  axes: four pods on a 45-degree cross - obstacle avoidance, vision search,
  come-here, explore mode.
- **OX in Tactile Amber.** Both the eye-O and the X share the accent color, so
  the last two letters read as one robot pair: Observe + eXplore. `OX` is also
  the strong, steady workhorse - the ox.
- **Rox.** The mascot turns that idea into one character: a Warm Mist (or
  Amber Bright on light surfaces) bezel with a Warm Ink screen face, Tactile
  Amber sensor horns and four amber wheel pods for hands and feet, a wink and
  a simple smile. Four colors only: Warm Ink, Warm Mist, Tactile Amber,
  Amber Bright.

The wordmark is **Sora ExtraBold**, title case, outlined. The descriptor is
**LOCAL-FIRST ROBOT OS** in **IBM Plex Mono Medium** (tracking 0.10 em, 20% of
the wordmark size), left aligned under the `S`.

## Files

| File | Use |
|---|---|
| `brand-sheet.png` / `brand-sheet.pdf` | One-page identity board (1800x1273 px / A4 landscape) |
| `logo/shatrox-logo-dark.svg` | Primary lockup on Warm Ink, black, or dark photos: Rox + wordmark |
| `logo/shatrox-logo-light.svg` | Primary lockup on white/Warm Mist: Ink wordmark + Burnt Amber OX + keyline Rox |
| `logo/shatrox-logo-tagline-dark.svg` | Primary dark lockup + `LOCAL-FIRST ROBOT OS` |
| `logo/shatrox-logo-tagline-light.svg` | Primary light lockup + descriptor |
| `logo/shatrox-logo-mono-white.svg` | One-color Warm Mist lockup, knockout Rox (transparent, dark surfaces) |
| `logo/shatrox-logo-mono-black.svg` | One-color Warm Ink lockup, knockout Rox (transparent, light surfaces) |
| `logo/shatrox-logo-dark-1600.png` | Transparent 1600 px wide dark lockup raster |
| `logo/shatrox-logo-light-1600.png` | Transparent 1600 px wide light lockup raster |
| `logo/shatrox-mark-dark.svg` | Rox full color for dark surfaces, transparent (800 x 800 canvas) |
| `logo/shatrox-mark-light.svg` | Rox for light surfaces: Amber Bright bezel + 8 px Warm Ink keyline, transparent |
| `logo/shatrox-mark-mono-white.svg` | Rox one-color knockout, Warm Mist, transparent |
| `logo/shatrox-mark-mono-black.svg` | Rox one-color knockout, Warm Ink, transparent |
| `logo/shatrox-app-icon.svg` | 512 x 512 app icon: Warm Ink rounded tile + Rox |
| `logo/shatrox-app-icon-512.png` | 512 px raster of the app icon (transparent corners) |
| `src/build_brand.py` | Generator for every artboard and export |
| `src/fonts/` | Sora and IBM Plex Mono fonts + SIL OFL 1.1 license texts |
| `src/vectorcraft/` | Native VectorCraft source for every artboard |

All delivered SVGs are **outlined** (no font dependency, no `<text>`); they can
be scaled freely. Native `.vectorcraft` files also report zero fonts.

## Palette

Core colors are taken from `qml/shatrox-display.qml` (Tactile Amber). On light
surfaces the wordmark OX switches to Burnt Amber `#B8841E` (3.30:1 on white,
2.88:1 on Warm Mist) and Rox adds an 8 px Warm Ink keyline plus an Amber Bright
bezel so it stays legible on white.

| Color | Hex | Role |
|---|---|---|
| Tactile Amber | `#F5B82E` | Primary brand color: OX accent, Rox horns/limbs/pods/face |
| Amber Bright | `#FFE08A` | Eye glint; Rox bezel on light surfaces (with Ink keyline) |
| Signal Orange | `#FF7A2F` | UI alert and live-state accent; not used in the logo |
| Warm Mist | `#F4EFE6` | Wordmark on dark, mono white, light surface, Rox bezel on dark |
| Warm Ink | `#0E0D0A` | Primary dark surface, mono black, app tile, light wordmark, Rox screen |
| Muted Sand | `#9C9486` | Descriptor on dark, secondary text |
| Deep Amber | `#5C4A20` | Descriptor on light, hairlines |
| Obsidian | `#000000` | Robot screen background |
| HUD Gray | `#8E8472` | Technical labels, HUD text |
| Burnt Amber | `#B8841E` | Wordmark OX accent on light surfaces; QML shutdown eye |

## Geometry

| Property | Value |
|---|---|
| Complete logo | `[Rox] + Shatrox` wordmark; mascot always on the left |
| Wordmark | Sora ExtraBold, title case; eye replaces `o`; O and X share the accent color |
| Eye glyph | 156 : 148 squircle, corner radius 28% W, pupil 45% W x 16% H cut out |
| Lockup proportions | Rox visual height = 1.75 x wordmark visual height; gap = 0.30 x wordmark height; Rox bottom sits 3.5% of its height below the wordmark bottom |
| Rox canvas | 800 x 800 authoring canvas; visual content 585 x 527, centered |
| Rox screen | Bezel 292 x 262 r 86; screen 244 x 214 r 64; eye 66 x 62 r 18; glint 21 x 12 r 6 |
| Rox pods | Four 84-88 px rounded squares (r 24-26), hub dot r 8 |
| App icon | 512 x 512; Warm Ink tile radius 22.5%; Rox at 72% of tile size |
| Light Rox keyline | 8 px Warm Ink keyline around the silhouette (authoring 800 canvas); dark Rox has no keyline |
| Clear space | Keep at least half the Rox body height clear around the lockup; supplied files include padding |
| Minimum lockup | 230 px on screen / 50 mm in print; below that use the standalone Rox mark |
| Minimum Rox mark | 16 px favicon (24 px+ preferred); app icon 32 px+ recommended |

## Usage rules

- The complete logo always includes Rox on the left of the wordmark. Do not
  separate the wordmark as a standalone logo or move Rox to the right.
- On dark surfaces use `logo-dark` (Warm Mist wordmark + Tactile Amber OX +
  dark Rox). On white/light surfaces use `logo-light` (Warm Ink wordmark +
  Burnt Amber `#B8841E` OX + Amber Bright-bezel Rox with a Warm Ink keyline).
- Use the mono files for single-color print, engraving, or embroidery. Rox is a
  true knockout: the screen, eye glint and pod hubs reveal the background.
- The small mark is always Rox (`mark-*` or the app icon). The old fused OX
  Rover glyph is retired.
- O and X share one accent color so they read as the OX robot pair. Do not
  color only the O; the one-color files are the exception.
- Rox keeps the four-color scheme: Warm Ink, Warm Mist, Tactile Amber, Amber
  Bright. Do not recolor Rox with Signal Orange or red.
- Do not rotate, stretch, outline, or add effects to Rox or the wordmark. Keep
  the wink and smile as drawn; don't add cheeks, tongue, sparks or motion ticks.
- In live UI or animation the eye pupil may slide left/right as a gaze cue,
  echoing the QML face; return to centered for the static mark.
- Keep the title-case spelling `Shatrox`; do not set the logo in all caps.
- Do not place the dark version on white or the light version on Warm Ink.

## Rebuild

```bash
python3 brand/src/build_brand.py --stage   # SVG artboards only (in system temp dir)
python3 brand/src/build_brand.py           # full build: SVG, PNG, PDF, native sources
```

Requirements: Python 3 with `fonttools`, `Pillow`, and `vectorcraft-cli` in
`PATH`. The script writes the final SVGs, app icon PNG, brand sheet PNG/PDF, and
native `.vectorcraft` files. Text in the brand sheet is outlined as well.
