#!/bin/bash
################################################################################
# 09: Download Ollama Models
# Download Llama 3.2:1b and Moondream models via Ollama
################################################################################

set -e

echo "=== Downloading Ollama Models ==="

# Wait for Ollama service
echo "→ Waiting for Ollama service..."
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
    echo "❌ ERROR: Ollama service not ready!"
    systemctl status ollama
    exit 1
fi

echo "✓ Ollama service ready"

# Pull unified multimodal model (Qwen3.5 0.8B Q8_0 without CPU-slowing DRAFT blob, ~1GB)
DEFAULT_MODEL="qwen3.5:0.8b-q8_0"
echo "→ Pulling ${DEFAULT_MODEL} unified text/vision model (~1GB)..."
echo "   This may take a few minutes depending on internet speed..."
if ollama list | grep -q "^${DEFAULT_MODEL}"; then
    echo "⚠️  ${DEFAULT_MODEL} already downloaded, skipping..."
else
    ollama pull "$DEFAULT_MODEL"
    echo "✓ ${DEFAULT_MODEL} downloaded"
fi

# Verify models
echo "→ Verifying installed models..."
ollama list

echo ""
echo "✓ Model setup complete!"
echo ""
echo "  Default local model:"
echo "    - ${DEFAULT_MODEL} (unified text chat, tool calling, and vision, ~1GB)"
echo ""

exit 0
