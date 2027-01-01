#!/bin/bash
################################################################################
# 07: Camera Setup
# Verify libcamera and test camera
################################################################################

set -e

RUNTIME_DIR="/run/ai-robot"
CAMERA_DIR="$RUNTIME_DIR/camera"

echo "=== Configuring Camera ==="

# Ensure runtime camera directory exists with safe permissions
mkdir -p "$CAMERA_DIR"
chmod 755 "$RUNTIME_DIR" "$CAMERA_DIR"

# Check for rpicam-still (new command in Debian Trixie/Bookworm)
# Falls back to libcamera-still for older versions
if command -v rpicam-still &> /dev/null; then
    CAMERA_CMD="rpicam-still"
    echo "✓ rpicam-still found (Raspberry Pi OS Trixie/Bookworm)"
elif command -v libcamera-still &> /dev/null; then
    CAMERA_CMD="libcamera-still"
    echo "✓ libcamera-still found (older Raspberry Pi OS)"
else
    echo "⚠️  WARNING: Neither rpicam-still nor libcamera-still found!"
    echo "   Camera functionality will not work."
    echo "   Install with: sudo apt install rpicam-apps"
    echo ""
    echo "   Continuing setup without camera support..."
    
    echo "✓ Camera setup completed (camera optional)"
    exit 0
fi

# Test camera (optional, may fail if camera not connected)
echo "→ Testing camera..."
CAM_TEST=$(mktemp "${TMPDIR:-/tmp}/camera-test-XXXXXX.jpg")
if "$CAMERA_CMD" -o "$CAM_TEST" --nopreview -t 1000 > /dev/null 2>&1; then
    echo "✓ Camera test successful"
else
    echo "⚠️  WARNING: Camera test failed!"
    echo "   This is expected if the camera is not yet connected."
    echo "   Make sure to connect the Camera Module 3 before use."
    echo "   Camera functionality will work after connecting and rebooting."
fi
rm -f "$CAM_TEST"

echo "✓ Camera directory ready: $CAMERA_DIR"

# Install python3-picamera2 for the persistent camera hub (Phase A2)
if ! python3 -c "import picamera2" 2>/dev/null; then
    echo "→ Installing python3-picamera2 (no-install-recommends)..."
    apt-get install -y --no-install-recommends python3-picamera2 || echo "⚠️  WARNING: python3-picamera2 install failed; camera will fall back to rpicam-still"
else
    echo "✓ python3-picamera2 installed"
fi

echo ""
echo "  Camera configuration complete"
echo "  Test manually: rpicam-still -o test.jpg --rotation 0 --nopreview  # Head V2.3 default; use 180 only for legacy Head V1"
echo ""

exit 0
