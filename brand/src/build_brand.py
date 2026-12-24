#!/usr/bin/env python3
"""Build the Shatrox visual identity assets (v1.3, Rox the Rover Kid).

Source of truth for every lockup, mascot mark, app icon and the brand sheet.
Geometry, colors and layout live here; fonts are in brand/src/fonts (SIL OFL
1.1). Run from anywhere:

    python3 brand/src/build_brand.py            # build SVGs, native files, exports
    python3 brand/src/build_brand.py --stage    # only SVG artboards in a temp directory

Requires: fonttools, Pillow, vectorcraft-cli (for the full build).

Identity rules (v1.3):
- The complete logo is always [Rox mascot] + Shatrox wordmark; there is no
  wordmark-only logo asset.
- Rox is the only small mark / mascot; the old fused OX Rover glyph is retired.
- Wordmark: Sora ExtraBold title case, eye-O + X in the accent color.
- Dark surfaces: Warm Mist wordmark, Tactile Amber OX, Rox dark theme.
- Light surfaces: Warm Ink wordmark, Burnt Amber OX, Rox light theme
  (Amber Bright bezel + 8 px Warm Ink keyline for white/light contrast).
- One-color: Warm Mist or Warm Ink with a true knockout Rox mascot.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

SRC_DIR = Path(__file__).resolve().parent
BRAND_DIR = SRC_DIR.parent
FONT_DIR = SRC_DIR / "fonts"
NATIVE_DIR = SRC_DIR / "vectorcraft"
LOGO_DIR = BRAND_DIR / "logo"
STAGE_DIR = Path(tempfile.gettempdir()) / "shatrox-brand-stage"

# ---------------------------------------------------------------------------
# Palette (Tactile Amber, from qml/shatrox-display.qml; Burnt Amber is the
# QML shutdown amber, used for the OX accent on light surfaces).
# ---------------------------------------------------------------------------
INK = "#0E0D0A"       # Warm Ink
BLACK = "#000000"     # Obsidian (screen)
AMBER = "#F5B82E"     # Tactile Amber (primary brand)
AMBER_HI = "#FFE08A"  # Amber Bright (glint / Rox bezel on light)
ORANGE = "#FF7A2F"    # Signal Orange
MIST = "#F4EFE6"      # Warm Mist
MUTED = "#9C9486"     # Muted Sand
HUD = "#8E8472"       # HUD Gray
DEEP = "#5C4A20"      # Deep Amber
BURNT = "#B8841E"     # QML shutdown amber, OX accent on light surfaces
BODY = "#B9B1A1"      # body text on Warm Ink (derived)
RULE = "#3B311F"      # hairline on Warm Ink (derived)

PUPIL_W = 0.45
PUPIL_H = 0.16
EYE_RATIO = 148 / 156  # QML eye: 156 x 148
EYE_RADIUS = 0.28      # QML eye: radius = 0.28 * width

DESCRIPTOR = "LOCAL-FIRST ROBOT OS"

# Rox mascot geometry in its 800 x 800 authoring canvas (content is centered
# in that canvas by a small translate, see rox_group()).
ROX_CANVAS = 800.0
ROX_CENTER = 400.0
ROX_W = 585.0
ROX_H = 527.0
ROX_SHIFT_X = -10.5
ROX_SHIFT_Y = 27.5

# ---------------------------------------------------------------------------
# Fonts and text-to-path helpers
# ---------------------------------------------------------------------------


class Font:
    def __init__(self, filename: str):
        self.path = FONT_DIR / filename
        self.tt = TTFont(str(self.path))
        self.upm = self.tt["head"].unitsPerEm
        self.gs = self.tt.getGlyphSet()
        self.cmap = self.tt.getBestCmap()

    def glyph_name(self, ch: str) -> str | None:
        return self.cmap.get(ord(ch))

    def advance(self, ch: str) -> int:
        gname = self.glyph_name(ch)
        if gname is None:
            return int(self.upm * 0.5)
        return self.gs[gname].width

    def width(self, text: str, size: float, tracking: float = 0.0) -> float:
        scale = size / self.upm
        total = 0.0
        for ch in text:
            total += self.advance(ch) * scale + tracking * size
        return total - (tracking * size if text else 0.0)

    def run(self, text: str, x: float, baseline: float, size: float, fill: str,
            tracking: float = 0.0, anchor: str = "start") -> tuple[str, float]:
        scale = size / self.upm
        total = self.width(text, size, tracking)
        if anchor == "middle":
            x -= total / 2
        elif anchor == "end":
            x -= total
        parts: list[str] = []
        cx = x
        for ch in text:
            gname = self.glyph_name(ch)
            if gname is not None and ch != " ":
                pen = SVGPathPen(self.gs)
                tp = TransformPen(pen, (scale, 0, 0, -scale, cx, baseline))
                self.gs[gname].draw(tp)
                parts.append(f'<path d="{pen.getCommands()}" fill="{fill}"/>')
            cx += self.advance(ch) * scale + tracking * size
        return "".join(parts), total


_FONTS: dict[str, Font] = {}


def font(name: str) -> Font:
    files = {
        "regular": "Sora-Regular.ttf",
        "semibold": "Sora-SemiBold.ttf",
        "bold": "Sora-Bold.ttf",
        "extrabold": "Sora-ExtraBold.ttf",
        "mono": "IBMPlexMono-Medium.ttf",
    }
    if name not in _FONTS:
        _FONTS[name] = Font(files[name])
    return _FONTS[name]


# ---------------------------------------------------------------------------
# Eye mark and wordmark geometry
# ---------------------------------------------------------------------------
def squircle_path(x: float, y: float, w: float, h: float, r: float) -> str:
    return (
        f"M {x + r:.3f} {y:.3f} H {x + w - r:.3f} "
        f"Q {x + w:.3f} {y:.3f} {x + w:.3f} {y + r:.3f} "
        f"V {y + h - r:.3f} Q {x + w:.3f} {y + h:.3f} {x + w - r:.3f} {y + h:.3f} "
        f"H {x + r:.3f} Q {x:.3f} {y + h:.3f} {x:.3f} {y + h - r:.3f} "
        f"V {y + r:.3f} Q {x:.3f} {y:.3f} {x + r:.3f} {y:.3f} Z"
    )


def circle_path(cx: float, cy: float, r: float) -> str:
    return (
        f"M {cx - r:.3f} {cy:.3f} "
        f"A {r:.3f} {r:.3f} 0 1 0 {cx + r:.3f} {cy:.3f} "
        f"A {r:.3f} {r:.3f} 0 1 0 {cx - r:.3f} {cy:.3f} Z"
    )


def eye_svg(x: float, y: float, w: float, color: str = AMBER) -> str:
    """Amber squircle eye with a true even-odd capsule pupil cut-out."""
    h = w * EYE_RATIO
    r = w * EYE_RADIUS
    pw = w * PUPIL_W
    ph = h * PUPIL_H
    px = x + (w - pw) / 2
    py = y + (h - ph) / 2
    outer = squircle_path(x, y, w, h, r)
    inner = squircle_path(px, py, pw, ph, ph / 2)
    return f'<path d="{outer} {inner}" fill="{color}" fill-rule="evenodd"/>'


KERN_XB = {
    ("S", "x"): -6, ("t", "a"): -2, ("t", "o"): -2, ("t", "x"): 4,
    ("r", "a"): -4, ("r", "t"): 14, ("r", "o"): -2, ("r", "x"): 7,
    ("o", "x"): -14, ("x", "a"): -10, ("x", "t"): -4, ("x", "o"): -14,
}


class Wordmark:
    """Shatrox wordmark: Sora ExtraBold, title case, eye-O + accent X."""

    def __init__(self, size: float = 200, color: str = MIST, eye_color: str = AMBER,
                 ox_accent: bool = True):
        self.size = size
        self.color = color
        self.eye_color = eye_color
        self.ox_accent = ox_accent
        self.font = font("extrabold")
        self.scale = size / self.font.upm
        self._build()

    def _build(self) -> None:
        s = self.scale
        f = self.font
        x = 0.0
        prev: str | None = None
        parts: list[str] = []
        boxes: list[tuple[float, float, float, float]] = []
        seq = ["S", "h", "a", "t", "r", "EYE", "x"]
        for item in seq:
            if prev is not None:
                key = ("o" if prev == "EYE" else prev, "o" if item == "EYE" else item)
                k = 0.0 if (prev == "r" and item == "EYE") or (prev == "EYE" and item == "x") \
                    else float(KERN_XB.get(key, 0))
                x += k * s
            if item == "EYE":
                adv_o = f.advance("o") * s
                oh = (572 + 20) * s
                w = oh * (156 / 148)
                ex = x + (adv_o - w) / 2
                ey = -572 * s
                parts.append(eye_svg(ex, ey, w, self.eye_color))
                boxes.append((ex, ey, ex + w, ey + oh))
                x += adv_o
                prev = "o"
            else:
                gname = f.glyph_name(item)
                assert gname is not None
                glyph = f.gs[gname]
                pen = SVGPathPen(f.gs)
                tp = TransformPen(pen, (s, 0, 0, -s, x, 0))
                glyph.draw(tp)
                fill = self.eye_color if (item == "x" and self.ox_accent) else self.color
                parts.append(f'<path d="{pen.getCommands()}" fill="{fill}"/>')
                from fontTools.pens.boundsPen import BoundsPen
                bp = BoundsPen(f.gs)
                glyph.draw(bp)
                if bp.bounds:
                    bx0, by0, bx1, by1 = bp.bounds
                    boxes.append((x + bx0 * s, -by1 * s, x + bx1 * s, -by0 * s))
                x += glyph.width * s
                prev = item
        self.parts = parts
        self.width = x
        self.bounds = (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def group(self) -> str:
        return "".join(self.parts)


# ---------------------------------------------------------------------------
# Rox the Rover Kid (mascot + small mark)
# ---------------------------------------------------------------------------
# Full-color themes map the parts of Rox; mono themes use true cut-outs so the
# screen, eye glint and pod hubs show the background in single-color work.
ROX_THEMES: dict[str, dict] = {
    "rox-dark": {
        "mono": None,
        "bezel": MIST,
        "screen": INK,
        "limb": AMBER,
        "face": AMBER,
        "glint": AMBER_HI,
        "hub": INK,
    },
    "rox-light": {
        "mono": None,
        "bezel": AMBER_HI,
        "screen": INK,
        "limb": AMBER,
        "face": AMBER,
        "glint": AMBER_HI,
        "hub": INK,
        "keyline": INK,
        "keyline_w": 8.0,
    },
    "rox-mono-mist": {"mono": MIST},
    "rox-mono-ink": {"mono": INK},
}


def _rox_pod(cx: float, cy: float, s: float, r: float, theme: dict) -> str:
    if theme.get("mono"):
        c = theme["mono"]
        outer = squircle_path(cx - s / 2, cy - s / 2, s, s, r)
        inner = circle_path(cx, cy, 8.0)
        return f'<path d="{outer} {inner}" fill="{c}" fill-rule="evenodd"/>'
    return (
        f'<rect x="{cx - s / 2:.3f}" y="{cy - s / 2:.3f}" width="{s:.3f}" '
        f'height="{s:.3f}" rx="{r:.3f}" fill="{theme["limb"]}"/>'
        f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="8" fill="{theme["hub"]}"/>'
    )


def rox_content(theme_name: str) -> str:
    """Rox in the 800 x 800 authoring coordinates (before the centering shift)."""
    t = ROX_THEMES[theme_name]
    mono = t.get("mono")
    parts: list[str] = []

    if mono:
        # Limbs and horns.
        c = mono
        for d in [
            "M 292 300 Q 230 300 180 322",
            "M 505 252 Q 580 220 638 172",
            "M 316 432 Q 270 500 224 558",
            "M 498 432 Q 548 505 580 558",
        ]:
            parts.append(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="28" stroke-linecap="round"/>')
        for d in [
            "M 310 210 C 306 174 292 152 262 144",
            "M 490 210 C 494 174 508 152 538 144",
        ]:
            parts.append(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="28" stroke-linecap="round"/>')
        # Bezel with the screen cut out as a true hole.
        outer = squircle_path(254, 194, 292, 262, 86)
        screen = squircle_path(278, 218, 244, 214, 64)
        parts.append(f'<path d="{outer} {screen}" fill="{c}" fill-rule="evenodd"/>')
        # Face: eye with a glint hole, wink and smile.
        eye_outer = squircle_path(320, 272, 66, 62, 18)
        glint = squircle_path(333, 284, 21, 12, 6)
        parts.append(f'<path d="{eye_outer} {glint}" fill="{c}" fill-rule="evenodd"/>')
        parts.append(f'<path d="M 426 324 Q 456 288 488 322" fill="none" stroke="{c}" stroke-width="16" stroke-linecap="round"/>')
        parts.append(f'<path d="M 366 388 Q 400 416 432 388" fill="none" stroke="{c}" stroke-width="13" stroke-linecap="round"/>')
        parts.append(_rox_pod(160, 322, 84, 24, t))
        parts.append(_rox_pod(660, 152, 86, 25, t))
        parts.append(_rox_pod(214, 586, 88, 26, t))
        parts.append(_rox_pod(592, 592, 88, 26, t))
        return "".join(parts)

    # Full color: optional Warm Ink keyline underlay (light theme), then limbs,
    # horns, bezel, screen, face, pods.
    kw = float(t.get("keyline_w", 0.0))
    kc = t.get("keyline")
    if kc:
        for d in [
            "M 292 300 Q 230 300 180 322",
            "M 505 252 Q 580 220 638 172",
            "M 316 432 Q 270 500 224 558",
            "M 498 432 Q 548 505 580 558",
            "M 310 210 C 306 174 292 152 262 144",
            "M 490 210 C 494 174 508 152 538 144",
        ]:
            parts.append(f'<path d="{d}" fill="none" stroke="{kc}" stroke-width="{28 + 2 * kw:.1f}" stroke-linecap="round"/>')
        for cx, cy, s, r in [(160, 322, 84, 24), (660, 152, 86, 25), (214, 586, 88, 26), (592, 592, 88, 26)]:
            parts.append(f'<rect x="{cx - s / 2}" y="{cy - s / 2}" width="{s}" height="{s}" rx="{r}" fill="{kc}" stroke="{kc}" stroke-width="{2 * kw:.1f}"/>')
        parts.append(f'<rect x="254" y="194" width="292" height="262" rx="86" fill="{kc}" stroke="{kc}" stroke-width="{2 * kw:.1f}"/>')
    for d in [
        "M 292 300 Q 230 300 180 322",
        "M 505 252 Q 580 220 638 172",
        "M 316 432 Q 270 500 224 558",
        "M 498 432 Q 548 505 580 558",
    ]:
        parts.append(f'<path d="{d}" fill="none" stroke="{t["limb"]}" stroke-width="28" stroke-linecap="round"/>')
    for d in [
        "M 310 210 C 306 174 292 152 262 144",
        "M 490 210 C 494 174 508 152 538 144",
    ]:
        parts.append(f'<path d="{d}" fill="none" stroke="{t["limb"]}" stroke-width="28" stroke-linecap="round"/>')
    parts.append(f'<rect x="254" y="194" width="292" height="262" rx="86" fill="{t["bezel"]}"/>')
    parts.append(f'<rect x="278" y="218" width="244" height="214" rx="64" fill="{t["screen"]}"/>')
    parts.append(f'<rect x="320" y="272" width="66" height="62" rx="18" fill="{t["face"]}"/>')
    parts.append(f'<rect x="333" y="284" width="21" height="12" rx="6" fill="{t["glint"]}"/>')
    parts.append(f'<path d="M 426 324 Q 456 288 488 322" fill="none" stroke="{t["face"]}" stroke-width="16" stroke-linecap="round"/>')
    parts.append(f'<path d="M 366 388 Q 400 416 432 388" fill="none" stroke="{t["face"]}" stroke-width="13" stroke-linecap="round"/>')
    parts.append(_rox_pod(160, 322, 84, 24, t))
    parts.append(_rox_pod(660, 152, 86, 25, t))
    parts.append(_rox_pod(214, 586, 88, 26, t))
    parts.append(_rox_pod(592, 592, 88, 26, t))
    return "".join(parts)


def rox_group(theme_name: str) -> str:
    """Rox centered on its 800 x 800 canvas at (400, 400)."""
    return (
        f'<g transform="translate({ROX_SHIFT_X},{ROX_SHIFT_Y})">'
        + rox_content(theme_name) + "</g>"
    )


def rox_width(height: float) -> float:
    return height * ROX_W / ROX_H


def rox_placed_center(theme_name: str, cx: float, cy: float, height: float) -> str:
    s = height / ROX_H
    tx = cx - ROX_CENTER * s
    ty = cy - ROX_CENTER * s
    return (
        f'<g transform="translate({tx:.4f},{ty:.4f}) scale({s:.6f})">'
        + rox_group(theme_name) + "</g>"
    )


def rox_mark_svg(theme_name: str, title: str = "Shatrox - Rox the Rover Kid") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ROX_CANVAS:.0f}" '
        f'height="{ROX_CANVAS:.0f}" viewBox="0 0 {ROX_CANVAS:.0f} {ROX_CANVAS:.0f}">'
        f"<title>{title}</title>{rox_group(theme_name)}</svg>"
    )


# ---------------------------------------------------------------------------
# Lockup: [Rox] Shatrox (mascot always on the left)
# ---------------------------------------------------------------------------
LOCKUP_THEMES: dict[str, dict] = {
    "dark": {"word": MIST, "accent": AMBER, "desc": MUTED, "rox": "rox-dark"},
    "light": {"word": INK, "accent": BURNT, "desc": DEEP, "rox": "rox-light"},
    "mono-white": {"word": MIST, "accent": MIST, "desc": MUTED, "rox": "rox-mono-mist"},
    "mono-black": {"word": INK, "accent": INK, "desc": DEEP, "rox": "rox-mono-ink"},
}

# Lockup proportions relative to the wordmark visual height (wh = 154.4 at
# wordmark font size 200).
ROX_LOCKUP_HEIGHT = 1.75   # Rox visual height / wordmark visual height
ROX_LOCKUP_GAP = 0.30      # gap / wordmark visual height
ROX_LOCKUP_DROP = 0.035    # Rox bottom below wordmark bottom / Rox height


def lockup_art(theme_name: str, tagline: bool = False) -> dict:
    """Return {'svg', 'bounds'} in normalized coords (wordmark top-left = 0,0)."""
    th = LOCKUP_THEMES[theme_name]
    wm = Wordmark(size=200, color=th["word"], eye_color=th["accent"])
    wx0, wy0, wx1, wy1 = wm.bounds
    ww = wx1 - wx0
    wh = wy1 - wy0
    wm_svg = f'<g transform="translate({-wx0:.3f},{-wy0:.3f})">{wm.group()}</g>'

    mh = wh * ROX_LOCKUP_HEIGHT
    mw = rox_width(mh)
    gap = wh * ROX_LOCKUP_GAP
    drop = mh * ROX_LOCKUP_DROP
    # Mascot sits to the left of the wordmark.
    mcx = -gap - mw / 2
    mcy = wh + drop - mh / 2
    rox_svg = rox_placed_center(th["rox"], mcx, mcy, mh)

    x0 = -gap - mw
    y0 = wh + drop - mh
    x1 = ww
    y1 = max(wh + drop, wh)

    parts = rox_svg + wm_svg
    if tagline:
        desc_size = 200 * 0.20
        baseline = wh + 200 * 0.28 + desc_size * 0.73
        desc, _ = font("mono").run(DESCRIPTOR, 0, baseline, desc_size, th["desc"], tracking=0.10)
        parts += desc
        y1 = max(y1, baseline)

    return {"svg": parts, "bounds": (x0, y0, x1, y1)}


def lockup_svg(theme_name: str, tagline: bool = False, pad: float = 50.0,
               title: str = "Shatrox - Rox the Rover Kid") -> str:
    art = lockup_art(theme_name, tagline=tagline)
    x0, y0, x1, y1 = art["bounds"]
    vx, vy = x0 - pad, y0 - pad
    vw, vh = (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.3f}" height="{vh:.3f}" '
        f'viewBox="{vx:.3f} {vy:.3f} {vw:.3f} {vh:.3f}">'
        f"<title>{title}</title>{art['svg']}</svg>"
    )


def place_art(art: dict, x: float, y: float, width: float | None = None,
              height: float | None = None) -> tuple[str, float, float]:
    """Place art with its visual bounds top-left at (x, y)."""
    x0, y0, x1, y1 = art["bounds"]
    bw, bh = x1 - x0, y1 - y0
    s = width / bw if width is not None else height / bh
    tx, ty = x - x0 * s, y - y0 * s
    return (
        f'<g transform="translate({tx:.3f},{ty:.3f}) scale({s:.6f})">{art["svg"]}</g>',
        bw * s, bh * s,
    )


def place_art_center(art: dict, cx: float, cy: float, max_w: float,
                     max_h: float) -> tuple[str, float, float]:
    x0, y0, x1, y1 = art["bounds"]
    bw, bh = x1 - x0, y1 - y0
    s = min(max_w / bw, max_h / bh)
    tx = cx - ((x0 + x1) / 2) * s
    ty = cy - ((y0 + y1) / 2) * s
    return (
        f'<g transform="translate({tx:.3f},{ty:.3f}) scale({s:.6f})">{art["svg"]}</g>',
        bw * s, bh * s,
    )


# ---------------------------------------------------------------------------
# App icon
# ---------------------------------------------------------------------------
APP_ICON_SIZE = 512.0
APP_ICON_RADIUS = 0.225
APP_ROX_FRAC = 0.72


def app_icon_group(x: float, y: float, size: float, border: bool = False) -> str:
    r = size * APP_ICON_RADIUS
    stroke = f' stroke="{RULE}" stroke-width="{max(0.75, size / 220):.2f}"' if border else ""
    return (
        f'<rect x="{x:.3f}" y="{y:.3f}" width="{size:.3f}" height="{size:.3f}" '
        f'rx="{r:.3f}" fill="{INK}"{stroke}/>'
        + rox_placed_center("rox-dark", x + size / 2, y + size / 2, size * APP_ROX_FRAC)
    )


def app_icon_svg() -> str:
    s = APP_ICON_SIZE
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{s:.0f}" height="{s:.0f}" '
        f'viewBox="0 0 {s:.0f} {s:.0f}">'
        f"<title>Shatrox - Rox app icon</title>{app_icon_group(0, 0, s)}</svg>"
    )


# ---------------------------------------------------------------------------
# Brand sheet (A4 landscape, 297 x 210 mm, design grid 1800 x 1273)
# ---------------------------------------------------------------------------
def rect(x: float, y: float, w: float, h: float, fill: str, rx: float = 0,
         stroke: str | None = None, sw: float = 1.0) -> str:
    st = f' stroke="{stroke}" stroke-width="{sw:.2f}"' if stroke else ""
    return (
        f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" '
        f'rx="{rx:.2f}" fill="{fill}"{st}/>'
    )


def rule(x1: float, y1: float, x2: float, y2: float, color: str = RULE,
         sw: float = 1.2) -> str:
    return (
        f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
        f'stroke="{color}" stroke-width="{sw:.2f}"/>'
    )


def label(text: str, x: float, baseline: float, color: str, size: float = 14,
          tracking: float = 0.14, anchor: str = "start") -> str:
    svg, _ = font("mono").run(text, x, baseline, size, color, tracking=tracking, anchor=anchor)
    return svg


def brand_sheet_svg() -> str:
    W, H = 1800, 1273
    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" '
        f'viewBox="0 0 {W} {H}">'
        f"<title>Shatrox Visual Identity</title>"
    )
    out.append(rect(-4, -4, W + 8, H + 8, INK))

    # ---- Header -----------------------------------------------------------
    out.append(rox_placed_center("rox-dark", 88, 65, 34))
    out.append(label("SHATROX", 122, 69, AMBER, 16, 0.14))
    out.append(label("/  BRAND SYSTEM 01", 234, 69, MUTED, 16, 0.12))
    out.append(label("VISUAL IDENTITY / v1.3 / 2026", 1728, 69, MUTED, 15, 0.12, "end"))
    out.append(rule(72, 90, 1728, 90))

    # ---- Hero: primary lockup, mascot on the left of the wordmark ---------
    out.append(label("01 / PRIMARY LOCKUP", 72, 136, AMBER, 15.5, 0.14))
    hero = lockup_art("dark", tagline=True)
    hero_svg, _, _ = place_art(hero, 72, 156, width=1080)
    out.append(hero_svg)
    concept = [
        "The complete logo pairs the Shatrox wordmark with Rox, the small mark: O is the robot's eye, X is its",
        "four mecanum wheels, and Rox brings the screen face, sensor horns and wheel pods to life.",
    ]
    for i, line_text in enumerate(concept):
        tsvg, _ = font("regular").run(line_text, 72, 532 + i * 33, 22, BODY)
        out.append(tsvg)

    # ---- Hero right: the small mark + app icon ----------------------------
    out.append(rule(1158, 120, 1158, 566))
    out.append(label("THE SMALL MARK", 1188, 140, AMBER, 15.5, 0.14))
    out.append(app_icon_group(1188, 170, 150, border=True))
    out.append(label("APP ICON", 1370, 196, MIST, 14.5, 0.12))
    out.append(label("Warm Ink tile + Rox", 1370, 220, HUD, 13.5, 0.05))
    mx = 1370.0
    cy = 272.0
    for s in [48, 32, 24, 16]:
        w = rox_width(float(s))
        out.append(rox_placed_center("rox-dark", mx + w / 2, cy, float(s)))
        mx += w + 14
    out.append(label("MARK 16 / 24 / 32 / 48 PX", 1370, 324, HUD, 12.5, 0.04))
    small_copy = [
        "Rox is the small mark and mascot: a screen-faced rover",
        "with sensor horns, four amber wheel pods, a wink and",
        "a smile.",
    ]
    for i, line_text in enumerate(small_copy):
        tsvg, _ = font("regular").run(line_text, 1188, 392 + i * 29.5, 18.5, BODY)
        out.append(tsvg)

    out.append(rule(72, 592, 1728, 592))

    # ---- 02: Rox anatomy ---------------------------------------------------
    out.append(label("02 / ROX ANATOMY", 72, 636, AMBER, 15.5, 0.14))
    out.append(rox_placed_center("rox-dark", 180, 786, 184))
    out.append(label("O / SCREEN EYE", 306, 712, AMBER, 13.5, 0.10))
    out.append(label("squircle 156 : 148 / pupil 45 x 16", 306, 734, MUTED, 12.5, 0.03))
    out.append(label("X / FOUR PODS", 306, 792, AMBER, 13.5, 0.10))
    out.append(label("mecanum pods on 45 deg arms", 306, 814, MUTED, 12.5, 0.03))
    out.append(label("ROX / SMALL MARK", 306, 866, AMBER, 13.5, 0.10))
    out.append(label("screen face + horns + wheel pods", 306, 888, MUTED, 12.5, 0.03))

    # ---- 03: color ---------------------------------------------------------
    out.append(label("03 / COLOR", 626, 636, AMBER, 15.5, 0.14))
    swatches = [
        ("Tactile Amber", AMBER, "#F5B82E"),
        ("Amber Bright", AMBER_HI, "#FFE08A"),
        ("Signal Orange", ORANGE, "#FF7A2F"),
        ("Warm Mist", MIST, "#F4EFE6"),
        ("Warm Ink", INK, "#0E0D0A"),
        ("Muted Sand", MUTED, "#9C9486"),
        ("Deep Amber", DEEP, "#5C4A20"),
        ("Burnt Amber", BURNT, "#B8841E"),
    ]
    for i, (name, hexv, hexcode) in enumerate(swatches):
        row, col = divmod(i, 4)
        sx = 626 + col * 124
        sy = 664 + row * 130
        stroke = DEEP if hexv == INK else None
        out.append(rect(sx, sy, 84, 70, hexv, rx=18, stroke=stroke, sw=1.2))
        nsvg, _ = font("mono").run(name, sx, sy + 93, 14, MIST, tracking=0.02)
        hsvg, _ = font("mono").run(hexcode, sx, sy + 113, 13, MUTED, tracking=0.04)
        out.append(nsvg)
        out.append(hsvg)

    # ---- 04: typography ----------------------------------------------------
    out.append(label("04 / TYPOGRAPHY", 1180, 636, AMBER, 15.5, 0.14))
    t1, _ = font("extrabold").run("Sora ExtraBold", 1180, 686, 34, MIST)
    t2, _ = font("mono").run("Wordmark / display headings", 1180, 709, 14, MUTED, tracking=0.04)
    t3, _ = font("mono").run("IBM Plex Mono Medium", 1180, 764, 26, MIST, tracking=0.02)
    t4, _ = font("mono").run("Descriptor / technical labels", 1180, 787, 14, MUTED, tracking=0.04)
    t5, _ = font("mono").run("LOCAL-FIRST ROBOT OS  0123", 1180, 836, 17, MUTED, tracking=0.08)
    t6, _ = font("mono").run("Sora + IBM Plex Mono / SIL OFL 1.1", 1180, 884, 13.5, HUD, tracking=0.04)
    for t in (t1, t2, t3, t4, t5, t6):
        out.append(t)

    out.append(rule(72, 922, 1728, 922))

    # ---- 05: variants and small sizes -------------------------------------
    out.append(label("05 / VARIANTS & SMALL SIZES", 72, 950, AMBER, 15.5, 0.14))
    panel_y = 966.0
    panel_h = 208.0
    panel_w = 396.0
    gap = 24.0
    xs = [72 + i * (panel_w + gap) for i in range(4)]

    # Panel 1: dark primary lockup
    out.append(rect(xs[0], panel_y, panel_w, panel_h, "#12100C", rx=18, stroke=RULE, sw=1.0))
    out.append(label("PRIMARY / DARK", xs[0] + 22, panel_y + 30, MUTED, 13, 0.12))
    p1, _, _ = place_art_center(lockup_art("dark"), xs[0] + panel_w / 2, panel_y + 104, 316, 130)
    out.append(p1)
    out.append(label("Warm Mist + Tactile Amber", xs[0] + 22, panel_y + 186, MUTED, 12.5, 0.05))

    # Panel 2: light primary lockup
    out.append(rect(xs[1], panel_y, panel_w, panel_h, MIST, rx=18))
    out.append(label("PRIMARY / LIGHT", xs[1] + 22, panel_y + 30, DEEP, 13, 0.12))
    p2, _, _ = place_art_center(lockup_art("light"), xs[1] + panel_w / 2, panel_y + 104, 316, 130)
    out.append(p2)
    out.append(label("Warm Ink + Burnt Amber + keyline Rox", xs[1] + 22, panel_y + 186, DEEP, 12.5, 0.04))

    # Panel 3: one-color white lockup
    out.append(rect(xs[2], panel_y, panel_w, panel_h, "#12100C", rx=18, stroke=RULE, sw=1.0))
    out.append(label("ONE COLOR / WHITE", xs[2] + 22, panel_y + 30, MUTED, 13, 0.12))
    p3, _, _ = place_art_center(lockup_art("mono-white"), xs[2] + panel_w / 2, panel_y + 104, 316, 130)
    out.append(p3)
    out.append(label("Warm Mist, one color", xs[2] + 22, panel_y + 186, MUTED, 12.5, 0.05))

    # Panel 4: app icon and Rox mark sizes
    out.append(rect(xs[3], panel_y, panel_w, panel_h, "#12100C", rx=18, stroke=RULE, sw=1.0))
    out.append(label("ROX / APP ICON", xs[3] + 22, panel_y + 30, MUTED, 13, 0.12))
    out.append(app_icon_group(xs[3] + 34, panel_y + 64, 92, border=True))
    cy = panel_y + 64 + 46
    mx = xs[3] + 170
    for s in [48, 32, 24, 16]:
        w = rox_width(float(s))
        out.append(rox_placed_center("rox-dark", mx + w / 2, cy, float(s)))
        out.append(label(str(s), mx + w / 2, panel_y + 186, HUD, 12, 0.04, "middle"))
        mx += w + 16

    # ---- Footer ------------------------------------------------------------
    out.append(rule(72, 1198, 1728, 1198))
    out.append(label("SHATROX / VISUAL IDENTITY / v1.3", 72, 1226, HUD, 13, 0.08))
    out.append(label("Rox the Rover Kid / Observe + eXplore. Local-first. Yours.", 900, 1226, MUTED, 13, 0.05, "middle"))
    out.append(label("Sora + IBM Plex Mono / SIL OFL 1.1", 1728, 1226, HUD, 13, 0.08, "end"))

    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def write_svg(path: Path, svg: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg, encoding="utf-8")


def build_artboards() -> dict[str, str]:
    """Return name -> SVG for every deliverable artboard."""
    art: dict[str, str] = {}
    art["shatrox-logo-dark.svg"] = lockup_svg("dark", title="Shatrox - primary lockup")
    art["shatrox-logo-light.svg"] = lockup_svg("light", title="Shatrox - primary lockup")
    art["shatrox-logo-tagline-dark.svg"] = lockup_svg(
        "dark", tagline=True, title="Shatrox - Local-first Robot OS")
    art["shatrox-logo-tagline-light.svg"] = lockup_svg(
        "light", tagline=True, title="Shatrox - Local-first Robot OS")
    art["shatrox-logo-mono-white.svg"] = lockup_svg("mono-white", title="Shatrox - one-color lockup")
    art["shatrox-logo-mono-black.svg"] = lockup_svg("mono-black", title="Shatrox - one-color lockup")

    art["shatrox-mark-dark.svg"] = rox_mark_svg("rox-dark")
    art["shatrox-mark-light.svg"] = rox_mark_svg("rox-light")
    art["shatrox-mark-mono-white.svg"] = rox_mark_svg("rox-mono-mist")
    art["shatrox-mark-mono-black.svg"] = rox_mark_svg("rox-mono-ink")

    art["shatrox-app-icon.svg"] = app_icon_svg()
    art["brand-sheet.svg"] = brand_sheet_svg()
    return art


def run_vectorcraft(args: list[str]) -> dict:
    import json
    cmd = ["vectorcraft-cli"] + args
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"vectorcraft-cli failed: {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    text = proc.stdout.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(text.splitlines()[-1])
    except json.JSONDecodeError:
        return {"raw": text}


def build_exports(art: dict[str, str]) -> None:
    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    STAGE_DIR.mkdir(parents=True)
    NATIVE_DIR.mkdir(parents=True, exist_ok=True)
    LOGO_DIR.mkdir(parents=True, exist_ok=True)

    for name, svg in art.items():
        write_svg(STAGE_DIR / name, svg)

    # Convert every artboard to a native .vectorcraft source.
    for name in art:
        native_name = name.replace(".svg", ".vectorcraft")
        native_path = NATIVE_DIR / native_name
        res = run_vectorcraft(["convert", str(STAGE_DIR / name), str(native_path)])
        if res.get("warnings"):
            print(f"warn {name}: {res['warnings']}", file=sys.stderr)

    # Deliver logo/mark/app-icon SVGs from their native files.
    for name in art:
        if name == "brand-sheet.svg":
            continue
        native_path = NATIVE_DIR / name.replace(".svg", ".vectorcraft")
        run_vectorcraft(["convert", str(native_path), str(LOGO_DIR / name)])

    # App icon PNG (512).
    run_vectorcraft([
        "convert", str(NATIVE_DIR / "shatrox-app-icon.vectorcraft"),
        str(LOGO_DIR / "shatrox-app-icon-512.png"), "--scale", "1",
    ])

    # High-res transparent lockup PNGs (1600 px wide).
    for name, target in [
        ("shatrox-logo-dark.vectorcraft", "shatrox-logo-dark-1600.png"),
        ("shatrox-logo-light.vectorcraft", "shatrox-logo-light-1600.png"),
    ]:
        npath = NATIVE_DIR / name
        info = run_vectorcraft(["info", str(npath)])
        artboard = info.get("artboards", [{}])[0].get("rect", [0, 0, 1200, 400])
        width = float(artboard[2])
        scale = 1600.0 / width
        tmp_png = STAGE_DIR / ("tmp-" + target)
        run_vectorcraft(["convert", str(npath), str(tmp_png), "--scale", f"{scale:.6f}"])
        shutil.copyfile(tmp_png, LOGO_DIR / target)

    # Brand sheet PNG (1800 px wide) and A4 PDF from the native artboard.
    sheet_native = NATIVE_DIR / "brand-sheet.vectorcraft"
    info = run_vectorcraft(["info", str(sheet_native)])
    sheet_width_pt = float(info["artboards"][0]["rect"][2])  # A4 = 841.89 pt
    sheet_scale = 1800.0 / sheet_width_pt
    run_vectorcraft([
        "convert", str(sheet_native), str(BRAND_DIR / "brand-sheet.png"),
        "--scale", f"{sheet_scale:.6f}",
    ])
    run_vectorcraft([
        "convert", str(sheet_native), str(BRAND_DIR / "brand-sheet.pdf"),
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Shatrox brand assets")
    parser.add_argument("--stage", action="store_true", help="only write SVG artboards to the stage dir")
    args = parser.parse_args()

    art = build_artboards()

    if args.stage:
        if STAGE_DIR.exists():
            shutil.rmtree(STAGE_DIR)
        STAGE_DIR.mkdir(parents=True)
        for name, svg in art.items():
            write_svg(STAGE_DIR / name, svg)
        print(f"Wrote {len(art)} artboards to {STAGE_DIR}")
        return 0

    if shutil.which("vectorcraft-cli") is None:
        print("vectorcraft-cli not found in PATH", file=sys.stderr)
        return 1
    build_exports(art)

    from PIL import Image
    for p in sorted((BRAND_DIR / "brand-sheet.png", LOGO_DIR / "shatrox-app-icon-512.png",
                     LOGO_DIR / "shatrox-logo-dark-1600.png", LOGO_DIR / "shatrox-logo-light-1600.png")):
        with Image.open(p) as im:
            print(f"{p.relative_to(BRAND_DIR)}: {im.size[0]}x{im.size[1]} {im.mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
