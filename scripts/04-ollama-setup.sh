#!/bin/bash
################################################################################
# 04: LLM Backend Setup (native llama.cpp default, or optional Ollama)
# Builds native Cortex-A76 llama-server with KleidiAI + LTO, or installs Ollama
################################################################################

set -e

RECONFIGURE=false
if [ "$1" = "--reconfigure" ]; then
    RECONFIGURE=true
fi

echo "=== LLM Backend Configuration ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_CONFIG="$SCRIPT_DIR/config/ai-chatbot.ini"
CONFIG_FILE="/etc/ai-chatbot/config.ini"
CONFIG_DIR="/etc/ai-chatbot"

mkdir -p "$CONFIG_DIR"

if [ -f "$CONFIG_FILE" ] && [ "$RECONFIGURE" = false ]; then
    echo "Configuration file already exists: $CONFIG_FILE"
    BACKEND=$(awk -F'=' '/^[[:space:]]*backend[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print tolower($2); exit}' "$CONFIG_FILE")
    BACKEND=${BACKEND:-llamacpp}
    echo "  Detected backend: $BACKEND"
    echo "  (Use 'sudo ./setup.sh --reconfigure --step 04' to change backend)"
else
    echo ""
    echo "Choose local LLM/VLM backend:"
    echo "  1) Native llama.cpp (llama-server, Cortex-A76 + KleidiAI) [Recommended, fastest on RPi 5]"
    echo "  2) Local Ollama (qwen3.5:0.8b-q8_0)"
    echo "  3) Optional Network Ollama GPU server (with local llama.cpp fallback)"
    echo ""
    read -p "Enter choice [1/2/3] (default: 1): " CHOICE
    CHOICE=${CHOICE:-1}

    BACKEND="llamacpp"
    OLLAMA_HOST="local"
    NETWORK_MODEL="qwen3.5:0.8b-q8_0"
    NETWORK_TEXT_MODEL="qwen3.5:0.8b-q8_0"

    if [ "$CHOICE" = "2" ]; then
        BACKEND="ollama"
    elif [ "$CHOICE" = "3" ]; then
        BACKEND="llamacpp"
        read -p "Enter network Ollama server IP address: " OLLAMA_IP
        read -p "Enter network Ollama server port (default: 11434): " OLLAMA_PORT
        OLLAMA_PORT=${OLLAMA_PORT:-11434}
        read -p "Enter vision model name on network server (default: qwen3.5:0.8b-q8_0): " NETWORK_MODEL_INPUT
        NETWORK_MODEL=${NETWORK_MODEL_INPUT:-qwen3.5:0.8b-q8_0}
        read -p "Enter text model name on network server (default: qwen3.5:0.8b-q8_0): " NETWORK_TEXT_MODEL_INPUT
        NETWORK_TEXT_MODEL=${NETWORK_TEXT_MODEL_INPUT:-qwen3.5:0.8b-q8_0}
        OLLAMA_HOST="${OLLAMA_IP}:${OLLAMA_PORT}"
    fi

    echo "-> Updating configuration file: $CONFIG_FILE"
    if [ ! -f "$CONFIG_FILE" ]; then
        cp "$DEFAULT_CONFIG" "$CONFIG_FILE"
    fi
    python3 - "$DEFAULT_CONFIG" "$CONFIG_FILE" "$BACKEND" "$OLLAMA_HOST" "$NETWORK_MODEL" "$NETWORK_TEXT_MODEL" << 'PYEOF'
import configparser, sys
default_path, target_path, backend, ollama_host, net_vision, net_text = sys.argv[1:7]
default_cfg = configparser.ConfigParser()
default_cfg.read(default_path)
cfg = configparser.ConfigParser()
cfg.read(target_path)
for sec in default_cfg.sections():
    if not cfg.has_section(sec):
        cfg.add_section(sec)
    for k, v in default_cfg.items(sec):
        if not cfg.has_option(sec, k):
            cfg.set(sec, k, v)
cfg.set("llm", "backend", backend)
cfg.set("ollama", "ollama_host", ollama_host)
cfg.set("ollama", "network_vision_model", net_vision)
cfg.set("ollama", "network_text_model", net_text)
with open(target_path, "w", encoding="utf-8") as f:
    cfg.write(f)
PYEOF
    chmod 644 "$CONFIG_FILE"
    echo "Configuration saved to $CONFIG_FILE (backend=${BACKEND})"
fi

if [ "$BACKEND" = "llamacpp" ]; then
    echo ""
    echo "=== Building Native llama.cpp (Cortex-A76 + KleidiAI + LTO) ==="

    if [ -x /usr/local/bin/llama-server ] && [ "$RECONFIGURE" = false ]; then
        echo "llama-server already installed: $(/usr/local/bin/llama-server --version 2>&1 | head -n 1)"
        exit 0
    fi

    apt-get install -y cmake ninja-build libcurl4-openssl-dev ccache

    LLAMACPP_REF="${LLAMACPP_REF:-9b63a3c}"
    echo "-> Using pinned llama.cpp ref: ${LLAMACPP_REF}"

    if [ ! -d /opt/llama.cpp/.git ]; then
        rm -rf /opt/llama.cpp
        git clone --filter=blob:none --no-checkout https://github.com/ggml-org/llama.cpp.git /opt/llama.cpp
    fi
    git -C /opt/llama.cpp fetch --depth 1 origin "${LLAMACPP_REF}"
    git -C /opt/llama.cpp checkout --force FETCH_HEAD

    cmake -B /opt/llama.cpp/build -S /opt/llama.cpp -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DGGML_NATIVE=ON \
        -DGGML_CPU_KLEIDIAI=ON \
        -DGGML_LTO=ON \
        -DBUILD_SHARED_LIBS=OFF \
        -DLLAMA_BUILD_TESTS=OFF \
        -DLLAMA_BUILD_EXAMPLES=OFF \
        -DLLAMA_BUILD_SERVER=ON \
        -DLLAMA_BUILD_TOOLS=ON

    cmake --build /opt/llama.cpp/build --target llama-server llama-bench -j"$(nproc)"
    install -m 0755 /opt/llama.cpp/build/bin/llama-server /usr/local/bin/llama-server
    install -m 0755 /opt/llama.cpp/build/bin/llama-bench /usr/local/bin/llama-bench

    echo "llama-server installed: $(/usr/local/bin/llama-server --version 2>&1 | head -n 1)"
    exit 0
fi

echo ""
echo "=== Installing Local Ollama ==="

if command -v ollama &> /dev/null; then
    echo "Ollama already installed: $(ollama --version)"
else
    echo "-> Downloading and installing Ollama..."
    curl -fsSL https://ollama.com/install.sh | sh
    if ! command -v ollama &> /dev/null; then
        echo "ERROR: Ollama installation failed!"
        exit 1
    fi
    echo "Ollama installed: $(ollama --version)"
fi

if [ -f "$SCRIPT_DIR/services/ollama-override.conf" ]; then
    mkdir -p /etc/systemd/system/ollama.service.d
    install -m 0644 "$SCRIPT_DIR/services/ollama-override.conf" /etc/systemd/system/ollama.service.d/override.conf
    systemctl daemon-reload
fi

systemctl enable ollama
systemctl restart ollama

MAX_WAIT=30
WAITED=0
while [ $WAITED -lt $MAX_WAIT ]; do
    if ollama list > /dev/null 2>&1; then
        break
    fi
    sleep 2
    WAITED=$((WAITED + 2))
done

if [ $WAITED -ge $MAX_WAIT ]; then
    echo "ERROR: Ollama service not ready after ${MAX_WAIT}s"
    systemctl status ollama
    exit 1
fi

echo "Ollama service running"
exit 0
