#!/usr/bin/env python3
"""Build the Shatrox Android companion app campaign hero with ArtCraft FigCraft.

Source of truth: this script. It writes:
  - design/android-campaign/android-campaign.script.json
  - design/android-campaign/android-campaign.figcraft
  - images/android/shatrox-android-hero.png (1080x1920 portrait, RGB PNG)
  - images/android/shatrox-android-feature-graphic.png (1024x500 README hero, RGB PNG)

The design uses only bundled Shatrox brand assets, the clean demo-data
Monitor screenshot, and the brand palette/fonts. Rebuild with:

    python3 design/android-campaign/build_campaign.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
FINAL_PORTRAIT = ROOT / "images" / "android" / "shatrox-android-hero.png"
FINAL_FEATURE = ROOT / "images" / "android" / "shatrox-android-feature-graphic.png"
FIGCRAFT = OUT_DIR / "android-campaign.figcraft"
SCRIPT = OUT_DIR / "android-campaign.script.json"
SCREENSHOT = ROOT / "images" / "android" / "shatrox-android-monitor-dark.png"
LOGO_PNG = ROOT / "brand" / "logo" / "shatrox-logo-dark-1600.png"
FONT_SRC = ROOT / "brand" / "src" / "fonts"
FONT_DIR = Path.home() / ".local" / "share" / "fonts" / "shatrox-campaign"

# Shatrox Tactile Amber palette (brand/README.md)
WARM_INK = "#0E0D0A"
WARM_INK_TOP = "#12100C"
SURFACE_RAISED = "#1A1813"
SURFACE_HIGH = "#24211A"
OUTLINE_DIM = "#3A352C"
TACTILE_AMBER = "#F5B82E"
AMBER_BRIGHT = "#FFE08A"
SIGNAL_ORANGE = "#FF7A2F"
WARM_MIST = "#F4EFE6"
MUTED_SAND = "#9C9486"
SUBTLE_TEXT = "#C7BFAF"

FONT_FAMILY = "Sora"
MONO_FAMILY = "IBM Plex Mono"


def ensure_fonts() -> None:
    """Install normalized copies of the bundled brand fonts for fontconfig."""
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        return
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    specs = [
        ("Sora-Regular.ttf", "Sora", "Regular", "Sora-Regular", 400),
        ("Sora-SemiBold.ttf", "Sora", "SemiBold", "Sora-SemiBold", 600),
        ("Sora-Bold.ttf", "Sora", "Bold", "Sora-Bold", 700),
        ("Sora-ExtraBold.ttf", "Sora", "ExtraBold", "Sora-ExtraBold", 800),
        ("IBMPlexMono-Medium.ttf", "IBM Plex Mono", "Medium", "IBMPlexMono-Medium", 500),
    ]
    changed = False
    for filename, family, style, psname, weight in specs:
        src = FONT_SRC / filename
        dst = FONT_DIR / filename
        if not src.exists():
            raise SystemExit(f"Missing bundled font: {src}")
        font = TTFont(src)
        name = font["name"]
        full = family if style == "Regular" else f"{family} {style}"
        for rec in list(name.names):
            if rec.nameID in (1, 2, 3, 4, 6, 16, 17):
                name.removeNames(
                    nameID=rec.nameID,
                    platformID=rec.platformID,
                    platEncID=rec.platEncID,
                    langID=rec.langID,
                )
        for platform, enc, lang in ((3, 1, 0x409), (1, 0, 0)):
            name.setName(family, 1, platform, enc, lang)
            name.setName(style, 2, platform, enc, lang)
            name.setName(f"{family};{style}", 3, platform, enc, lang)
            name.setName(full, 4, platform, enc, lang)
            name.setName(psname, 6, platform, enc, lang)
            name.setName(family, 16, platform, enc, lang)
            name.setName(style, 17, platform, enc, lang)
        if "OS/2" in font:
            font["OS/2"].usWeightClass = weight
        font.save(dst)
        changed = True
    if changed:
        subprocess.run(["fc-cache", "-f", str(Path.home() / ".local" / "share" / "fonts")],
                       capture_output=True, text=True)


def font_path(filename: str) -> Path:
    candidate = FONT_DIR / filename
    if candidate.exists():
        return candidate
    installed = subprocess.run(
        ["fc-match", "-f", "%{file}", f"Sora:style={filename}"],
        capture_output=True, text=True,
    ).stdout.strip()
    if installed and Path(installed).exists():
        return Path(installed)
    return FONT_SRC / filename


class Doc:
    """Small reproducible FigCraft script builder with predicted ids."""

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

    def frame(self, name: str, x: int, y: int, w: int, h: int, fills: list[dict] | None = None,
              fill: str | None = None, **props) -> int:
        p = {"clip": True, **props}
        if fills is not None:
            p["fills"] = fills
        else:
            p["fill"] = fill or "none"
        return self._create("frame.create", {
            "x": x, "y": y, "width": w, "height": h, "name": name, "props": p,
        })

    def rect(self, parent: int, x: int, y: int, w: int, h: int, fill: str, radius: float = 0,
             name: str = "rect", **props) -> int:
        return self._create("shape.rectangle", {
            "x": x, "y": y, "width": w, "height": h, "parent": parent, "name": name,
            "props": {"cornerRadius": radius, "fill": fill, **props},
        })

    def ellipse(self, parent: int, x: int, y: int, w: int, h: int, fill: str = "none",
                name: str = "ellipse", **props) -> int:
        return self._create("node.create", {
            "type": "ellipse", "x": x, "y": y, "width": w, "height": h,
            "parent": parent, "name": name, "props": {"fill": fill, **props},
        })

    def text(self, parent: int, x: int, y: int, w: int | None, text: str, size: int, fill: str,
             style: str = "Regular", align: str = "left", lh: str = "130%",
             family: str = FONT_FAMILY, name: str | None = None, **props) -> int:
        p = {
            "fontFamily": family, "fontStyle": style, "fontSize": size, "fill": fill,
            "lineHeight": lh, "textAlign": align, **props,
        }
        params = {
            "text": text, "x": x, "y": y, "parent": parent, "props": p,
            "name": name or text.split("\n")[0][:40],
        }
        if w is not None:
            params["width"] = w
        return self._create("text.create", params)

    def image(self, parent: int, path: Path, x: int, y: int, w: int, h: int, radius: float = 0,
              name: str = "image", mode: str = "fill") -> int:
        resolved = path.resolve()
        try:
            rendered_path = resolved.relative_to(ROOT).as_posix()
        except ValueError:
            rendered_path = str(resolved)
        nid = self._create("image.place", {
            "path": rendered_path, "x": x, "y": y, "width": w, "height": h,
            "parent": parent, "name": name, "mode": mode,
        })
        if radius:
            self.set([nid], cornerRadius=radius)
        return nid

    def shadow(self, ids: list[int], color: str, offset: tuple[int, int], radius: int,
               spread: int = 0) -> None:
        self._step("effect.add", {
            "ids": list(ids), "type": "dropShadow",
            "effect": {"type": "dropShadow", "color": color, "offset": list(offset),
                       "radius": radius, "spread": spread},
        })

    def blur(self, ids: list[int], radius: int) -> None:
        self._step("effect.add", {
            "ids": list(ids), "type": "layerBlur",
            "effect": {"type": "layerBlur", "radius": radius},
        })

    def set(self, ids: list[int], **fields) -> None:
        self._step("node.set", {"ids": list(ids), **fields})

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
                f"figcraft run failed for {out_figcraft}:\n{res.stderr[-2000:]}\n{bad[:3]}"
            )
        by_step = {line["step"]: line for line in lines}
        for step, nid in self.expected:
            got = by_step.get(step, {}).get("result", {}).get("id")
            if got != nid:
                raise SystemExit(
                    f"id drift in {out_figcraft}: step {step} "
                    f"({self.steps[step]['command']}) expected {nid}, got {got}"
                )


def measure_text(text: str, font_file: Path, size: int) -> int:
    font = ImageFont.truetype(str(font_file), size)
    box = font.getbbox(text)
    return box[2] - box[0]


def logo_layout(visible_h: int, x: int, y: int) -> tuple[int, int, int, int]:
    logo = Image.open(LOGO_PNG)
    left, top, right, bottom = logo.getbbox()  # type: ignore[misc]
    scale = visible_h / (bottom - top)
    return (
        round(x - left * scale),
        round(y - top * scale),
        round(logo.width * scale),
        round(logo.height * scale),
    )


def build_portrait(doc: Doc) -> None:
    W, H = 1080, 1920
    frame = doc.frame(
        "shatrox-android-hero", 0, 0, W, H,
        fills=[{
            "type": "linearGradient",
            "stops": [WARM_INK_TOP, WARM_INK],
            "from": [0.5, 0.0],
            "to": [0.5, 1.0],
        }],
    )

    glow = doc.ellipse(frame, 30, 840, 1020, 1020, fill=TACTILE_AMBER, name="amber-glow", opacity=0.11)
    doc.blur([glow], 190)
    signal_glow = doc.ellipse(frame, 690, -140, 560, 560, fill=SIGNAL_ORANGE, name="signal-glow",
                              opacity=0.07)
    doc.blur([signal_glow], 170)
    highlight_glow = doc.ellipse(frame, -220, 1260, 560, 560, fill=AMBER_BRIGHT,
                                 name="highlight-glow", opacity=0.04)
    doc.blur([highlight_glow], 170)
    doc.ellipse(frame, -20, 734, 1120, 1120, name="sensor-halo",
                strokes=[TACTILE_AMBER], strokeWeight=2, opacity=0.16)

    lx, ly, lw, lh = logo_layout(88, 80, 76)
    doc.image(frame, LOGO_PNG, lx, ly, lw, lh, name="shatrox-logo", mode="fit")

    mono_font = font_path("IBMPlexMono-Medium.ttf")
    badge_text = "ANDROID COMPANION"
    badge_font = 20
    badge_text_w = measure_text(badge_text, mono_font, badge_font)
    badge_w = 18 + 10 + 10 + badge_text_w + 18
    badge_h = 50
    badge_x = 1000 - badge_w
    badge_y = 94
    doc.rect(frame, badge_x, badge_y, badge_w, badge_h, fill=SURFACE_RAISED, radius=badge_h / 2,
             name="companion-badge", strokes=[OUTLINE_DIM], strokeWeight=2)
    doc.ellipse(frame, badge_x + 18, badge_y + 20, 10, 10, fill=SIGNAL_ORANGE,
                name="badge-live-dot")
    doc.text(frame, badge_x + 38, badge_y + 12, None, badge_text, badge_font,
             SUBTLE_TEXT, style="Medium", family=MONO_FAMILY, lh="130%",
             letterSpacing="1px", name="companion-badge-label")

    doc.text(frame, 80, 196, 920, "Your robot,\nin your pocket.", 116, WARM_MIST,
             style="ExtraBold", lh="112%", name="headline")
    doc.text(frame, 82, 488, 920,
             "Monitor, drive, and diagnose your robot —\npaired securely on your local network.",
             38, SUBTLE_TEXT, style="Regular", lh="145%", name="subline")

    chips = [
        ("LIVE MJPEG", SIGNAL_ORANGE),
        ("DRIVE + STOP", TACTILE_AMBER),
        ("PULSE DIAGNOSTICS", AMBER_BRIGHT),
        ("LOCAL-FIRST", TACTILE_AMBER),
    ]
    chip_font = 21
    chip_pad = 16
    chip_dot = 10
    chip_dot_gap = 10
    chip_gap = 14
    chip_h = 52
    chip_y = 636
    chip_widths = [
        chip_pad * 2 + chip_dot + chip_dot_gap
        + measure_text(label, mono_font, chip_font) + len(label) - 1
        for label, _ in chips
    ]
    chip_x = 80
    for i, ((label, dot_color), chip_w) in enumerate(zip(chips, chip_widths)):
        doc.rect(frame, chip_x, chip_y, chip_w, chip_h, fill=SURFACE_RAISED, radius=chip_h / 2,
                 name=f"feature-pill-{i + 1}", strokes=[OUTLINE_DIM], strokeWeight=1.5)
        doc.ellipse(frame, chip_x + chip_pad, chip_y + (chip_h - chip_dot) // 2, chip_dot, chip_dot,
                    fill=dot_color, name=f"feature-pill-dot-{i + 1}")
        doc.text(frame, chip_x + chip_pad + chip_dot + chip_dot_gap, chip_y + 12, None, label,
                 chip_font, WARM_MIST, style="Medium", family=MONO_FAMILY, lh="130%",
                 letterSpacing="1px", name=f"feature-pill-label-{i + 1}")
        chip_x += chip_w + chip_gap

    phone_h = 1164
    phone_y = 724
    bezel = max(12, round(phone_h * 0.013))
    screen_h = phone_h - 2 * bezel
    screen = Image.open(SCREENSHOT)
    screen_w = round(screen_h * screen.width / screen.height)
    phone_w = screen_w + 2 * bezel
    phone_x = (W - phone_w) // 2
    phone = doc.rect(frame, phone_x, phone_y, phone_w, phone_h, fill="#07090B",
                     radius=round(phone_h * 0.062), name="phone-body",
                     strokes=[OUTLINE_DIM], strokeWeight=2)
    doc.shadow([phone], color="#000000B3", offset=(0, 38), radius=68)
    doc.image(frame, SCREENSHOT, phone_x + bezel, phone_y + bezel, screen_w, screen_h,
              radius=round(phone_h * 0.062) - bezel, name="monitor-screen", mode="fill")


def build_feature_graphic(doc: Doc) -> None:
    """1024x500 landscape campaign banner (README main hero)."""
    W, H = 1024, 500
    frame = doc.frame(
        "shatrox-android-feature-graphic", 1200, 0, W, H,
        fills=[{
            "type": "linearGradient",
            "stops": ["#100E0A", "#1B140A"],
            "from": [0.0, 0.5],
            "to": [1.0, 0.5],
        }],
    )

    glow = doc.ellipse(frame, -170, -80, 760, 760, fill=TACTILE_AMBER, name="amber-glow", opacity=0.12)
    doc.blur([glow], 170)
    signal_glow = doc.ellipse(frame, 820, -220, 520, 520, fill=SIGNAL_ORANGE, name="signal-glow",
                              opacity=0.05)
    doc.blur([signal_glow], 160)

    # Phone peeking from the bottom-left, cropped by the frame (like the reference feature graphic).
    phone_h = 760
    phone_y = 58
    phone_x = 58
    bezel = max(12, round(phone_h * 0.013))
    screen_h = phone_h - 2 * bezel
    screen = Image.open(SCREENSHOT)
    screen_w = round(screen_h * screen.width / screen.height)
    phone_w = screen_w + 2 * bezel
    phone = doc.rect(frame, phone_x, phone_y, phone_w, phone_h, fill="#07090B",
                     radius=round(phone_h * 0.062), name="phone-body",
                     strokes=[OUTLINE_DIM], strokeWeight=2)
    doc.shadow([phone], color="#000000B3", offset=(0, 26), radius=48)
    doc.image(frame, SCREENSHOT, phone_x + bezel, phone_y + bezel, screen_w, screen_h,
              radius=round(phone_h * 0.062) - bezel, name="monitor-screen", mode="fill")

    # Right-side brand lockup and copy block.
    mono_font = font_path("IBMPlexMono-Medium.ttf")
    lx, ly, lw, lh = logo_layout(68, 476, 48)
    doc.image(frame, LOGO_PNG, lx, ly, lw, lh, name="shatrox-logo", mode="fit")

    badge_text = "COMPANION APP"
    badge_font = 17
    badge_text_w = measure_text(badge_text, mono_font, badge_font)
    badge_x = 968 - (8 + 8 + badge_text_w)
    doc.ellipse(frame, badge_x, 74, 8, 8, fill=SIGNAL_ORANGE, name="badge-live-dot")
    doc.text(frame, badge_x + 16, 66, None, badge_text, badge_font, SUBTLE_TEXT,
             style="Medium", family=MONO_FAMILY, lh="130%", letterSpacing="1px",
             name="companion-badge-label")

    doc.text(frame, 476, 148, 492, "Your robot,\nin your pocket.", 60, WARM_MIST,
             style="ExtraBold", lh="108%", name="headline")
    doc.text(frame, 478, 302, 490,
             "Monitor, drive, and diagnose your robot.\nPaired securely on your local network.",
             24, SUBTLE_TEXT, style="Regular", lh="145%", name="subline")

    feature_line = "LIVE MJPEG  ·  DRIVE + STOP  ·  PULSE DIAGNOSTICS"
    doc.text(frame, 478, 408, None, feature_line, 17, TACTILE_AMBER, style="Medium",
             family=MONO_FAMILY, lh="130%", name="feature-line")


def export_frame(export_dir: Path, frame_name: str, final_path: Path) -> None:
    exported = export_dir / f"{frame_name}.png"
    if not exported.exists():
        raise SystemExit(f"figcraft export did not write {exported}")
    with Image.open(exported) as img:
        rgb = img.convert("RGB")
        rgb.save(final_path, optimize=True)
        print(f"wrote {final_path.relative_to(ROOT)} {rgb.size[0]}x{rgb.size[1]} "
              f"({final_path.stat().st_size} bytes)")


def build() -> None:
    ensure_fonts()
    doc = Doc()
    build_portrait(doc)
    build_feature_graphic(doc)
    doc.run(FIGCRAFT, SCRIPT)

    export_dir = Path(tempfile.mkdtemp(prefix="shatrox-campaign-"))
    try:
        res = subprocess.run(
            ["figcraft-cli", "export", str(FIGCRAFT), "-o", str(export_dir), "--format", "png"],
            capture_output=True, text=True,
        )
        if res.returncode != 0:
            raise SystemExit(f"figcraft export failed:\n{res.stderr[-1500:]}")
        export_frame(export_dir, "shatrox-android-hero", FINAL_PORTRAIT)
        export_frame(export_dir, "shatrox-android-feature-graphic", FINAL_FEATURE)
    finally:
        shutil.rmtree(export_dir, ignore_errors=True)


if __name__ == "__main__":
    build()
