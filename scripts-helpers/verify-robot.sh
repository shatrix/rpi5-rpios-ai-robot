#!/bin/bash
################################################################################
# Shatrox AI Robot On-Device Live Verification Suite
# Run on the Raspberry Pi 5 after deploy or reboot:
#   sudo bash scripts-helpers/verify-robot.sh [--with-motion]
################################################################################

set -uo pipefail

WITH_MOTION=false
for arg in "$@"; do
    case "$arg" in
        --with-motion) WITH_MOTION=true ;;
        -h|--help)
            echo "Usage: sudo bash scripts-helpers/verify-robot.sh [--with-motion]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 2
            ;;
    esac
done

PASS_COUNT=0
FAIL_COUNT=0
WARN_COUNT=0

pass() { PASS_COUNT=$((PASS_COUNT + 1)); echo "[PASS] $1"; }
fail() { FAIL_COUNT=$((FAIL_COUNT + 1)); echo "[FAIL] $1"; }
warn() { WARN_COUNT=$((WARN_COUNT + 1)); echo "[WARN] $1"; }

RUNTIME_DIR="/run/ai-robot"
CONFIG_FILE="/etc/ai-chatbot/config.ini"
MOTOR_SOCK="${RUNTIME_DIR}/shatrox-motor-control.sock"
CHATBOT_SOCK="${RUNTIME_DIR}/ai-chatbot.sock"
TMP_CAM=""

cleanup() {
    if [ -n "$TMP_CAM" ] && [ -f "$TMP_CAM" ]; then
        rm -f "$TMP_CAM"
    fi
    if [ "$WITH_MOTION" = true ] && [ -S "$MOTOR_SOCK" ]; then
        python3 - "$MOTOR_SOCK" << 'PYEOF' 2>/dev/null || true
import socket, sys
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(2)
    s.connect(sys.argv[1])
    s.sendall(b'{"action":"stop"}')
    s.recv(512)
PYEOF
    fi
}
trap cleanup EXIT INT TERM

echo "=== Shatrox RPi 5 Live Verification ==="

# 1. Read backend config
LLM_BACKEND=$(awk -F'=' '/^\[llm\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*backend[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE" 2>/dev/null || true)
LLM_BACKEND=${LLM_BACKEND:-llamacpp}
LLAMACPP_URL=$(awk -F'=' '/^\[llamacpp\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*server_url[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print $2; exit}' "$CONFIG_FILE" 2>/dev/null || true)
LLAMACPP_URL=${LLAMACPP_URL:-http://127.0.0.1:8080}
LLAMACPP_URL=${LLAMACPP_URL%/}
LLAMACPP_MODEL=$(awk -F'=' '/^\[llamacpp\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*model_name[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print $2; exit}' "$CONFIG_FILE" 2>/dev/null || true)
LLAMACPP_MODEL=${LLAMACPP_MODEL:-qwen3.5}
CAMERA_HUB_ENABLED=$(awk -F'=' '/^\[camera\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*hub_enabled[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE" 2>/dev/null || true)
CAMERA_HUB_ENABLED=${CAMERA_HUB_ENABLED:-false}
echo "Configured backend: ${LLM_BACKEND} (llamacpp=${LLAMACPP_URL}, model=${LLAMACPP_MODEL}, camera_hub=${CAMERA_HUB_ENABLED})"

# 2. Systemd services
SERVICES=(
    ai-chatbot
    shatrox-buttons
    shatrox-display
    shatrox-touch-monitor
    shatrox-volume-monitor
    shatrox-motor-control
    startup-sound
    shatrox-api
)
if [ "$LLM_BACKEND" = "llamacpp" ]; then
    SERVICES=(llama-server "${SERVICES[@]}")
else
    SERVICES=(ollama "${SERVICES[@]}")
fi
if [ "$CAMERA_HUB_ENABLED" = "true" ] || [ "$CAMERA_HUB_ENABLED" = "1" ] || [ "$CAMERA_HUB_ENABLED" = "yes" ]; then
    SERVICES+=(shatrox-camera)
fi

for svc in "${SERVICES[@]}"; do
    if systemctl is-active --quiet "$svc"; then
        pass "Service active: $svc"
    else
        fail "Service not active: $svc ($(systemctl is-active "$svc" 2>/dev/null || echo unknown))"
    fi
done

if [ "$LLM_BACKEND" = "llamacpp" ]; then
    if systemctl is-active --quiet ollama; then
        warn "ollama.service is still active while backend=llamacpp (extra RAM usage)"
    else
        pass "ollama.service inactive while backend=llamacpp"
    fi
fi

# 3. Available RAM headroom (>= 1500 MiB)
AVAIL_MB=$(awk '/MemAvailable:/ {printf "%d", $2 / 1024}' /proc/meminfo)
if [ "${AVAIL_MB:-0}" -ge 1500 ]; then
    pass "Available RAM: ${AVAIL_MB} MiB (>= 1500 MiB)"
else
    warn "Available RAM low: ${AVAIL_MB} MiB (< 1500 MiB)"
fi

# 4. Contextual boot error check for robot units
JOURNAL_UNITS=(-u ai-chatbot -u shatrox-buttons -u shatrox-display -u shatrox-touch-monitor -u shatrox-volume-monitor -u shatrox-motor-control -u startup-sound -u shatrox-api)
if [ "$LLM_BACKEND" = "llamacpp" ]; then
    JOURNAL_UNITS+=(-u llama-server)
else
    JOURNAL_UNITS+=(-u ollama)
fi
ERR_LINES=$(journalctl -b -p err "${JOURNAL_UNITS[@]}" --no-pager --output=short 2>/dev/null | grep -v "^-- No entries --$" || true)
if [ -z "$ERR_LINES" ]; then
    pass "Zero err-level journal entries for robot services since boot"
else
    warn "Non-empty robot journal err entries since boot (inspect manually):"
    echo "$ERR_LINES" | head -n 5
fi

# 5. Runtime IPC directory, sockets, and JSON state
if [ -d "$RUNTIME_DIR" ] && [ -S "$CHATBOT_SOCK" ] && [ -S "$MOTOR_SOCK" ]; then
    pass "Runtime IPC dir & sockets present under $RUNTIME_DIR"
else
    fail "Missing runtime dir or sockets under $RUNTIME_DIR"
fi

if python3 - "$RUNTIME_DIR" "$CHATBOT_SOCK" "$MOTOR_SOCK" << 'PYEOF'
import json, os, socket, sys
rdir, csock, msock = sys.argv[1], sys.argv[2], sys.argv[3]
for fname, key in [("state.json", "state"), ("motion.json", "action")]:
    with open(os.path.join(rdir, fname), "r", encoding="utf-8") as f:
        d = json.load(f)
    assert key in d, f"Missing {key} in {fname}"
    if fname == "motion.json":
        assert isinstance(d.get("explore"), bool), "motion.json explore flag must be boolean"
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(3)
    s.connect(csock)
    s.sendall(b"STATUS")
    st = json.loads(s.recv(4096).decode("utf-8"))
    assert "state" in st
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(3)
    s.connect(msock)
    s.sendall(b'{"action":"get_status"}')
    mst = json.loads(s.recv(4096).decode("utf-8"))
    assert mst.get("status") == "ok"
    assert mst.get("distance_left_cm", 0) > 0 and mst.get("distance_right_cm", 0) > 0
print(f"chatbot={st['state']} L={mst['distance_left_cm']:.1f}cm R={mst['distance_right_cm']:.1f}cm")
PYEOF
then
    pass "IPC JSON schemas, chatbot STATUS, and ultrasonic distances valid"
else
    fail "IPC JSON or socket status verification failed"
fi

# 5b. Remote HTTPS API TLS material, token store, and authenticated /info
API_CERT="/etc/ai-chatbot/api-tls/cert.pem"
API_KEY="/etc/ai-chatbot/api-tls/key.pem"
API_SID="/etc/ai-chatbot/api-tls/server_id"
API_TOKEN="/etc/ai-chatbot/api.token"
API_TOKENS="/etc/ai-chatbot/api_tokens.json"
if python3 - "$API_CERT" "$API_KEY" "$API_SID" "$API_TOKEN" "$API_TOKENS" << 'PYEOF'
import os, stat, sys
paths = sys.argv[1:]
for path in paths:
    st = os.stat(path)
    assert stat.S_ISREG(st.st_mode), f"not a regular file: {path}"
    assert st.st_mode & 0o777 == 0o600, f"bad mode {oct(st.st_mode & 0o777)} for {path}"
assert os.path.getsize(sys.argv[1]) > 200
assert os.path.getsize(sys.argv[3]) > 0
assert os.path.getsize(sys.argv[4]) > 0
PYEOF
then
    pass "API TLS files, bootstrap token, and token store present with mode 0600"
else
    fail "API TLS files/token/token store missing or permissions invalid"
fi

API_ENABLED=$(awk -F'=' '/^\[api\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*enabled[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE" 2>/dev/null || true)
API_ENABLED=${API_ENABLED:-true}
VISUAL_EXPLORE_ENABLED=$(awk -F'=' '/^\[visual_explore\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*enabled[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE" 2>/dev/null || true)
VISUAL_EXPLORE_ENABLED=${VISUAL_EXPLORE_ENABLED:-false}
VISUAL_MODEL_PATH=$(awk -F'=' '/^\[visual_explore\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*model_path[[:space:]]*=/{sub(/^[[:space:]]+/, "", $2); sub(/[[:space:]]+$/, "", $2); print $2; exit}' "$CONFIG_FILE" 2>/dev/null || true)
if [ "$VISUAL_EXPLORE_ENABLED" = "true" ] || [ "$VISUAL_EXPLORE_ENABLED" = "1" ] || [ "$VISUAL_EXPLORE_ENABLED" = "yes" ]; then
    if [ -f /usr/local/bin/depth_clearance.py ] && [ -n "$VISUAL_MODEL_PATH" ] && [ -s "$VISUAL_MODEL_PATH" ]; then
        pass "Visual clearance assets present: depth_clearance.py + $(basename "$VISUAL_MODEL_PATH")"
    else
        warn "Visual explore enabled but script/model missing; explore will fall back to ultrasonic/APF"
    fi
else
    pass "Visual clearance worker disabled; explore uses ultrasonic/APF fallback"
fi

ASR_BACKEND=$(awk -F'=' '/^\[asr\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*backend[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE" 2>/dev/null || true)
ASR_BACKEND=${ASR_BACKEND:-vosk}
ASR_MODEL_DIR=$(awk -F'=' '/^\[asr\]/{s=1;next} /^\[/{s=0} s && /^[[:space:]]*model_dir[[:space:]]*=/{sub(/^[[:space:]]+/, "", $2); sub(/[[:space:]]+$/, "", $2); print $2; exit}' "$CONFIG_FILE" 2>/dev/null || true)
ASR_MODEL_DIR=${ASR_MODEL_DIR:-/usr/share/asr-models/parakeet-tdt-ctc-110m-en-int8}
if [ "$ASR_BACKEND" = "parakeet" ]; then
    if [ -f /usr/local/bin/asr_engine.py ] && [ -s "$ASR_MODEL_DIR/model.int8.onnx" ] && [ -s "$ASR_MODEL_DIR/tokens.txt" ] && python3 -c "import sherpa_onnx" 2>/dev/null; then
        pass "Primary ASR (Parakeet CTC 110M) assets & sherpa-onnx ready"
    else
        warn "Primary ASR configured as parakeet but sherpa-onnx/model missing; falling back to VOSK"
    fi
else
    pass "Primary ASR configured as VOSK fallback ($ASR_BACKEND)"
fi

if python3 - "$API_TOKEN" "$API_ENABLED" << 'PYEOF'
import json, ssl, sys, urllib.error, urllib.request
token = open(sys.argv[1], encoding="utf-8").read().strip()
api_enabled = sys.argv[2].strip().lower() not in ("false", "0", "no", "off")
ctx = ssl._create_unverified_context()
with urllib.request.urlopen("https://127.0.0.1:8081/api/v1/health", timeout=3, context=ctx) as resp:
    health = json.loads(resp.read().decode("utf-8"))
assert health.get("status") == "ok" and health.get("service") == "shatrox-api"
assert bool(health.get("enabled")) is api_enabled, f"health enabled={health.get('enabled')} expected {api_enabled}"
request = urllib.request.Request(
    "https://127.0.0.1:8081/api/v1/info",
    headers={"Authorization": f"Bearer {token}"},
)
if api_enabled:
    with urllib.request.urlopen(request, timeout=3, context=ctx) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    assert info.get("api_version") == 1
    assert len(info.get("certificate_fingerprint", "")) == 64
    sc = info.get("certificate_safety_code", "")
    assert len(sc) == 19 and sc.count("-") == 3, f"bad safety code: {sc}"
    assert info.get("capabilities", {}).get("camera_stream") is True
else:
    try:
        urllib.request.urlopen(request, timeout=3, context=ctx)
        raise AssertionError("Expected 503 when [api] enabled=false")
    except urllib.error.HTTPError as exc:
        assert exc.code == 503, f"Expected 503, got {exc.code}"
        body = json.loads(exc.read().decode("utf-8"))
        assert body.get("error") == "api_disabled"
PYEOF
then
    if [ "$API_ENABLED" = "false" ] || [ "$API_ENABLED" = "0" ]; then
        pass "Remote API HTTPS health (enabled=false) and 503 rollback guard valid"
    else
        pass "Remote API HTTPS health, 64-bit safety code, and authenticated /info valid"
    fi
else
    fail "Remote API HTTPS health or authenticated /info failed"
fi

# 6. Hardware buses: I2C 0x40 and GPIO consumers
if command -v i2cdetect >/dev/null 2>&1 && i2cdetect -y 1 2>/dev/null | awk '$1 == "40:" { found = ($2 == "40" || $2 == "UU") } END { exit !found }'; then
    pass "I2C bus 1: PCA9685 detected at 0x40"
else
    fail "I2C bus 1: PCA9685 not detected at 0x40"
fi

if command -v gpioinfo >/dev/null 2>&1; then
    GPIO_OUT=$(gpioinfo -c gpiochip4 2>/dev/null || gpioinfo gpiochip4 2>/dev/null || true)
    if grep -q "shatrox-buttons" <<< "$GPIO_OUT" && grep -q "motor-sensor" <<< "$GPIO_OUT"; then
        pass "gpiochip4 consumers active: shatrox-buttons & motor-sensor"
    else
        warn "Expected gpiochip4 consumers (shatrox-buttons, motor-sensor) not all found"
    fi
fi

# 6b. USB audio device + playback/capture mixer presence check
AUDIO_PB_LINE=$(aplay -l 2>/dev/null | grep -iE "USB Audio|USB-Audio|Calisto|Plantronics|Poly|P3200|Jabra|Speakerphone" | head -n 1 || true)
AUDIO_CAP_LINE=$(arecord -l 2>/dev/null | grep -iE "USB Audio|USB-Audio|Calisto|Plantronics|Poly|P3200|Jabra|Speakerphone" | head -n 1 || true)
if [ -n "$AUDIO_PB_LINE" ] && [ -n "$AUDIO_CAP_LINE" ]; then
    AUDIO_CARD=$(sed -n 's/card \([0-9]\+\):.*/\1/p' <<< "$AUDIO_PB_LINE")
    AUDIO_CARD=${AUDIO_CARD:-0}
    AUDIO_CTRL=""
    AUDIO_VOL=""
    for ctrl in Speaker PCM Master; do
        OUT=$(amixer -c "$AUDIO_CARD" sget "$ctrl" 2>/dev/null || true)
        if grep -q '\[[0-9]\+%\]' <<< "$OUT"; then
            AUDIO_CTRL="$ctrl"
            AUDIO_VOL=$(grep -o '\[[0-9]\+%\]' <<< "$OUT" | head -n 1 | tr -d '[]%')
            break
        fi
    done
    CAP_STATE="unverified"
    for cap_ctrl in Headset Mic; do
        CAP_OUT=$(amixer -c "$AUDIO_CARD" sget "$cap_ctrl" 2>/dev/null || true)
        if [ -n "$CAP_OUT" ]; then
            if grep -q '\[on\]' <<< "$CAP_OUT"; then
                CAP_STATE="${cap_ctrl}=on"
            elif grep -q '\[off\]' <<< "$CAP_OUT"; then
                CAP_STATE="${cap_ctrl}=off"
            fi
            break
        fi
    done
    if [ -n "$AUDIO_CTRL" ] && [[ "$CAP_STATE" != *"=off" ]]; then
        pass "USB audio devices & mixers ready on card ${AUDIO_CARD} (playback=${AUDIO_CTRL} ${AUDIO_VOL}%, capture=${CAP_STATE})"
    elif [[ "$CAP_STATE" == *"=off" ]]; then
        warn "USB audio capture is muted on card ${AUDIO_CARD} (${CAP_STATE})"
    else
        warn "USB audio detected on card ${AUDIO_CARD} but no playback mixer control (Speaker/PCM/Master) found"
    fi
else
    fail "USB audio playback or capture device missing (aplay/arecord)"
fi

# 7. Camera capture check (prefers persistent camera hub when enabled; falls back to rpicam-still)
CAM_CMD=$(command -v rpicam-still || command -v libcamera-still || true)
CAM_OK=false
if [ -n "$CAM_CMD" ] || [ "$CAMERA_HUB_ENABLED" = "true" ]; then
    TMP_CAM=$(mktemp /tmp/verify-robot-cam-XXXXXX.jpg)
    CAM_SOURCE=""
    if CAM_SOURCE=$(python3 - "$CAM_CMD" "$TMP_CAM" "$RUNTIME_DIR" "$CAMERA_HUB_ENABLED" << 'PYEOF'
import contextlib, os, subprocess, sys
cam_cmd, tmp_cam, runtime_dir, hub_flag = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].lower()
for candidate in ("/usr/local/bin", os.path.join(os.path.dirname(os.path.abspath(".")), "python"), os.path.abspath("python")):
    if os.path.isdir(candidate) and candidate not in sys.path:
        sys.path.insert(0, candidate)
import robot_ipc
robot_ipc.RUNTIME_DIR = runtime_dir
used = ""
if hub_flag in ("true", "1", "yes"):
    try:
        import camera_hub
        ok, meta = camera_hub.hub_capture_to_file(tmp_cam, width=336, height=252, quality=85, timeout=8.0)
        if ok:
            used = f"camera_hub warm={meta.get('warm')} age_ms={meta.get('age_ms')}"
    except ImportError:
        pass
if not used:
    assert cam_cmd, "Camera hub unavailable and no rpicam-still binary found"
    try:
        import camera_lease
        slot_ctx = camera_lease.camera_capture_slot(
            timeout=8.0,
            wait_for_stream=6.0,
        )
    except ImportError:
        slot_ctx = contextlib.nullcontext(True)
    with slot_ctx as acquired:
        assert acquired, "Failed to acquire camera capture slot"
        proc = subprocess.run(
            [cam_cmd, "-o", tmp_cam, "-t", "350", "--width", "336", "--height", "252", "--rotation", "180", "--nopreview"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=12,
        )
        if proc.returncode != 0:
            sys.exit(proc.returncode)
    used = cam_cmd
data = open(tmp_cam, "rb").read()
assert len(data) > 2000 and data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")
print(used)
PYEOF
    ); then
        CAM_OK=true
        pass "Camera capture valid 336x252 JPEG (${CAM_SOURCE})"
    else
        rm -f "$TMP_CAM"
        TMP_CAM=""
        fail "Camera capture command failed or invalid JPEG (${CAM_CMD:-camera_hub})"
    fi
else
    warn "No rpicam-still or libcamera-still binary found"
fi

# 8. Live LLM / Tool-JSON (read-only, no volume side effect) / Vision SLA check
if [ "$LLM_BACKEND" = "llamacpp" ]; then
    if python3 - "$LLAMACPP_URL" "$TMP_CAM" "$LLAMACPP_MODEL" << 'PYEOF'
import base64, json, os, sys, time
import requests

url, cam_path, model = sys.argv[1], sys.argv[2], sys.argv[3]
r = requests.get(f"{url}/health", timeout=5)
assert r.status_code == 200, f"/health HTTP {r.status_code}"
health = r.json()
assert health.get("status") == "ok", f"Unexpected health: {health}"

# Text SLA (< 6s)
t0 = time.time()
r = requests.post(
    f"{url}/v1/chat/completions",
    json={"model": model, "messages": [{"role": "user", "content": "Reply with one word: hello"}], "max_tokens": 12, "temperature": 0.1},
    timeout=15,
)
r.raise_for_status()
dt_text = time.time() - t0
txt = r.json()["choices"][0]["message"]["content"].strip()
assert txt and dt_text < 6.0, f"Text failed: dt={dt_text:.2f}s txt={txt!r}"

# Side-effect-free tool-call JSON check (< 9s, does NOT mutate speaker volume)
t0 = time.time()
r = requests.post(
    f"{url}/v1/chat/completions",
    json={
        "model": model,
        "messages": [
            {"role": "system", "content": "Use the available tool for the command."},
            {"role": "user", "content": "set volume too fifty"},
        ],
        "tools": [{
            "type": "function",
            "function": {
                "name": "set_volume",
                "description": "Set speaker volume percentage",
                "parameters": {"type": "object", "properties": {"percent": {"type": "integer"}}, "required": ["percent"]},
            },
        }],
        "max_tokens": 60,
        "temperature": 0.2,
    },
    timeout=20,
)
r.raise_for_status()
dt_tool = time.time() - t0
tcs = r.json()["choices"][0]["message"].get("tool_calls") or []
assert tcs and tcs[0]["function"]["name"] == "set_volume", f"Unexpected tool_calls: {tcs}"
args = tcs[0]["function"]["arguments"]
if isinstance(args, str):
    args = json.loads(args)
assert int(args.get("percent", -1)) == 50 and dt_tool < 9.0, f"Tool args/SLA failed: {args} dt={dt_tool:.2f}s"

# Live Vision SLA (< 12s) - only when a valid non-empty JPEG was captured above
dt_vis = 0.0
if cam_path and os.path.isfile(cam_path) and os.path.getsize(cam_path) > 2000:
    b64 = base64.b64encode(open(cam_path, "rb").read()).decode("ascii")
    t0 = time.time()
    r = requests.post(
        f"{url}/v1/chat/completions",
        json={
            "model": model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": "Describe what you see in 1 short sentence."},
                ],
            }],
            "max_tokens": 40,
            "temperature": 0.3,
        },
        timeout=25,
    )
    r.raise_for_status()
    dt_vis = time.time() - t0
    vtxt = r.json()["choices"][0]["message"]["content"].strip()
    assert vtxt and dt_vis < 12.0, f"Vision failed: dt={dt_vis:.2f}s vtxt={vtxt!r}"

print(f"text={dt_text:.2f}s tool={dt_tool:.2f}s vision={dt_vis:.2f}s")
PYEOF
    then
        pass "Live llama-server health, text, tool-call JSON, and vision SLA passed"
    else
        fail "Live llama-server inference check failed"
    fi
else
    warn "Skipping llama-server HTTP SLA checks (backend=${LLM_BACKEND})"
fi

# 9. Optional motion pulse check (--with-motion, guarded by trap)
if [ "$WITH_MOTION" = true ]; then
    if python3 - "$MOTOR_SOCK" "$RUNTIME_DIR/motion.json" << 'PYEOF'
import json, socket, sys, threading, time
sock_path, motion_path = sys.argv[1], sys.argv[2]
def send(cmd):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(5)
        s.connect(sock_path)
        s.sendall(json.dumps(cmd).encode())
        return json.loads(s.recv(1024).decode())
seen = []
stop_poll = threading.Event()
def poll_motion():
    while not stop_poll.is_set():
        try:
            with open(motion_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            item = (d.get("action"), d.get("obstacle"))
            if not seen or seen[-1] != item:
                seen.append(item)
        except Exception:
            pass
        time.sleep(0.01)
t = threading.Thread(target=poll_motion, daemon=True)
t.start()
try:
    r_fwd = send({"action": "move_forward", "speed": 60, "duration": 0.25})
    assert r_fwd.get("status") in ("ok", "blocked"), f"Unexpected forward response: {r_fwd}"
    if r_fwd.get("status") == "ok":
        # Async motor path returns immediately; let the 10 ms poll observe the motion state before stopping.
        deadline = time.time() + 0.2
        while time.time() < deadline and not any(a in ("moving_forward", "exploring") for a, _ in seen):
            time.sleep(0.005)
    r_stop = send({"action": "stop"})
    assert r_stop.get("status") == "ok"
finally:
    stop_poll.set()
    t.join(timeout=1.0)
with open(motion_path, "r", encoding="utf-8") as f:
    final_motion = json.load(f)
assert final_motion.get("version") == 1, f"Unexpected motion schema: {final_motion}"
assert final_motion.get("action") == "stopped", f"Final motion not stopped: {final_motion}"
if r_fwd.get("status") == "ok":
    assert any(a in ("moving_forward", "exploring") for a, _ in seen), f"No motion update observed: {seen}"
print(f"motion={r_fwd.get('status')} transitions={len(seen)} final={final_motion.get('action')}")
PYEOF
    then
        pass "Optional motion pulse + motion.json update + stop passed"
    else
        fail "Optional motion pulse failed"
    fi
fi

echo ""
echo "=== Summary: PASS=${PASS_COUNT} WARN=${WARN_COUNT} FAIL=${FAIL_COUNT} ==="
[ "$FAIL_COUNT" -eq 0 ]
