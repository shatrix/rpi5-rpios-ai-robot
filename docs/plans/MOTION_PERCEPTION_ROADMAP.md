# Motion, Obstacle Avoidance, and World-Awareness Roadmap

Status: **Tier 1 complete and floor-validated on live Pi 5 (Phase A1 floor-validated 2026-12-29; Phase A2 30-min soak & rollback validated 2026-12-29; Phase A3 floor-validated at 11.2-12.0 Hz 2026-12-30; Phase A3b Gate 1 desk/coexistence/rollback 2026-12-29 + Gate 2 floor run & visual stall escape floor-validated 2026-12-30); Tiers 2-3 planned / not implemented**
Date: 2026-12-27 (updated 2026-12-30 with Phase A3 / A3b Gate 2 and post-floor live verification)
Target hardware: Raspberry Pi 5 (4 GB RAM, `aarch64`), Waveshare Motor Driver HAT (`PCA9685` @ `0x40` + `TB6612FNG`), 4x DC motors with 48 mm Mecanum wheels (wired as 2 parallel differential channels), 2x 3.3 V `HC-SR04-P` ultrasonic sensors, Raspberry Pi Camera Module 3 (`IMX708`, CSI-2; Head V2.3 mounts it rotated 180 deg vs Head V1, default software rotation 0 via `[camera] rotation_180 = false`).

Related docs:
- [Hardware Connections](../HARDWARE_CONNECTIONS.md)
- [Vision Navigation Plan](VISION_NAVIGATION_PLAN.md) and [Results](../results/VISION_NAVIGATION_RESULTS.md)
- [Arm Upgrade Plan](ARM_UPGRADE_PLAN.md) (I2C1 address coordination)
- [Voice Architecture](../VOICE_ARCHITECTURE.md)

---

## 1. Pre-Phase-A1 Stack Audit (Baseline Limitations)

Baseline audit recorded before Phase A1 (`python/motor_controller.py`, `python/system_tools.py`, `python/camera_lease.py`, `docs/HARDWARE_CONNECTIONS.md`):

### 1.1 Movement and Actuation
- **50 Hz PWM on brushed DC motors:** `motor_controller.py` sets `pca.setPWMFreq(50)` (servo default). The `TB6612FNG` supports up to 100 kHz PWM and the `PCA9685` supports up to ~1526 Hz. Running DC motors at 50 Hz causes audible buzz, low-speed cogging/torque ripple, and forces a high `MIN_MOTOR_THRESHOLD = 60` stall floor.
- **Discrete 4-direction commands, no velocity mixing:** `hold_drive` and voice motion commands only drive `forward`, `backward`, `left`, or `right` at equal magnitude. There is no continuous `(linear_v, angular_w)` differential mixer (ROS `Twist` style), so neither the Android analog stick nor obstacle avoidance can steer in smooth arcs.
- **Step-function PWM (no motion profiling):** Motor commands jump `0 -> speed -> 0` instantaneously with coast stop (`AIN1=0, AIN2=0`). On a top-heavy chassis (especially with a future ~200 g USB speakerphone crown in Head V2), abrupt torque steps cause chassis pitch, wheel slip on tile/rug transitions, and inconsistent turns.
- **Purely open-loop kinematics:** Turns are timed (`MECANUM_TURN_DURATION_90DEG = 0.70` s at 100%, recalibrated from `0.65` s in Phase A1) and straight driving relies on fixed `LEFT_SPEED_COMPENSATION = 1.2`. As the 7.2 V / 2S LiPo motor pack discharges or floor friction changes, heading drift and turn angle error grow.
- **No stall or stuck detection:** If a wheel catches on a rug edge, cable, or chair leg outside the ultrasonic cones, `explore_mode` continues driving indefinitely.

### 1.2 Obstacle Detection and Avoidance
- **Binary stop-backup-turn reflex:** Dual `HC-SR04-P` sensors ping sequentially (`INTER_SENSOR_DELAY = 0.05`, `SENSOR_READ_INTERVAL = 0.05` -> ~8-10 Hz cycle) with `OBSTACLE_CONFIRM_COUNT = 2` (~220-260 ms reaction latency) and a single hard `OBSTACLE_DISTANCE_CM = 20` threshold. Triggering avoidance stops dead, waits 0.2 s, reverses blindly for 1.0 s (no rear sensor), turns a fixed 90 deg, and pauses 0.5 s.
- **Ultrasonic physics blind spots:** Narrow ~15-30 deg cones miss narrow chair/table legs, low cables/shoes, angled glossy walls (specular reflection), and soft fabric/curtains (acoustic absorption).
- **No proportional slow-down envelope:** The robot drives at full speed until `< 20 cm`, then abruptly stops.
- **Forward-only guard:** Avoidance only runs when `is_moving_forward` or `explore_mode` is active; reversing and spinning in tight spaces have zero obstacle protection.

### 1.3 World Awareness and Perception
- **VLM used as a closed-loop tracker:** `vision_come_here` and `vision_search_object` spawn `rpicam-still` per step (~270-550 ms) and query local `Qwen3.5-0.8B` (~2.1-2.5 s cold) -> **~0.35 Hz control rate**. Person following and object search therefore behave as slow turn-pause-think cycles instead of fluid tracking.
- **Single-owner camera contention:** `camera_lease.py` forces `rpicam-vid` (Android live FPV) and `rpicam-still` (AI vision/navigation/diagnostics) to preempt each other and restart `libcamera` repeatedly, paying startup and AE/AWB convergence penalties every time.
- **Stateless perception (no world memory):** Observations from camera queries, searches, and obstacle events are discarded immediately; the robot cannot answer "did you see my keys?" or remember recent room context.

---

## 2. Industry Standards and Frameworks Comparison

| Approach / Standard | Capabilities | Fit for RPi 5 (4 GB) + Current Stack | Decision |
|---|---|---|---|
| **ROS 2 (Jazzy) + Nav2 + `ros2_control`** | Standard `/cmd_vel`, `/odom`, `/scan`, Behavior Trees, DWA/MPPI local planners, costmaps, SLAM Toolbox, RViz. | Pi 5 CPU can run it, but there are no wheel encoders or LiDAR yet, and `llama-server` already uses ~1.5-1.6 GB RSS on a 4 GB board. DDS + Nav2 + SLAM + VLM creates tight RAM pressure and heavy YAML/TF boilerplate to fake `/odom` and `/scan`. | **Defer (Tier 3 only).** Adopt only if adding 2D LiDAR + encoders + sufficient RAM for room-scale SLAM. |
| **Layered Lightweight Python + Behavior Trees (`py_trees` or clean state machines)** | Clean robotics separation: Fast Reflex Layer (20-50 Hz) -> Reactive Local Navigator (10-20 Hz) -> Slow Cognitive Layer (0.3-1 Hz). | Minimal RAM (< 100 MB), native fit for existing systemd services, Unix sockets, `robot_ipc.py`, and pytest suite. Zero DDS overhead. | **Adopt.** Borrow ROS conventions (`Twist(v, w)`, sensor fusion, BT states) without ROS 2 runtime overhead. |
| **Two-Speed Edge Vision (ONNX System 1 + VLM System 2)** | Fast local CV (`YOLO11n` ONNX `320x320` on already-installed `onnxruntime`: ~22 FPS on Pi 5 CPU, `94-98 MiB` RSS) handles continuous tracking; `Qwen3.5-0.8B` VLM runs only for open-vocabulary reasoning and Q&A. | Fits 4 GB RAM (`~98 MiB` while active, unloaded on idle; zero new packages using existing `onnxruntime`). Uses existing Camera Module 3. | **Adopt (Tier 1, ONNX Runtime chosen).** Largest software jump in real-time awareness. |
| **Local Reactive Planners (APF / Speed-Shaping / VFH / DWA)** | Proportional speed-shaping + Artificial Potential Fields (APF) smoothly arc around obstacles in `(v, w)` space; Vector Field Histogram (VFH) picks the widest clear polar valley from multi-zone ToF or depth columns. | APF/speed-shaping works immediately on dual HC-SR04-P; VFH shines with an 8x8 ToF array (`VL53L8CX`) or monocular depth strip. | **Adopt (Tier 1 APF -> Tier 2 VFH).** Replaces binary stop-backup-turn. |
| **Persistent Camera Hub (`picamera2`) vs Subprocess `rpicam-*`** | Single `libcamera` owner serving dual streams (main JPEG for FPV/VLM + lores RGB for CV) from warm buffers in `< 30 ms` with converged AE/AWB. | Eliminates `camera_lease.py` preemption pauses and `rpicam-still` startup latency. | **Adopt (Tier 1).** Core prerequisite for smooth FPV + CV. |

---

## 3. Target Three-Layer Architecture

```mermaid
flowchart TD
    subgraph L3["Layer 3: Cognitive & Memory (0.3-1 Hz)"]
        CHAT["ai-chatbot.py + Qwen3.5-0.8B VLM<br/>Voice Q&A, open-vocab search, high-level goals"]
        WM["World State Memory<br/>/run/ai-robot/world_state.json<br/>Recent objects, people, obstacles, heading"]
        CHAT <--> WM
    end

    subgraph L2["Layer 2: Reactive Perception & Local Nav (10-20 Hz)"]
        CAM["shatrox-camera (picamera2 hub)<br/>Main JPEG (FPV/VLM) + Lores RGB (CV)"]
        CV["On-Demand ONNX Perception<br/>YOLO11n tracking (fast_vision.py)"]
        DEPTH["Phase A3b On-Demand Depth Worker<br/>depth_clearance.py (explore_mode only)<br/>Depth Anything V2 Small ONNX 168x126"]
        NAV["Reactive Local Navigator<br/>Visual servoing + APF/VFH steering<br/>+ TTL visual clearance hints"]
        CAM --> CV
        CAM -->|"snapshot_lores RGB24"| DEPTH
        CV --> NAV
        CV --> WM
        CHAT -->|"spawn/terminate on explore flag"| DEPTH
        DEPTH -->|"set_visual_hint (TTL, explore only)"| MC
        CAM -->|"MJPEG stream"| API["robot_api.py (Android FPV)"]
        CAM -->|"Still snapshot"| CHAT
    end

    subgraph L1["Layer 1: Fast Reflex & Motion Control (20-50 Hz)"]
        MC["motor_controller.py (ML-free)<br/>Twist(v, w) mixer + trapezoidal ramping<br/>1000 Hz PCA9685 PWM + E-stop short-brake<br/>ultrasonic under 20 cm, stop/K1/power always win"]
        SENS["Distance & Inertial Sensors<br/>Tier 1: Dual HC-SR04-P (median filtered)<br/>Tier 2: VL53L8CX ToF + IMU + INA219"]
        SENS --> MC
        SENS --> NAV
        NAV -->|"drive_twist(v, w, ttl)"| MC
        API -->|"Android analog Twist"| MC
        MC -->|"motion.json (explore flag)"| QML["QML Face + Stop Controls"]
        MC -->|"motion.json explore flag"| CHAT
    end
```

---

## 4. Tier 1: Software-Only Upgrades (EUR 0, Current Hardware)

All Tier 1 work runs on the existing RPi 5 (4 GB) hardware with zero physical changes. Every user-visible behavior must keep a config flag and one-step rollback.

### 4.1 Phase A1: Smooth Motion Controller and Continuous `Twist(v, w)`
- **High-frequency PCA9685 PWM:**
  - Raise `pca.setPWMFreq()` from `50 Hz` to `1000 Hz` (configurable `[motors] pwm_freq_hz` in `/etc/motor-control/config.ini`, rollback to `50`).
  - Re-measure `MIN_MOTOR_THRESHOLD` on tile and rug (expected to drop well below `60`, improving low-speed precision and reducing audible buzz).
- **30 Hz Ramped Control Loop:**
  - Replace direct PWM writes with a target `(left_target, right_target)` state updated by a 30 Hz slew-rate limiter (trapezoidal accel/decel ramp).
  - Use soft ramp-down for normal stops and active `TB6612FNG` short-brake (`AIN1=1, AIN2=1` / `BIN1=1, BIN2=1`) exclusively for emergency stops (`stop`, obstacle hard cutoff, `STOP_MOTION`, K1).
- **Continuous Differential Velocity Mixer (`drive_twist`):**
  - Add JSON socket action `drive_twist`: `{"action": "drive_twist", "linear": -1.0..1.0, "angular": -1.0..1.0, "ttl": 0.2..1.0}`.
  - Mix `ch_left = linear + angular` and `ch_right = linear - angular` (normalized when `max(|L|, |R|) > 1.0`, matching verified chassis turn polarity where `angular > 0` = turn left/CCW) with existing left-side compensation and dead-man TTL watchdog.
  - Keep existing `hold_drive` and timed `move_*`/`turn_*` actions backward compatible.
  - Wire the Android companion app's analog stick (in `Drive` tab) to send continuous `linear`/`angular` values via `POST /api/v1/control/motion` (negotiated via `/api/v1/info` capability `twist_drive: true`).

### 4.2 Phase A1b: Fluid Reactive Obstacle Avoidance (APF + Speed-Shaping)
- **Median range filtering:** Maintain a 3-sample sliding median per ultrasonic sensor to reject single-echo glitches without doubling hard-stop latency.
- **Three-zone safety envelope (configurable in `/etc/motor-control/config.ini`):**
  - **Clear (`> 60 cm`):** Full commanded speed.
  - **Caution (`25-60 cm`):** Scale forward linear speed proportionally to clearance (`v_scale = (d - stop_cm) / (caution_cm - stop_cm)`) and apply an APF repulsive angular bias away from the closer side (`w_repulse = k_repulse * (1/d_left - 1/d_right)`), allowing smooth swerving around furniture during `explore_mode` without stopping.
  - **Danger (`< stop_cm`, speed-scaled from `20 cm` base):** Immediate short-brake stop. In `backup_and_turn` / `explore_mode`, back up briefly only if needed, turn toward the side with higher recent clearance, and escalate turn angle (135-180 deg) if blocked twice within 4 seconds to escape corners cleanly.

### 4.3 Phase A2: Persistent Camera Hub (`picamera2`)
- Introduce a single camera owner (`shatrox-camera` service or managed shared hub) using `picamera2` on CSI-2 (orientation via `[camera] rotation_180`: false/0 deg default for Head V2.3; true/180 deg restores legacy Head V1):
  - **Main stream (`640x480` or profile-selected):** Encoded JPEG frames for `robot_api.py` MJPEG FPV and high-clarity VLM snapshots.
  - **Lores stream (`320x240` RGB888):** Served over `/run/ai-robot/camera-hub.sock` as raw RGB24 snapshots (`snapshot_lores`, ~1-2 ms warm on Pi 5) for real-time CV consumers with converged AE/AWB.
- Support idle auto-sleep or on-demand wake so the camera pipeline uses zero CPU/power when neither FPV, CV navigation, nor VLM capture is active, while staying continuously warm during active sessions.
- Keep `camera_lease.py` + `rpicam-still` fallback behind a config flag until the hub passes soak and `verify-robot.sh` gates.
- **Live Pi 5 validation (2026-12-29):** `shatrox-camera.service` (`Picamera2Backend`, full-FoV `2304x1296` IMX708 sensor mode, dual hardware PiSP `640x480` main + `320x240` lores `RGB888`, 180-deg flip used for legacy Head V1 camera orientation; Head V2.3 default is 0 deg via `rotation_180=false`) passed `verify-robot.sh` (`PASS=21 WARN=0 FAIL=0`, `MemAvailable=2328 MiB`). Live HTTPS `/api/v1/camera/stream` profile rates verified (`low` `5.00 fps` `320x240`, `medium` `8.00-8.06 fps` `480x360`, `high` `10.00 fps` `640x480`) and live rollback (`hub_enabled=false` + step 08 -> `shatrox-camera` exits cleanly `result=success`, legacy `rpicam-vid`/`rpicam-still` stream + `verify-robot.sh` `PASS=20 WARN=0 FAIL=0`, zero orphan `rpicam-vid` -> restore `PASS=21 WARN=0 FAIL=0`) verified.
- **30-minute continuous soak on Pi 5 (2026-12-29):** `1771.1 s` across 6x 5-min cycles (`medium`/`high`/`low` streaming + concurrent capture bursts every 15 s + 20 s idle auto-sleep checks): **`13,446`** MJPEG frames delivered (`0` stream errors, `0` mid-stream restarts, `0` journal WARN/ERR, exact `8.00`/`10.00`/`5.00 fps`), **`336/336`** concurrent warm captures succeeded (`112` VLM `336x252` p50 `10.8 ms` / max `11.8 ms`, `112` nav `224x168` p50 `4.0 ms` / max `5.2 ms`, `112` lores `320x240` RGB24 p50 `2.0 ms` / max `3.2 ms`), **`6/6`** idle auto-sleep cycles verified, `shatrox-camera` RSS `83.5 -> 86.6 MiB` (`+3.1 MiB` across 6 open/close cycles; `0.0 MiB` intra-cycle drift), `shatrox-api` RSS `48.3 -> 48.8 MiB`, `MemAvailable` min `2222.3 MiB`, SoC temp `39.7-43.0 C`, `throttled=0x0`.

### 4.4 Phase A3: Two-Speed Edge Vision and Rolling World Memory
- **System 1 Fast Tracking (`YOLO11n` via `onnxruntime`, `python/fast_vision.py`):**
  - Uses the already-installed `onnxruntime` CPU runtime (`yolo11n_320.onnx`, `10.1 MB`, SHA-256 verified by step 09 to `/usr/share/yolo-models/yolo11n_320.onnx`, zero new pip/apt packages). Measured on Pi 5 alongside `llama-server`: **`42.2 ms` inference (`23.7 FPS`), `46.2 ms` e2e (`21.6 FPS`), `97.9 MiB` peak RSS (`2252 MiB MemAvailable`), `47.4 C`**.
  - Runs on-demand during `come here` / `follow me` and `find <COCO object>` over `camera_hub` `320x240` lores RGB24 frames (native zero-resize 40 px letterbox into `320x320`), unloading the ONNX session explicitly on completion/cancel for zero idle RSS.
  - **Visual servoing for `come here` / `follow me`:** Computes normalized horizontal bounding-box error `x_err in [-1, 1]` -> sends continuous `drive_twist(linear, angular = -Kp * x_err)` at ~12 Hz; slows down smoothly as bounding-box height grows or ultrasonic distance approaches `stop_distance_cm`.
  - **Hybrid search for `find <item>`:** Maps spoken aliases to 80 COCO classes (`resolve_coco_label`) for a zero-blur 8-position 45-degree step-and-peek scan (~5 s full 360 deg, 3 sharp frames per position, 2-hit confirmation, checking last-known `world_state` side first, exact heading restore on miss); open-vocabulary items (e.g., `keys`, `wallet`, `soldering iron`) or `[vision_nav] fast_tracker_enabled = false` escalate/fall back cleanly to `Qwen3.5-0.8B` VLM.
  - **Safety budgets:** Gated on SoC temp `< 70 C` and `MemAvailable >= 400 MiB`.
- **Phase A3b On-Demand Visual Clearance Explorer (`Depth Anything V2 Small`, Gate 1 + Gate 2 + visual stall escape floor-validated):**
  - Implemented `python/depth_clearance.py` worker + `ai-chatbot.py` manager + TTL-guarded `set_visual_hint` path in `motor_controller.py`; feature flag `[visual_explore] enabled = true` (template) / `false` code fallback, one-step rollback.
  - Added strided-grid frame-to-frame luma MAD visual stall detection (`stall_mad_threshold=3.2`, `stall_seconds=2.5`) + `_perform_visual_stall_escape` (0.9 s backup + ~112 deg turn) for head/chassis snags above the ultrasonic beams (such as chair crossbars); floor-validated (`mad=0.63` -> `0.9 s` backup + `0.88 s` right turn escape).
  - **On-demand process isolation:** `ai-chatbot.run()` starts a 0.5 s `ExploreVisionManager` poll thread; when `motion.json["explore"]` becomes true it spawns exactly one short-lived `depth_clearance.py` subprocess (`nice +10`, `3` ONNX intra-op threads, `168x126` patch-14-aligned `uint8` model at `/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx`, SHA-256 `fcf51f1b...47f20d`, 27,258,801 bytes, downloaded by step 09). Explore end/disable/shutdown terminates the worker (~0.5 s poll; zero idle process/RAM and no audio GIL contention); crashed workers back off 5 s doubling to 30 s; no 11th systemd service.
  - **Camera hub only:** worker reads `camera_hub` `snapshot_lores` `320x240` RGB24 frames (never CSI); gated on SoC `<70 C` / `MemAvailable >=400 MiB` every 3 s; exits safely on budget failure, missing model/script, repeated camera/inference failures, or `ignored/not_exploring` (continues on `ignored/avoidance`).
  - **Hint math:** 8 horizon inverse-depth columns normalized by near-floor reference band, EMA `0.45`, deadband `0.12`, slew cap `0.28`, 4-frame full-center block confirm; degenerate/dark/non-finite input yields neutral `steer=0`, `speed_scale=0.7`, `blocked=false`; confirmed full block (`speed_scale=0.25`, `steer=+-0.85`) triggers a controlled `~0.75*90 deg` valley turn toward the clearer side.
  - **Layer-1 safety:** `motor_controller.py` stays ML-free and accepts `set_visual_hint` only while `explore_mode` is true and avoidance is not active; rejects non-boolean/non-finite/non-numeric values, clamps `steer [-1,1]`, `speed_scale [0.25,1.0]`, `ttl [0.2,1.0]` s, expires hints, and clears on stop/explore_start/explore_stop/avoidance/shutdown/power. Ultrasonic `<20 cm` avoidance, K1/voice/API stop, `explore_stop`, shutdown, and power paths always win; hints blend into explore APF steering/speed or short valley turns only in explore.
  - **Gate 1 live Pi 5 validation (2026-12-29, zero motor motion):** model SHA-256 verified; worker loop 36 hints p50 interval `113.0 ms` (`8.85 Hz`), p95 `127.8 ms`, max `157.1 ms`, VmHWM `133.3 MiB`, exited cleanly on explore flag clear; MemAvailable `2235.7 -> 2097.2 -> 2200.9 MiB`, temp `42.5 -> 48.5 -> 48.0 C`, `throttled=0x0`, swap free `2048 MiB` constant, concurrent llama-server request succeeded (`3199.8 ms`, RSS `1526.4 MiB` unchanged). Manager spawned in `204.1 ms`, terminated in `576.2 ms` after explore flag clear, motor `explore_mode`/`visual_hint_active` stayed false; `[visual_explore] enabled=false` rollback preserved by step 08 and blocked worker spawn; restore `enabled=true` restarted manager. Multi-scene real ONNX check produced expected steer sign (`left_wall -0.28`, `right_wall +0.28`, open floor `speed_scale 0.969`), warm inference `87.1-92.0 ms`, cold load `337.8 ms`. Full evidence: [VISUAL_CLEARANCE_RESULTS.md](../results/VISUAL_CLEARANCE_RESULTS.md).
  - **Gate 2 live Pi 5 floor validation (2026-12-30, battery on hardwood floor):** `239.87 s` / `959` telemetry samples across multi-session explore (`745` explore samples, `745/745` 1:1 worker lifecycle, `max_pids=1`, `0` idle after stop), `511` visual-hint samples vs `228` ultrasonic `<20 cm` override samples, peak worker RSS `135.5 MiB`, min `MemAvailable` `2288.0 MiB`, `0 MiB` swap used, max SoC temp `45.8 C`, `throttled=0x0`, and `<1 s` K1/`STOP_MOTION` motor + worker teardown. Tier 2 `VL53L8CX` 8x8 ToF + IMU remain the planned hardware path for metric clearance, cliff sensing, and closed-loop heading.
- **Rolling World State Memory (`/run/ai-robot/world_state.json`, `python/world_state.py`):**
  - Written atomically via `robot_ipc.write_json_atomic` (`flock` + `mkstemp`/`os.replace`) whenever camera scenes, fast detections, searches, or obstacles occur: bounded ring (default 20 entries, 5 s coalescing, TTL 10 min) of `{ts, kind, label, side, confidence, approx_distance_cm, summary}` plus `last_scene` and `last_obstacle`.
  - Injects a compact summary (`<= 360` chars) into `ai-chatbot.py` system prompt only when `is_spatial_recall_question()` matches ("did you see my mug?", "what is around you?", "what blocked you?"), keeping normal chat prompt tokens untouched.
  - Privacy rule: stays in RAM (`/run/ai-robot/`), never logged to disk telemetry when `include_text=false`; rollback via `[world_state] enabled = false`.
- **Live Pi 5 desk validation (2026-12-29, zero motor motion):** `verify-robot.sh` **PASS=21 WARN=0 FAIL=0** (`MemAvailable=2351 MiB`), `/usr/share/yolo-models/yolo11n_320.onnx` SHA-256 verified by step 09. Cold ONNX load + first live detection measured **`80.0 ms`** (`person` `0.909` `center`); warm closed-loop (`camera_hub` lores grab + zero-resize letterbox + ORT + NMS + `compute_approach_twist`) measured **`44.6 ms` p50 (`22.4 Hz`), `51.5 ms` p95**, `93.9 MiB` loaded -> `76.2 MiB` unloaded (`MemAvailable=2264.6 MiB`, SoC `48.0 C`, `throttled=0x0`). Live `/run/ai-robot/world_state.json` atomic write and recall formatting verified. Subsequent live floor testing of `come here` / `find <item>` is recorded in the Phase A3/A3b floor validation sections above.

---

## 5. Tier 2: High-ROI Hardware Pack (~EUR 35-55, Zero ROS Rewrite)

These three compact modules solve physical sensing gaps that software alone cannot eliminate and pair cleanly with the [`cad/scad/robot-head-v2.scad`](../../cad/scad/robot-head-v2.scad) redesign.

### 5.1 Sensor Selection and Trade-offs

| Sensor | Approx. Cost | Bus on RPi 5 | Key Capability Added | Pitfalls to Avoid |
|---|---|---|---|---|
| **IMU: `ICM-42688-P`** (I2C1) **or `BNO085`** (UART-RVC / USB) | EUR 12-22 | I2C1 (`0x68`/`0x69`) for `ICM-42688-P`; UART or USB-serial for `BNO085` | **Closed-loop PID heading hold** (straight driving without manual left compensation), **exact yaw turns** (45/90/180 deg regardless of battery or rug), **wheel-stuck / stall detection** (PWM active + zero gyro/accel motion -> auto-unstick), **tip-over / pick-up safety stop**. | **Do NOT wire `BNO085` over Raspberry Pi I2C** (Linux I2C clock-stretching bugs freeze the bus). Skip legacy `MPU6050` (high thermal yaw drift). |
| **8x8 Multi-Zone ToF: `ST VL53L8CX`** (or `VL53L5CX`) | EUR 18-25 | I2C1 (`0x29`, 3.3 V, 4 wires) | **64-zone (8x8) 65 deg depth map at 15-60 Hz up to 4 m**. Detects thin chair legs, angled walls, low clutter, AND downward **stair/cliff drop-off** (bottom rows). Drives real **VFH polar histogram** swerving. | Needs firmware blob init at startup (handled by ST ULD / Python driver). Keep front chin window clear of IR reflections from enclosure walls. |
| **Battery Monitor: `INA219` or `INA226`** | EUR 4-8 | I2C1 (`0x44` or `0x45`, inline on 7.2 V Motor HAT VIN) | **Battery-compensated PWM** (scales duty cycle by `V_nominal / V_measured` so speed and turns stay consistent across discharge), **real motor battery %/voltage/current** in Pulse diagnostics and Android app, **motor over-current stall detection**. | Do **not** set address to `0x40` (Motor HAT) or `0x41` (reserved for future Arm PCA9685). |

### 5.2 Planned I2C1 Address Map (Conflict-Free)

```text
RPi 5 I2C1 (GPIO 2 SDA / GPIO 3 SCL, 3.3 V)
  |-- 0x29  ST VL53L8CX / VL53L5CX (front 8x8 ToF depth + cliff)   [Tier 2]
  |-- 0x40  Waveshare Motor Driver HAT PCA9685 (existing)          [Active]
  |-- 0x41  Arm Servo PCA9685 (reserved by ARM_UPGRADE_PLAN.md)    [Planned]
  |-- 0x44  INA219 / INA226 (Motor battery voltage & current)      [Tier 2]
  `-- 0x68  ICM-42688-P IMU (if I2C IMU chosen; else BNO085 UART)  [Tier 2]
```

### 5.3 Head V2 Mechanical Coordination (`cad/scad/robot-head-v2.scad`)
When finalizing `robot-head-v2.scad`:
- Reserve a small front-chin pocket (below or beside Camera Module 3, clear 65 deg cone, zero overhang lip) for a `VL53L8CX` breakout (`~20 x 20 mm`).
- Reserve a flat, rigid internal mounting boss on the base/tray near the chassis centerline for an IMU (aligned cleanly with robot X/Y/Z axes, away from speaker magnet and high-current motor leads).
- Leave routing room near the motor-battery entry teardrop for an inline `INA219`/`INA226` sensor.

---

## 6. Tier 3: Full Room Mapping and Global Navigation (~EUR 80-150+)

- **Stack:** 360 deg DTOF 2D LiDAR (`RPLIDAR C1` ~EUR 65-80 or `LD19` ~EUR 30-75 over USB/UART) + wheel encoders (via dedicated MCU like RP2040/ESP32) + **ROS 2 Jazzy + SLAM Toolbox + Nav2**.
- **Unlocks:** Persistent metric room maps, named rooms ("go to the kitchen"), global path planning around doorways/hallways, and return-to-dock.
- **Trade-offs:**
  - Spinning LiDAR requires an unobstructed 360 deg horizontal plane, competing directly with the Head V2 top-mounted USB speakerphone crown.
  - Requires replacing or upgrading the 2-channel parallel DC motors to encoder-equipped motors + microcontroller odometry bridge.
  - Running DDS + SLAM + Nav2 alongside local `llama-server` (~1.55 GB RSS) is tight on 4 GB RAM; best paired with an 8 GB Pi 5 or LAN LLM offloading.

---

## 7. Recommended Phased Execution Order and Verification Gates

| Phase | Scope | Verification Gate on Real Pi 5 | Rollback |
|---|---|---|---|
| **A1** | `motor_controller.py` 1000 Hz PWM + 30 Hz ramping + `drive_twist(v, w)` + 3-zone APF avoidance + Android analog `Twist` | Floor test (tile + rug): smooth low-speed start, accurate stop-on-TTL, smooth arc around obstacle, `pytest` + `verify-robot.sh --with-motion` (`FAIL=0`) | `[motors] pwm_freq_hz = 50`, `[avoidance] apf_enabled = false`, `hold_drive` fallback |
| **A2** | Persistent `picamera2` camera hub serving FPV + snapshots + CV frames | Simultaneous Android MJPEG stream + VLM capture with 0 stream restarts, `< 50 ms` frame grab, live rollback check, 30-min soak with flat RSS and `throttled=0x0` | `[camera] hub_enabled = false` + `sudo systemctl disable --now shatrox-camera` + restart `ai-chatbot` & `shatrox-api` (or rerun step 08) |
| **A3** | On-demand `YOLO11n` ONNX visual servoing (`come here`/`find`) + `/run/ai-robot/world_state.json` + deterministic spatial awareness | Full-loop `come here` rate >= 10 Hz on floor, `find` COCO/open-vocab + cancel + obstacle tests, `MemAvailable >= 400 MiB`, temp `< 70 C`, zero idle RSS impact | `[vision_nav] fast_tracker_enabled = false`, `[world_state] enabled = false` |
| **A3b** | On-demand explore-mode `Depth Anything V2 Small` subprocess (`depth_clearance.py`) + 0.5 s manager + TTL/clamped `set_visual_hint` + 4-frame valley turn + visual stall escape | Gate 1 (2026-12-29) + Gate 2 floor & re-test (2026-12-30): `745/745` 1:1 worker lifecycle, `511` hints / `228` sonar overrides, `135.5 MiB` peak RSS, `2288 MiB` min RAM, `45.8 C` max, `throttled=0x0`, `<1 s` K1/STOP teardown, live chair-bar stall escape (`mad=0.63`) | `[visual_explore] enabled = false` (+ restart) |
| **B1** | `INA219`/`INA226` battery monitor + battery-compensated PWM + Pulse/Android battery telemetry | Verified voltage/current readout vs multimeter, turn consistency at 8.2 V vs 7.0 V | Optional auto-detect on I2C1 `0x44` |
| **B2** | IMU (`ICM-42688-P` I2C1 or `BNO085` UART-RVC) + PID heading hold + exact turns + stuck/tip stop | 90 deg turn error <= +/-5 deg across tile/rug; 2 m straight drift <= 5 cm; rug-snag auto-unstick | `[imu] enabled = false` (falls back to timed turns + fixed compensation) |
| **B3** | `VL53L8CX` 8x8 ToF + VFH polar histogram + cliff/stair stop | Detects thin chair leg and table edge reliably at >= 15 Hz; stops before stair drop-off | `[tof] enabled = false` (falls back to dual HC-SR04-P) |

---

## 8. Pre-Implementation Bench Checks (Run Before Phase A1/A3)

1. **PCA9685 1000 Hz floor test:** Test `setPWMFreq(1000)` and `setPWMFreq(1500)` on the live robot to confirm `TB6612FNG` thermal behavior and measure the new `MIN_MOTOR_THRESHOLD` on both tile and rug.
2. **ONNX memory & FPS coexistence check (completed 2026-12-29):** Benchmarked `yolo11n_320.onnx` (`42.2 ms` inf / `21.6 fps` e2e, `97.9 MiB` HWM, `47.4 C`), `yolo11n_480.onnx` (`9.4 fps`, `150.7 MiB`), and `yolov10n` (`4.9 fps` fp32 / `4.4 fps` uint8) on Pi 5 `onnxruntime 1.32.0` **while `llama-server` was loaded**; `yolo11n_320.onnx` selected (zero new packages).
3. **`picamera2` idle vs active overhead check:** Measure RSS and CPU% of a persistent `picamera2` daemon when streaming vs idle-stopped on Debian 13 (`libcamera`).
4. **Phase A3b ONNX depth gate check (Gate 1 passed 2026-12-29, Gate 2 floor + re-test passed 2026-12-30):** `/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx` SHA-256 verified; desk worker loop `p50 113.0 ms` / `p95 127.8 ms` (`8.85 Hz`), live 4-min floor run `745/745` 1:1 worker lifecycle, `511` hint / `228` sonar override samples, peak RSS `135.5 MiB`, `MemAvailable` min `2288.0 MiB`, temp max `45.8 C`, `throttled=0x0`, swap free constant `2048 MiB`, `<1 s` K1/`STOP_MOTION` teardown, plus live chair-bar visual stall escape (`mad=0.63` -> 0.9 s backup + 0.88 s turn), K1 bounce lockout, and `come here` floor arrival (`11.2-12.0 Hz`, `44.4-53.2 cm`).
