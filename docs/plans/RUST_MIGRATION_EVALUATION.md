# Rust Migration Evaluation for Shatrox (RPi 5)

Date: 2026-12-30  
Status: **Research & evaluation complete; parked (no Rust implementation started)**  
Scope: Evaluate which components of the Raspberry Pi 5 (4 GB, `aarch64`) runtime stack would meaningfully benefit from rewriting in Rust vs staying in Python / existing C++ runtimes.

---

## 1. Executive Summary

- **Rust is NOT a magic RAM or AI-speed fix on this robot.** Roughly **85-90%** of live RAM and inference compute already runs inside native C/C++ runtimes (`llama.cpp`, ONNX Runtime, `sherpa-onnx`, VOSK, Piper, Qt5/QML, `libcamera`).
- **Realistic RAM savings** from rewriting non-model Python/shell daemons: **~100-200 MiB total** (useful margin, lower startup jitter, and tighter memory safety, but **not** enough to run two concurrent LLMs on 4 GB RAM).
- **The single biggest continuous CPU win** is **not** HTTP or GPIO -- it is extracting the **`20.3%` continuous idle audio loop** out of `ai-chatbot.py` (48 kHz capture + decimation + VAD + wake/stop) into a native audio front-end.
- **Recommended strategy (when ready):** **Targeted hybrid**, never a wholesale rewrite. Keep `llama-server`, QML, `camera_hub.py`, and high-level `ai-chatbot.py` orchestration/tools as-is; target either `shatrox-buttons` + `robot_api` (lowest risk PoC / ~55-60 MiB saved) or an extracted `shatrox-audio-front` (real CPU/battery win after the Poly Calisto 3200 speakerphone arrives).

---

## 2. Measured Live Pi 5 Baseline (Idle `wake_listening`)

Measured directly on the live Pi 5 (4 GB) before any spike workloads:

| Process | Current Impl | Repo LOC | Live RSS | Live Idle CPU | Dominant Resource Consumer |
|---|---|---:|---:|---:|---|
| `llama-server` | C++ (`llama.cpp`) | N/A | **1,535 MiB** | 2.3% | Qwen3.5-0.8B + mmproj weights + KV cache (already native) |
| `ai-chatbot` | Python + C++ ML libs | 4,801 (+ helpers) | **697 MiB** | **20.3%** | ~588 MiB native heap/anon ML weights (Parakeet + VOSK + OWW + Silero); **20.3% CPU is the continuous 48 kHz audio/VAD/wake loop** |
| `qmlscene` | C++ / QtQuick 2.15 | QML | 175 MiB | 1.5% | Already native |
| `shatrox-camera` (`camera_hub.py`) | Python + `picamera2` | 999 | 76 MiB | 2.9% | `libcamera`/PiSP C++ buffers + Python wrapper |
| `shatrox-api` (`robot_api.py`) | Python (`http.server` / `ssl`) | 2,379 | 52.5 MiB | 0.2% | Python interpreter + TLS/mDNS/HTTP server |
| `shatrox-motor-control` (`motor_controller.py`) | Python (`gpiod` / `smbus2`) | 1,976 | 20.5 MiB | 0.8% | Python interpreter + 10 Hz ultrasonic loop |
| `shatrox-buttons` (`shatrox-buttons.py`) | Python (`gpiod`) | 351 | 15.9 MiB | 0.0% | Python interpreter waiting on 5 GPIO lines |
| `shatrox-touch-monitor` | Bash | 42 | 3.2 MiB | ~0.0% | Polls `/proc/interrupts` |
| `shatrox-volume-monitor` | Bash | 29 | 3.2 MiB | ~0.0% | Polls `amixer` every 500 ms |

*(Note: on-demand `depth_clearance.py` adds ~`133 MiB` peak RSS only while exploring, ~`87-94 ms` ONNX Runtime C++ inference.)*

---

## 3. Component-by-Component Rust Evaluation

| Target | Current LOC / RSS | Rust Crates / Approach | Expected Gain | Risk & Verdict |
|---|---|---|---|---|
| **`shatrox-buttons.py`** (+ optional `touch-monitor` & `volume-monitor`) | `351` (+ `71` bash) / `~22 MiB` combined | `rpi-pal` or `libgpiod` v2 on `/dev/gpiochip4`, Unix socket client | **~15-20 MiB RAM**, <2 MiB static binary, instant startup | **Best low-risk PoC.** Small surface area, zero ML dependencies, trivial rollback. |
| **`robot_api.py`** | `2,379` LOC / `52.5 MiB` | `axum`/`hyper` + `rustls` + `tokio` + `mdns-sd` | **Drop to ~5-15 MiB RSS**, lower latency/CPU under MJPEG+SSE load, memory-safe TLS/auth boundary | **Strong medium-term target.** Must preserve exact Android app contract (TLS pinning, QR pairing, revocable tokens, SSE snapshots, MJPEG proxy, confirmed power actions). |
| **Extracted `shatrox-audio-front`** (audio capture, resample, VAD, wake/stop, single-profile ASR/TTS) | Split out of `ai-chatbot.py` + `asr_engine.py` + `stop_control.py` (`~1,000+` LOC) | `cpal`/`alsa` + `rubato` + `sherpa-onnx` C API / `ort` + Piper/`tiny-voca` subprocess or FFI | **Cuts the `20.3%` continuous idle CPU burn**, cleaner per-language model isolation (English vs Arabic profile), no Python GIL jitter in audio capture | **Highest real runtime/battery impact.** Higher FFI complexity; best scheduled after the Poly Calisto 3200 speakerphone settles the acoustic pipeline. |
| **`motor_controller.py`** | `1,976` LOC / `20.5 MiB` | `i2cdev`/`rpi-pal`, `libgpiod`, `tokio` Unix socket | ~`15 MiB` RAM, less GC timing jitter on 10 Hz ultrasonic + `Twist` loop | **Defer / skip on Linux.** Rust on Linux userspace still cannot guarantee hard real-time safety. Long-term deterministic safety + closed-loop motor/encoder/IMU control belongs on a dedicated MCU (`STM32G431` / `RP2040`, C or Rust/Embassy) per [PRODUCTION_DFM_PLAN.md](PRODUCTION_DFM_PLAN.md). |
| **`depth_clearance.py` / `fast_vision.py` / `world_state.py`** | `1,788` LOC / `~133 MiB` peak worker | `ort` crate (ONNX Runtime) + `image` | ~`30-50 MiB` peak worker RSS, faster cold spawn | **Low priority.** C++ ONNX Runtime inference (`87-94 ms` depth, `~45-80 ms` YOLO11n) already dominates; only worth doing if profiling shows Python pre/post-processing glue matters. |
| **`camera_hub.py`** | `999` LOC / `76 MiB` | `libcamera-rs` or `rpicam-vid` child process | ~`30-40 MiB` RAM | **Do NOT rewrite in Rust.** High breakage risk against Raspberry Pi 5 `libcamera`/PiSP downstream version churn (`shiguredo/libcamera-rs` pins older `libcamera` versions). Keep Python `picamera2` (or C++ if ever needed). |
| **Full `ai-chatbot.py` + `system_tools.py` + `system_diagnostics.py` + `web_search.py`** | `10,502` LOC | `tokio` state machine, HTTP/SSE, regex router, tool schemas | Minimal RAM gain (model weights dominate) | **Do NOT rewrite wholesale.** Multi-month effort, high regression risk across 384+ unit/e2e tests, slower iteration on prompts, routing, and tools. |
| **`llama-server`, `qmlscene`, Android app, ONNX/sherpa/VOSK/Piper** | Native C++ / Kotlin | Already native | None | **Do NOT touch.** |

---

## 4. Verified Pi 5 Rust Ecosystem & Hardware Guardrails

Checked against primary repositories on 2026-12-30:

1. **GPIO on Pi 5 (`RP1` chip):**
   - **`golemparts/rppal` is archived** (`2025-07-01`). Do not start new code on it.
   - Use active fork **`rpi-pal/rpi-pal`** (MIT) or direct **`libgpiod` v2** bindings targeting `/dev/gpiochip4`.
   - Never use legacy sysfs or direct MMIO register GPIO on Pi 5.
2. **Camera stack:**
   - **`shiguredo/libcamera-rs`** (`4` stars, Apache-2.0) pins specific upstream `libcamera` versions; Raspberry Pi OS `libcamera`/PiSP updates frequently break strict version pins. Keep `picamera2`.
3. **ONNX Runtime (`ort`):**
   - Viable wrapper over ONNX Runtime for YOLO/Depth/TTS workers; exact current `crates.io` RC version was `not verified` during this audit (API still pre-2.0 stable).
4. **Build, deploy & CI overhead:**
   - Introducing Rust adds either cross-compilation (`aarch64-unknown-linux-gnu` via `cross`/`cargo-zigbuild`) or on-Pi compilation to `setup.sh`, `deploy-to-rpi.sh`, and GitHub Actions CI.
   - Every rewritten daemon must preserve its existing Unix socket / HTTPS / file-IPC contract so `verify-robot.sh` and Python/Android clients stay unchanged and rollback to the Python service remains one systemd unit switch.

---

## 5. Recommended Phased Path (When/If Resumed)

Do not start Rust work while active feature work (Poly Calisto 3200 acoustic gates, Option A single-battery power + `INA219`, or Arabic/Egyptian ASR closure) is still moving quickly. When the interfaces stabilize, choose one of two clear starting points:

1. **Option A -- Low-Risk Pipeline PoC + Security/RAM Win (Recommended first Rust code):**
   - **Step 1:** Rewrite `shatrox-buttons.py` (optionally absorbing `touch-monitor` and `volume-monitor`) as a single tiny binary (`~2 MiB` RSS) to prove cross-compilation, packaging in step `08`, CI checks, and rollback with near-zero risk.
   - **Step 2:** Rewrite `robot_api.py` (`axum` + `rustls` + `mdns-sd`) behind the exact `/api/v1/*` contract, cutting `~40 MiB` RSS and hardening the network-facing TLS/auth boundary.
2. **Option B -- Real Idle CPU/Battery Win (Recommended after Calisto 3200 arrives):**
   - Extract **`shatrox-audio-front`** (ALSA capture + resampler + VAD + wake/stop + single-language ASR/TTS) over a local Unix socket to cut the **`20.3%` continuous idle CPU** in `ai-chatbot.py` and keep English/Arabic speech runtimes isolated from Python orchestration.

**Explicit non-goals:** No wholesale `ai-chatbot.py` rewrite, no `camera_hub.py` Rust port, and no Linux-userspace hard-real-time safety claims for motor control.
