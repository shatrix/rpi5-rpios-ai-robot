# Shatrox 3D-Printable Enclosure (`cad/`)

Parametric OpenSCAD sources and ready-to-slice STL files for the complete Shatrox RPi 5 AI Robot chassis, torso, head, and sensor mounts. All printable parts are designed for support-free FDM printing in PLA/PETG.

## Directory Layout

```text
cad/
├── README.md                          # This guide (assembly, interfaces, print settings, export commands)
├── scad/                              # Canonical OpenSCAD parametric sources
│   ├── bottom_interface.scad          # Chassis-to-torso bolt pattern and cable cutout
│   ├── robot-body-mecha.scad          # Current torso shell + neck lid (dual battery pockets, arm mounts)
│   ├── robot-head-mecha.scad          # Head V1 (legacy dual mini-speakers + 3.5 mm mic option)
│   └── robot-head-v2.scad             # Head V2.3 flat-Pi camera-above draft (Poly Calisto 3200 crown head)
├── stl/                               # Ready-to-slice production STL files (complete current robot)
│   ├── chassismodule_big.stl          # 4-motor Mecanum chassis base
│   ├── interface.stl                  # Chassis-to-body cutout geometry
│   ├── rpi_robot_body.stl             # Torso shell
│   ├── rpi_robot_body_top.stl         # Torso neck lid
│   ├── rpi_robot_head_base.stl        # Head V1 base
│   ├── rpi_robot_head_lid.stl         # Head V1 magnetic lid
│   ├── sensor_SR04P.stl               # HC-SR04-P ultrasonic sensor mount (print 2x)
│   ├── head-v2-base.stl               # V2.3 final print: base with 88.2x57.6 Pi cradle, low rear bay, thick connected floor
│   ├── head-v2-lid.stl                # V2.3 final print: magnetic crown lid with integrated deep Calisto tape seat
│   ├── head-v2-cam-plate.stl          # V2.3 final print: front camera plate (square opening, open-bottom CSI exit)
│   ├── head-v2-btn-pod.stl            # V2.3 final print: external screw-on 8-key cheek pod (open-bottom cable exit)
│   ├── head-v2-test-calisto.stl       # V2.3 validation: Calisto deep-seat socket ring coupon
│   ├── head-v2-test-cam.stl           # V2.3 validation: camera plate frame + 90 mm opening/2x M2.5 boss coupon
│   └── robot-v2.3mf                   # Head V2.3 Bambu Studio project for Bambu Lab A1 (0.4 mm) + PETG
└── docs/
    ├── HEAD_V2_DRAFT.md               # Head V2.3 spec, renders, fit-coupon checklist, export commands
    └── images/head-v2/                # Head V2.3 preview renders
```

## Assembly Stack

```text
+--------------------------------------+
|              ROBOT HEAD              |
|  Head V1: scad/robot-head-mecha.scad |
|  Head V2.3: scad/robot-head-v2.scad  |
|  - RPi 5 + Active Cooler + NVMe      |
|  - 3.5" SPI Display (rotated 180)    |
|  - Camera Module 3 above display     |
|  - Audio (Calisto 3200 or legacy)    |
|  - 8-Key Button PCB (K1-K4, K8)      |
+--------------------------------------+
|        HEAD <-> BODY INTERFACE       |
|  150 x 100 mm plate, r = 10 mm       |
|  4x M3 at x = +/-65, y = +/-40 mm    |
|  100 x 20 mm center cable slot       |
+--------------------------------------+
|              BODY LID                |
|  (top_lid in robot-body-mecha.scad)  |
|  Neck plate: 150 x 100 x 7 mm        |
+--------------------------------------+
|             ROBOT BODY               |
|     (scad/robot-body-mecha.scad)     |
|  150->200 x 151->155 x 60 mm         |
|  - Dual rear battery pockets         |
|  - 48 mm side arm mounts (both)      |
+--------------------------------------+
|       BODY <-> CHASSIS INTERFACE     |
|      (scad/bottom_interface.scad)    |
|  120 mm bolt spacing (4x M4)         |
|  20 mm rear cable hole               |
+--------------------------------------+
|          MOTORS CHASSIS BASE         |
|      (stl/chassismodule_big.stl)     |
|  4x TT gearmotors + 48 mm Mecanum    |
|  2x HC-SR04-P mounts (sensor_SR04P)  |
+--------------------------------------+
```

## Complete Production STL Print Guide (Current Build)

| STL File | Qty | Orientation on Bed | Supports | Notes |
|---|---:|---|---|---|
| `stl/chassismodule_big.stl` | 1 | Bottom flat on bed | None | Motor/wheel chassis base |
| `stl/rpi_robot_body.stl` | 1 | Bottom flat on bed | None | Dual battery pockets (13 deg tilt), 1.6 mm walls, 48 mm side arm mounts |
| `stl/rpi_robot_body_top.stl` | 1 | Neck plate facing up | None | 4x M3 lid screws + 4x M3 neck inserts |
| `stl/rpi_robot_head_base.stl` | 1 | Neck flat on bed | None | Head V1 (legacy speakers + 3.5 mm mic); teardrop holes, 2.0 mm walls |
| `stl/rpi_robot_head_lid.stl` | 1 | Upside-down (flat top on bed) | None | Head V1 lid with 4x 6x2 mm magnet pockets |
| `stl/sensor_SR04P.stl` | 2 | Flat on bed | None | Left & right 3.3 V HC-SR04-P ultrasonic brackets |

Filament mass & cost breakdown for all 7 printed parts (~`0.9 - 1.1 kg` PLA total) is tracked in [docs/BOM.md](../docs/BOM.md).

## Mechanical Interfaces (Locked)

### Head <-> Body Neck Plate
- Footprint: `150 x 100 mm`, `10 mm` corner radius, `7 mm` tall lip on body lid.
- Fasteners: `4x M3` heat-set inserts at `x = +/-65 mm, y = +/-40 mm`.
- Cable passthrough: `100 x 20 mm` center stadium slot.

### Body <-> Motors Chassis
- Pattern file: `scad/bottom_interface.scad` (`stl/interface.stl`), used as a `9 mm` negative cutout when adapting a motor chassis base.
- Fasteners: `4x` corner holes (`4.0 mm` dia) at `120 mm` spacing.
- Cable hole: `20 mm` diameter aligned to bottom edge.

### Body Side Arm Mounts
- Two `48 mm` circular bosses centered `30 mm` above the body base (`18.43 deg` outward wall slope), `4x M3` insert holes at `20 mm` square spacing, `16 mm` center wiring hole. See [docs/plans/ARM_UPGRADE_PLAN.md](../docs/plans/ARM_UPGRADE_PLAN.md).

## Head V2.3 (Lean Poly Calisto 3200 Speakerphone Redesign)

`scad/robot-head-v2.scad` is the caliper-grounded Head V2.3 redesign for the installed **Poly / Plantronics Calisto 3200** USB conference speakerphone (`176.01 cm3` total solid volume across 4 support-free parts: `PRINT_BASE`, `PRINT_LID`, front-mounted `PRINT_CAM_PLATE`, and external `PRINT_BTN_POD` — `-52.1%` vs V2.2, `-33.1%` vs Head V1, `-12.6%` vs the prior V2.3 draft). It integrates a deeper tapered Calisto 3200 tape seat directly into the magnetic lid (7.5 mm depth: full 4.5 mm red base + 3 mm silver band, 0.4 mm radial clearance, 7.5 mm side wall for double-sided tape, no separate cup), raises Camera Module 3 above the 8.5-degree tilted 3.5" display behind a removable front forehead plate (11.4 x 11.4 mm square lens/VCM opening, no PCB mounting holes, pocket open at rear and bottom side for the CSI ribbon) so the display slides out along its tilted rails through a 90 x 28 mm opening, lays the **measured 88.2 x 57.6 mm** Pi 5 + case **flat horizontal in a rear-mounted screwless drop-in four-corner L-cradle** with `0.4 mm` per-side clearance (rear wall fused to the rear inner shell, NVMe down, fan up, rear shelves + front pedestals under the case, front corner support wedges, no separate HAT floor post, exact 100 x 20 mm neck floor slot kept clear) with a single wide-open rear USB-C/micro-HDMI bay (`46 x 20 mm`, `z = 14..34 mm`) and clean aligned upper vent row, opens the floor to one continuous large area with **thicker/wider fully connected rails, ribs and side shelves** (16.50 cm3 saved; `2.8 mm` ribs, `8 mm` width, `10 mm` ring), preserves unobstructed access to all 4 neck M3 bolts, and mounts the `8 Push Buttons V1.1` PCB in an **external screw-on cheek pod** with open-bottom cable exit and a `24 x 10 mm` cheek wire slot. The printed base accepts the 3.5" display PCB in the same 8.5-degree side rails rotated 180 degrees (26-pin ribbon/header edge at top) for front cable clearance; `qml/shatrox-display.qml` compensates with root `displayRotation: 180` while the `piscreen` overlay stays `rotate=0`. The Camera Module 3 is also mounted rotated 180 degrees relative to Head V1, so camera software rotation is 0 deg by default (`[camera] rotation_180 = false`; set `true` only for legacy Head V1 mounting).

A ready **Bambu Studio project for the Bambu Lab A1 (0.4 mm nozzle) using PETG** is included at [`stl/robot-v2.3mf`](stl/robot-v2.3mf) (two plates: base; lid + camera plate + button pod). Use it as the A1/PETG starting point and review the filament profile/plate before slicing; the STL exports remain canonical for other printers and slicers.

See [cad/docs/HEAD_V2_DRAFT.md](docs/HEAD_V2_DRAFT.md) for previews, measured dimensions, volume breakdown, fit-coupon checklist, and print settings.

## Exporting STLs from OpenSCAD

```bash
# Head V2.3 final parts + validation coupons are pre-exported in cad/stl/
openscad -D 'render_mode="TEST_CALISTO"'  -o cad/stl/head-v2-test-calisto.stl cad/scad/robot-head-v2.scad
openscad -D 'render_mode="TEST_CAM"'      -o cad/stl/head-v2-test-cam.stl     cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_CAM_PLATE"' -o cad/stl/head-v2-cam-plate.stl cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_BTN_POD"'   -o cad/stl/head-v2-btn-pod.stl   cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_BASE"'    -o cad/stl/head-v2-base.stl         cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_LID"'     -o cad/stl/head-v2-lid.stl          cad/scad/robot-head-v2.scad

# Torso / Head V1 (toggle show_base / show_lid / show_mockups inside the .scad file or via -D)
openscad -D 'show_base=true'  -D 'show_lid=false' -o cad/stl/rpi_robot_body.stl     cad/scad/robot-body-mecha.scad
openscad -D 'show_base=false' -D 'show_lid=true'  -o cad/stl/rpi_robot_body_top.stl cad/scad/robot-body-mecha.scad
```
