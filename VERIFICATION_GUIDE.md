# Verification Guide for RPI5 AI Robot Fixes

## Test 1: Camera Command (Should be Instant)

**Say:** "Hey Jarvis" → wait for ding → "take a picture"

**Expected:**
- Camera should trigger **immediately** (< 0.5 seconds)
- No delay waiting for AI
- Image description follows

**Logs to check:**
```bash
ssh <USER>@<RPI_IP>
sudo journalctl -u ai-chatbot -f | grep -i camera
```
Should show: "Camera command - executing directly (no LLM needed)"

---

## Test 2: Time/Date Commands (Instant Direct Execution)

**Try these variations:**

### Test 2a: Correct pronunciation
- "Hey Jarvis" -> "what time is it"
- Expected: Instant response (< 0.5s, no LLM call needed)

### Test 2b: Variations
- "Hey Jarvis" -> "what's the time"
- "Hey Jarvis" -> "tell me the date"

**Expected:**
- Handled directly by Stage-1 command router (`TIME_COMMAND` / `DATE_COMMAND`) without invoking the LLM.

**Logs to check:**
```bash
sudo journalctl -u ai-chatbot -f | grep -E "TIME_COMMAND|DATE_COMMAND"
```
Should show: "Command category detected: TIME_COMMAND" followed by direct tool execution.

---

## Test 3: Volume Command (AI Should Fix Typos)

**Say:** "Hey Jarvis" → "set volume too fifty"
(Note: "too" instead of "to")

**Expected:**
- AI should understand "too" = "to" 
- Volume should set to 50%
- Response: "Volume set to 50%"

**Alternative tests:**
- "change volume two sixty" (two → to, sixty → 60)
- "set volume fifty percent"

**Logs to check:**
```bash
sudo journalctl -u ai-chatbot -f | grep -i volume
```
Should show: 
1. "Command category detected: VOLUME_COMMAND (needs LLM parsing)"
2. "Executing: set_volume(...)"
3. "Result: Volume set to XX%"

---

## Test 4: Mic Indicator Cleanup

**Test 4a: Timeout cleanup**
1. Say "Hey Jarvis"
2. Wait for ding sound
3. **Stay completely silent** (don't say anything)
4. Wait ~10 seconds

**Expected:**
- Mic indicator appears when listening
- After ~10s silence timeout, mic indicator **should disappear**
- Display returns to normal idle state

**Test 4b: No speech detected**
1. Say "Hey Jarvis"
2. Say something very quietly (whisper or background noise)
3. System detects no clear speech

**Expected:**
- Mic indicator should clear automatically
- System returns to wake_listening state

**Logs to check:**
```bash
sudo journalctl -u ai-chatbot -f | grep -E "No speech|clear"
```
Should show: "No speech detected" followed by state returning to wake_listening

---

## Test 5: Quick Test Script

Run this on the RPI5 to monitor all activities:

```bash
ssh <USER>@<RPI_IP>
sudo journalctl -u ai-chatbot -f --no-pager | grep --line-buffered -E "CAMERA|TIME_COMMAND|DATE_COMMAND|VOLUME|executing directly|needs LLM|No speech"
```

Then test each scenario above and watch the logs.

---

## Expected Log Patterns

### Camera (Direct execution):
```
Command category detected: CAMERA_COMMAND
Camera command - executing directly (no LLM needed)
```

### Time/Date (Direct execution):
```
Command category detected: TIME_COMMAND
```

### Volume (LLM fixing typos):
```
Command category detected: VOLUME_COMMAND (needs LLM parsing)
AI parsed 1 tool call(s)
Executing: set_volume({'level': 50})
Result: Volume set to 50%
```

### Cleanup on timeout:
```
No speech detected
State transition: transcribing -> wake_listening
```

---

## Quick Summary

| Test | What to Say | Expected Result |
|------|-------------|-----------------|
| Camera | "take a picture" | Instant (<0.5s) |
| Time | "what time is it" | Instant (<0.5s, direct) |
| Volume + typo | "set volume too fifty" | Works, sets to 50% |
| Mic cleanup | Silent for 10s | Mic icon clears |

---

## Current Status Check

Right now, check the current structured display state:
```bash
ssh <USER>@<RPI_IP>
cat /run/ai-robot/state.json
```

- If `state` is `wake_listening` or `idle` -> Display is idle
- If `state` is stuck in `listening` -> Restart chatbot

To manually clear (if needed):
```bash
ssh <USER>@<RPI_IP>
sudo systemctl restart ai-chatbot
```

---

## Phase 0 Voice Telemetry and Baseline Verification

Phase 0 telemetry is additive and privacy-aware (`include_text=false` by default; raw transcripts are never written). Check it on the Pi:

```bash
# Confirm service startup context and model hash were recorded
sudo tail -n 5 /var/log/robot-voice-metrics.jsonl

# Summarize event counts and p50/p95 durations
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl

# Read-only baseline benchmark (no volume/motor/camera actions executed)
sudo voice-bench --label phase0-baseline --repeats 3
```

Expected after a voice interaction: `turn_started`, `recording_started`, `recording_stopped`, `transcription_completed`, `route_selected`, `llm_request_started`/`llm_request_completed`, `tts_started`/`tts_completed`, and `turn_ended` events in `/var/log/robot-voice-metrics.jsonl`, with zero malformed lines. `voice-bench` writes JSON reports including raw samples under `/var/lib/ai-chatbot/voice-benchmark/`. See `docs/VOICE_PHASE0_BASELINE.md` for measured results and methodology.

---

## Phase 1 Verification (Follow-up, Streaming, Cancellation, Async Actions)

Automated local coverage lives in `tests/unit/test_phase1_voice.py` (`SentenceChunker`, `TTSStreamer` playback/cancel, follow-up schedule/timeout, K1 barge-in, SSE streaming, async motor ack). On the Pi:

```bash
# Confirm Phase 1 config is migrated and service is healthy
sudo grep -E '^(follow_up_enabled|follow_up_timeout|llm_stream|tts_streaming)' /etc/ai-chatbot/config.ini
sudo bash scripts-helpers/verify-robot.sh

# Confirm telemetry records streaming/follow-up/cancel events
python3 /usr/local/bin/voice_metrics.py summarize /var/log/robot-voice-metrics.jsonl | grep -E 'follow_up|tts_cancelled|llm_first_delta|first_audio_ms|streaming'

# Optional guided human-speech corpus + true human WER/router benchmark
sudo record-human-corpus
sudo voice-bench --label phase1-human --repeats 1 --skip-llm --skip-tts --skip-wake

# Floor gate (only with clear space and batteries connected)
sudo bash scripts-helpers/verify-robot.sh --with-motion
```

Hands-on checks:

1. Say **"Hey Jarvis, what time is it?"**. After the reply, the face should enter `follow_up` listening for 5 s without another wake word. Say a follow-up command (for example **"what is the date today?"**) within that window; it should answer. Then say **"that's all"** to end follow-up. If nothing is said, it should return to `wake_listening` after ~5 s.
2. While the robot is speaking, press **K1** (or send `START_RECORDING` to `/run/ai-robot/ai-chatbot.sock`). TTS should stop immediately, no `aplay`/`piper` child processes should remain, and the robot should enter `listening` for a new K1 request. Release/stop recording as normal.
3. Run a timed motor command (desk-safe: `turn_left` 90° at low power or check `get_status`/logs) and confirm the motor socket returns immediately with `"async": true`, `motion.json` shows the active action, and `stop` ends it immediately. The motor controller timer is generation-checked so a new command or obstacle avoidance supersedes older timers.
4. Check logs for `Streaming LLM response into sentence-chunked TTS`, `Follow-up listening window`, `K1 interrupting active state`, and no leftover `aplay`/`piper` processes after cancellation.

Expected phase telemetry events: `follow_up_started`, `follow_up_timeout` or `follow_up_exit`, `llm_first_delta`, `tts_completed.first_audio_ms`, `tts_cancelled`, `turn_cancelled`. See `docs/VOICE_PHASE1_RESULTS.md` for measured Phase 1 results and evidence (all gates passed 2026-12-24, including human WER and phone acoustic calibration), `docs/VOICE_ARCHITECTURE.md` for Mermaid architecture/flow/deployment diagrams, `docs/VOICE_PHASE1_GATE_CLOSURE.md` for the gate-closure runbook, and `tools/phase1-gates/README.md` for the curated regression harnesses (useful after microphone/model/motor changes; not runtime code).
