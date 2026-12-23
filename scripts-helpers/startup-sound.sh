#!/bin/bash
# Startup sound/greeting service
# Plays a greeting message after system boot

# Wait for audio to be ready
sleep 3

# Set speaker volume to 65%
amixer -c 0 set Speaker 65% 2>/dev/null || amixer set Master 65% 2>/dev/null

# Set a higher USB microphone capture gain for better wake-word/stop range
amixer -c 0 cset name='Mic Capture Volume' 30 2>/dev/null || amixer -c 0 sset Mic cap 30 2>/dev/null || true
amixer -c 0 cset name='Mic Capture Switch' on 2>/dev/null || amixer -c 0 sset Mic cap on 2>/dev/null || true
amixer -c 0 cset name='Auto Gain Control' on 2>/dev/null || amixer -c 0 sset 'Auto Gain Control' on 2>/dev/null || true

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
