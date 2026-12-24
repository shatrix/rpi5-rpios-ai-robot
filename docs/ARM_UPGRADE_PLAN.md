# Shatrox Arm Upgrade Plan

Status: **planned / not implemented**  
Date: 2026-12-23

This document captures the current design direction for adding a simple arm and
two-finger gripper to the Shatrox RPi 5 robot. It is intentionally a first
prototype plan, not a full dual-arm manipulator.

## 1. Goal

Add one simple side-mounted 3-DOF arm with a wide-opening 2-finger gripper:

- Pick small objects from the floor.
- Lift and move them to a handover pose for a person.
- Keep the mechanism light, printable, and easy to integrate with the existing
  robot.
- Keep actuator control deterministic and independent of the LLM.

Initial target:

- 4 servos total: base yaw, shoulder pitch, elbow pitch, gripper open/close.
- Gripper opening: ~70-80 mm (90 mm only if stiffness/torque allow).
- Small-part payload: ~100-250 g.
- Pick from floor and lift to roughly 30-40 cm above the floor.
- No wrist roll/tilt in version 1.

## 2. Existing Body Arm Mounts (Important Discovery)

Inspected in `/home/shatrix/projects/rpi5_robot_openscad/`:

- `robot-body-mecha.scad` already has **arm mounts on both sides**
  (`enable_arm_mounts = true`).
- Mount geometry:
  - 48 mm round boss on each side
  - 4x M3 heat-set insert holes at 20 mm square spacing
  - 16 mm center hole for servo/rear wiring
  - Mount center: 30 mm above the body base
  - Body: 150 -> 190 mm wide, 151 -> 155 mm deep, 60 mm tall, 1.6 mm walls
  - Body side walls slope outward at `atan(20/60) = 18.43 deg`; the mounts are
    auto-tilted to match that wall angle
  - Existing body SCAD has 4x M3 heat-set inserts for the lid and bottom;
    the same insert approach is intended for the side arm mounts
- Chassis/base STL height: ~46.9 mm.
- Estimated arm pivot height above floor: ~77 mm.
- Robot overall height: roughly 24 cm; arm can realistically reach the floor
  and lift into a low handover height (~30-40 cm above floor).

### Consequence

**Do not redesign or reprint the main body shell** unless the physical printed
body was built without the side mounts. New printed parts only need to bolt to
one existing 48 mm / 4x M3 side boss.

Before printing arm parts, verify on the physical robot:

- Both side bosses are present.
- Four M3 heat-set inserts are installed on the chosen side.
- The 16 mm cable hole is clear.
- Arm bracket clears the wheels when swinging down/forward.
- Arm does not block the head camera or display.

Optional: design a matching blank cover for the unused opposite side mount.

## 3. Mechanical Design

### Joints (4 servos)

1. **Base yaw** - vertical axis; rotates arm from side toward front/center.
2. **Shoulder pitch** - raises/lowers upper arm.
3. **Elbow pitch** - extends/retracts forearm.
4. **Gripper** - one servo drives two mirrored fingers (geared parallel jaw).

### Link proposal

- Upper arm: ~110 mm pivot-to-pivot.
- Forearm: ~120 mm pivot-to-pivot.
- Gripper body/fingers: ~70-80 mm.
- Mount adapter matches existing 48 mm boss, 4x M3 at 20 mm spacing, and
  18.43 deg wall slope; cable passes through the 16 mm center hole.

### Servo selection

Recommended first build:

- Base, shoulder, elbow: **MG996R-class metal gear** (about 9-11 kg-cm at
  4.8-6V).
- Gripper: **MG996R** for a wider/stronger gripper, or **MG90S metal gear** if
  keeping the end effector light and objects are small.
- Suggested starter set: 3x MG996R + 1x MG996R (simpler one spare type), or
  3x MG996R + 1x MG90S to reduce tip mass.
- Avoid plastic-gear SG90 for arm joints.

### Print / build guidance

- PETG or PLA+ for structural arm parts; 4+ perimeters, 30-40% gyroid infill.
- Use bearings or pivot pins at shoulder/elbow so servo shafts do not carry
  radial arm loads.
- Add mechanical hard stops; calibrate safe angle limits.
- TPU or rubber finger pads for grip.
- Keep arm short/light; stow pose while robot drives.
- Check tipping with arm fully extended; keep arm near body center line when
  driving and consider placing BEC/controller on opposite side for balance.

## 4. Electronics and Power

Use a **separate PCA9685 at I2C address `0x41`**; leave the existing Waveshare
Motor HAT PCA9685 at `0x40` untouched.

```text
RPi 5 I2C1 (GPIO 2/3, 3.3V logic)
  |-- 0x40 Waveshare Motor HAT (existing drive motors)
  `-- 0x41 PCA9685 servo driver
        |-- CH0 base yaw
        |-- CH1 shoulder pitch
        |-- CH2 elbow pitch
        `-- CH3 gripper
```

Wiring:

- PCA9685 `VCC` -> Pi 3.3V
- PCA9685 `V+` -> 6V servo BEC output
- BEC GND + PCA9685 GND + Pi GND -> common ground
- Servo power only from BEC; never from Pi 5V rail
- Route servo cables through existing 16 mm side mount hole
- Close the `A0` address solder bridge on the PCA9685 for `0x41`
- Fuse battery-to-BEC positive lead; add power switch and 1000 uF capacitor
  across the servo rail

Power source:

- Use existing 7.2V motor battery as input to a 5A BEC/UBEC.
- Keep the Raspberry Pi on its existing USB power bank.
- Set BEC to 6.0V for MG996R/MG90S (supported range 4.8-6.6V).
- MG996R stall current is roughly 2A+ at 6V; four simultaneous stalls can
  exceed 8-10A.
- A 5A continuous / 15A peak BEC is workable with software ramping and limited
  simultaneous motion. Add 5A/7.5A fuse and use ~20AWG servo rail wire.

## 5. BOM and German Sources

Prices/stock change; verify before ordering. Approximate first-build cost:
**EUR 60-100** depending on servo quality, excluding filament/tools.

| Part | Suggested item | Approx. price | German / EU source |
|---|---|---:|---|
| Servo driver | PCA9685 16-channel board, address solder bridges | EUR 6.50 | BerryBase (Berlin) |
| Alternative driver | Adafruit PCA9685 / Waveshare servo HAT | EUR 15-19 | Reichelt, BerryBase |
| Arm servos | 3x MG996R metal gear | EUR 6-15 each | Eckstein (~EUR 5.94 Waveshare), BerryBase (~EUR 6.90), Roboter-Bausatz (Tower Pro ~EUR 14.95) |
| Gripper servo | 1x MG996R or 1x MG90S metal gear | EUR 3.50-15 | Eckstein, BerryBase, Reichelt |
| Servo power | Hobbywing BEC 5A V2-Air, 5/6/7.4V selectable, 5A cont / 15A peak | ~EUR 15 | Conrad, RC dealers |
| Budget BEC | Readytosky / UBEC 5V 5A | ~EUR 6-8 | fyft.de, Amazon.de |
| Fuse/switch/cap/wire | 5A blade fuse holder, toggle switch, 1000uF 16V cap, 20AWG wire, connectors | EUR 10-15 | Reichelt, BerryBase, Amazon.de |
| Hardware | M3x8/10/12 screws, M3 heat-set inserts, small bearings/pivot pins, TPU/rubber pads | EUR 10-15 | Reichelt, BerryBase, local hardware |
| Optional grip feedback | INA219/INA226 I2C current sensor | EUR 5-8 | BerryBase, Reichelt |
| Filament | PETG or PLA+ | existing / EUR 5-10 | local / Amazon.de |

Useful product references found during research:

- BerryBase 16-channel PCA9685 board, EUR 6.50:
  https://www.berrybase.de/en/berrybase-16-channel-pwm-servo-driver-board-pca9685-i2c-12bit-1.6khz-3.3-5v
- Eckstein Waveshare MG90S (~EUR 3.39) and MG996R (~EUR 5.94):
  https://eckstein-shop.de/Waveshare
- Roboter-Bausatz Tower Pro MG996R (~EUR 14.95):
  https://www.roboter-bausatz.de/p/tower-pro-mg996r-digitaler-servo-motor-mit-metallgetriebe-1800
- Conrad Hobbywing BEC 5A V2-Air (~EUR 14.99)
- Reichelt Adafruit PCA9685 (~EUR 15.80) / Raspberry Pi Servo HAT (~EUR 18.45)

### Optional future upgrade: serial bus servos

Feetech STS3215-C001 7.4V 19kg (~EUR 20-22 each at RobotShop EU / OpenELab /
Eckstein; 12V 30kg variant ~EUR 26-30):

- Daisy-chain half-duplex TTL bus.
- Reports position, load, current, temperature.
- Needs USB/UART half-duplex adapter and suitable 6-7.4V supply.
- Four servos + adapter ~EUR 110-150; more software work.
- Better long-term option for reliable closed-loop grip/force or dual arms.

Recommended path: start with PCA9685 + PWM servos; consider serial bus servos
only if stronger feedback/dual-arm needs emerge.

## 6. Open-Loop vs Feedback

- **Open-loop (version 1):** send PWM angle, assume servo reaches it. Cheap,
  simple, fast. Risk: gripper closes on air, slip, drift under load.
- **Semi-closed (recommended first upgrade):** keep PWM servos; add mechanical
  hard stops/homing and INA219 current sensor on servo supply to detect gripper
  stall/contact.
- **Closed-loop (future):** serial bus servos with encoder/load feedback, or
  limit switches/force sensors. More reliable for gripping and dual arms.

## 7. New 3D Printed Parts

Add to `/home/shatrix/projects/rpi5_robot_openscad` (do not change main body
unless physical mounts are missing):

1. `arm_mount_adapter.scad`
   - Matches 48 mm side boss and 4x M3 inserts at 20 mm spacing.
   - Compensates 18.43 deg side-wall slope.
   - Center opening for 16 mm cable hole.
   - Surface for base-yaw servo/bracket.
2. Base-yaw bracket
   - Vertical-axis servo mount; horn/adapter to shoulder bracket.
   - Clearance from body side and wheels.
3. Upper-arm link
   - Lightweight boxed ~110 mm beam; shoulder interface; bearing/pivot at elbow.
4. Forearm link
   - ~120 mm; elbow interface; gripper mounting flange.
5. Gripper assembly
   - `gripper_body`, mirrored gears or 4-bar linkage, `gripper_finger_left/right`,
     optional TPU pads.
   - One servo drives both fingers; target 70-80 mm opening.
6. Optional: matching blank cover for unused opposite side mount.
7. Optional: internal backing/reinforcement plate behind the 1.6 mm body wall
   if arm torque causes flex.

## 8. Software Integration Plan

Keep arm control deterministic and separate from the LLM (per local handbook
ADR-0002: deterministic control outside LLM loop).

### New runtime components in `rpi5-rpios-ai-robot`

- `python/arm_controller.py` + systemd service `shatrox-arm-control.service`
  - Owns PCA9685 at `0x41`.
  - Socket: `/run/ai-robot/arm-control.sock` (JSON).
  - Config: `/etc/arm-control/config.ini`.
  - Actions: `arm_home`, `arm_stow`, `arm_open`, `arm_close`, `arm_pose`,
    `pick_ground`, `handover`, `arm_stop`, `get_status`.
  - Clamp joint limits; ramp PWM; limit simultaneous joints; timeout; refuse
    commands while robot is driving.
- CLI `/usr/local/bin/arm` (similar to existing `explore`):
  - `arm open`, `arm close`, `arm home`, `arm stow`, `arm pick`,
    `arm handover`.
- Emergency stop integration:
  - K1 / voice stop / double-clap / `STOP_MOTION` must stop arm motion and
    cancel active arm sequence.
  - Define safe behavior for gripper (hold current pose if holding an object;
    open only on explicit release command).
- Motion interlock:
  - Arm must be in `stow` before `explore`/motor motion, or arm commands refused
    while `motion.json` is non-stopped.
- LLM tools later:
  - High-level tools only: `arm_open`, `arm_close`, `arm_home`,
    `arm_pick_ground`, `arm_handover`.
  - Never expose raw PWM/angles to the LLM.

### Scripted first pick/handover flow

1. `pick_ground`: open -> lower to calibrated ground pose -> close -> lift to
   carry pose.
2. `handover`: raise to calibrated handover pose -> hold -> wait for operator
   -> open on command.
3. `stow`: return to compact transport pose.

Use camera/VLM only for coarse confirmation or object localization later; do
not put 5-second vision inference in the servo loop.

## 9. Phased Build Plan

### Phase 1 - Bench proof
- Buy PCA9685 (0x41), BEC, 4 servos, fuse/cap/wires.
- Test servo angles, current draw, BEC stability, emergency stop.
- Implement/test arm controller one servo at a time.

### Phase 2 - Print and mount arm
- Add arm OpenSCAD files to `rpi5_robot_openscad`.
- Print/assemble mount adapter, links, gripper; test stiffness, wheel/camera
  clearance, balance.
- Calibrate joint min/max angles and pick/handover/stow poses.

### Phase 3 - Integrate robot
- Install arm service/CLI/config in `rpi5-rpios-ai-robot`.
- Add emergency-stop interlock and arm-stow-while-driving rule.
- Add voice/LLM high-level tools and docs/tests.

### Phase 4 - Improve reliability
- Add INA219/current sensing or limit switches for grip detection.
- Tune current/stall thresholds.
- Optionally upgrade to Feetech STS3215 serial bus servos for true closed-loop
  feedback.

## 10. Open Decisions

1. Confirm physical body already has side arm mount bosses and M3 inserts.
2. Confirm target handover height and object size/weight.
3. Choose gripper servo: MG996R for wider/stronger grip, or MG90S for lighter
   tip mass.
4. Decide whether semi-closed grip feedback (INA219) is included in first build
   or added in Phase 4.
5. Choose servo quality/source: budget Waveshare/Eckstein vs genuine Tower Pro
   from Roboter-Bausatz.
