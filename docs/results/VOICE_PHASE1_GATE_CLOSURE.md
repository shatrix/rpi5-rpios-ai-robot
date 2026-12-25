# Phase 1 Gate Closure Runbook

Status: **all Phase 1 gates passed on 2026-12-24** (measured results and raw
evidence paths in [VOICE_PHASE1_RESULTS.md](VOICE_PHASE1_RESULTS.md)). This
runbook records how each Phase 1 gate is specified and closed, with measurable
pass/fail criteria. Nothing is closed by assumption; if a gate fails, fix the
cause or disable the feature flag.

Curated repeatable harnesses for these gates live in
[`tools/phase1-gates/`](../../tools/phase1-gates/README.md) (non-runtime, not
installed by setup step 08); their outputs are saved under
`/var/lib/ai-chatbot/voice-benchmark/`.

## 0. Common Rules and Evidence

- **Conditions:** record quiet controlled and normal-household/noisy runs
  separately. Note temperature, CPU frequency, throttle flags, `llama-server`
  RSS, `MemAvailable`, swap, date/time, config hash, and script hash.
- **Sample size:** 20 trials for binary pass/fail rates and latency percentiles
  unless stated otherwise. Report counts (`20/20`) and p50/p95/max, never only an
  average.
- **Raw evidence location on the robot:** `/var/lib/ai-chatbot/voice-benchmark/`
  for JSON/CSV reports, `/var/log/robot-voice-metrics.jsonl` for turn telemetry,
  `/var/log/robot-ai.log` and `journalctl -u ai-chatbot` for state transitions.
  Add a short row per gate to `docs/results/VOICE_PHASE1_RESULTS.md`.
- **Rollback flags** (in `/etc/ai-chatbot/config.ini`, restart `ai-chatbot`):
  `[conversation] follow_up_enabled=false`, `[streaming] llm_stream=false`,
  `tts_streaming=false`.
- **User-assisted items:** true human speech/acoustic grading, physical K1
  presses, and floor motion need you present. Automated TTS-through-speaker
  prompts can exercise the pipeline, but they are not a substitute for human
  speech in WER/acoustic gates.

### Telemetry timing hooks (implemented)

The following lightweight events are now emitted without changing behavior:

1. `speech_end` at the VAD end-of-speech decision, with
   `speech_end_mono_ms` (monotonic timestamp of the last speech chunk) and
   `silence_ms`.
2. `tts_first_audio` from `TTSStreamer.on_first_audio`, carrying the turn ID
   and event `mono_ms` when the first `aplay` process starts.
3. `turn_cancel_completed` with `latency_ms` from `_cancel_current_turn`

Then `server_ttfa_ms = tts_first_audio.mono_ms - speech_end.speech_end_mono_ms`.
Calibrate speaker/ALSA output latency once (phone slow-motion audio or a
second USB mic recording the speaker) and add it as
`output_pipeline_latency_ms` for acoustic TTFA. For K1 cancellation, compare
`turn_cancel_completed` timing with the last audible frame in a
phone/second-mic recording; pass requires acoustic silence p95 <=200 ms.

## 1. Gate 1A - Follow-Up 20/20, Timeout, Exit Phrases, No TTS Tail

**Goal:** close formal sample-size gates for follow-up behavior.

Procedure (quiet, then repeat in normal household noise):

1. Restart: `sudo systemctl restart ai-chatbot`; confirm
   `chatbot=wake_listening` and `follow_up_enabled=true`.
2. Run 20 trials: say/play "Hey Jarvis" -> direct question (e.g. "what time is
   it") -> after answer wait for follow-up window -> ask follow-up without wake
   word (e.g. "what is the date today" or "how far is the obstacle") ->
   record whether transcribed/answered.
3. Run 10 timeout trials: after a reply, stay silent; measure time from
   `follow_up_started` to `follow_up_timeout`.
4. Run 10 tail-guard trials: after reply, stay silent; confirm no
   `transcription_completed` contains TTS tail text (use
   `include_text=false` telemetry? temporarily inspect logs or run with a
   temporary test config `include_text=true` on a separate metric file, then
   restore; do not leave `include_text=true` in production).
5. Run 5 exit trials: in follow-up say "that's all" / "thank you" / "stop
   listening"; confirm `follow_up_exit`, "Okay.", final `wake_listening`.

**Pass:** 20/20 follow-up accepted; 5/5 exit; timeout 5.0 s +/-0.3 s 10/10; 0/10
TTS-tail false transcripts; no regression in wake-only mode when flag disabled.

## 2. Gate 1B - Unified Cancellation and Acoustic K1 Stop

**Goal:** prove K1 stops speech/LLM/action and starts listening cleanly in
<=200 ms acoustic p95 with no orphans.

Procedure:

1. Start a long spoken reply (or 2-sentence chat) with the real speaker/mic.
2. On K1 (20 trials): press K1 while state is `SPEAKING`; record socket/state
   transition time and phone/second-mic audio onset-to-silence. Verify:
   - `turn_cancelled` and `tts_cancelled` events;
   - state enters `listening` and a new `k1_button` turn starts;
   - `ps` shows no `piper`/`aplay` child processes left;
   - old worker does not overwrite state/history after new turn starts.
3. Interrupt during `ANSWERING` (LLM streaming before TTS) 5 trials and during
   `TRANSCRIBING` 5 trials; same checks.
4. Run `stop_controls` regression: while moving, K1/voice "stop"/double-clap
   still stop motors (desk-safe check via `STOP_MOTION` socket).

**Pass:** 20/20 clean state + new turn; 0 orphan processes; acoustic silence
p95 <=200 ms; existing stop-control tests pass.

## 3. Gate 1C - Streaming TTFA vs Acoustic Baseline

**Goal:** prove streaming LLM -> Piper improves speech-end to first audible
audio p95 >=25% versus Phase 0 component path without dropped last sentence or
underrun.

Procedure:

1. Capture a Phase 0 acoustic baseline with rollback flags
   `llm_stream=false`, `tts_streaming=false`:
   - 20 fixed chat prompts (same text/recorded WAVs), warm `llama-server`;
   - measure `speech_end -> first audible` using the instrumentation above
     plus one-time output latency calibration (or phone/second-mic recording);
   - store p50/p95 in a baseline JSON under `/var/lib/ai-chatbot/voice-benchmark/`.
2. Enable flags: `llm_stream=true`, `tts_streaming=true`; restart; run the same
   20 prompts x 2 repeats in quiet conditions.
3. Run 10 long multi-sentence answers; verify last sentence is fully spoken and
   `tts_completed.errors=[]`; listen/record for underrun/gaps.
4. Re-run `sudo voice-bench --label phase1-gate --repeats 3` (streaming
   first-token and piper numbers recorded).

**Pass:** streaming acoustic TTFA p95 <=75% of baseline p95 (>=25% faster);
direct-command path result latency unchanged; 10/10 full answers no dropped
last sentence/underrun; 0 TTS errors.

## 4. Gate 1D - Live Async Motor Behavior (Floor-Safe)

**Goal:** verify `motor_controller.py` generation timer and non-blocking ACK on
the actual robot with wheels on the floor, clear space.

Procedure (in clear floor area, ready to press K1):

1. Send via Unix socket:
   - `turn_left` 90 deg at speed 100: measure ACK time (must be <100 ms),
     `"async": true`, `motion.json` shows `turning_left`, stops after ~0.65 s.
   - `turn_left` 360 deg at requested speed 50: ACK <100 ms (no socket
     timeout); with `MIN_MOTOR_THRESHOLD=60` the controller clamps effective
     speed to 60, so expected stop is ~4.33 s (4 * 0.65 * 100/60).
   - Overlap: `move_forward` duration 0.5 s then immediately `turn_left` 90;
     old timer must not stop new turn; `stop` during motion stops immediately.
2. Repeat key cases 10-20 times; verify obstacle avoidance still triggers
   while moving forward and explore mode remains functional.
3. Finish with `sudo bash scripts-helpers/verify-robot.sh --with-motion`.

**Pass:** ACK <100 ms; 360@50% completes without timeout; 20/20 stop/overlap
cases clean; obstacle/explore regression pass; no unexpected motion after
timers.

## 5. Gate 1E - Natural Response Rubric and Fillers

**Goal:** measure spoken naturalness objectively enough for a regression gate.

Procedure:

1. Create/run 30 fixed turns covering: time/date/volume/motor/stop/camera/
   distance, 10 chat questions, 5 compound/repaired phrasings, 5 error/fallback
   cases.
2. Score each spoken answer with rubric: no markdown/raw tool strings/URLs,
   <=2 sentences default, answer first, no hallucinated action, natural opening.
3. Fillers: run 10 slow LLM/tool requests; verify
   `filler_started - routing_started >= 1200 ms` and fillers are interrupted by
   K1/final TTS.
4. Track model-quality failures separately (Phase 1 observed a refusal on
   "two short fun facts about space"); tune prompt/few-shot if score <95%.

**Pass:** 100% no raw tool strings/markdown; >=95% style rubric; 10/10 filler
delay >=1.2 s and cancellable; existing command success unchanged.

## 6. Gate 1F - Immediate Speech, Pre-Roll, Filtered Decimation, Chime Modes

**Goal:** verify first-word capture and quantified CPU overhead.

Procedure:

1. 20 trials: wake word then command starting immediately after chime; check
   transcript includes first word. Repeat 10 trials with K1 held before speech
   (pre-roll check).
2. 10 trials each: `wake_chime_mode=blocking`, `async`, `off`; verify wake
   detection works and no extra false wake triggers.
3. CPU overhead: measure idle wake loop CPU% (`ps -o %cpu` / `pidstat`) for
   5 min with legacy slicing vs filtered decimation; record CPU% and wake
   inference p50/p95.

**Pass:** 20/20 immediate-speech first word, 10/10 K1 pre-roll first word;
no new wake false-trigger regression; measured CPU increase documented and
accepted (target <=5% single core; if higher, tune filter).

## 7. Gate Soak - 60-Minute Mixed Load + Noisy Household

**Goal:** prove stability and quantify memory growth/false wake behavior.

Procedure:

1. Ensure room normal household conditions (separate quiet run optional).
2. Start sampler (every 10 s for 60 min):
   `timestamp,temp_c,freq_mhz,throttled,llama_rss_mb,mem_available_mb,swap_free_mb,ai_chatbot_rss_mb`
   to `/var/lib/ai-chatbot/voice-benchmark/soak-<date>.csv`.
3. During 60 min run 20 voice turns, 10 follow-up turns, 10 TTS responses,
   K1 cancel 5 times, async motor commands on floor (or desk-safe stop calls),
   and leave idle otherwise like normal daily use.
4. Count `wake_word_detected` events without user intent; report per hour in
   quiet vs noisy. Confirm `pytest`, `verify-robot.sh`, systemd restart count.

**Pass:** 0 OOM, 0 unexpected service restarts, no monotonic memory leak after
warmup (RSS growth <=10% or <=150 MiB over final 45 min; `MemAvailable` stays
>=300 MiB; swap use growth <=50 MiB), no sustained thermal throttle
(`throttled=0x0` or no sustained freq cap), false-wake count documented with
threshold recommendation. If `llama-server` RSS growth is unbounded, record as
a separate issue/fix before sign-off.

## 8. Sign-off and Commit

1. Append measured results to `docs/results/VOICE_PHASE1_RESULTS.md` and update gate
   table statuses.
2. Run `pytest -q`, `py_compile`, `bash -n`, Pi `verify-robot.sh`, `git diff
   --check`.
3. Commit only after all gates pass or explicitly documented/deferred with
   feature flag off; commit message meaningful <=10 lines per AGENTS.md.
