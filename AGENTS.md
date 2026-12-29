# AGENTS.md - RPi 5 AI Robot (`rpi5-rpios-ai-robot`)

Guide for AI agents working on this repo: automated setup and runtime stack for a Raspberry Pi 5 AI robot on Raspberry Pi OS 64-bit (Debian 13 / Trixie or Bookworm), ported from `meta-shatrox-rpi`. 3D enclosure files live in `shatrix/rpi5_robot_openscad`.

## 1. Repo Shape & Docs To Read
- **Source of truth is the repo**, not installed copies on the Pi. Edit repo files, deploy, and reinstall via step `08`.
- `setup.sh` / `deploy-to-rpi.sh`: Stateful root installer (`scripts/00-..` through `11-..`, state lib `scripts/lib/setup-state.sh`) and rsync deploy helper.
- `python/`: Runtime daemons (`robot_ipc.py`, `ai-chatbot.py`, `tts_stream.py`, `voice_metrics.py`, `system_tools.py`, `system_diagnostics.py`, `web_search.py`, `repeat_command.py`, `filler_audio.py`, `stop_control.py`, `shatrox-buttons.py`, `motor_controller.py`, `WavesharePCA9685.py`, `robot_api.py`, `camera_lease.py`) and `requirements.txt`.
- `android/`: Native Android companion app (`dev.shatrox.robot`, Kotlin/Jetpack Compose/Material 3, TLS pinning, QR/manual pairing, live MJPEG view, diagnostics, power controls, light/dark brand themes, Gradle wrapper, JVM and instrumented tests); sideload-only.
- `qml/`: QtQuick 2.15 robot face (`shatrox-display.qml`, `shatrox-display-start`, `shatrox-touch-monitor`, `shatrox-volume-monitor`); QML boots with the Rox app-icon badge installed to `/usr/share/shatrox/brand/` and shows the Android pairing overlay from `/run/ai-robot/pairing.json`.
- `brand/`: canonical Shatrox visual identity (`v1.3 - Rox the Rover Kid`): Rox mascot + Shatrox lockups (dark/light/tagline/mono), app icon, brand sheet, SIL OFL fonts, vector sources, builder, and usage rules in `brand/README.md`; generated SVGs are outlined and must not be redrawn/recolored.
- `services/`: 9 systemd unit files + `ollama-override.conf` installed to `/etc/systemd/system/` (`shatrox-api.service` is the 9th; Pulse `devices` checks the 8 core robot services).
- `scripts-helpers/`: `speak`, `explore`, `detect-audio.sh`, `startup-sound.sh`, `test-motors.sh`, `verify-robot.sh`, `add-wifi.sh`, `voice-bench`, `voice-bench-corpus.json`, `record-human-corpus`, and deprecated `import-ollama-models.sh`.
- `tools/phase1-gates/`: curated non-runtime Phase 1 gate/soak/acoustic-session/phone-analysis harnesses + README; run on Pi for hardware/mic/model regression, not installed by step 08.
- `config/` & `configs/`: Default `ai-chatbot.ini`, `logrotate-ai-robot`, `tmpfiles-ai-robot.conf`, and `sysctl-ai-robot.conf` (`vm.swappiness=10` for zram/llama-server memory stability).
- **Docs:** `docs/README.md` is the documentation index. Current reference docs live at the top level of `docs/`: `docs/HARDWARE_CONNECTIONS.md` (wiring/pinout reference), `docs/VOICE_ARCHITECTURE.md` (Phase 1 + Pulse + Phase 3 web-search + Repeat command + vision navigation + Android/remote API component/state/command-routing/sequence/deployment Mermaid diagrams), and `docs/ANDROID_APP.md` (Android app/API usage, TLS pairing, MJPEG, power, themes). Plans/roadmaps live in `docs/plans/`: `VOICE_ROADMAP.md` (planned/not implemented Phase 2 acoustic robustness; implemented/validated Phase 3 decisions), `PULSE_SYSTEM_DIAGNOSTICS_PLAN.md` (Pulse design/decisions), `REPEAT_COMMAND_PLAN.md` (deterministic echo command), `VISION_NAVIGATION_PLAN.md` (vision search/come-here hardening and speed plan), `ANDROID_APP_PLAN.md` (Android companion app + remote API plan), `MOTION_PERCEPTION_ROADMAP.md` (planned/not implemented tiered roadmap for smooth `Twist` motion, APF/VFH avoidance, `picamera2` hub, two-speed NCNN+VLM perception, world memory, and Tier 2 IMU/ToF/INA219 sensors), `ARM_UPGRADE_PLAN.md` (planned arm extension). Results/validation evidence live in `docs/results/`: `VOICE_PHASE0_BASELINE.md` (measured baseline/methodology), `VOICE_PHASE1_RESULTS.md` (Phase 1 results/gate status), `VOICE_PHASE1_GATE_CLOSURE.md` (gate-closure runbook), `PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md` (Pulse local/Pi validation), `WEB_SEARCH_RESULTS.md` (Phase 3 implementation/results/rollback), `VISION_NAVIGATION_RESULTS.md` (vision navigation hardening/benchmarks/Pi validation), `ANDROID_APP_RESULTS.md` (Android app/API validation). Root docs: `README.md` (overview; complete voice/socket command reference), `VERIFICATION_GUIDE.md` (hands-on tests/log patterns), `brand/README.md` (visual identity usage/assets), `models/model-urls.txt`.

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
| `shatrox-api.service` | `/usr/local/bin/robot_api.py` | HTTPS remote API + mDNS discovery, TLS pairing/revocable per-device tokens, SSE live snapshots, diagnostics proxy, MJPEG camera stream with camera lease, confirmed power actions |

### IPC Contracts & Important Paths
- **Runtime IPC Directory (`/run/ai-robot`, `0755 root:root` via `/etc/tmpfiles.d/shatrox-robot.conf`):**
  - **`/run/ai-robot/ai-chatbot.sock`** (plain text, buttons/helpers/API -> chatbot): `START_RECORDING`, `STOP_RECORDING`, `CAMERA_CAPTURE`, `STOP_MOTION`, `EXPLORE`, `STATUS`, `RESET`, `TEXT_QUERY: <text>` (typed command through normal router/TTS pipeline), `ANNOUNCE: <text>` (system speech via Piper with wake word paused, no history), `POWER_PREP` (quiet cancel active work + stop motors before power action).
  - **`/run/ai-robot/shatrox-motor-control.sock`** (JSON, `system_tools.py` / `test-motors.sh` -> motor): `move_forward`, `move_backward`, `turn_left`, `turn_right`, `hold_drive` (dead-man press-and-hold with 0.2..1.0 s TTL auto-stop), `stop`, `get_distance`, `get_sensors`, `test_motors`, `set_obstacle_behavior` (`stop_only`|`backup`|`backup_and_turn`), `get_obstacle_behavior`, `explore_start`, `explore_stop`, `get_status`.
  - **QML File-Polled IPC** (`XMLHttpRequest` `file://`, written via `python/robot_ipc.py` with `flock` + `mkstemp` atomic replace): `/run/ai-robot/state.json` (200ms, versioned `{version, state, text, question, answer, event, event_ts, owner, ts}` for speech/expression/Q&A drawer), `/run/ai-robot/motion.json` (150ms, versioned `{version, action, obstacle, ts}` from `motor_controller.py` for turn gaze & obstacle reflexes), `/run/ai-robot/qa-display.txt` (500ms legacy fallback), `/run/ai-robot/photo-trigger` + `/run/ai-robot/latest-photo.jpg` (200ms, 5s viewfinder overlay), `/run/ai-robot/touch-trigger` (100ms, laugh), `/run/ai-robot/volume-status` (500ms), `/sys/class/thermal/thermal_zone0/temp` (1000ms), `/run/ai-robot/display.log`.
  - **Work dirs:** `/run/ai-robot/recordings/` (`0750`), `/run/ai-robot/camera/` (`0755`).
  - **Pairing / camera arbitration:** `/run/ai-robot/pairing.json` and `pairing-qr.png` (`0600`, active pairing overlay), `/run/ai-robot/camera.device.lock`, `camera.capture.lock`, `camera.capture.request` (cross-process camera lease between MJPEG stream and still captures).
- **System Paths:** `/boot/firmware/config.txt`, `/etc/asound.conf`, `/etc/ai-chatbot/config.ini`, `/etc/ai-chatbot/api.token`, `/etc/ai-chatbot/api_tokens.json`, `/etc/ai-chatbot/api-tls/{cert.pem,key.pem,server_id}`, `/etc/sysctl.d/99-ai-robot.conf`, `/etc/tmpfiles.d/shatrox-robot.conf`, `/usr/share/shatrox/brand/shatrox-app-icon-512.png`, `/etc/logrotate.d/ai-robot`, `/etc/systemd/system/ai-chatbot.service.d/backend.conf`, `/etc/systemd/system/ollama.service.d/override.conf`, `/usr/share/llama-models/{model.gguf,mmproj.gguf}`, `/var/cache/ai-chatbot/fillers/`, `/var/cache/ai-chatbot/telemetry-context.json`, `/var/log/robot-voice-metrics.jsonl`, `/var/lib/ai-chatbot/voice-benchmark/`, `/var/lib/ai-chatbot/voice-corpus/`, `/var/lib/ai-chatbot/voice-corpus-synthetic/`, `/usr/share/vosk-models/default`, `/usr/share/piper-voices/default.onnx`, `/usr/share/openwakeword-models/`, `/usr/local/bin/record-human-corpus`, `/var/lib/rpi5-ai-robot/setup-state.json`.
- **Voice telemetry config (`[telemetry]`):** additive JSONL instrumentation; `include_text=false` by default so raw transcripts are never logged. `voice-bench` is read-only/side-effect-free (no actions executed) and uses the fixed corpus in `scripts-helpers/voice-bench-corpus.json`; real human recordings in `/var/lib/ai-chatbot/voice-corpus/<id>.wav` override fixtures (guided 30-phrase recorder: `sudo record-human-corpus`). Measured true-human WER/router accuracy and phone acoustic calibration are in `docs/results/VOICE_PHASE1_RESULTS.md`.

### Runtime Pipelines
- **Voice & AI (`ai-chatbot.py` + `system_tools.py` + `tts_stream.py`):**
  - States: `WAKE_LISTENING` -> `WAKE_DETECTED` -> `LISTENING` -> `TRANSCRIBING` -> `ANSWERING` -> `SPEAKING` -> `WAKE_LISTENING`/`IDLE`, plus `FOLLOW_UP` (5 s no-wake-word listening window after replies) and `CAMERA`. Follow-up is skipped while motion/explore/vision motion is active; exit phrases end it; `post_tts_listen_delay=0.4`.
  - Phase 1 streaming: local `llama-server` SSE tokens (`_llamacpp_chat_stream`) feed `SentenceChunker` -> `TTSStreamer` (per-sentence prefetch Piper synthesis + aplay in process groups); canceled turns kill active piper/aplay groups, clear queues, and keep only completed spoken sentences in history. `[streaming] llm_stream` / `tts_streaming` feature flags default off in code and true in production template.
  - Phase 1 cancellation: K1 during transcribing/answering/speaking calls `_cancel_current_turn` (sets turn cancel event, stops filler/TTS streamer, ends turn `cancelled`) and starts a fresh K1 recording (ring-buffer pre-roll for normal K1; clears ring buffer on barge-in so TTS tail is not captured). Turn IDs guard old workers from mutating new turns; `STOP_MOTION`/emergency stop also cancels active work.
  - Phase 1 audio hygiene: wake loop uses filtered `scipy.signal.decimate` 48 kHz -> 16 kHz; `[conversation] wake_chime_mode` supports `blocking`/`async`/`off`; K1 records prepend `pre_roll_seconds` (default 0.3 s).
  - Single PyAudio stream on the USB capture device (auto-selected, prefers USB input) at 48 kHz mono int16 (3840 frames/read), decimated 3x to 16 kHz for OpenWakeWord, optional `webrtc_noise_gain`, and `pysilero_vad` (512-sample chunks); automatically terminates/reopens PortAudio with backoff and restores USB mic capture gain (`Mic 30 cap`) on USB hot-unplug/replug (`[Errno -9988] Stream closed` / read failures).
  - `recording_lock` gives K1 button priority and disables VAD; `wake_word_paused` + 1.5s `tts_cooldown_until` + `tts_lock` blocks TTS self-triggers; `recording_watchdog` (2s poll; stuck after max(15s, configured max recording +5s) or LISTENING/FOLLOW_UP/WAKE_DETECTED without active recording for 5s) emits `recording_watchdog_recovery`, discards audio, closes the turn, clears QA/VAD/audio/turn fields, returns to `wake_listening`/`idle` with 2s cooldown. Wake-loop max-recording enforcement runs before VAD so VAD errors/stalls cannot trap `LISTENING`; K1 `START_RECORDING` also recovers a stale `LISTENING` state without active recording.
  - 2-stage router (`detect_command_category`, fixed priority order; complete command table in README Controls and Voice Commands and routing chart in `docs/VOICE_ARCHITECTURE.md` section 11): Stage 1 regex/parser branches execute directly for `REPEAT_COMMAND` (checked first when `[repeat_command] enabled=true` so payload command words are echoed, never executed), negation guard (`don't`/`never` + action verbs -> chat), explicit `WEB_SEARCH`/source-follow-up triggers (checked before action regexes so "search the web for how to shut down" is never hijacked), absolute `VOLUME_COMMAND` percentages (`set volume to 40%`, ASR-tolerant `volume to forty percent`, `sit volume to forty percent`, number words/digits/mute/max) parsed by `system_tools.parse_volume_percentage()` and executed directly via `set_volume()` with no LLM call, anchored `TIME_COMMAND`/`DATE_COMMAND`/`CAMERA_COMMAND`, `MOTOR_STOP` (checked before shutdown/explore), `SHUTDOWN_COMMAND` (two-turn spoken confirmation: asks `"Are you sure you want to shut down? Say yes to confirm or no to cancel."` and executes `shutdown_system()` only on affirmative reply; negative/cancel/timeout cancels cleanly), `MOTOR_EXPLORE`/`DISTANCE_QUERY` (anchored), implicit current-info `WEB_SEARCH` hints (`auto_search=true`), `VISION_SEARCH`/`VISION_COME_HERE` (background daemon worker with per-run `threading.Event` cancel handle so voice `"stop"` / `K1` interrupts mid-run), and `SYSTEM_DIAGNOSTICS` (Pulse, checked last so explicit action commands keep precedence). Stage 2 uses local LLM tool-calling (`temperature=0.3`) with only the matching category tool schema for `MOTOR_FORWARD`/`MOTOR_BACKWARD`/`MOTOR_LEFT`/`MOTOR_RIGHT` (speed/duration/angle) and relative `VOLUME_COMMAND` (`turn volume up`); no tool call returns a clarification. Non-commands run multi-turn chat without tools (`conversation_history[-6:]`, `temperature=0.7`).
  - Vision navigation (`system_tools.py` + `ai-chatbot.py`): `VISION_SEARCH`/`VISION_COME_HERE` run in daemon workers interruptible by voice stop/K1/`STOP_MOTION`; every async motor step uses `_run_vision_motion`/`_wait_for_motion_stopped` (poll `motion.json` until `stopped`; always stop on cancel/timeout), captures only after settle, retries camera/VLM once then aborts cleanly, uses `rpicam-still --immediate -t 50 -q 75 --thumb none` at `nav_vision_resolution=224x168`, exact-token VLM prompts with `temperature=0.0`/`num_predict=8`, restores starting heading after search miss, and searches toward last-seen side in come-here. Config keys `[camera] nav_vision_resolution`, `nav_capture_timeout_ms`, `nav_jpeg_quality`, `nav_immediate_capture`; step 08 migrates old `280x210` to `224x168` and preserves custom values.
  - Pulse self-awareness/diagnostics (`system_diagnostics.py` + `system_tools.py` + `ai-chatbot.py`): deterministic normalized-transcript parser with compiled regex/keyword rules, weighted confidence threshold, general-knowledge/negative guards, and per-intent focus; common direct answers bypass `llama-server` for vitals (temp/CPU/RAM/swap/throttle/PMIC 5V rail; motor battery unavailable), storage, network/online, private local IP, devices/services, aggregate self-check, system info, and explicit `run full diagnostic`. Combined intents compact to <=2 warning-first ASCII sentences; full diagnostic adds a temporary validated/deleted camera capture while remaining read-only/no-motion/no-volume/no-shutdown. Feature flag `[diagnostics] enabled` (template true, code fallback false; step 08 migrates section and preserves explicit false); telemetry emits `route_selected`/`diagnostic_completed`/`direct_command_completed` and privacy-safe `diagnostic_route_missed(hint, question_chars)` without raw question/IP/hostname/SSID/data. `get_system_status()` is tool-ready but not in the LLM tool schema yet (deterministic-only v1).
  - Phase 3 Brave web search (`web_search.py` + `system_tools.py` + `ai-chatbot.py`): feature-flagged `[web_search] enabled` (template true, code fallback false; step 08 migrates section and preserves explicit false). Deterministic triggers: explicit phrases (`search the web for ...`, `look up ...`, `google ...`, `web search ...`, `find information about ...`), high-precision current-info question hints when `auto_search=true` (current/today weather/forecast, is-it-raining, latest/breaking news, prices, scores, latest version), and local source follow-ups (`where did you find that`) using remembered source names without a new request. Weather queries without a location get Pi-local `default_location` appended (template blank keeps public repo location-neutral; explicit locations win); weather queries also get target-unit phrasing (e.g. `in celsius`), Brave request `units=metric`/`imperial` and optional Pi-local `default_country` (template blank), snippets are pre-converted to the target unit, prompt tells the local model to ignore unitless temperature numbers, explicit F/C values (including dual `47 F (9 C)`) are post-converted, and source attribution matches the result whose numbers appear in the answer. `temperature_unit=celsius` is default, preventing the small model from relabeling Fahrenheit numbers as Celsius. Secret loader reads `/etc/ai-chatbot/secrets.env` (`0600 root:root`; raw key or `BRAVE_API_KEY=...`/quotes/export accepted) and never logs/returns the key. Only sanitized query text and result count leave the Pi; timeout 5 s, max_results 3 (1-10), max response bytes 262144, bounded in-memory cache 300 s / 32 entries, snippets stripped of HTML/URLs/control chars and passed to local LLM with untrusted-data framing and no robot tools; sanitized spoken answer <=2 sentences with natural source attribution; deterministic grounded snippet fallback if LLM fails; graceful error/empty/offline fallback with no fabricated citation. Telemetry emits `route_selected`/`web_search_completed`/`direct_command_completed(category=WEB_SEARCH)` with no query/snippet/source/answer/key; `voice_metrics` redacts `query`/`prompt`/`snippet`/`snippets` when `include_text=false`.
  - Repeat-after-me echo command (`repeat_command.py` + `system_tools.py` + `ai-chatbot.py`): feature-flagged `[repeat_command] enabled` (template true, code fallback false; step 08 migrates section and preserves explicit false; `max_chars=400`). Anchored trigger parser after wake/politeness prefix stripping supports `repeat after me ...`, `repeat what I say/said/tell you ...`, `say/echo after me ...`, `say/echo exactly ...`, `say/echo this/that/the following ...`, `repeat this/that/the following/exactly/the phrase/words/sentence/back/back to me/me ...`, `copy me/copy after me ...`, and `echo ...`; negation prefixes guard; payload preserves case/punctuation/contractions, normalizes quotes/dashes/whitespace, strips leading separators/optional `please`, bounds by `max_chars`, no added terminal period. Handler `_handle_repeat_command` speaks payload directly via existing TTS/history/follow-up with no LLM, no tools, no network, no actions; empty payload prompts `"What would you like me to repeat?"`, too long returns `"That's too long for me to repeat."`; telemetry `repeat_command_completed(trigger, payload_chars, empty, too_long, result_chars, latency_ms)` and `direct_command_completed(category=REPEAT_COMMAND)` logs lengths only, never payload text.
  - Stop controls while moving: K1 becomes an immediate emergency stop (no recording) whenever `motion.json` is non-idle, explore mode is active, or vision navigation is running; `STOP_MOTION` socket command triggers the same path. While moving, `stop_control.py` runs a VOSK grammar listener (`voice_stop_enabled`) for stop phrases without requiring the wake word plus an adaptive double-clap detector (`clap_stop_enabled`, enabled by default after RPi 5 verification and configurable if false triggers occur). Emergency stop cancels vision/explore, calls `motor_stop()`, and clears motion state.
  - Unified `ollama_chat()` helper defaults to native local `llama-server` (`[llm] backend = llamacpp`, `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf`, `127.0.0.1:8080`, OpenAI `/v1/chat/completions`, `vision_resolution=336x252`, `nav_vision_resolution=224x168`, `nav_capture_timeout_ms=50`, `nav_jpeg_quality=75`, `nav_immediate_capture=true`), with optional `ollama` local/LAN fallback.
  - Pre-cached filler audio (`filler_audio.py`, `[fillers]` config) synthesizes WAVs once on startup to `/var/cache/ai-chatbot/fillers/` and plays non-blocking `aplay` clips during LLM/VLM waits, terminating active playback before final TTS.
- **Android companion app + remote API (`robot_api.py`, `camera_lease.py`, `android/`):** `shatrox-api.service` serves HTTPS-only (`[api]` config) with self-signed TLS plus app-pinned certificate fingerprint (64-bit safety code `XXXX-XXXX-XXXX-XXXX`, off-accept-loop TLS handshakes, connection/SSE caps); unauthenticated `GET /api/v1/health`, rate-limited `POST /api/v1/pair/request` (requires robot idle and no active pairing session, writes pairing overlay/QR, queues `ANNOUNCE` pairing prompt) and `POST /api/v1/pair` (6-digit one-time code over pinned TLS -> per-device 256-bit token; Pi stores SHA-256 hash only; robot speaks `Your phone is now paired.`/`Pairing failed.`/`Pairing timed out.`). All other endpoints require Bearer token (per-device hashed token or bootstrap `api.token`): `pair/self` (app Unpair, closes active SSE/MJPEG streams on revocation), `info` (advertises `capabilities.hold_drive=true`), `live`, `events` (SSE snapshot stream, app falls back to polling), `diagnostics`, `diagnostics/full`, `camera/latest`, `camera/stream` (authenticated MJPEG `rpicam-vid` Low/Medium/High profiles with camera lease/preemption), `control/{motion,stop,explore,obstacle-behavior,volume,camera,assistant,reset,listen}` (`motion` supports timed steps and `hold: true, ttl: 0.2..1.0` dead-man heartbeats), and `system/power` (requires `confirm` exact `SHUTDOWN`/`REBOOT`; sends `POWER_PREP`, stops motors with fallback, returns 202, speaks 3-second warning, then shutdown/reboot). Pairing/unpairing is app-only (no voice pairing commands). mDNS advertises `_shatrox._tcp.local` with API version/id/name/TLS fingerprint using `zeroconf` and automatically rebinds when primary IPv4 changes (home Wi-Fi <-> phone hotspot via `add-wifi.sh`). App discovers and auto-roams on unreachable host via `NsdManager` plus a bounded `/24` local-subnet port-8081 probe (`LocalSubnetDiscovery`, prioritizing hotspot interfaces `ap*`/`wlan1`/`swlan*`) matching the pinned fingerprint + `serverId` (plus Settings `Find on network` / `Switch address`). App is Kotlin/Compose/Material 3 (`android/`, Compose BOM `2025.08.00`), minSdk 26/compileSdk-targetSdk 36, 4 bottom tabs (`Home`, `Drive`, `Assistant`, `Health`) + TopAppBar `STOP`/`Settings`, zero-scroll Drive cockpit with Hold/Step, D-Pad plus Hold-mode Analog Stick, and Landscape FPV mode, Tactile Instrument dark/WCAG AA light themes (Sora + tabular IBM Plex Mono, custom 24 dp Shatrox vectors, canonical Rox icon), Keystore-encrypted token, `allowBackup=false`, `usesCleartextTraffic=false`, lifecycle-paused SSE/MJPEG, dedicated fast STOP client, no Play Services/cloud; local-only Android checks; FigCraft v2 spec in `design/android-ui-v2/`; step 08 installs service/`qrcode`/`zeroconf`, generates/preserves TLS material/server ID/token store; rollback `[api] enabled=false` + restart keeps health 200 with `enabled=false` and returns 503 elsewhere. Full contract: `docs/ANDROID_APP.md`; plan `docs/plans/ANDROID_APP_PLAN.md`; results `docs/results/ANDROID_APP_RESULTS.md`.
- **Motor Control (`motor_controller.py`):**
  - Phase 1 socket timed commands (`move_forward`, `move_backward`, `turn_left`, `turn_right`) return immediately with `async: true`; a generation-checked timer thread stops after the duration, and `stop()`/new motion/avoidance/explore invalidates older generations. Direct Python methods (`move_forward`, `turn_left`, ...) retain blocking behavior for tests/demo. Tool replies are naturalized before TTS (e.g. "Okay, moving forward for 2 seconds.").
  - 10 Hz dual-sensor loop (`OBSTACLE_DISTANCE_CM=20`, `gpiod` `Edge.BOTH` kernel timestamps, `50ms` inter-sensor acoustic gap, `2`-hit confirmation) protected by `_sensor_lock` (socket `get_status`/`get_distance`/`get_sensors` return cached readings); triggers cancellable avoidance under `_hw_lock` **only when `is_moving_forward` is True**. `backup_and_turn` (default) reverses 1.0s at 50% and turns away from the blocked side (alternates if both blocked; re-checks obstacle clearance before resuming forward in `explore_mode`).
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
5. **Brave rate limiting:** the Brave free tier returned HTTP 429 when two requests were sent less than ~1 s apart in validation. `web_search.py` treats 429 as `http_error` with a graceful spoken fallback (no automatic retry/spam); voice queries naturally arrive with more spacing. `web_search.py` CLI live checks need `sudo` to read the `0600` secret file.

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

# Remote API / Android app (local-only checks; robot must be online for live pairing/control)
sudo systemctl status shatrox-api
curl -sk https://127.0.0.1:8081/api/v1/health
cd android && ANDROID_HOME=/path/to/Android/Sdk JAVA_HOME=/path/to/jdk-21 ./gradlew --no-daemon :app:testDebugUnitTest :app:lintDebug :app:assembleDebug

# Phase 3 web-search client check (API key stays in /etc/ai-chatbot/secrets.env)
sudo python3 /usr/local/bin/web_search.py "search the web for Raspberry Pi 5 price"

# Repeat-after-me parser check (no LLM/tools/network)
sudo python3 /usr/local/bin/repeat_command.py "repeat after me anything"
```
Logs: `/var/log/robot-ai.log`, `/var/log/shatrox-motor.log`, `/var/log/robot-voice-metrics.jsonl`, `/var/log/rpi5-ai-robot-setup.log`, `/run/ai-robot/display.log`.

## 7. Core Rules, Git & Communication
- **Verify first:** Read files before claiming facts. Do not infer behavior from names or README alone.
- **Minimal scope:** Tie changes strictly to the request; preserve unrelated/WIP edits, public interfaces, calibration values, and existing style. Only remove dead code/docs made obsolete by your change.
- **Keep docs in sync:** Documentation, command reference, and flow charts are part of every change; follow the mandatory closure workflow in section 8 (no user reminder needed).
- **Destructive actions (require explicit approval):** Deleting files outside scope, rewriting git history, force push, hard reset, hardware/firmware writes, or modifying system state outside the repo.
- **Public repo & Git:** Never expose real LAN/WAN IPs, hostnames, credentials, tokens, or EXIF metadata (use `<RPI_IP>`, `<OLLAMA_HOST>:11434`). Never add `Co-authored-by` or AI attribution. Never commit, branch, tag, or push unless explicitly asked.
- **Commit messages:** When a commit is explicitly requested, use a meaningful subject plus concise body explaining what changed, why, and how it was verified. Keep the complete message to **10 lines or fewer** including blank lines. No AI attribution.
- **Communication:** Plain ASCII by default. No filler, apologies, or leading narration. State what changed, why, and how it was verified; separate facts from assumptions.
- **Verify facts yourself first:** The robot Pi is reachable over SSH with passwordless sudo for deploy/verification; check repo files, config, hardware, logs, and live behavior directly before asking the user for facts that can be verified. Never write the real robot IP/hostname/secrets into repo files or docs.

## 8. Mandatory Closure After Every Change (Definition of Done)

Every feature, fix, refactor, config/flag change, command/tool/route change,
button/socket/helper change, workflow update, or deployment change is one
complete unit of work. **Do not wait for the user to ask whether docs, system
commands, or charts are updated.** Close all affected surfaces automatically
before reporting completion:

1. **Code, config, and tests:** Implement the change, update/extend tests,
   contract fixtures, `scripts-helpers/voice-bench-corpus.json` when voice
   routing changes, config template keys, and `scripts/08-install-services.sh`
   install/migration (preserve explicit user rollback flags). Keep a one-step
   feature-flag rollback for user-visible features. Update telemetry/privacy
   handling and run the privacy scan when data fields change.
2. **Docs:** Update every affected doc in the same change: `README.md`,
   `AGENTS.md`, `VERIFICATION_GUIDE.md`, `docs/README.md`,
   `docs/VOICE_ARCHITECTURE.md`, `docs/HARDWARE_CONNECTIONS.md`
   (GPIO/IPC/systemd), and the relevant `docs/plans/*_PLAN.md` /
   `docs/plans/VOICE_ROADMAP.md` / `docs/results/*_RESULTS.md` /
   `docs/results/*_BASELINE.md` / `docs/results/*_GATE_CLOSURE.md`. Remove or
   correct stale statements, counts, examples, rollback notes, and historical
   "proposed" descriptions that no longer match implemented behavior.
   **Docs organization:** current user/developer reference documentation stays
   at the top level of `docs/`; design docs, plans, and roadmaps go in
   `docs/plans/`; measured baselines, results, validation records, and
   gate-closure evidence go in `docs/results/`. Add every new document to the
   `docs/README.md` index and keep all relative links valid.
3. **All system commands documented:** Treat commands as one inventory:
   every voice command category and tool, IPC/chatbot/motor socket action,
   button/GPIO action, CLI helper, and relevant config flag must be documented
   where it belongs. For any added/renamed/removed/changed command:
   - Update the complete command reference and routing/precedence table in
     `README.md`.
   - Update the routing/precedence table and flow chart in
     `docs/VOICE_ARCHITECTURE.md` section 11 (or the current equivalent).
   - Update `AGENTS.md` runtime pipeline summary and `VERIFICATION_GUIDE.md`
     hands-on checks, expected logs/telemetry, boundary cases, and rollback
     test when behavior is user-visible.
   - Audit categories/routes/socket actions in code against the docs (for
     example compare `detect_command_category` return values and
     `handle_command`/motor socket action lists with documented tables); do
     not leave undocumented or removed-but-documented commands.
4. **All charts updated:** Audit every Mermaid/ASCII diagram that describes an
   affected flow and update it or add a diagram if none explains the new
   end-to-end flow. This includes `README.md` architecture, state, and
   routing charts; `docs/VOICE_ARCHITECTURE.md` component, state, sequence,
   streaming/cancellation, motor, Pulse, web-search, repeat, routing,
   telemetry, deployment/config-migration charts; feature-plan flowcharts;
   and implemented-vs-proposed roadmap flowcharts. Charts must match actual
   code paths, precedence, and feature flags.
5. **Automatic closure audit before reporting done:** Run the relevant local
   tests (including the docs command-inventory/fence/layout/link contracts),
   `py_compile`, `ruff`, `bash -n`/ShellCheck, `git diff --check`, Markdown
   code-fence balance, broken-link/anchor and stale-term greps, and the
   privacy/secret scan. If runtime files changed, deploy via `deploy-to-rpi.sh` +
   `setup.sh --force --step 08`, restart affected services, and run Pi
   `verify-robot.sh` (`FAIL=0`, no new WARN) plus targeted checks. Report what
   changed, which docs/commands/charts were audited, and exact verification
   results.

**No-gaps rule:** Every affected surface must be closed in the same change.
There is no "document later", no unresolved TODO, no stale sentence/diagram,
and no undocumented or removed-but-documented command. A surface that appears
not applicable must still be checked and its non-applicability recorded in
the final audit; it may never be silently skipped. A task is not complete
until code, tests, config/migration, docs, command inventory, charts, and
verification are all closed consistently with zero gaps.

## 9. Voice Upgrade Project Rules (Phase-Gated)

- **Production gates for every phase/sub-phase:** Additive or measurable upgrade only; preserve all existing capabilities. Use feature flags and a one-step rollback. Measure on the real Pi 5 under `llama-server` load with p50/p95/max, success counts, temperature/frequency/throttle/RSS/swap, artifact/config/model hashes, and sufficient repeats. Keep local `pytest`, `py_compile`/`bash -n`, Pi `verify-robot.sh` (`FAIL=0`, no new WARN), and 60-minute soak gates when applicable. Never lower a gate to pass.
- **Measurement discipline:** Separate quiet controlled measurements from normal household/noisy measurements; record both. Synthetic TTS corpus WER/router accuracy is a smoke baseline only; true human WER and acoustic/end-turn/barge-in tests require real room/mic recordings. Real recordings go in `/var/lib/ai-chatbot/voice-corpus/<id>.wav`. `voice-bench` must remain read-only/side-effect-free. Do not mark background benchmarks complete until they finish.
- **Locked product decisions:** Target is RPi 5 4 GB with the existing simple USB mic/speakers only (software AEC only; no hardware purchase assumed; if AEC fails its gate, keep K1 + follow-up and report). Phase 2 scope and proposed gates are recorded in `docs/plans/VOICE_ROADMAP.md` (planned/not implemented); Phase 3 Brave web search is implemented and validated (see `docs/results/WEB_SEARCH_RESULTS.md`). Pre-Phase-2 Pulse decisions: deterministic-only v1 (scoped LLM tool fallback only if real miss data warrants), quick read-only device check by default, explicit `run full diagnostic` read-only pass with temporary camera capture and no motor motion, <=2 warning-first sentences, local private IP only/no SSID, telemetry without IP/hostname/raw text, storage 85%/90% thresholds, motor battery reported unavailable until a voltage sensor exists. Phase 3 decisions: deterministic explicit search triggers + high-precision current-info hints (`auto_search=true`), no generic LLM tool schema in v1, source-name-only citation, max 3 results default, bounded in-memory TTL cache (300 s / 32 entries, no disk), snippets untrusted and no robot tools exposed, only query text/count leave Pi, graceful fallback/no fabricated citation, weather default location via Pi-local `default_location` and optional `default_country` (template blank; no automatic GPS/IP geolocation) and Celsius default (`temperature_unit=celsius`) with target-unit query/API hints, snippet pre-conversion, explicit unit conversion, unitless-number guarding, and source attribution matched to answer numbers, feature flag `web_search.enabled=false` rollback. Volume decisions: absolute spoken percentages are deterministic/direct (no LLM) with ASR-tolerant routing/parsing (`volume to forty percent`, `sit volume to forty percent`) and relative commands remain scoped LLM tool calls. Repeat-after-me decisions: feature-flagged `[repeat_command] enabled=true`, `max_chars=400`; `REPEAT_COMMAND` has earliest routing precedence; payloads are echoed exactly (no added period) with payload isolation (no actions/LLM/network), optional outer-quote stripping, ASR/prefix variants, empty prompt, and too-long refusal; payload text is never logged in telemetry. Keep pinned local `llama-server` `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf` as baseline unless a measured replacement is approved. English only for now. Web search uses Brave Search API (no LAN SearXNG/headless browser on the Pi). Follow-up listening defaults to every reply, 5 s timeout. Keep wake phrase "Hey Jarvis" for now; document custom OpenWakeWord training for later. Only shutdown requires spoken confirmation; explore does not.
- **Secrets handling:** Brave API key lives on the Pi in `/etc/ai-chatbot/secrets.env` (`0600 root:root`). It currently contains the `BRAVE_API_KEY=...` format; the loader accepts both that and a raw key line (comments/export/quotes tolerated). Never print, log, or commit it; validation must confirm the key is absent from logs/telemetry/repo without echoing it.
- **Phase 0 artifacts:** Privacy-aware telemetry is in `python/voice_metrics.py` (`[telemetry]` config, `include_text=false` default, `/var/log/robot-voice-metrics.jsonl`); read-only baseline tool is `scripts-helpers/voice-bench` with `voice-bench-corpus.json`; measured baseline and methodology are in `docs/results/VOICE_PHASE0_BASELINE.md`.
