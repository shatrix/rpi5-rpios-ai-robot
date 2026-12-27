#!/bin/bash
# Add, list, or remove secondary Wi-Fi / phone hotspot profiles on Raspberry Pi OS
# using NetworkManager (nmcli). Keeps home Wi-Fi (default priority 0) preferred at
# home while auto-connecting to a phone hotspot (default priority -10) outside.

set -euo pipefail

usage() {
    cat << 'EOF'
Usage:
  sudo add-wifi.sh --list
  sudo add-wifi.sh [--priority N] [--name PROFILE] <SSID>
  sudo add-wifi.sh --remove <PROFILE>

Options:
  --list              Show configured Wi-Fi profiles and autoconnect priorities
  --priority N        Autoconnect priority (default: -10; home Wi-Fi is usually 0)
  --name PROFILE      Connection profile name (default: shatrox-wifi-<SSID>)
  --remove PROFILE    Delete a saved Wi-Fi connection profile
  -h, --help          Show this help

Notes:
  - Password is read interactively without echoing so it never enters shell history.
  - At home, higher-priority Wi-Fi connects first. Away from home, turning on your
    phone hotspot lets the robot connect automatically within ~5-10 seconds.
EOF
}

if ! command -v nmcli >/dev/null 2>&1; then
    echo "ERROR: nmcli (NetworkManager) is required." >&2
    exit 1
fi

PRIORITY="-10"
PROFILE_NAME=""
ACTION="add"
TARGET=""

while [ $# -gt 0 ]; do
    case "$1" in
        --list)
            ACTION="list"
            shift
            ;;
        --remove)
            ACTION="remove"
            TARGET="${2:-}"
            shift 2
            ;;
        --priority)
            PRIORITY="${2:-}"
            shift 2
            ;;
        --name)
            PROFILE_NAME="${2:-}"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            break
            ;;
        -*)
            echo "ERROR: Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            TARGET="$1"
            shift
            ;;
    esac
done

if [ "$ACTION" = "list" ]; then
    nmcli -f NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE connection show
    exit 0
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: Run with sudo to modify NetworkManager Wi-Fi profiles." >&2
    exit 1
fi

if [ "$ACTION" = "remove" ]; then
    if [ -z "$TARGET" ]; then
        echo "ERROR: Specify a profile name to remove." >&2
        exit 2
    fi
    nmcli connection delete id "$TARGET"
    echo "Removed Wi-Fi profile: $TARGET"
    exit 0
fi

SSID="$TARGET"
if [ -z "$SSID" ]; then
    usage >&2
    exit 2
fi

if ! [[ "$PRIORITY" =~ ^-?[0-9]+$ ]]; then
    echo "ERROR: Priority must be an integer (e.g. -10, 0, 10)." >&2
    exit 2
fi

if [ -z "$PROFILE_NAME" ]; then
    SAFE_SSID="$(printf '%s' "$SSID" | tr -cs 'A-Za-z0-9._-' '-')"
    PROFILE_NAME="shatrox-wifi-${SAFE_SSID#-}"
    PROFILE_NAME="${PROFILE_NAME%-}"
fi

read -r -s -p "Wi-Fi / Hotspot password for '${SSID}' (leave empty for open network): " PASSWORD
echo ""

# Replace existing profile with same name cleanly
if nmcli -t -f NAME connection show | grep -Fxq "$PROFILE_NAME"; then
    nmcli connection delete id "$PROFILE_NAME" >/dev/null
fi

if [ -n "$PASSWORD" ]; then
    nmcli connection add \
        type wifi \
        ifname wlan0 \
        con-name "$PROFILE_NAME" \
        ssid "$SSID" \
        wifi-sec.key-mgmt wpa-psk \
        wifi-sec.psk "$PASSWORD" \
        connection.autoconnect yes \
        connection.autoconnect-priority "$PRIORITY" >/dev/null
else
    nmcli connection add \
        type wifi \
        ifname wlan0 \
        con-name "$PROFILE_NAME" \
        ssid "$SSID" \
        connection.autoconnect yes \
        connection.autoconnect-priority "$PRIORITY" >/dev/null
fi

unset PASSWORD
echo "Saved Wi-Fi profile '${PROFILE_NAME}' (SSID='${SSID}', autoconnect=yes, priority=${PRIORITY})."
echo "Current profiles:"
nmcli -f NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE connection show
