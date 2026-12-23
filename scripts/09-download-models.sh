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

if [ "$LLM_BACKEND" = "llamacpp" ]; then
    MODEL_DIR="/usr/share/llama-models"
    HF_BASE="https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/main"
    MODEL_FILE="Qwen3.5-0.8B-UD-Q4_K_XL.gguf"
    MMPROJ_FILE="mmproj-F16.gguf"

    mkdir -p "$MODEL_DIR"

    for f in "$MODEL_FILE" "$MMPROJ_FILE"; do
        DEST="$MODEL_DIR/$f"
        if [ -s "$DEST" ]; then
            echo "Already downloaded: $DEST"
        else
            echo "-> Downloading $f (~$( [ "$f" = "$MODEL_FILE" ] && echo "533MB" || echo "196MB" ))..."
            curl -fL --retry 3 -C - --progress-bar -o "${DEST}.part" "${HF_BASE}/${f}"
            mv "${DEST}.part" "$DEST"
        fi
    done

    ln -sf "$MODEL_DIR/$MODEL_FILE" "$MODEL_DIR/model.gguf"
    ln -sf "$MODEL_DIR/$MMPROJ_FILE" "$MODEL_DIR/mmproj.gguf"
    chmod 644 "$MODEL_DIR/$MODEL_FILE" "$MODEL_DIR/$MMPROJ_FILE"

    echo ""
    echo "llama.cpp models ready:"
    ls -lh "$MODEL_DIR/model.gguf" "$MODEL_DIR/mmproj.gguf" "$MODEL_DIR/$MODEL_FILE" "$MODEL_DIR/$MMPROJ_FILE"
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
exit 0
