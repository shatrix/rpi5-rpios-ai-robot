# Visual Clearance Explorer (Phase A3b) Results

Status: **Gate 1 (2026-12-29), Gate 2 floor run (2026-12-30), and post-floor re-test of visual stall escape, K1 lockout, and `come here` calibration (2026-12-30) all validated on live Pi 5**
Plan: [MOTION_PERCEPTION_ROADMAP.md](../plans/MOTION_PERCEPTION_ROADMAP.md)
Architecture: [VOICE_ARCHITECTURE.md](../VOICE_ARCHITECTURE.md) section 10.1

## 1. Implementation Summary

- `python/depth_clearance.py`: on-demand `Depth Anything V2 Small uint8` ONNX
  worker (`168x126` patch-14-aligned input, `nice +10`, 3 ONNX intra-op
  threads, target 10 Hz), reads only `camera_hub` `snapshot_lores` RGB24 (never
  opens CSI), applies EMA/deadband/slew cap/4-frame full-center block
  confirmation over 8 horizon inverse-depth columns normalized by a near-floor
  reference, sends TTL-guarded `set_visual_hint` commands, and exits cleanly on
  explore end, `ignored/not_exploring`, thermal/RAM budget, missing model,
  repeated camera-hub failures, repeated inference failures, or signals.
- `python/ai-chatbot.py`: `ExploreVisionManager` started from `run()` and
  cleaned up in `cleanup()`, polls `motion.json["explore"]` every 0.5 s,
  spawns exactly one worker only while exploring, terminates on explore
  end/disable/shutdown, and backs off crashed workers 5 s doubling to 30 s.
- `python/motor_controller.py`: ML-free Layer-1 motion controller now publishes
  `motion.json["explore"]`; accepts `set_visual_hint` only while exploring and
  not avoiding; rejects non-boolean/non-numeric/non-finite inputs; clamps
  `steer [-1,1]`, `speed_scale [0.25,1.0]`, `ttl [0.2,1.0]` s; expires stale
  hints; clears on stop/explore_start/explore_stop/avoidance/shutdown/power;
  blends visual steering/speed into explore APF and performs a controlled
  `~0.75 * 90 deg` valley turn on confirmed full block. Ultrasonic `<20 cm`
  avoidance, K1/voice/API stop, `explore_stop`, shutdown, and power always win.
- `python/robot_ipc.py`: versioned `motion.json` schema gains boolean `explore`
  (`{version, action, obstacle, explore, ts}`) with locked atomic updates.
- `config/ai-chatbot.ini` + `scripts/08-install-services.sh` +
  `scripts/09-download-models.sh` + `models/model-urls.txt`: `[visual_explore]`
  template section (16 keys), step 08 installs `depth_clearance.py`, generic
  config migration adds the section while preserving explicit `enabled=false`,
  step 09 downloads and SHA-256 verifies the depth model and warns/falls back
  if the optional download fails.
- Tests: `tests/unit/test_visual_explore.py` plus motor/IPC/contract additions
  covering hint math/config/rollback, worker failure semantics, manager
  lifecycle/backoff, and TTL/clamp/explore-only/avoidance/clear/stop safety.

## 2. Model and Asset Verification on Pi

- Model path: `/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx`
- Size: `27,258,801` bytes
- SHA-256: `fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d`
- Step 09 downloaded and hash-verified the model; installed script:
  `/usr/local/bin/depth_clearance.py` (`0644 root:root`).
- Step 08 migrated all 16 `[visual_explore]` keys (`enabled=true`,
  `input_width=168`, `input_height=126`, `num_threads=3`, `target_fps=10`,
  `hint_ttl_s=0.6`, `stall_mad_threshold=3.2`, `stall_seconds=2.5`, and
  tuning keys) with existing user values preserved.

## 3. Local Automated Validation

Commands run from the repo root after the final code edits:

```bash
pytest -q
python3 -m py_compile python/*.py
bash -n setup.sh deploy-to-rpi.sh scripts/*.sh scripts/lib/*.sh scripts-helpers/*.sh scripts-helpers/speak scripts-helpers/explore qml/shatrox-display-start qml/shatrox-touch-monitor qml/shatrox-volume-monitor
git diff --check
```

Results:

- `pytest -q`: **384 passed, 1 skipped** in ~33 s. The single skip is
  `test_extract_depth_columns_shapes` because the shared x86 CI conftest
  replaces `numpy` with a minimal stub (`full` unavailable); hint math,
  worker loop/failure paths, manager lifecycle/backoff/rollback, motor
  TTL/clamp/explore-only/avoidance/clear/valley-stop safety, IPC schema,
  config/install/migration/model contracts, command inventory, Mermaid fences,
  docs layout, links, privacy, and secret scans all passed.
- `py_compile`, `bash -n` on all setup/helper/QML wrapper scripts, and
  `git diff --check`: passed. `ruff`/`shellcheck` are not installed on the
  local host; CI runs them.

## 4. Gate 1 Live Pi 5 Validation (Desk-Safe, Zero Motor Motion)

All live checks ran on the robot Pi 5 with `llama-server` active and the
camera hub serving frames; no motor motion or `explore_start` was commanded.
For the worker-loop test, an isolated temporary `motion.json` (`explore=true`)
and a mock Unix motor socket were used so the real worker process ran the full
camera -> Depth Anything V2 Small ONNX -> hint -> socket path (via the worker's
`--motion-file`/`--motor-socket` overrides) while the real motor controller
stayed stopped.

### 4.1 Worker Loop, Latency, Memory, and Coexistence

- Loop run: 36 hints received over `~4.1 s`; explore flag cleared -> worker
  logged `Explore mode ended after 36 frames; exiting cleanly` and exited `0`.
- Frame interval (hint arrival delta): **p50 `113.0 ms` (`8.85 Hz`), p95
  `127.8 ms`, max `157.1 ms`** against a 10 Hz target (inference ~90 ms + frame
  pacing/overhead).
- Process VmHWM / peak RSS: **`133.3 MiB`** while loaded; `0 MiB` when idle
  (process not running).
- Concurrent `llama-server` request during the worker loop: succeeded
  (`"hello"`, `3199.8 ms`); `llama-server` RSS stayed **`1526.4 MiB`**.
- Resource samples:

| Metric | Baseline | Worker active | After worker exit |
|---|---:|---:|---:|
| `MemAvailable` | `2235.7 MiB` | `2097.2 MiB` | `2200.9 MiB` |
| SoC temperature | `42.5 C` | `48.5 C` | `48.0 C` |
| `vcgencmd get_throttled` | `0x0` | `0x0` | `0x0` |
| `SwapFree` | `2048.0 MiB` | `2048.0 MiB` | `2048.0 MiB` |
| `llama-server` RSS | `1526.4 MiB` | `1526.4 MiB` | `1526.4 MiB` |

- Hint values emitted during the live scene all stayed within bounds
  (`steer -0.408..0.0`, `speed_scale 0.837..1.0`, `blocked=false`, `ttl=0.6`).
- Warm capture+inference oneshot (`--oneshot`) measured `119.2-124.0 ms`
  across 5 repeats; first cold oneshot including camera-hub wake was `965.9 ms`.

### 4.2 Manager Spawn/Termination and Rollback

- With the real `ai-chatbot` manager running, writing `motion.json`
  `explore=true` spawned one `/usr/local/bin/depth_clearance.py` worker in
  **`204.1 ms`**; clearing the flag (`explore=false`) removed it in
  **`576.2 ms`**. Logs showed `Explore vision manager started`,
  `Explore vision worker started (pid=...)`, and `Explore vision worker
  stopped (explore ended)`.
- Motor status before/after stayed `explore_mode=false`,
  `visual_hint_active=false`, `is_moving_forward=false`,
  `avoidance_in_progress=false`; `motion.json` ended `action=stopped`,
  `explore=false`.
- Rollback: setting `[visual_explore] enabled=false` and restarting
  `ai-chatbot` meant no manager/worker was started; forcing
  `motion.json explore=true` for 1.5 s spawned **0** workers. Re-running
  `sudo ./setup.sh --force --step 08` preserved explicit `enabled=false`.
  Restoring `enabled=true` and restarting brought back
  `Explore vision manager started` with the service active.

### 4.3 Multi-Scene Model Behavior and Inference Timing

Model loaded once (`337.8 ms` cold load in the scene harness) then evaluated
real ONNX on the live camera frame, repo sample images, and synthetic 320x240
scenes:

| Scene | `steer` | `speed_scale` | `blocked` | Notes |
|---|---:|---:|---|---|
| Live camera frame | `-0.179` | `1.0` | `false` | left/center ratios `0.49`/`0.70`, right `0.05` |
| Synthetic open floor | `0.0` | `0.969` | `false` | flat ratios `0.83-0.87` |
| Synthetic left wall | `-0.28` | `0.734` | `false` | high inverse depth left -> steer right away |
| Synthetic right wall | `+0.28` | `0.753` | `false` | high inverse depth right -> steer left away |
| Repo `shatrox-robot-hero.jpg` | `0.0` | `0.642` | `false` | center-near scene |
| Repo `shatrox-face-idle.jpg` | `0.0` | `0.723` | `false` | flat display |
| Repo `shatrox-internals-overview.jpg` | `0.0` | `0.902` | `false` | moderate clearance |
| Repo `shatrox-face-vision.jpg` | `-0.163` | `0.638` | `false` | left-biased scene |

*Note: the repo-image rows above were measured against the pre-Head-V2.3 gallery files; `shatrox-robot-hero.jpg`, `shatrox-face-idle.jpg`, and `shatrox-internals-overview.jpg` were later refreshed with Head V2.3 hardware photos, so those exact values are historical.*

- Warm model inference (`infer_columns` only, 5 samples on live frame):
  **`87.1-92.0 ms`** on 3 ORT threads while `llama-server` was loaded.
- Degenerate/dark/non-finite hint math and 4-frame full-block confirmation are
  covered by unit tests (neutral `steer=0`, `speed_scale=0.7`, `blocked=false`;
  block `speed_scale=0.25`, `steer=+-0.85`).

## 5. Gate 2 Live Floor Motion Validation (2026-12-30)

With the robot on a clear residential hardwood floor on battery power (Pi power
bank + 7.4 V motor pack), a 4-minute (`239.87 s`, `959` 4 Hz telemetry samples)
multi-session floor run exercised depth-assisted exploration, wall/furniture
valley turns, `< 20 cm` ultrasonic overrides, K1/STOP emergency stops, and
repeated explore restarts:

| Gate 2 Check | Measured on Live Floor | Limit / Pass Criterion |
|---|---|---|
| Active explore samples (`explore=true`) | `745` (`~186 s` across multiple sessions) | Multi-session floor motion |
| Worker lifecycle (`depth_clearance.py`) | `745 / 745` active, `max_pids = 1`, `0` idle after stop | Strict 1:1 on-demand lifecycle |
| Visual hints vs ultrasonic overrides | `511` `visual_hint_active` samples / `228` `avoidance_in_progress` samples | Sonar `< 20 cm` always preempts |
| Peak worker RSS | **`135.5 MiB`** | `<= 200 MiB` |
| Min `MemAvailable` | **`2288.0 MiB`** | `>= 400 MiB` |
| Swap free | **`2048.0 MiB`** constant (`0 MiB` swap used) | `0 MiB` swap growth |
| Max SoC temperature / `throttled` | **`45.8 C`** / **`0x0`** | `< 70 C` / `0x0` |
| Turn distribution | `28` left / `14` right (`BOTH blocked`: `6` left / `4` right; `VISUAL BLOCK`: `1` right) | Balanced, no directional bug |
| Emergency stop teardown (K1 + `STOP_MOTION`) | Motors + depth worker stopped within `< 1 s`; zero late resume | Immediate stop & cleanup |

### Post-Gate-2 Fixes and Live Floor Re-Test (2026-12-30, Passed)

1. **Physical chair-crossbar stall (wheels spinning in place):** A horizontal
   chair crossbar at head/neck height sat above the low bumper ultrasonic beams
   (`> 60 cm` clear beneath the bar), wedging the head while the wheels spun on
   hardwood. Added lightweight strided-grid frame-to-frame luma MAD stall
   detection (`stall_mad_threshold=3.2`, `stall_seconds=2.5`, ~0.3 ms/frame) in
   `depth_clearance.py` plus optional boolean `stalled` on `set_visual_hint` and
   cancellable `_perform_visual_stall_escape` (stop -> 0.9 s backup -> ~112 deg
   turn toward clearer side -> resume) in `motor_controller.py`. Stationary
   `ignored/avoidance` periods reset the stall timer cleanly.
   - **Live floor verification (`11:32:32`):** `[depth-clearance] Visual stall
     detected (mad=0.63 < 3.2 for 2.5s); requesting backup+turn escape` ->
     `VISUAL STALL: Backing up 0.9s and turning RIGHT (0.88s)` freed the robot
     from under the chair cleanly.
2. **K1 emergency stop bounce starting recording:** Blocking synchronous TTS
   inside `_emergency_stop("K1 while moving")` held `k1_lock` for ~1.8 s so a
   re-press/bounce triggered `START_RECORDING` immediately after `"STOPPED"`.
   Switched K1 emergency stop (and `STOP_MOTION`) to `async_speak=True` and
   added a `1.5 s` post-stop lockout in both `ai-chatbot.py` and
   `shatrox-buttons.py`.
   - **Live floor verification (`11:31:54`):** K1 stopped motors and terminated
     `depth_clearance.py` in `< 1 s`, then `[K1] Ignoring press during
     post-stop cooldown` caught the bounce and prevented unintended recording.
3. **System 1 `come here` floor calibration (related floor check):** Raised
   `stop_box_height` default to `0.92` (with step 08 migration for prior
   `0.78`/`0.85` defaults) and gated visual box-height arrival on sonar
   (`<= 55 cm` when available) so a standing person ~75 cm away from the
   low-mounted camera (`box_h=0.86`) no longer triggers premature arrival, and
   replaced blurry continuous spin search in `_fast_vision_come_here` with
   zero-blur 45-degree step-and-peek acquisition before 12 Hz `drive_twist`
   approach.
   - **Live floor verification (`11:29:34` & `11:31:16`):** acquired person from
     ~2 m and arrived cleanly at `rate=11.2 Hz` (`frames=89`, `box_h=0.97`,
     `dist=44.4 cm`) and `rate=12.0 Hz` (`frames=94`, `box_h=0.99`,
     `dist=53.2 cm`); voice `"cancel"` at `11:31:10` stopped immediately.
4. **External explore pause stop-control continuity:** An Android/API-started
   explore session bypasses `_execute_motor_explore()`, leaving
   `explore_active=false`; during ultrasonic avoidance pauses
   (`motion.json` `action="stopped"`, `explore=true`) `is_motion_active()`
   returned false, tearing down the VOSK/clap stop listener and allowing K1 to
   start recording instead of emergency-stopping. `is_motion_active()` now also
   checks `motion["explore"]`, keeping stop controls, clap state, and K1
   emergency stop continuous across explore pauses. Covered by
   `test_explore_pause_keeps_motion_active_stop_listener_and_k1_emergency_stop`
   in `tests/unit/test_stop_control.py`; desk-safe local/Pi validation only (no
   new floor-motion run required).
5. **Floor explore timing & visual clearance tuning (2026-12-30, Passed):**
   Trimmed ultrasonic avoidance cycle (`BACKUP_DURATION` `1.0 s -> 0.65 s`,
   pre-backup `0.20 s -> 0.10 s`, post-turn settle `0.50 s -> 0.30 s`) and
   tuned explore visual clearance (`block_ratio` `1.15 -> 1.05`, `steer_gain`
   `0.75 -> 0.90`, visual steer blend `0.65 -> 0.80`, with step 08 migration
   preserving custom values and worker exit summary telemetry).
   - **Live 3.5-minute floor verification (`15:55:00-15:58:31`, living room ->
     hallway -> kitchen):** `depth_clearance.py` ran `2,115` frames (`10.0 Hz`),
     actively steered `936/2115` frames (`44.3%`, `max_steer=0.85`), logged `3`
     real visual blocks (`center_ratio = 2.82, 1.84, 1.37`; `0` false blocks on
     open floor) and `2` real visual stall rescues (`mad = 1.75, 1.33`),
     `UpdateGrammarFst()` ran only once across the entire session, and Pi
     finished at `44.4 C`, `throttled=0x0`, `MemAvailable=2089 MiB`,
     `Swap=0 MiB`. Run ended cleanly on a false double-clap trigger during a
     tight kitchen corner reversal; `clap_stop_enabled=false` was set on the Pi
     config pending Phase `2B` re-tuning on the incoming conference speaker.

## 6. Final Phase A3b Assessment

**Gate 1, Gate 2, post-floor re-test, and floor explore polish passed.**
Desk/coexistence/rollback, live 4-minute floor exploration/override/emergency-stop,
visual stall escape (`mad=0.63`), K1 post-stop bounce lockout, `come here`
11.2-12.0 Hz floor acquisition/arrival, and the 3.5-minute floor timing/steering
tuning run (`0.65 s` backup, `0.10/0.30 s` pauses, `block_ratio=1.05`,
`steer_gain=0.90`, `0.80` steer blend; `2,115` frames at `10.0 Hz`, `0` false
blocks, `2` stall rescues) are all verified live on the Pi 5.
