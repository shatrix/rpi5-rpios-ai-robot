#!/bin/bash
################################################################################
# 08: Install Services
# Install Python scripts, QML app, helper scripts, and systemd services
################################################################################

set -e

# Smart install function: only copy if files differ or destination doesn't exist
# Usage: smart_install <mode> <source> <destination>
smart_install() {
    local mode="$1"
    local source="$2"
    local dest="$3"
    
    # Check if source exists
    if [ ! -f "$source" ]; then
        echo "  ❌ ERROR: Source file not found: $source"
        return 1
    fi
    
    # If destination doesn't exist, install it
    if [ ! -f "$dest" ]; then
        install -m "$mode" "$source" "$dest"
        echo "  ✓ Installed: $(basename "$dest") [NEW]"
        return 0
    fi
    
    # Compare checksums
    local src_sum dst_sum
    src_sum=$(md5sum "$source" | awk '{print $1}')
    dst_sum=$(md5sum "$dest" | awk '{print $1}')
    
    if [ "$src_sum" != "$dst_sum" ]; then
        install -m "$mode" "$source" "$dest"
        echo "  ✓ Updated: $(basename "$dest") [MODIFIED]"
        return 0
    else
        echo "  ⊘ Unchanged: $(basename "$dest")"
        return 0
    fi
}



echo "=== Installing Application Services ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Install Python dependencies
echo "→ Installing Python dependencies..."

# Install libgpiod system library & Debian Python bindings (avoids pip RECORD conflict on Debian 13)
apt install -y libgpiod-dev python3-libgpiod || apt install -y libgpiod-dev

# Install Python packages
pip3 install --break-system-packages requests "ollama>=0.6.0" "qrcode[pil]" zeroconf
if ! python3 -c "import gpiod" 2>/dev/null; then
    pip3 install --break-system-packages "gpiod>=2.2.0"
fi
if ! python3 -c "import sherpa_onnx" 2>/dev/null; then
    pip3 install --break-system-packages "sherpa-onnx>=1.12.0" || echo "  ⚠️  sherpa-onnx unavailable; ASR will fall back to VOSK"
fi

# Install Python scripts
echo "→ Installing Python service scripts..."
smart_install 0755 "$SCRIPT_DIR/python/robot_ipc.py" /usr/local/bin/robot_ipc.py
smart_install 0755 "$SCRIPT_DIR/python/ai-chatbot.py" /usr/local/bin/ai-chatbot.py
smart_install 0644 "$SCRIPT_DIR/python/asr_engine.py" /usr/local/bin/asr_engine.py
smart_install 0644 "$SCRIPT_DIR/python/system_tools.py" /usr/local/bin/system_tools.py
smart_install 0644 "$SCRIPT_DIR/python/system_diagnostics.py" /usr/local/bin/system_diagnostics.py
smart_install 0644 "$SCRIPT_DIR/python/web_search.py" /usr/local/bin/web_search.py
smart_install 0644 "$SCRIPT_DIR/python/repeat_command.py" /usr/local/bin/repeat_command.py
smart_install 0755 "$SCRIPT_DIR/python/robot_api.py" /usr/local/bin/robot_api.py
smart_install 0755 "$SCRIPT_DIR/python/camera_hub.py" /usr/local/bin/camera_hub.py
smart_install 0644 "$SCRIPT_DIR/python/camera_lease.py" /usr/local/bin/camera_lease.py
smart_install 0644 "$SCRIPT_DIR/python/fast_vision.py" /usr/local/bin/fast_vision.py
smart_install 0644 "$SCRIPT_DIR/python/world_state.py" /usr/local/bin/world_state.py
smart_install 0644 "$SCRIPT_DIR/python/depth_clearance.py" /usr/local/bin/depth_clearance.py
smart_install 0644 "$SCRIPT_DIR/python/filler_audio.py" /usr/local/bin/filler_audio.py
smart_install 0644 "$SCRIPT_DIR/python/stop_control.py" /usr/local/bin/stop_control.py
smart_install 0644 "$SCRIPT_DIR/python/voice_metrics.py" /usr/local/bin/voice_metrics.py
smart_install 0644 "$SCRIPT_DIR/python/tts_stream.py" /usr/local/bin/tts_stream.py
smart_install 0755 "$SCRIPT_DIR/python/shatrox-buttons.py" /usr/local/bin/shatrox-buttons.py
smart_install 0755 "$SCRIPT_DIR/python/motor_controller.py" /usr/local/bin/motor_controller.py

# Install Waveshare PCA9685 library alongside motor_controller.py and in system site-packages
if [ -f "$SCRIPT_DIR/python/WavesharePCA9685.py" ]; then
    smart_install 0644 "$SCRIPT_DIR/python/WavesharePCA9685.py" /usr/local/bin/WavesharePCA9685.py
    PY_PURELIB=$(python3 -c 'import sysconfig; print(sysconfig.get_path("purelib"))' 2>/dev/null || true)
    if [ -n "$PY_PURELIB" ] && [ -d "$PY_PURELIB" ]; then
        smart_install 0644 "$SCRIPT_DIR/python/WavesharePCA9685.py" "$PY_PURELIB/WavesharePCA9685.py"
    fi
    echo "✓ Waveshare PCA9685 library installed"
fi

echo "✓ Python scripts installed"

# Install helper scripts
echo "→ Installing helper scripts..."
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/speak" /usr/local/bin/speak
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/detect-audio.sh" /usr/local/bin/detect-audio.sh
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/startup-sound.sh" /usr/local/bin/startup-sound.sh
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/explore" /usr/local/bin/explore
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/voice-bench" /usr/local/bin/voice-bench
smart_install 0644 "$SCRIPT_DIR/scripts-helpers/voice-bench-corpus.json" /usr/local/bin/voice-bench-corpus.json
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/record-human-corpus" /usr/local/bin/record-human-corpus
smart_install 0755 "$SCRIPT_DIR/scripts-helpers/add-wifi.sh" /usr/local/bin/add-wifi.sh

echo "✓ Helper scripts installed"

# Install QML display app
echo "→ Installing QML robot face display..."
mkdir -p /usr/share/shatrox
smart_install 0644 "$SCRIPT_DIR/qml/shatrox-display.qml" /usr/share/shatrox/shatrox-display.qml
smart_install 0755 "$SCRIPT_DIR/qml/shatrox-display-start" /usr/local/bin/shatrox-display-start
smart_install 0755 "$SCRIPT_DIR/qml/shatrox-touch-monitor" /usr/local/bin/shatrox-touch-monitor
smart_install 0755 "$SCRIPT_DIR/qml/shatrox-volume-monitor" /usr/local/bin/shatrox-volume-monitor
mkdir -p /usr/share/shatrox/brand
smart_install 0644 "$SCRIPT_DIR/brand/logo/shatrox-app-icon-512.png" /usr/share/shatrox/brand/shatrox-app-icon-512.png

echo "✓ QML app installed"

# Install or idempotently migrate configuration (adds missing sections/keys without overwriting user settings)
echo "→ Installing AI chatbot configuration..."
mkdir -p /etc/ai-chatbot
if [ ! -f /etc/ai-chatbot/config.ini ]; then
    smart_install 0644 "$SCRIPT_DIR/config/ai-chatbot.ini" /etc/ai-chatbot/config.ini
    echo "  ✓ Default configuration installed"
else
    python3 - "$SCRIPT_DIR/config/ai-chatbot.ini" /etc/ai-chatbot/config.ini << 'PYEOF'
import configparser, sys
default_path, target_path = sys.argv[1], sys.argv[2]
default_cfg = configparser.ConfigParser()
default_cfg.read(default_path)
target_cfg = configparser.ConfigParser()
target_cfg.read(target_path)
added = []
had_nav_immediate = target_cfg.has_option("camera", "nav_immediate_capture")
for sec in default_cfg.sections():
    if not target_cfg.has_section(sec):
        target_cfg.add_section(sec)
    for k, v in default_cfg.items(sec):
        if not target_cfg.has_option(sec, k):
            target_cfg.set(sec, k, v)
            added.append(f"{sec}.{k}")
OLD_PROMPTS = (
    "You are a helpful robot. Answer in 1 sentence maximum. Be direct and concise.",
    "You are Jarvis, SHATROX, a friendly home robot assistant. Answer in 1-2 short spoken sentences. Put the answer first. Use plain speech with no markdown, lists, or URLs. Ask at most one question.",
    "You are Jarvis, SHATROX, a friendly home robot assistant. Answer in one or two short spoken sentences. Put the answer first. Use plain speech with no markdown, lists, links, or emojis. Do not ask follow-up questions unless you need clarification.",
    "You are Jarvis, SHATROX, a friendly home robot assistant. Reply in at most two short spoken sentences total. Put the answer first. Use plain speech with no markdown, lists, links, emojis, or extra questions. Never add an offer to help or a closing question.",
)
NEW_PROMPT = default_cfg.get("llm", "system_prompt", fallback=OLD_PROMPTS[0])
if target_cfg.has_option("llm", "system_prompt") and target_cfg.get("llm", "system_prompt") in OLD_PROMPTS:
    target_cfg.set("llm", "system_prompt", NEW_PROMPT)
    added.append("llm.system_prompt")
# Raise the old 0.3 wake threshold to the repo default 0.5 (0.3 produced
# false wake triggers in noisy baseline testing)
NEW_THRESHOLD = default_cfg.get("wake_word", "threshold", fallback="0.5")
if target_cfg.has_option("wake_word", "threshold") and target_cfg.get("wake_word", "threshold").strip() == "0.3":
    target_cfg.set("wake_word", "threshold", NEW_THRESHOLD)
    added.append("wake_word.threshold")
# Align old template audio enhancement defaults with the verified Phase 1
# robot baseline (WebRTC AGC/NS disabled).
for audio_key, old_value in (("audio_auto_gain", "15"), ("audio_noise_suppression", "2")):
    new_value = default_cfg.get("wake_word", audio_key, fallback="0")
    if target_cfg.has_option("wake_word", audio_key) and target_cfg.get("wake_word", audio_key).strip() == old_value:
        target_cfg.set("wake_word", audio_key, new_value)
        added.append(f"wake_word.{audio_key}")
# One-time migration from pre-vision-nav configs (before nav_immediate_capture
# existed); preserve explicit user rollbacks to 280x210 or custom values.
NEW_NAV_RES = default_cfg.get("camera", "nav_vision_resolution", fallback="224x168")
if (
    not had_nav_immediate
    and target_cfg.has_option("camera", "nav_vision_resolution")
    and target_cfg.get("camera", "nav_vision_resolution").strip() == "280x210"
):
    target_cfg.set("camera", "nav_vision_resolution", NEW_NAV_RES)
    added.append("camera.nav_vision_resolution")
# Remove legacy 'halt' from default stop_phrases (hallucinates on floor/motor noise);
# preserve any custom user phrase list.
LEGACY_STOP_PHRASES = "stop | stop now | stop moving | halt | cancel | cancel search | cancel exploring"
NEW_STOP_PHRASES = default_cfg.get(
    "stop_control",
    "stop_phrases",
    fallback="stop | stop now | stop moving | cancel | cancel search | cancel exploring",
)
if (
    target_cfg.has_option("stop_control", "stop_phrases")
    and target_cfg.get("stop_control", "stop_phrases").strip() == LEGACY_STOP_PHRASES
):
    target_cfg.set("stop_control", "stop_phrases", NEW_STOP_PHRASES)
    added.append("stop_control.stop_phrases")
# Tune Phase A3 come-here arrival height from previous defaults (0.78/0.85) to 0.92
# (avoids early stop at ~60-75 cm on low-mounted camera); preserve custom user values.
NEW_STOP_BOX_H = default_cfg.get("vision_nav", "stop_box_height", fallback="0.92")
if (
    target_cfg.has_option("vision_nav", "stop_box_height")
    and target_cfg.get("vision_nav", "stop_box_height").strip() in ("0.78", "0.85")
):
    target_cfg.set("vision_nav", "stop_box_height", NEW_STOP_BOX_H)
    added.append("vision_nav.stop_box_height")
# Floor-polish Phase A3b explore visual clearance defaults (1.15 -> 1.05 block_ratio,
# 0.75 -> 0.90 steer_gain); preserve custom user values.
for vis_key, old_val, fallback_val in (
    ("block_ratio", "1.15", "1.05"),
    ("steer_gain", "0.75", "0.90"),
):
    new_val = default_cfg.get("visual_explore", vis_key, fallback=fallback_val)
    if (
        target_cfg.has_option("visual_explore", vis_key)
        and target_cfg.get("visual_explore", vis_key).strip() == old_val
    ):
        target_cfg.set("visual_explore", vis_key, new_val)
        added.append(f"visual_explore.{vis_key}")
if added:
    with open(target_path, "w") as f:
        target_cfg.write(f)
    print(f"  ✓ Migrated config keys: {', '.join(added)}")
else:
    print("  ⊘ Configuration already up to date")
PYEOF
fi

echo "✓ Configuration checked"

# Migrate existing /etc/motor-control/config.ini idempotently (preserving user overrides)
if [ -f /etc/motor-control/config.ini ]; then
    python3 - /etc/motor-control/config.ini << 'PYEOF'
import configparser, sys

target_path = sys.argv[1]
defaults = {
    "motors": {
        "default_speed": "70",
        "pwm_freq_hz": "1000",
        "min_motor_threshold": "60",
        "ramp_rate_pct_per_s": "220",
        "control_hz": "30",
        "emergency_brake_ms": "150",
        "turn_duration_90deg": "0.70",
    },
    "sensors": {
        "obstacle_distance_cm": "20",
        "median_window": "3",
    },
    "avoidance": {
        "behavior": "backup_and_turn",
        "apf_enabled": "true",
        "caution_distance_cm": "60",
        "apf_steer_gain": "0.75",
    },
}
cfg = configparser.ConfigParser()
cfg.read(target_path)
added = []
for section, pairs in defaults.items():
    if not cfg.has_section(section):
        cfg.add_section(section)
    for key, value in pairs.items():
        if not cfg.has_option(section, key):
            cfg.set(section, key, value)
            added.append(f"{section}.{key}")
if added:
    with open(target_path, "w") as f:
        cfg.write(f)
    print(f"  ✓ Migrated motor config keys: {', '.join(added)}")
else:
    print("  ⊘ Motor configuration already up to date")
PYEOF
fi

# Generate the remote API token once (preserved across reinstalls/updates)
echo "→ Preparing remote API token..."
API_TOKEN_FILE="/etc/ai-chatbot/api.token"
if [ ! -s "$API_TOKEN_FILE" ]; then
    (umask 077 && python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$API_TOKEN_FILE")
    echo "  ✓ Generated API token at $API_TOKEN_FILE"
else
    echo "  ⊘ Existing API token preserved"
fi
chmod 600 "$API_TOKEN_FILE"
chown root:root "$API_TOKEN_FILE" 2>/dev/null || true

# Generate TLS certificate/key, server ID, and paired token store (preserved)
echo "→ Preparing remote API TLS material and token store..."
/usr/bin/python3 /usr/local/bin/robot_api.py --init --config /etc/ai-chatbot/config.ini >/dev/null
echo "✓ API TLS material and token store ready"

# Install systemd service files
echo "→ Installing systemd service units..."
smart_install 644 "${SCRIPT_DIR}/services/llama-server.service" /etc/systemd/system/llama-server.service
smart_install 644 "${SCRIPT_DIR}/services/ai-chatbot.service" /etc/systemd/system/ai-chatbot.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-buttons.service" /etc/systemd/system/shatrox-buttons.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-display.service" /etc/systemd/system/shatrox-display.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-touch-monitor.service" /etc/systemd/system/shatrox-touch-monitor.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-volume-monitor.service" /etc/systemd/system/shatrox-volume-monitor.service
smart_install 644 "${SCRIPT_DIR}/services/startup-sound.service" /etc/systemd/system/startup-sound.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-motor-control.service" /etc/systemd/system/shatrox-motor-control.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-camera.service" /etc/systemd/system/shatrox-camera.service
smart_install 644 "${SCRIPT_DIR}/services/shatrox-api.service" /etc/systemd/system/shatrox-api.service

# Install Ollama systemd drop-in (used when backend = ollama)
if [ -f "${SCRIPT_DIR}/services/ollama-override.conf" ]; then
    mkdir -p /etc/systemd/system/ollama.service.d
    smart_install 644 "${SCRIPT_DIR}/services/ollama-override.conf" /etc/systemd/system/ollama.service.d/override.conf
fi

# Reload systemd and enable services for the configured backend
echo "→ Configuring backend dependency drop-in and enabling services..."
LLM_BACKEND=$(awk -F'=' '/^\[llm\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*backend[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' /etc/ai-chatbot/config.ini 2>/dev/null || true)
LLM_BACKEND=${LLM_BACKEND:-llamacpp}
OLLAMA_HOST=$(awk -F'=' '/^\[ollama\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*ollama_host[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' /etc/ai-chatbot/config.ini 2>/dev/null || true)
OLLAMA_HOST=${OLLAMA_HOST:-local}

mkdir -p /etc/systemd/system/ai-chatbot.service.d
if [ "$LLM_BACKEND" = "llamacpp" ]; then
    printf '[Unit]\nWants=llama-server.service\n' > /etc/systemd/system/ai-chatbot.service.d/backend.conf
    chmod 644 /etc/systemd/system/ai-chatbot.service.d/backend.conf
    systemctl daemon-reload
    systemctl disable --now ollama.service 2>/dev/null || true
    systemctl enable llama-server.service
elif [ "$OLLAMA_HOST" = "local" ]; then
    printf '[Unit]\nWants=ollama.service\n' > /etc/systemd/system/ai-chatbot.service.d/backend.conf
    chmod 644 /etc/systemd/system/ai-chatbot.service.d/backend.conf
    systemctl daemon-reload
    systemctl disable --now llama-server.service 2>/dev/null || true
    systemctl enable ollama.service 2>/dev/null || true
else
    rm -f /etc/systemd/system/ai-chatbot.service.d/backend.conf
    systemctl daemon-reload
    systemctl disable --now llama-server.service 2>/dev/null || true
fi
systemctl enable ai-chatbot.service
systemctl enable shatrox-buttons.service
systemctl enable shatrox-display.service
systemctl enable shatrox-touch-monitor.service
systemctl enable shatrox-volume-monitor.service
systemctl enable startup-sound.service
systemctl enable shatrox-motor-control.service
CAMERA_HUB_ENABLED=$(awk -F'=' '/^\[camera\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*hub_enabled[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' /etc/ai-chatbot/config.ini 2>/dev/null || true)
CAMERA_HUB_ENABLED=${CAMERA_HUB_ENABLED:-true}
if [ "$CAMERA_HUB_ENABLED" = "true" ] || [ "$CAMERA_HUB_ENABLED" = "1" ] || [ "$CAMERA_HUB_ENABLED" = "yes" ]; then
    systemctl enable shatrox-camera.service
else
    systemctl disable --now shatrox-camera.service 2>/dev/null || true
fi
systemctl enable shatrox-api.service

echo "✓ Services enabled"

# Create runtime IPC directory (/run/ai-robot via tmpfiles.d) and log files
echo "→ Creating runtime directories..."
if [ -f "$SCRIPT_DIR/configs/tmpfiles-ai-robot.conf" ]; then
    smart_install 644 "$SCRIPT_DIR/configs/tmpfiles-ai-robot.conf" /etc/tmpfiles.d/shatrox-robot.conf
    systemd-tmpfiles --create /etc/tmpfiles.d/shatrox-robot.conf 2>/dev/null || true
fi
mkdir -p /run/ai-robot/recordings /run/ai-robot/camera /var/cache/ai-chatbot/fillers
chmod 755 /run/ai-robot /run/ai-robot/camera /var/cache/ai-chatbot/fillers
chmod 750 /run/ai-robot/recordings

touch /run/ai-robot/display.log
chmod 644 /run/ai-robot/display.log

touch /var/log/robot-ai.log /var/log/shatrox-motor.log /var/log/robot-voice-metrics.jsonl
chmod 644 /var/log/robot-ai.log /var/log/shatrox-motor.log /var/log/robot-voice-metrics.jsonl

echo "✓ Runtime directories created"

# Install memory tuning sysctl configuration (reduces zram swapping under llama-server load)
echo "→ Installing sysctl memory tuning..."
if [ -f "$SCRIPT_DIR/configs/sysctl-ai-robot.conf" ]; then
    smart_install 644 "$SCRIPT_DIR/configs/sysctl-ai-robot.conf" /etc/sysctl.d/99-ai-robot.conf
    if command -v sysctl >/dev/null 2>&1; then
        sysctl -q -p /etc/sysctl.d/99-ai-robot.conf
    else
        echo 10 > /proc/sys/vm/swappiness
    fi
    echo "✓ sysctl memory tuning applied (vm.swappiness=$(cat /proc/sys/vm/swappiness))"
else
    echo "  ⚠ Warning: sysctl config not found, skipping..."
fi

# Install logrotate configuration
echo "→ Installing logrotate configuration..."
if [ -f "$SCRIPT_DIR/configs/logrotate-ai-robot" ]; then
    smart_install 644 "$SCRIPT_DIR/configs/logrotate-ai-robot" /etc/logrotate.d/ai-robot
    echo "✓ Log rotation configured (weekly, keep 4 weeks)"
else
    echo "  ⚠ Warning: logrotate config not found, skipping..."
fi

# Disable Wi-Fi power save on RPi 5 (prevents brcmfmac idle drops)
echo "→ Configuring NetworkManager Wi-Fi stability..."
if [ -f "$SCRIPT_DIR/configs/wifi-powersave-off.conf" ] && [ -d /etc/NetworkManager/conf.d ]; then
    smart_install 644 "$SCRIPT_DIR/configs/wifi-powersave-off.conf" /etc/NetworkManager/conf.d/wifi-powersave-off.conf
    IW_BIN=$(command -v iw || ([ -x /usr/sbin/iw ] && echo /usr/sbin/iw) || true)
    if [ -n "$IW_BIN" ]; then
        "$IW_BIN" dev wlan0 set power_save off 2>/dev/null || true
    fi
    echo "✓ Wi-Fi power save disabled (wifi.powersave = 2)"
fi

# Enable bounded persistent systemd journal so previous-boot logs survive reboots
echo "→ Configuring persistent bounded journald..."
if [ -f "$SCRIPT_DIR/configs/journald-persistent.conf" ]; then
    mkdir -p /etc/systemd/journald.conf.d /var/log/journal
    smart_install 644 "$SCRIPT_DIR/configs/journald-persistent.conf" /etc/systemd/journald.conf.d/shatrox-persistent.conf
    systemctl restart systemd-journald 2>/dev/null || true
    echo "✓ Persistent journald enabled (max 100M)"
fi

echo ""
echo "  Services installed:"
echo "    - ai-chatbot.service (AI orchestration)"
echo "    - shatrox-buttons.service (GPIO button monitoring)"
echo "    - shatrox-display.service (QML robot face)"
echo "    - shatrox-touch-monitor.service (Touch detection)"
echo "    - shatrox-volume-monitor.service (Volume display)"
echo "    - shatrox-motor-control.service (Motor control with obstacle detection)"
echo "    - shatrox-camera.service (Persistent Picamera2 camera hub)"
echo "    - shatrox-api.service (Remote HTTP API for Android companion)"
echo ""
echo "  All services enabled to start on boot"
echo ""

exit 0
