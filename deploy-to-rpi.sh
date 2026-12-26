#!/bin/bash
################################################################################
# Deploy Updated Setup Scripts to RPi5
# Usage: ./deploy-to-rpi.sh [--dry-run] <RPI_IP> [RPI_USER]
################################################################################

set -euo pipefail

DRY_RUN=false

show_usage() {
    cat << 'EOF'
Usage: ./deploy-to-rpi.sh [--dry-run] <RPI_IP> [RPI_USER]

Options:
  --dry-run     Preview rsync changes without modifying the target
  -h, --help    Show this help message

Arguments:
  RPI_IP        IP address or hostname of the Raspberry Pi 5 (required)
  RPI_USER      SSH username (default: pi)

Examples:
  ./deploy-to-rpi.sh 192.0.2.10
  ./deploy-to-rpi.sh 192.0.2.10 pi
  ./deploy-to-rpi.sh --dry-run 192.0.2.20 admin

EOF
}

POSITIONAL=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run|-n)
            DRY_RUN=true
            shift
            ;;
        --help|-h)
            show_usage
            exit 0
            ;;
        -*)
            echo "ERROR: Unknown option: $1" >&2
            show_usage
            exit 1
            ;;
        *)
            POSITIONAL+=("$1")
            shift
            ;;
    esac
done

if [ "${#POSITIONAL[@]}" -lt 1 ]; then
    echo "ERROR: IP address is required"
    echo ""
    show_usage
    exit 1
fi

RPI_IP="${POSITIONAL[0]}"
RPI_USER="${POSITIONAL[1]:-pi}"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Determine deployment directory based on user
if [ "$RPI_USER" = "root" ]; then
    DEPLOY_DIR="/root/rpi5-rpios-ai-robot"
else
    DEPLOY_DIR="/home/$RPI_USER/rpi5-rpios-ai-robot"
fi

echo "==================================="
echo "Deploying to RPi5: $RPI_IP"
echo "User: $RPI_USER"
echo "Target: $DEPLOY_DIR"
if [ "$DRY_RUN" = true ]; then
    echo "Mode: DRY RUN (no remote changes)"
fi
echo "==================================="
echo ""

# Check connectivity
echo "-> Checking connectivity..."
if ! ping -c 1 -W 2 "$RPI_IP" &> /dev/null; then
    echo "ERROR: Cannot reach RPi5 at $RPI_IP"
    exit 1
fi
echo "OK: RPi5 is reachable"
echo ""

# Deploy updated project files
echo "-> Deploying project files to RPi5..."

RSYNC_OPTS=(
    -av --delete
    --exclude '.git'
    --exclude '.gitignore'
    --exclude '__pycache__'
    --exclude '*.pyc'
    --exclude '*.swp'
    --exclude '*~'
    --exclude '.pytest_cache'
    --exclude '.ruff_cache'
    --exclude 'deploy-to-rpi.sh'
    --exclude 'android/.gradle'
    --exclude 'android/.kotlin'
    --exclude 'android/build'
    --exclude 'android/app/build'
    --exclude 'android/local.properties'
    --exclude 'android/.idea'
    --exclude '*.iml'
)

if [ "$DRY_RUN" = true ]; then
    RSYNC_OPTS+=(--dry-run)
fi

rsync "${RSYNC_OPTS[@]}" "$PROJECT_DIR/" "$RPI_USER@$RPI_IP:$DEPLOY_DIR/"

if [ "$DRY_RUN" = true ]; then
    echo ""
    echo "Dry run complete (no files modified)."
    exit 0
fi

# Make all scripts executable
echo ""
echo "-> Setting permissions..."
ssh "$RPI_USER@$RPI_IP" "cd '$DEPLOY_DIR' && \
    chmod +x setup.sh && \
    chmod +x scripts/*.sh && \
    chmod +x scripts/lib/*.sh 2>/dev/null || true && \
    chmod +x scripts-helpers/*.sh scripts-helpers/speak scripts-helpers/explore scripts-helpers/voice-bench scripts-helpers/record-human-corpus 2>/dev/null || true && \
    chmod 644 scripts-helpers/voice-bench-corpus.json 2>/dev/null || true && \
    chmod +x qml/shatrox-display-start 2>/dev/null || true && \
    chmod +x qml/shatrox-touch-monitor 2>/dev/null || true && \
    chmod +x qml/shatrox-volume-monitor 2>/dev/null || true && \
    chmod +x python/*.py 2>/dev/null || true"

echo ""
echo "Deployment complete!"
echo ""
echo "Next Steps on RPi5:"
echo "  ssh $RPI_USER@$RPI_IP"
echo "  cd $DEPLOY_DIR"
echo "  sudo ./setup.sh --force --step 08"
echo "  sudo bash scripts-helpers/verify-robot.sh"
echo ""
