#!/bin/bash
################################################################################
# 04: Ollama Setup
# Install Ollama LLM runtime
################################################################################

set -e

# Parse arguments
RECONFIGURE=false
if [ "$1" = "--reconfigure" ]; then
    RECONFIGURE=true
fi

echo "=== Ollama Configuration ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_CONFIG="$SCRIPT_DIR/config/ai-chatbot.ini"
CONFIG_FILE="/etc/ai-chatbot/config.ini"
CONFIG_DIR="/etc/ai-chatbot"

# Ensure config directory exists
mkdir -p "$CONFIG_DIR"

# Check if configuration already exists
if [ -f "$CONFIG_FILE" ] && [ "$RECONFIGURE" = false ]; then
    echo ""
    echo "✓ Configuration file already exists: $CONFIG_FILE"
    echo ""
    echo "Current Ollama configuration:"
    grep "ollama_host" "$CONFIG_FILE" || echo "  (unable to read config)"
    grep "network_vision_model" "$CONFIG_FILE" || echo ""
    echo ""
    echo "To reconfigure, run: sudo ./setup.sh --reconfigure"
    echo "Skipping configuration prompts..."
    echo ""
    
    # Continue to Ollama installation check
    SKIP_CONFIG=true
else
    SKIP_CONFIG=false
fi

if [ "$SKIP_CONFIG" = false ]; then
    # Prompt for Ollama configuration
    echo ""
    echo "Choose Ollama setup:"
    echo "  1) Local Ollama on RPi 5 (fully offline, unified qwen3.5:0.8b-q8_0) [Recommended]"
    echo "  2) Optional Network Ollama GPU server (with automatic local fallback)"
    echo ""
    read -p "Enter choice [1/2] (default: 1): " OLLAMA_CHOICE
    OLLAMA_CHOICE=${OLLAMA_CHOICE:-1}
    
    OLLAMA_HOST="local"
    NETWORK_MODEL="qwen3.5:0.8b-q8_0"
    NETWORK_TEXT_MODEL="qwen3.5:0.8b-q8_0"
    
    if [ "$OLLAMA_CHOICE" = "2" ]; then
        echo ""
        read -p "Enter network Ollama server IP address: " OLLAMA_IP
        read -p "Enter network Ollama server port (default: 11434): " OLLAMA_PORT
        OLLAMA_PORT=${OLLAMA_PORT:-11434}
        read -p "Enter vision model name on network server (default: qwen3.5:0.8b-q8_0): " NETWORK_MODEL_INPUT
        NETWORK_MODEL=${NETWORK_MODEL_INPUT:-qwen3.5:0.8b-q8_0}
        read -p "Enter text model name on network server (default: qwen3.5:0.8b-q8_0): " NETWORK_TEXT_MODEL_INPUT
        NETWORK_TEXT_MODEL=${NETWORK_TEXT_MODEL_INPUT:-qwen3.5:0.8b-q8_0}
        
        OLLAMA_HOST="${OLLAMA_IP}:${OLLAMA_PORT}"
        
        echo ""
        echo "✓ Network Ollama configured (with local fallback):"
        echo "  Host: $OLLAMA_HOST"
        echo "  Text Model: $NETWORK_TEXT_MODEL"
        echo "  Vision Model: $NETWORK_MODEL"
    else
        echo "✓ Using local offline Ollama (qwen3.5:0.8b-q8_0)"
    fi
    
    # Generate configuration from repo template so all sections ([llm], [wake_word], etc.) stay in sync
    echo ""
    echo "→ Writing configuration file: $CONFIG_FILE"
    cp "$DEFAULT_CONFIG" "$CONFIG_FILE"
    sed -i "s|^ollama_host = .*|ollama_host = ${OLLAMA_HOST}|" "$CONFIG_FILE"
    sed -i "s|^network_vision_model = .*|network_vision_model = ${NETWORK_MODEL}|" "$CONFIG_FILE"
    sed -i "s|^network_text_model = .*|network_text_model = ${NETWORK_TEXT_MODEL}|" "$CONFIG_FILE"
    
    chmod 644 "$CONFIG_FILE"
    echo "✓ Configuration saved to $CONFIG_FILE"
fi

echo ""
echo "=== Installing Local Ollama (primary offline runtime / fallback) ==="

# Check if Ollama is already installed
if command -v ollama &> /dev/null; then
    echo "Ollama already installed: $(ollama --version)"
else
    echo "-> Downloading and installing Ollama..."
    curl -fsSL https://ollama.com/install.sh | sh

    # Verify installation
    if ! command -v ollama &> /dev/null; then
        echo "ERROR: Ollama installation failed!"
        exit 1
    fi

    echo "Ollama installed: $(ollama --version)"
fi

# Configure Ollama systemd drop-in for offline RPi 5 (keep single model pinned in RAM)
if [ -f "$SCRIPT_DIR/services/ollama-override.conf" ]; then
    mkdir -p /etc/systemd/system/ollama.service.d
    install -m 0644 "$SCRIPT_DIR/services/ollama-override.conf" /etc/systemd/system/ollama.service.d/override.conf
    systemctl daemon-reload
fi

# Enable and start service
echo "→ Enabling Ollama service..."
systemctl enable ollama
systemctl restart ollama

# Wait for service to be ready
echo "→ Waiting for Ollama service to start..."
sleep 5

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
    echo "❌ ERROR: Ollama service not ready after ${MAX_WAIT}s"
    systemctl status ollama
    exit 1
fi

echo "✓ Ollama service running"

echo ""
echo "  Ollama installed and running"
echo "  Service: ollama.service"
echo "  Status: systemctl status ollama"
echo ""

exit 0
