# Head V2 (Draft) - Speakerphone Crown & Modular Service-Bay Redesign

> **Status: DRAFT (Unprinted / Pending Final Caliper Measurements & Efficiency Pass)**
>
> Source file: [`robot-head-v2.scad`](../scad/robot-head-v2.scad)
> Current production head remains [`robot-head-mecha.scad`](../scad/robot-head-mecha.scad).
> Existing torso [`robot-body-mecha.scad`](../scad/robot-body-mecha.scad) requires **zero changes**.

## 1. Motivation & Design Goals

Head V2 is a clean-sheet redesign of the robot head driven by an audio hardware upgrade and real-world assembly/serviceability lessons from Head V1:

1. **Single USB conference speakerphone replacing legacy audio stack:**
   - Removes the two internal side speakers (`40 x 33.6 x 21 mm`), coiled inline-volume cable bundle, USB sound card dongle, and front 3.5 mm mini-microphone.
   - Integrates a top-mounted wired USB conference speakerphone sized to the **Poly / Plantronics Calisto 3200 (USB-A)** official datasheet (`108.6 mm` diameter, `31.1 mm` tall, `194 g`, pure USB bus-powered with no internal battery, full-duplex hardware AEC/DSP, 360-degree MEMS mic up to 3 m, integrated underside cable wrap; parameterized for easy swaps).
2. **Fix V1 assembly and cable-routing bottlenecks:**
   - Remove the 6 unused 14.5 mm front push-button holes and the bottom mini-mic hole.
   - Replace the external taped 8-key PCB and exposed front ribbon with an internal, open-bottom cheek dock.
   - Decouple display and camera insertion so Camera Module 3 can be installed or swapped without removing the 3.5-inch display.
   - Expose all 4 Raspberry Pi 5 USB-A ports, Gigabit Ethernet, USB-C power, micro-HDMI, and power button instead of burying USB/Ethernet at the floor.
   - Add proper lift-out service access to the Pi 5 stack and all 4 neck mounting screws.
3. **Preserve thermal performance and quick-open lid:**
   - Route Pi 5 cooling airflow around and behind the top speakerphone dock instead of venting directly underneath a blocked puck.
   - Keep the magnetic quick-open lid while adding a mechanical shear lip to handle the extra top mass during braking.

---

## 2. Visual Previews

| Front 3/4 on Existing Torso | Rear 3/4 on Existing Torso |
|---|---|
| ![Front 3/4](images/head-v2/01-full-front-34.png) | ![Rear 3/4](images/head-v2/02-full-rear-34.png) |

| Open-Top Internals (Lift-Out Pi Tray) | 4-Part Support-Free Exploded Stack |
|---|---|
| ![Internals](images/head-v2/03-internals-open-top.png) | ![Exploded](images/head-v2/04-exploded-3parts.png) |

| Orthographic Side Cross-Section | Camera Rear-Load & Side-Only Screen Rails |
|---|---|
| ![Cross Section](images/head-v2/05-section-side.png) | ![Camera & Screen](images/head-v2/06-closeup-cam-screen-keys.png) |

### Open-Bottom 8-Key Dock Interior Clearance
![8-Key Open-Bottom Dock](images/head-v2/07-closeup-8key-dock.png)

---

## 3. Body Compatibility Contract (Locked)

Head V2 bolts directly onto the existing [`robot-body-mecha.scad`](../scad/robot-body-mecha.scad) torso lid without modifying the body:

| Interface Feature | Value | Compatibility Check |
|---|---|---|
| Neck plate footprint | `150 x 100 mm`, `r = 10 mm` corners | 100% covered inside `184 x 138 mm` head floor (`bevel_bot = 36 mm` gives corner diagonal `124..126 mm` vs neck `119.1 mm`) |
| Head-to-body bolts | 4x M3 at `x = +/-65 mm, y = +/-40 mm` | `3.4 mm` clearance holes + `12 x 4 mm` internal reinforcement pads; 100% unobstructed when `PRINT_PI_TRAY` is lifted out |
| Center cable slot | `100 x 20 mm` stadium slot at `(0, 0)` | Exact match; sits directly beneath the 21 mm elevated under-deck cable tunnel |
| Body-lid corner M3 bosses | 4x bosses at `x = +/-81 mm, y = +/-63.5 mm` (`11.4 mm` dia, `3 mm` tall) | `bevel_bot = 36 mm` leaves >6.5 mm open clearance around all 4 exposed screw heads |

---

## 4. Weight & Stability Analysis

- **Added mass:** `194 g` Poly Calisto 3200 speakerphone + ~25 g modular cup (~219 g).
- **Removed mass:** 2x side speakers (~45-60 g + cable/volume pod), USB sound card (~15-20 g), mini-mic (~10 g), and side speaker rails (~15-20 g PLA).
- **Net change:** **~+100 to +130 g**.
- **Design mitigations:**
  - Speakerphone sits **recessed 8 mm** into the top crown (`head_h = 118 mm`, 7 mm shorter than V1's 125 mm; leaves `23.1 mm` of the `31.1 mm` Calisto 3200 exposed so the upper LED ring, touch bezel, and 360-degree mic vents remain completely unobstructed).
  - Magnetic lid retains the 4x `6.5 x 2.2 mm` quick-open magnets and adds a **3.5 mm inner perimeter shear interlock lip** (`lid_shear_lip()`) bridged solidly into the lid wall above `split_z` so lateral inertia during hard stops or reversals cannot slide the lid off the magnets.

---

## 5. Architecture & Key Design Decisions

Head V2 splits into **4 support-free printable parts** with dedicated, non-overlapping spatial zones:

### Part 1: `PRINT_BASE` - Outer Mecha Shell (Upright on `Z = 0`)
- **Two-plane mecha front face:**
  - **Lower chin (`z = 0..34 mm`, vertical `0 deg`):** Houses **Camera Module 3** completely level (`0 deg` pitch, preserving upside-down `--rotation 180` software configuration and horizontal framing).
  - **Upper visor (`z = 34..98 mm`, tilted `9 deg` upward):** Houses the **3.5-inch SPI display** (`85.5 x 55.6 x 7.0 mm` PCB, `75 x 50 mm` active window) inside a **full 4-sided enclosed bezel** (angling the face upward toward a standing viewer). To eliminate a 75 mm support-requiring top bridge on `PRINT_BASE`, the top 6 mm visor eyebrow (`z = 92..98 mm`) is integrated onto `PRINT_LID` (prints upside-down at 9 deg with zero supports) and closes seamlessly when the magnetic lid snaps shut.
- **Sculpted exterior ("Apex Mecha Helm"):**
  - Wide faceted **cybernetic visor mask** framing the 9-degree tilted 3.5-inch display, topped by an angled **sun-hood brow** on `PRINT_LID` (shades the screen from overhead glare, prints upside-down with zero supports, and closes the 4-sided bezel without any 75 mm bridge on `PRINT_BASE`).
  - Symmetrical 45-degree chamfered **cheek armor ear-pods** (`~28 deg` bottom ramps): `-X` frames the recessed 8-key tactical pad, `+X` mirrors it with 2x4 teardrop exhaust louvers.
  - Grounded **sculpted chin sensor jaw** framing a wide **60-degree outward-flared octagonal optic shroud** (`> 125 deg` unobstructed cone -- zero vignetting even for Wide Camera Module 3).
- **Side-only display rails (zero center blocking):**
  - Display slides down from `split_z` into left/right angled side channels with integrated bottom end-stops inside the side rails only (`<= 36 deg` bottom taper, zero supports). There is no center bottom ledge, keeping the middle 76 mm beneath the display completely open.
- **Independent rear-loading Camera Module 3 cradle:**
  - Instead of dropping down from the top beneath the screen, Camera Module 3 pushes **horizontally forward (`+Y`) from behind** into a chin cradle (`front_stop_d = 7.5 mm` placing lens glass nearly flush with the chin jaw) with a 45-degree pitched collar aperture and **full-height floor-grounded rear detent ribs** (zero floating undersides). The camera can be inserted or removed with the display already installed, and the CSI ribbon exits straight rearward (`-Y`) ~70 mm to the Pi 5.
- **Open-bottom inside push-in 8-key cheek bay (`8 Push Buttons V1.1`, `37 x 32 mm`):**
  - Mounted internally on the `-X` cheek (`btn_center_y = 11.0`, `btn_center_z = 74.0`, clearing front magnet post by >3 mm; switchable via `btn_side`).
  - Uses outer left/right alignment cheeks, **2 intact full-circle upper M3 screw bosses** (45-deg teardrop support tails), and 2 outer bottom corner rest shelves (`+/-16.5 mm`), leaving a **28 mm wide open bottom gap** directly below the `22.9 mm` 9-pin right-angle header (`K1..K8, G`).
  - Outer thumb-pad recess carved into the `+5 mm` ear-pod keeps the front face around the switches thin (`~2.2 mm`) so the red button caps sit comfortably proud.
  - Dupont jumpers are plugged onto the board outside the robot, then the wired PCB pushes straight outward (`-X`) into the bay and fastens with 2x M3x6 screws. The 9-pin header + Dupont plugs hang in 40+ mm of open air (~5 cm wire run, zero external cables).
- **Rear I/O bays & cross-flow cooling:**
  - Two split 45-degree arched rear I/O bays (`y = -70 mm`, `z = 26..48 mm`, zero supports) align directly to the Pi 5's real port coordinates at `rpi_center_x = -8`: Bay A (`x = -54..-31 mm`) exposes the **Power Button (`-50.5 mm`) and USB-C power (`-39.3 mm`)**, and Bay B (`x = -28..-4 mm`) exposes **both micro-HDMI ports (`-24.7`, `-11.2 mm`)**.
  - Lower rear teardrop (`x = +36, z = 14 mm`) passes the 7.2 V motor battery wire directly above the torso's NiMH battery slot.
  - Lower side intakes (`z = 19 mm`) draw cool air underneath the elevated Pi tray (cooling the bottom NVMe SSD), rising across the Pi 5 active heatsink/fan and exhausting through the upper rear teardrop grille (`z = 56..82 mm`), opposite cheek upper louvers (`+X`), and top-wing crown hex vents outside the speakerphone puck.

### Part 2: `PRINT_PI_TRAY` - Lift-Out Horizontal Electronics Sled (Flat Upright on `Z = 0`)
- Mounts the **Raspberry Pi 5 + bottom NVMe base + top armor heatsink/fan** horizontally at `z = 21 mm` on 4 tall floor standoffs (`tray_floor_bosses()`).
- **Completely flat bottom** (`3.2 mm` thick ventilated frame with large center thermal cutout and corner retention clips) so it prints flat in ~18 minutes with zero supports or bridges.
- **Port & cable orientation:**
  - Rear (`-Y`): USB-C power, 2x micro-HDMI, Power button -> aligned with rear I/O bay.
  - Right (`+X`): **all 4x USB-A + Gigabit Ethernet** face a ~55 mm wide open chamber -> speakerphone USB cable drops straight down from the crown cup with zero strain, and 3 USB-A ports + Ethernet stay accessible under the magnetic lid.
  - Left (`-X`): PCIe NVMe FFC + microSD fully unobstructed.
  - Front (`+Y`): 40-pin GPIO header + 2x MIPI CSI slots face straight toward the display, camera, and 8-key dock.
- **Motor Driver HAT support outrigger:** Front-left extension with zip-tie slots supports the rigid 90-degree GPIO expander + Waveshare Motor Driver HAT (`65 x 30 mm`) directly over the neck cable slot without covering the Pi 5 radial fan (~52 mm vertical clearance above the Pi to the speakerphone cup floor).
- **Serviceability:** Assemble and wire the Pi + expander + Motor HAT on your desk, then drop the tray onto the 4 floor standoffs (M3 screws). Lift it out anytime for unobstructed access to the 4 neck mounting screws.

### Part 3: `PRINT_LID` - Magnetic Halo Lid (Upside-Down on `Z = 0`)
- Auto-flips upside-down in `PRINT_LID` mode so the flat crown roof sits directly on the build plate (zero supports; 45-degree chamfered transition on `lid_shear_lip()` eliminates internal shelf overhangs).
- Includes the 6 mm front visor top eyebrow (`display_top_eyebrow_lid()`) so `PRINT_BASE` prints without a 75 mm display bridge while keeping a seamless 4-sided display bezel when closed.
- Circular halo opening (`dock_cutout_dia`) with 4 internal M3 standoffs growing straight up from the roof (when inverted) at `[38, 142, 218, 322]` degrees inside the wide diagonal roof wings.
- Top-wing hex vents sit strictly outside the speakerphone footprint (`|x| = dock_cutout_dia/2 + 12 mm`).

### Part 4: `PRINT_CUP` - Tactile Amber Halo Collar & Modular Calisto 3200 Cup (Upright on `Z = 0`)
- Sinks the Poly Calisto 3200 **8 mm** below the crown top (`cup_recess_depth = 8.0`, `cup_id = 109.6 mm` for the `108.6 mm` puck) and raises a **3.8 mm proud notched halo bezel collar** (`d = cup_od`) above the roof so the cup still slides cleanly upward through `dock_cutout_dia` from underneath the lid.
- **4 bottom-flush M3 mounting ears** sit flat on `Z = 0` (zero overhangs) and bolt upward into the lid's 4 internal M3 standoffs from underneath.
- Ventilated hex spoke floor (5 openings) + 4 radial 2 mm stand-off ribs at `[30, 90, 150, 210]` deg (0.00 mm^2 overhang).
- Rear-right USB-A drop-slot (`22 x 13 mm` at `(26, -28)`) passes the captive USB-A plug straight down into the Pi 5's open `+X` USB-A chamber while excess cable stays coiled in the Calisto 3200's built-in underside cord wrap.
- **Future-proof modularity:** If caliper measurements differ slightly or you swap speakerphone models later, update `speaker_dia` and reprint only this ~25 g cup.

---

## 6. Key Parameters (`robot-head-v2.scad`)

| Parameter | Default | Purpose |
|---|---|---|
| `render_mode` | `"ASSEMBLY"` | `ASSEMBLY`, `INTERNALS`, `EXPLODED`, `SECTION_X`, `PRINT_BASE`, `PRINT_PI_TRAY`, `PRINT_LID`, `PRINT_CUP` |
| `show_mockups` | `true` | Toggle translucent hardware envelopes (speakerphone, display, camera, Pi 5, HAT, 8-key PCB + Dupont plugs) |
| `speaker_dia` / `speaker_h` | `108.6` / `31.1` | Official Poly Calisto 3200 outer diameter and height (mm) |
| `cup_recess_depth` | `8.0` | Recess depth inside crown (leaves `23.1 mm` upper LED ring & touch rim clear) |
| `usb_slot_w` / `usb_slot_d` | `22.0` / `13.0` | Rear-right captive USB-A plug drop-through slot in cup floor |
| `visor_tilt` | `9.0` | Upward screen tilt angle in degrees |
| `btn_side` | `-1` | `-1` = robot's left cheek (viewer's right, same as V1); `+1` = opposite cheek |
| `btn_pcb_w` / `btn_pcb_h` | `37.0` / `32.0` | `8 Push Buttons V1.1` PCB dimensions |
| `btn_hole_dx` / `btn_hole_dy` | `30.0` / `25.0` | Estimated M3 mounting hole pitch on 8-key PCB (verify with calipers) |
| `rpi_deck_z` | `21.0` | Height of Pi 5 tray top surface above head floor (`Z = 0`) |

---

## 7. Pre-Print Verification Checklist (Do Before Slicing)

### Hardware Caliper Checks
- [ ] **`8 Push Buttons V1.1` PCB:** Confirm outer size (`37 x 32 mm`), switch array window (`32 x 18.5 mm`), button cap protrusion height (~5.5 mm above PCB so caps sit ~2 mm proud of the outer cheek), and exact corner M3 hole spacing (`btn_hole_dx`, `btn_hole_dy` - currently estimated `30 x 25 mm` from the 2.54 mm header scale).
- [ ] **Poly Calisto 3200 (once delivered):** Spot-check outer diameter (`108.6 mm` datasheet) and molded USB-A plug dimensions (`22 x 13 mm` drop-slot) + underside cord exit bend clearance before printing `PRINT_CUP`.
- [ ] **GPIO Expander + Motor Driver HAT stack height:** Verify your exact 90-degree GPIO expander + Waveshare Motor Driver HAT clears the ~52 mm vertical plenum above the horizontal Pi 5 (`rpi_deck_z + rpi_thick = 51 mm` to cup underside `z = 106.6 mm`).
- [ ] **Pi 5 Armor Case + NVMe Base dimensions:** Confirm `89 x 58 x 30 mm` envelope fits inside the `PRINT_PI_TRAY` corner clips (and check USB-C right-angle plug alignment with the rear I/O slot at `x = -14, z = 35 mm`).
- [ ] **Display ribbon & Camera CSI length:** Confirm your existing 26-pin display ribbon and CSI camera ribbon comfortably reach the front-facing Pi 5 GPIO/CSI edges in the horizontal orientation.

### Software Check (Completed 2026-12-31)
- [x] Verified live on Pi 5 with Poly Calisto 3200 (`047f:014c`, `P3200`): native `16000 Hz` mono capture / `48000 Hz` stereo playback, ALSA `PCM` (`0..20`) playback + `Headset` capture switch, HID `Consumer Control` `+`/`-` bridged to ALSA `PCM`, symbolic `CARD=P3200` `/etc/asound.conf`, and `usb_max_current_enable=1` + `wifi.powersave = 2`.

---

## 8. Support-Free Printing & STL Export

All 4 parts were verified with OpenSCAD CGAL STL export (`Simple: yes`, zero manifold warnings):

| Part (`render_mode`) | Bed Orientation | Supports | CGAL Verification |
|---|---|---|---|
| `PRINT_BASE` | Upright on `Z = 0` | None | `Simple: yes, Volumes: 2` |
| `PRINT_PI_TRAY` | Flat upright on `Z = 0` | None | `Simple: yes, Volumes: 2` |
| `PRINT_LID` | Auto-flipped upside-down on `Z = 0` | None | `Simple: yes, Volumes: 2` |
| `PRINT_CUP` | Upright on `Z = 0` (bottom-flush ears) | None | `Simple: yes, Volumes: 2` |

Export commands (run once caliper checks are complete):
```bash
openscad -D 'render_mode="PRINT_BASE"'    -o cad/stl/head-v2-base.stl    cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_PI_TRAY"' -o cad/stl/head-v2-pi-tray.stl cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_LID"'     -o cad/stl/head-v2-lid.stl     cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_CUP"'     -o cad/stl/head-v2-cup.stl     cad/scad/robot-head-v2.scad
```
