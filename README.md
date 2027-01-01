<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo/shatrox-logo-tagline-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="brand/logo/shatrox-logo-tagline-light.svg">
    <img src="brand/logo/shatrox-logo-tagline-light.svg" alt="Shatrox - Local-first Robot OS" width="720">
  </picture>
</p>

**A fully offline, voice-first AI robot platform for Raspberry Pi 5.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/shatrix/rpi5-rpios-ai-robot/actions/workflows/ci.yml/badge.svg)](https://github.com/shatrix/rpi5-rpios-ai-robot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%205-C51A4A?logo=raspberrypi&logoColor=white)
![Inference](https://img.shields.io/badge/Inference-llama.cpp%20%2B%20Qwen3.5--0.8B-111111)

Shatrox turns a Raspberry Pi 5 into a self-contained robot with natural voice interaction, on-device multimodal vision, an expressive touch display, and autonomous mobility. Everything - speech recognition, LLM reasoning, vision, text-to-speech, display UI, and motor control - runs locally without cloud services.

The repository includes a stateful installer, systemd services, hardware wiring references, automated tests, CI checks, and an on-device verification suite so the robot can be reproduced and maintained reliably.

[Documentation Index](docs/README.md) | [Hardware Connections Guide](docs/HARDWARE_CONNECTIONS.md) | [Verification Guide](VERIFICATION_GUIDE.md) | [3D Printable Parts](cad/README.md) | [Contributor and Agent Notes](AGENTS.md)

---

## Table of Contents

- [Highlights](#highlights)
- [Quick Start](#quick-start)
- [Hardware](#hardware)
- [Capabilities](#capabilities)
- [Architecture](#architecture)
- [Controls and Voice Commands](#controls-and-voice-commands)
- [Android Companion App and Remote API](#android-companion-app-and-remote-api)
- [Setup and Deployment](#setup-and-deployment)
- [Configuration](#configuration)
- [Motor Control](#motor-control)
- [Testing and Verification](#testing-and-verification)
- [Hardware Gallery](#hardware-gallery)
- [Repository Layout](#repository-layout)
- [Brand and Identity](#brand-and-identity)
- [Troubleshooting](#troubleshooting)
- [Known Issues](#known-issues)
- [Upgrading VOSK](#upgrading-vosk)
- [License and Credits](#license-and-credits)

---

## Highlights

| Area | What Shatrox delivers |
|------|------------------------|
| **Offline AI** | Native `llama.cpp` (`llama-server`) running `Qwen3.5-0.8B-UD-Q4_K_XL` + `mmproj-F16` for text, tool calling, and vision on Raspberry Pi 5 |
| **Voice Interface** | OpenWakeWord wake phrase ("Hey Jarvis"), Silero VAD end-of-speech detection, offline Parakeet CTC 110M INT8 ASR (with VOSK fallback/stop-grammar), and Piper neural TTS |
| **Vision** | Camera Module 3 image descriptions plus interruptible object search and person approach loops |
| **Robot Face** | QtQuick 2.15 "Tactile Amber" 480x320 UI with reactive eyes, expressions, Q&A drawer, camera viewfinder, thermal and volume HUD |
| **Mobility** | Waveshare Motor HAT (PCA9685 + TB6612FNG), dual 3.3V HC-SR04-P ultrasonic sensors, obstacle avoidance, and explore mode with optional on-demand depth clearance |
| **Reliability** | Atomic `/run/ai-robot` IPC, systemd services, backend-aware configuration, startup model preload, filler audio, and watchdog recovery |
| **Quality Gates** | Pytest unit/contract/mocked-E2E suite, GitHub Actions CI, privacy/EXIF checks, and live Raspberry Pi verification script |

---

## Quick Start

### 1. Prepare Raspberry Pi OS

Flash **Raspberry Pi OS 64-bit** (Debian 13 Trixie or Bookworm) to an SD card or NVMe SSD and boot the Pi 5 with the robot hardware connected.

### 2. Deploy the Repository

From your computer (recommended):

```bash
./deploy-to-rpi.sh --dry-run <RPI_IP> [username]   # Preview changes
./deploy-to-rpi.sh <RPI_IP> [username]             # Deploy to /home/<user>/rpi5-rpios-ai-robot
```

The default SSH user is `pi`; pass a different username when needed.

Alternatively, clone directly on the Pi:

```bash
git clone https://github.com/shatrix/rpi5-rpios-ai-robot.git
cd rpi5-rpios-ai-robot
```

### 3. Run the Installer

```bash
sudo ./setup.sh
```

The installer is stateful and skips already completed steps. It prompts for an LLM/VLM backend:

1. **Native llama.cpp (`llama-server`)** - default, fully offline, fastest on RPi 5.
2. **Local Ollama** - fully offline with `qwen3.5:0.8b-q8_0`.
3. **Network Ollama GPU server** - optional faster inference with local fallback.

### 4. Verify the Installation

```bash
sudo bash scripts-helpers/verify-robot.sh
```

Run `sudo bash scripts-helpers/verify-robot.sh --with-motion` only when the robot is on the floor with clear space; it performs a brief motor pulse and stops.

### 5. Reboot

```bash
sudo reboot
```

Services start automatically after reboot.

---

## Hardware

| Component | Requirement |
|-----------|-------------|
| **Board** | Raspberry Pi 5 (4 GB RAM minimum, 8 GB recommended for development) |
| **Storage** | 16 GB+ SD card or NVMe SSD (32 GB+ recommended) |
| **Display** | 3.5" SPI Touch Display (`piscreen` compatible, 480x320; mounted rotated 180 deg in Head V2.3, QML rotates UI 180) |
| **Camera** | Raspberry Pi Camera Module 3 (IMX708); Head V2.3 camera is rotated 180 deg vs Head V1, default software rotation 0 (`[camera] rotation_180 = false`; legacy V1 `true` restores 180 deg) |
| **Audio** | Wired USB conference speakerphone (recommended: Poly/Plantronics Calisto 3200 with hardware AEC/AGC) or USB audio adapter + microphone + speakers (auto-detected: 16 kHz native or 48 kHz decimated; `Speaker`/`PCM`/`Master` mixers) |
| **Buttons** | K1=GPIO 5, K2=GPIO 6, K3=GPIO 13, K4=GPIO 19, K8=GPIO 26 |
| **Motor HAT** | Waveshare Motor Driver HAT (I2C1, PCA9685 at `0x40`, TB6612FNG) |
| **Drive** | 4x DC geared motors with 48 mm Mecanum wheels (left/right channels), 7.2V motor battery |
| **Sensors** | 2x **3.3V** HC-SR04-P ultrasonic sensors - Left: GPIO 22/23, Right: GPIO 16/12 |
| **Cooling** | Official Raspberry Pi 5 Active Cooler (recommended) |

> **Important:** Use 3.3V-compatible HC-SR04-P sensors only. A 5V echo signal can damage Raspberry Pi GPIO pins. Never use GPIO 4; it conflicts with the `piscreen`/ADS7846 touch controller.
> **Power upgrade under evaluation:** single-battery/USB-C options, Waveshare UPS Module 3S BOM/wiring, I2C battery telemetry, and in-place charging notes are captured in [docs/plans/POWER_SUPPLY_PLAN.md](docs/plans/POWER_SUPPLY_PLAN.md) (decision pending).

See [docs/HARDWARE_CONNECTIONS.md](docs/HARDWARE_CONNECTIONS.md) for the complete pinout and wiring tables, and [docs/BOM.md](docs/BOM.md) for the full costed Bill of Materials and 3D-print filament breakdown.

---

## Capabilities

### Voice and AI

- **Hands-free conversation:** "Hey Jarvis" wake word followed by natural speech; VAD detects the end of the utterance automatically. After every reply the robot opens a 5 s follow-up window without requiring the wake word again; say "that's all", "thank you", or "stop listening" to end the conversation.
- **Push-to-talk fallback and barge-in:** Hold K1 to speak; press K1 again to stop if release detection is missed. Pressing K1 while the robot is thinking or speaking cancels the active LLM/TTS/action and starts listening immediately (with pre-roll capture).
- **Emergency stop while moving:** When exploring or vision-navigating, K1 immediately stops the robot and cancels the motion task; the next K1 press talks normally. While moving, always-listening stop phrases (`stop`, `halt`, `cancel`, ...) also work without the wake word, with an optional double-clap trigger.
- **Offline ASR (Phase 2C):** Primary speech recognition uses **NVIDIA Parakeet TDT-CTC 110M EN-36000 INT8** via `sherpa-onnx` (`asr_engine.py`, `[asr] backend = parakeet`, `/usr/share/asr-models/parakeet-tdt-ctc-110m-en-int8`, `6.5%` human WER / `27/30` router / `126 ms` p50 on Pi 5; see [docs/results/VOICE_PHASE2C_RESULTS.md](docs/results/VOICE_PHASE2C_RESULTS.md)). VOSK `vosk-model-small-en-us-0.15` at `/usr/share/vosk-models/default` stays loaded for streaming stop-control grammar during motion and as a one-step rollback (`[asr] backend = vosk`). Wake word detection auto-negotiates native 16 kHz capture (e.g., Poly Calisto 3200, zero decimation overhead) or filtered 48 kHz -> 16 kHz decimation (legacy USB audio adapters) and automatically reopens the PortAudio/USB audio stream (restoring `Mic`/`Headset` capture state) if the USB audio device is unplugged and reconnected.
- **Offline streaming TTS:** `llama-server` responses stream token-by-token into sentence-chunked Piper voice output (`tts_stream.py`) at `/usr/share/piper-voices/default.onnx`; playback is process-group cancellable and only completed spoken sentences are kept in history. Legacy `/usr/local/bin/speak` remains as fallback.
- **Unified multimodal model:** `llama-server` serves text, tool calling, and vision from one pinned model, avoiding model swaps on 4 GB RAM. `llama-server.service` disables llama.cpp's prompt cache (`--cache-ram 0`), and setup installs `vm.swappiness = 10` (`/etc/sysctl.d/99-ai-robot.conf`) so RSS and swap stay flat under continuous use.
- **Optional Ollama backend:** Switch `[llm] backend = ollama` for local `qwen3.5:0.8b-q8_0` or a network Ollama server with automatic fallback.
- **Waiting filler audio:** Pre-cached short phrases play non-blocking during longer LLM/VLM waits and stop cleanly before final TTS; only triggered after the configured delay (default 1.5 s).
- **Non-blocking motion:** Timed motor commands are acknowledged immediately by the motor controller (`async: true`) and stopped by generation-checked timer threads, so voice replies are not blocked by motion duration.

### Command Routing and Tools

The runtime uses a two-stage router (`detect_command_category`):

1. **Stage 1 (fast deterministic categories, fixed priority order):** Repeat echo (`REPEAT_COMMAND`), absolute volume (`VOLUME_COMMAND`), time/date, camera, stop, shutdown, motor directions/explore, distance, web search (`WEB_SEARCH`), vision search/come-here, and Pulse diagnostics (`SYSTEM_DIAGNOSTICS`) are matched by regex/parser first. Zero-parameter and direct commands execute without an LLM; parameterized motor/shutdown/relative-volume categories continue to Stage 2 with only the matching tool schema.
2. **Stage 2 (scoped tool calling):** Motor duration/speed/angle, shutdown, and relative volume commands are parsed by the local LLM with only their category-scoped tool schema.
3. **Regular chat:** Inputs with no command category go to the local LLM as chat without robot tools.

All voice intents, socket commands, and routing precedence are listed in [Controls and Voice Commands](#controls-and-voice-commands); the full routing/precedence chart is in [docs/VOICE_ARCHITECTURE.md](docs/VOICE_ARCHITECTURE.md).

### Vision and Robot Face

- Press **K3** to capture an image and describe it with the local VLM.
- **Vision search:** Rotates in 45-degree steps, waits for each turn to settle, captures compact frames (`224x168` default) with fast immediate capture, queries the local VLM with exact one-token prompts, and announces the object location; a miss completes the circle back to the starting heading.
- **Come-here mode:** Tracks a person with settled turn/approach steps, searches toward the last-seen side when the person leaves the frame, and stops safely on close approach, obstacle, or cancellation.
- **Tactile Amber face:** Expressive amber eyes, saccades, blinking, breathing, obstacle reflexes, Q&A drawer with a 6-second post-speech hold, camera viewfinder overlay, temperature dot, and speaker-cone volume indicator.

### Measured Local Performance

Measured on Raspberry Pi 5 (4 GB RAM) with the default offline stack:

| Task | `llama-server` (`UD-Q4_K_XL` + `mmproj-F16`) | Ollama (`qwen3.5:0.8b-q8_0`) |
|------|----------------------------------------------|------------------------------|
| Short text Q&A (warm) | **3.3s (~13.4 t/s)** | 4.1s (~10.5 t/s) |
| Zero-parameter commands (time/date/distance/stop/camera) | **<0.1s** | <0.1s |
| Camera description (`336x252`) | **5.4s** | 9.3s |
| Vision search / person tracking (legacy `280x210` baseline) | **3.2s/frame** | 6.2s/frame |
| Resident RSS (model pinned) | **~1.43 GB** | ~1.3 GB |

Current vision-navigation defaults (`224x168`, `--immediate`, exact one-token prompts) measured **2.2-2.5 s first-run VLM + ~0.3-0.5 s capture** per orientation on the Pi; see [docs/results/VISION_NAVIGATION_RESULTS.md](docs/results/VISION_NAVIGATION_RESULTS.md).

---

## Architecture

```mermaid
flowchart LR
    FACE["3.5-inch Touch Display<br/>QML Tactile Amber Face"]
    BTN["GPIO Buttons<br/>K1-K4, K8"]
    BOT["AI Chatbot<br/>state machine + two-stage router"]
    ASR["ASR Engine<br/>Parakeet CTC 110M / VOSK"]
    LLM["llama-server<br/>Qwen3.5-0.8B + mmproj<br/>chat + scoped tools + summaries"]
    TTS["Piper TTS"]
    CAM["Camera Module 3<br/>shatrox-camera hub"]
    MOTOR["Motor Controller<br/>PCA9685 + TB6612FNG<br/>Layer-1 ultrasonic safety"]
    SONAR["Dual HC-SR04-P<br/>Ultrasonic Sensors"]
    DEPTH["depth_clearance.py<br/>on-demand Depth Anything V2 Small ONNX<br/>explore_mode only"]
    PULSE["Pulse diagnostics<br/>system_diagnostics.py"]
    WEB["web_search.py<br/>Brave client + sanitizer"]
    REPEAT["repeat_command.py<br/>deterministic echo parser"]
    BRAVE["Brave Search API<br/>query text + count only"]
    ANDROID["Android app<br/>Shatrox companion<br/>TLS pinning + live MJPEG"]
    API["shatrox-api.service<br/>HTTPS REST/SSE/pairing/MJPEG"]

    BOT -->|"state.json"| FACE
    BTN -->|"ai-chatbot.sock"| BOT
    ANDROID <-->|"pinned HTTPS LAN"| API
    API -->|"chatbot socket + text/announce/power"| BOT
    API -->|"motor socket"| MOTOR
    API -->|"Pulse collectors"| PULSE
    API -->|"camera-hub.sock (fallback: lease)"| CAM
    API -->|"pairing overlay"| FACE
    BOT --> ASR
    BOT -->|"chat / scoped tools"| LLM
    BOT --> TTS
    BOT --> CAM
    BOT -->|"motor socket"| MOTOR
    BOT -->|"spawn / terminate on explore flag"| DEPTH
    DEPTH -->|"camera_hub snapshot_lores RGB24"| CAM
    DEPTH -->|"set_visual_hint (TTL, clamped)"| MOTOR
    MOTOR -->|"motion.json explore flag"| BOT
    BOT -->|"direct deterministic"| PULSE
    BOT -->|"direct deterministic"| REPEAT
    BOT -->|"WEB_SEARCH direct"| WEB
    WEB -->|"sanitized summary prompt"| LLM
    WEB -->|"query + count only"| BRAVE
    MOTOR --> SONAR
    MOTOR -->|"motion.json"| FACE
```

```mermaid
stateDiagram-v2
    [*] --> WAKE_LISTENING
    WAKE_LISTENING --> LISTENING: "Hey Jarvis" or K1
    LISTENING --> TRANSCRIBING: end of speech / max time
    LISTENING --> WAKE_LISTENING: no command timeout / watchdog cleanup
    TRANSCRIBING --> ANSWERING: ASR text
    ANSWERING --> SPEAKING: direct reply or LLM reply -> Piper
    ANSWERING --> CAMERA: camera command
    CAMERA --> ANSWERING: VLM analysis starts
    CAMERA --> WAKE_LISTENING: camera error
    SPEAKING --> WAKE_LISTENING: playback complete
    WAKE_LISTENING --> FOLLOW_UP: +0.4 s (new turn, no wake word)
    FOLLOW_UP --> TRANSCRIBING: follow-up speech
    FOLLOW_UP --> WAKE_LISTENING: 5 s timeout / exit phrase / watchdog cleanup
    SPEAKING --> LISTENING: K1 barge-in cancels turn
```

```mermaid
flowchart TD
    T["Completed ASR transcript"] --> R["Stage 1 router<br/>fixed priority order"]
    R -->|"1 REPEAT_COMMAND (enabled + match)"| REP["Direct echo handler<br/>payload / empty prompt / refusal<br/>no LLM, tools, or network"]
    R -->|"2 Negation guard (don't / never + action)"| CHAT["Regular local LLM chat<br/>no robot tools"]
    R -->|"3 Explicit WEB_SEARCH / source follow-up (enabled)"| WEB["Direct web search handler<br/>source follow-up or Brave + local summary/fallback"]
    R -->|"4 VOLUME_COMMAND"| VP{"Absolute percent parsed?"}
    VP -->|yes| VOL["Direct set_volume()<br/>no LLM"]
    VP -->|no| S2["Stage 2 LLM<br/>scoped tool schema only"]
    R -->|"5-7 TIME / DATE / CAMERA"| D1["Direct zero-parameter handlers<br/>time / date / camera capture + VLM"]
    R -->|"8 MOTOR_STOP"| STOP["Direct motor stop / emergency stop"]
    R -->|"9 SHUTDOWN_COMMAND"| SHUT["Two-turn spoken confirmation<br/>ask yes/no -> yes executes shutdown"]
    R -->|"10-13 MOTOR_FORWARD/BACKWARD/LEFT/RIGHT"| S2
    R -->|"14 MOTOR_EXPLORE"| EXPL["Direct explore mode<br/>ultrasonic/APF + optional depth clearance"]
    R -->|"15 DISTANCE_QUERY"| DIST["Direct ultrasonic distance"]
    R -->|"16 Auto WEB_SEARCH hints (enabled + auto_search)"| WEB
    R -->|"17-18 VISION_SEARCH / VISION_COME_HERE"| VIS["Direct background vision worker<br/>settled motion, cancel-safe<br/>interruptible with stop or K1"]
    R -->|"19 SYSTEM_DIAGNOSTICS (enabled)"| PULSE["Direct read-only Pulse diagnostics"]
    R -->|"no category"| CHAT
    REP --> OUT["TTS / Q&A display / telemetry / follow-up"]
    VOL --> OUT
    D1 --> OUT
    STOP --> OUT
    SHUT --> OUT
    EXPL --> OUT
    DIST --> OUT
    WEB --> OUT
    VIS --> OUT
    PULSE --> OUT
    CHAT --> OUT
    S2 --> TOOL["Scoped tool execution"] --> OUT
```

Detailed Phase 1 component, state, command-routing, streaming/cancellation
sequence, async motor, Pulse/web/repeat flow, deployment/config-migration, and
telemetry diagrams are in
[docs/VOICE_ARCHITECTURE.md](docs/VOICE_ARCHITECTURE.md). All Phase 1 gates passed;
measured results and evidence are in
[docs/results/VOICE_PHASE1_RESULTS.md](docs/results/VOICE_PHASE1_RESULTS.md), and the exact
gate-closure procedure is in
[docs/results/VOICE_PHASE1_GATE_CLOSURE.md](docs/results/VOICE_PHASE1_GATE_CLOSURE.md).
The pre-Phase-2 **Pulse** deterministic self-awareness/diagnostics commands are
implemented: ask "check your vitals", "how much storage is used", "do you have
internet connection", "what is your local IP address", "check your connected
devices", or "run full diagnostic" for fast read-only answers without an LLM
call. See
[docs/plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](docs/plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md)
and [docs/results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](docs/results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md).
**Phase 3 Brave web search** is also implemented and feature-flagged: ask
"search the web for Raspberry Pi 5 price", "look up the latest Raspberry Pi
news", or high-precision current-info questions such as "what is the weather
in Berlin tomorrow". Results are sanitized, summarized locally with source
attribution, and fall back cleanly offline/on API errors. See
[docs/results/WEB_SEARCH_RESULTS.md](docs/results/WEB_SEARCH_RESULTS.md). The deterministic
**repeat after me** echo command is implemented too: say "repeat after me
anything", "say after me hello", or other accepted variants for a direct,
no-LLM spoken echo; see
[docs/plans/REPEAT_COMMAND_PLAN.md](docs/plans/REPEAT_COMMAND_PLAN.md). Phase 2C
Parakeet ASR is implemented and validated (see
[docs/results/VOICE_PHASE2C_RESULTS.md](docs/results/VOICE_PHASE2C_RESULTS.md));
the Poly Calisto 3200 USB conference speakerphone is installed with
auto-detecting audio support and live Phase 2A/2B acoustic verification is
tracked in [docs/plans/VOICE_ROADMAP.md](docs/plans/VOICE_ROADMAP.md).

### Runtime Services

| Service | Role |
|---------|------|
| `llama-server.service` | Default local llama.cpp multimodal server on `127.0.0.1:8080` (`Qwen3.5-0.8B` + vision projector) |
| `ollama.service` | Optional alternative LLM runtime when `[llm] backend = ollama` |
| `ai-chatbot.service` | Wake word, audio capture/VAD, Parakeet/VOSK ASR (`asr_engine.py`), router, LLM/VLM client, camera, filler audio, Piper TTS, on-demand explore depth-worker manager (spawns only while exploring; no 11th service) |
| `shatrox-buttons.service` | GPIO button monitor -> chatbot socket commands or direct display/TTS actions |
| `shatrox-display.service` | Qt5 EGLFS/KMS QML robot face (`480x320`, root `displayRotation: 180` for inverted Head V2.3 panel) |
| `shatrox-touch-monitor.service` | ADS7846 interrupt watcher for reliable touch detection |
| `shatrox-volume-monitor.service` | ALSA speaker volume watcher for the QML volume badge |
| `shatrox-motor-control.service` | PCA9685 drive, 10 Hz dual-ultrasonic monitoring, avoidance, explore mode + TTL-guarded visual clearance hints, motor socket |
| `startup-sound.service` | Oneshot boot greeting and initial speaker volume |
| `shatrox-camera.service` | Persistent Picamera2 dual-stream camera hub (`640x480` main + `320x240` lores RGB, orientation via `[camera] rotation_180` default `false`/0 deg for Head V2.3, `/run/ai-robot/camera-hub.sock`, idle auto-sleep) |
| `shatrox-api.service` | HTTPS remote API + mDNS discovery, TLS pairing/token revocation, SSE live updates, diagnostics proxy, MJPEG teleop stream, confirmed power actions |

### Runtime IPC and Paths

All runtime IPC lives under `/run/ai-robot` (`0755 root:root`, created by `/etc/tmpfiles.d/shatrox-robot.conf`):

| Path | Purpose |
|------|---------|
| `/run/ai-robot/state.json` | Atomic, versioned display state (speech, expressions, Q&A drawer) |
| `/run/ai-robot/motion.json` | Atomic motor action, obstacle, and `explore` flag (`{version, action, obstacle, explore, ts}`) for face gaze/reflexes and on-demand depth-worker lifecycle |
| `/run/ai-robot/ai-chatbot.sock` | Plain-text control socket for buttons (root-owned, `0660`) |
| `/run/ai-robot/shatrox-motor-control.sock` | JSON motor control socket (root-owned, `0660`) |
| `/run/ai-robot/camera/` | Captured camera frames (`0755`) |
| `/run/ai-robot/recordings/` | Temporary WAV recordings (`0750`) |
| `/run/ai-robot/pairing.json`, `pairing-qr.png` | Android pairing overlay state and QR code (`0600` while pairing) |
| `/run/ai-robot/camera-hub.sock` | Persistent Picamera2 camera hub socket (`0660`: concurrent FPV stream, VLM/nav stills, lores RGB) |
| `/run/ai-robot/world_state.json` | Rolling in-RAM spatial/episodic memory (recent detections, camera scenes, searches, obstacles; TTL 10 min) |
| `/run/ai-robot/camera.*` lock/request files | Fallback cross-process camera arbitration when `[camera] hub_enabled = false` |
| `/run/ai-robot/qa-display.txt`, `display.log`, `touch-trigger`, `photo-trigger`, `latest-photo.jpg`, `volume-status` | Legacy/QML file-polled state and triggers |

Remote API secrets live outside `/run/ai-robot`: `/etc/ai-chatbot/api-tls/` (`cert.pem`, `key.pem`, `server_id`), `/etc/ai-chatbot/api.token` (bootstrap token), and `/etc/ai-chatbot/api_tokens.json` (hashed per-device paired phone tokens), all `0600 root:root` or `0700 root:root` directory.

`python/robot_ipc.py` owns the shared JSON schemas, cross-process `flock` locking, `mkstemp` + `os.replace` atomic writes, and active-speech ownership arbitration.

`/run/ai-robot/ai-chatbot.sock` accepts plain-text commands (newline/EOF terminated) and returns a short text status:

| Command | Behavior |
|---|---|
| `START_RECORDING` | K1 push-to-talk start/barge-in; cancels active work and starts a new turn; also recovers stale `listening` state without an active recording; during motion acts as immediate emergency stop returning `STOPPED` |
| `STOP_RECORDING` | Stop an active recording/listening turn |
| `STOP_MOTION` | Emergency stop: cancel active turn/vision/explore, stop motors, return `OK` |
| `EXPLORE` | Start explore mode when idle/wake-listening; returns `OK` or `BUSY: <state>` |
| `CAMERA_CAPTURE` | Capture + describe a camera frame when idle/wake-listening |
| `STATUS` | Return JSON with `state`, `conversation_length`, `wake_word_enabled` |
| `RESET` | Cancel vision navigation, clear conversation history and remembered web sources, return to idle/wake-listening |
| `TEXT_QUERY: <text>` | Queue a typed assistant command through the normal router/TTS pipeline when idle/wake-listening; returns `QUEUED`, `BUSY: <state>`, `EMPTY`, or `TOO_LONG` |
| `ANNOUNCE: <text>` | Queue a short system announcement through the existing Piper TTS path with wake word paused and no conversation history; used for pairing/power speech |
| `POWER_PREP` | Quietly cancel active turn/TTS/vision/explore and stop motors before a confirmed shutdown/reboot; returns `OK` or `STOP_FAILED` |

Motor socket JSON actions (`move_forward`, `move_backward`, `turn_left`, `turn_right`, `hold_drive`, `drive_twist`, `stop`, `get_distance`, `get_sensors`, `test_motors`, `set_obstacle_behavior`, `get_obstacle_behavior`, `explore_start`, `explore_stop`, `set_visual_hint`, `get_status`) are documented under [Socket API](#socket-api).

Logs use `/var/log/robot-ai.log`, `/var/log/shatrox-motor.log`, `/run/ai-robot/display.log`, `/var/log/rpi5-ai-robot-setup.log`, and journald.

---

## Controls and Voice Commands

| Button | GPIO | Action |
|--------|------|--------|
| **K1** | 5 | Hold-to-talk voice chat; press again to stop (toggle fallback). While robot is moving: immediate emergency stop |
| **K2** | 6 | Play greeting message |
| **K3** | 13 | Capture and describe camera vision |
| **K4** | 19 | Play fun sound |
| **K8** | 26 | Countdown and system shutdown |

**Complete voice command reference** (router category, execution path, and examples):

| Intent | Category | Path | Example utterances |
|--------|----------|------|--------------------|
| Repeat after me | `REPEAT_COMMAND` | Stage 1 direct, no LLM/tools/network | "repeat after me anything", "say after me hello", "echo hello", "repeat what I said we are live", "copy me good night" |
| Volume (absolute) | `VOLUME_COMMAND` | Stage 1 direct `set_volume()`, no LLM | "set volume to 50%", "volume to forty percent", "sit volume to forty percent", "set volume too fifty", "mute the volume", "volume max" |
| Volume (relative) | `VOLUME_COMMAND` | Stage 2 scoped `set_volume` tool | "turn volume up", "make it louder", "a little quieter" |
| Time / date | `TIME_COMMAND` / `DATE_COMMAND` | Stage 1 direct | "what time is it?", "tell me the time", "what's the date today?", "what day is it?" |
| Camera | `CAMERA_COMMAND` | Stage 1 direct capture + VLM | "take a picture", "use camera", "what do you see?", "describe what you see" |
| Stop | `MOTOR_STOP` | Stage 1 direct | "stop", "halt", "freeze", "stop moving", "cancel search" |
| Motor moves/turns | `MOTOR_FORWARD` / `MOTOR_BACKWARD` / `MOTOR_LEFT` / `MOTOR_RIGHT` | Stage 2 scoped motor tool (speed/duration/angle) | "go forward", "move forward 2 seconds", "go back", "turn left 90 degrees", "rotate right" |
| Explore | `MOTOR_EXPLORE` | Stage 1 direct (see [Motor Control](#motor-control)); ultrasonic/APF safety plus optional on-demand depth clearance worker | "explore", "start exploring", "roam around", "wander around" |
| Distance | `DISTANCE_QUERY` | Stage 1 direct ultrasonic read | "how far is the obstacle?", "what's the distance?", "check distance" |
| Pulse diagnostics | `SYSTEM_DIAGNOSTICS` | Stage 1 direct deterministic, read-only | "check your vitals", "do you have internet connection", "what is your local IP address", "what's the current used storage", "check your connected devices", "run full diagnostic" |
| Web search | `WEB_SEARCH` | Stage 1 direct Brave query + local summary (feature-flagged) | "search the web for Raspberry Pi 5 price", "look up the latest Raspberry Pi news", "what's the current weather", "what is the weather tomorrow" |
| Web source follow-up | `WEB_SEARCH` | Stage 1 direct local memory, no API call | "where did you find that", "what was your source", "where is that from" |
| Vision search | `VISION_SEARCH` | Stage 1 direct background worker: System 1 zero-blur 8-position `YOLO11n` step-and-peek (~5 s, smart last-known side, heading restore) or System 2 VLM for open-vocab/rollback | "find my phone", "look for the red ball", "scan for my keys", "where is the cat in this room" |
| Come here / follow | `VISION_COME_HERE` | Stage 1 direct background worker: System 1 ~12 Hz `drive_twist` visual servoing (ultrasonic + box-height stop) or System 2 VLM fallback | "come here", "come to me", "follow me" |
| Spatial awareness / recall | `CHAT` / `world_state` | Deterministic live ultrasonic + 1-frame `YOLO11n` scan (`what is around you`) / room memory (`what did you see earlier`, `what blocked you`) / grounded LLM recall (`did you see ...`) | "what is around you?", "what did you see earlier?", "what blocked you?", "did you see my cup?" |
| System shutdown | `SHUTDOWN_COMMAND` | Two-turn spoken confirmation ("Are you sure you want to shut down?" -> "yes" runs `shutdown_system()`; "no"/timeout cancels) | "shutdown system", "shut down", "power off", "turn off the robot" |
| Regular chat | `CHAT` (no category) | Local LLM chat without robot tools | "tell me a joke", "how does memory work?", "what is the capital of Egypt?" |

Motion/vision commands are interruptible with `"stop"`, K1, double-clap (while moving), or `STOP_MOTION` on the chatbot socket. See [VERIFICATION_GUIDE.md](VERIFICATION_GUIDE.md) for hands-on tests and expected logs.

---

## Android Companion App and Remote API

The repo includes a native Android companion app in `android/` (package
`dev.shatrox.robot`, sideloaded only) and the robot-side
`python/robot_api.py` HTTPS service installed as `shatrox-api.service` by
setup step `08`. Full usage, API contracts, security, and build instructions
are in [docs/ANDROID_APP.md](docs/ANDROID_APP.md); the approved design is in
[docs/plans/ANDROID_APP_PLAN.md](docs/plans/ANDROID_APP_PLAN.md).

<p align="center">
  <img src="images/android/shatrox-android-feature-graphic.png" alt="Shatrox Android companion app" width="820">
</p>

<p align="center"><em>Shatrox Android companion app (demo-data campaign visual; more screenshots in <a href="docs/ANDROID_APP.md#screenshots">docs/ANDROID_APP.md</a>).</em></p>

- **Discovery, pairing, and roaming:** app discovers `_shatrox._tcp.local` via
  mDNS or accepts manual address entry. The app starts a 120-second pairing
  window; the robot screen shows a QR code, large 6-digit code, and 64-bit
  safety fingerprint (`XXXX-XXXX-XXXX-XXXX`), and the robot speaks:
  `Pairing mode. Scan the QR code on my screen or enter the six digit code in the app.`
  QR scanning pins the self-signed TLS certificate automatically; manual code
  entry requires matching the safety fingerprint. On success the robot speaks
  `Your phone is now paired.` and the app stores a Keystore-encrypted
  per-device token (the Pi stores only its SHA-256 hash). Wrong codes are
  attempt-limited, expiry speaks `Pairing timed out.`, lockout speaks
  `Pairing failed.`. When moving between home Wi-Fi and a phone hotspot for
  demos (2.4/5 GHz, WPA2/WPA3), `shatrox-api` automatically rebinds its mDNS
  advertisement on IP change and the app auto-roams via mDNS plus a fast `/24`
  local-subnet probe (covering Android hotspot interfaces where `NsdManager`
  does not query) after verifying the already-pinned certificate fingerprint
  and `serverId` (no re-pairing). Use `sudo add-wifi.sh "<HotspotSSID>"` on the
  Pi to add a lower-priority hotspot profile. Settings has **Find on network**,
  **Switch address**, **Unpair phone** (revokes the device token), and
  **Forget robot locally**.
- **Navigation and control:** Four bottom tabs (`Home`, `Drive`, `Assistant`, `Health`) plus TopAppBar persistent `STOP` pill and `Settings` gear. **Home** shows a live animated robot face, dual-arc front sonar radar, quick actions (`Capture`, `Explore`, `Come here`, `Listen`), latest snapshot with pinch-to-zoom viewer, and last Q&A card. **Drive** provides a zero-scroll FPV cockpit with pinned live MJPEG stream (`Low`/`Medium`/`High` quality with camera lease preemption), floating L/R sonar proximity HUD, speed presets (`60`/`80`/`100%`), press-and-hold dead-man driving (`hold_drive` ~550 ms auto-stop watchdog) or Step mode, D-Pad (Hold/Step) plus Hold-mode Virtual Analog Thumbstick, full-bleed **Landscape FPV** mode, Tune and Volume bottom sheets, and quick dock (`Explore`, `Mic PTT`, `Volume`). **Assistant** provides a conversation bubble thread (with inline vision snapshots), quick command chips, and an IME-pinned composer with Robot Mic PTT. **Health** shows Pulse status banner + `Full Check`, 2x2 visual telemetry gauges, 8-service status grid, and collapsible Network/Hardware/System accordions. **Settings** provides 64-bit safety fingerprint copy, Test connection, System/Light/Dark WCAG AA brand themes, live view and drive defaults, haptics, and hold-to-confirm Robot power.
- **Power:** shutdown/reboot requires a hold-to-confirm dialog and
  `confirm: SHUTDOWN|REBOOT`; the robot stops motors, cancels active work,
  speaks `Shutting down in 3 seconds.` / `Rebooting in 3 seconds.`, then
  powers off or reboots.
- **API:** `https://<robot-ip>:8081/api/v1/*` with endpoints for
  `health`, `pair/request`, `pair`, `pair/self`, `info`, `live`, `events`
  (SSE), `diagnostics`, `diagnostics/full`, `camera/latest`,
  `camera/stream`, `control/{motion,stop,explore,obstacle-behavior,volume,camera,assistant,reset,listen}`,
  and `system/power`. Every endpoint except health and pairing exchange
  requires `Authorization: Bearer <token>`. Rollback: set
  `[api] enabled = false` in `/etc/ai-chatbot/config.ini` and restart
  `shatrox-api`; health remains available and other endpoints return 503.
- **Local Android checks (local-only; CI workflow unchanged):**

  ```bash
  cd android
  export ANDROID_HOME=/path/to/Android/Sdk
  export ANDROID_SDK_ROOT="$ANDROID_HOME"
  export JAVA_HOME=/path/to/jdk-21
  ./gradlew --no-daemon :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
  adb install -r app/build/outputs/apk/debug/app-debug.apk
  ```

---

## Setup and Deployment

### Deployment Script

```bash
./deploy-to-rpi.sh [--dry-run] <RPI_IP> [RPI_USER]
```

- Default SSH user is `pi`.
- `--dry-run` previews the rsync changes without modifying the Pi.
- Deploys the repository, sets executable permissions, and prints the exact next commands.

### Installer Steps

| Step | Script | Purpose |
|------|--------|---------|
| 00 | `00-system-preparation.sh` | System update, storage/RAM/hardware checks |
| 01 | `01-system-dependencies.sh` | apt packages for Python, camera, audio, Qt5/QML, build tools, llama.cpp |
| 02 | `02-hardware-config.sh` | `/boot/firmware/config.txt` display overlay, SPI/I2C, fan, camera |
| 03 | `03-audio-config.sh` | auto-detect USB audio and write `/etc/asound.conf` |
| 04 | `04-ollama-setup.sh` | choose backend; build pinned native `llama-server` or install Ollama |
| 05 | `05-vosk-setup.sh` | install VOSK, `sherpa-onnx`, and VOSK English model |
| 06 | `06-piper-setup.sh` | install Piper binary and voice models |
| 07 | `07-camera-setup.sh` | verify camera and create runtime camera directory |
| 08 | `08-install-services.sh` | install scripts/QML/services, migrate config, tmpfiles, backend drop-in |
| 09 | `09-download-models.sh` | download and SHA-256 verify GGUF models (or pull Ollama model) plus `YOLO11n` and Depth Anything V2 Small ONNX models |
| 10 | `10-wake-word-setup.sh` | install OpenWakeWord/ONNX/VAD packages and wake models |
| 11 | `11-motor-setup.sh` | verify I2C/smbus/gpiod and write optional motor override template |

### Setup Options

```bash
sudo ./setup.sh                 # Smart mode: skip completed steps
sudo ./setup.sh --force         # Re-run everything
sudo ./setup.sh --step 08       # Run only step 08
sudo ./setup.sh --force --step 08
sudo ./setup.sh --from-step 06  # Resume from step 06
sudo ./setup.sh --reconfigure   # Re-prompt for backend/configuration
sudo ./setup.sh --reset-state   # Clear setup state and exit
./setup.sh --help               # Show all options
```

Setup state is stored in `/var/lib/rpi5-ai-robot/setup-state.json` (requires `jq`). Existing `/etc/ai-chatbot/config.ini` is preserved and missing keys are migrated idempotently.

### Updating an Existing Pi

```bash
./deploy-to-rpi.sh <RPI_IP> <user>
ssh <user>@<RPI_IP>
cd ~/rpi5-rpios-ai-robot
sudo ./setup.sh --force --step 08   # reinstall services/scripts/config migrations
sudo ./setup.sh --force --step 09   # idempotently verify/download vision + depth ONNX models
sudo systemctl restart llama-server ai-chatbot shatrox-buttons shatrox-display shatrox-motor-control
sudo bash scripts-helpers/verify-robot.sh
```

Restart `llama-server` (or `ollama`) when backend/model configuration or `llama-server.service` flags change (for example `--cache-ram 0`).

---

## Configuration

Primary configuration lives in `/etc/ai-chatbot/config.ini` (template: [`config/ai-chatbot.ini`](config/ai-chatbot.ini)).

### LLM/VLM Backend

```ini
[llm]
backend = llamacpp          ; llamacpp (default) or ollama

[llamacpp]
server_url = http://127.0.0.1:8080
model_name = qwen3.5
timeout = 60

[ollama]
# Use 'local' for local Ollama, or '<OLLAMA_HOST>:11434' for a network GPU server
ollama_host = local
network_text_model = qwen3.5:0.8b-q8_0
network_vision_model = qwen3.5:0.8b-q8_0
network_timeout = 5
```

Restart `ai-chatbot` after changing backend settings. Network Ollama mode falls back to local inference when the server is unreachable.

Key runtime defaults:

- `[llm] think = false`, `keep_alive = -1`, `num_ctx = 2048`, `max_tokens = 60`
- `[camera] vision_resolution = 336x252`, `nav_vision_resolution = 224x168`, `nav_capture_timeout_ms = 50`, `nav_jpeg_quality = 75`, `nav_immediate_capture = true`, `hub_enabled = true`, `hub_idle_timeout = 15`, `hub_fps = 10`, `rotation_180 = false`
- `[vision_nav] fast_tracker_enabled = true`, `model_path = /usr/share/yolo-models/yolo11n_320.onnx`, `target_fps = 12`; `[world_state] enabled = true`, `max_entries = 20`, `ttl_seconds = 600`
- `[visual_explore] enabled = true`, `model_path = /usr/share/yolo-models/depth_anything_v2_small_uint8.onnx`, `input_width = 168`, `input_height = 126`, `num_threads = 3`, `target_fps = 10`, `hint_ttl_s = 0.6`
- `[wake_word] model_path = /usr/share/openwakeword-models/hey_jarvis_v0.1.onnx`, `threshold = 0.5`, `audio_auto_gain = 0`, `audio_noise_suppression = 0`
- Wake threshold 0.5 replaces old 0.3 default (old 0.3 produced false wake triggers in noisy baseline; 0 false wakes in the 60-min noisy-household soak); setup step 08 migrates legacy `0.3`/`15`/`2` values to these verified defaults.
- Setup step 08 performs a one-time migration of legacy pre-vision-nav `280x210` configs to `224x168` and preserves explicit rollbacks (`280x210`, `350`, `93`, `false`) and custom values across reruns.

### Vision Navigation (Search / Come-Here) and Rolling World Memory

Configured under `[vision_nav]`, `[world_state]`, and `[camera]`; `VISION_SEARCH` (`find my ...`, `look for ...`) and `VISION_COME_HERE` (`come here`, `follow me`) run as Stage 1 direct background workers with no LLM command parser:

| Section / Key | Default | Description |
|---------------|---------|-------------|
| `[vision_nav] fast_tracker_enabled` | `true` | Enable System 1 on-demand `YOLO11n` ONNX detector (`onnxruntime`, unloaded after run); `false` rolls back to System 2 VLM-only navigation |
| `[vision_nav] model_path` | `/usr/share/yolo-models/yolo11n_320.onnx` | SHA-256-verified `YOLO11n` `320x320` ONNX model downloaded by step 09 |
| `[vision_nav] target_fps` / `confidence_threshold` | `12` / `0.35` | System 1 visual-servoing rate target and COCO detection threshold |
| `[vision_nav] max_linear` / `max_angular` / `kp_angular` | `0.55` / `0.65` / `0.75` | Continuous `drive_twist` limits and proportional yaw gain (`angular = -Kp * x_err`) |
| `[vision_nav] stop_distance_cm` / `stop_box_height` | `35` / `0.92` | Ultrasonic distance and sonar-gated (`<= 55 cm`) frame-height arrival thresholds for `come here` |
| `[world_state] enabled` / `max_entries` / `ttl_seconds` | `true` / `20` / `600` | Rolling in-RAM room memory (`/run/ai-robot/world_state.json`, never logged to disk); `false` disables recording and recall |
| `[camera] nav_vision_resolution` | `224x168` | System 2 VLM nav frame size (`280x210` legacy baseline) |
| `[camera] nav_capture_timeout_ms` / `nav_jpeg_quality` / `nav_immediate_capture` | `50` / `75` / `true` | Fallback `rpicam-still` nav capture tuning when `hub_enabled = false` |
| `[camera] rotation_180` | `false` | Camera software 180-deg flip across hub, MJPEG, stills, vision, and diagnostic fallbacks; `false` = 0 deg for Head V2.3, `true` restores legacy Head V1 180-deg mounting (restart `shatrox-camera`, `ai-chatbot`, `shatrox-api`) |

- **Two-speed perception:** `come here` uses zero-blur 45-degree step-and-peek acquisition when searching, then System 1 continuous `drive_twist` visual servoing over `camera_hub` `320x240` lores frames (~22 Hz warm detector loop on Pi 5, gated by `< 70 C` and `MemAvailable >= 400 MiB`); immediate/first-frame or full-width person arrivals are sanity-checked with one System 2 VLM frame (`_verify_person_with_vlm`) to reject close-up furniture false positives before declaring arrival, while normal multi-frame approaches stay on System 1; `find <COCO item>` runs a zero-blur 8-position 45-degree step-and-peek scan (3 sharp frames per position, 2-hit confirmation, ~5 s full 360 deg, checking last-known `world_state` side first, stopping facing the target on hit, restoring heading on miss). Open-vocabulary items (e.g. `find my keys`) or `fast_tracker_enabled = false` escalate/fall back cleanly to System 2 `Qwen3.5-0.8B` VLM (`temperature=0.0`, `num_predict=8`).
- **Spatial awareness & recall:** `"what is around you"` combines a live 1-frame System 1 scan with live dual ultrasonic sensors deterministically; `"what blocked you"` and `"what did you see earlier"` answer deterministically from `/run/ai-robot/world_state.json`; specific `"did you see ..."` questions use a strictly grounded physical-robot prompt; normal chat stays token-neutral.
- See [docs/results/VISION_NAVIGATION_RESULTS.md](docs/results/VISION_NAVIGATION_RESULTS.md) and [docs/VOICE_ARCHITECTURE.md](docs/VOICE_ARCHITECTURE.md) section 10 for diagrams and benchmarks.

### Visual Clearance Explorer (Explore Mode)

Configured under `[visual_explore]` (production template `enabled = true`, code fallback `false`; set `enabled = false` for one-step rollback to ultrasonic/APF-only exploration). No new systemd service is installed: `ai-chatbot.py` polls `/run/ai-robot/motion.json["explore"]` every 0.5 s and spawns the short-lived `depth_clearance.py` subprocess only while exploring, then terminates it when exploration ends (zero idle process/RAM, zero audio GIL contention).

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` in template, `false` in code defaults | Enable on-demand visual clearance worker during `explore_mode`; `false` rolls back immediately |
| `model_path` | `/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx` | SHA-256-verified Depth Anything V2 Small uint8 ONNX model downloaded by step 09 |
| `input_width` / `input_height` | `168` / `126` | Patch-14-aligned 4:3 ONNX input (clamped to 112-280 multiples of 14) |
| `num_threads` | `3` | ONNX Runtime intra-op threads (clamped 1-4; leaves one Cortex-A76 core free) |
| `target_fps` | `10` | Worker loop target rate (clamped 2-15 Hz; interval p95 remains within hint TTL) |
| `ema_alpha` / `deadband` / `max_steer_delta` | `0.45` / `0.12` / `0.28` | Temporal EMA smoothing, steering deadband, and per-frame slew-rate cap |
| `caution_ratio` / `block_ratio` / `block_confirm_frames` | `0.85` / `1.05` / `4` | Horizon inverse-depth ratios vs near-floor reference; full-center block requires 4 consecutive frames |
| `steer_gain` | `0.90` | Valley steering gain from left/right inverse-depth balance |
| `hint_ttl_s` | `0.6` | Per-hint motor TTL (`0.2..1.0` s); worker death or delay automatically falls back to sonar/APF |
| `stall_mad_threshold` / `stall_seconds` | `3.2` / `2.5` | Frame-to-frame luma MAD threshold and sustained static-scene duration to trigger backup+turn stall escape (e.g. head snagged on a chair crossbar above sonar) |

- **On-demand worker:** runs nice `+10` with 3 ONNX threads, reads only `camera_hub` `snapshot_lores` RGB24 frames (never opens CSI directly), and exits on `< 70 C` / `MemAvailable >= 400 MiB` budget failure, missing model, repeated camera/inference failures, or explore end. Supervisor backs off crashed workers (5 s doubling to 30 s). Diagnostic CLI: `sudo python3 /usr/local/bin/depth_clearance.py --config /etc/ai-chatbot/config.ini --oneshot` (isolated gate checks also accept `--motion-file` and `--motor-socket` overrides).
- **Hint math & stall escape:** Depth Anything V2 inverse-depth output is sampled as 8 horizon columns normalized by a near-floor reference band. Degenerate/dark/non-finite frames yield neutral `steer=0`, `speed_scale=0.7`, `blocked=false`. Normal frames emit clamped steering/speed hints; sustained full-center blocks trigger a controlled in-place valley turn toward the clearer side; sustained static frames while driving (`stalled=true`) trigger a 0.9 s backup + ~112 deg turn escape.
- **Layer-1 safety invariants:** `motor_controller.py` remains ML-free and accepts `set_visual_hint` only while `explore_mode` is active and no avoidance is running. Values clamp to `steer -1..1`, `speed_scale 0.25..1.0`, `ttl 0.2..1.0` s; hints expire automatically. Ultrasonic `<20 cm` avoidance, K1/voice/API stop, `explore_stop`, shutdown, and power paths always clear hints and win immediately.
- **Validation:** Gate 1 (model SHA-256, worker/manager lifecycle, coexistence, rollback) and Gate 2 (live floor motion, ultrasonic override, emergency stop) results are in [docs/results/VISUAL_CLEARANCE_RESULTS.md](docs/results/VISUAL_CLEARANCE_RESULTS.md). See [docs/VOICE_ARCHITECTURE.md](docs/VOICE_ARCHITECTURE.md) section 10.1 for the end-to-end flow diagram.

### Stop Controls While Moving

Configured under `[stop_control]` (active only while motors are moving, exploring, or vision-navigating):

| Key | Default | Description |
|-----|---------|-------------|
| `voice_stop_enabled` | `true` | Listen for stop phrases without requiring the wake word |
| `stop_phrases` | `stop \| stop now \| stop moving \| cancel \| ...` | Pipe/comma-delimited phrases |
| `stop_listener_cooldown` | `1.5` | Minimum seconds between stop triggers |
| `clap_stop_enabled` | `true` | Double-clap emergency stop (verified on RPi 5; disable if false triggers occur) |
| `clap_min_rms` / `clap_noise_factor` / `clap_rise_factor` / `clap_high_ratio_min` | `800` / `6.0` / `2.0` / `0.45` | Clap onset detection thresholds |
| `clap_min_gap_ms` / `clap_max_gap_ms` / `clap_cooldown_ms` | `120` / `700` / `1500` | Clap pairing/timing and cooldown |

`is_motion_active()` treats a non-idle `motion.json["action"]`, `motion.json["explore"]` true (including mid-avoidance `stopped` pauses after Android/API-started explore), `explore_active`, or running vision navigation as active. K1 therefore always acts as an immediate emergency stop when motion is active, and stop phrases/double-clap stay active across explore pauses without resetting the detector or rebuilding the VOSK grammar. `STOP_MOTION` is also available on the chatbot socket.

### Waiting Filler Audio

Configured under `[fillers]`:

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` | Enable pre-cached waiting fillers |
| `initial_delay` | `1.5` | Seconds before first clip |
| `repeat_min` / `repeat_max` | `4.0` / `6.0` | Random interval bounds between clips |
| `max_count` | `3` | Maximum clips per request |
| `cache_dir` | `/var/cache/ai-chatbot/fillers` | Persistent WAV cache |
| `phrases` | pipe-delimited list | Phrases synthesized once with Piper on startup |

### Conversation, Streaming, and Cancellation (Phase 1)

Configured under `[conversation]` and `[streaming]` (feature-flagged; code defaults are off for tests, production template enables them):

| Section / Key | Default | Description |
|---|---|---|
| `conversation.follow_up_enabled` | `true` (template) | Open a follow-up listening window after every reply |
| `conversation.follow_up_timeout` | `5.0` | Seconds to wait for follow-up speech before returning to wake mode |
| `conversation.post_tts_listen_delay` | `0.4` | Guard delay after TTS before opening the follow-up window |
| `conversation.pre_roll_seconds` | `0.3` | Ring-buffer audio prepended to K1 button recordings |
| `conversation.wake_chime_mode` | `blocking` | `blocking`, `async`, or `off` wake feedback chime |
| `conversation.exit_phrases` | `that's all \| thank you \| stop listening` | Phrases that end the follow-up conversation |
| `streaming.llm_stream` | `true` (template) | Stream SSE tokens from local `llama-server` for chat |
| `streaming.tts_streaming` | `true` (template) | Sentence-chunked prefetch Piper synthesis/playback via `tts_stream.py` |
| `streaming.clause_split_enabled` | `true` | Allow clause-level chunks before full sentence end |
| `streaming.sentence_max_chars` | `160` | Maximum TTS chunk length |
| `streaming.piper_bin` / `voice_model` | `/usr/local/bin/piper`, `/usr/share/piper-voices/default.onnx` | Streaming TTS binaries/model |

Follow-up is skipped while the robot is moving/exploring (stop controls stay active), and `follow_up` is shown as a listening state on the QML face. K1/STOP_MOTION cancels active work with process-group cleanup and one-step config rollback (`follow_up_enabled=false`, `llm_stream=false`, `tts_streaming=false`).

### Pulse System Diagnostics (pre-Phase-2)

Configured under `[diagnostics]` (Stage 1 `SYSTEM_DIAGNOSTICS` direct commands; code fallback off for tests, production template on):

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` in template, `false` in code defaults | Enable deterministic Pulse parsing/direct answers; `false` rolls back all Pulse phrases to the existing chat path |
| `confidence_threshold` | `0.75` | Minimum weighted rule confidence |
| `temp_warn_c` / `temp_critical_c` | `70` / `80` | CPU temperature warning thresholds (C) |
| `mem_warn_mb` | `300` | Low available-memory warning threshold |
| `storage_warn_percent` / `storage_critical_percent` | `85` / `90` | Root filesystem warnings |
| `internet_probe_host` / `internet_probe_port` / `internet_probe_timeout` | `1.1.1.1` / `443` / `0.8` | Minimal TCP connectivity probe (no payload; SSID never spoken/logged) |
| `pmic_min_voltage` | `4.75` | Pi 5 5V input-rail warning threshold |
| `llama_health_url` | `http://127.0.0.1:8080/health` | Local model health check for device/full diagnostics |

Supported intents: `vitals` (temp/CPU/RAM/swap/throttle/PMIC rail; motor battery honestly unavailable), `storage` (used/free), `network` (online/offline, interface type), `ip` (private LAN IPv4 only), `devices` (services, motor controller/ultrasonic via socket `get_status`, USB audio, camera, display/buttons, runtime IPC, USB), `self_check`, `system_info`, and explicit `run full diagnostic` (adds a temporary validated/deleted camera capture; never moves motors, changes volume, saves user photos, or shuts down). Replies are <=2 warning-first sentences; telemetry logs only intents/counts/timings/rules (never IP, hostname, SSID, or raw text). See [docs/plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](docs/plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md) and [docs/results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](docs/results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md).

### Brave Web Search (Phase 3)

Configured under `[web_search]` (Stage 1 `WEB_SEARCH` direct path; code fallback off for tests, production template on):

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` in template, `false` in code defaults | Enable web search; `false` rolls back to local-only chat |
| `endpoint` | `https://api.search.brave.com/res/v1/web/search` | Brave Search API endpoint |
| `api_key_file` | `/etc/ai-chatbot/secrets.env` | Pi-local `0600 root:root` secret file; raw key or `BRAVE_API_KEY=...` accepted; never log/commit |
| `default_location` | blank in template | Pi-local location appended to weather queries that omit a location (e.g. `City, Country`); explicit locations in the query always win |
| `default_country` | blank in template | Optional Pi-local 2-letter Brave `country` code for localized results |
| `temperature_unit` | `celsius` | Spoken/weather unit (`celsius` or `fahrenheit`); sends matching Brave `units`, biases weather query with target unit, converts explicit F/C in snippets and answers |
| `timeout` | `5.0` | Bounded Brave request timeout (seconds) |
| `max_results` | `3` | Top web results used for summary (clamped 1-10) |
| `max_query_chars` / `max_title_chars` / `max_snippet_chars` | `240` / `100` / `220` | Input/snippet bounds before local summary |
| `max_response_bytes` | `262144` | Maximum streamed Brave response size |
| `cache_ttl_seconds` / `cache_max_entries` | `300` / `32` | Bounded in-memory result cache (no disk; 0 TTL disables) |
| `auto_search` | `true` | Also route high-precision current-info questions (weather/news/price/score) |
| `summary_max_tokens` | `60` | Local LLM summary cap (one or two short spoken sentences) |

Triggers cover explicit phrases ("search the web for ...", "look up ...", "google ...", "web search ..."), current-info hints when `auto_search=true` (including "what's the current weather", "what's the weather today", "is it raining", weather/forecast/news/price/score questions), and local source follow-ups ("where did you find that") from remembered source names without a new API call. Weather queries without a location use the Pi-local `default_location` (for example "what's the current weather" -> "... in City, Country"); explicit locations like "weather in Berlin tomorrow" are not overridden. Weather queries also receive the target unit phrase (e.g. "in celsius") and Brave request `units=metric`, snippets are pre-converted to the target unit, and the prompt tells the local model to ignore unitless temperature numbers; explicit F/C values in snippets and answers are converted, and source attribution matches the result whose numbers appear in the answer. This prevents the small model from relabeling Fahrenheit numbers as Celsius. Search snippets are treated as untrusted data, stripped of HTML/URLs/markdown, passed to local `llama-server` with no robot tools exposed, and returned with natural source attribution; timeout/HTTP/empty/offline errors and LLM failures have plain fallbacks with no fabricated citation. Telemetry logs counts/timings/error codes only (never query text, snippets, answers, source names, or the API key); only sanitized query text and result count leave the Pi to Brave. Validate on Pi: `sudo python3 /usr/local/bin/web_search.py "what's the current weather"`. See [docs/results/WEB_SEARCH_RESULTS.md](docs/results/WEB_SEARCH_RESULTS.md).

### Repeat After Me (Echo Command)

Configured under `[repeat_command]` (Stage 1 `REPEAT_COMMAND`; direct, no LLM, no tools, no network; code fallback off for tests, production template on):

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` in template, `false` in code defaults | Enable deterministic repeat-after-me; `false` rolls back to existing chat path |
| `max_chars` | `400` | Maximum payload characters accepted; longer payloads get a short refusal |

Examples: "repeat after me anything" -> says `anything`; "repeat after me: Hello, World!" -> says `Hello, World!`; "say after me hello", "echo hello", "repeat what I said we are live", "copy me hello", "repeat back to me hi", and ASR variant "repeat me hi" work too. Wake/politeness prefixes ("Hey Jarvis", "can you", "please", etc.), optional colon/comma, outer quotes, smart quotes/dashes, and repeated spaces are normalized; case and internal punctuation are preserved and no period is added. Payload command words (`repeat after me stop moving`, `take a picture`, `shut down`, etc.) are only spoken, never executed. Bare "repeat after me" prompts "What would you like me to repeat?"; too-long payloads get "That's too long for me to repeat." Telemetry records only lengths/enums/timings, never payload text. See [docs/plans/REPEAT_COMMAND_PLAN.md](docs/plans/REPEAT_COMMAND_PLAN.md).

### Voice Telemetry (Phase 0)

Configured under `[telemetry]` (additive JSONL instrumentation; disable with `enabled = false`):

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` in template, `false` in code defaults | Write structured turn/latency events |
| `events_file` | `/var/log/robot-voice-metrics.jsonl` | JSONL event destination (logrotated weekly) |
| `include_text` | `false` | Keep false to log lengths/timings only, never raw transcripts |
| `log_resources` | `true` | Attach CPU temp/frequency/throttle/RSS/swap snapshot to turn end |

Inspect telemetry:

```bash
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl
```

### Android Remote API (`[api]`)

Configured under `[api]` (HTTPS only; trusted LAN only; TLS certificate/key,
bootstrap token, and paired token hashes are generated once by step 08 and
preserved on updates; set `enabled = false` for one-step rollback):

| Key | Default | Description |
|-----|---------|-------------|
| `enabled` | `true` | Enable remote API; `false` returns 503 for non-health endpoints |
| `host` / `port` | `0.0.0.0` / `8081` | HTTPS listen address/port (LAN only) |
| `robot_name` | `Shatrox` | Name shown in discovery, pairing screen, and app |
| `token_file` | `/etc/ai-chatbot/api.token` | Bootstrap Bearer token (`0600 root:root`) |
| `tls_cert_file` / `tls_key_file` | `/etc/ai-chatbot/api-tls/{cert,key}.pem` | Self-signed TLS material (`0600 root:root`) |
| `server_id_file` | `/etc/ai-chatbot/api-tls/server_id` | Stable robot identity for pairing/identity checks |
| `token_store_file` | `/etc/ai-chatbot/api_tokens.json` | SHA-256 hashes of paired per-device tokens (`0600`) |
| `pairing_ttl_seconds` | `120` | Pairing window lifetime (30-600) |
| `pairing_max_attempts` | `5` | Wrong-code attempts before lockout (1-20) |
| `pairing_rate_limit` / `pairing_rate_window_seconds` | `6` / `60` | Pairing request rate limit per window |
| `stream_profile` | `medium` | Default MJPEG profile (`low`, `medium`, `high`) |

See [docs/ANDROID_APP.md](docs/ANDROID_APP.md) for the pairing overlay JSON/QR
format, full endpoint reference, camera stream profiles/preemption, and power
sequence.

### Optional Motor Overrides

`/etc/motor-control/config.ini` is optional; missing keys and file fall back to calibrated constants in `python/motor_controller.py`:

```ini
[motors]
default_speed = 70

[sensors]
obstacle_distance_cm = 20

[avoidance]
behavior = backup_and_turn
```

---

## Motor Control

The robot uses a Waveshare Motor Driver HAT (PCA9685 over I2C + TB6612FNG) with two 3.3V HC-SR04-P sensors and kernel-timestamped GPIO edge timing.

### Safe Testing

```bash
# Interactive test menu (see motors move on the floor)
sudo bash scripts-helpers/test-motors.sh

# Run full demo sequence
sudo python3 /usr/local/bin/motor_controller.py --demo

# Read both sensor distances
sudo python3 -c "from motor_controller import MotorController; mc=MotorController(); print(mc.read_distance())"
```

### SSH / Console Commands

Start exploration directly from the Pi console (same path as saying "explore"):

```bash
explore     # installed to /usr/local/bin/explore
```

Stop at any time with K1, a spoken "stop", double-clap, or `STOP_MOTION` via the chatbot socket.

### Socket API

The JSON socket is root-owned (`/run/ai-robot/shatrox-motor-control.sock`, mode `0660`). Run clients with `sudo`:

```python
import json
import socket

def send_motor_command(command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect('/run/ai-robot/shatrox-motor-control.sock')
        sock.sendall(json.dumps(command).encode())
        return json.loads(sock.recv(1024).decode())

send_motor_command({"action": "move_forward", "speed": 50, "duration": 3})
send_motor_command({"action": "turn_right", "speed": 50, "angle": 90})
print(send_motor_command({"action": "get_distance"}))
send_motor_command({"action": "stop"})
```

Supported actions: `move_forward`, `move_backward`, `turn_left`, `turn_right`, `hold_drive`, `drive_twist`, `stop`, `get_distance`, `get_sensors`, `test_motors`, `set_obstacle_behavior`, `get_obstacle_behavior`, `explore_start`, `explore_stop`, `set_visual_hint`, `get_status`.

Timed move/turn responses return immediately with `"async": true`; the motor controller finishes motion after the requested duration using a generation-checked timer, and `stop` invalidates any pending timer. `hold_drive` accepts `direction`, `speed`, and `ttl` (`0.2..1.0` s, default `0.55` s), while `drive_twist` accepts continuous `linear` (`-1.0..1.0`), `angular` (`-1.0..1.0`, positive = left/CCW), and `ttl` (`0.2..1.0` s) for smooth curved driving from the Android analog stick with dead-man auto-stop. `set_visual_hint` accepts `{"action":"set_visual_hint","steer":-1.0..1.0,"speed_scale":0.25..1.0,"blocked":false,"stalled":false,"ttl":0.2..1.0}`, requires strict boolean `blocked`/`stalled` and finite numeric fields, clamps out-of-range finite values, and returns `{"status":"ignored","reason":"not_exploring"}` or `{"status":"ignored","reason":"avoidance"}` instead of affecting non-explore or active-avoidance motion. `get_status` reports `visual_hint_active`. The controller defaults to 1000 Hz PCA9685 PWM, 30 Hz trapezoidal ramping (`ramp_rate_pct_per_s = 220`), brief TB6612FNG short-brake on emergency stop (`emergency_brake_ms = 150`), 3-sample median ultrasonic filtering, and 3-zone proportional/APF obstacle steering in explore mode (all configurable in `/etc/motor-control/config.ini` with rollback to `pwm_freq_hz = 50`, `ramp_rate_pct_per_s = 0`, `apf_enabled = false`).

### Obstacle Avoidance

Avoidance triggers only while moving forward and requires two consecutive close readings per sensor (20 cm default):

| Mode | Behavior |
|------|----------|
| `stop_only` | Stop immediately when an obstacle is detected |
| `backup` | Stop, then reverse for 1 second at 50% speed |
| `backup_and_turn` | Stop, reverse, then turn away from the blocked side (alternates when both sides are blocked); auto-resumes in explore mode |

```python
send_motor_command({"action": "set_obstacle_behavior", "behavior": "backup_and_turn"})
send_motor_command({"action": "get_status"})
```

### Hardware Verification

```bash
sudo i2cdetect -y 1                         # PCA9685 should appear at 0x40
gpioinfo -c gpiochip4                       # shatrox-buttons + motor-sensor consumers
sudo systemctl status shatrox-motor-control
```

---

## Testing and Verification

### Automated Tests

Run locally on any Linux host or in GitHub Actions without Raspberry Pi hardware:

```bash
pip install -r requirements-dev.txt
pytest -v
ruff check python/ tests/
```

The suite covers unit, contract, privacy, and mocked end-to-end behavior:

- Command routing, tool scoping, vision parsers, volume clamping, cancellation
- Filler cache synthesis/reuse, timing, cancellation, and non-overlap
- LLM client encoding, tool-call parsing, backend dispatch, display state
- Motor calibration, turn polarity, obstacle confirmation, avoidance modes, motion state (including `explore`), TTL/clamped visual hints, and on-demand depth clearance worker/manager (`depth_clearance.py` hint math, subprocess lifecycle, rollback, thermal/RAM fail-safe)
- Buttons, display IPC schema, config/systemd/QML contracts, GPIO safety, and command-inventory/Mermaid-fence documentation closure
- Remote HTTPS API, TLS material, pairing/QR/attempt limits/expiry/rate limits, hashed token storage/revocation, SSE live updates, multipart MJPEG framing, camera lease arbitration/preemption, confirmed power sequencing, typed assistant command path, and announcement speech ordering
- RFC1918 IP scan, EXIF/GPS image scan, legacy `/tmp` path guard, setup-state shell test
- Mocked E2E with a real local HTTP stub and real Unix sockets

Android app checks are local-only (no CI workflow changes): run
`./gradlew --no-daemon :app:testDebugUnitTest :app:lintDebug` and the
instrumented `UiScreensTest` on a connected Android device from `android/` as
documented in [docs/ANDROID_APP.md](docs/ANDROID_APP.md).

### CI

`.github/workflows/ci.yml` runs on Python 3.13 on every push to `main` and pull request:

- `py_compile`, `ruff`, `bash -n`, `shellcheck`
- Full pytest suite

### On-Device Verification

After deploying or rebooting the Pi:

```bash
sudo bash scripts-helpers/verify-robot.sh                # Desk-safe: no motor motion
sudo bash scripts-helpers/verify-robot.sh --with-motion  # Floor-safe: brief pulse + stop
```

Checks include active services (including `shatrox-api`), RAM headroom, boot error journal, `/run/ai-robot` IPC/sockets, state/motion JSON schemas, I2C PCA9685, GPIO consumers, camera capture, live llama-server health/SLA, tool-call JSON, vision, HTTPS API health/TLS material, and optional motion transitions. Live Android pairing/control/stream validation steps are in [VERIFICATION_GUIDE.md](VERIFICATION_GUIDE.md#android-companion-app-and-remote-api-verification).

### Phase 0 Voice Baseline

The read-only baseline benchmark measures Pi 5 warm LLM/tool latency, Piper synthesis, ASR (Parakeet/VOSK) transcription/router accuracy, OpenWakeWord inference, and thermal/resource conditions without executing robot actions:

```bash
sudo voice-bench --label phase0-baseline --repeats 3
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl
```

Reports are saved under `/var/lib/ai-chatbot/voice-benchmark/`. Synthetic ASR fixtures are cached at `/var/lib/ai-chatbot/voice-corpus-synthetic/`; real human recordings can be guided-recorded into `/var/lib/ai-chatbot/voice-corpus/<id>.wav` with `sudo record-human-corpus` (30 phrases from `scripts-helpers/voice-bench-corpus.json`) and benchmarked with `sudo voice-bench --label phase2c-parakeet-human --repeats 1 --skip-llm --skip-tts --skip-wake --asr-backend parakeet` (or `--asr-backend vosk`). See [docs/results/VOICE_PHASE0_BASELINE.md](docs/results/VOICE_PHASE0_BASELINE.md), [docs/results/VOICE_PHASE1_RESULTS.md](docs/results/VOICE_PHASE1_RESULTS.md), and [docs/results/VOICE_PHASE2C_RESULTS.md](docs/results/VOICE_PHASE2C_RESULTS.md).

See [VERIFICATION_GUIDE.md](VERIFICATION_GUIDE.md) for hands-on voice, button, LED/display, and log-pattern test cases.

---

## Hardware Gallery

<p align="center">
  <img src="images/hardware/shatrox-robot-hero.jpg" alt="Shatrox Head V2.3 AI Robot with Poly Calisto 3200 speakerphone" width="460">
</p>

### Head V2.3 Hardware

<table>
<tr>
<td width="50%">

![Front 3/4](images/hardware/shatrox-front-34.jpg)
*Head V2.3 front 3/4: Camera Module 3 plate, display, vented visor, and front ultrasonic sensors*

</td>
<td width="50%">

![External button pod](images/hardware/shatrox-side-button-pod.jpg)
*External screw-on 8-key button pod and side venting*

</td>
</tr>
<tr>
<td width="50%">

![Rear power connections](images/hardware/shatrox-rear-battery-powerbank.jpg)
*Rear: exhaust vents, wide USB-C/micro-HDMI bay, motor battery, and power bank*

</td>
<td width="50%">

![Raspberry Pi and HAT stack](images/hardware/shatrox-internals-pi-hat.jpg)
*Flat Pi 5 Active Cooler, 90-degree GPIO expander, and Waveshare Motor HAT stack*

</td>
</tr>
<tr>
<td width="50%">

![Internal layout](images/hardware/shatrox-internals-overview.jpg)
*Head V2.3 open-top layout: display, Camera Module 3, Pi/HAT stack, and wiring*

</td>
<td width="50%">

![Camera and display cabling](images/hardware/shatrox-internals-camera-ribbon.jpg)
*Top view of the display ribbon, camera/GPIO wiring, and Motor HAT*

</td>
</tr>
</table>

### Tactile Amber Face States

<table>
<tr>
<td width="50%">

![Idle robot face](images/hardware/shatrox-face-idle.jpg)
*Head V2.3 idle face with Camera Module 3 above the display*

</td>
<td width="50%">

![Listening robot face](images/hardware/shatrox-face-listening.jpg)
*Voice listening state with live audio bars*

</td>
</tr>
<tr>
<td width="50%">

![Greeting response](images/hardware/shatrox-face-greeting.jpg)
*Button-triggered greeting and Q&A drawer*

</td>
<td width="50%">

![Voice conversation](images/hardware/shatrox-face-conversation.jpg)
*Voice Q&A response on the robot face*

</td>
</tr>
<tr>
<td width="50%">

![On-device vision](images/hardware/shatrox-face-vision.jpg)
*Camera capture and on-device vision description*

</td>
<td width="50%">

![Obstacle reflex](images/hardware/shatrox-face-obstacle.jpg)
*Ultrasonic obstacle alert and face reflex*

</td>
</tr>
</table>

3D printable enclosure files (OpenSCAD sources, production STLs, Head V2.3 flat-Pi camera-above draft, and the Bambu Lab A1 PETG print project `cad/stl/robot-v2.3mf`) are included in [`cad/`](cad/README.md).

---

## Repository Layout

| Path | Contents |
|------|----------|
| `python/` | Runtime daemons: `robot_ipc.py`, `ai-chatbot.py`, `asr_engine.py`, `tts_stream.py`, `voice_metrics.py`, `system_tools.py`, `system_diagnostics.py`, `web_search.py`, `repeat_command.py`, `filler_audio.py`, `stop_control.py`, `shatrox-buttons.py`, `motor_controller.py`, `WavesharePCA9685.py`, `robot_api.py`, `camera_hub.py`, `camera_lease.py`, `fast_vision.py`, `world_state.py`, `depth_clearance.py` |
| `android/` | Native Android companion app (Kotlin, Jetpack Compose, Material 3, TLS pinning, QR pairing, MJPEG live view, diagnostics, power, light/dark brand themes, Gradle wrapper, unit/instrumented tests) |
| `qml/` | Tactile Amber robot face (including pairing overlay and root 180-degree display rotation) and display/touch/volume helpers |
| `services/` | systemd units (`llama-server`, `ai-chatbot`, `shatrox-camera`, `shatrox-api`, display/buttons/motor/monitors/sound), Ollama override drop-in |
| `scripts/` | Setup steps `00`-`11` and state helper library |
| `scripts-helpers/` | `speak`, `explore`, `detect-audio.sh`, `startup-sound.sh`, `test-motors.sh`, `verify-robot.sh`, `add-wifi.sh`, `voice-bench`, `voice-bench-corpus.json`, `record-human-corpus`, deprecated `import-ollama-models.sh` |
| `config/`, `configs/` | Default `ai-chatbot.ini`, logrotate config, tmpfiles config, `sysctl-ai-robot.conf` (`vm.swappiness = 10`) |
| `tools/phase1-gates/` | Curated Phase 1 gate/soak/acoustic regression harnesses; not installed at runtime (see its `README.md`) |
| `tools/vision-nav-bench.py` | Reproducible nav capture/VLM latency and answer benchmark harness |
| `brand/` | Visual identity: Rox mascot, Shatrox lockups, app icon, brand sheet, SIL OFL fonts, vector sources, build script, and usage rules |
| `cad/` | Complete 3D-printable enclosure: OpenSCAD sources (`cad/scad/`), production STLs + Bambu Lab A1 PETG project (`cad/stl/robot-v2.3mf`), print guide (`cad/README.md`), and Head V2.3 flat-Pi camera-above Poly Calisto 3200 draft (`cad/docs/`) |
| `tests/` | Unit, contract, privacy, and mocked-E2E suites |
| `docs/` | [Documentation Index](docs/README.md): current reference docs at top level (`HARDWARE_CONNECTIONS.md`, `BOM.md`, `VOICE_ARCHITECTURE.md`, `ANDROID_APP.md`), plans/roadmaps in `plans/`, and baselines/results/validation records in `results/` |
| `.github/workflows/ci.yml` | Continuous integration |
| `VERIFICATION_GUIDE.md` | Hands-on verification tests and expected log patterns |

---

## Brand and Identity

<p align="center">
  <a href="brand/README.md">
    <img src="brand/brand-sheet.png" alt="Shatrox visual identity - Rox the Rover Kid and Shatrox lockup" width="700">
  </a>
</p>

The Shatrox identity centers on **Rox the Rover Kid** and the complete `[Rox] + Shatrox` lockup. Rox is the small mark for the app icon and live QML boot badge; the full identity board is linked above. See [brand/README.md](brand/README.md) for the complete asset inventory, palette, typography, clear-space/minimum-size rules, usage guidelines, and rebuild instructions.

---

## Troubleshooting

### Robot Stuck in Listening

The recording watchdog (2 s poll) automatically clears stuck recordings/states and returns to `wake_listening`; K1 `START_RECORDING` also recovers a stale `listening` state without an active recording. To inspect:

```bash
cat /run/ai-robot/state.json
sudo journalctl -u ai-chatbot -f | grep -E "WATCHDOG|Recording|State:"
grep -E "recording_watchdog_recovery|recording_discarded" /var/log/robot-voice-metrics.jsonl
```

If it is still stuck, `sudo systemctl restart ai-chatbot` restores `wake_listening`.

### Display Not Working

```bash
grep -E 'piscreen|dtparam=spi|dtparam=i2c' /boot/firmware/config.txt
sudo journalctl -u shatrox-display -n 50 --no-pager
cat /run/ai-robot/display.log
```

Expected overlay: `dtoverlay=piscreen,speed=18000000,drm,rotate=0,penirq_recheck_delay_usecs=100`

**Display upside down / Head V2.3 inverted mounting:** Head V2.3 installs the 3.5" module rotated 180 degrees in the tilted front rails (26-pin ribbon/header edge at top) so the display cables clear the front HAT/GPIO area. `qml/shatrox-display.qml` rotates all UI layers together with its root `displayRotation: 180`; keep the `piscreen` overlay at `rotate=0` and leave `QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS="rotate=0:invertx=1"` unchanged (do not combine kernel overlay rotation with QML rotation). To roll back to the original upright display mounting, set `displayRotation: 0` in the QML, redeploy via `sudo ./setup.sh --force --step 08`, and restart `shatrox-display`.

### Audio Not Working

```bash
aplay -l
arecord -l
/usr/local/bin/speak "Testing audio"
amixer -c 0                   # Conference speakerphones expose PCM/Headset; legacy USB dongles expose Speaker/Mic
cat /etc/asound.conf
sudo systemctl status shatrox-volume-monitor
```

If capture was muted or a legacy USB microphone sounds quiet after replugging:

```bash
# Conference speakerphone (e.g. Poly Calisto 3200)
sudo amixer -c 0 set PCM 80% unmute
sudo amixer -c 0 sset Headset cap

# Legacy USB audio dongle (e.g. C-Media)
sudo amixer -c 0 set Speaker 80% unmute
sudo amixer -c 0 cset name='Mic Capture Volume' 30
sudo amixer -c 0 cset name='Mic Capture Switch' on
```

### Camera Not Working

```bash
grep -n 'rotation_180' /etc/ai-chatbot/config.ini
sudo python3 /usr/local/bin/camera_hub.py --status 2>/dev/null || true
rpicam-still -o ~/camera-test.jpg --rotation 0 --nopreview --width 336 --height 252
sudo journalctl -u ai-chatbot -n 100 --no-pager | grep -i camera
```

**Camera upside down / Head V2.3 orientation:** Head V2.3 mounts the camera rotated 180 degrees relative to Head V1, so the default `[camera] rotation_180 = false` applies 0-degree software rotation (`rpicam-* --rotation 0`, Picamera2 identity transform). Keep this default for Head V2.3; set `rotation_180 = true` only for the legacy Head V1 mounting and restart `shatrox-camera`, `ai-chatbot`, and `shatrox-api`.

### Buttons or Ultrasonic Sensors Not Responding

```bash
gpioinfo -c gpiochip4
sudo systemctl status shatrox-buttons shatrox-motor-control
sudo journalctl -u shatrox-buttons -n 50 --no-pager
```

### Android App or Remote API Not Working

```bash
sudo systemctl status shatrox-api
sudo journalctl -u shatrox-api -n 100 --no-pager
sudo stat -c '%a %U:%G %n' /etc/ai-chatbot/api.token /etc/ai-chatbot/api_tokens.json
sudo ls -l /etc/ai-chatbot/api-tls
curl -sk https://127.0.0.1:8081/api/v1/health
```

Use the manual address entry in the app if mDNS is blocked (phone and robot
must be on the same LAN). If the app reports a certificate fingerprint
mismatch, unpair and pair again from the robot screen. If pairing says the
robot is busy, wait until the robot is idle. If live camera is paused or
busy, the camera is being used by a snapshot or vision task; it resumes
automatically. See [docs/ANDROID_APP.md](docs/ANDROID_APP.md) for full API
rollback and streaming troubleshooting.

### Memory or Slow Responses

```bash
free -h
sudo systemctl status llama-server
sudo journalctl -u llama-server -u ai-chatbot -n 100 --no-pager
```

Only one LLM server should hold the model in RAM. When using the default `llamacpp` backend, `ollama.service` should be inactive; when using Ollama, `llama-server.service` should be inactive.

### Network Ollama Not Working

```bash
ping <OLLAMA_HOST>
curl http://<OLLAMA_HOST>:11434/api/version
sudo journalctl -u ai-chatbot -n 100 --no-pager | grep -i "network\|fallback"
```

Confirm the configured models exist on the Ollama server (`ollama list`), or leave `ollama_host = local`.

---

## Known Issues

### Wake Word Stability (Network Mode)

When using network Ollama for text chat, wake word detection may become unresponsive after 2-3 interactions. Workaround:

```bash
sudo systemctl restart ai-chatbot
```

Local `llamacpp` and local Ollama modes are stable.

### Display Indicator Stuck

If the listening indicator remains visible after a "no speech detected" event, restart the display service:

```bash
sudo systemctl restart shatrox-display
```

---

## Upgrading VOSK

Primary ASR now uses Parakeet CTC 110M (`[asr] backend = parakeet`). The larger VOSK model below applies only when using the `[asr] backend = vosk` rollback/fallback; for better VOSK fallback accuracy:

```bash
cd /tmp
wget https://alphacephei.com/vosk/models/vosk-model-en-us-0.22.zip
unzip vosk-model-en-us-0.22.zip
sudo rm -rf /usr/share/vosk-models/vosk-model-small-en-us-0.15
sudo mv vosk-model-en-us-0.22 /usr/share/vosk-models/
sudo ln -sfn /usr/share/vosk-models/vosk-model-en-us-0.22 /usr/share/vosk-models/default
sudo systemctl restart ai-chatbot
```

The larger model requires more RAM (~1.5 GB vs ~300 MB).

---

## License and Credits

Licensed under the [MIT License](LICENSE).

Originally ported from an internal Yocto-based robot stack (`meta-shatrox-rpi`).

**Components and projects:**

- **llama.cpp** - native local LLM/VLM inference (`llama-server` + KleidiAI)
- **Qwen3.5-0.8B / Unsloth** - unified local text, tool-calling, and vision model
- **Ollama** - optional local/network LLM runtime
- **Parakeet CTC 110M / sherpa-onnx** - primary offline speech recognition
- **VOSK** - offline speech recognition fallback and streaming stop-control grammar
- **Piper** - neural text-to-speech
- **OpenWakeWord** - offline wake word detection
- **Qt / QtQuick** - robot face UI, including the Rox boot badge
- **Sora & IBM Plex Mono** - Shatrox visual identity typography (SIL Open Font License 1.1; license texts in `brand/src/fonts/`)
