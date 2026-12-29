# Visual Clearance Explorer (Phase A3b) Gate 1 Results

Status: **Gate 1 desk/coexistence/rollback validated on live Pi 5 (2026-12-29); Gate 2 floor motion validation pending**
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
  template section (14 keys), step 08 installs `depth_clearance.py`, generic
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
- Step 08 migrated all 14 `[visual_explore]` keys (`enabled=true`,
  `input_width=168`, `input_height=126`, `num_threads=3`, `target_fps=10`,
  `hint_ttl_s=0.6`, and tuning keys) with existing user values preserved.

## 3. Local Automated Validation

Commands run from the repo root after the final code edits:

```bash
pytest -q
python3 -m py_compile python/*.py
bash -n setup.sh deploy-to-rpi.sh scripts/*.sh scripts/lib/*.sh scripts-helpers/*.sh scripts-helpers/speak scripts-helpers/explore qml/shatrox-display-start qml/shatrox-touch-monitor qml/shatrox-volume-monitor
git diff --check
```

Results:

- `pytest -q`: **367 passed, 1 skipped** in ~29 s. The single skip is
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

- Warm model inference (`infer_columns` only, 5 samples on live frame):
  **`87.1-92.0 ms`** on 3 ORT threads while `llama-server` was loaded.
- Degenerate/dark/non-finite hint math and 4-frame full-block confirmation are
  covered by unit tests (neutral `steer=0`, `speed_scale=0.7`, `blocked=false`;
  block `speed_scale=0.25`, `steer=+-0.85`).

## 5. Gate 1 Assessment and Gate 2 Pending

**Gate 1 passed (desk-safe):** model hash/install/config migration, worker
loop latency/memory/thermal/RAM/coexistence under `llama-server` load,
multi-scene real-model steering sign/speed scaling, manager on-demand
spawn/termination, motor-stayed-stopped safety, and `enabled=false` rollback
preservation were all verified live on the Pi 5. Final deployed
`sudo bash scripts-helpers/verify-robot.sh` finished **PASS=22 WARN=0 FAIL=0**
(including the new visual-asset check and `motion.json` boolean `explore`
schema assertion), and the final deployed worker loop was re-checked with 9
hints before clean explore-end exit 0. Unit/integration tests cover
TTL expiry, clamping, strict validation, explore-only/avoidance-ignored motor
acceptance, hint clearing on stop/explore start/explore stop/avoidance/shutdown/
power, valley-turn cancellation, and worker failure/backoff paths.

**Gate 2 pending (floor motion):** with the robot on a clear floor and motor
battery connected, run the hands-on floor checks in
[VERIFICATION_GUIDE.md](../../VERIFICATION_GUIDE.md#visual-clearance-explorer-phase-a3b-verification)
to confirm depth-assisted steering/valley turns never override ultrasonic
`<20 cm` avoidance, K1/voice/stop, or `explore_stop`, and validate real floor
explore behavior before marking Phase A3b complete.
