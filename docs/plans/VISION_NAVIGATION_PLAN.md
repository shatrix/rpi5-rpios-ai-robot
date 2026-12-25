# Vision Navigation Hardening and Speed Plan

Status: **implemented and validated** (2026-12-25)
Feature commands: `VISION_SEARCH` (`find my ...`, `look for ...`) and
`VISION_COME_HERE` (`come here`, `follow me`)
Validation record: [VISION_NAVIGATION_RESULTS.md](../results/VISION_NAVIGATION_RESULTS.md)

## 1. Problems Found in the Original Implementation

- Vision navigation still assumed motor socket turns/moves were blocking; after
  Phase 1 they are async (`async: true`). A 45-degree turn takes ~0.325 s, but
  search waited only 0.25 s; come-here waited only 0.25 s after a 1.0-1.5 s
  forward movement before the next capture.
- Cancel paths did not consistently send a motor stop; `vision_stop()`, `RESET`,
  or starting a new vision command could leave an active timed turn/move
  running.
- Camera capture failures retried all search positions/come-here attempts at
  the same heading and then reported "couldn't find" instead of a camera error.
- Obstacle avoidance could trigger mid-motion without the vision loop waiting
  for the motor controller to settle before the next capture/decision.
- Tests covered only response parsing and cancel-event lifecycle, not motion
  sequencing, timing, cancellation, or camera/model failures.
- Nav VLM latency was dominated by image prefill (280x210: ~104-119 prompt
  tokens, ~3.4-3.7 s first request on Pi) plus camera delay (`-t 350`,
  ~0.6 s) and loose output limits (`num_predict=16`).

## 2. Approved Implementation Plan

### 2.1 Baseline and benchmark harness
- Add `tools/vision-nav-bench.py` to capture fixed frames at one or more
  resolutions and/or query existing images with the exact nav prompts.
- Record capture ms, image bytes, prompt/completion tokens, prompt/decode
  timings, total latency, and answers; support JSON output.

### 2.2 Shared safe navigation primitives (`python/system_tools.py`)
- `_stop_navigation_motors()` best-effort stop helper.
- `_wait_for_motion_stopped(cancel_event, timeout, poll_interval)` polling
  `motion.json` until `stopped`, cancel, or timeout.
- `_run_vision_motion(command_dict, cancel_event, timeout)` sends one async
  motor command, waits for settle, and always sends `stop` on cancel/timeout.
- `_capture_vision_frame(...)` uses configurable rpicam/still options and a
  cancel-aware `Popen` poll loop (kills the capture on cancel/timeout).
- `_capture_nav_frame_with_retry(...)` retries one transient camera failure
  and aborts after 2 consecutive failures with `Camera capture failed.`.
- `_query_nav_vision_with_retry(...)` retries one transient VLM failure and
  aborts after 2 failures with `Vision model is unavailable right now.`.

### 2.3 Search behavior (`find my ...`)
- Keep 8 positions at 45-degree turns.
- Capture only after each turn is fully stopped plus a short settle.
- Use exact-token prompt `YES_LEFT / YES_CENTER / YES_RIGHT / NO` and a
  compatible parser for both exact tokens and free-text answers.
- On no match, complete the final 45-degree turn to restore the starting
  heading.
- Cancel/error/camera-failure paths stop motors and return the appropriate
  message; found-frame overlay behavior is preserved.

### 2.4 Come-here behavior (`come here` / `follow me`)
- Wait for turns and forward moves to fully settle before the next capture.
- Keep bounded come-here behavior (15 attempts, close stop, left/right 20-degree
  turn + 1.0 s forward, center 1.5 s forward, generic person 1.0 s forward, no
  person 45-degree search turn).
- Track the last-seen side and search toward it after losing sight of the person.
- Handle blocked/timeout/error outcomes safely; always stop motors on
  cancel/error/close/final miss.

### 2.5 Speed optimization package
- Reduce nav resolution from `280x210` to `224x168` (configurable, old value
  remains a rollback); `160x120` is also supported as a faster option.
- Use nav capture defaults: `rpicam-still --immediate -t 50 -q 75 --thumb none`.
- Tighten nav VLM query limits: `temperature=0.0`, `num_predict=8`, exact
  one-token prompts.
- No new dependencies (`cv2`/`PIL` not added); no global `llama-server` flag
  change in this pass, avoiding impact on normal camera descriptions.

### 2.6 Configuration and migration
- `[camera]` keys added in `config/ai-chatbot.ini` and code defaults:
  - `nav_vision_resolution = 224x168`
  - `nav_capture_timeout_ms = 50` (clamped 1-2000)
  - `nav_jpeg_quality = 75` (clamped 10-100)
  - `nav_immediate_capture = true`
- Step 08 migrates the old template default `280x210` to the new default while
  preserving custom values, and adds missing keys idempotently.
- Rollback: restore `nav_vision_resolution = 280x210`,
  `nav_capture_timeout_ms = 350`, `nav_jpeg_quality = 93`, and
  `nav_immediate_capture = false`, then restart `ai-chatbot`.

### 2.7 Tests, docs, and verification
- Unit tests cover wait/cancel/timeout, capture flags/cancel, retries,
  search/come-here sequencing, cancel-stop paths, camera/model failures,
  blocked forward, search heading restoration, and exact-token parsing.
- Update README, AGENTS, VERIFICATION_GUIDE, architecture flow charts/telemetry,
  plan/results docs and docs index.
- Verify locally, deploy via deploy script + step 08, restart affected
  services, run Pi `verify-robot.sh`, benchmark with the harness, and record
  results.

## 3. End-to-End Vision Navigation Flow

```mermaid
flowchart TD
    CMD["VISION_SEARCH or VISION_COME_HERE"] --> REG["Register per-run cancel event; return to wake_listening"]
    REG --> LOOP["Loop: capture -> VLM -> decide"]
    LOOP --> CAP["_capture_vision_frame<br/>rpicam-still immediate nav settings<br/>configurable resolution/quality"]
    CAP -->|"2 failures"| CAMERR["Stop motors<br/>'Camera capture failed.'"]
    CAP --> VLM["_query_nav_vision_with_retry<br/>temperature 0, max_tokens 8<br/>exact token prompt"]
    VLM -->|"2 failures"| LLMERR["Stop motors<br/>'Vision model is unavailable right now.'"]
    VLM --> DECIDE["Parse token and decide next action"]
    DECIDE -->|"search found"| FOUND["Show overlay; return found result"]
    DECIDE -->|"search miss, next position"| TURN["_run_vision_motion turn_right 45"]
    DECIDE -->|"come-here left/right/center/yes"| APPROACH["_run_vision_motion turn (optional) + move_forward"]
    DECIDE -->|"come-here no person"| SCAN["_run_vision_motion turn toward last-seen side or right"]
    DECIDE -->|"come-here close"| CLOSE["Stop motors; return 'I'm here!'"]
    TURN --> WAIT["_wait_for_motion_stopped<br/>cancel check + short settle"]
    APPROACH --> WAIT
    SCAN --> WAIT
    WAIT -->|"stopped"| LOOP
    WAIT -->|"cancel"| STOP["Stop motors; return cancelled; suppress stale TTS"]
    WAIT -->|"timeout/error/blocked"| SAFE["Stop motors; return obstacle/motor error"]
    FOUND --> MET["Telemetry: vision_navigation_started/completed/cancelled"]
    CAMERR --> MET
    LLMERR --> MET
    CLOSE --> MET
    STOP --> MET
    SAFE --> MET
```
