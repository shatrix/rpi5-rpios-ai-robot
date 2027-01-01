# Head V2.3 (Draft) - Lean Calisto 3200 Mecha Head (Flat Pi + Camera-Above)

> **Status: FIELD-FIT BASE PRINTED (Head V2.3; Flat-Pi, Front Camera Plate, External Button Pod, Open Floor, Inverted Display; CGAL-Verified & Interference-Checked)**
>
> Source file: [`robot-head-v2.scad`](../scad/robot-head-v2.scad)
> Current production head remains [`robot-head-mecha.scad`](../scad/robot-head-mecha.scad).
> Existing torso [`robot-body-mecha.scad`](../scad/robot-body-mecha.scad) requires **zero changes**.

## 1. Motivation & Evolution (V1 -> V2.2 -> V2.3 Flat-Pi)

Head V2.3 is a caliper-grounded, print-efficiency redesign of the robot head for the installed **Poly / Plantronics Calisto 3200** USB conference speakerphone (`047f:014c`, `P3200`), addressing both the physical fit bugs and the filament bloat of earlier drafts:

1. **Deep, tapeable Calisto 3200 roof seat (3 mm silver-band inset, no separate cup):**
   - Measured Calisto 3200 lower profile: `98.4 mm` red rubber base bottom flaring to `106.0 mm` over `4.5 mm` height (start of the silver perforated band), then `106.0 -> 108.0 mm` over the first `3.0 mm` of the silver band; upper body `108.6 x 31.1 mm`, USB-A cable exits tangentially in a mid-body groove.
   - V2.3 integrates a **deeper tapered socket** directly into `PRINT_LID` (no `PRINT_CUP`, no flat horizontal shelf): total seat depth `7.5 mm` = full `4.5 mm` red base + `3.0 mm` of the silver band, with `0.4 mm` radial clearance (`99.2 -> 106.8 -> 108.8 mm` socket diameters) around the full `7.5 mm` side wall for **double-sided tape**. Below the seat, a conical stop rim (`98.4 mm`) narrows at ~44 deg to the `81.4 mm` center opening for heat/Wi-Fi. All socket/outer-wall slopes are <=45 deg from vertical so the lid prints upside-down with zero supports.
   - Routes the `15.0 x 7.3 mm` molded USB-A plug through the unchanged chamfered `18.5 x 10.5 mm` roof shoulder drop-port at `(x = +53.5, y = -41.5)` outside the `113.2 mm` socket rim and above the flat Pi USB-A/Ethernet bay.
2. **Camera Module 3 above the 3.5" display with a front-mounted service plate:**
   - `cam_z = 78.0 mm` (`+60.5 mm` vs the old chin camera), vertical `0 deg` framing, `7.4 mm` forward of the Calisto rim with a clear `>125 deg` field of view. Head V2.3 mounts the Camera Module 3 rotated **180 deg relative to Head V1**, so default software rotation is **0 deg** (`[camera] rotation_180 = false`; set `true` only for legacy Head V1 mounting).
   - Uses a **front-mounted `PRINT_CAM_PLATE`** (`104 x 27.8 x 2.0 mm` exterior plate, `2x M2.5` front screws into internal bosses) covering a **90 x 28 mm** forehead opening. Its rear camera housing (`27.6 x 27.6 mm`) passes through the opening with clearance; the camera pocket is open at the rear and **open along its bottom side** for the CSI connector/ribbon to exit downward.
   - Camera Module 3 pocket: same `25.8 mm` square PCB pocket and `6.2 mm` front-stop depth, **`11.4 x 11.4 mm` square optical opening** (0.2 mm/side clearance for the measured `11 x 11 mm` square lens/VCM housing), **shifted `-2.47 mm` in Z (down, away from the top wall)** for the camera orientation in the head and **no PCB mounting holes** (the pocket retains the PCB).
   - Fixes the old dovetail pod blockage: with the lid off and the camera plate pulled straight forward, the `85.5 mm` display PCB slides up/out along its **8.5-degree tilted rail axis** through the unobstructed **90 mm** opening (`2.25 mm` clearance per side). Camera stays above display. The 3.5" display module is installed **rotated 180 deg** in the same side rails (26-pin ribbon/header edge at top) so its connector/cables clear the front GPIO/HAT area and the PCB seats fully in the rail rest; the QML UI compensates with root `displayRotation: 180` while the `piscreen` overlay stays `rotate=0`.
3. **Flat horizontal Pi 5 + NVMe + Active Cooler + GPIO/HAT stack with rear-mounted screwless drop-in corner cradle:**
   - The Pi lies **flat** (NVMe below, Pi board middle, Active Cooler/fan above) at `z = 10..40 mm`: measured case footprint **`88.2 x 57.6 mm`**, modeled at `x = 0`, `y = -32.8 mm` (`x = -44.1..+44.1`, `y = -61.6..-4.0 mm`). The rear cradle wall sits at `y = -64.5 mm`, fused `0.1 mm` into the rear inner shell wall (`-64.4 mm`) - no wasted bay behind the Pi. Calipered total stack height is `60.1 mm` (`z = 10..70.1 mm`), well below `split_z = 92 mm`.
   - **Screwless drop-in corner cradle:** four L-walls with **`0.4 mm` clearance per side** hug the corners of the `88.2 x 57.6 mm` case (`z = 10..26 mm`; open top, drop-in from above, lift straight up to service; no screws). Pocket inner faces: `x = +/-44.5`, `y = -62.0..-3.6` (`89.0 x 58.4 mm`); wall outer faces: `x = +/-48.5`, `y = -64.5..+0.4` (thicker `4.0 mm` walls outward; rear wall `2.5 mm` fused into shell; inside dimensions unchanged). Rear corners include solid `14 x 14 mm` shelf blocks (`z = 0..10 mm`) carrying the case bottom; front corner walls are carried by printable sloped support wedges rising from the thickened side floor shelves, and two `14 x 7.4 mm` front support pedestals (`x = +/-36.5, y = -14.3 mm`, top `z = 10 mm`) support the case bottom behind the neck slot.
   - **Rear wall (`-Y`):** USB-C power, micro-HDMI 0 and micro-HDMI 1 plug straight out through **one continuous `46 x 20 mm` wide-open bay** (`x = -40.5..+5.5`, **`z = 14..34 mm`**, no separators), raised upward to match the real port plane above the old bay top. No upward cable bends and no old top drop-in slot.
   - **`+X` side bay:** 4x USB-A + Gigabit Ethernet face the open side bay directly below the Calisto roof drop-port. **`-X` side:** PCIe NVMe FFC, microSD and Wi-Fi remain accessible through the open `-X` bay/cheek.
   - **Front (`+Y`):** the 40-pin GPIO header faces up along the Pi front edge. The `62 x 38 x 30.1 mm` 90-degree GPIO expander + Motor HAT + blue breakout envelope sits forward (`x = -39..+23`, `y = -12.0..+26.0`, `z = 40..70.1 mm`), overlapping only the rear `8 mm` strip of the Pi front edge (clear of the fan/CPU); it is supported by the Pi/GPIO stack itself with no separate floor post. The display ribbon drops back to the GPIO/expander in the open center.
   - All four neck M3 bolts at `x = +/-65, y = +/-40 mm` remain unobstructed with the Pi installed.
4. **Single large open floor with thick, fully connected rails (hidden on top of the body lid):**
   - The full `1.6 mm` floor plate is replaced by a wider `10 mm` perimeter flange, `15 mm` front rail strip, and **one continuous wide-open central floor area** - no full-span dividing ribs or detached cutout islands.
   - All floor rails/ribs are **thicker and wider**: `8 mm` rib/tab width, `2.8 mm` rib height along the load paths, and solid side floor shelves tying the Pi corner pads, front pedestals and support wedges directly into the side ring. Every floor rail, rib, pad and tab is connected into the single base body (verified 1 connected watertight body; the open floor cutout itself is also 1 connected region).
   - The 4 neck bolt pads (`r = 9 mm`) stay connected by short tabs to the front strip/rear ring.
   - Floor cutout removes **`16.50 cm3`** (`126.59 -> 110.09 cm3`) while the remaining ribs/side shelves are substantially thicker than the previous draft.
5. **External screw-on `8 Push Buttons V1.1` cheek pod (`PRINT_BTN_POD`):**
   - Replaces the unusable internal top-slide pocket: the PCB now loads into a separate external bezel/tray from the outside, so the off-center button array, right-angle header and Dupont plugs no longer hit the shell wall above the window.
   - `48 x 40 x 4.0 mm` (bbox `40 x 48 x 4 mm` print footprint): `2.4 mm` front bezel with the `28.6 x 16.4 mm` switch window at `+2.4 mm` Z offset, rear locating tray (`34.3 x 31.8 x 1.6 mm` pocket) around the `33.8 x 31.4 mm` PCB, and **open bottom** below the window for the right-angle header + Dupont connectors/wires.
   - Mounts with **2x M3 through-bolts** (local `y = +/-20.5 mm`) through the pod and cheek into nuts inside; a `24 x 10 mm` cheek wire slot below the pod (`local z = -26 mm`) routes the Dupont leads into the head. Corrected cheek tilt frame (`4.09 deg`) so the pod sits flush on the tapered cheek.
6. **Major filament & print-time reduction (`-52.1%` vs V2.2, `-33.1%` vs V1, `-12.6%` vs prior V2.3 draft):**
   - Lean `1.6 mm` walls (4 perimeters on a `0.4 mm` nozzle), `108 mm` total height, wide 45-degree chamfered cooling slots, single open floor with reinforced thicker rails, zero separate `PRINT_CUP`/`PRINT_PI_TRAY`, and **zero supports** on all printable parts.

---

## 2. Measured Material & Volume Comparison (CGAL Verified)

All solid volumes measured directly from OpenSCAD CGAL STL exports (`Simple: yes`, each part a single watertight body in trimesh/manifold3d validation):

| Build / Part | Solid Volume | Est. Solid Mass (PLA 1.24 g/cm3) | Bounding Box (mm) | Bed Orientation | Supports |
|---|---:|---:|---|---|---|
| **Head V1 (`cad/stl/rpi_robot_head_{base,lid}.stl`)** | `263.07 cm3` | `326.2 g` | `190 x 125 x 125` (2 parts) | Upright + Inverted | None |
| **Head V2.2 draft (4 parts, deprecated)** | `367.20 cm3` | `455.3 g` | `199 x 142 x 118` (4 parts) | 4 parts | None |
| **Head V2.3 `PRINT_BASE`** | **`110.09 cm3`** | `136.5 g` | `176.0 x 133.7 x 92.0` | Upright on `Z = 0` | **None** |
| **Head V2.3 `PRINT_LID`** | **`54.70 cm3`** | `67.8 g` | `168.0 x 127.2 x 19.2` | Auto-flipped on `Z = 0` | **None** |
| **Head V2.3 `PRINT_CAM_PLATE`** | **`8.49 cm3`** | `10.5 g` | `104.0 x 27.8 x 10.9` | Flat face-down on `Z = 0` | **None** |
| **Head V2.3 `PRINT_BTN_POD`** | **`2.74 cm3`** | `3.4 g` | `40.0 x 48.0 x 4.0` | Flat face-down on `Z = 0` | **None** |
| **Head V2.3 TOTAL (4 parts)** | **`176.01 cm3`** | **`218.3 g`** | **`176.0 x 133.7 x 108.0`** | **-52.1% vs V2.2 / -33.1% vs V1 / -12.6% vs prior V2.3** | **None** |
| Fit Coupon: `TEST_CALISTO` | `11.96 cm3` | `14.8 g` | `113.2 x 113.2 x 16.0` | Inverted socket on `Z = 0` | None |
| Fit Coupon: `TEST_CAM` | `3.70 cm3` | `4.6 g` | `105.0 x 44.0 x 7.6` | Flat front-wall down on `Z = 0` | None |

*(Note: sliced print weight with typical 3-4 perimeters and 15-20% infill is lower than solid PLA mass above. The two coupons total ~`19.4 g`; add `PRINT_CAM_PLATE` (`10.5 g`) + `PRINT_BTN_POD` (`3.4 g`) for direct fit testing, ~`33.3 g` total.)*

### Assembly Clearance Audit (Independent Boolean Checks)

Reliable Boolean intersections were run with `manifold3d` against the final CGAL meshes (not just visual renders):

| Check | Resolution / Geometry | After Fix |
|---|---|---:|
| `PRINT_BASE` & `PRINT_LID` | Front shear-lip relief widened to `108 mm`; base/lid seam at `split_z = 92` | **0.000 mm3** |
| `PRINT_BASE` & `PRINT_CAM_PLATE` | `0.1 mm` plate-to-forehead assembly gap; `0.2/0.3 mm` housing clearance in `90 x 28 mm` opening | **0.000 mm3** |
| `PRINT_LID` & `PRINT_CAM_PLATE` | Plate top `z = 91.8 mm`; `0.2 mm` gap below lid at `z = 92`; lid brow outside | **0.000 mm3** |
| `PRINT_BASE` & seated 3.5" display envelope | Display retained on lower `8.5 deg` side rails (`z = 6.1..62.1 mm`) | **0.000 mm3** |
| `PRINT_LID` / `PRINT_CAM_PLATE` & display | Independent checks with seated display | **0.000 mm3** |
| `PRINT_BASE` & swept display extraction path | Swept `0..80 mm` along the **8.5-degree rail axis** (camera plate + lid removed) | **0.000 mm3** |
| `PRINT_BASE` & flat Pi 5 + NVMe + Armor + case envelope | `88.2 x 57.6 x 30 mm` at `x=+/-44.1, y=-61.6..-4.0, z=10..40` inside `0.4 mm` clearance rear-mounted corner pockets (rear wall `0.4 mm` from shell inner wall) | **0.000 mm3** |
| `PRINT_BASE` & `100 x 20 mm` neck slot floor opening | Exact stadium slot cut through floor slab (`z = 0..1.9` test prism empty); front corner support wedges start above the floor | **empty / 0.000 mm3** |
| `PRINT_BASE` & GPIO expander / Motor HAT / breakout envelope | `62 x 38 x 30.1 mm` moved rear with Pi (`y=-12.0..+26.0`); no separate floor support post | **0.000 mm3** |
| `PRINT_BASE` / `PRINT_LID` / `PRINT_CAM_PLATE` & camera PCB | Pocket clearance, 11.4 mm square optical opening, open bottom CSI exit, no PCB mounting holes | **0.000 mm3** |
| `PRINT_CAM_PLATE` & `PRINT_BASE` camera bosses | 45-degree printable gussets under bosses, `0.5 mm` clear of `90 mm` opening | **0.000 mm3** |
| `PRINT_BASE` / `PRINT_LID` / `PRINT_CAM_PLATE` & Calisto 3200 envelope | Integrated lid deep tape seat, roof port, and housing clearances | **0.000 mm3** |
| `PRINT_BASE` & `PRINT_BTN_POD` | External pod mounted on cheek with `0.2 mm` rear tray gap; 2x M3 through-holes aligned | **0.000 mm3** |
| `PRINT_BASE` / `PRINT_BTN_POD` & 8-key PCB / Dupont envelope | PCB seated in pod tray; bottom open for header/Duponts; wire slot clear | **0.000 mm3** |
| `PRINT_BASE` open floor + cradle integrity | Single connected watertight body; one connected open floor region; all floor rails/ribs/pads connected | **1 body** |

Physical fit still must be confirmed with the actual Pi/display/camera/button boards and printed parts; the envelope checks are conservative box models. The rear bay is `z = 14..34 mm`; dry-fit plug alignment with the real port plane before final print.

---

## 3. Visual Previews

| Front 3/4 Assembly (Camera-Above + Calisto + Cheek Pod) | Rear 3/4 Assembly (Wide Low USB-C/HDMI Bay & Cooling Slots) |
|---|---|
| ![Front 3/4](images/head-v2/01-full-front-34.png) | ![Rear 3/4](images/head-v2/02-full-rear-34.png) |

| Open-Top Internals (Flat Pi + HAT Stack + Corner Cradle) | 4-Part Support-Free Exploded Stack |
|---|---|
| ![Internals](images/head-v2/03-internals-open-top.png) | ![Exploded](images/head-v2/04-exploded-3parts.png) |

| Orthographic Side Cross-Section | Front-Left Interior (Camera Plate, Tilted Display & Cheek Pod) |
|---|---|
| ![Cross Section](images/head-v2/05-section-side.png) | ![Interior Front](images/head-v2/06-closeup-cam-screen-keys.png) |

### `PRINT_CAM_PLATE` Face-Down Print Geometry (Square Opening, Open-Bottom CSI Exit)
![Camera Forehead Plate](images/head-v2/07-closeup-cam-plate.png)

### Screwless Pi + Case Drop-In Corner Cradle (`PRINT_BASE`, Pi removed)
![Pi Cradle Closeup](images/head-v2/08-closeup-pi-cradle.png)

### `PRINT_BTN_POD` Face-Down Print Geometry (Switch Window + Open Bottom + Bolt Holes)
![External Button Pod](images/head-v2/09-closeup-button-pod.png)

---

## 4. Calipered Hardware Envelope & Compatibility Contract

### Body Compatibility (Locked to `robot-body-mecha.scad`)
| Interface Feature | Value | Head V2.3 Verification |
|---|---|---|
| Neck plate footprint | `150 x 100 mm`, `r = 10 mm` corners (`119.14 mm` diag) | Covered inside `172 x 132 mm` floor (`bevel_bot = 28 mm` -> `124.0 mm` diag, `+4.86 mm` solid margin) |
| Head-to-body bolts | 4x M3 at `x = +/-65 mm, y = +/-40 mm` | `3.4 mm` holes + `11.5 x 3.2 mm` internal pads in kept floor islands; **all 4 unobstructed with Pi installed** (`Pi x = -44.1..+44.1`) |
| Center cable slot | `100 x 20 mm` stadium slot at `(0, 0)` | Exact floor slot verified clear (`z = 0..1.9` test prism empty); thickened side floor shelves start at `x = +/-50.5` and front corner support wedges rise above the floor |
| Body-lid corner M3 bosses | 4x at `x = +/-81 mm, y = +/-63.5 mm` (`11.4 mm` dia, `136.44 mm` inner diag) | `bevel_bot = 28 mm` leaves **`8.8 mm` radial clearance** around all 4 exposed screw heads |

### Calipered Component Envelopes & Clearances
| Component | Measured / Official Dimensions | Head V2.3 Fit & Clearance |
|---|---|---|
| **Poly Calisto 3200 (`P3200`)** | `98.4 mm` red base bottom, `4.5 mm` tall flaring to `106.0 mm` silver-band start; silver `106 -> 108 mm` over 3 mm; upper `108.6 x 31.1 mm`; `15.0 x 7.3 mm` USB-A plug | Deep tapered seat `7.5 mm` total (full red base `4.5 mm` + `3 mm` silver band), socket `99.2 -> 106.8 -> 108.8 mm` (`0.4 mm` radial clearance/tape gap), full `7.5 mm` side-wall tape area, conical stop rim `98.4 -> 81.4 mm` to split, outer socket wall `2.2 mm`; `18.5 x 10.5 mm` roof drop-port at `(+53.5, -41.5)` outside `113.2 mm` rim |
| **Pi 5 + NVMe + Armor + GPIO Stack** | **Measured case `88.2 x 57.6 x 30 mm`**; **`60.1 mm` calipered total stack** incl. GPIO expander/breakout plug | **Flat horizontal, rear-mounted** (`x = -44.1..+44.1`, `y = -61.6..-4.0`, `z = 10..40 mm`); rear cradle wall `y = -64.5` (fused into shell inner wall); four screwless corner L-pockets with **`0.4 mm`/side clearance** (`z = 10..26`; rear `14 x 14 mm` shelves + front pedestals at `x = +/-36.5, y = -14.3` support the bottom; front walls carried by sloped wedges from thickened side floor shelves); single wide-open rear bay `46 x 20 mm` (`x = -40.5..+5.5`, `z = 14..34`, no separators); expander `62 x 38 x 30.1 mm` (`x = -39..+23`, `y = -12.0..+26.0`, `z = 40..70.1 mm`, `8 mm` front-edge overlap, clear of fan; no separate floor support post), `21.9 mm` lid headroom above stack |
| **3.5" SPI Display (`MHS-3.5inch`)** | `85.5 x 55.6 x 7.0 mm` PCB, `75 x 50 mm` active window | Lower `8.5 deg` tilted visor (`disp_center_z = 35.0 mm`, window `z = 10.3..59.7 mm`, `10.3 mm` solid chin below screen); floor-grounded side rails; mounted rotated 180 deg in the rails (26-pin ribbon/header edge at top) for front cable clearance, QML root `displayRotation: 180` compensates (overlay `rotate=0`); `2.25 mm` clearance/side through `90 mm` forehead opening for top extraction |
| **Camera Module 3 (IMX708)** | `25.4 x 25.4 mm` PCB, `11 x 11 mm` square lens/VCM housing, ribbon connector at bottom PCB edge | Front plate `cam_z = 78.0 mm`, vertical `0 deg`, mounted rotated 180 deg vs Head V1 -> software rotation 0 (`[camera] rotation_180=false`; legacy V1 `true` restores 180 deg), `7.4 mm` forward of Calisto rim; housing `27.6 x 27.6 mm` through `90 x 28 mm` opening; `25.8 mm` square pocket, **no PCB mounting holes**, `11.4 x 11.4 mm` square optical opening (0.2 mm/side clearance) shifted `-2.47 mm` below pocket center (away from top wall), pocket open at rear and bottom side for CSI ribbon exit |
| **`8 Push Buttons V1.1` PCB** | `33.8 x 31.4 x 1.6 mm` PCB (`22.5 mm` inner / `28.0 mm` outer corner holes -> `25.25 mm` pitch) | **External `PRINT_BTN_POD`**: `48 x 40 x 4 mm` bezel + locating tray; `28.6 x 16.4 mm` switch window at `+2.4 mm` Z offset; open bottom for right-angle header/Duponts; 2x M3 through-bolts (`local y = +/-20.5`) + nuts; `24 x 10 mm` cheek wire slot below pod (`local z = -26`); corrected `4.09 deg` cheek tilt |

---

## 5. Architecture & Serviceability

### 4-Part Support-Free Assembly
1. **`PRINT_BASE` (Upright on `Z = 0`, `110.09 cm3`):**
   - Two-zone front profile: `6 mm` vertical chin lip -> `8.5 deg` upward-tilted lower visor (`z = 6..64 mm`) -> `0 deg` vertical forehead (`z = 64..92 mm`) left completely open at the top (zero `75 mm` horizontal bridge).
   - Floor-grounded tilted display side rails (`z = 1.6..64 mm`) only; the forehead above `z = 64` is a clean **`90 x 28 mm`** opening with zero rails/shoulders in the display extraction path.
   - Front camera-plate mounting bosses behind the wall at `x = +/-49, z = 78 mm` with **45-degree printable gussets** (support-free upright); plate `0.1 mm` clearance; M2.5 clearance through wall and blind self-tap pilots in bosses.
   - **Rear-mounted screwless Pi + case drop-in cradle:** four corner L-walls (`4.0 mm` thick outward, `z = 10..26 mm`; `0.4 mm` clearance; open top) with rear `14 x 14 mm` solid shelf blocks (`z = 0..10 mm`, outer wall `y = -64.5`; rear wall `2.5 mm` fused into shell) under the case rear corners; front corner walls carried by printable sloped support wedges rising from the thickened side floor shelves to `z = 10`; two `14 x 7.4 mm` front pedestals behind the neck slot (`x = +/-36.5, y = -14.3 mm`, top `z = 10 mm`) support the case bottom. Pocket inner faces remain `x = +/-44.5`, `y = -62.0..-3.6` for the `88.2 x 57.6 mm` case.
   - Thick connected floor: `10 mm` perimeter flange + `15 mm` front rail strip + one large central opening; `8 mm` wide ribs/tabs thickened to `2.8 mm` height (`floor_h`) and solid side floor shelves (`x = +/-50.5` outward) tie rear shelf pads, front pedestals and front support wedges directly into the side ring; neck pads connect by short tabs. All rails/ribs are connected into the single base body; no separate HAT post/pad remains. Floor cutout removes `16.50 cm3` (`126.59 -> 110.09 cm3`).
   - Cheek cutouts for external button pod: `2x M3` through-bolt holes (`local y = +/-20.5, z = 0`) and a `24 x 10 mm` wire-pass slot below the pod (`local z = -26`); no internal button pocket/window/blister remains.
   - Rear wall: **one continuous `46 x 20 mm` wide-open bay** (`x = -40.5..+5.5`, `z = 14..34`) for USB-C power + 2x micro-HDMI with no separators, lower rear battery teardrop at `x = +58, z = 14 mm` clear of the Pi, and 5 aligned 45-degree chamfered exhaust slots (`z = 38..66`, 4 mm bridge above the port bay).
2. **`PRINT_CAM_PLATE` (Flat Face-Down on `Z = 0`, `8.49 cm3`):**
   - `104 x 27.8 x 2.0 mm` exterior forehead plate with `7 mm` overlap per side over the `90 x 28 mm` opening; `2x M2.5` clearance holes at `x = +/-49, z = 78 mm` (plate-to-base mounting only).
   - Rear housing `27.6 x 27.6 x 8.8 mm` passes through the opening; `25.8 mm` square camera pocket with the same `6.2 mm` front-stop depth; **`11.4 x 11.4 mm` square optical opening**, **no PCB mounting holes**, and the pocket is open at the rear plus **open along the bottom side** for the CSI connector/ribbon.
   - Prints with zero overhang (plate on bed, housing grows `+Z`); no lid keeper needed because the plate is screwed to `PRINT_BASE`.
3. **`PRINT_BTN_POD` (Flat Face-Down on `Z = 0`, `2.74 cm3`):**
   - `48 x 40 mm` bezel, `2.4 mm` front plate, `1.6 mm` rear locating tray (`34.3 x 31.8 mm` pocket) for the `33.8 x 31.4 mm` button PCB; `28.6 x 16.4 mm` switch window at `+2.4 mm` Z offset; open bottom below the window for the right-angle header and Dupont plugs/wires.
   - `2x M3` through-bolt clearance holes at local `y = +/-20.5, z = 0`; mounts externally over the cheek with nuts inside. The PCB loads from the open back of the pod before mounting; switches face outward through the window; Dupont leads exit the open bottom and pass into the cheek wire slot.
   - Prints with zero overhang (outer bezel face on bed, tray walls grow `+Z`).
4. **`PRINT_LID` (Auto-Flipped Upside-Down on `Z = 0`, `54.70 cm3`):**
   - Integrated Calisto 3200 deep tape seat: `7.5 mm` depth, socket `99.2 -> 106.8 -> 108.8 mm` (red base flare + 3 mm silver band, `0.4 mm` radial clearance), full `7.5 mm` side wall for double-sided tape, lower stop rim `98.4 mm` narrowing to `81.4 mm` at split, outer wall `2.2 mm`; all slopes <=45 deg for support-free inverted printing. Plus `(+53.5, -41.5)` `18.5 x 10.5 mm` USB-A roof drop-port, `+X` roof shoulder vents, 4x `6.5 x 2.2 mm` corner magnet posts, `3.2 mm` perimeter shear interlock lip with `108 mm` front relief, and exterior forehead brow.

### Fast Service Sequence (Lid Off, Minimal Tools)
1. Lift the magnetic `PRINT_LID` off (unplug the Calisto USB-A connector from the Pi first; the captive cable passes through the lid roof drop-port, thread the connector through the slot if full lid separation is needed). No cable is electrically attached to the lid itself.
2. Remove the `2x M2.5` front screws at `x = +/-49, z = 78 mm`; pull `PRINT_CAM_PLATE` straight forward (`+Y`) out of the `90 x 28 mm` opening (keep the CSI service loop connected if desired, or unplug at the Pi).
3. Slide the 3.5" SPI Display up along its **8.5-degree tilted side-rail axis** (top moves slightly rearward as it rises) and out through the now-open `90 mm` forehead opening. A pure vertical `+Z` pull binds on the tilted rails and is not the service path. When reinstalling, insert the PCB rotated 180 deg (ribbon/header edge at top) so the ribbon clears the front GPIO/HAT wiring, and seat it fully down into the rail rest.
4. Lift the flat Pi 5 + NVMe + Armor stack straight up out of the four screwless corner pockets (open top; front rests on the two pedestals, rear on the corner shelves; unplug GPIO/expander/ribbons as needed). All four neck M3 bolts are accessible with the Pi installed or removed.
5. For buttons: remove the `2x M3` pod bolts from the `-X` cheek, lift the external `PRINT_BTN_POD` away, and service the PCB/header from the open back.

The Calisto 3200 seats `7.5 mm` deep (full `4.5 mm` red base + `3 mm` silver band) with a `0.4 mm` radial gap over a `7.5 mm` side wall sized for double-sided tape; apply tape strips on the socket side wall to lock it in place. The remaining silver band stays above the roof.

---

## 6. Pre-Print Verification Checklist

1. **Print the fast fit parts first (`TEST_CALISTO` ~14.8 g, `TEST_CAM` ~4.6 g; `PRINT_CAM_PLATE` ~10.5 g, `PRINT_BTN_POD` ~3.4 g; ~`33.3 g` total):**
   - `TEST_CALISTO` (`11.96 cm3`, ~14.8 g): verify the Calisto 3200 drops `7.5 mm` deep — full `4.5 mm` red base plus `3 mm` of the silver band — with a `0.4 mm` radial gap around the `7.5 mm` side wall for tape, and confirm the remaining silver band clears the roof. (The socket ring prints upside-down like the lid.)
   - `TEST_CAM` (`3.70 cm3`, ~4.6 g) + `PRINT_CAM_PLATE` (`8.49 cm3`, ~10.5 g): place the camera plate against the coupon's front wall, check the `90 x 28 mm` opening clears the `27.6 mm` camera housing and an `85.5 mm` display PCB, and drive `2x M2.5 x 8-10 mm` screws from the front into the two bosses. Verify screw alignment, thread feel, plate `7 mm` side overlap, and that the `11.4 x 11.4 mm` square opening + `25.8 mm` pocket fit the real Camera Module 3 with the CSI ribbon exiting the open bottom side. No PCB mounting screws/pilots are used. If your filament makes the self-tap too tight, lightly chase the `2.0 mm` pilot; if too loose, use a slightly larger screw or thread-forming screw.
   - `PRINT_BTN_POD` (`2.74 cm3`, ~3.4 g): load the `8 Push Buttons V1.1` PCB into the tray from the open back; verify switches clear the `28.6 x 16.4 mm` window, the right-angle header/Duponts clear the open bottom, and the `33.8 x 31.4 mm` board fits the `34.3 x 31.8 mm` pocket. Test the pod against the cheek: 2x M3 bolts align with the cheek holes and the wire slot sits below the pod.
2. **Physical cable / Pi dry-fit before final base print:**
   - Confirm the measured `88.2 x 57.6 mm` Pi case drops into the `89.0 x 58.4 mm` pocket (`0.4 mm`/side clearance), rests flat on the two rear corner shelves + two front pedestals (`z = 10 mm`), and cannot slide/rotate; the `88.2 x 57.6` update replaces the earlier `89 x 58` envelope.
   - Place the Pi 5 flat (NVMe down, Active Cooler/fan up, GPIO at `+Y` front, USB-C + 2x micro-HDMI at `-Y` rear, USB-A/Ethernet at `+X`, PCIe/microSD at `-X`). Confirm all three real rear connectors align inside the `46 x 20 mm` rear bay (`z = 14..34 mm`); if your port plane differs, adjust `rear_window` height/center before final slicing.
   - Confirm the 90-degree GPIO expander/HAT/breakout stack clears the fan (it sits forward, `y = -12.0..+26.0`; only the rear `8 mm` strip overlaps the Pi front footprint); there is no separate floor support post, so it relies on the Pi/GPIO stack.
   - Verify the orange CSI ribbon reaches the forehead camera (`z = 78 mm`) from the Pi CSI connector with a small service loop, the 26-pin rainbow display ribbon reaches the inverted display's top ribbon/header edge (`z = 35 mm` center) from the forward GPIO/expander, the Calisto USB-A cable reaches the `+X` USB-A bay through the lid roof drop-port `(+53.5, -41.5)`, and motor/battery wires pass through the `100 x 20 mm` neck slot (or the `x = +58` lower rear teardrop).
3. **Display top-extraction dry-fit:** with the lid and camera plate removed, confirm the actual display PCB (`85.5 mm` wide) clears the `90 mm` opening (`2.25 mm`/side) and slides along the 8.5-degree rails without catching. Install it rotated 180 deg (ribbon/header edge at top) for front cable clearance, verify it seats fully down into the rail rest, and confirm the QML UI is upright (`displayRotation: 180`, overlay `rotate=0`). If your display bezel or connector is wider than calipered, widen `cam_bay_w`/`cam_plate_w` or trim the bezel before final print.
4. **Camera plate / CSI check:** verify Camera Module 3 seats in the `25.8 mm` pocket, the `11 x 11 mm` square lens/VCM housing clears the `11.4 x 11.4 mm` square opening shifted `-2.47 mm` below pocket center (away from top wall), no PCB mounting holes/screws are needed, and the bottom-edge CSI connector/ribbon exits through the open bottom side without sharp bends. With Head V2.3 camera orientation (rotated 180 deg vs Head V1), keep `[camera] rotation_180 = false` so captures and streams are upright; set `true` only for legacy Head V1 mounting.
5. **Button pod / cable check:** verify the pod bezel sits flush on the cheek with no shell interference, both M3 bolts pass through the pod and cheek, the `24 x 10 mm` wire slot below the pod passes all Dupont leads comfortably, and all 8 switches are clickable through the window.
6. **Speaker / cable check:** apply thin double-sided tape to the `7.5 mm` socket side wall, press the Calisto into the `7.5 mm` seat (red base + 3 mm silver band), and confirm it sits level and does not rock under cable tension or sudden reversals; keep the USB-A drop-port clear and leave a small service loop at the Pi side.
7. **Recommended FDM slicer baseline (0.4 mm nozzle, PLA/PETG; PETG recommended near Pi exhaust):**
   - **Bambu Lab A1 PETG project:** [`../stl/robot-v2.3mf`](../stl/robot-v2.3mf) is a ready Bambu Studio project configured for the **Bambu Lab A1 (0.4 mm nozzle)** with **PETG** (`0.20mm Standard @BBL A1`, textured PEI plate; plate 1 = base, plate 2 = lid + camera plate + button pod). Review the plate layout/filament profile before slicing; STL exports remain canonical for other printers/slicers.
   - `0.20 mm` layer height, `4` wall loops (prints the `1.6 mm` shell as solid continuous perimeters with zero gap-fill chatter), `15-20%` gyroid infill, **supports OFF**.
   - `PRINT_BASE` upright on `Z = 0` (floor ring/ribs first, 45-degree boss gussets and Pi front-corner support wedges self-support); `PRINT_LID` auto-flipped upside-down; `PRINT_CAM_PLATE` and `PRINT_BTN_POD` flat on `Z = 0` with the exterior face on the bed.

---

## 7. OpenSCAD Export Commands

```bash
# 1. Fast fit coupons (pre-exported in cad/stl/)
openscad -D 'render_mode="TEST_CALISTO"'  -o cad/stl/head-v2-test-calisto.stl cad/scad/robot-head-v2.scad
openscad -D 'render_mode="TEST_CAM"'      -o cad/stl/head-v2-test-cam.stl     cad/scad/robot-head-v2.scad

# 2. Small fit-test final parts (pre-exported)
openscad -D 'render_mode="PRINT_CAM_PLATE"' -o cad/stl/head-v2-cam-plate.stl cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_BTN_POD"'   -o cad/stl/head-v2-btn-pod.stl   cad/scad/robot-head-v2.scad

# 3. Final Head V2.3 base/lid (pre-exported in cad/stl/)
openscad -D 'render_mode="PRINT_BASE"'    -o cad/stl/head-v2-base.stl        cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_LID"'     -o cad/stl/head-v2-lid.stl         cad/scad/robot-head-v2.scad
```
