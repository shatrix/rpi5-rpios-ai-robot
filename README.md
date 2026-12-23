# RPi 5 AI Robot Setup for Raspberry Pi OS

![RPi 5 AI Robot](images/hardware/rpi5-robot-full.jpg)

> 🖨️ **3D Printable Parts:** SCAD scripts, STL files, and a full 3MF project for all 3D printed parts are available at [shatrix/rpi5_robot_openscad](https://github.com/shatrix/rpi5_robot_openscad)

Automated setup to replicate a Yocto-based AI robot system on Raspberry Pi OS (Debian 13).

## Hardware Requirements

- **Board:** Raspberry Pi 5 (4GB RAM minimum)
- **Display:** 3.5" SPI Touch Display (piscreen compatible)
- **Camera:** Raspberry Pi Camera Module 3 (IMX708)
- **Audio:** USB Microphone and Speakers
- **Buttons:** 8x GPIO buttons (K1-K8) on GPIO pins: 5, 6, 13, 19, 26
- **Motor Control:** Waveshare Motor Driver HAT (I2C, PCA9685 PWM, TB6612FNG H-bridge)
- **Motors:** 4x DC geared motors with 48mm Mecanum wheels (paired: 2 left, 2 right) powered by 7.2V battery
- **Sensors:** 2x HC-SR04-P ultrasonic sensors (3.3V) - Left: GPIO 22/23, Right: GPIO 16/12
- **Storage:** 16GB+ SD card or NVMe SSD (32GB+ recommended for models)
- **Cooling:** Official RPi 5 Active Cooler (recommended)

> 📘 **[Hardware Connections Guide](docs/HARDWARE_CONNECTIONS.md)** - Complete wiring reference with GPIO pinouts, diagrams, and parts list.

## Features

- **Wake Word:** Hands-free activation with "Hey Jarvis" (OpenWakeWord)
- **Smart Voice Detection (VAD):** Automatically detects end of speech for natural conversation (no push-to-talk needed)
- **Voice Chat:** 
  - Hands-free: "Hey Jarvis" -> Speak command -> Auto-stop
  - Manual: Hold K1 button -> Speak -> Release
- **AI Voice Commands:** Natural language system control
  - Volume control: "set volume to 50%", "change volume too seventy"
  - Time/Date queries: "what time is it?", "what's the date?"
  - Camera trigger: "take a picture"
  - System control: "shutdown system"
  - **Motor control:** "go forward", "move backward", "turn left", "turn right", "stop"
  - **Explore mode:** "explore" - autonomous roaming with obstacle avoidance (say "stop" to end)
  - **Distance query:** "how far is the obstacle?"
  - **Vision navigation (interruptible with "stop" or K1):** "find my phone", "look for the cat", "come here", "follow me"
- **Camera Vision:** Press K3 to capture and describe what the camera sees
  - **Photo Overlay:** Captured images display on-screen for 5 seconds with fade animations
- **Motor Control:** Autonomous movement with obstacle detection
  - **4 DC Motors:** Tank-style differential drive (left/right channels)
  - **Dual Ultrasonic Sensors:** Left + Right 3.3V HC-SR04-P (20cm safety distance)
  - **Smart Avoidance:** Turns away from obstacle side (left obstacle -> turn right)
  - **Explore Mode:** Continuous movement with automatic obstacle avoidance
  - **Voice Control:** Natural language motor commands via AI chatbot
  - **Movement Commands:** Forward, backward, turn left, turn right via socket API
- **Text-to-Speech:** Natural-sounding Piper neural TTS
- **Speech Recognition:** Offline VOSK ASR (no internet required after setup)
- **LLM (Offline-First):** Native-compiled **`llama.cpp` (`llama-server`)** built for RPi 5 Cortex-A76 (`-DGGML_NATIVE=ON -DGGML_CPU_KLEIDIAI=ON -DGGML_LTO=ON`) running **`Qwen3.5-0.8B-UD-Q4_K_XL.gguf`** + **`mmproj-F16.gguf`** (~729 MB on disk, ~1.43 GB RSS, always pinned in RAM on boot, thinking disabled)
  - **Fully Offline Default:** Single multimodal model handles chat (~3.3s @ ~13.4 t/s), tool calling (~5.4s), camera description (~5.4s at 336x252), and vision search (~3.2s/frame at 280x210) on a 4 GB RPi 5
  - **Optional Ollama Backend:** Switch `[llm] backend = ollama` (local `qwen3.5:0.8b-q8_0` or optional LAN GPU server with automatic local fallback)
  - **Smart Command Optimization:** Zero-parameter commands (camera, stop, explore, time, date, distance) execute instantly without LLM delay; parameterized commands scope tool schemas to the matched category
- **Robot Face GUI:** QML-based display with animated eyes, CPU temp, volume badge, touch interaction, camera photo overlay

## Hardware Photos

<table>
<tr>
<td width="50%">

![Assembled Robot Head](images/hardware/rpi5-assembled-robot-head.jpg)
*Assembled robot head with 3.5" display and camera*

</td>
<td width="50%">

![Robot Front View](images/hardware/rpi5-front-robot-head.jpg)
*Front view showing animated robot face*

</td>
</tr>
<tr>
<td width="50%">

![Camera and Microphone Setup](images/hardware/rpi5-camera-mic.jpg)
*RPi Camera Module 3 and USB microphone*

</td>
<td width="50%">

![GPIO Button Testing](images/hardware/rpi5-test-buttons.jpg)
*GPIO button layout for robot controls*

</td>
</tr>
<tr>
<td width="50%">

![Complete Robot](images/hardware/complete_robot.jpg)
*Fully assembled robot with head and body*

</td>
<td width="50%">

![Robot Open Body](images/hardware/robot_open_body.jpg)
*Internal components: Motor HAT, battery, and wiring*

</td>
</tr>
<tr>
<td width="50%">

![Robot Wheels](images/hardware/robot_wheels.jpg)
*48mm Mecanum wheels with ultrasonic sensor mounting*

</td>
<td width="50%">

</td>
</tr>
</table>

## Quick Start

### 1. Flash Raspberry Pi OS

Flash the latest **Raspberry Pi OS (64-bit, Debian 13 Bookworm)** to your SD card or SSD.

### 2. Deploy Project to RPi

**Option A: Using deployment script** (recommended)
```bash
# From your laptop
cd rpi5-rpios-ai-robot
./deploy-to-rpi.sh <RPI_IP> [username]

# Examples:
./deploy-to-rpi.sh 192.168.2.134        # Deploy to pi@192.168.2.134
./deploy-to-rpi.sh 192.168.2.134 shatrix  # Deploy with custom user
```

**Option B: Manual copy**
```bash
scp -r rpi5-rpios-ai-robot pi@<raspberry-pi-ip>:~/
```

### 3. Run Setup Script

```bash
# SSH to Raspberry Pi
ssh pi@<raspberry-pi-ip>

# Navigate to project
cd ~/rpi5-rpios-ai-robot

# Run setup (requires sudo)
sudo ./setup.sh
```

The setup will:
- Update system packages
- Expand filesystem (requires reboot)
- Install all dependencies
- Configure hardware (display, camera, audio)
- **Prompt for Ollama configuration:**
  - **Option 1:** Local Ollama (fully offline, slower vision ~60s)
  - **Option 2:** Network Ollama (GPU server, faster vision ~2s with auto-fallback)
- Download and configure AI models (~2.7GB download for local mode)
- Install and enable all services
- **Remember completed steps** - re-running skips already completed tasks

**Time:** ~30-45 minutes (depending on internet speed)

### Setup Script Options

The setup script supports smart execution modes:

```bash
# Smart mode (default) - skips already completed steps
sudo ./setup.sh

# Force re-run everything
sudo ./setup.sh --force

# Run only specific step (e.g., step 08 = install services)
sudo ./setup.sh --step 08

# Force run specific step (ignores completion status)
sudo ./setup.sh --force --step 08

# Resume from specific step
sudo ./setup.sh --from-step 06

# Reconfigure without reinstalling
sudo ./setup.sh --reconfigure

# Show all options
./setup.sh --help
```

**Key Features:**
- **State tracking**: Remembers completed steps, skips them on re-run (requires `jq`)
- **Smart file installation**: Only updates changed files (checksum-based)
- **Config preservation**: Existing configurations preserved unless `--reconfigure`
- **Selective execution**: Run individual steps or resume from any point

## Button Functions

| Button | GPIO | Function |
|--------|------|----------|
| **K1** | 5 | Voice Chat & AI Commands (hold to speak) |
| **K2** | 6 | Play greeting message |
| **K3** | 13 | Camera vision (capture and describe) |
| **K4** | 19 | Fun sound ("zoozoo haii yaii yaii") |
| **K8** | 26 | System shutdown |

**K1 Voice Commands:** Speak naturally to control the robot:
- Volume: "set volume to 50", "change volume too seventy"
- Time: "what time is it?", "tell me the time"
- Date: "what's the date today?"
- Camera: "take a picture"
- System: "shutdown system"

**Note:** If K1 button release is not detected, press K1 again to stop recording (toggle fallback).

## System Architecture

### Local Mode (Fully Offline)
```
┌─────────────────────────────────────────────┐
│         3.5" Touch Display (QML)            │
│    ┌─────────────────────────────────┐     │
│    │   Robot Face with Eyes          │     │
│    │   CPU Temp · Log Display        │     │
│    └─────────────────────────────────┘     │
└─────────────────────────────────────────────┘
                     │
        ┌────────────┴────────────┐
        │                         │
┌───────▼────────┐      ┌─────────▼────────┐
│ Button Service │      │  AI Chatbot      │
│  (8 GPIO pins) │◄────►│  Orchestration   │
└────────────────┘      └──────────────────┘
                               │
        ┌──────────────────────┼──────────────┐
        │                      │              │
┌───────▼─────┐    ┌──────────▼──┐    ┌──────▼──────┐
│ VOSK ASR    │    │   Ollama    │    │  Piper TTS  │
│ (Offline)   │    │  LLM Server │    │  (Neural)   │
└─────────────┘    └─────────────┘    └─────────────┘
                         │
              ┌──────────┴──────────┐
              │                     │
        ┌──────▼─────┐      ┌───────▼────────┐
        │ Llama 3.2  │      │  Moondream     │
        │ 1B Text    │      │  Vision (~60s) │
        └────────────┘      └────────────────┘
```

### Network Mode (GPU Accelerated with Fallback)
```
┌─────────────────────────────────────────────┐
│         3.5" Touch Display (QML)            │
│    ┌─────────────────────────────────┐     │
│    │   Robot Face with Eyes          │     │
│    │   CPU Temp · Log Display        │     │
│    └─────────────────────────────────┘     │
└─────────────────────────────────────────────┘
                     │
        ┌────────────┴────────────┐
        │                         │
┌───────▼────────┐      ┌─────────▼────────┐
│ Button Service │      │  AI Chatbot      │
│  (8 GPIO pins) │◄────►│  Orchestration   │
└────────────────┘      └──────────────────┘
                               │
        ┌──────────────────────┼──────────────┐
        │                      │              │
┌───────▼─────┐    ┌──────────▼──┐    ┌──────▼──────┐
│ VOSK ASR    │    │Local Ollama │    │  Piper TTS  │
│ (Offline)   │    │ (Fallback)  │    │  (Neural)   │
└─────────────┘    └──────────────┘    └─────────────┘
                         │
        ┌────────────┬───┴───┬────────────────┐
        │            │       │                │
  ┌─────▼─────┐  ┌──▼───────▼─────────┐  ┌───▼────────┐
  │ Llama 3.2 │  │ Network Ollama GPU │  │ Moondream  │
  │ 1B Text   │  │  (Primary Vision)  │  │ (Fallback) │
  └───────────┘  │   qwen3-vl (~2s)   │  │   (~60s)   │
                 └────────────────────┘  └────────────┘
```

## Services

All services are managed by systemd:

```bash
# Check status
sudo systemctl status ollama ai-chatbot shatrox-buttons shatrox-display shatrox-motor-control

# View logs
sudo journalctl -u ai-chatbot -f
sudo journalctl -u shatrox-buttons -f
sudo journalctl -u shatrox-motor-control -f

# Restart service
sudo systemctl restart ai-chatbot
sudo systemctl restart shatrox-motor-control
```

## Motor Control

The robot supports autonomous movement via the Waveshare Motor Driver HAT with obstacle detection.

### Testing Motors

**Interactive Test Menu:**
```bash
# Run interactive motor test utility
sudo bash scripts-helpers/test-motors.sh
```

**Manual Testing:**
```bash
# Test distance sensor
sudo python3 -c "from motor_controller import MotorController; mc=MotorController(); print(f'Distance: {mc.read_distance():.1f}cm')"

# Run full motor test sequence
sudo python3 /usr/local/bin/motor_controller.py --demo

# Test individual movements via Python
sudo python3 << EOF
from motor_controller import MotorController
mc = MotorController()
mc.move_forward(speed=50, duration=2)  # Forward 2 seconds
mc.turn_left(speed=50, angle=90)        # Turn left 90°
mc.stop()
EOF
```

### Programmatic Control

Send JSON commands via Unix socket (`/tmp/shatrox-motor-control.sock`):

```python
import socket, json

def send_motor_command(command_dict):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect('/tmp/shatrox-motor-control.sock')
    sock.sendall(json.dumps(command_dict).encode())
    response = json.loads(sock.recv(1024).decode())
    sock.close()
    return response

# Move forward at 50% speed for 3 seconds
send_motor_command({"action": "move_forward", "speed": 50, "duration": 3})

# Turn right 90 degrees
send_motor_command({"action": "turn_right", "speed": 50, "angle": 90})

# Read distance sensor
distance = send_motor_command({"action": "get_distance"})

# Emergency stop
send_motor_command({"action": "stop"})
```

### Hardware Verification

```bash
# Check I2C devices (Motor HAT should appear at 0x40)
sudo i2cdetect -y 1

# Verify ultrasonic sensor GPIO pins (Left: 22/23, Right: 16/12)
gpioinfo gpiochip4 | grep -E "line +(12|16|22|23):"

# Check motor service status
sudo systemctl status shatrox-motor-control
```

### Obstacle Avoidance

The robot automatically detects obstacles using the HC-SR04-P ultrasonic sensor and can respond with configurable behavior:

| Behavior Mode | Description |
|---------------|-------------|
| `stop_only` | Stop immediately when obstacle detected |
| `backup` | Stop, then back up for 1 second |
| `backup_and_turn` | Stop, back up, then turn (alternates left/right) - **DEFAULT** |

**Configure obstacle behavior via socket:**
```python
# Set to stop-only mode
send_motor_command({"action": "set_obstacle_behavior", "behavior": "stop_only"})

# Set to backup mode
send_motor_command({"action": "set_obstacle_behavior", "behavior": "backup"})

# Set to full avoidance (default)
send_motor_command({"action": "set_obstacle_behavior", "behavior": "backup_and_turn"})

# Get current status (distance, behavior, state)
send_motor_command({"action": "get_status"})
```

**Note:** Obstacle avoidance only triggers when the robot is actively moving forward. Backward movement and turns are not affected.



### Local Offline Performance (`llama.cpp` Default vs. Optional Ollama)

By default, the robot runs **100% offline on the RPi 5** using native-compiled `llama-server` (`Cortex-A76` + `KleidiAI` + `LTO`, `-fa on -ctk q8_0 -ctv q8_0 --cache-reuse 256 --jinja --reasoning-budget 0`) with `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf`.

**Measured Local Performance on RPi 5 (4 GB RAM, Offline):**
| Task | `llama-server` (`UD-Q4_K_XL` + `mmproj-F16`) | Ollama (`qwen3.5:0.8b-q8_0`) | Old (`llama3.2:1b` + `moondream`) |
|------|----------------------------------------------|------------------------------|-----------------------------------|
| Short text Q&A (warm) | **`3.3s` (~13.4 t/s)** | `4.1s` (~10.5 t/s) | ~4-5s |
| Zero-arg commands (time/date/distance/stop/camera) | **`<0.1s`** | `<0.1s` | ~7s |
| Camera description (`336x252`) | **`5.4s`** | `9.3s` | ~60s (`moondream`) |
| Vision search / person tracking (`280x210`) | **`3.2s/frame`** | `6.2s/frame` | ~60s/frame |
| Resident RSS (pinned on boot) | **`~1.43 GB`** | `~1.3 GB` | ~2.6 GB |

To switch backends or optionally offload to a LAN GPU Ollama server, edit `/etc/ai-chatbot/config.ini`:

```ini
[llm]
# 'llamacpp' (default, fastest on RPi 5) or 'ollama'
backend = llamacpp

[llamacpp]
server_url = http://127.0.0.1:8080
model_name = qwen3.5
timeout = 60

[ollama]
# Use 'local' for offline RPi 5, or '<OLLAMA_HOST>:11434' for optional GPU server
ollama_host = local
network_text_model = qwen3.5:0.8b-q8_0
network_vision_model = qwen3.5:0.8b-q8_0
network_timeout = 5
```

Then restart: `sudo systemctl restart ai-chatbot` (network mode automatically falls back to local Ollama if unreachable).

### Waiting Filler Audio (`[fillers]`)

While waiting for slower local LLM or vision responses, `ai-chatbot.py` can play pre-cached short filler clips without running Piper during active inference. Clips are synthesized once on startup to `/var/cache/ai-chatbot/fillers` (keyed by resolved Piper voice path and phrase text) and reused across restarts.

Configure under `[fillers]` in `/etc/ai-chatbot/config.ini`:
- `enabled`: `true` or `false` to enable/disable waiting fillers.
- `initial_delay`: seconds before the first clip plays (default `1.5`, so fast responses stay immediate).
- `repeat_min` / `repeat_max`: random repeat interval bounds in seconds while still waiting (default `4.0` to `6.0`).
- `max_count`: maximum number of filler clips per request (default `3`).
- `cache_dir`: persistent WAV cache directory (default `/var/cache/ai-chatbot/fillers`).
- `phrases`: pipe-delimited (`|`) list of ASCII phrases; played randomly without repeating the previous clip.

## Storage Requirements

| Component | Size |
|-----------|------|
| System + Dependencies | ~2 GB |
| `llama.cpp` (`llama-server` + `llama-bench`) | ~32 MB |
| `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf` | ~730 MB |
| VOSK English model | 40 MB |
| Piper TTS voices | 200 MB |
| **Total** | **~3.0 GB** |

**Recommended:** 16GB+ storage (NVMe SSD recommended for faster boot and model loads).

## Known Issues

### Wake Word Stability (Network Mode)
When using network Ollama for text chat, the wake word detection may become unresponsive after 2-3 interactions. **Workaround:** Restart the service:
```bash
sudo systemctl restart ai-chatbot
```
This is a threading/synchronization issue under investigation. Local ollama mode is stable.

### Display Indicator Stuck
The mic indicator on the QML display may occasionally remain visible after "no speech detected" events. **Workaround:** Restart the display service:
```bash
sudo systemctl restart shatrox-display
```

---

## Troubleshooting

### Display Not Working

```bash
# Check config.txt
cat /boot/firmware/config.txt | grep piscreen

# Should show:
# dtoverlay=piscreen,speed=18000000,drm,rotate=0
```

### Audio Not Working

```bash
# List audio devices
aplay -l

# Test speaker
/usr/local/bin/speak "Testing audio"

# Check ALSA config
cat /etc/asound.conf
```

### Camera Not Working

```bash
# Test camera
libcamera-still -o /tmp/test.jpg --nopreview
ls -lh /tmp/test.jpg
```

### Buttons Not Responding

```bash
# Check GPIO chip (should be gpiochip4 on RPi OS)
gpioinfo

# Check button service
sudo systemctl status shatrox-buttons
sudo journalctl -u shatrox-buttons -n 50
```

### Out of Memory

If AI responses are slow or services crash:

```bash
# Check memory
free -h

# Restart Ollama to free memory
sudo systemctl restart ollama

# Consider using only one model at a time
# Or use network Ollama for vision processing
# Edit /etc/ai-chatbot/config.ini to configure network mode
```

### Network Ollama Not Working

```bash
# Check network connectivity
ping 192.168.2.170

# Test Ollama API
curl http://192.168.2.170:11434/api/version

# Check logs for fallback messages
sudo journalctl -u ai-chatbot -n 100 | grep -i "network\|fallback"

# Verify model exists on server
# SSH to network server and run: ollama list
```

## Upgrading VOSK Model

For better accuracy, upgrade to the larger VOSK model:

```bash
cd /tmp
wget https://alphacephei.com/vosk/models/vosk-model-en-us-0.22.zip
unzip vosk-model-en-us-0.22.zip
sudo rm -rf /usr/share/vosk-models/vosk-model-small-en-us-0.15
sudo mv vosk-model-en-us-0.22 /usr/share/vosk-models/
sudo systemctl restart ai-chatbot
```

**Note:** Larger model requires more RAM (~1.5GB vs 300MB).

## Reference

This project is based on a Yocto-based AI robot system. The original Yocto layer can be found at:
- `/home/shatrix/yocto/rpi_yocto_shatrix/meta-shatrox-rpi/`

## License

MIT License - see individual component licenses for details.

## Credits

- **Ollama:** Local LLM runtime
- **VOSK:** Offline speech recognition
- **Piper:** Neural text-to-speech
- **Llama 3.2:** Meta AI (text model)
- **Moondream:** vikhyatk (vision model)
