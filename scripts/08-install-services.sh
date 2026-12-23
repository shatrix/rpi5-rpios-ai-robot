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
    local src_sum=$(md5sum "$source" | awk '{print $1}')
    local dst_sum=$(md5sum "$dest" | awk '{print $1}')
    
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
pip3 install --break-system-packages requests "ollama>=0.6.0"
if ! python3 -c "import gpiod" 2>/dev/null; then
    pip3 install --break-system-packages "gpiod>=2.2.0"
fi

# Install Python scripts
echo "→ Installing Python service scripts..."
smart_install 0755 "$SCRIPT_DIR/python/ai-chatbot.py" /usr/local/bin/ai-chatbot.py
smart_install 0644 "$SCRIPT_DIR/python/system_tools.py" /usr/local/bin/system_tools.py
smart_install 0644 "$SCRIPT_DIR/python/filler_audio.py" /usr/local/bin/filler_audio.py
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

echo "✓ Helper scripts installed"

# Install QML display app
echo "→ Installing QML robot face display..."
mkdir -p /usr/share/shatrox
smart_install 0644 "$SCRIPT_DIR/qml/shatrox-display.qml" /usr/share/shatrox/shatrox-display.qml
smart_install 0755 "$SCRIPT_DIR/qml/shatrox-display-start" /usr/local/bin/shatrox-display-start
smart_install 0755 "$SCRIPT_DIR/qml/shatrox-touch-monitor" /usr/local/bin/shatrox-touch-monitor
smart_install 0755 "$SCRIPT_DIR/qml/shatrox-volume-monitor" /usr/local/bin/shatrox-volume-monitor

echo "✓ QML app installed"

# Install configuration
echo "→ Installing AI chatbot configuration..."
mkdir -p /etc/ai-chatbot
# Only install default config if it doesn't exist
if [ ! -f /etc/ai-chatbot/config.ini ]; then
    smart_install 0644 "$SCRIPT_DIR/config/ai-chatbot.ini" /etc/ai-chatbot/config.ini
    echo "  ✓ Default configuration installed"
else
    echo "  ⊘ Configuration already exists, skipping..."
fi

echo "✓ Configuration checked"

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

# Install Ollama systemd drop-in (used when backend = ollama)
if [ -f "${SCRIPT_DIR}/services/ollama-override.conf" ]; then
    mkdir -p /etc/systemd/system/ollama.service.d
    smart_install 644 "${SCRIPT_DIR}/services/ollama-override.conf" /etc/systemd/system/ollama.service.d/override.conf
fi

# Reload systemd and enable services for the configured backend
echo "→ Enabling services..."
systemctl daemon-reload
LLM_BACKEND=$(awk -F'=' '/^[[:space:]]*backend[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' /etc/ai-chatbot/config.ini 2>/dev/null || true)
LLM_BACKEND=${LLM_BACKEND:-llamacpp}
if [ "$LLM_BACKEND" = "llamacpp" ]; then
    systemctl enable llama-server.service
else
    systemctl disable llama-server.service 2>/dev/null || true
    systemctl enable ollama.service 2>/dev/null || true
fi
systemctl enable ai-chatbot.service
systemctl enable shatrox-buttons.service
systemctl enable shatrox-display.service
systemctl enable shatrox-touch-monitor.service
systemctl enable shatrox-volume-monitor.service
systemctl enable startup-sound.service
systemctl enable shatrox-motor-control.service

echo "✓ Services enabled"

# Create log file and required directories
echo "→ Creating runtime directories..."
mkdir -p /tmp/ai-recordings
mkdir -p /tmp/ai-camera
mkdir -p /var/cache/ai-chatbot/fillers
chmod 777 /tmp/ai-recordings /tmp/ai-camera
chmod 755 /var/cache/ai-chatbot/fillers

touch /tmp/shatrox-display.log
chmod 666 /tmp/shatrox-display.log

touch /var/log/robot-ai.log /var/log/shatrox-motor.log
chmod 666 /var/log/robot-ai.log /var/log/shatrox-motor.log

echo "✓ Runtime directories created"

# Install logrotate configuration
echo "→ Installing logrotate configuration..."
if [ -f "$SCRIPT_DIR/configs/logrotate-ai-robot" ]; then
    smart_install 644 "$SCRIPT_DIR/configs/logrotate-ai-robot" /etc/logrotate.d/ai-robot
    echo "✓ Log rotation configured (weekly, keep 4 weeks)"
else
    echo "  ⚠ Warning: logrotate config not found, skipping..."
fi

echo ""
echo "  Services installed:"
echo "    - ai-chatbot.service (AI orchestration)"
echo "    - shatrox-buttons.service (GPIO button monitoring)"
echo "    - shatrox-display.service (QML robot face)"
echo "    - shatrox-touch-monitor.service (Touch detection)"
echo "    - shatrox-volume-monitor.service (Volume display)"
echo "    - shatrox-motor-control.service (Motor control with obstacle detection)"
echo ""
echo "  All services enabled to start on boot"
echo ""

exit 0
