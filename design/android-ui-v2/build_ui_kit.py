#!/usr/bin/env python3
"""Build the Shatrox Android Companion App v2 UI/UX design system in ArtCraft FigCraft.

Generates:
  - design/android-ui-v2/shatrox-android-v2.script.json
  - design/android-ui-v2/shatrox-android-v2.figcraft
  - design/android-ui-v2/previews/*.png (2x retina exports of all 8 screens)
  - design/android-ui-v2/previews/contact-sheet.png (side-by-side visual review sheet)

Coordinate system: 412x915 logical dp (portrait) and 915x412 logical dp (landscape),
exported at 2x scale (824x1830 / 1830x824) so every coordinate maps 1:1 to Jetpack Compose dp/sp.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
PREVIEW_DIR = OUT_DIR / "previews"
FIGCRAFT = OUT_DIR / "shatrox-android-v2.figcraft"
SCRIPT = OUT_DIR / "shatrox-android-v2.script.json"
APP_ICON = ROOT / "brand" / "logo" / "shatrox-app-icon-512.png"
FONT_SRC = ROOT / "brand" / "src" / "fonts"

# ---------------------------------------------------------------------------
# Tactile Instrument Design Tokens (Dark + Light, WCAG AA verified)
# ---------------------------------------------------------------------------
DARK = {
    "bg": "#000000",
    "chrome": "#0E0D0A",
    "card": "#171511",
    "high": "#221F18",
    "hairline": "#2E2A21",
    "primary": "#F5B82E",
    "on_primary": "#0E0D0A",
    "primary_dim": "#352A12",
    "primary_stroke": "#5C4A20",
    "amber_bright": "#FFE08A",
    "green": "#4CC38A",
    "green_dim": "#13291E",
    "orange": "#FF7A2F",
    "on_orange": "#0E0D0A",
    "orange_dim": "#331A0D",
    "orange_stroke": "#6E3516",
    "text": "#F4EFE6",
    "text_muted": "#9C9486",
    "text_dim": "#70685B",
    "bezel": "#080706",
    "pill_bg": "#252119",
}

LIGHT = {
    "bg": "#F4EFE6",
    "chrome": "#FDFBF7",
    "card": "#FDFBF7",
    "high": "#EFE8D9",
    "hairline": "#DDD4C2",
    "primary": "#9A6B12",
    "on_primary": "#FDFBF7",
    "primary_dim": "#F6E8C4",
    "primary_stroke": "#D8BC7A",
    "amber_bright": "#F5B82E",
    "green": "#1B7F4C",
    "green_dim": "#DFF3E8",
    "orange": "#D9531E",
    "on_orange": "#FDFBF7",
    "orange_dim": "#FCE4D8",
    "orange_stroke": "#E6A58A",
    "text": "#14120E",
    "text_muted": "#5C5446",
    "text_dim": "#857B6A",
    "bezel": "#0E0D0A",
    "pill_bg": "#EFE8D9",
}

SORA = "Sora"
MONO = "IBM Plex Mono"


class Doc:
    """Reproducible FigCraft command builder with deterministic node IDs."""

    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.expected: list[tuple[int, int]] = []
        self.next_id = 2

    def _create(self, command: str, params: dict) -> int:
        nid = self.next_id
        self.next_id += 1
        self.expected.append((len(self.steps), nid))
        self.steps.append({"command": command, "params": params})
        return nid

    def _step(self, command: str, params: dict) -> None:
        self.steps.append({"command": command, "params": params})

    def frame(self, name: str, x: float, y: float, w: float, h: float, fill: str, **props) -> int:
        return self._create("frame.create", {
            "x": x, "y": y, "width": w, "height": h, "name": name,
            "props": {"clip": True, "fill": fill, **props},
        })

    def rect(
        self, parent: int, x: float, y: float, w: float, h: float,
        fill: str | None = "none", radius: float = 0, name: str = "rect",
        stroke: str | None = None, stroke_w: float = 1, **props,
    ) -> int:
        p = {"cornerRadius": radius, **props}
        if fill is not None and "fills" not in p:
            p["fill"] = fill
        if stroke:
            p["strokes"] = [stroke]
            p["strokeWeight"] = stroke_w
        return self._create("shape.rectangle", {
            "x": x, "y": y, "width": w, "height": h, "parent": parent, "name": name, "props": p,
        })

    def ellipse(
        self, parent: int, x: float, y: float, w: float, h: float,
        fill: str = "none", name: str = "ellipse",
        stroke: str | None = None, stroke_w: float = 1, **props,
    ) -> int:
        p = {"fill": fill, **props}
        if stroke:
            p["strokes"] = [stroke]
            p["strokeWeight"] = stroke_w
        return self._create("node.create", {
            "type": "ellipse", "x": x, "y": y, "width": w, "height": h,
            "parent": parent, "name": name, "props": p,
        })

    def vector(
        self, parent: int, path: str, x: float = 0, y: float = 0,
        fill: str = "none", stroke: str | None = None, stroke_w: float = 2,
        name: str = "vec", **props,
    ) -> int:
        p = {"fill": fill, **props}
        if stroke:
            p["strokes"] = [stroke]
            p["strokeWeight"] = stroke_w
        return self._create("vector.create", {
            "path": path, "x": x, "y": y, "parent": parent, "name": name, "props": p,
        })

    def text(
        self, parent: int, x: float, y: float, text: str, size: float, fill: str,
        w: float | None = None, style: str = "Regular", align: str = "left",
        lh: str = "125%", family: str = SORA, name: str | None = None, **props,
    ) -> int:
        p = {
            "fontFamily": family, "fontStyle": style, "fontSize": size, "fill": fill,
            "lineHeight": lh, "textAlign": align, **props,
        }
        params: dict = {
            "text": text, "x": x, "y": y, "parent": parent, "props": p,
            "name": name or text.split("\n")[0][:36],
        }
        if w is not None:
            params["width"] = w
        return self._create("text.create", params)

    def image(
        self, parent: int, path: Path, x: float, y: float, w: float, h: float,
        radius: float = 0, name: str = "img", mode: str = "fill",
    ) -> int:
        rel = path.resolve().relative_to(ROOT).as_posix()
        nid = self._create("image.place", {
            "path": rel, "x": x, "y": y, "width": w, "height": h,
            "parent": parent, "name": name, "mode": mode,
        })
        if radius:
            self._step("node.set", {"ids": [nid], "cornerRadius": radius})
        return nid

    def blur(self, nid: int, radius: float) -> None:
        self._step("effect.add", {
            "ids": [nid], "type": "layerBlur",
            "effect": {"type": "layerBlur", "radius": radius},
        })

    def run(self, out_figcraft: Path, script_path: Path) -> None:
        script_path.write_text(json.dumps(self.steps, ensure_ascii=False, indent=1), encoding="utf-8")
        res = subprocess.run(
            ["figcraft-cli", "run", str(script_path), "--out", str(out_figcraft)],
            capture_output=True, text=True, cwd=str(ROOT),
        )
        lines = [json.loads(line) for line in res.stdout.splitlines() if line.startswith("{")]
        bad = [line for line in lines if not line.get("ok")]
        if res.returncode != 0 or bad:
            raise SystemExit(
                f"figcraft run failed:\n{res.stderr[-2000:]}\n{bad[:3]}"
            )


# ---------------------------------------------------------------------------
# Shared UI Primitives
# ---------------------------------------------------------------------------
def draw_status_bar(doc: Doc, f: int, t: dict, w: float = 412) -> None:
    doc.rect(f, 0, 0, w, 30, fill=t["chrome"], name="status-bar-bg")
    doc.text(f, 20, 8, "9:41", 12, t["text"], style="SemiBold", family=MONO)
    # Signal + Wi-Fi + Battery minimal bars
    bx = w - 68
    for i, bh in enumerate((5, 7, 9, 11)):
        doc.rect(f, bx + i * 4, 18 - bh, 2.5, bh, fill=t["text_muted"], radius=1)
    doc.rect(f, w - 44, 9, 20, 10, fill="none", radius=2.5, stroke=t["text_muted"], stroke_w=1.2)
    doc.rect(f, w - 42, 11, 14, 6, fill=t["green"], radius=1)
    doc.rect(f, w - 23, 12, 2, 4, fill=t["text_muted"], radius=1)


def draw_top_bar(
    doc: Doc, f: int, t: dict, title: str, subtitle: str = "LIVE · SSE",
    online: bool = True, show_back: bool = False, show_stop: bool = True,
    show_settings: bool = True, active_stop: bool = False,
) -> None:
    y0 = 30
    doc.rect(f, 0, y0, 412, 56, fill=t["chrome"], name="top-bar")
    doc.rect(f, 0, y0 + 55, 412, 1, fill=t["hairline"], name="top-bar-divider")

    if show_back:
        doc.vector(f, "M 28 58 L 20 58 M 20 58 L 25 53 M 20 58 L 25 63", stroke=t["text"], stroke_w=2.2, name="back-arrow")
        doc.text(f, 44, y0 + 16, title, 19, t["text"], style="Bold")
    else:
        doc.image(f, APP_ICON, 16, y0 + 12, 32, 32, radius=8, name="rox-mini")
        doc.text(f, 58, y0 + 10, title, 17, t["text"], style="Bold")
        dot_color = t["green"] if online else t["orange"]
        doc.ellipse(f, 58, y0 + 36, 7, 7, fill=dot_color, name="conn-dot")
        doc.text(f, 70, y0 + 32, subtitle, 10, t["text_muted"], style="Medium", family=MONO)

    if show_stop:
        sx = 282 if show_settings else 326
        stop_fill = t["orange"] if active_stop else t["orange_dim"]
        stop_text = t["on_orange"] if active_stop else t["orange"]
        doc.rect(
            f, sx, y0 + 12, 74, 32, fill=stop_fill, radius=16,
            stroke=t["orange"], stroke_w=1.4, name="topbar-stop",
        )
        doc.rect(f, sx + 11, y0 + 23, 10, 10, fill=stop_text, radius=2, name="stop-sq")
        doc.text(f, sx + 26, y0 + 20, "STOP", 11, stop_text, style="Medium", family=MONO)

    if show_settings:
        gx = 366
        doc.rect(f, gx, y0 + 12, 32, 32, fill=t["high"], radius=10, stroke=t["hairline"], stroke_w=1)
        # Clean 8-tooth gear icon vector centered at (gx+16, y0+28)
        cx, cy = gx + 16, y0 + 28
        teeth = []
        for k in range(8):
            ang = math.radians(k * 45)
            x1, y1 = cx + 6.0 * math.cos(ang), cy + 6.0 * math.sin(ang)
            x2, y2 = cx + 8.6 * math.cos(ang), cy + 8.6 * math.sin(ang)
            teeth.append(f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}")
        doc.vector(f, " ".join(teeth), stroke=t["text_muted"], stroke_w=2.0, name="gear-teeth")
        doc.ellipse(f, cx - 5.5, cy - 5.5, 11, 11, fill="none", stroke=t["text_muted"], stroke_w=1.8)
        doc.ellipse(f, cx - 2, cy - 2, 4, 4, fill=t["text_muted"])


def draw_bottom_nav(doc: Doc, f: int, t: dict, active_index: int) -> None:
    y0 = 915 - 74
    doc.rect(f, 0, y0, 412, 74, fill=t["chrome"], name="bottom-nav")
    doc.rect(f, 0, y0, 412, 1, fill=t["hairline"], name="nav-divider")

    tabs = [
        ("Home", "eye"),
        ("Drive", "steer"),
        ("Assistant", "wave"),
        ("Health", "pulse"),
    ]
    col_w = 412 / 4
    for i, (label, icon) in enumerate(tabs):
        cx = i * col_w + col_w / 2
        is_sel = i == active_index
        ic_color = t["primary"] if is_sel else t["text_muted"]
        if is_sel:
            doc.rect(f, cx - 30, y0 + 10, 60, 30, fill=t["primary_dim"], radius=15, name=f"nav-pill-{label}")
        iy = y0 + 25
        if icon == "eye":
            # Squircle eye echoing Shatrox brand
            doc.rect(f, cx - 9, iy - 8, 18, 16, fill="none", radius=5, stroke=ic_color, stroke_w=2)
            doc.rect(f, cx - 4, iy - 1.5, 8, 3, fill=ic_color, radius=1.5)
        elif icon == "steer":
            # Directional steering / gamepad cross
            doc.ellipse(f, cx - 9, iy - 9, 18, 18, fill="none", stroke=ic_color, stroke_w=1.8)
            doc.vector(f, f"M {cx} {iy-5} L {cx} {iy+5} M {cx-5} {iy} L {cx+5} {iy}", stroke=ic_color, stroke_w=2)
        elif icon == "wave":
            # Voice waveform bars
            for dx, h in ((-7, 6), (-2.5, 13), (2.5, 10), (7, 5)):
                doc.rect(f, cx + dx - 1, iy - h / 2, 2.2, h, fill=ic_color, radius=1.1)
        elif icon == "pulse":
            # Heartbeat ECG pulse line
            doc.vector(
                f,
                f"M {cx-10} {iy} L {cx-5} {iy} L {cx-2} {iy-7} L {cx+2} {iy+7} L {cx+5} {iy} L {cx+10} {iy}",
                stroke=ic_color, stroke_w=2,
            )
        doc.text(
            f, i * col_w, y0 + 44, label, 11,
            t["text"] if is_sel else t["text_muted"],
            w=col_w, align="center",
            style="SemiBold" if is_sel else "Regular",
        )
    # Home gesture pill
    doc.rect(f, 150, 904, 112, 4, fill=t["text_dim"], radius=2, opacity=0.5)


def draw_camera_scene(doc: Doc, f: int, x: float, y: float, w: float, h: float, radius: float = 14) -> None:
    """Crisp vector room view representing Shatrox's Camera Module 3 feed."""
    # Warm sunlit studio room backdrop
    doc.rect(f, x, y, w, h, fill="#2A2620", radius=radius, name="cam-frame")
    # Back wall
    doc.rect(f, x + 2, y + 2, w - 4, h * 0.66, fill="#D5CCB8", radius=max(0, radius - 2))
    # Desk surface
    desk_y = y + h * 0.64
    doc.rect(f, x + 2, desk_y, w - 4, h - (desk_y - y) - 2, fill="#5A4634", radius=0)
    doc.rect(f, x + 2, desk_y, w - 4, 4, fill="#735A43")
    # Window on left
    wx, wy, ww, wh = x + w * 0.08, y + h * 0.10, w * 0.28, h * 0.40
    doc.rect(f, wx, wy, ww, wh, fill="#A5C9DF", radius=4, stroke="#4A433B", stroke_w=3)
    doc.rect(f, wx + ww / 2 - 1.5, wy, 3, wh, fill="#4A433B")
    doc.rect(f, wx, wy + wh / 2 - 1.5, ww, 3, fill="#4A433B")
    # Framed Shatrox eye print on wall
    px, py, ps = x + w * 0.46, y + h * 0.14, min(w, h) * 0.25
    doc.rect(f, px, py, ps, ps, fill="#F4EFE6", radius=3, stroke="#5C4A20", stroke_w=2.5)
    doc.rect(f, px + ps * 0.25, py + ps * 0.27, ps * 0.50, ps * 0.46, fill="#F5B82E", radius=ps * 0.14)
    doc.rect(f, px + ps * 0.39, py + ps * 0.46, ps * 0.22, ps * 0.08, fill="#0E0D0A", radius=3)
    # Laptop silhouette on left desk
    doc.rect(f, x + w * 0.06, desk_y - h * 0.16, w * 0.26, h * 0.16, fill="#2B2E34", radius=4)
    doc.rect(f, x + w * 0.04, desk_y - 3, w * 0.30, 5, fill="#40454E", radius=2)
    # Ceramic mug in middle
    mx, my = x + w * 0.52, desk_y - h * 0.12
    doc.rect(f, mx, my, w * 0.09, h * 0.13, fill="#F4EFE6", radius=4)
    doc.rect(f, mx + 2, my + 5, w * 0.09 - 4, 4, fill="#F5B82E")
    # Potted plant on right
    plx, ply = x + w * 0.77, desk_y - h * 0.14
    doc.rect(f, plx, ply, w * 0.12, h * 0.15, fill="#B5653B", radius=5)
    doc.ellipse(f, plx - 8, ply - h * 0.16, w * 0.10, h * 0.16, fill="#588A56")
    doc.ellipse(f, plx + w * 0.05, ply - h * 0.20, w * 0.11, h * 0.18, fill="#6AA167")
    doc.ellipse(f, plx + 2, ply - h * 0.12, w * 0.09, h * 0.14, fill="#4A7A48")
    # Outer crisp viewport border
    doc.rect(f, x, y, w, h, fill="none", radius=radius, stroke="#3A352C", stroke_w=1.5)


def draw_mini_robot_face(doc: Doc, f: int, x: float, y: float, w: float, h: float) -> None:
    """Miniature live Tactile Amber Shatrox face echoing qml/shatrox-display.qml."""
    doc.rect(f, x, y, w, h, fill="#080706", radius=16, stroke="#332C1F", stroke_w=1.5, name="mini-face")
    # Soft amber ambient glow inside screen
    glow = doc.ellipse(f, x + w * 0.15, y + h * 0.12, w * 0.7, h * 0.65, fill="#F5B82E", opacity=0.14)
    doc.blur(glow, 18)
    # Left & Right squircle eyes (28% corner radius, horizontal capsule glint)
    ew, eh = w * 0.25, h * 0.34
    er = ew * 0.28
    ey = y + h * 0.24
    lx = x + w * 0.19
    rx = x + w * 0.56
    for ex in (lx, rx):
        doc.rect(f, ex, ey, ew, eh, fill="#F5B82E", radius=er)
        doc.rect(f, ex + ew * 0.27, ey + eh * 0.20, ew * 0.46, eh * 0.16, fill="#FFE08A", radius=4)
    # Friendly tactile smile arc
    sx1, sx2 = x + w * 0.38, x + w * 0.62
    sy = y + h * 0.72
    doc.vector(f, f"M {sx1} {sy} Q {x + w * 0.50} {sy + 12} {sx2} {sy}", stroke="#F5B82E", stroke_w=3)
    # Tiny HUD thermal green dot top-right inside bezel
    doc.ellipse(f, x + w - 14, y + 10, 5, 5, fill="#4CC38A")


def arc_path(cx: float, cy: float, r: float, deg_start: float, deg_end: float) -> str:
    a1, a2 = math.radians(deg_start), math.radians(deg_end)
    x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
    x2, y2 = cx + r * math.cos(a2), cy + r * math.sin(a2)
    large = 1 if abs(deg_end - deg_start) > 180 else 0
    return f"M {x1:.1f} {y1:.1f} A {r:.1f} {r:.1f} 0 {large} 1 {x2:.1f} {y2:.1f}"


# ---------------------------------------------------------------------------
# Screen Builders
# ---------------------------------------------------------------------------
def build_home(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    f = doc.frame(name, ox, oy, 412, 915, fill=t["bg"])
    draw_status_bar(doc, f, t)
    draw_top_bar(doc, f, t, "Shatrox", "LIVE · SSE · 14 ms", online=True)

    # 1. Hero Live Face + Status Card (y=98..234)
    cy = 98
    doc.rect(f, 16, cy, 380, 134, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    draw_mini_robot_face(doc, f, 28, cy + 14, 132, 106)
    # Right side status stack
    rx = 174
    doc.rect(f, rx, cy + 16, 134, 24, fill=t["primary_dim"], radius=12, stroke=t["primary_stroke"], stroke_w=1)
    doc.ellipse(f, rx + 9, cy + 25, 6, 6, fill=t["primary"])
    doc.text(f, rx + 20, cy + 21, "WAKE LISTENING", 10, t["primary"] if t is DARK else t["text"], style="Medium", family=MONO)
    doc.text(f, rx, cy + 50, "Ready for voice", 16, t["text"], style="Bold")
    doc.text(f, rx, cy + 72, "Motion: Stopped  ·  Clear", 12, t["text_muted"])
    # Compact live pill strip
    doc.rect(f, rx, cy + 96, 86, 24, fill=t["high"], radius=8)
    doc.text(f, rx + 8, cy + 102, "46.2 C", 11, t["green"], style="Medium", family=MONO)
    doc.rect(f, rx + 94, cy + 96, 104, 24, fill=t["high"], radius=8)
    doc.text(f, rx + 102, cy + 102, "VOL 65%", 11, t["text"], style="Medium", family=MONO)

    # 2. Dual-Arc Front Sonar Card (y=244..382)
    sy = 244
    doc.rect(f, 16, sy, 380, 136, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 30, sy + 14, "FRONT SONAR", 10, t["text_muted"], style="Medium", family=MONO)
    doc.rect(f, 294, sy + 10, 88, 22, fill=t["green_dim"], radius=11)
    doc.text(f, 294, sy + 15, "ALL CLEAR", 10, t["green"], w=88, align="center", style="Medium", family=MONO)

    # Dual radar arcs centered at (206, sy+116)
    rcx, rcy = 206, sy + 118
    # Faint outer range guide + dashed 20cm safety arc
    doc.vector(f, arc_path(rcx, rcy, 68, -155, -98), stroke=t["hairline"], stroke_w=2)
    doc.vector(f, arc_path(rcx, rcy, 68, -82, -25), stroke=t["hairline"], stroke_w=2)
    doc.vector(f, arc_path(rcx, rcy, 52, -155, -98), stroke=t["green"], stroke_w=4.5)
    doc.vector(f, arc_path(rcx, rcy, 60, -82, -25), stroke=t["green"], stroke_w=4.5)
    doc.vector(f, arc_path(rcx, rcy, 30, -150, -30), stroke=t["orange"], stroke_w=1.5, opacity=0.55)
    # Mini rover chassis top-down icon at center bottom
    doc.rect(f, rcx - 14, rcy - 12, 28, 20, fill=t["high"], radius=6, stroke=t["primary"], stroke_w=1.5)
    doc.rect(f, rcx - 8, rcy - 9, 16, 4, fill=t["primary"], radius=2)

    # Left & Right tabular distance readouts
    doc.text(f, 30, sy + 52, "LEFT", 10, t["text_muted"], style="Medium", family=MONO)
    doc.text(f, 30, sy + 68, "82.4 cm", 20, t["text"], style="Medium", family=MONO)
    doc.text(f, 30, sy + 98, "Avoid: Back & turn", 11, t["text_muted"])

    doc.text(f, 282, sy + 52, "RIGHT", 10, t["text_muted"], w=100, align="right", style="Medium", family=MONO)
    doc.text(f, 266, sy + 68, "124.6 cm", 20, t["text"], w=116, align="right", style="Medium", family=MONO)
    doc.text(f, 272, sy + 98, "Explore: Off", 11, t["text_muted"], w=110, align="right")

    # 3. Quick Actions Rail (y=392..466)
    qy = 392
    actions = [
        ("Capture", t["primary"], t["primary_dim"]),
        ("Explore", t["text"], t["card"]),
        ("Come here", t["text"], t["card"]),
        ("Listen", t["text"], t["card"]),
    ]
    bw = 89
    for i, (label, fg, bg) in enumerate(actions):
        bx = 16 + i * (bw + 8)
        doc.rect(
            f, bx, qy, bw, 68, fill=bg, radius=14,
            stroke=t["primary_stroke"] if i == 0 else t["hairline"], stroke_w=1,
        )
        cx, cy_i = bx + bw / 2, qy + 25
        if i == 0:
            doc.rect(f, cx - 10, cy_i - 7, 20, 14, fill="none", radius=4, stroke=fg, stroke_w=1.8)
            doc.ellipse(f, cx - 3.5, cy_i - 3.5, 7, 7, fill="none", stroke=fg, stroke_w=1.8)
        elif i == 1:
            doc.ellipse(f, cx - 9, cy_i - 9, 18, 18, fill="none", stroke=fg, stroke_w=1.8)
            doc.vector(f, f"M {cx-3} {cy_i+3} L {cx+4} {cy_i-4} L {cx+1} {cy_i+3} Z", fill=fg)
        elif i == 2:
            doc.vector(f, f"M {cx} {cy_i-7} L {cx} {cy_i+7} M {cx-5} {cy_i+2} L {cx} {cy_i+7} L {cx+5} {cy_i+2}", stroke=fg, stroke_w=2)
        else:
            doc.rect(f, cx - 4, cy_i - 8, 8, 12, fill="none", radius=4, stroke=fg, stroke_w=1.8)
            doc.vector(f, f"M {cx-7} {cy_i+1} A 7 7 0 0 0 {cx+7} {cy_i+1} M {cx} {cy_i+8} L {cx} {cy_i+11}", stroke=fg, stroke_w=1.8)
        doc.text(f, bx, qy + 45, label, 11, fg if i == 0 else t["text"], w=bw, align="center", style="SemiBold")

    # 4. Latest Camera Snapshot Card (y=472..698)
    py = 472
    doc.rect(f, 16, py, 380, 224, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    draw_camera_scene(doc, f, 26, py + 10, 360, 174, radius=12)
    # Floating top-left badge on snapshot
    doc.rect(f, 34, py + 18, 108, 22, fill="#0E0D0AE0", radius=11, stroke="#3A352C", stroke_w=1)
    doc.text(f, 34, py + 23, "SNAPSHOT · 2m", 9.5, "#F4EFE6", w=108, align="center", style="Medium", family=MONO)
    # Bottom bar inside card
    doc.text(f, 30, py + 195, "Latest view  ·  28.4 KB", 12, t["text_muted"])
    doc.rect(f, 250, py + 189, 134, 28, fill=t["primary"], radius=14)
    doc.text(f, 250, py + 196, "Capture & Describe", 11, t["on_primary"], w=134, align="center", style="Bold")

    # 5. Last Exchange Card (y=708..826)
    ey = 708
    doc.rect(f, 16, ey, 380, 116, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 30, ey + 13, "LAST EXCHANGE", 10, t["text_muted"], style="Medium", family=MONO)
    doc.text(f, 300, ey + 13, "Assistant ▸", 10, t["primary"], w=82, align="right", style="Medium", family=MONO)
    doc.text(f, 30, ey + 36, "You:  what time is it?", 13, t["text_muted"])
    doc.text(f, 30, ey + 60, "The current time is 4:20 PM.", 15, t["text"], style="SemiBold")
    doc.text(f, 30, ey + 88, "2 turns in memory  ·  Tap to reply", 11, t["text_dim"])

    draw_bottom_nav(doc, f, t, active_index=0)


def build_drive_portrait(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    """Zero-scroll FPV Drive Cockpit: camera + sonar HUD + D-pad all on one screen."""
    f = doc.frame(name, ox, oy, 412, 915, fill=t["bg"])
    draw_status_bar(doc, f, t)
    draw_top_bar(doc, f, t, "Drive Cockpit", "LIVE · 8 FPS · MED", online=True, active_stop=False)

    # 1. Pinned Top FPV Camera Viewport with floating HUDs (y=96..360)
    vy = 96
    draw_camera_scene(doc, f, 16, vy, 380, 264, radius=18)

    # Floating top-left LIVE stream pill
    doc.rect(f, 28, vy + 12, 114, 28, fill="#0E0D0AD9", radius=14, stroke="#3A352C", stroke_w=1)
    doc.ellipse(f, 39, vy + 22, 8, 8, fill=t["green"])
    doc.text(f, 52, vy + 19, "LIVE · MED ▾", 11, "#F4EFE6", style="Medium", family=MONO)

    # Floating top-right Capture + Landscape FPV buttons
    doc.rect(f, 310, vy + 12, 34, 34, fill="#0E0D0AD9", radius=17, stroke="#3A352C", stroke_w=1)
    doc.ellipse(f, 321, vy + 23, 12, 12, fill="none", stroke="#F4EFE6", stroke_w=1.8)
    doc.rect(f, 352, vy + 12, 34, 34, fill="#0E0D0AD9", radius=17, stroke="#3A352C", stroke_w=1)
    doc.vector(f, f"M 362 {vy+25} L 362 {vy+20} L 367 {vy+20} M 376 {vy+33} L 376 {vy+38} L 371 {vy+38}", stroke="#F4EFE6", stroke_w=1.8)

    # Bottom HUD overlays inside camera: Left/Right Ultrasonic proximity badges!
    doc.rect(f, 28, vy + 216, 108, 36, fill="#0E0D0AD9", radius=12, stroke="#4CC38A", stroke_w=1.2)
    doc.text(f, 38, vy + 221, "SONAR L", 9, "#9C9486", style="Medium", family=MONO)
    doc.text(f, 38, vy + 233, "82.4 cm", 13, "#4CC38A", style="Medium", family=MONO)

    doc.rect(f, 276, vy + 216, 108, 36, fill="#331A0DE6", radius=12, stroke="#FF7A2F", stroke_w=1.5)
    doc.text(f, 286, vy + 221, "SONAR R", 9, "#FFE08A", style="Medium", family=MONO)
    doc.text(f, 286, vy + 233, "18.2 cm !", 13, "#FF7A2F", style="Medium", family=MONO)

    # Center subtle drive status pill at bottom of video
    doc.rect(f, 152, vy + 222, 108, 26, fill="#0E0D0AD9", radius=13, stroke="#F5B82E", stroke_w=1)
    doc.text(f, 152, vy + 229, "FWD · 80%", 11, "#F5B82E", w=108, align="center", style="Medium", family=MONO)

    # 2. Compact Speed + Mode + Tune Strip (y=372..418)
    my = 372
    # Speed segmented pill (60 / 80 / 100)
    doc.rect(f, 16, my, 174, 42, fill=t["card"], radius=14, stroke=t["hairline"], stroke_w=1)
    for i, sp in enumerate(("60%", "80%", "100%")):
        sx = 20 + i * 56
        sel = i == 1
        if sel:
            doc.rect(f, sx, my + 4, 54, 34, fill=t["primary"], radius=10)
        doc.text(
            f, sx, my + 14, sp, 11, t["on_primary"] if sel else t["text_muted"],
            w=54, align="center", style="Medium", family=MONO,
        )
    # Mode segmented pill (Hold / Step)
    doc.rect(f, 198, my, 134, 42, fill=t["card"], radius=14, stroke=t["hairline"], stroke_w=1)
    doc.rect(f, 202, my + 4, 64, 34, fill=t["primary_dim"], radius=10, stroke=t["primary_stroke"], stroke_w=1)
    doc.text(f, 202, my + 14, "Hold", 12, t["primary"] if t is DARK else t["text"], w=64, align="center", style="SemiBold")
    doc.text(f, 268, my + 14, "Step", 12, t["text_muted"], w=60, align="center", style="Regular")
    # Tune sheet icon button
    doc.rect(f, 340, my, 56, 42, fill=t["card"], radius=14, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 340, my + 14, "Tune", 11, t["text"], w=56, align="center", style="SemiBold")

    # 3. Ergonomic Tactile D-Pad Steering Deck (y=432..752) - ZERO SCROLL!
    dy = 432
    doc.rect(f, 16, dy, 380, 320, fill=t["card"], radius=22, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 30, dy + 14, "HOLD TO DRIVE  ·  RELEASE TO STOP", 10, t["text_muted"], style="Medium", family=MONO)
    # D-Pad / Stick mode chip top-right of deck
    doc.rect(f, 286, dy + 10, 96, 24, fill=t["high"], radius=12, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 286, dy + 16, "D-PAD | STICK", 9, t["text_muted"], w=96, align="center", style="Medium", family=MONO)

    # Tactile directional pad centered at (206, dy + 174)
    pcx, pcy = 206, dy + 174
    doc.ellipse(f, pcx - 122, pcy - 122, 244, 244, fill=t["chrome"], stroke=t["hairline"], stroke_w=1.5)

    # UP button (shown actively pressed in Tactile Amber!)
    doc.rect(f, pcx - 42, pcy - 112, 84, 68, fill=t["primary"], radius=18, stroke=t["amber_bright"], stroke_w=1.5)
    doc.vector(f, f"M {pcx-12} {pcy-72} L {pcx} {pcy-86} L {pcx+12} {pcy-72}", stroke=t["on_primary"], stroke_w=3.2)

    # DOWN button
    doc.rect(f, pcx - 42, pcy + 44, 84, 68, fill=t["high"], radius=18, stroke=t["hairline"], stroke_w=1.2)
    doc.vector(f, f"M {pcx-12} {pcy+72} L {pcx} {pcy+86} L {pcx+12} {pcy+72}", stroke=t["text"], stroke_w=3)

    # LEFT button
    doc.rect(f, pcx - 112, pcy - 36, 68, 72, fill=t["high"], radius=18, stroke=t["hairline"], stroke_w=1.2)
    doc.vector(f, f"M {pcx-72} {pcy-12} L {pcx-86} {pcy} L {pcx-72} {pcy+12}", stroke=t["text"], stroke_w=3)

    # RIGHT button
    doc.rect(f, pcx + 44, pcy - 36, 68, 72, fill=t["high"], radius=18, stroke=t["hairline"], stroke_w=1.2)
    doc.vector(f, f"M {pcx+72} {pcy-12} L {pcx+86} {pcy} L {pcx+72} {pcy+12}", stroke=t["text"], stroke_w=3)

    # Center Signal-Orange STOP puck
    doc.ellipse(f, pcx - 36, pcy - 36, 72, 72, fill=t["orange"], stroke="#FFAA78", stroke_w=2)
    doc.text(f, pcx - 36, pcy - 8, "STOP", 13, t["on_orange"], w=72, align="center", style="Medium", family=MONO)

    # 4. Bottom Quick-Action Dock (y=764..826)
    qy = 764
    dock = [
        ("Explore", "Off", False),
        ("Mic PTT", "Hold", True),
        ("Volume", "65%", False),
    ]
    dw = 121
    for i, (title_d, val_d, hi) in enumerate(dock):
        dx = 16 + i * (dw + 8.5)
        doc.rect(
            f, dx, qy, dw, 56, fill=t["primary_dim"] if hi else t["card"], radius=14,
            stroke=t["primary_stroke"] if hi else t["hairline"], stroke_w=1,
        )
        doc.text(f, dx + 12, qy + 11, title_d, 13, t["text"], style="SemiBold")
        doc.text(f, dx + 12, qy + 31, val_d, 11, t["primary"] if hi else t["text_muted"], style="Medium", family=MONO)

    draw_bottom_nav(doc, f, t, active_index=1)


def build_drive_landscape(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    """Full-bleed Landscape FPV Controller (915x412 dp)."""
    f = doc.frame(name, ox, oy, 915, 412, fill="#000000")
    draw_camera_scene(doc, f, 0, 0, 915, 412, radius=0)
    # Smooth horizontal edge gradient scrims so thumb controls read crisply with no hard seam
    doc.rect(
        f, 0, 0, 270, 412, fill=None, name="scrim-left",
        fills=[{"type": "linearGradient", "stops": ["#0E0D0AD9", "#0E0D0A80", "#0E0D0A00"], "from": [0.0, 0.5], "to": [1.0, 0.5]}],
    )
    doc.rect(
        f, 645, 0, 270, 412, fill=None, name="scrim-right",
        fills=[{"type": "linearGradient", "stops": ["#0E0D0A00", "#0E0D0A80", "#0E0D0AD9"], "from": [0.0, 0.5], "to": [1.0, 0.5]}],
    )

    # Top floating HUD strip
    doc.rect(f, 18, 16, 84, 34, fill="#0E0D0AD9", radius=17, stroke="#3A352C", stroke_w=1)
    doc.text(f, 18, 25, "◂ Exit", 12, "#F4EFE6", w=84, align="center", style="SemiBold")

    doc.rect(f, 112, 16, 122, 34, fill="#0E0D0AD9", radius=17, stroke="#3A352C", stroke_w=1)
    doc.ellipse(f, 124, 29, 8, 8, fill="#4CC38A")
    doc.text(f, 138, 26, "LIVE · HIGH", 11, "#F4EFE6", style="Medium", family=MONO)

    # Center dual sonar telemetry HUD
    doc.rect(f, 316, 14, 284, 38, fill="#0E0D0AE0", radius=19, stroke="#3A352C", stroke_w=1)
    doc.text(f, 332, 26, "L 82 cm", 12, "#4CC38A", style="Medium", family=MONO)
    doc.text(f, 414, 26, "CLEAR · 80%", 11, "#F5B82E", w=92, align="center", style="Medium", family=MONO)
    doc.text(f, 514, 26, "R 125 cm", 12, "#4CC38A", w=74, align="right", style="Medium", family=MONO)

    doc.rect(f, 770, 16, 126, 34, fill="#0E0D0AD9", radius=17, stroke="#3A352C", stroke_w=1)
    doc.text(f, 770, 26, "HOLD · 46.2 C", 11, "#F4EFE6", w=126, align="center", style="Medium", family=MONO)

    # Left Thumb Zone: Virtual Analog Joystick
    jcx, jcy = 128, 254
    doc.ellipse(f, jcx - 96, jcy - 96, 192, 192, fill="#0E0D0AB8", stroke="#5C4A20", stroke_w=2)
    doc.ellipse(f, jcx - 56, jcy - 56, 112, 112, fill="none", stroke="#3A352C", stroke_w=1.2)
    # Subtle axis ticks
    doc.vector(f, f"M {jcx} {jcy-82} L {jcx} {jcy-70} M {jcx} {jcy+70} L {jcx} {jcy+82} M {jcx-82} {jcy} L {jcx-70} {jcy} M {jcx+70} {jcy} L {jcx+82} {jcy}", stroke="#9C9486", stroke_w=2)
    # Deflected glowing amber thumb puck
    px, py = jcx + 16, jcy - 28
    pglow = doc.ellipse(f, px - 38, py - 38, 76, 76, fill="#F5B82E", opacity=0.28)
    doc.blur(pglow, 16)
    doc.ellipse(f, px - 32, py - 32, 64, 64, fill="#F5B82E", stroke="#FFE08A", stroke_w=2.5)
    doc.ellipse(f, px - 10, py - 10, 20, 20, fill="#0E0D0A", opacity=0.25)
    doc.text(f, 34, 366, "ANALOG STICK  ·  AUTO-STOP", 10, "#C7BFAF", w=190, align="center", style="Medium", family=MONO)

    # Right Thumb Zone: E-STOP + Action Cluster
    ecx, ecy = 804, 272
    doc.ellipse(f, ecx - 52, ecy - 52, 104, 104, fill="#FF7A2F", stroke="#FFBA8C", stroke_w=2.5)
    doc.rect(f, ecx - 12, ecy - 22, 24, 14, fill="#0E0D0A", radius=3)
    doc.text(f, ecx - 44, ecy + 2, "E-STOP", 14, "#0E0D0A", w=88, align="center", style="Medium", family=MONO)

    # Secondary circular HUD actions beside E-Stop
    for bx, by, lbl in ((706, 208, "CAM"), (706, 290, "MIC"), (804, 134, "EXPL")):
        doc.ellipse(f, bx - 30, by - 30, 60, 60, fill="#171511E0", stroke="#3A352C", stroke_w=1.5)
        doc.text(f, bx - 30, by - 7, lbl, 11, "#F4EFE6", w=60, align="center", style="Medium", family=MONO)


def build_assistant(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    f = doc.frame(name, ox, oy, 412, 915, fill=t["bg"])
    draw_status_bar(doc, f, t)
    draw_top_bar(doc, f, t, "Assistant", "WAKE LISTENING · LLAMA.CPP", online=True)

    # Compact status + reset strip (y=96..134)
    doc.rect(f, 16, 96, 380, 38, fill=t["card"], radius=12, stroke=t["hairline"], stroke_w=1)
    doc.ellipse(f, 28, 111, 8, 8, fill=t["primary"])
    doc.text(f, 44, 108, "Local Qwen3.5-0.8B  ·  4 turns", 12, t["text_muted"])
    doc.text(f, 320, 108, "Reset", 12, t["primary"], w=64, align="right", style="SemiBold")

    # Chat thread (y=148..690)
    # User bubble 1
    doc.rect(f, 184, 152, 212, 44, fill=t["primary_dim"], radius=16, stroke=t["primary_stroke"], stroke_w=1)
    doc.text(f, 198, 164, "Check your vitals", 14, t["text"], style="SemiBold")

    # Robot bubble 1 (Pulse direct)
    doc.rect(f, 16, 208, 326, 94, fill=t["card"], radius=16, stroke=t["hairline"], stroke_w=1)
    doc.rect(f, 28, 218, 96, 18, fill=t["green_dim"], radius=9)
    doc.text(f, 28, 221, "PULSE · 12 ms", 9, t["green"], w=96, align="center", style="Medium", family=MONO)
    doc.text(
        f, 28, 244,
        "CPU is 46 degrees, 2.1 GB memory free, and all eight robot services are active.",
        13.5, t["text"], w=300, lh="135%",
    )

    # User bubble 2
    doc.rect(f, 210, 316, 186, 44, fill=t["primary_dim"], radius=16, stroke=t["primary_stroke"], stroke_w=1)
    doc.text(f, 224, 328, "What do you see?", 14, t["text"], style="SemiBold")

    # Robot bubble 2 (Vision with inline snapshot!)
    doc.rect(f, 16, 372, 334, 218, fill=t["card"], radius=16, stroke=t["hairline"], stroke_w=1)
    doc.rect(f, 28, 382, 102, 18, fill=t["primary_dim"], radius=9)
    doc.text(f, 28, 385, "VISION · 5.4 s", 9, t["primary"], w=102, align="center", style="Medium", family=MONO)
    draw_camera_scene(doc, f, 28, 408, 310, 114, radius=10)
    doc.text(
        f, 28, 532,
        "I see a bright desk next to a window with a ceramic mug and a small potted plant.",
        13.5, t["text"], w=310, lh="135%",
    )

    # User bubble 3 (in-progress feel)
    doc.rect(f, 148, 604, 248, 44, fill=t["primary_dim"], radius=16, stroke=t["primary_stroke"], stroke_w=1)
    doc.text(f, 162, 616, "Search latest Pi 5 news", 14, t["text"], style="SemiBold")

    # Quick Command Chips Row (y=708..744)
    chips = ["Time", "Vitals", "Weather", "Come here", "Find phone"]
    cx = 16
    for ch in chips:
        cw = len(ch) * 8 + 22
        if cx + cw > 398:
            break
        doc.rect(f, cx, 712, cw, 32, fill=t["high"], radius=16, stroke=t["hairline"], stroke_w=1)
        doc.text(f, cx, 720, ch, 12, t["text"], w=cw, align="center", style="Medium")
        cx += cw + 8

    # Pinned Composer Bar (y=758..824)
    doc.rect(f, 16, 760, 274, 52, fill=t["card"], radius=26, stroke=t["hairline"], stroke_w=1.2)
    doc.text(f, 34, 777, "Ask Shatrox or run a command...", 13, t["text_dim"])
    # Send button
    doc.ellipse(f, 298, 764, 44, 44, fill=t["primary"])
    doc.vector(f, "M 314 786 L 327 786 M 321 780 L 327 786 L 321 792", stroke=t["on_primary"], stroke_w=2.4)
    # Dedicated Robot Mic PTT button
    doc.ellipse(f, 350, 764, 46, 46, fill=t["high"], stroke=t["primary"], stroke_w=1.6)
    doc.rect(f, 369, 777, 8, 13, fill="none", radius=4, stroke=t["primary"], stroke_w=1.8)
    doc.vector(f, "M 366 787 A 7 7 0 0 0 380 787 M 373 794 L 373 798", stroke=t["primary"], stroke_w=1.8)

    draw_bottom_nav(doc, f, t, active_index=2)


def build_health(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    f = doc.frame(name, ox, oy, 412, 915, fill=t["bg"])
    draw_status_bar(doc, f, t)
    draw_top_bar(doc, f, t, "Health", "PULSE DIAGNOSTICS · 12 ms", online=True)

    # 1. Overall Status Banner Card (y=98..180)
    doc.rect(f, 16, 98, 380, 82, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.ellipse(f, 30, 121, 10, 10, fill=t["green"])
    doc.text(f, 48, 115, "All Systems Nominal", 16, t["text"], style="Bold")
    doc.text(f, 48, 141, "0 warnings  ·  6 checks OK", 11.5, t["text_muted"])
    doc.rect(f, 272, 121, 110, 36, fill=t["primary"], radius=18)
    doc.text(f, 272, 132, "Full Check", 12, t["on_primary"], w=110, align="center", style="Bold")

    # 2. 2x2 Visual Telemetry Metric Tiles (y=192..446)
    tiles = [
        ("CPU THERMAL", "46.2 C", "2400 MHz · 0x0", 0.46, t["green"]),
        ("MEMORY", "2.1 GB", "free of 4.0 GB · 0 swap", 0.48, t["primary"]),
        ("STORAGE", "453 GB", "free · 3.2% used", 0.08, t["green"]),
        ("POWER & UP", "4.98 V", "Pi 5V · Up 12h 33m", 0.92, t["green"]),
    ]
    tw, th = 185, 118
    for idx, (lbl, big, sub, frac, col) in enumerate(tiles):
        col_i, row_i = idx % 2, idx // 2
        tx = 16 + col_i * (tw + 10)
        ty = 192 + row_i * (th + 10)
        doc.rect(f, tx, ty, tw, th, fill=t["card"], radius=16, stroke=t["hairline"], stroke_w=1)
        doc.text(f, tx + 14, ty + 14, lbl, 10, t["text_muted"], style="Medium", family=MONO)
        doc.text(f, tx + 14, ty + 34, big, 23, t["text"], style="Medium", family=MONO)
        # Visual progress bar
        doc.rect(f, tx + 14, ty + 72, tw - 28, 6, fill=t["high"], radius=3)
        doc.rect(f, tx + 14, ty + 72, max(12, (tw - 28) * frac), 6, fill=col, radius=3)
        doc.text(f, tx + 14, ty + 88, sub, 11, t["text_muted"])

    # 3. 8-Service Matrix Card (y=450..654)
    sy = 450
    doc.rect(f, 16, sy, 380, 202, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 30, sy + 14, "ROBOT SERVICES", 10, t["text_muted"], style="Medium", family=MONO)
    doc.text(f, 286, sy + 14, "8 / 8 ACTIVE", 10, t["green"], w=96, align="right", style="Medium", family=MONO)
    services = [
        "llama-server", "ai-chatbot",
        "motor-control", "display",
        "buttons", "touch-mon",
        "volume-mon", "shatrox-api",
    ]
    sw = 171
    for i, svc in enumerate(services):
        c, r = i % 2, i // 2
        sx = 28 + c * (sw + 10)
        ry = sy + 42 + r * 38
        doc.rect(f, sx, ry, sw, 30, fill=t["high"], radius=10, stroke=t["hairline"], stroke_w=1)
        doc.ellipse(f, sx + 10, ry + 11, 8, 8, fill=t["green"])
        doc.text(f, sx + 24, ry + 8, svc, 11.5, t["text"], style="Medium", family=MONO)

    # 4. Expandable Hardware & Network Accordion Rows (y=664..826)
    accordions = [
        ("Network & IP", "wlan0  ·  Online 18 ms  ·  192.0.2.10/24"),
        ("Hardware & Sensors", "IMX708 Cam  ·  USB Audio  ·  2x Sonar OK"),
        ("System Info", "Raspberry Pi 5  ·  Debian 13  ·  aarch64"),
    ]
    for i, (atitle, asub) in enumerate(accordions):
        ay = 664 + i * 54
        doc.rect(f, 16, ay, 380, 46, fill=t["card"], radius=14, stroke=t["hairline"], stroke_w=1)
        doc.text(f, 30, ay + 8, atitle, 13, t["text"], style="SemiBold")
        doc.text(f, 30, ay + 26, asub, 11, t["text_muted"])
        doc.text(f, 366, ay + 14, "▾", 14, t["text_muted"])

    draw_bottom_nav(doc, f, t, active_index=3)


def build_settings(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    f = doc.frame(name, ox, oy, 412, 915, fill=t["bg"])
    draw_status_bar(doc, f, t)
    draw_top_bar(doc, f, t, "Settings", show_back=True, show_stop=False, show_settings=False)

    # 1. Robot Connection & 64-bit Fingerprint Card (y=98..348)
    cy = 98
    doc.rect(f, 16, cy, 380, 246, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.image(f, APP_ICON, 30, cy + 16, 44, 44, radius=11)
    doc.text(f, 86, cy + 18, "Shatrox", 17, t["text"], style="Bold")
    doc.text(f, 86, cy + 40, "192.0.2.10:8081  ·  TLS Pinned", 11.5, t["text_muted"], family=MONO)
    doc.rect(f, 314, cy + 20, 68, 24, fill=t["green_dim"], radius=12)
    doc.text(f, 314, cy + 26, "ONLINE", 10, t["green"], w=68, align="center", style="Medium", family=MONO)

    # Clean 64-bit fingerprint box (2 lines matching robot QML screen!)
    doc.rect(f, 30, cy + 74, 352, 66, fill=t["high"], radius=12, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 42, cy + 82, "64-BIT SAFETY FINGERPRINT", 9.5, t["text_muted"], style="Medium", family=MONO)
    doc.text(f, 42, cy + 100, "6F16-FD8E-9A4B-C201", 16, t["primary"], style="Medium", family=MONO)
    doc.text(f, 330, cy + 102, "Copy", 11, t["text_muted"], style="SemiBold")

    # Buttons row
    doc.rect(f, 30, cy + 154, 170, 40, fill=t["primary"], radius=20)
    doc.text(f, 30, cy + 166, "Test connection", 13, t["on_primary"], w=170, align="center", style="Bold")
    doc.rect(f, 212, cy + 154, 170, 40, fill="none", radius=20, stroke=t["hairline"], stroke_w=1.2)
    doc.text(f, 212, cy + 166, "Unpair phone", 13, t["text"], w=170, align="center", style="SemiBold")
    doc.text(f, 30, cy + 210, "Protocol & server details ▸", 12, t["text_muted"])
    doc.text(f, 250, cy + 210, "Forget locally", 12, t["orange"], w=132, align="right", style="SemiBold")

    # 2. Preferences Card (y=358..672)
    py = 358
    doc.rect(f, 16, py, 380, 310, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 30, py + 14, "APPEARANCE & CONTROLS", 10, t["text_muted"], style="Medium", family=MONO)

    # Theme segmented control
    doc.text(f, 30, py + 40, "Theme", 13, t["text"], style="SemiBold")
    doc.rect(f, 30, py + 62, 352, 38, fill=t["high"], radius=12, stroke=t["hairline"], stroke_w=1)
    for i, opt in enumerate(("System", "Light", "Dark")):
        ox_s = 34 + i * 115
        if i == 2:
            doc.rect(f, ox_s, py + 66, 113, 30, fill=t["primary"], radius=9)
        doc.text(f, ox_s, py + 74, opt, 12, t["on_primary"] if i == 2 else t["text_muted"], w=113, align="center", style="SemiBold")

    # Stream quality segmented
    doc.text(f, 30, py + 114, "Default live camera quality", 13, t["text"], style="SemiBold")
    doc.rect(f, 30, py + 136, 352, 38, fill=t["high"], radius=12, stroke=t["hairline"], stroke_w=1)
    for i, opt in enumerate(("Low", "Medium", "High")):
        ox_s = 34 + i * 115
        if i == 1:
            doc.rect(f, ox_s, py + 140, 113, 30, fill=t["primary"], radius=9)
        doc.text(f, ox_s, py + 148, opt, 12, t["on_primary"] if i == 1 else t["text_muted"], w=113, align="center", style="SemiBold")

    # Toggle rows
    for idx, (tlbl, tsub, on) in enumerate((
        ("Start live view in Drive", "Auto-connect MJPEG stream", True),
        ("Tactile haptic feedback", "Distinct pulses for drive & E-Stop", True),
    )):
        ty = py + 190 + idx * 54
        doc.text(f, 30, ty, tlbl, 13.5, t["text"], style="SemiBold")
        doc.text(f, 30, ty + 20, tsub, 11, t["text_muted"])
        doc.rect(f, 332, ty + 6, 48, 28, fill=t["primary"] if on else t["high"], radius=14)
        doc.ellipse(f, 356 if on else 336, ty + 10, 20, 20, fill=t["on_primary"])

    # 3. Robot Power Danger Zone Card (y=682..834)
    dy = 682
    doc.rect(f, 16, dy, 380, 148, fill=t["orange_dim"], radius=18, stroke=t["orange_stroke"], stroke_w=1.2)
    doc.text(f, 30, dy + 14, "ROBOT POWER  ·  HOLD TO CONFIRM", 10, t["orange"], style="Medium", family=MONO)
    doc.text(
        f, 30, dy + 36,
        "Stops motors, cancels active work, and speaks a 3-second warning before powering off.",
        12, t["text_muted"], w=350, lh="135%",
    )
    doc.rect(f, 30, dy + 88, 170, 42, fill="none", radius=21, stroke=t["orange"], stroke_w=1.4)
    doc.text(f, 30, dy + 101, "Reboot robot", 13, t["orange"], w=170, align="center", style="Bold")
    doc.rect(f, 212, dy + 88, 170, 42, fill=t["orange"], radius=21)
    doc.text(f, 212, dy + 101, "Shut down", 13, t["on_orange"], w=170, align="center", style="Bold")

    # Compact footer
    doc.text(f, 16, 854, "Shatrox Companion v1.0.0  ·  Local-first HTTPS + TLS Pinning", 10.5, t["text_dim"], w=380, align="center", family=MONO)
    doc.rect(f, 150, 904, 112, 4, fill=t["text_dim"], radius=2, opacity=0.5)


def build_pairing(doc: Doc, name: str, ox: float, oy: float, t: dict) -> None:
    """Redesigned 3-step Pairing Verification screen with 64-bit fingerprint & 6-box OTP."""
    f = doc.frame(name, ox, oy, 412, 915, fill=t["bg"])
    draw_status_bar(doc, f, t)

    # 3-step progress bar (y=48..84)
    steps = [("1 Discover", True), ("2 Verify", True), ("3 Paired", False)]
    for i, (st, active) in enumerate(steps):
        sx = 20 + i * 128
        col = t["primary"] if i == 1 else (t["green"] if i == 0 else t["text_dim"])
        doc.rect(f, sx, 52, 116, 4, fill=col if active else t["hairline"], radius=2)
        doc.text(f, sx, 62, st, 10.5, col, style="Medium", family=MONO)

    doc.text(f, 20, 96, "Verify & Pair Robot", 24, t["text"], style="Bold")
    doc.text(f, 20, 128, "Match the safety code on Shatrox's display, then scan the QR code.", 13, t["text_muted"], w=372, lh="135%")

    # Robot Identity & 64-bit Fingerprint Card (y=176..356)
    fy = 176
    doc.rect(f, 16, fy, 380, 180, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    doc.image(f, APP_ICON, 30, fy + 16, 36, 36, radius=9)
    doc.text(f, 76, fy + 16, "Shatrox", 16, t["text"], style="Bold")
    doc.text(f, 76, fy + 36, "192.0.2.10:8081", 11, t["text_muted"], family=MONO)
    # Countdown badge top-right
    doc.rect(f, 302, fy + 18, 80, 26, fill=t["primary_dim"], radius=13)
    doc.text(f, 302, fy + 25, "01:42", 12, t["primary"], w=80, align="center", style="Medium", family=MONO)

    # Centered 2-line 64-bit code box matching the Pi's QML overlay!
    doc.rect(f, 30, fy + 66, 352, 82, fill=t["bezel"], radius=14, stroke=t["primary_stroke"], stroke_w=1.2)
    doc.text(f, 30, fy + 74, "SAFETY FINGERPRINT", 9.5, t["text_muted"], w=352, align="center", style="Medium", family=MONO)
    doc.text(f, 30, fy + 92, "6F16-FD8E", 19, t["primary"], w=352, align="center", style="Medium", family=MONO)
    doc.text(f, 30, fy + 118, "9A4B-C201", 19, t["primary"], w=352, align="center", style="Medium", family=MONO)
    # Linear countdown bar
    doc.rect(f, 30, fy + 158, 352, 5, fill=t["high"], radius=2.5)
    doc.rect(f, 30, fy + 158, 290, 5, fill=t["primary"], radius=2.5)

    # Primary Hero CTA: Scan QR Code (y=372..474)
    qy = 372
    doc.rect(f, 16, qy, 380, 96, fill=t["primary"], radius=20)
    # Crisp QR icon box
    doc.rect(f, 32, qy + 22, 52, 52, fill="#0E0D0A1F", radius=12)
    doc.rect(f, 41, qy + 31, 13, 13, fill="none", radius=2, stroke=t["on_primary"], stroke_w=2.4)
    doc.rect(f, 62, qy + 31, 13, 13, fill="none", radius=2, stroke=t["on_primary"], stroke_w=2.4)
    doc.rect(f, 41, qy + 52, 13, 13, fill="none", radius=2, stroke=t["on_primary"], stroke_w=2.4)
    doc.rect(f, 63, qy + 53, 11, 11, fill=t["on_primary"], radius=2)
    doc.text(f, 98, qy + 24, "Scan QR Code", 18, t["on_primary"], style="Bold")
    doc.text(f, 98, qy + 50, "Recommended  ·  Auto-pins certificate", 12, t["on_primary"], opacity=0.85)

    # Divider: OR ENTER 6-DIGIT CODE (y=490)
    doc.rect(f, 20, 498, 108, 1, fill=t["hairline"])
    doc.text(f, 132, 491, "OR ENTER 6-DIGIT CODE", 10, t["text_muted"], w=148, align="center", style="Medium", family=MONO)
    doc.rect(f, 284, 498, 108, 1, fill=t["hairline"])

    # Manual 6-box OTP card (y=520..792)
    oy_c = 520
    doc.rect(f, 16, oy_c, 380, 264, fill=t["card"], radius=18, stroke=t["hairline"], stroke_w=1)
    digits = ["4", "8", "2", "9", "", ""]
    box_w = 48
    start_x = 34
    for i, d in enumerate(digits):
        bx = start_x + i * (box_w + 11)
        is_cur = i == 4
        doc.rect(
            f, bx, oy_c + 24, box_w, 58, fill=t["high"], radius=12,
            stroke=t["primary"] if (d or is_cur) else t["hairline"],
            stroke_w=1.8 if is_cur else 1.2,
        )
        if d:
            doc.text(f, bx, oy_c + 38, d, 24, t["text"], w=box_w, align="center", style="Medium", family=MONO)
        elif is_cur:
            doc.rect(f, bx + box_w / 2 - 1, oy_c + 40, 2, 24, fill=t["primary"], radius=1)

    # Checkbox row
    doc.rect(f, 34, oy_c + 106, 22, 22, fill=t["primary"], radius=6)
    doc.vector(f, f"M 39 {oy_c+117} L 43 {oy_c+121} L 51 {oy_c+112}", stroke=t["on_primary"], stroke_w=2.4)
    doc.text(f, 66, oy_c + 104, "I confirmed the 64-bit fingerprint matches the robot display.", 12.5, t["text"], w=310, lh="130%")

    # Submit button
    doc.rect(f, 34, oy_c + 162, 344, 48, fill=t["high"], radius=24, stroke=t["hairline"], stroke_w=1)
    doc.text(f, 34, oy_c + 178, "Pair with 6-digit code", 14, t["text_muted"], w=344, align="center", style="SemiBold")
    doc.text(f, 34, oy_c + 224, "Enter all 6 digits shown on the robot screen", 11, t["text_dim"], w=344, align="center")

    # Cancel button bottom
    doc.text(f, 16, 822, "Cancel pairing", 14, t["text_muted"], w=380, align="center", style="SemiBold")
    doc.rect(f, 150, 904, 112, 4, fill=t["text_dim"], radius=2, opacity=0.5)


def make_contact_sheet(exports: list[tuple[str, Path]], out_path: Path) -> None:
    """Arrange exported screen previews onto one crisp dark review sheet."""
    # Portrait screens: 7 screens (row 1: 4 screens, row 2: 3 portrait + 1 landscape below)
    portraits = [(lbl, p) for lbl, p in exports if "landscape" not in p.name]
    landscapes = [(lbl, p) for lbl, p in exports if "landscape" in p.name]

    thumb_w, thumb_h = 360, 800
    pad = 36
    label_h = 44
    cols = 4
    rows = 2

    land_w = cols * thumb_w + (cols - 1) * pad
    land_h = round(land_w * (412 / 915))
    land_w_clamped = min(land_w, 1200)
    land_h = round(land_w_clamped * (412 / 915))

    sheet_w = pad * 2 + cols * thumb_w + (cols - 1) * pad
    sheet_h = 110 + rows * (thumb_h + label_h + pad) + (land_h + label_h + pad) + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 13, 10))
    draw = ImageDraw.Draw(sheet)
    try:
        title_font = ImageFont.truetype(str(FONT_SRC / "Sora-Bold.ttf"), 36)
        sub_font = ImageFont.truetype(str(FONT_SRC / "IBMPlexMono-Medium.ttf"), 18)
        cap_font = ImageFont.truetype(str(FONT_SRC / "IBMPlexMono-Medium.ttf"), 16)
    except Exception:
        title_font = sub_font = cap_font = ImageFont.load_default()

    draw.text((pad, 24), "SHATROX ANDROID v2  -  TACTILE INSTRUMENT UI/UX", fill=(244, 239, 230), font=title_font)
    draw.text((pad, 68), "412x915 dp design system  |  4 tabs + TopBar Settings  |  Zero-scroll FPV Drive  |  Dark + WCAG AA Light", fill=(245, 184, 46), font=sub_font)

    y_base = 116
    for idx, (lbl, path) in enumerate(portraits):
        r, c = idx // cols, idx % cols
        x = pad + c * (thumb_w + pad)
        y = y_base + r * (thumb_h + label_h + pad)
        img = Image.open(path).convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        # Subtle frame border
        draw.rectangle([x - 2, y - 2, x + thumb_w + 1, y + thumb_h + 1], outline=(58, 53, 44), width=2)
        sheet.paste(img, (x, y))
        draw.text((x, y + thumb_h + 10), lbl, fill=(244, 239, 230), font=cap_font)

    if landscapes:
        lbl, path = landscapes[0]
        ly = y_base + rows * (thumb_h + label_h + pad)
        lx = (sheet_w - land_w_clamped) // 2
        img = Image.open(path).convert("RGB").resize((land_w_clamped, land_h), Image.Resampling.LANCZOS)
        draw.rectangle([lx - 2, ly - 2, lx + land_w_clamped + 1, ly + land_h + 1], outline=(58, 53, 44), width=2)
        sheet.paste(img, (lx, ly))
        draw.text((lx, ly + land_h + 10), lbl, fill=(244, 239, 230), font=cap_font)

    sheet.save(out_path, optimize=True)
    print(f"wrote {out_path.relative_to(ROOT)} {sheet.width}x{sheet.height}")


def build() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    doc = Doc()
    gap = 472
    # Row 1: Core dark screens
    build_home(doc, "01-home-dark", 0, 0, DARK)
    build_drive_portrait(doc, "02-drive-portrait-dark", gap * 1, 0, DARK)
    build_assistant(doc, "03-assistant-dark", gap * 2, 0, DARK)
    build_health(doc, "04-health-dark", gap * 3, 0, DARK)
    # Row 2: Light variants + Settings + Pairing
    y2 = 1000
    build_home(doc, "05-home-light", 0, y2, LIGHT)
    build_drive_portrait(doc, "06-drive-portrait-light", gap * 1, y2, LIGHT)
    build_settings(doc, "07-settings-dark", gap * 2, y2, DARK)
    build_pairing(doc, "08-pairing-dark", gap * 3, y2, DARK)
    # Row 3: Landscape FPV Cockpit
    build_drive_landscape(doc, "09-drive-landscape-dark", 0, 2020, DARK)

    doc.run(FIGCRAFT, SCRIPT)
    print(f"wrote {FIGCRAFT.relative_to(ROOT)} ({len(doc.steps)} steps)")

    res = subprocess.run(
        ["figcraft-cli", "export", str(FIGCRAFT), "-o", str(PREVIEW_DIR), "--format", "png", "--scale", "2"],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise SystemExit(f"figcraft export failed:\n{res.stderr[-2000:]}")

    ordered = [
        ("01  HOME (DARK)", PREVIEW_DIR / "01-home-dark.png"),
        ("02  DRIVE COCKPIT (DARK)", PREVIEW_DIR / "02-drive-portrait-dark.png"),
        ("03  ASSISTANT (DARK)", PREVIEW_DIR / "03-assistant-dark.png"),
        ("04  HEALTH / PULSE (DARK)", PREVIEW_DIR / "04-health-dark.png"),
        ("05  HOME (LIGHT WCAG AA)", PREVIEW_DIR / "05-home-light.png"),
        ("06  DRIVE COCKPIT (LIGHT)", PREVIEW_DIR / "06-drive-portrait-light.png"),
        ("07  SETTINGS (DARK)", PREVIEW_DIR / "07-settings-dark.png"),
        ("08  PAIRING VERIFY (DARK)", PREVIEW_DIR / "08-pairing-dark.png"),
        ("09  DRIVE LANDSCAPE FPV (DARK)", PREVIEW_DIR / "09-drive-landscape-dark.png"),
    ]
    for lbl, p in ordered:
        if not p.exists():
            raise SystemExit(f"Missing exported frame: {p}")
        im = Image.open(p)
        print(f"  exported {p.name}: {im.width}x{im.height}")

    make_contact_sheet(ordered, PREVIEW_DIR / "contact-sheet.png")


if __name__ == "__main__":
    build()
