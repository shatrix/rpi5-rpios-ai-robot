# Verification Guide for RPI5 AI Robot Fixes

## Test 1: Camera Command (Should be Instant)

**Say:** "Hey Jarvis" → wait for ding → "take a picture"

**Expected:**
- Camera should trigger **immediately** (< 0.5 seconds)
- No delay waiting for AI
- Image description follows

**Logs to check:**
```bash
ssh <USER>@<RPI_IP>
sudo journalctl -u ai-chatbot -f | grep -i camera
```
Should show: "Camera command - executing directly (no LLM needed)"

---

## Test 1b: Camera Orientation (Head V2.3)

Head V2.3 mounts the Camera Module 3 rotated 180 degrees relative to Head V1, so the default camera software rotation is **0 degrees** (`[camera] rotation_180 = false`). This must cover the camera hub stills/lores/FPV streams, assistant captures, vision navigation, diagnostics, and the legacy `rpicam-*` fallback paths.

```bash
grep -n 'rotation_180' /etc/ai-chatbot/config.ini
sudo python3 /usr/local/bin/camera_hub.py --status
sudo systemctl status shatrox-camera ai-chatbot shatrox-api --no-pager
```

**Expected:**
- `/etc/ai-chatbot/config.ini` shows `rotation_180 = false` under `[camera]`.
- `camera_hub.py --status` reports `"rotation_180": false` (and the journal shows `rotation_180=False` on the next camera wake).
- Take a camera capture/vision command or open Android live view; the room image, `/run/ai-robot/latest-photo.jpg` QML overlay, and VLM description must all be upright to the viewer.
- Verify the legacy fallback path (when `[camera] hub_enabled = false`): `rpicam-still`/`rpicam-vid` commands must include `--rotation 0`; temporarily stop `shatrox-camera` if testing directly. Camera hub fallback still path is covered by `pytest -q` (`test_camera_hub.py`, `test_vision_navigation.py`).
- **Rollback to legacy Head V1 upside-down camera mounting:** set `rotation_180 = true` in `/etc/ai-chatbot/config.ini`, then restart `shatrox-camera`, `ai-chatbot`, and `shatrox-api` (`sudo systemctl restart shatrox-camera ai-chatbot shatrox-api`).

---

## Test 2: Time/Date Commands (Instant Direct Execution)

**Try these variations:**

### Test 2a: Correct pronunciation
- "Hey Jarvis" -> "what time is it"
- Expected: Instant response (< 0.5s, no LLM call needed)

### Test 2b: Variations
- "Hey Jarvis" -> "what's the time"
- "Hey Jarvis" -> "tell me the date"

**Expected:**
- Handled directly by Stage-1 command router (`TIME_COMMAND` / `DATE_COMMAND`) without invoking the LLM.

**Logs to check:**
```bash
sudo journalctl -u ai-chatbot -f | grep -E "TIME_COMMAND|DATE_COMMAND"
```
Should show: "Command category detected: TIME_COMMAND" followed by direct tool execution.

---

## Test 3: Volume Command (Direct Deterministic / ASR-Tolerant)

**Say:** "Hey Jarvis" → "set volume to 40%" or "volume to forty percent" or "sit volume to forty percent"

**Expected:**
- ASR-tolerant absolute volume values are recognized as `VOLUME_COMMAND` even if "set" is dropped/misheard ("volume to forty percent", "sit volume to forty percent").
- Parsed directly by `parse_volume_percentage()` and executed via `set_volume()` with **no LLM call** (fast, deterministic).
- ALSA playback control is auto-detected in order `Speaker` -> `PCM` -> `Master` (supporting both USB conference speakerphones like Poly Calisto 3200 using `PCM` and legacy USB audio dongles using `Speaker`), and `shatrox-volume-monitor` reflects both voice/Android changes and physical speakerphone `+`/`-` buttons on the QML HUD and Android app.
- Volume sets to 40%; response: "Volume is set to 40 percent."

**Alternative absolute tests:**
- "set volume too fifty" (ASR "too" for "to") → 50% directly
- "set volume to forty five percent" → 45% directly
- "volume 40" / "set volume to max" / "mute the volume"

**Relative fallback:**
- "turn volume up" still uses the scoped Stage 2 LLM `set_volume` tool path (kept for relative commands).

**Logs to check:**
```bash
sudo journalctl -u ai-chatbot -f | grep -i volume
```
For absolute values should show:
```text
VOLUME command - executing directly (percent=40, no LLM needed)
```
(no `Executing: set_volume(...)` Stage 2 / LLM parse lines). Relative commands still show the scoped tool path.

---

## Test 4: Mic Indicator Cleanup

**Test 4a: Timeout cleanup**
1. Say "Hey Jarvis"
2. Wait for ding sound
3. **Stay completely silent** (don't say anything)
4. Wait ~10 seconds

**Expected:**
- Mic indicator appears when listening
- After ~10s silence timeout, mic indicator **should disappear**
- Display returns to normal idle state

**Test 4b: No speech detected**
1. Say "Hey Jarvis"
2. Say something very quietly (whisper or background noise)
3. System detects no clear speech

**Expected:**
- Mic indicator should clear automatically
- System returns to wake_listening state

**Logs to check:**
```bash
sudo journalctl -u ai-chatbot -f | grep -E "No speech|clear"
```
Should show: "No speech detected" followed by state returning to wake_listening

---

## Test 4c: Display Orientation and Touch (Head V2.3 Inverted Panel)

Head V2.3 mounts the 3.5" SPI display rotated 180 degrees in the tilted side rails (26-pin ribbon/header edge at top for front cable clearance). The QML UI rotates all visual layers via its root `displayRotation: 180`; the `piscreen` overlay stays `rotate=0`.

```bash
grep -n "displayRotation" /usr/share/shatrox/shatrox-display.qml
grep -E 'piscreen|rotate' /boot/firmware/config.txt
grep -n "QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS" /usr/local/bin/shatrox-display-start
sudo systemctl restart shatrox-display
cat /run/ai-robot/display.log
```

**Expected:**
- QML contains `readonly property int displayRotation: 180`; `display.log` reports `displayRotation=180 deg`.
- Overlay line is `dtoverlay=piscreen,speed=18000000,drm,rotate=0,penirq_recheck_delay_usecs=100` (never combine with overlay `rotate=180`).
- Touch config remains `QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS="rotate=0:invertx=1"`.
- Boot splash, idle face, top HUD, Q&A drawer, camera viewfinder overlay, and Android pairing QR overlay all appear upright to the viewer.
- Tap all four screen corners and the face; confirm the full-face laugh handler/touch-monitor behavior still works and a camera capture displays upright in the viewfinder.
- **Rollback to upright display mounting:** set `displayRotation: 0` in `qml/shatrox-display.qml`, run `sudo ./setup.sh --force --step 08`, and restart `shatrox-display`; leave the overlay and touch parameters unchanged.

---

## Test 5: Quick Test Script

Run this on the RPI5 to monitor all activities:

```bash
ssh <USER>@<RPI_IP>
sudo journalctl -u ai-chatbot -f --no-pager | grep --line-buffered -E "CAMERA|TIME_COMMAND|DATE_COMMAND|VOLUME|executing directly|needs LLM|No speech"
```

Then test each scenario above and watch the logs.

---

## Expected Log Patterns

### Camera (Direct execution):
```
Command category detected: CAMERA_COMMAND
Camera command - executing directly (no LLM needed)
```

### Time/Date (Direct execution):
```
Command category detected: TIME_COMMAND
```

### Volume (direct deterministic):
```
VOLUME command - executing directly (percent=50, no LLM needed)
```
Relative volume commands (for example "turn volume up") still use the scoped Stage 2 path:
```
Command category detected: VOLUME_COMMAND (needs LLM parsing)
AI parsed 1 tool call(s)
Executing: set_volume({'percent': ...})
```

### Cleanup on timeout:
```
No speech detected
State transition: transcribing -> wake_listening
```

---

## Quick Summary

| Test | What to Say | Expected Result |
|------|-------------|-----------------|
| Camera | "take a picture" / "what do you see" | Instant capture (<0.5s) + VLM description |
| Time / date | "what time is it" / "what's the date today" | Instant (<0.5s, direct) |
| Volume (absolute) + typo | "set volume too fifty" / "sit volume to forty percent" | Direct `set_volume`, no LLM |
| Volume (relative) | "turn volume up" | Scoped Stage 2 `set_volume` tool |
| Stop | "stop" / "stop moving" | Direct motor stop / emergency stop |
| Motor moves/turns | "move forward 2 seconds" / "turn left 90 degrees" | Stage 2 scoped motor tool; ACK immediate, stops after duration |
| Explore / distance | "explore" / "how far is the obstacle?" | Direct explore mode / direct ultrasonic distance |
| Vision search / come here | "find my phone" / "come here" / "follow me" | Settled-motion background vision worker; exact-token VLM; "stop" or K1 always stops motors |
| System shutdown | "shutdown system" / "power off" | Two-turn spoken confirmation ("Are you sure you want to shut down?" -> "yes" shuts down; "no"/timeout cancels) |
| Pulse vitals | "check your vitals" | Instant direct reply (<=2 sentences, no LLM) |
| Pulse devices | "check your connected devices" | Quick read-only services/devices summary |
| Pulse full diagnostic | "run full diagnostic" | Read-only full pass incl. temporary camera capture (no motor motion) |
| Pulse internet/IP/storage | "do you have internet connection" / "what is your local IP address" / "what's the current used storage" | Instant honest answer |
| Web search | "search the web for Raspberry Pi 5 price" / "look up the latest Raspberry Pi news" | Sanitized Brave results summarized locally with source; clean fallback on error |
| Web source follow-up | "where did you find that" | Names remembered source(s) without a new API call |
| Repeat after me | "repeat after me anything" / "say after me hello" | Instant direct echo (`anything` / `hello`), no LLM/tools/network |
| Android app / API | Pair via app + robot screen QR/6-digit code | TLS-pinned pairing, live monitor/control/diagnostics/MJPEG/power; app-only pairing (no voice pairing commands) |
| Regular chat | "tell me a joke" / "how does memory work" | Local LLM chat without robot tools |
| Mic cleanup | Silent for 10s | Mic icon clears |

---

## Current Status Check

Right now, check the current structured display state:
```bash
ssh <USER>@<RPI_IP>
cat /run/ai-robot/state.json
```

- If `state` is `wake_listening` or `idle` -> Display is idle
- If `state` is stuck in `listening` -> Restart chatbot

To manually clear (if needed):
```bash
ssh <USER>@<RPI_IP>
sudo systemctl restart ai-chatbot
```

---

## Phase 0 Voice Telemetry and Baseline Verification

Phase 0 telemetry is additive and privacy-aware (`include_text=false` by default; raw transcripts are never written). Check it on the Pi:

```bash
# Confirm service startup context and model hash were recorded
sudo tail -n 5 /var/log/robot-voice-metrics.jsonl

# Summarize event counts and p50/p95 durations
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl

# Read-only baseline benchmark (no volume/motor/camera actions executed)
sudo voice-bench --label phase0-baseline --repeats 3
```

Expected after a voice interaction: `turn_started`, `recording_started`, `recording_stopped`, `transcription_completed`, `route_selected`, `llm_request_started`/`llm_request_completed`, `tts_started`/`tts_completed`, and `turn_ended` events in `/var/log/robot-voice-metrics.jsonl`, with zero malformed lines. Startup log should report `ASR: parakeet (configured=parakeet, vosk_stop_grammar=...)`; `STATUS` on `/run/ai-robot/ai-chatbot.sock` should include `"asr_backend": "parakeet"` (or `"vosk"` after rollback). `voice-bench` writes JSON reports including raw samples under `/var/lib/ai-chatbot/voice-benchmark/`. See `docs/results/VOICE_PHASE0_BASELINE.md` for measured results and methodology.

---

## Phase 1 Verification (Follow-up, Streaming, Cancellation, Async Actions)

Automated local coverage lives in `tests/unit/test_phase1_voice.py` (`SentenceChunker`, `TTSStreamer` playback/cancel, follow-up schedule/timeout, K1 barge-in, stale-listening K1 recovery, recording-watchdog full cleanup/recovery, SSE streaming, async motor ack). On the Pi:

```bash
# Confirm Phase 1 config is migrated and service is healthy
sudo grep -E '^(follow_up_enabled|follow_up_timeout|llm_stream|tts_streaming)' /etc/ai-chatbot/config.ini
sudo bash scripts-helpers/verify-robot.sh

# Confirm telemetry records streaming/follow-up/cancel events
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl | grep -E 'follow_up|tts_cancelled|llm_first_delta|first_audio_ms|streaming'

# Optional guided human-speech corpus + true human WER/router benchmark (Phase 2C Parakeet vs VOSK)
sudo record-human-corpus
sudo voice-bench --label phase2c-parakeet-human --repeats 1 --skip-llm --skip-tts --skip-wake --asr-backend parakeet
sudo voice-bench --label phase2c-vosk-human --repeats 1 --skip-llm --skip-tts --skip-wake --asr-backend vosk

# One-step ASR rollback verification ([asr] backend = vosk preserved across step 08)
# Set backend = vosk in /etc/ai-chatbot/config.ini, restart ai-chatbot, verify STATUS reports "asr_backend": "vosk"

# Floor gate (only with clear space and batteries connected)
sudo bash scripts-helpers/verify-robot.sh --with-motion
```

Hands-on checks:

1. Say **"Hey Jarvis, what time is it?"**. After the reply, the face should enter `follow_up` listening for 5 s without another wake word. Say a follow-up command (for example **"what is the date today?"**) within that window; it should answer. Then say **"that's all"** to end follow-up. If nothing is said, it should return to `wake_listening` after ~5 s.
2. While the robot is speaking, press **K1** (or send `START_RECORDING` to `/run/ai-robot/ai-chatbot.sock`). TTS should stop immediately, no `aplay`/`piper` child processes should remain, and the robot should enter `listening` for a new K1 request. Release/stop recording as normal.
3. Run a timed motor command (desk-safe: `turn_left` 90° at low power or check `get_status`/logs) and confirm the motor socket returns immediately with `"async": true`, `motion.json` shows the active action, and `stop` ends it immediately. The motor controller timer is generation-checked so a new command or obstacle avoidance supersedes older timers.
4. Check logs for `Streaming LLM response into sentence-chunked TTS`, `Follow-up listening window`, `K1 interrupting active state`, and no leftover `aplay`/`piper` processes after cancellation.
5. **Stuck listening / watchdog recovery:** if the robot is stuck in `listening` with no active recording, sending `START_RECORDING` (K1) must recover/start a new K1 turn. If an audio/VAD stall leaves a recording active past its limit, the watchdog must emit `WATCHDOG: ... forcing cleanup`, clear the `LISTENING...` indicator, return state to `wake_listening` (or `idle` if wake word disabled), and make wake/K1 responsive again. Either path emits `recording_watchdog_recovery` + `recording_discarded` + `turn_ended(outcome=discarded)` when called by the watchdog; max/no-speech paths log `Max recording time reached` or `No speech ... timeout`.

Expected phase telemetry events: `follow_up_started`, `follow_up_timeout` or `follow_up_exit`, `llm_first_delta`, `tts_completed.first_audio_ms`, `tts_cancelled`, `turn_cancelled`, and on stuck-recording recovery `recording_watchdog_recovery`, `recording_discarded`, `turn_ended(outcome=discarded)`. See `docs/results/VOICE_PHASE1_RESULTS.md` for measured Phase 1 results and evidence (all gates passed 2026-12-24, including human WER and phone acoustic calibration), `docs/VOICE_ARCHITECTURE.md` for Mermaid architecture/flow/deployment diagrams, `docs/results/VOICE_PHASE1_GATE_CLOSURE.md` for the gate-closure runbook, and `tools/phase1-gates/README.md` for the curated regression harnesses (useful after microphone/model/motor changes; not runtime code).

---

## Vision Navigation Verification (Search / Come-Here)

Automated coverage lives in `tests/unit/test_vision_navigation.py` (21 tests: motion wait/cancel/timeout, capture `--immediate`/quality/size flags and cancel, camera/VLM retry-and-abort, search 8-position/restore-heading flow, pre-start cancel, turn error stop, come-here turn/forward settle order, last-seen-side search, final-attempt behavior, blocked obstacle handling, exact-token parsing) plus config/migration contracts in `tests/unit/test_contracts.py` and getters in `tests/unit/test_chatbot_client.py`. Benchmarks use `tools/vision-nav-bench.py`.

Local checks:

```bash
PYTHONDONTWRITEBYTECODE=1 pytest -v tests/unit/test_vision_navigation.py
python3 -m py_compile python/*.py tools/vision-nav-bench.py
python3 -m ruff check python/ tests/ tools/vision-nav-bench.py
```

On the Pi after deploy + step 08 + restart:

```bash
sudo grep -A10 '^\[camera\]' /etc/ai-chatbot/config.ini
# Expect nav_vision_resolution=224x168, nav_capture_timeout_ms=50,
# nav_jpeg_quality=75, nav_immediate_capture=true (or custom values)
sudo bash scripts-helpers/verify-robot.sh

# Reproducible capture/VLM latency benchmark (read-only camera/VLM, no motion)
python3 tools/vision-nav-bench.py --capture-res 224x168 --immediate \
  --capture-timeout-ms 50 --quality 75 --max-tokens 8 --task all \
  --object phone --repeats 1 --json-out /tmp/vision-nav-bench.json
```

Expected logs/telemetry:

- **System 1 (Phase A3 ONNX, default when `fast_tracker_enabled = true`):** `Fast vision search (System 1) started for '<object>' -> COCO '<class>' (direction=turn_right|turn_left)` / `Fast vision come-here (System 1) started`; `Fast come-here arrived (frames=..., rate=...Hz, box_h=..., dist=...)`; `Fast come-here: VLM rejected false-positive person ... stepping away immediately` (when a first-frame/full-width furniture detection is rejected); `World-state direct answer (surroundings|obstacle|recall_general): ...`
- **System 2 (VLM fallback / open-vocabulary):** `Vision search started for: <object>` / `Vision come-here mode started`; `Searching position N/8`; `Using local llama-server (vision): ...`
- `vision_navigation_started` with `mode=search|come_here`; `vision_navigation_completed` with `result_chars`; cancelled runs emit `vision_navigation_cancelled` and suppress completion TTS
- Never logged: image contents or target/person description beyond existing privacy-safe lengths

Hands-on checks (clear floor, person/object visible; use K1 or voice stop whenever needed):

1. **"Hey Jarvis, find my phone"** (COCO class -> System 1) -> zero-blur 8-position 45-degree step-and-peek scan (~5 s full 360 deg, checking last-known `world_state` side first, 3 sharp frames per position, 2-hit confirmation); announces `Found it! The phone is ...` with photo overlay or restores starting heading on miss. Open-vocabulary **"Hey Jarvis, find my keys"** escalates to System 2 VLM 8-position scan.
2. **"Hey Jarvis, come here"** / **"follow me"** -> System 1 zero-blur 45-degree step-and-peek acquisition when searching (checking initial heading sharply first, then 45-deg turns with 0.20 s settle and 3 sharp peeks toward last-known `world_state` side), then continuous `drive_twist` visual servoing (~12 Hz) steering smoothly toward the person and stopping with `I'm here!` at sonar `<= 35 cm` or sonar-gated `box_h >= 0.92` (`<= 55 cm` when sonar is valid); immediate/first-frame or full-width person arrivals are sanity-checked with one System 2 VLM frame to reject close-up furniture false positives while normal multi-frame approaches stay on System 1, and a miss completes 360 deg back to the starting heading; stops safely on obstacle. (With `fast_tracker_enabled = false`, falls back to System 2 VLM settled steps.)
3. **Cancel safety:** say `stop`/press K1/send `STOP_MOTION` during a turn, forward step, or inference -> motors stop immediately, detector unloads, loop exits, no stale completion reply is spoken.
4. **Camera failure:** with the camera unavailable/covered so capture fails -> stops motors and replies `Camera capture failed.` (does not run all retries or claim the object/person is absent).
5. **VLM failure:** on System 2 path, if llama-server vision is unavailable for two attempts -> stops motors and replies `Vision model is unavailable right now.`
6. **Rollback/speed check:** compare config values and benchmark output; rollback to System 2 VLM-only navigation by setting `[vision_nav] fast_tracker_enabled = false` (and `[world_state] enabled = false` to disable rolling room memory), or restore legacy VLM nav capture settings (`nav_vision_resolution = 280x210`, `nav_capture_timeout_ms = 350`, `nav_jpeg_quality = 93`, `nav_immediate_capture = false`), then `sudo systemctl restart ai-chatbot`.
7. **Phase A3 spatial awareness & rolling world memory:** with `[world_state] enabled = true` and `/usr/share/yolo-models/yolo11n_320.onnx` installed by step 09, confirm `cat /run/ai-robot/world_state.json` records scenes/detections/obstacles (only while moving), `"what is around you"`, `"what did you see earlier"`, and `"what blocked you"` return deterministic grounded answers (no LLM call), specific room recall (`"did you see my cup?"`) uses a grounded physical-robot prompt, and general chat (`"did you see the game?"`, `"tell me a joke"`) passes through untouched.

See [docs/plans/VISION_NAVIGATION_PLAN.md](docs/plans/VISION_NAVIGATION_PLAN.md) and [docs/results/VISION_NAVIGATION_RESULTS.md](docs/results/VISION_NAVIGATION_RESULTS.md) for design, benchmark data, and Pi validation evidence; flow chart is in [docs/VOICE_ARCHITECTURE.md](docs/VOICE_ARCHITECTURE.md) section 10.

---

## Visual Clearance Explorer (Phase A3b) Verification

Phase A3b adds an optional, on-demand Depth Anything V2 Small worker (`python/depth_clearance.py`) that guides `explore_mode` only while exploring. Automated coverage lives in `tests/unit/test_visual_explore.py` (config clamps/rollback, degenerate/non-finite hint math, EMA/deadband/slew/4-frame block confirmation, oneshot output, worker `ignored/avoidance` continuation vs `ignored/not_exploring` exit, repeated camera failure exit, manager spawn/single-instance/termination/backoff/disabled/missing-model/cleanup) plus TTL/clamp/explore-only/avoidance/clear/valley-stop tests in `tests/unit/test_motor_controller.py`, stop-listener/K1 pause-continuity coverage in `tests/unit/test_stop_control.py`, `explore` flag persistence tests in `tests/unit/test_robot_ipc.py`, and config/install/migration/model contracts in `tests/unit/test_contracts.py`.

Local checks:

```bash
PYTHONDONTWRITEBYTECODE=1 pytest -v tests/unit/test_visual_explore.py tests/unit/test_motor_controller.py tests/unit/test_robot_ipc.py tests/unit/test_stop_control.py
python3 -m py_compile python/depth_clearance.py python/motor_controller.py python/robot_ipc.py
git diff --check
```

On the Pi after deploy + step 08 + step 09 + restart `ai-chatbot shatrox-motor-control`:

```bash
sudo grep -A16 '^\[visual_explore\]' /etc/ai-chatbot/config.ini
# Expect enabled=true, model_path=/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx,
# input_width=168, input_height=126, num_threads=3, target_fps=10, hint_ttl_s=0.6
sha256sum /usr/share/yolo-models/depth_anything_v2_small_uint8.onnx
# Expect fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d (27,258,801 bytes)
stat -c '%s %a %U:%G %n' /usr/local/bin/depth_clearance.py
sudo bash scripts-helpers/verify-robot.sh
# Verify v1 motion.json includes boolean "explore", and visual clearance assets present

# Desk-safe one-frame depth diagnostic (camera hub + ONNX only; no motor command)
sudo python3 /usr/local/bin/depth_clearance.py --config /etc/ai-chatbot/config.ini --oneshot

# Desk-safe check that visual hints are ignored while not exploring
sudo python3 - <<'PY'
import json, socket
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(3)
    s.connect("/run/ai-robot/shatrox-motor-control.sock")
    s.sendall(json.dumps({"action": "set_visual_hint", "steer": 0.5, "speed_scale": 0.8,
                          "blocked": False, "ttl": 0.6}).encode())
    print(json.loads(s.recv(1024).decode()))
PY
# Expect {"status": "ignored", "reason": "not_exploring"}; get_status visual_hint_active=false
```

Expected logs for a live explore session:

- Worker start/stop: `[depth-clearance] Started (168x126, threads=3, target_fps=10)` and `Explore mode ended after N frames; exiting cleanly`.
- Manager: `Explore vision manager started`, `Explore vision worker started (pid=...)`, `Explore vision worker stopped (explore ended)` (or `disabled`/`shutdown`), and one warning only if the model/script is missing.
- Motor block turn (only on 4 consecutive full-center block frames): `VISUAL BLOCK: Turning LEFT|RIGHT toward clearer valley` at WARNING level.
- Queries: `/run/ai-robot/motion.json` has `{"version":1,"action":"...","obstacle":"...","explore":true|false,"ts":...}`; `get_status` includes `visual_hint_active`.
- Stop-listener continuity: during an Android/API-started explore session, ultrasonic avoidance pauses (`action="stopped"`, `explore=true`) must not emit repeated `VoskAPI:UpdateGrammarFst()` rebuilds; K1 remains an emergency stop and double-clap state is preserved across pauses.

Hands-on checks:

1. **Model and multi-scene hint sanity (desk-safe):** run the oneshot diagnostic on a clear view, then with a clutter object placed in the left side, right side, center, and with the lens covered/dark. Output is valid JSON with `latency_ms`, 8 `ratios8`, and `hint` fields (`steer`, `speed_scale`, `blocked`, `left_ratio`, `center_ratio`, `right_ratio`, `degenerate`). Left-side closeness steers negative/right, right-side closeness steers positive/left, degenerate/non-finite frames produce `steer=0`, `speed_scale=0.7`, `blocked=false`; a sustained center block produces `blocked=true`, `speed_scale=0.25`, `steer=+-0.85`.
2. **On-demand process lifecycle (clear floor, battery connected):** say "explore" or run `explore`; verify `pgrep -af depth_clearance.py` shows exactly one worker process and `cat /run/ai-robot/motion.json` shows `"explore": true`. Stop with K1, spoken "stop", double-clap, Android STOP, or `explore_stop`; verify the worker disappears within ~1 s, `motion.json` shows `explore: false`, and `pgrep` shows no depth worker. Starting a second explore session starts a fresh worker (no idle process between sessions).
3. **Layer-1 safety (floor with clear space, use stop whenever needed):** with the robot exploring, block an ultrasonic sensor under 20 cm -> hard avoidance must override/clear any visual hint and steer/back up safely; press K1, say "stop", or send `STOP_MOTION` -> motors stop, worker is terminated, hint is cleared, and no resume occurs. Verify `set_visual_hint` while stopped returns `ignored/not_exploring`; during active avoidance it returns `ignored/avoidance`; hints expire after `hint_ttl_s` if the worker dies. For an Android/API-started explore session (no chatbot `EXPLORE` command), verify that during an avoidance pause (`action="stopped"`, `explore=true`) K1 still emergency-stops instead of recording, and the VOSK/clap stop listener stays initialized without repeated `UpdateGrammarFst()` rebuilds.
4. **Coexistence and recovery:** while exploring, confirm `llama-server` chat/vision still responds, `MemAvailable` stays comfortably above 400 MiB, SoC stays under 70 C, `throttled=0x0`, and `swap` does not grow. If the camera hub is stopped or the worker is killed, explore falls back to ultrasonic/APF within the hint TTL; the manager retries with backoff while explore remains active.
5. **Rollback check:** set `[visual_explore] enabled = false`, `sudo systemctl restart ai-chatbot`, start explore -> `pgrep -af depth_clearance.py` shows no worker and explore uses ultrasonic/APF only; rerun `sudo ./setup.sh --force --step 08` -> explicit `false` is preserved; restore `enabled = true` and restart.
6. **Gate 2 floor validation & re-test (passed 2026-12-30):** on a clear floor with battery connected, depth-assisted steering/valley turns, ultrasonic `<20 cm` overrides, K1/voice/stop immediate teardown + K1 bounce lockout, live visual stall escape (`mad=0.63` -> 0.9 s backup + turn), `come here` floor acquisition/arrival (`11.2-12.0 Hz`), and thermal/RAM coexistence are recorded in [docs/results/VISUAL_CLEARANCE_RESULTS.md](docs/results/VISUAL_CLEARANCE_RESULTS.md).

---

## Pulse System Diagnostics Verification

Automated coverage lives in `tests/unit/test_system_diagnostics.py`, the mocked HTTP-stub E2E test `test_chatbot_e2e_direct_diagnostic_bypasses_http_llm`, and config/install contracts in `tests/unit/test_contracts.py`. Fixtures are in `scripts-helpers/voice-bench-corpus.json` (`diagnostics_fixtures`, `diagnostics_negative_fixtures`, `diagnostics_miss_fixtures`).

Local checks:

```bash
PYTHONDONTWRITEBYTECODE=1 pytest -v
python3 -m py_compile python/*.py
```

On the Pi after deploy + step 08 + restart:

```bash
sudo grep -A16 '^\[diagnostics\]' /etc/ai-chatbot/config.ini
# Read-only direct checks (sudo needed for motor socket access)
sudo python3 /usr/local/bin/system_diagnostics.py "check your vitals"
sudo python3 /usr/local/bin/system_diagnostics.py "do you have internet connection"
sudo python3 /usr/local/bin/system_diagnostics.py "what is your local IP address"
sudo python3 /usr/local/bin/system_diagnostics.py "what is the current used storage"
sudo python3 /usr/local/bin/system_diagnostics.py "check your devices"
sudo python3 /usr/local/bin/system_diagnostics.py "run full diagnostic"
sudo journalctl -u ai-chatbot -f | grep -E "SYSTEM_DIAGNOSTICS|Diagnostics completed"
```

Expected logs for a matched voice query:

```text
SYSTEM_DIAGNOSTICS command - executing directly (no LLM needed)
Diagnostics completed: intents=vitals full_test=False ok=True warnings=0 latency_ms=...
```

Expected telemetry in `/var/log/robot-voice-metrics.jsonl`:

- `route_selected` with `category=SYSTEM_DIAGNOSTICS`, `route=command`
- `diagnostic_completed` with `intents`, `intent_count`, `multi_intent`, `full_test`, `ok`, `warnings_count`, `latency_ms`, `parse_latency_ms`, `collector_timings_ms`, `matched_rules`
- `direct_command_completed` with category/intents/timing
- **No** `llm_request_started` / `llm_first_delta` for matched Pulse queries

Privacy check: run a Pulse query, then confirm telemetry/log lines do not contain the robot's local IP, hostname, Wi-Fi SSID, raw question, or collector data. Only `include_text=false` counts/timings/enums/rules are logged. Full diagnostic must leave no `/tmp/pulse-camera-*.jpg` behind and must not change `motion.json` or speaker volume.

Hands-on voice checks (speak each after "Hey Jarvis"; follow-up window stays open):

1. **"check your vitals"** -> short warning-first health reply (temp, RAM, uptime; no "let me think" filler/LLM delay).
2. **"do a test for the connected devices"** / **"check your devices"** -> 8 services + motor/ultrasonic/camera/audio/display summary.
3. **"is your camera working"**, **"is the microphone working"**, **"is your speaker working"** -> targeted status; microphone may say it is in use by the assistant.
4. **"do you have internet connection"** / **"what is your local IP address"** -> online state / private local address; SSID is never spoken.
5. **"what's the current used storage"** / **"is your disk full"** -> usage/free space.
6. **"check your devices and internet"** / **"check storage and network"** -> both answers in <=2 sentences.
7. **"run full diagnostic"** -> full read-only summary; camera capture test passes without moving motors or saving a user photo. If camera is unavailable, it reports the issue and skips capture.
8. **Negative check:** **"what is the internet"** / **"what is an IP address"** -> falls through to normal chat (not a Pulse diagnostic).
9. **Battery honesty:** **"what is your battery voltage"** -> reports Pi 5 input rail and says motor battery voltage is not sensed.
10. **Rollback check:** set `[diagnostics] enabled = false`, `sudo systemctl restart ai-chatbot`, say "check your vitals" -> normal chat path; restore `true` and restart afterwards.

See [docs/plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](docs/plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md) and [docs/results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](docs/results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md) for decisions, measured latencies, package notes, and validation evidence.

---

## Phase 3 Brave Web Search Verification

Automated coverage lives in `tests/unit/test_web_search.py` (secret formats/errors, config clamps, 26 trigger fixtures + 25 negatives, mocked Brave success/timeout/HTTP/429/malformed/empty/size/injection cases, cache TTL/eviction, prompt/sanitizer/fallback, bot integration/privacy/rollback) and the HTTP-stub E2E test `test_chatbot_e2e_web_search_uses_real_http_summary_and_no_secret_leak`. Config/install contracts are in `tests/unit/test_contracts.py`.

Local checks:

```bash
PYTHONDONTWRITEBYTECODE=1 pytest -v
python3 -m py_compile python/*.py
```

On the Pi after deploy + step 08 + restart (never print or `cat` the key file):

```bash
sudo stat -c '%a %U:%G' /etc/ai-chatbot/secrets.env   # expect 600 root:root
sudo grep -A22 '^\[web_search\]' /etc/ai-chatbot/config.ini
# Expect temperature_unit = celsius and Pi-local default_location/default_country
# configured (template keeps both blank; for example "City, Country" and a 2-letter code)
# Direct client checks (print sanitized result metadata/snippets, never the key)
sudo python3 /usr/local/bin/web_search.py "search the web for Raspberry Pi 5 price"
sudo python3 /usr/local/bin/web_search.py "what's the current weather"
sudo journalctl -u ai-chatbot -f | grep -E "WEB_SEARCH|Web search completed"
```

Expected logs for a matched voice query:

```text
WEB_SEARCH command - executing directly (trigger=explicit, query_chars=...)
Using local llama-server (text): http://127.0.0.1:8080
Web search completed: trigger=explicit ok=True results=3 cached=False llm_used=True error=none latency_ms=...
```

Expected telemetry in `/var/log/robot-voice-metrics.jsonl`:

- `route_selected` with `category=WEB_SEARCH`, `route=command`
- `web_search_completed` with `trigger`, `ok`, `error`, `cached`, `result_count`, `source_count`, `query_chars`, `parse_latency_ms`, `search_latency_ms`, `total_latency_ms`, `llm_used`, `fallback_reason`
- `direct_command_completed` with `category=WEB_SEARCH` and timing/counts
- local `llm_request_started`/`llm_request_completed` only for the sanitized summary path (no LLM call for source follow-ups, empty query, or API errors)
- **Never** present: raw query/answer/snippet/source names or the Brave API key (`include_text=false`)

Hands-on voice checks (speak after "Hey Jarvis"; follow-up window stays open):

1. **"search the web for Raspberry Pi 5 price"** -> waits/searching display, then a concise <=2-sentence spoken answer with source name, no markdown/URLs/raw snippet dump.
2. **"look up the latest Raspberry Pi news"** -> explicit search trigger; fresh result summary.
3. **"what's the current weather"** / **"what's the weather today"** / **"what is the weather tomorrow"** -> current-info hint trigger (`auto_search=true`); when `default_location` is configured on the Pi, the query is rewritten to include it plus the target unit (e.g. "... in City, Country in celsius"), Brave gets `units=metric`, snippets/answer are converted to **Celsius** (`temperature_unit=celsius`), and unitless temperature numbers are ignored. Verify the spoken number is a plausible Celsius value and the named source matches the value used. Explicit locations like **"what is the weather in Berlin tomorrow"** use Berlin (not the default).
4. **"where did you find that"** immediately after a search answer -> names the remembered source(s), no new API call.
5. **"search the web"** -> asks "What would you like me to search for?" with no API call.
6. **Bad/empty results or offline/API error** -> plain fallback ("I couldn't reach the web search service..." / "I couldn't find any web results...") with no fabricated citation. Brave may return 429 for rapid requests; graceful fallback is expected.
7. **Boundary checks:** **"are you online"** stays Pulse connectivity; **"what is the internet"** stays normal chat; **"find my phone"** stays VISION_SEARCH; **"what time is it"** / **"what is the date today"** stay TIME/DATE; **"check your vitals"** stays Pulse.
8. **Rollback check:** set `[web_search] enabled = false`, `sudo systemctl restart ai-chatbot`, say "search the web for Raspberry Pi 5 price" -> local-only chat path (no Brave request); restore `true` and restart.

Validate the key never leaks (reads key locally, prints only booleans):

```bash
sudo python3 - <<'PY'
import os
raw = open('/etc/ai-chatbot/secrets.env', encoding='utf-8').read().strip()
key = raw.split('=', 1)[1].strip() if raw.startswith('BRAVE_API_KEY=') else raw
paths = ['/var/log/robot-ai.log', '/var/log/robot-voice-metrics.jsonl']
print({p: (key.encode() in open(p, 'rb').read() if os.path.isfile(p) else None) for p in paths})
PY
```

Both should be `False`. See [docs/results/WEB_SEARCH_RESULTS.md](docs/results/WEB_SEARCH_RESULTS.md) for decisions, live Pi measurements, fallback behavior, and rollback evidence.

---

## Repeat After Me (Echo) Verification

Automated coverage lives in `tests/unit/test_repeat_command.py` (48 positive fixture corpus with p95 parse latency gate <5 ms, 29 negative fixtures, payload cleaning/quoting/bounds, router precedence/payload isolation, direct-handler no-LLM/no-tool/telemetry/privacy tests, empty/too-long/rollback paths), `tests/unit/test_contracts.py` (config keys, step 08 install, migration, explicit rollback preservation), and the HTTP-stub E2E test `test_chatbot_e2e_repeat_after_me_bypasses_http_llm_and_actions`.

Local checks:

```bash
PYTHONDONTWRITEBYTECODE=1 pytest -v
python3 -m py_compile python/*.py
```

On the Pi after deploy + step 08 + restart (no LLM needed):

```bash
ls -l /usr/local/bin/repeat_command.py
sudo grep -A3 '^\[repeat_command\]' /etc/ai-chatbot/config.ini
# Expect enabled = true and max_chars = 400 (or your chosen bound)
sudo python3 /usr/local/bin/repeat_command.py "repeat after me anything"
sudo python3 /usr/local/bin/repeat_command.py "hey jarvis, can you say after me: Hello, World!"
sudo journalctl -u ai-chatbot -f | grep -E "REPEAT|repeat_command_completed"
```

Expected CLI output for the first check:

```json
{
  "matched": true,
  "payload": "anything",
  "payload_chars": 8,
  "too_long": false,
  "trigger": "repeat_after_me"
}
```

Expected log for a voice command:

```text
REPEAT command - executing directly (payload_chars=8 empty=False too_long=False latency_ms=..., no LLM needed)
```

Expected telemetry in `/var/log/robot-voice-metrics.jsonl`:

- `route_selected` with `category=REPEAT_COMMAND`, `route=command`
- `repeat_command_completed` with `trigger`, `payload_chars`, `empty`, `too_long`, `result_chars`, `latency_ms`
- `direct_command_completed` with `category=REPEAT_COMMAND`
- no `llm_request_started`/`llm_first_delta` for the repeat turn
- **Never** present: raw payload/answer text (`include_text=false`)

Hands-on voice checks (speak after "Hey Jarvis"; follow-up window stays open):

1. **"repeat after me anything"** -> says `anything` immediately with no filler/thinking wait.
2. **"repeat after me: Hello, World!"** -> says `Hello, World!` (case/punctuation preserved, no added period).
3. **Variants:** **"say after me hello"**, **"echo hello"**, **"repeat what I said we are live"**, **"copy me hello"**, **"repeat back to me good night"**, and **"repeat me hi"** -> say the payload.
4. **Payload isolation:** **"repeat after me stop moving"** / **"repeat after me take a picture"** / **"repeat after me what time is it"** -> speaks those words only; motors/camera/time router do not run.
5. **Empty and too long:** **"repeat after me"** / **"repeat after me please"** -> asks `"What would you like me to repeat?"`; a payload over `max_chars` -> `"That's too long for me to repeat."`
6. **Non-trigger checks:** **"say hello"**, **"repeat a joke"**, **"repeat the time"**, **"copy that"**, **"say that again"** -> normal chat path (not echo). **"don't repeat after me hello"** -> normal chat path.
7. **Rollback check:** set `[repeat_command] enabled = false`, `sudo systemctl restart ai-chatbot`, say "repeat after me hello" -> normal chat path; restore `true` and restart.

See [docs/plans/REPEAT_COMMAND_PLAN.md](docs/plans/REPEAT_COMMAND_PLAN.md) for trigger grammar, privacy details, and validation evidence.

---

## Android Companion App and Remote API Verification

Automated coverage lives in `tests/unit/test_robot_api.py` (HTTPS/TLS material,
health/auth, live aggregation, diagnostics, motion/explore/volume/assistant/
listen/reset, camera snapshot/stream multipart, pairing request/code/lockout/
expiry/rate-limit/QR overlay/hashed tokens/self-unpair, SSE snapshots, SSE/MJPEG
framing, confirmed shutdown/reboot with injected power runner, mDNS
properties/lifecycle), `tests/unit/test_camera_lease.py` (JPEG frame parser,
capture request staleness, stream lease yielding, capture-slot priority,
`rpicam-vid`-like session framing/preemption), and chatbot tests for
`TEXT_QUERY`, `ANNOUNCE`, and `POWER_PREP` in
`tests/unit/test_chatbot_client.py`. Android JVM tests live under
`android/app/src/test` (`PairingQrTest`, `CertificatePinningTest`,
`DiscoverySubnetTest`, `RobotRepositoryTest` - 23 unit tests) and instrumented
Compose tests in `android/app/src/androidTest/java/dev/shatrox/robot/UiScreensTest.kt`
(7 screen tests covering Onboarding, Home, Drive, Assistant, Health, and Settings).

Local checks:

```bash
PYTHONDONTWRITEBYTECODE=1 pytest -v
python3 -m py_compile python/*.py
python3 -m ruff check python/ tests/

cd android
export ANDROID_HOME=/path/to/Android/Sdk
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export JAVA_HOME=/path/to/jdk-21
./gradlew --no-daemon :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am instrument -w -e class dev.shatrox.robot.UiScreensTest \
  dev.shatrox.robot.test/androidx.test.runner.AndroidJUnitRunner
```

On the Pi after deploy + step 08 + restart:

```bash
sudo systemctl status shatrox-api
sudo ls -l /etc/ai-chatbot/api-tls /etc/ai-chatbot/api.token /etc/ai-chatbot/api_tokens.json
# expect 0600 root:root for cert/key/server_id/token/token-store (dir 0700)
curl -sk https://127.0.0.1:8081/api/v1/health
# expect {"status":"ok","service":"shatrox-api","api_version":1,"enabled":true,...}
sudo grep -A16 '^\[api\]' /etc/ai-chatbot/config.ini
sudo journalctl -u shatrox-api -n 100 --no-pager
sudo bash scripts-helpers/verify-robot.sh   # includes API service/TLS/health/info checks
```

Expected logs for the API:

```text
Shatrox API listening on https://0.0.0.0:8081 (enabled=True, robot=..., id=...)
GET /api/v1/health -> 200 (... ms)
POST /api/v1/pair/request -> 200 (... ms)
POST /api/v1/pair -> 200 (... ms)
GET /api/v1/info -> 200 (... ms)
GET /api/v1/live -> 200 (... ms)
GET /api/v1/camera/stream -> 200 (... ms)
POST /api/v1/system/power -> 202 (... ms)
```

Access logs contain only method, path, HTTP status, and latency; tokens, pairing
codes, query strings, and request bodies are never logged.

Hands-on pairing/control checks on a physical Android 17 phone:

1. **Discovery:** launch the app with no saved pairing; confirm Nearby robots
   lists `_shatrox._tcp` robots (or use **Enter address manually** with the
   robot IP and port `8081`).
2. **Start pairing from app:** tap **Pair**; verify the robot screen switches
   to `PAIRING MODE` with QR code, large 6-digit code, safety fingerprint, and
   countdown, and the robot speaks: `Pairing mode. Scan the QR code on my screen
   or enter the six digit code in the app.`
3. **QR pairing:** scan the robot QR with the app; confirm certificate pins,
   pairing completes, robot speaks `Your phone is now paired.`, screen briefly
   shows `PHONE PAIRED`, and the app opens **Home** showing the robot name.
4. **Manual code pairing (second device or camera denied):** confirm the app
   shows the same 64-bit `XXXX-XXXX-XXXX-XXXX` safety fingerprint as the robot
   screen, enter the
   6-digit code, check the fingerprint confirmation box, and pair. Verify wrong
   codes report remaining attempts (max 5) and lock out with robot speech
   `Pairing failed.`; let a window expire to verify HTTP 410/`pairing_expired`
   and `Pairing timed out.`; confirm robot-busy returns 409 without changing
   the screen, and repeated pair requests return 429 rate limit.
5. **Security:** inspect `/etc/ai-chatbot/api_tokens.json`; confirm only
   SHA-256 hashes and device metadata are stored (no plaintext token). Confirm
   insecure/certificate-mismatched connections fail and app shows a
   fingerprint-mismatch error rather than connecting.
6. **Home:** verify the live animated robot face, dual-arc front sonar radar,
   quick actions (`Capture`, `Explore`, `Come here`, `Listen`),
   latest camera snapshot (tap for pinch-to-zoom viewer), and last Q&A card.
7. **Drive and Assistant:**
   - **Drive:** test TopAppBar and center **STOP**, `60/80/100%` speed presets,
     **Hold** mode dead-man driving (`hold_drive` D-Pad and continuous
     `drive_twist` Virtual Analog Thumbstick for smooth curves; confirm motors
     stop silently on release and within ~550 ms if heartbeats stop), **Step**
     mode (D-Pad only, no stick toggle), **Tune** sheet (step duration, turn
     angle, obstacle behavior), **Volume** sheet, **Explore** (with 3-zone APF
     caution steering), and press-and-hold **Mic PTT**.
   - **Assistant:** verify conversation bubble thread, quick command chips,
     typed commands (`what time is it`, `find my phone`, `check your vitals`),
     press-and-hold **Mic PTT**, and **Reset** conversation.
8. **Live camera and Landscape FPV:** enable the Drive MJPEG viewport
   (`Low`/`Medium`/`High` quality) and verify frames update while driving.
   Toggle **Landscape FPV** and verify full-bleed HUD/controls respect display
   cutouts and system bars, and Exit/Back returns cleanly to portrait. Trigger
   `CAMERA_CAPTURE` or vision search during streaming; with `[camera]
   hub_enabled = true` (`shatrox-camera.service`), confirm the still capture
   succeeds in `< 50 ms` warm with **zero stream restart** (and with
   `hub_enabled = false` rollback, confirm `camera_lease` pauses/reconnects
   cleanly with no orphan `rpicam-vid`). Confirm Emergency Stop acts
   immediately while streaming, backgrounding pauses the stream, and returning
   to foreground resumes it with visible `CONNECTING`/`ERROR`/retry states.
9. **Health (Pulse):** pull-to-refresh and tap **Full Check**; verify status
   banner, 2x2 telemetry gauges (CPU thermal, memory, storage, 5V power/uptime),
   8-service grid, collapsible Network/Hardware/System accordions (showing
   `n/a`/`Unknown` rather than fabricated defaults when telemetry is absent),
   and temporary camera capture cleanup.
10. **Away-from-home hotspot auto-roaming:** add a phone hotspot on the Pi with
    `sudo add-wifi.sh "<HotspotSSID>"` (default priority `-10`, 2.4/5 GHz,
    WPA2/WPA3). Away from home Wi-Fi, enable the hotspot and confirm the Pi
    connects, `MdnsAdvertiser` rebinds `_shatrox._tcp.local`, and the app
    auto-roams via mDNS + `/24` local-subnet probe (verifying the pinned
    fingerprint + `server_id`) with no re-pairing. Confirm Settings **Find on
    network** and **Switch address** also work manually.
11. **Power:** in Settings open **Shut down robot** / **Reboot robot**; verify
    power buttons disable while an action is busy, the confirmation dialog
    requires hold-to-confirm, robot speaks `Shutting down in 3 seconds.` /
    `Rebooting in 3 seconds.`, motors stop first, app disables controls and
    shows reconnecting/offline state, and reboot reconnects after the Pi
    returns. Test `power_prep_failed` by stopping motor and chatbot services
    briefly (API returns 503 without powering off).
12. **Unpair:** tap **Unpair phone**; confirm the app clears the pairing
    and the robot rejects that device token (HTTP 401). Verify **Forget robot
    locally** clears only phone data and leaves server tokens intact.
13. **Themes:** switch System / Light / Dark in Settings; verify all screens
    follow WCAG AA Tactile Amber brand colors in both light and dark modes and
    survive rotation/restart.
14. **Rollback:**
    - **API:** set `[api] enabled = false` in `/etc/ai-chatbot/config.ini`,
      `sudo systemctl restart shatrox-api`, verify `/api/v1/health` returns 200
      with `enabled=false` and `/api/v1/live` returns 503 `api_disabled`; restore
      `true` and restart. For full stop: `sudo systemctl disable --now shatrox-api`.
    - **Camera hub:** set `[camera] hub_enabled = false` in
      `/etc/ai-chatbot/config.ini`, run `sudo systemctl disable --now shatrox-camera`
      and `sudo systemctl restart ai-chatbot shatrox-api` (or rerun
      `sudo ./setup.sh --force --step 08`), verify `/api/v1/info` reports
      `camera_hub_enabled = false`, confirm live MJPEG + `verify-robot.sh` pass
      via `camera_lease`/`rpicam-*` with no orphan `rpicam-vid`, then restore
      `hub_enabled = true` and rerun step 08.

See [docs/ANDROID_APP.md](docs/ANDROID_APP.md) for the complete API/pairing/stream
reference and [docs/results/ANDROID_APP_RESULTS.md](docs/results/ANDROID_APP_RESULTS.md)
for validation evidence.
