#!/bin/bash
################################################################################
# 09: Download Local AI Models
# Downloads Qwen3.5-0.8B-UD-Q4_K_XL + mmproj-F16 GGUFs (for llama.cpp) or
# pulls qwen3.5:0.8b-q8_0 (for Ollama), based on [llm] backend in config.ini.
################################################################################

set -e

CONFIG_FILE="/etc/ai-chatbot/config.ini"
LLM_BACKEND=$(awk -F'=' '/^[[:space:]]*backend[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE" 2>/dev/null || true)
LLM_BACKEND=${LLM_BACKEND:-llamacpp}

echo "=== Downloading Local AI Models (backend=${LLM_BACKEND}) ==="

verify_sha256() {
    local file="$1"
    local expected="$2"
    local actual
    actual=$(sha256sum "$file" | awk '{print $1}')
    if [ "$actual" != "$expected" ]; then
        echo "ERROR: SHA-256 mismatch for $file"
        echo "  expected: $expected"
        echo "  actual:   $actual"
        return 1
    fi
    return 0
}

download_fast_vision_model() {
    local YOLO_DIR="/usr/share/yolo-models"
    local YOLO_FILE="yolo11n_320.onnx"
    local YOLO_URL="https://huggingface.co/giangndm/yolo11-onnx/resolve/main/${YOLO_FILE}"
    local YOLO_SHA256="ed25687f7f3176a041bcdd0173501629afcaaddf37711f2294ced377f249fd65"
    local DEST="${YOLO_DIR}/${YOLO_FILE}"

    mkdir -p "$YOLO_DIR"
    if [ -s "$DEST" ] && verify_sha256 "$DEST" "$YOLO_SHA256"; then
        echo "Already downloaded & verified: $DEST"
    else
        echo "-> Downloading ${YOLO_FILE} (~10.1MB) for Phase A3 fast vision..."
        curl -fL --retry 3 -C - --progress-bar -o "${DEST}.part" "$YOLO_URL"
        verify_sha256 "${DEST}.part" "$YOLO_SHA256"
        mv "${DEST}.part" "$DEST"
    fi
    chmod 644 "$DEST"
    echo "Fast vision model ready: $DEST"
}

download_depth_clearance_model() {
    local DEPTH_DIR="/usr/share/yolo-models"
    local DEPTH_FILE="depth_anything_v2_small_uint8.onnx"
    local DEPTH_URL="https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model_uint8.onnx"
    local DEPTH_SHA256="fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d"
    local DEST="${DEPTH_DIR}/${DEPTH_FILE}"

    mkdir -p "$DEPTH_DIR"
    if [ -s "$DEST" ] && verify_sha256 "$DEST" "$DEPTH_SHA256"; then
        echo "Already downloaded & verified: $DEST"
    else
        echo "-> Downloading ${DEPTH_FILE} (~26MB) for Phase A3b visual clearance..."
        if ! curl -fL --retry 3 -C - --progress-bar -o "${DEST}.part" "$DEPTH_URL"; then
            rm -f "${DEST}.part"
            return 1
        fi
        if ! verify_sha256 "${DEST}.part" "$DEPTH_SHA256"; then
            rm -f "${DEST}.part"
            return 1
        fi
        mv "${DEST}.part" "$DEST"
    fi
    chmod 644 "$DEST"
    echo "Depth clearance model ready: $DEST"
}

download_optional_vision_models() {
    download_fast_vision_model
    if ! download_depth_clearance_model; then
        echo "WARNING: depth clearance model download failed; visual explore will fall back to ultrasonic/APF"
    fi
}

if [ "$LLM_BACKEND" = "llamacpp" ]; then
    MODEL_DIR="/usr/share/llama-models"
    HF_BASE="https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/main"
    MODEL_FILE="Qwen3.5-0.8B-UD-Q4_K_XL.gguf"
    MMPROJ_FILE="mmproj-F16.gguf"
    MODEL_SHA256="3177ebd67afe4438374da19e690bc1b98756f7e0fea9240e1be404336156a7b5"
    MMPROJ_SHA256="56e4c6cfe73b0c82e3e82bc518d7591997e61d81f723fc41a586f4fa69ea2453"

    mkdir -p "$MODEL_DIR"

    for f in "$MODEL_FILE" "$MMPROJ_FILE"; do
        DEST="$MODEL_DIR/$f"
        EXPECTED_SHA=$( [ "$f" = "$MODEL_FILE" ] && echo "$MODEL_SHA256" || echo "$MMPROJ_SHA256" )
        if [ -s "$DEST" ] && verify_sha256 "$DEST" "$EXPECTED_SHA"; then
            echo "Already downloaded & verified: $DEST"
        else
            echo "-> Downloading $f (~$( [ "$f" = "$MODEL_FILE" ] && echo "533MB" || echo "196MB" ))..."
            curl -fL --retry 3 -C - --progress-bar -o "${DEST}.part" "${HF_BASE}/${f}"
            verify_sha256 "${DEST}.part" "$EXPECTED_SHA"
            mv "${DEST}.part" "$DEST"
        fi
    done

    ln -sf "$MODEL_DIR/$MODEL_FILE" "$MODEL_DIR/model.gguf"
    ln -sf "$MODEL_DIR/$MMPROJ_FILE" "$MODEL_DIR/mmproj.gguf"
    chmod 644 "$MODEL_DIR/$MODEL_FILE" "$MODEL_DIR/$MMPROJ_FILE"

    echo ""
    echo "llama.cpp models ready:"
    ls -lh "$MODEL_DIR/model.gguf" "$MODEL_DIR/mmproj.gguf" "$MODEL_DIR/$MODEL_FILE" "$MODEL_DIR/$MMPROJ_FILE"
    download_optional_vision_models
    exit 0
fi

# Ollama backend path
echo "-> Waiting for Ollama service..."
MAX_WAIT=60
WAITED=0
while [ $WAITED -lt $MAX_WAIT ]; do
    if ollama list > /dev/null 2>&1; then
        break
    fi
    sleep 2
    WAITED=$((WAITED + 2))
done

if [ $WAITED -ge $MAX_WAIT ]; then
    echo "ERROR: Ollama service not ready!"
    systemctl status ollama
    exit 1
fi

DEFAULT_MODEL="qwen3.5:0.8b-q8_0"
echo "-> Pulling ${DEFAULT_MODEL} unified text/vision model (~1GB)..."
if ollama list | grep -q "^${DEFAULT_MODEL}"; then
    echo "${DEFAULT_MODEL} already downloaded, skipping..."
else
    ollama pull "$DEFAULT_MODEL"
fi

ollama list
download_optional_vision_models
exit 0
