#!/bin/bash
# Startup sound/greeting service
# Plays a greeting message after system boot

# Wait for audio to be ready
sleep 3

# Detect USB audio / conference speakerphone card (default card 0)
AUDIO_CARD=$(aplay -l 2>/dev/null | grep -iE "USB Audio|USB-Audio|Calisto|Plantronics|Poly|Jabra|Speakerphone" | head -n 1 | sed -n 's/card \([0-9]\+\):.*/\1/p')
AUDIO_CARD=${AUDIO_CARD:-0}

# Set playback volume to 80% and unmute across supported ALSA controls
# (Poly Calisto 3200 uses 'PCM', 80% = 16/20; legacy USB audio dongles use 'Speaker')
for ctrl in Speaker PCM Master; do
    if amixer -c "$AUDIO_CARD" set "$ctrl" 80% unmute >/dev/null 2>&1; then
        break
    fi
done

# Configure capture mixer cleanly for both legacy USB mics and conference speakerphones
amixer -c "$AUDIO_CARD" cset name='Mic Capture Volume' 30 >/dev/null 2>&1 || amixer -c "$AUDIO_CARD" sset Mic cap 30 >/dev/null 2>&1 || true
amixer -c "$AUDIO_CARD" cset name='Mic Capture Switch' on >/dev/null 2>&1 || amixer -c "$AUDIO_CARD" sset Mic cap on >/dev/null 2>&1 || true
amixer -c "$AUDIO_CARD" cset name='Auto Gain Control' on >/dev/null 2>&1 || amixer -c "$AUDIO_CARD" sset 'Auto Gain Control' on >/dev/null 2>&1 || true
amixer -c "$AUDIO_CARD" sset Headset cap >/dev/null 2>&1 || true

# Wait for Piper TTS to be available
for i in {1..10}; do
    if command -v piper &> /dev/null; then
        break
    fi
    sleep 1
done

# Play boot greeting
/usr/local/bin/speak "Hi, boot sequence complete, system online"

exit 0
