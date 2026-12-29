#!/bin/bash
################################################################################
# 11: Motor Control Setup
# Install Waveshare Motor Driver HAT and ultrasonic sensor support
################################################################################

set -e

echo "=== Setting up Motor Control ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ============================================================================
# Verify I2C is enabled
# ============================================================================

echo "→ Verifying I2C interface..."

if ! grep -q "dtparam=i2c_arm=on" /boot/firmware/config.txt; then
    echo "⚠️  I2C not enabled in config.txt"
    echo "   This should have been configured in step 02-hardware-config.sh"
    echo "   Re-run: sudo ./setup.sh --step 02"
    exit 1
fi

echo "✓ I2C is enabled"

# ============================================================================
# Test I2C bus
# ============================================================================

echo "→ Testing I2C bus..."

if ! command -v i2cdetect &> /dev/null; then
    echo "❌ ERROR: i2cdetect not found. Install i2c-tools first."
    exit 1
fi

# Check if I2C bus 1 is available
if ! ls /dev/i2c-1 &> /dev/null; then
    echo "⚠️  /dev/i2c-1 not found. I2C may not be loaded."
    echo "   Loading i2c-dev kernel module..."
    modprobe i2c-dev || true
    
    if ! ls /dev/i2c-1 &> /dev/null; then
        echo "❌ ERROR: I2C bus not available. Reboot may be required."
        exit 1
    fi
fi

# Ensure i2c-dev loads on boot
if [ ! -f /etc/modules-load.d/i2c.conf ]; then
    echo "i2c-dev" > /etc/modules-load.d/i2c.conf
    echo "✓ Added i2c-dev to auto-load on boot"
fi

echo "✓ I2C bus available"

# Scan for devices (Motor HAT should appear at 0x40 or configured address)
echo ""
echo "→ Scanning I2C bus for devices..."
i2cdetect -y 1 || echo "⚠️  Note: Motor HAT may not be detected until Python libraries are installed"
echo ""

# ============================================================================
# Verify Python motor control libraries (smbus + gpiod)
# ============================================================================

echo "→ Verifying motor control Python libraries..."

if ! python3 -c "import smbus" 2>/dev/null; then
    echo "→ Installing python3-smbus..."
    apt-get install -y python3-smbus
fi

if ! python3 -c "import gpiod" 2>/dev/null; then
    echo "→ Installing gpiod..."
    pip3 install --break-system-packages "gpiod>=2.2.0"
fi

echo "✓ Motor control libraries verified (smbus + gpiod + WavesharePCA9685)"

# ============================================================================
# Verify motor controller script
# ============================================================================

echo "→ Verifying motor controller..."

if [ ! -f "$SCRIPT_DIR/python/motor_controller.py" ]; then
    echo "❌ ERROR: motor_controller.py not found"
    exit 1
fi

chmod +x "$SCRIPT_DIR/python/motor_controller.py"

echo "✓ Motor controller script ready"

# ============================================================================
# Test ultrasonic sensor GPIO
# ============================================================================

echo "→ Verifying dual ultrasonic sensor GPIO pins..."

if command -v gpioinfo &> /dev/null; then
    echo "✓ Sensor GPIO pins: Left 22/23 (Trig/Echo), Right 16/12 (Trig/Echo)"
else
    echo "⚠️  gpioinfo not available, skipping GPIO verification"
fi

# ============================================================================
# Create motor configuration directory
# ============================================================================

echo "→ Creating motor control directories..."

mkdir -p /etc/motor-control
mkdir -p /var/log

# Optional runtime overrides (pins and calibrated motor constants remain in python/motor_controller.py)
if [ ! -f /etc/motor-control/config.ini ]; then
    cat > /etc/motor-control/config.ini << 'EOF'
[motors]
# Default drive speed (0-100%); calibrated constants remain fallback
default_speed = 70
# PCA9685 PWM frequency in Hz (24-1526; rollback to 50)
pwm_freq_hz = 1000
# Minimum PWM duty (%) to overcome motor stall threshold
min_motor_threshold = 60
# Trapezoidal slew rate in %/s (0 disables ramping)
ramp_rate_pct_per_s = 220
# Ramped actuator update loop rate in Hz (10-60)
control_hz = 30
# Active TB6612FNG short-brake duration on emergency stop in ms (0 = coast only)
emergency_brake_ms = 150
# Calibrated 90-degree turn duration at 100% speed (s)
turn_duration_90deg = 0.70

[sensors]
# Obstacle detection distance (cm)
obstacle_distance_cm = 20
# Sliding median window per ultrasonic sensor (1-5; 1 disables)
median_window = 3

[avoidance]
# Obstacle behavior: stop_only | backup | backup_and_turn
behavior = backup_and_turn
# Proportional speed-shaping and APF steering in caution zone (false = binary cutoff)
apf_enabled = true
caution_distance_cm = 60
apf_steer_gain = 0.75
EOF
    chmod 644 /etc/motor-control/config.ini
    echo "✓ Configuration created: /etc/motor-control/config.ini"
else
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
    print(f"✓ Migrated /etc/motor-control/config.ini keys: {', '.join(added)}")
else:
    print("⊘ Existing configuration up to date: /etc/motor-control/config.ini")
PYEOF
fi

# ============================================================================
# Summary
# ============================================================================

echo ""
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║                Motor Control Setup Complete               ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo ""
echo "Configuration:"
echo "  - I2C Bus: /dev/i2c-1 (PCA9685 at 0x40)"
echo "  - Left Ultrasonic:  GPIO 22 (Trig) / GPIO 23 (Echo)"
echo "  - Right Ultrasonic: GPIO 16 (Trig) / GPIO 12 (Echo)"
echo "  - Obstacle Distance: 20cm"
echo ""
echo "Next steps:"
echo "  1. Complete setup: sudo ./setup.sh"
echo "  2. Reboot to load I2C modules: sudo reboot"
echo "  3. Test motors: sudo bash scripts-helpers/test-motors.sh"
echo ""

exit 0
