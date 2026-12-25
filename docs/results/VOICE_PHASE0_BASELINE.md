# Voice Pipeline Phase 0 Baseline

Recorded: 2026-12-24 (UTC)
Status: Phase 0 baseline complete; no robot behavior changed.

## 1. Purpose and Methodology

Phase 0 establishes a reproducible, side-effect-free baseline on the actual
robot so every later phase can be measured against real data. The benchmark
(`scripts-helpers/voice-bench`) does **not** execute robot actions: it does not
change volume, move motors, capture camera frames, or modify configuration. It
measures:

- system, resource, thermal, service, and model/config identity conditions,
- warm `llama-server` text chat and tool-call latency (`/v1/chat/completions`),
- Piper synthesis latency/RTF and audio duration for fixed phrases,
- VOSK batch transcription latency, word error rate (WER), and current
  single-category router accuracy on a fixed 30-utterance corpus,
- OpenWakeWord ONNX inference latency on 1280-sample zero chunks,
- structured telemetry summary.

Measurements use `time.monotonic()` around each operation and report p50/p95/max
(nearest-rank percentile). Each run repeats each component fixture 3 times.
ASR fixtures were synthesized once with Piper through the real voice model,
resampled to 16 kHz mono, and cached at
`/var/lib/ai-chatbot/voice-corpus-synthetic/`; the three quiet runs below used
the exact same cached WAV files (`piper_synthetic_cached: 90/90`), making
WER/category results deterministic. This synthetic corpus is a component smoke
baseline, not a substitute for real human speech WER (real recordings go in
`/var/lib/ai-chatbot/voice-corpus/<id>.wav`).

Command used on the Pi:

```bash
sudo voice-bench --label phase0-baseline-2 --repeats 3
# repeated for labels phase0-baseline-3 and phase0-baseline-4
```

Raw JSON reports are stored on the robot at
`/var/lib/ai-chatbot/voice-benchmark/phase0-baseline-{1,2,3,4}.json`.

## 2. Environment and Build Identity

| Item | Measured value |
|---|---|
| Board | Raspberry Pi 5 Model B Rev 1.1 |
| RAM | 4048 MiB total |
| OS / kernel / arch | Debian GNU/Linux 13 (trixie), `6.18.65+rpt-rpi-2712`, `aarch64` |
| CPU during runs | 2400 MHz, temperature 48.0-49.0 C, `throttled=0x0` |
| LLM backend | `llamacpp` (`Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf`) |
| Model SHA-256 | `3177ebd67afe4438374da19e690bc1b98756f7e0fea9240e1be404336156a7b5` |
| `ai-chatbot.py` SHA-256 during baseline | `2a96ae90d61bb25205487269d143a20d19ad5d78771b926818a6ae720b4df141` (deployed after trailing-whitespace cleanup: `1da2d78d8bea2577c5ca3c9611f70ff7a38b4f8a59f756bc52acf9252370db6f`; behavior unchanged) |
| Config SHA-256 | `5ea493aaf7058ea201af8d7bf431583107abade0278f01feada8a8dbc2a78610` |
| `llama-server` RSS during runs | 2108.9 -> 2148.8 MiB (pid 976) |
| `MemAvailable` during runs | 1697-1728 MiB |
| Swap during runs | 2040-2041 MiB free (2047 MiB total) |
| Audio device | USB Audio Device card 0 for both capture and playback |
| Deployed wake threshold | 0.3 in `/etc/ai-chatbot/config.ini` (template default 0.5) |

All three quiet runs (`phase0-baseline-2`, `-3`, `-4`) had no concurrent live
wake/voice telemetry events (event count stayed at 46 across them). The room was
quiet except for electrical/speaker noise. `phase0-baseline-1` overlapped the
tail of a normal-household live voice turn for ~6 seconds and is kept as an
"observed loaded" reference, not part of the 3-run quiet baseline.

## 3. Quiet Baseline Results (3 Runs)

Runs: `phase0-baseline-2` (11:37:08Z), `phase0-baseline-3` (11:39:00Z),
`phase0-baseline-4` (11:41:32Z). Each run took 112.3-113.6 s.

| Component | Metric | Run 2 | Run 3 | Run 4 | Success |
|---|---|---:|---:|---:|---|
| **LLM chat** (3 prompts x 3, warm) | p50 ms | 1997.19 | 1831.52 | 1696.80 | 9/9 each |
| | p95 ms | 3843.38 | 3468.57 | 3785.59 | |
| **LLM tool call** (2 prompts x 3, warm) | p50 ms | 2628.63 | 2829.45 | 2867.77 | 6/6 each |
| | p95 ms | 4281.19 | 4278.55 | 4355.69 | |
| **Piper synthesis** (5 phrases x 3, whole file) | synthesis p50 ms | 732.80 | 714.50 | 743.97 | 15/15 each |
| | synthesis p95 ms | 774.00 | 796.38 | 799.40 | |
| | RTF p50 | 0.3131 | 0.3081 | 0.3183 | |
| | RTF p95 | 0.3905 | 0.3792 | 0.3879 | |
| | audio duration p50 ms | 2417.51 | 2371.07 | 2382.68 | |
| **VOSK transcription** (30 fixtures x 3, cached synthetic) | latency p50 ms | 689.25 | 691.87 | 693.20 | 90/90 each |
| | latency p95 ms | 816.38 | 819.15 | 818.29 | |
| | mean WER | 0.1344 | 0.1344 | 0.1344 | |
| | current router category accuracy | 75/90 (83.3%) | 75/90 (83.3%) | 75/90 (83.3%) | |
| **OpenWakeWord** (10 zero chunks) | inference p50 ms | 4.71 | 4.56 | 4.56 | 10/10 |
| | inference p95 ms | 5.66 | 5.08 | 4.69 | |
| **Model loads** | VOSK model load ms | 451.51 | 407.95 | 413.93 | |
| | OpenWakeWord model load ms | 196.23 | 195.25 | 192.39 | |

Observed ranges across the 3 quiet runs:

- Warm LLM chat p50: **1.70-2.00 s**, p95: **3.47-3.84 s**
- Warm LLM tool-call p50: **2.63-2.87 s**, p95: **4.28-4.36 s**
- Piper whole-phrase synthesis p50: **714-744 ms**, RTF p50 **0.308-0.318**
- VOSK batch transcription p50: **689-693 ms**, p95 **816-819 ms**
- Router accuracy on synthetic TTS corpus: **75/90 (83.3%)**; 5 of 30
  fixture phrases failed category routing after ASR:
  `volume_1`, `stop_2`, `shutdown_2`, `forward_1`, `search_1`.
- OpenWakeWord inference p50: **4.56-4.71 ms**, p95 **4.69-5.66 ms**

Important limits of these numbers:

- Piper here is **batch synthesis to a file** (`piper --output_file`), not
  streaming and not first-audible-audio latency. It measures full synthesis
  cost only.
- VOSK numbers are **batch transcription after recording stops**, on synthetic
  Piper audio through the real voice model. They are not human-speech WER and
  do not measure endpointing/turn-taking latency.
- LLM chat/tool numbers are HTTP request-to-complete-response, not streaming
  time to first token.
- No acoustic speech-end-to-first-audible-sound measurement exists yet; that
  requires Phase 1 instrumentation plus a test speaker/microphone capture.

## 4. Live Telemetry and Noisy-Household Observation

Telemetry was enabled with `include_text=false` and `log_resources=true`.
`/var/log/robot-voice-metrics.jsonl` contained 46 events from the initial
deployment/interaction window, with 0 malformed lines.

Live event chain verified on the real robot:

- `service_started` (config hash, service hash, system/resource snapshot)
- `model_context` (model path/size/mtime/SHA-256 cached)
- `wake_word_detected`
- `recording_started` / `recording_stopped` with source, listen duration
- `transcription_started` / `transcription_completed` (lengths only, no text)
- `routing_started`, `route_selected`
- `llm_request_started` / `llm_request_completed`
- `answer_generated`, `tts_started` / `tts_completed`
- `filler_started` / `filler_finished`
- `turn_started` / `turn_ended` with outcome and resource snapshot

Observed live/noisy period (normal household, not quiet):

- 4 wake-word detections in ~2.5 minutes at scores 0.303-0.471 with the
  deployed threshold of 0.3 (template default is 0.5).
- 2 detections ended with "No speech 5.0s after wake word - timeout".
- 2 detections transcribed ambient/non-command speech and produced spoken
  answers: live listen durations 4991 ms and 5152 ms; VOSK 865.79 ms and
  1377.15 ms; LLM 4133.24 ms and 6858.55 ms; TTS 2830.28 ms and 4897.73 ms;
  full turn durations 13.0 s and 18.5 s.
- No raw speech text is stored in telemetry (`include_text=false`).

This is concrete Phase 2 input: the current wake threshold 0.3 produces false
triggers in normal living noise, and the current fixed 1.5 s silence/timeout
path plus non-streaming response creates multi-second turns. Phase 2 must
re-test wake-word false triggers and AEC/stop behavior in both quiet and noisy
household conditions. See [VOICE_ROADMAP.md](../plans/VOICE_ROADMAP.md) for the recorded
Phase 2/3 scope and proposed gates.

## 5. Verification at Phase 0 Completion

- Local automated suite: **94 passed** (`pytest -q`, 3.67 s).
- Python compile + bash syntax checks: passed.
- Pi live verification (`scripts-helpers/verify-robot.sh`):
  **PASS=17 WARN=0 FAIL=0**
  - all services active, RAM headroom 2227 MiB, zero err-level journal entries,
    IPC schemas/sockets valid, PCA9685 at 0x40, GPIO consumers active, camera
    valid, llama-server health/text/tool/vision SLA passed
    (`text=0.39s tool=5.32s vision=6.72s`).
- Telemetry service startup/model context and a real turn chain verified.
- Rollback: set `[telemetry] enabled = false` and restart `ai-chatbot`; no
  functional behavior changed by Phase 0.

## 6. Gate Targets for Later Phases (Against This Baseline)

- Direct command paths (time/date/stop/camera): remain <0.5 s behavior; no regression.
- Streaming response path: acoustic speech-end-to-first-audio p95 must improve
  >=25% versus Phase 0 acoustic baseline (to be captured in Phase 1), with no
  underrun/dropped final sentence.
- K1/stop cancellation: acoustic silence p95 <=200 ms.
- Wake-word/AEC: 0 false wake/stop triggers during 60 min of representative TTS
  playback; 20/20 stop-word recall once AEC passes; noisy-household false
  triggers explicitly measured (baseline above shows current false triggers at
  threshold 0.3).
- Resource stability: zero OOM and no unbounded memory growth during 60-minute
  soak; note `llama-server` RSS rose from ~1795 MiB at initial check to
  2148.8 MiB after repeated inference runs, while `MemAvailable` stayed above
  ~1697 MiB during baseline. This must be tracked in later phases.
