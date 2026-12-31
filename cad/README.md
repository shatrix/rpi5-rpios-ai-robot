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
│   └── robot-head-v2.scad             # Head V2 draft (Poly Calisto 3200 speakerphone-crown head)
├── stl/                               # Ready-to-slice production STL files (complete current robot)
│   ├── chassismodule_big.stl          # 4-motor Mecanum chassis base
│   ├── interface.stl                  # Chassis-to-body cutout geometry
│   ├── rpi_robot_body.stl             # Torso shell
│   ├── rpi_robot_body_top.stl         # Torso neck lid
│   ├── rpi_robot_head_base.stl        # Head V1 base
│   ├── rpi_robot_head_lid.stl         # Head V1 magnetic lid
│   └── sensor_SR04P.stl               # HC-SR04-P ultrasonic sensor mount (print 2x)
└── docs/
    ├── HEAD_V2_DRAFT.md               # Head V2 design spec, renders, caliper checklist, export commands
    └── images/head-v2/                # Head V2 preview renders
```

## Assembly Stack

```text
+--------------------------------------+
|              ROBOT HEAD              |
|  Head V1: scad/robot-head-mecha.scad |
|  Head V2: scad/robot-head-v2.scad    |
|  - RPi 5 + Active Cooler + NVMe      |
|  - 3.5" SPI Display + Camera Mod 3   |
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

## Head V2 (Poly Calisto 3200 Speakerphone Redesign)

`scad/robot-head-v2.scad` is the active redesign for the installed **Poly / Plantronics Calisto 3200** USB conference speakerphone (replaces Head V1's dual mini-speakers, USB dongle, and 3.5 mm mic, adds an internal 8-key dock, rear-load camera cradle, exposed Pi 5 USB-A/Ethernet chamber, and lift-out Pi 5 tray while keeping 100% compatibility with the existing torso).

See [cad/docs/HEAD_V2_DRAFT.md](docs/HEAD_V2_DRAFT.md) for previews, dimensions, pre-print caliper checklist, and print-efficiency work in progress.

## Exporting STLs from OpenSCAD

```bash
# Head V2 (once finalized)
openscad -D 'render_mode="PRINT_BASE"'    -o cad/stl/head-v2-base.stl    cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_PI_TRAY"' -o cad/stl/head-v2-pi-tray.stl cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_LID"'     -o cad/stl/head-v2-lid.stl     cad/scad/robot-head-v2.scad
openscad -D 'render_mode="PRINT_CUP"'     -o cad/stl/head-v2-cup.stl     cad/scad/robot-head-v2.scad

# Torso / Head V1 (toggle show_base / show_lid / show_mockups inside the .scad file or via -D)
openscad -D 'show_base=true'  -D 'show_lid=false' -o cad/stl/rpi_robot_body.stl     cad/scad/robot-body-mecha.scad
openscad -D 'show_base=false' -D 'show_lid=true'  -o cad/stl/rpi_robot_body_top.stl cad/scad/robot-body-mecha.scad
```
