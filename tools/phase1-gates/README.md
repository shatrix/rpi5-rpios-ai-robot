# Phase 1 Gate Harnesses

Maintenance and regression scripts used to close the Phase 1 voice gates on the
Raspberry Pi 5 robot. They are **not production runtime code** and are not
installed by `setup.sh`. They live in the repo so the same measurements can be
rerun after hardware changes (for example replacing the microphone), prompt
changes, model changes, or motor/firmware work.

Measured results and evidence paths are in
[docs/results/VOICE_PHASE1_RESULTS.md](../../docs/results/VOICE_PHASE1_RESULTS.md); gate
procedures and pass criteria are in
[docs/results/VOICE_PHASE1_GATE_CLOSURE.md](../../docs/results/VOICE_PHASE1_GATE_CLOSURE.md).

## Running

Deploy first so the Pi has the current scripts:

```bash
./deploy-to-rpi.sh <RPI_IP> <user>
ssh <user>@<RPI_IP>
cd ~/rpi5-rpios-ai-robot
sudo ./setup.sh --force --step 08
```

Run the scripts with `sudo python3 tools/phase1-gates/<script>.py` unless noted.
They use real Pi paths (`/run/ai-robot`, `/var/log/robot-voice-metrics.jsonl`,
`/var/lib/ai-chatbot/voice-benchmark/`) and produce timestamped JSON reports
there.

**Service/hardware rules**

- `gate_1a_*`, `gate_1b_*`, `gate_1f_*`, `gate_soak.py`, and
  `gate_acoustic_session.py` need `ai-chatbot` running and play TTS through the
  USB speaker into the USB microphone.
- `gate_1c_*` and `gate_1e_*` instantiate `AIChatBot` directly; stop
  `ai-chatbot` first and restart it afterward (use a shell `trap` so it always
  restarts). They also use `llama-server` and real Piper TTS.
- `gate_1d_motor_async.py` and `gate_1d_motor_obstacle.py` **move the robot**.
  Only run with charged batteries, wheels on a clear flat floor, and a person
  ready at K1. The scripts send `stop` in a `finally` block. Keep clear space
  in front (>60 cm for the obstacle approach) and behind.
- `gate_1f_chime_modes.py` edits `wake_chime_mode` in
  `/etc/ai-chatbot/config.ini` and restarts `ai-chatbot`; it restores the
  original value in `finally`.
- `analyze_phone_acoustic.py` runs offline on a converted WAV plus captured
  telemetry; it needs no robot service changes.

## Script map

| Script | Gate / purpose | Notes |
|---|---|---|
| `gate_1a_followup.py` | 1A follow-up accept/exit/timeout/tail guard (synthetic through speaker) | Uses wake phrase `Hey Jarvis`; quiet desk; does not move motors. |
| `gate_1b_cancellation.py` | 1B socket K1-equivalent cancellation, orphans, state timing | Does not physically press K1; phone acoustic K1 test uses `gate_acoustic_session.py`. |
| `gate_1c_streaming_ab.py` | 1C non-stream vs streaming TTFA A/B, TTS errors | Run with `ai-chatbot` stopped; uses local `llama-server`. |
| `gate_1d_motor_async.py` | 1D 90/360 turns, async ACK, overlap/stop generation timers | Floor test; 360@50% effective speed is clamped to 60 -> ~4.33 s expected. |
| `gate_1d_motor_obstacle.py` | 1D explore start/stop + real forward obstacle avoidance regression | Floor test; approaches front obstacle in two controlled pulses. |
| `gate_1e_responses_fillers.py` | 1E 35-turn rubric + 10 filler timing trials | Run with `ai-chatbot` stopped; action tools are stubbed; uses real `llama-server` for chat. |
| `gate_1f_audio_hygiene.py` | 1F immediate-speech 20 trials + K1 pre-roll 10 trials | Quiet desk; wake phrase playback. |
| `gate_1f_chime_modes.py` | 1F blocking/async/off chime 10 trials each | Restarts `ai-chatbot`; restores `wake_chime_mode`. |
| `gate_1f_decimation_cpu.py` | 1F decimation CPU overhead microbenchmark | Pure CPU; target <=5% of one 80 ms core chunk. |
| `gate_soak.py` | 60-minute mixed-load soak + wake false-trigger count + RSS/swap/thermal | Real-time 60 min; active actions first ~50 min, then idle. Intended for normal/noisy household conditions. |
| `gate_acoustic_session.py` | Drives 20 physical-K1 barge-in trials for phone/second-mic recording | Record phone audio before starting; robot gives spoken instructions. Requires user to press/hold K1 during answers. |
| `analyze_phone_acoustic.py` | Offline phone calibration: output latency, K1 acoustic silence, acoustic TTFA | See command below. |

Also in `scripts-helpers/`:

- `record-human-corpus` (installed as `/usr/local/bin/record-human-corpus`) records
  the 30 real human utterances into `/var/lib/ai-chatbot/voice-corpus/`.
- `voice-bench --label phase1-human --repeats 1 --skip-llm --skip-tts --skip-wake`
  measures true human WER/router accuracy using those recordings.

## Phone acoustic analysis

The raw phone file is intentionally kept out of the repo. Convert it to 16 kHz
mono WAV (for example with `ffmpeg -i recording.m4a -ac 1 -ar 16000 -c:a pcm_s16le phone.wav`),
then extract the metrics slice covered by the acoustic session report:

```python
python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path("phase1-1b-acoustic-session-<stamp>.json").read_text())
raw = Path("/var/log/robot-voice-metrics.jsonl").read_bytes()
Path("acoustic-session-metrics.jsonl").write_bytes(
    raw[report["metrics_offset_bytes"]:report["metrics_end_offset_bytes"]]
)
PY
```

Then run:

```bash
python3 tools/phase1-gates/analyze_phone_acoustic.py \
  --phone-wav phone.wav \
  --metrics acoustic-session-metrics.jsonl \
  --session-report phase1-1b-acoustic-session-<stamp>.json \
  --ttfa-report phase1-1c-ab-<stamp>.json \
  --output phase1-acoustic-phone-report.json
```

It aligns the phone recording to Pi telemetry using K1 release-click transients
against `recording_stopped` timestamps (one outlier expected; median offset used)
and reports output pipeline latency, K1 acoustic silence p95 (target <=200 ms),
and acoustic TTFA improvement using the calibrated output latency.

## After replacing the microphone

At minimum rerun:

1. `record-human-corpus` + `voice-bench --label phase1-human ...`
2. `gate_1f_audio_hygiene.py` and `gate_1f_chime_modes.py`
3. `gate_1a_followup.py`
4. `gate_soak.py` in normal household conditions (recheck `wake_word.threshold`)
5. `gate_acoustic_session.py` + phone recording + `analyze_phone_acoustic.py`
6. `gate_1b_cancellation.py` and `gate_1c_streaming_ab.py` as regression
7. `gate_1d_*` only if motors/batteries also changed or before a release sign-off
