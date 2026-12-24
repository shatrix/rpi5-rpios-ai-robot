# AGENTS.md - RPi 5 AI Robot (`rpi5-rpios-ai-robot`)

Guide for AI agents working on this repo: automated setup and runtime stack for a Raspberry Pi 5 AI robot on Raspberry Pi OS 64-bit (Debian 13 / Trixie or Bookworm), ported from `meta-shatrox-rpi`. 3D enclosure files live in `shatrix/rpi5_robot_openscad`.

## 1. Repo Shape & Docs To Read
- **Source of truth is the repo**, not installed copies on the Pi. Edit repo files, deploy, and reinstall via step `08`.
- `setup.sh` / `deploy-to-rpi.sh`: Stateful root installer (`scripts/00-..` through `11-..`, state lib `scripts/lib/setup-state.sh`) and rsync deploy helper.
- `python/`: Runtime daemons (`robot_ipc.py`, `ai-chatbot.py`, `tts_stream.py`, `voice_metrics.py`, `system_tools.py`, `system_diagnostics.py`, `filler_audio.py`, `stop_control.py`, `shatrox-buttons.py`, `motor_controller.py`, `WavesharePCA9685.py`) and `requirements.txt`.
- `qml/`: QtQuick 2.15 robot face (`shatrox-display.qml`, `shatrox-display-start`, `shatrox-touch-monitor`, `shatrox-volume-monitor`); QML boots with the Rox app-icon badge installed to `/usr/share/shatrox/brand/`.
- `brand/`: canonical Shatrox visual identity (`v1.3 - Rox the Rover Kid`): Rox mascot + Shatrox lockups (dark/light/tagline/mono), app icon, brand sheet, SIL OFL fonts, vector sources, builder, and usage rules in `brand/README.md`; generated SVGs are outlined and must not be redrawn/recolored.
- `services/`: 8 systemd unit files + `ollama-override.conf` installed to `/etc/systemd/system/`.
- `scripts-helpers/`: `speak`, `explore`, `detect-audio.sh`, `startup-sound.sh`, `test-motors.sh`, `verify-robot.sh`, `voice-bench`, `voice-bench-corpus.json`, `record-human-corpus`, and deprecated `import-ollama-models.sh`.
- `tools/phase1-gates/`: curated non-runtime Phase 1 gate/soak/acoustic-session/phone-analysis harnesses + README; run on Pi for hardware/mic/model regression, not installed by step 08.
- `config/` & `configs/`: Default `ai-chatbot.ini`, `logrotate-ai-robot`, `tmpfiles-ai-robot.conf`, and `sysctl-ai-robot.conf` (`vm.swappiness=10` for zram/llama-server memory stability).
- **Docs:** `README.md` (overview; tagline lockup header + brand sheet), `brand/README.md` (visual identity usage rules/assets), `docs/HARDWARE_CONNECTIONS.md` (wiring/pinout reference), `docs/VOICE_ARCHITECTURE.md` (Phase 1 + Pulse component/state/sequence/deployment Mermaid diagrams), `docs/VOICE_PHASE0_BASELINE.md` (measured Phase 0 baseline), `docs/VOICE_PHASE1_RESULTS.md` (Phase 1 results and passed gate status), `docs/VOICE_PHASE1_GATE_CLOSURE.md` (gate-closure runbook), `docs/VOICE_ROADMAP.md` (planned/not implemented Phase 2 acoustic robustness and Phase 3 Brave web search), `docs/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md` (implemented pre-Phase-2 Pulse design/confirmed decisions), `docs/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md` (Pulse local/Pi validation and package notes), `VERIFICATION_GUIDE.md` (hands-on test cases and expected log patterns), `models/model-urls.txt`.

## 2. Hardware & GPIO Pinout Rules
Target: **RPi 5 (4GB+ RAM, `aarch64`)** + official Active Cooler. GPIO uses **`/dev/gpiochip4`** with `gpiod >= 2.0.0` (`gpiod.request_lines`).
- **3.5" SPI Touch Display (`piscreen`):** SPI0 (GPIO 8, 9, 10, 11), DC=24, RST=25, Backlight PWM=18, Touch CS=7 (`SPI0_CE1`), Touch IRQ=17. Overlay in `/boot/firmware/config.txt`: `dtoverlay=piscreen,speed=18000000,drm,rotate=0,penirq_recheck_delay_usecs=100`.
- **Camera Module 3 (IMX708):** CSI-2 (`camera_auto_detect=1`). Mounted **upside-down**; captures must pass `--rotation 180` (`rpicam-still`, fallback `libcamera-still`).
- **Audio:** USB mic + speakers (ALSA card 0, `/etc/asound.conf`, mixer controls `Speaker` and `Mic`; `startup-sound.sh` / step 03 sets `Mic Capture Volume` to `30` for better wake-word and stop range).
- **Buttons (`shatrox-buttons.py`, internal pull-up, active-low, 50ms debounce):** `K1`=GPIO 5 (hold-to-talk + toggle fallback + 15s timeout; immediate emergency stop while robot is moving), `K2`=GPIO 6 (greeting), `K3`=GPIO 13 (camera vision), `K4`=GPIO 19 (fun sound), `K8`=GPIO 26 (countdown + `shutdown -h now`). No physical K5/K6/K7 buttons are mapped.
- **Waveshare Motor HAT:** I2C1 GPIO 2 (SDA) / 3 (SCL), PCA9685 at **`0x40`** (50 Hz) -> TB6612FNG: Ch A Left (2 motors parallel) `PWMA=0, AIN1=1, AIN2=2`; Ch B Right (2 motors parallel) `PWMB=5, BIN1=3, BIN2=4`. Separate 7.2V NiMH/2S LiPo battery for motors only.
- **Dual Ultrasonic Sensors (3.3V HC-SR04-P ONLY; 5V echo damages RPi5 GPIO):** Left-front Trig=GPIO 22 / Echo=GPIO 23; Right-front Trig=GPIO 16 / Echo=GPIO 12.
- **Pin Conflict Rules (DO NOT VIOLATE):**
  - **NEVER use GPIO 4 (Pin 7):** causes phantom touch events with `piscreen`/ADS7846.
  - **Reserved:** GPIO 2-3 (I2C), 7-11, 17, 18, 24, 25 (display/touch). **Unused safe GPIOs:** 20, 21, 27.

## 3. Software Architecture & IPC

### Systemd Services (all run as `root`)
| Service | Installed Target | Role |
|---|---|---|
| `llama-server.service` | `/usr/local/bin/llama-server` | Default local multimodal LLM/VLM server (Cortex-A76 + KleidiAI, `:8080`, `model.gguf` + `mmproj.gguf`) |
| `ollama.service` | Ollama daemon | Optional alternative LLM runtime (disabled when `[llm] backend = llamacpp`) |
| `ai-chatbot.service` | `/usr/local/bin/ai-chatbot.py` | Wake word, PyAudio/VAD, VOSK ASR, command router, LLM/VLM client, camera, Piper TTS |
| `shatrox-buttons.service` | `/usr/local/bin/shatrox-buttons.py` | GPIO K1-K4/K8 monitor -> `ai-chatbot.sock` or `speak` |
| `shatrox-display.service` | `/usr/local/bin/shatrox-display-start` -> `/usr/share/shatrox/shatrox-display.qml` | Qt5 EGLFS/KMS 480x320 face UI (`QML_XHR_ALLOW_FILE_READ=1`) |
| `shatrox-touch-monitor.service` | `/usr/local/bin/shatrox-touch-monitor` | Polls `/proc/interrupts` for `ads7846` IRQ delta >= 3 (2s debounce) -> laugh |
| `shatrox-volume-monitor.service` | `/usr/local/bin/shatrox-volume-monitor` | Polls `amixer -c 0 get Speaker` every 500ms for QML badge |
| `shatrox-motor-control.service` | `/usr/local/bin/motor_controller.py` | PCA9685 drive + 10 Hz dual-ultrasonic avoidance + socket server |
| `startup-sound.service` | `/usr/local/bin/startup-sound.sh` | Oneshot: sets `Speaker` to 65% and speaks boot greeting |

### IPC Contracts & Important Paths
- **Runtime IPC Directory (`/run/ai-robot`, `0755 root:root` via `/etc/tmpfiles.d/shatrox-robot.conf`):**
  - **`/run/ai-robot/ai-chatbot.sock`** (plain text, buttons/helpers -> chatbot): `START_RECORDING`, `STOP_RECORDING`, `CAMERA_CAPTURE`, `STOP_MOTION`, `EXPLORE`, `STATUS`, `RESET`.
  - **`/run/ai-robot/shatrox-motor-control.sock`** (JSON, `system_tools.py` / `test-motors.sh` -> motor): `move_forward`, `move_backward`, `turn_left`, `turn_right`, `stop`, `get_distance`, `get_sensors`, `test_motors`, `set_obstacle_behavior` (`stop_only`|`backup`|`backup_and_turn`), `get_obstacle_behavior`, `explore_start`, `explore_stop`, `get_status`.
  - **QML File-Polled IPC** (`XMLHttpRequest` `file://`, written via `python/robot_ipc.py` with `flock` + `mkstemp` atomic replace): `/run/ai-robot/state.json` (200ms, versioned `{version, state, text, question, answer, event, event_ts, owner, ts}` for speech/expression/Q&A drawer), `/run/ai-robot/motion.json` (150ms, versioned `{version, action, obstacle, ts}` from `motor_controller.py` for turn gaze & obstacle reflexes), `/run/ai-robot/qa-display.txt` (500ms legacy fallback), `/run/ai-robot/photo-trigger` + `/run/ai-robot/latest-photo.jpg` (200ms, 5s viewfinder overlay), `/run/ai-robot/touch-trigger` (100ms, laugh), `/run/ai-robot/volume-status` (500ms), `/sys/class/thermal/thermal_zone0/temp` (1000ms), `/run/ai-robot/display.log`.
  - **Work dirs:** `/run/ai-robot/recordings/` (`0750`), `/run/ai-robot/camera/` (`0755`).
- **System Paths:** `/boot/firmware/config.txt`, `/etc/asound.conf`, `/etc/ai-chatbot/config.ini`, `/etc/sysctl.d/99-ai-robot.conf`, `/etc/tmpfiles.d/shatrox-robot.conf`, `/usr/share/shatrox/brand/shatrox-app-icon-512.png`, `/etc/logrotate.d/ai-robot`, `/etc/systemd/system/ai-chatbot.service.d/backend.conf`, `/etc/systemd/system/ollama.service.d/override.conf`, `/usr/share/llama-models/{model.gguf,mmproj.gguf}`, `/var/cache/ai-chatbot/fillers/`, `/var/cache/ai-chatbot/telemetry-context.json`, `/var/log/robot-voice-metrics.jsonl`, `/var/lib/ai-chatbot/voice-benchmark/`, `/var/lib/ai-chatbot/voice-corpus/`, `/var/lib/ai-chatbot/voice-corpus-synthetic/`, `/usr/share/vosk-models/default`, `/usr/share/piper-voices/default.onnx`, `/usr/share/openwakeword-models/`, `/usr/local/bin/record-human-corpus`, `/var/lib/rpi5-ai-robot/setup-state.json`.
- **Voice telemetry config (`[telemetry]`):** additive JSONL instrumentation; `include_text=false` by default so raw transcripts are never logged. `voice-bench` is read-only/side-effect-free (no actions executed) and uses the fixed corpus in `scripts-helpers/voice-bench-corpus.json`; real human recordings in `/var/lib/ai-chatbot/voice-corpus/<id>.wav` override fixtures (guided 30-phrase recorder: `sudo record-human-corpus`). Measured true-human WER/router accuracy and phone acoustic calibration are in `docs/VOICE_PHASE1_RESULTS.md`.

### Runtime Pipelines
- **Voice & AI (`ai-chatbot.py` + `system_tools.py` + `tts_stream.py`):**
  - States: `WAKE_LISTENING` -> `WAKE_DETECTED` -> `LISTENING` -> `TRANSCRIBING` -> `ANSWERING` -> `SPEAKING` -> `WAKE_LISTENING`/`IDLE`, plus `FOLLOW_UP` (5 s no-wake-word listening window after replies) and `CAMERA`. Follow-up is skipped while motion/explore/vision motion is active; exit phrases end it; `post_tts_listen_delay=0.4`.
  - Phase 1 streaming: local `llama-server` SSE tokens (`_llamacpp_chat_stream`) feed `SentenceChunker` -> `TTSStreamer` (per-sentence prefetch Piper synthesis + aplay in process groups); canceled turns kill active piper/aplay groups, clear queues, and keep only completed spoken sentences in history. `[streaming] llm_stream` / `tts_streaming` feature flags default off in code and true in production template.
  - Phase 1 cancellation: K1 during transcribing/answering/speaking calls `_cancel_current_turn` (sets turn cancel event, stops filler/TTS streamer, ends turn `cancelled`) and starts a fresh K1 recording (ring-buffer pre-roll for normal K1; clears ring buffer on barge-in so TTS tail is not captured). Turn IDs guard old workers from mutating new turns; `STOP_MOTION`/emergency stop also cancels active work.
  - Phase 1 audio hygiene: wake loop uses filtered `scipy.signal.decimate` 48 kHz -> 16 kHz; `[conversation] wake_chime_mode` supports `blocking`/`async`/`off`; K1 records prepend `pre_roll_seconds` (default 0.3 s).
  - Single PyAudio stream on device `0` at 48 kHz mono int16 (3840 frames/read), decimated 3x to 16 kHz for OpenWakeWord, optional `webrtc_noise_gain`, and `pysilero_vad` (512-sample chunks).
  - `recording_lock` gives K1 button priority and disables VAD; `wake_word_paused` + 1.5s `tts_cooldown_until` + `tts_lock` blocks TTS self-triggers; `recording_watchdog` (5s poll, 20s stuck limit) clears stale recording/display state.
  - 2-stage router: Stage 1 regex (`detect_command_category`) bypasses LLM for `CAMERA_COMMAND`, `MOTOR_STOP` (checked before `SHUTDOWN_COMMAND`), `MOTOR_EXPLORE`, `VISION_SEARCH`, `VISION_COME_HERE` (vision navigation runs in a daemon worker thread with per-run `threading.Event` cancel handle so voice `"stop"` / `K1` can interrupt mid-run), plus `SYSTEM_DIAGNOSTICS` (Pulse, checked last so explicit action commands keep precedence). Stage 2 uses Ollama tool-calling (`temperature=0.3`) for volume/time/date/shutdown/motor/distance. Non-commands run multi-turn chat (`conversation_history[-6:]`, `temperature=0.7`).
  - Pulse self-awareness/diagnostics (`system_diagnostics.py` + `system_tools.py` + `ai-chatbot.py`): deterministic normalized-transcript parser with compiled regex/keyword rules, weighted confidence threshold, general-knowledge/negative guards, and per-intent focus; common direct answers bypass `llama-server` for vitals (temp/CPU/RAM/swap/throttle/PMIC 5V rail; motor battery unavailable), storage, network/online, private local IP, devices/services, aggregate self-check, system info, and explicit `run full diagnostic`. Combined intents compact to <=2 warning-first ASCII sentences; full diagnostic adds a temporary validated/deleted camera capture while remaining read-only/no-motion/no-volume/no-shutdown. Feature flag `[diagnostics] enabled` (template true, code fallback false; step 08 migrates section and preserves explicit false); telemetry emits `route_selected`/`diagnostic_completed`/`direct_command_completed` and privacy-safe `diagnostic_route_missed(hint, question_chars)` without raw question/IP/hostname/SSID/data. `get_system_status()` is tool-ready but not in the LLM tool schema yet (deterministic-only v1).
  - Stop controls while moving: K1 becomes an immediate emergency stop (no recording) whenever `motion.json` is non-idle, explore mode is active, or vision navigation is running; `STOP_MOTION` socket command triggers the same path. While moving, `stop_control.py` runs a VOSK grammar listener (`voice_stop_enabled`) for stop phrases without requiring the wake word plus an adaptive double-clap detector (`clap_stop_enabled`, enabled by default after RPi 5 verification and configurable if false triggers occur). Emergency stop cancels vision/explore, calls `motor_stop()`, and clears motion state.
  - Unified `ollama_chat()` helper defaults to native local `llama-server` (`[llm] backend = llamacpp`, `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf`, `127.0.0.1:8080`, OpenAI `/v1/chat/completions`, `vision_resolution=336x252`, `nav_vision_resolution=280x210`), with optional `ollama` local/LAN fallback.
  - Pre-cached filler audio (`filler_audio.py`, `[fillers]` config) synthesizes WAVs once on startup to `/var/cache/ai-chatbot/fillers/` and plays non-blocking `aplay` clips during LLM/VLM waits, terminating active playback before final TTS.
- **Motor Control (`motor_controller.py`):**
  - Phase 1 socket timed commands (`move_forward`, `move_backward`, `turn_left`, `turn_right`) return immediately with `async: true`; a generation-checked timer thread stops after the duration, and `stop()`/new motion/avoidance/explore invalidates older generations. Direct Python methods (`move_forward`, `turn_left`, ...) retain blocking behavior for tests/demo. Tool replies are naturalized before TTS (e.g. "Okay, moving forward for 2 seconds.").
  - 10 Hz dual-sensor loop (`OBSTACLE_DISTANCE_CM=20`, `gpiod` `Edge.BOTH` kernel timestamps, `50ms` inter-sensor acoustic gap, `2`-hit confirmation) protected by `_sensor_lock` (socket `get_status`/`get_distance`/`get_sensors` return cached readings); triggers avoidance **only when `is_moving_forward` is True**. `backup_and_turn` (default) reverses 1.0s at 50% and turns away from the blocked side (alternates if both blocked; auto-resumes forward in `explore_mode`).
  - Hardcoded calibration: `MIN_MOTOR_THRESHOLD=60`, `LEFT_SPEED_COMPENSATION=1.2`, `MECANUM_TURN_DURATION_90DEG=0.65`.
  - **Polarity:** `turn_left()` drives Left fwd + Right rev; `turn_right()` drives Left rev + Right fwd. Matches physical wiring; do not invert without testing on hardware.

## 4. Setup Flow & Deployment
- **Deploy cycle:** `./deploy-to-rpi.sh <RPI_IP> [user]` -> on Pi run `sudo ./setup.sh --force --step 08` (MD5 `smart_install`) -> `sudo systemctl restart <affected-services>`.
- **Setup steps (`scripts/00`..`11`):** 00 prep, 01 apt deps, 02 `config.txt`, 03 ALSA, 04 Ollama config/install, 05 VOSK, 06 Piper, 07 camera, 08 install services, 09 pull local models, 10 wake word/VAD, 11 motor/I2C setup.
- **Options (`./setup.sh --help` is authoritative):** smart mode skips steps in `setup-state.json` (needs `jq`); `--step N` / `--from-step N`; `--reconfigure`; `--reset-state`; `--force` resets step state **only** when used without `--step` or `--from-step`.

## 5. Known Code-vs-Config Traps
1. **`motor_controller.py` optional `/etc/motor-control/config.ini`:** `motor_controller.py` reads optional `[sensors] obstacle_distance_cm`, `[motors] default_speed`, and `[avoidance] behavior` overrides from `/etc/motor-control/config.ini`, falling back to verified calibrated module constants (`MIN_MOTOR_THRESHOLD=60`, `LEFT_SPEED_COMPENSATION=1.2`, `MECANUM_TURN_DURATION_90DEG=0.65`, pins).
2. **Python 3.13 + `openwakeword`:** Install `openwakeword>=0.6.0` with `--no-deps` on Python 3.13 / `aarch64` so it uses `onnxruntime` without trying to build `tflite-runtime`.
3. **Runtime quirks:** ADS7846 touch pen-down is unreliable, hence `shatrox-touch-monitor` polls `/proc/interrupts`; on 4GB RPi 5, keep `[llm] think = false` and `keep_alive = -1` so `qwen3.5` does not stall on thinking tokens or cold reloads. `services/llama-server.service` sets `--cache-ram 0` (llama.cpp 1.2.0-dev prompt cache grew RSS ~38-78 MiB per request on the 4 GB Pi; disabling it keeps RSS flat during the 60-min soak). Verified Phase 1 baseline also uses `[wake_word] threshold = 0.5`, `audio_auto_gain = 0`, `audio_noise_suppression = 0`; setup step 08 migrates old prompt, threshold `0.3`, and audio `15`/`2` defaults automatically.
4. **Pulse audio check:** while `ai-chatbot` holds the USB microphone, `arecord -l` normally reports `Subdevices: 0/1`; Pulse treats the card as present/busy (not missing) when running as the service user. Pulse checks run as root in `ai-chatbot` because the motor Unix socket is `0660`; manual live snippets need `sudo`.

## 6. Verification & Debugging
Automated unit, contract, and mocked-E2E tests live in `tests/` (configured in `pyproject.toml`, gated by `.github/workflows/ci.yml`), plus on-device live verification in `scripts-helpers/verify-robot.sh`:
```bash
# Local automated checks (runs without Pi hardware)
pytest -v
python3 -m py_compile python/*.py
bash -n setup.sh deploy-to-rpi.sh scripts/*.sh scripts/lib/*.sh scripts-helpers/*.sh scripts-helpers/speak scripts-helpers/explore qml/shatrox-display-start qml/shatrox-touch-monitor qml/shatrox-volume-monitor

# On RPi 5 (full live health, hardware bus, IPC, and SLA smoke suite)
sudo bash scripts-helpers/verify-robot.sh           # Desk-safe (no motor motion)
sudo bash scripts-helpers/verify-robot.sh --with-motion

# On RPi 5 (Phase 0 read-only voice baseline + telemetry summary)
sudo voice-bench --label phase0-baseline --repeats 3
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl

# Targeted Pi checks
sudo systemctl status llama-server ai-chatbot shatrox-buttons shatrox-display shatrox-touch-monitor shatrox-volume-monitor shatrox-motor-control
sudo journalctl -u <service> -f
sudo i2cdetect -y 1                 # Expect PCA9685 at 0x40
gpioinfo -c gpiochip4               # Verify shatrox-buttons & motor-sensor lines
cat /run/ai-robot/state.json        # Check structured display state
cat /run/ai-robot/motion.json       # Check motor & obstacle reflex state
sudo bash scripts-helpers/test-motors.sh

# Pulse read-only diagnostics (root for motor socket /dev/gpio access)
sudo python3 /usr/local/bin/system_diagnostics.py "check your vitals"
sudo python3 /usr/local/bin/system_diagnostics.py "check your devices"
sudo python3 /usr/local/bin/system_diagnostics.py "run full diagnostic"
```
Logs: `/var/log/robot-ai.log`, `/var/log/shatrox-motor.log`, `/var/log/robot-voice-metrics.jsonl`, `/var/log/rpi5-ai-robot-setup.log`, `/run/ai-robot/display.log`.

## 7. Core Rules, Git & Communication
- **Verify first:** Read files before claiming facts. Do not infer behavior from names or README alone.
- **Minimal scope:** Tie changes strictly to the request; preserve unrelated/WIP edits, public interfaces, calibration values, and existing style. Only remove dead code/docs made obsolete by your change.
- **Keep docs in sync:** If changing GPIOs, IPC sockets/files, or systemd units, update `docs/HARDWARE_CONNECTIONS.md`, `README.md`, `scripts/08-install-services.sh`, and this `AGENTS.md`.
- **Destructive actions (require explicit approval):** Deleting files outside scope, rewriting git history, force push, hard reset, hardware/firmware writes, or modifying system state outside the repo.
- **Public repo & Git:** Never expose real LAN/WAN IPs, hostnames, credentials, tokens, or EXIF metadata (use `<RPI_IP>`, `<OLLAMA_HOST>:11434`). Never add `Co-authored-by` or AI attribution. Never commit, branch, tag, or push unless explicitly asked.
- **Commit messages:** When a commit is explicitly requested, use a meaningful subject plus concise body explaining what changed, why, and how it was verified. Keep the complete message to **10 lines or fewer** including blank lines. No AI attribution.
- **Communication:** Plain ASCII by default. No filler, apologies, or leading narration. State what changed, why, and how it was verified; separate facts from assumptions.
- **Verify facts yourself first:** The robot Pi is reachable over SSH with passwordless sudo for deploy/verification; check repo files, config, hardware, logs, and live behavior directly before asking the user for facts that can be verified. Never write the real robot IP/hostname/secrets into repo files or docs.

## 8. Voice Upgrade Project Rules (Phase-Gated)

- **Production gates for every phase/sub-phase:** Additive or measurable upgrade only; preserve all existing capabilities. Use feature flags and a one-step rollback. Measure on the real Pi 5 under `llama-server` load with p50/p95/max, success counts, temperature/frequency/throttle/RSS/swap, artifact/config/model hashes, and sufficient repeats. Keep local `pytest`, `py_compile`/`bash -n`, Pi `verify-robot.sh` (`FAIL=0`, no new WARN), and 60-minute soak gates when applicable. Never lower a gate to pass.
- **Measurement discipline:** Separate quiet controlled measurements from normal household/noisy measurements; record both. Synthetic TTS corpus WER/router accuracy is a smoke baseline only; true human WER and acoustic/end-turn/barge-in tests require real room/mic recordings. Real recordings go in `/var/lib/ai-chatbot/voice-corpus/<id>.wav`. `voice-bench` must remain read-only/side-effect-free. Do not mark background benchmarks complete until they finish.
- **Locked product decisions:** Target is RPi 5 4 GB with the existing simple USB mic/speakers only (software AEC only; no hardware purchase assumed; if AEC fails its gate, keep K1 + follow-up and report). Phase 2/3 scope and proposed gates are recorded in `docs/VOICE_ROADMAP.md` (planned/not implemented). Pre-Phase-2 Pulse decisions: deterministic-only v1 (scoped LLM tool fallback only if real miss data warrants), quick read-only device check by default, explicit `run full diagnostic` read-only pass with temporary camera capture and no motor motion, <=2 warning-first sentences, local private IP only/no SSID, telemetry without IP/hostname/raw text, storage 85%/90% thresholds, motor battery reported unavailable until a voltage sensor exists. Keep pinned local `llama-server` `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf` as baseline unless a measured replacement is approved. English only for now. Web search uses Brave Search API (no LAN SearXNG/headless browser on the Pi). Follow-up listening defaults to every reply, 5 s timeout. Keep wake phrase "Hey Jarvis" for now; document custom OpenWakeWord training for later. Only shutdown requires spoken confirmation; explore does not.
- **Secrets handling:** Brave API key lives on the Pi in `/etc/ai-chatbot/secrets.env` (`0600 root:root`). It currently contains the raw key without a `BRAVE_API_KEY=` prefix; loaders must accept either format. Never print, log, or commit it.
- **Phase 0 artifacts:** Privacy-aware telemetry is in `python/voice_metrics.py` (`[telemetry]` config, `include_text=false` default, `/var/log/robot-voice-metrics.jsonl`); read-only baseline tool is `scripts-helpers/voice-bench` with `voice-bench-corpus.json`; measured baseline and methodology are in `docs/VOICE_PHASE0_BASELINE.md`.
