# AGENTS.md - RPi 5 AI Robot (`rpi5-rpios-ai-robot`)

Guide for AI agents working on this repo: automated setup and runtime stack for a Raspberry Pi 5 AI robot on Raspberry Pi OS 64-bit (Debian 13 / Trixie or Bookworm), ported from `meta-shatrox-rpi`. 3D enclosure files live in `shatrix/rpi5_robot_openscad`.

## 1. Repo Shape & Docs To Read
- **Source of truth is the repo**, not installed copies on the Pi. Edit repo files, deploy, and reinstall via step `08`.
- `setup.sh` / `deploy-to-rpi.sh`: Stateful root installer (`scripts/00-..` through `11-..`, state lib `scripts/lib/setup-state.sh`) and rsync deploy helper.
- `python/`: Runtime daemons (`ai-chatbot.py`, `system_tools.py`, `shatrox-buttons.py`, `motor_controller.py`, `WavesharePCA9685.py`) and `requirements.txt`.
- `qml/`: QtQuick 2.15 robot face (`shatrox-display.qml`, `shatrox-display-start`, `shatrox-touch-monitor`, `shatrox-volume-monitor`).
- `services/`: 7 systemd unit files installed to `/etc/systemd/system/`.
- `scripts-helpers/`: `speak`, `detect-audio.sh`, `startup-sound.sh`, `test-motors.sh`, and deprecated `import-ollama-models.sh`.
- `config/` & `configs/`: Default `ai-chatbot.ini` and `logrotate-ai-robot`.
- **Docs:** `README.md` (overview), `docs/HARDWARE_CONNECTIONS.md` (wiring/pinout reference), `VERIFICATION_GUIDE.md` (hands-on test cases and expected log patterns), `models/model-urls.txt`.

## 2. Hardware & GPIO Pinout Rules
Target: **RPi 5 (4GB+ RAM, `aarch64`)** + official Active Cooler. GPIO uses **`/dev/gpiochip4`** with `gpiod >= 2.0.0` (`gpiod.request_lines`).
- **3.5" SPI Touch Display (`piscreen`):** SPI0 (GPIO 8, 9, 10, 11), DC=24, RST=25, Backlight PWM=18, Touch CS=7 (`SPI0_CE1`), Touch IRQ=17. Overlay in `/boot/firmware/config.txt`: `dtoverlay=piscreen,speed=18000000,drm,rotate=0,penirq_recheck_delay_usecs=100`.
- **Camera Module 3 (IMX708):** CSI-2 (`camera_auto_detect=1`). Mounted **upside-down**; captures must pass `--rotation 180` (`rpicam-still`, fallback `libcamera-still`).
- **Audio:** USB mic + speakers (ALSA card 0, `/etc/asound.conf`, mixer control `Speaker`).
- **Buttons (`shatrox-buttons.py`, internal pull-up, active-low, 50ms debounce):** `K1`=GPIO 5 (hold-to-talk + toggle fallback + 15s timeout), `K2`=GPIO 6 (greeting), `K3`=GPIO 13 (camera vision), `K4`=GPIO 19 (fun sound), `K8`=GPIO 26 (countdown + `shutdown -h now`).
- **Waveshare Motor HAT:** I2C1 GPIO 2 (SDA) / 3 (SCL), PCA9685 at **`0x40`** (50 Hz) -> TB6612FNG: Ch A Left (2 motors parallel) `PWMA=0, AIN1=1, AIN2=2`; Ch B Right (2 motors parallel) `PWMB=5, BIN1=3, BIN2=4`. Separate 7.2V NiMH/2S LiPo battery for motors only.
- **Dual Ultrasonic Sensors (3.3V HC-SR04-P ONLY; 5V echo damages RPi5 GPIO):** Left-front Trig=GPIO 22 / Echo=GPIO 23; Right-front Trig=GPIO 16 / Echo=GPIO 12.
- **Pin Conflict Rules (DO NOT VIOLATE):**
  - **NEVER use GPIO 4 (Pin 7):** causes phantom touch events with `piscreen`/ADS7846.
  - **Reserved:** GPIO 2-3 (I2C), 7-11, 17, 18, 24, 25 (display/touch). **Unused safe GPIOs:** 20, 21, 27.

## 3. Software Architecture & IPC

### Systemd Services (all run as `root`)
| Service | Installed Target | Role |
|---|---|---|
| `ollama.service` | Ollama daemon | Local LLM runtime (`Requires=` of `ai-chatbot.service`) |
| `ai-chatbot.service` | `/usr/local/bin/ai-chatbot.py` | Wake word, PyAudio/VAD, VOSK ASR, command router, Ollama, camera, Piper TTS |
| `shatrox-buttons.service` | `/usr/local/bin/shatrox-buttons.py` | GPIO K1-K4/K8 monitor -> `ai-chatbot.sock` or `speak` |
| `shatrox-display.service` | `/usr/local/bin/shatrox-display-start` -> `/usr/share/shatrox/shatrox-display.qml` | Qt5 EGLFS/KMS 480x320 face UI (`QML_XHR_ALLOW_FILE_READ=1`) |
| `shatrox-touch-monitor.service` | `/usr/local/bin/shatrox-touch-monitor` | Polls `/proc/interrupts` for `ads7846` IRQ delta >= 3 (2s debounce) -> laugh |
| `shatrox-volume-monitor.service` | `/usr/local/bin/shatrox-volume-monitor` | Polls `amixer -c 0 get Speaker` every 500ms for QML badge |
| `shatrox-motor-control.service` | `/usr/local/bin/motor_controller.py` | PCA9685 drive + 10 Hz dual-ultrasonic avoidance + socket server |
| `startup-sound.service` | `/usr/local/bin/startup-sound.sh` | Oneshot: sets `Speaker` to 65% and speaks boot greeting |

### IPC Contracts & Important Paths
- **`/tmp/ai-chatbot.sock`** (`0666`, plain text, buttons -> chatbot): `START_RECORDING`, `STOP_RECORDING`, `CAMERA_CAPTURE`, `STATUS`, `RESET`.
- **`/tmp/shatrox-motor-control.sock`** (`0666`, JSON, `system_tools.py` / `test-motors.sh` -> motor): `move_forward`, `move_backward`, `turn_left`, `turn_right`, `stop`, `get_distance`, `get_sensors`, `test_motors`, `set_obstacle_behavior` (`stop_only`|`backup`|`backup_and_turn`), `get_obstacle_behavior`, `explore_start`, `explore_stop`, `get_status`.
- **QML File-Polled IPC** (`XMLHttpRequest` `file://`): `/tmp/ai-qa-display.txt` (500ms, empty resets banner), `/tmp/shatrox-photo-trigger` + `/tmp/shatrox-latest-photo.jpg` (200ms, 5s overlay), `/tmp/shatrox-touch-trigger` (100ms, laugh), `/tmp/shatrox-volume-status` (500ms), `/sys/class/thermal/thermal_zone0/temp` (500ms), `/tmp/shatrox-display.log`.
- **System Paths:** `/boot/firmware/config.txt`, `/etc/asound.conf`, `/etc/ai-chatbot/config.ini`, `/etc/logrotate.d/ai-robot`, `/usr/share/vosk-models/default`, `/usr/share/piper-voices/default.onnx`, `/usr/share/openwakeword-models/`, `/var/lib/rpi5-ai-robot/setup-state.json`.

### Runtime Pipelines
- **Voice & AI (`ai-chatbot.py` + `system_tools.py`):**
  - States: `WAKE_LISTENING` -> `WAKE_DETECTED` -> `LISTENING` -> `TRANSCRIBING` -> `ANSWERING` -> `SPEAKING` -> `WAKE_LISTENING` (or `IDLE`), plus `CAMERA`.
  - Single PyAudio stream on device `0` at 48 kHz mono int16 (3840 frames/read), decimated 3x to 16 kHz for OpenWakeWord, optional `webrtc_noise_gain`, and `pysilero_vad` (512-sample chunks).
  - `recording_lock` gives K1 button priority and disables VAD; `wake_word_paused` + 1.5s `tts_cooldown_until` blocks TTS self-triggers; `recording_watchdog` (5s poll, 20s stuck limit) clears stale recording/display state.
  - 2-stage router: Stage 1 regex (`detect_command_category`) bypasses LLM for `CAMERA_COMMAND`, `MOTOR_STOP` (checked before `SHUTDOWN_COMMAND`), `MOTOR_EXPLORE`, `VISION_SEARCH`, `VISION_COME_HERE`. Stage 2 uses Ollama tool-calling (`temperature=0.3`) for volume/time/date/shutdown/motor/distance. Non-commands run plain chat (`temperature=0.7`, `num_predict=50`). Network Ollama (`ollama_host != 'local'`) auto-falls back to local `ollama.chat()`.
- **Motor Control (`motor_controller.py`):**
  - 10 Hz dual-sensor loop (`OBSTACLE_DISTANCE_CM=20`) triggers avoidance **only when `is_moving_forward` is True**. `backup_and_turn` (default) reverses 1.0s at 50% and turns away from the blocked side (alternates if both blocked; auto-resumes forward in `explore_mode`).
  - Hardcoded calibration: `MIN_MOTOR_THRESHOLD=60`, `LEFT_SPEED_COMPENSATION=1.2`, `MECANUM_TURN_DURATION_90DEG=0.65`.
  - **Polarity:** `turn_left()` drives Left fwd + Right rev; `turn_right()` drives Left rev + Right fwd. Matches physical wiring; do not invert without testing on hardware.

## 4. Setup Flow & Deployment
- **Deploy cycle:** `./deploy-to-rpi.sh <RPI_IP> [user]` -> on Pi run `sudo ./setup.sh --force --step 08` (MD5 `smart_install`) -> `sudo systemctl restart <affected-services>`.
- **Setup steps (`scripts/00`..`11`):** 00 prep, 01 apt deps, 02 `config.txt`, 03 ALSA, 04 Ollama config/install, 05 VOSK, 06 Piper, 07 camera, 08 install services, 09 pull local models, 10 wake word/VAD, 11 motor/I2C setup.
- **Options (`./setup.sh --help` is authoritative):** smart mode skips steps in `setup-state.json` (needs `jq`); `--step N` / `--from-step N`; `--reconfigure`; `--reset-state`; `--force` resets step state **only** when used without `--step` or `--from-step`.

## 5. Known Code-vs-Config Traps
1. **`python/system_tools.py` is missing from `scripts/08-install-services.sh`:** `ai-chatbot.py` imports it from `/usr/local/bin/`; keep `/usr/local/bin/system_tools.py` synced if editing it (or update step 08 when asked).
2. **Hardcoded paths:** `08-install-services.sh` installs `WavesharePCA9685.py` to `/usr/local/lib/python3.13/dist-packages/`; `shatrox-motor-control.service` hardcodes `WorkingDirectory=/home/shatrix/rpi5-rpios-ai-robot/python`.
3. **`motor_controller.py` ignores `/etc/motor-control/config.ini`:** `11-motor-setup.sh` writes legacy single-sensor pins (22/23) there, but `motor_controller.py` uses module constants. Startup also checks Adafruit CircuitPython imports even though runtime uses `WavesharePCA9685` (`smbus`).
4. **Ollama config & dependency drift:** `04-ollama-setup.sh` writes `config.ini` without `[wake_word]` and skips local Ollama in network mode, yet `ai-chatbot.service` has `Requires=ollama.service` and step 09 waits for local Ollama. `ai-chatbot.py` fallback default for `wake_word.model_path` is `.tflite`, while step 10 and `config/ai-chatbot.ini` use `.onnx`.
5. **Python/apt dependency drift:** `python/requirements.txt` lists `webrtcvad`, while step 10 and `ai-chatbot.py` use `pysilero-vad==1.0.0` and `webrtc-noise-gain==1.2.3`. State tracking needs `jq`, not explicitly listed in `01-system-dependencies.sh`.
6. **Conversation history:** `ai-chatbot.py` tracks `self.conversation_history`, but `answer_question()` currently sends only system prompt + current question.
7. **QML `addLaughToLog()`:** References removed `logMonitor.logFile`; fails silently in `try/catch`.
8. **Runtime quirks:** Wake word can stall after 2-3 turns in network Ollama mode (workaround: `sudo systemctl restart ai-chatbot`); ADS7846 touch pen-down is unreliable, hence `shatrox-touch-monitor`.

## 6. Verification & Debugging
No centralized test runner exists; verify locally and with targeted Pi checks (`VERIFICATION_GUIDE.md`):
```bash
# Local syntax checks
python3 -m py_compile python/ai-chatbot.py python/system_tools.py python/shatrox-buttons.py python/motor_controller.py python/WavesharePCA9685.py
bash -n setup.sh deploy-to-rpi.sh scripts/*.sh scripts/lib/*.sh scripts-helpers/*.sh

# On RPi 5
sudo systemctl status ollama ai-chatbot shatrox-buttons shatrox-display shatrox-touch-monitor shatrox-volume-monitor shatrox-motor-control
sudo journalctl -u <service> -f
sudo i2cdetect -y 1                 # Expect PCA9685 at 0x40
gpioinfo gpiochip4                  # Verify button & ultrasonic lines
cat /tmp/ai-qa-display.txt          # Check for stuck LISTENING state
sudo bash scripts-helpers/test-motors.sh
```
Logs: `/var/log/robot-ai.log`, `/var/log/shatrox-motor.log`, `/var/log/rpi5-ai-robot-setup.log`, `/tmp/shatrox-display.log`.

## 7. Core Rules, Git & Communication
- **Verify first:** Read files before claiming facts. Do not infer behavior from names or README alone.
- **Minimal scope:** Tie changes strictly to the request; preserve unrelated/WIP edits, public interfaces, calibration values, and existing style. Only remove dead code/docs made obsolete by your change.
- **Keep docs in sync:** If changing GPIOs, IPC sockets/files, or systemd units, update `docs/HARDWARE_CONNECTIONS.md`, `README.md`, `scripts/08-install-services.sh`, and this `AGENTS.md`.
- **Destructive actions (require explicit approval):** Deleting files outside scope, rewriting git history, force push, hard reset, hardware/firmware writes, or modifying system state outside the repo.
- **Public repo & Git:** Never expose real LAN/WAN IPs, hostnames, credentials, tokens, or EXIF metadata (use `<RPI_IP>`, `<OLLAMA_HOST>:11434`). Never add `Co-authored-by` or AI attribution. Never commit, branch, tag, or push unless explicitly asked.
- **Communication:** Plain ASCII by default. No filler, apologies, or leading narration. State what changed, why, and how it was verified; separate facts from assumptions.
