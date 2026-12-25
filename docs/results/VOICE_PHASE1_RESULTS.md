# Voice Pipeline Phase 1 Results

Status: **implementation complete and deployed; all Phase 1 gates passed (including 60-min noisy-household soak, live floor motor gate, true human-speech corpus, and phone acoustic calibration); ready for commit** (see gate table).
Date: 2026-12-24.

Architecture/flow diagrams: [VOICE_ARCHITECTURE.md](../VOICE_ARCHITECTURE.md)
Gate closure runbook: [VOICE_PHASE1_GATE_CLOSURE.md](VOICE_PHASE1_GATE_CLOSURE.md)
Repeatable gate harnesses: [tools/phase1-gates/README.md](../../tools/phase1-gates/README.md)

## 1. Implemented

- **Follow-up listening (`[conversation]`)**
  - Opens a `FOLLOW_UP` window (default **5.0 s**, `post_tts_listen_delay=0.4 s`) after every spoken reply, without wake word.
  - After each follow-up answer the next window opens again (continuous conversation) until silence timeout or exit phrase (`that's all | thank you | stop listening` -> "Okay." and return to wake listening).
  - Skipped while motion/explore/vision motion is active so stop controls remain active.
  - QML face treats `follow_up` as listening; `state.json` exposes the state.
- **Streaming LLM and TTS**
  - New `python/tts_stream.py`: `SentenceChunker` (sentence + clause splitting, max chunk size) and `TTSStreamer` (prefetch Piper synthesis per sentence while previous sentence plays via `aplay`).
  - `ai-chatbot.py` streams local `llama-server` SSE tokens (`_llamacpp_chat_stream`) into sentence-chunked Piper TTS for regular chat.
  - Cancellation kills process groups for active `piper`/`aplay`, clears queues, and records only completed spoken sentences in conversation history.
  - Legacy `speak` subprocess path remains behind `[streaming] tts_streaming=false` / `llm_stream=false` for rollback/tests.
- **Unified cancellation**
  - K1 while `TRANSCRIBING`/`ANSWERING`/`SPEAKING` calls `_cancel_current_turn()` (turn cancel event, filler stop, TTS streamer cancel, turn outcome `cancelled`) then starts fresh K1 recording.
  - `STOP_MOTION` / emergency stop cancels active work too.
  - Turn-ID guards prevent interrupted old workers from mutating a newer turn/state or ending the new turn.
- **Non-blocking actions**
  - `motor_controller.py` socket timed moves/turns return immediately with `"async": true`; generation-checked timer threads stop after requested duration; `stop()`, new motion, avoidance, and explore invalidate older generations.
  - Tool responses naturalized (e.g. "Okay, moving forward for 2 seconds.").
- **Natural response layer**
  - Production prompt updated to friendly spoken Jarvis persona (at most two short spoken sentences total, answer first, plain speech, no markdown/lists/links/emojis/extra questions or closing offers); setup migration replaces only known old default prompts.
  - Spoken-text sanitizer normalizes NFC, strips non-ASCII symbols/emojis, and collapses whitespace across streaming deltas, non-streaming chat, vision descriptions, tool/direct responses, and final `speak_answer`.
  - Setup config migration aligns legacy `wake_word.threshold=0.3`, `audio_auto_gain=15`, and `audio_noise_suppression=2` defaults with the verified Phase 1 baseline (`0.5`, `0`, `0`) and installs `vm.swappiness=10`.
  - `services/llama-server.service` sets `--cache-ram 0` (and drops `--cache-reuse 256`) to prevent llama.cpp 1.2.0-dev prompt-cache RSS growth (fix verified in soak run 4).
  - Tool/direct status strings naturalized before TTS/history; clarification fallback rewritten.
- **Audio hygiene**
  - Wake loop uses filtered `scipy.signal.decimate` 48 kHz -> 16 kHz instead of raw `[::3]`.
  - K1 recordings prepend `pre_roll_seconds=0.3` from the ring buffer; barge-in clears ring buffer first to avoid capturing TTS tail.
  - `[conversation] wake_chime_mode` supports `blocking` (default), `async`, `off`.
- **Voice bench**
  - `voice-bench` now also measures streaming SSE first-token/total latency (`llm_stream`).

## 2. Verification and Measurements

Environment: Raspberry Pi 5 Model B Rev 1.1 (4 GB), Debian 13 Trixie, kernel `6.18.65+rpt-rpi-2712`, USB Audio card 0 mic/speakers, pinned `llama-server` Qwen3.5-0.8B + mmproj.

### Automated checks

- Local `pytest`: **109 passed** (4.11 s); `py_compile` and `bash -n` passed; `git diff --check` clean.
- Pi live verification after deploy: **PASS=17 WARN=0 FAIL=0** (all services active, IPC/socket schemas valid, camera valid, llama-server health/text/tool/vision SLA passed: `text=0.20s tool=2.64s vision=7.41s`).
- Deployed artifact hashes match local repo for `ai-chatbot.py`, `tts_stream.py`, `motor_controller.py`, `system_tools.py`.

### Phase 1 benchmark (`phase1-bench`, repeats=3, skip-asr/skip-wake)

Conditions: temp 48.5 C, 2400 MHz, `throttled=false`, `MemAvailable` 1433 MiB, `llama-server` RSS 2365.8 MiB.

| Component | Metric | Result |
|---|---|---:|
| LLM non-stream chat (9 samples) | p50 / p95 | 3043.39 / 3712.40 ms |
| **LLM streaming chat (9 samples)** | **first token p50 / p95** | **129.79 / 374.52 ms** |
| | total p50 / p95 | 2656.76 / 3456.18 ms |
| LLM non-stream tool (6 samples) | p50 / p95 | 2992.29 / 4506.77 ms |
| Piper batch synthesis (15 samples) | p50 / p95 | 738.93 / 786.51 ms |
| | RTF p50 / p95 | 0.3159 / 0.3778 |

### Controlled streaming bot run on Pi (llama + real TTS, service stopped)

- Direct **time** command: `direct_command_completed` 1.17 ms, TTS first audio **596 ms**, full audio/turn 2389 ms.
- Chat "What is the capital of Egypt?": first token **672 ms**, TTS first audio **1867 ms**, turn total 4018 ms.
- Longer 2-sentence chat: first token **1035 ms**, TTS first audio **2245 ms**, turn total 13145 ms.

`first_audio` is measured from TTSStreamer creation (`aplay` spawn); for chat it includes waiting for the LLM stream to yield the first sentence. Phase 0 had no acoustic speech-end-to-first-audible baseline; component proxy vs Phase 0 full-response (p50 ~1.8-2.0 s) + batch TTS (~0.73 s) is ~2.5-2.7 s before audio. The formal acoustic p95 >=25% gate was later closed by the phone output-latency calibration and acoustic TTFA comparison below (p95 improvement 46.5%).

### Live follow-up / cancellation checks

- Wake phrase via speaker ("Hey Jarvis") detected (`score=0.985`), time command transcribed correctly.
- Follow-up window opened **~0.4 s** after `Finished speaking` (`13:06:36` -> `13:06:37`), no-speech timeout fired **5.0 s** later (`13:06:37` -> `13:06:42`).
- Demo sequence succeeded end-to-end: wake -> "what time is it" -> follow-up window -> "what is the date today" accepted without wake word -> second follow-up window -> "that's all" exit phrase detected -> "Okay." -> final state `wake_listening`.
- K1 barge-in via socket while state `speaking`: `START_RECORDING` returned `OK` in **4.52 ms**, state switched to `listening`, no leftover `piper`/`aplay` processes.
- Telemetry: 0 malformed lines; events include `follow_up_started`, `follow_up_timeout`, `follow_up_exit`, `llm_first_delta`, `tts_completed.first_audio_ms`, `tts_cancelled`, `turn_cancelled`.
- Async motor unit test: 360° turn at 50% (previously 5.2 s blocking/socket timeout risk) returns from `handle_command` in **<0.25 s** with `async: true`; newer command/stop invalidates old timer.

### Controlled desk-safe gate runs (Pi, `ai-chatbot` service stopped for deterministic fixtures)

Reports live in `/var/lib/ai-chatbot/voice-benchmark/` on the Pi:

| Gate | Result | Evidence |
|---|---|---|
| **1A Follow-up** | Acceptance **20/20** without wake word; exit **20/20**; timeout/tail **10/10**; timeout p50 **5044.55 ms**, p95 **5077.74 ms** (5005.40-5077.74 ms); **0** TTS-tail false transcriptions | `phase1-1a-followup-20261224T133840Z.json` |
| **1B Cancellation** | **20/20** clean state + new turn; command p50/p95 **4.25/5.22 ms**; state switch **4.61/5.64 ms**; cancel event **1.10/1.16 ms**; **0** orphan trials, **0** bad final states | `phase1-1b-cancel-20261224T131737Z.json` |
| **1C Streaming A/B** | 20 trials/mode; TTFA p50 **1855.32 -> 1431.14 ms** (**22.9%** faster), p95 **2844.33 -> 1496.28 ms** (**47.4%** faster); total p95 **9203.79 -> 7678.56 ms**; **0** TTS error trials both modes | `phase1-1c-ab-20261224T131443Z.json` |
| **1E Rubric + fillers** | **34/35 (97.1%)** style rubric with latest production prompt; **0** raw tool/markdown failures; fillers triggered **10/10** at **1501.3-1505.9 ms** (p50 1501.93 ms), all 10 stopped cleanly | `phase1-1e-rubric-20261224T141052Z.json` |
| **1F Audio hygiene** | Immediate speech **20/20**; K1 pre-roll **10/10**; chime modes blocking/async/off **10/10 each** with **0** extra detections; filtered decimation overhead **1.498 ms/chunk = 1.872%** of one core (target <=5%) | `phase1-1f-hygiene-20261224T135150Z.json`, `phase1-1f-chime-cpu-20261224T135527Z.json`, `phase1-1f-chime-retest-20261224T140114Z.json` |

Notes on 1E: the first two runs exposed emojis and appended closing questions from the 0.8B model (91.4%, then 94.3%). Fixes were the spoken-text sanitizer and tightened prompt; the final run passed at 97.1% with one remaining 3-sentence friendly greeting (`"Hello! I'm Jarvis... How can I assist you today?"`). Model-quality refusals like the earlier "two fun facts about space" are tracked separately.

### 60-minute soak and wake-word threshold (2026-12-24)

- Wake-word threshold decision: **`[wake_word] threshold = 0.5`**. Previous Pi config was 0.3 (template already 0.5); earlier noisy baseline at 0.3 produced 4 false wake triggers in 2.5 min. Pi config was changed to 0.5 (backup `/etc/ai-chatbot/config.ini.bak-threshold-0.3`) and restarted before the soak. Setup step 08 now migrates old configs with `wake_word.threshold = 0.3` to the repo default `0.5`, so this is reproducible from the repo.
- Soak run: `/var/lib/ai-chatbot/voice-benchmark/phase1-soak-20261224T145045Z.json` + `soak-20261224T145045Z.csv`; 3601 s, 360 samples every 10 s, quiet room.
- Workload: **25/25** scripted K1/socket-path actions succeeded (10 follow-up turn pairs, 10 direct turns, 5 K1-equivalent cancellations including during streaming). No action errors.
- Wake word: **0 `wake_word_detected` events** across the full hour at threshold 0.5.
- Stability: **0** OOM lines, **0** service restarts (`ai-chatbot`, `llama-server`), **0** thermal-throttle samples (`throttled=0x0`), temp **39.7-45.2 C**, `MemAvailable` **993-1402 MiB** (min 993 >= 300), `ai_chatbot` RSS stable after 15 min (**398.9 -> 397.7 MiB**, max +13.6 MiB), `llama-server` RSS **2482.4 -> 2188.4 MiB** (max after 15 min 2458.7 -> end 2188.4, -270.3 MiB).
- **Failed criterion (fix applied and verified in fourth run below):** zram swap use grew **14 -> 403 MiB** (**+389 MiB**, gate requires <=50 MiB). At end `llama-server` held **380,768 kB VmSwap**; its RSS fell by ~294 MiB while swap grew, so this is cold anonymous page reclaim to zram (MGLRU enabled, `vm.swappiness=60`), not an unbounded RSS leak. Total llama RSS+swap still rose ~87 MiB over the hour. Do not lower the gate. Approved fix: `configs/sysctl-ai-robot.conf` installed as `/etc/sysctl.d/99-ai-robot.conf` (`vm.swappiness=10`) via setup step 08 and verified active on Pi; retest gave **0 MiB** swap growth.
- **Noisy-household condition not captured in run 1:** this run was a quiet room. The laptop mic recording (below) shows only sporadic ambient transients, not sustained household noise. Noisy-household false-wake evidence was collected in run 4 below (TV/people active, 0 false wakes).

### Second 60-minute soak with `vm.swappiness=10` + living-room noise (invalid workload: silent mic)

- Run: `/var/lib/ai-chatbot/voice-benchmark/phase1-soak-20261224T160858Z.json` + `soak-20261224T160858Z.csv`; 3600.3 s, 360 samples, living room TV on with people talking/moving, threshold 0.5, `vm.swappiness=10`, clean swap baseline (0 MiB used) after restarting `llama-server`/`ai-chatbot`.
- Memory/thermal result passed: swap use growth **0 MiB** (2047 MiB free throughout), `MemAvailable` **2279-2333 MiB**, `llama-server` RSS **1598.2 MiB constant** after 15 min, `ai-chatbot` RSS max 348.5 MiB, 0 OOM, 0 restarts, 0 throttle samples, temp **40.2-45.2 C**. Note `llama-server` was not exercised by successful chat turns (see below), so this validates idle/swap behavior only; full-workload soak was performed in the third/fourth runs below.
- **Invalid action workload:** all 25/25 scripted actions failed with `RuntimeError: ... state=wake_listening`; metrics show every turn recorded **1-2 s** of audio but ended `transcription_empty`/`no_speech`. Direct loopback test (`arecord -D plughw:0,0` for 2 s while playing `time.wav` via `aplay`) measured mic RMS **4.0/32768** (peak 26) vs **3.9/32768** ambient, i.e. USB audio capture was effectively silent even with robot speaker playback; mixer shows Mic Capture 30 [86%] on and USB C-Media adapter enumerated. Wake count **0** is therefore not valid noisy-household false-wake evidence.
- Next action: check/reseat robot microphone and speaker/USB audio adapter connections; re-run a short loopback/mic sanity test, then repeat the full 60-minute noisy-household soak.

### Third 60-minute soak (mic fixed, living-room noise) - RSS gate failed due llama-server prompt cache

- Run: `/var/lib/ai-chatbot/voice-benchmark/phase1-soak-20261224T171556Z.json` + `soak-20261224T171556Z.csv`; 3600.5 s, 360 samples, living room TV on with people talking/moving, threshold 0.5, `vm.swappiness=10`.
- Workload: **25/25** actions passed (10 follow-up, 10 direct, 5 K1-equivalent cancels); 63 turns recorded, 55 transcribed, 50 TTS completed, 5 turn cancellations; 8 LLM requests (5 chat actions + 3 noisy exit-phrase misrecognitions fell through to chat; 17/20 follow-ups exited by phrase, remaining returned via timeout). **0 `wake_word_detected` events** over the hour in noisy household conditions at threshold 0.5.
- Stability: **0** OOM, **0** service restarts, **0** throttle samples, temp **40.8-46.3 C**, `MemAvailable` **1554-2177 MiB** (min 1554 >= 300), swap growth **0 MiB** (2047 MiB free throughout), `ai_chatbot` RSS max 420.2 MiB.
- **Failed criterion:** `llama-server` RSS grew **+389.9 MiB after 15 min** (1832.5 -> 2222.4 MiB, +21.3%, >10%/150 MiB limit). Timeline showed exact **+78.0 MiB steps per LLM request** (1657 -> 2222 MiB across 8 requests) and plateauing after the last request (0 growth last 15 min). Follow-up diagnostic: 12 extra chat requests grew RSS **+38.7 MiB/request** (2222 -> 2681 MiB); isolated tests showed `--cache-ram 0` stops growth completely (**+24 MiB first request, then flat over 4 requests**, RSS 1462 MiB stable), while `--ctx-checkpoints 0` only halved growth and `--no-cache-prompt`/`--no-cache-idle-slots` did not fix it. Root cause: llama.cpp 1.2.0-dev prompt cache retaining per-request states (`--cache-ram` default 8192 MiB) on the 4 GB Pi.
- Fix applied in repo: `services/llama-server.service` now passes `--cache-ram 0` and drops `--cache-reuse 256`; deployed via setup step 08 and verified in the fourth run below.

### Fourth 60-minute soak (fixed llama-server, mic working, living-room noise) - PASS

- Run: `/var/lib/ai-chatbot/voice-benchmark/phase1-soak-20261224T182110Z.json` + `soak-20261224T182110Z.csv`; 3600.1 s, 360 samples, living room TV on with people talking/moving, threshold 0.5, `vm.swappiness=10`, `--cache-ram 0`.
- Workload: **25/25** actions passed (10 follow-up, 10 direct, 5 K1-equivalent cancellations). Telemetry: 30 follow-up windows, **20/20 follow-up exits** recognized (all returned cleanly), 5 LLM requests (one per chat action), 50 TTS completions, 5 cancellations, 0 action errors.
- False wake: **0 `wake_word_detected` events** across the full hour in noisy household conditions at threshold 0.5.
- Stability: **0** OOM, **0** service restarts, **0** throttle samples, temp **40.8-46.9 C**, `MemAvailable` **2147-2275 MiB** (min 2147 >= 300), swap growth **0 MiB** (2047 MiB free throughout), `ai_chatbot` RSS max 416.8 MiB.
- Memory leak fix verified under full load: `llama-server` RSS **1512.9 -> 1554.5 MiB** across the hour; after 15-min warmup **1554.4 -> 1554.5 MiB (+0.1 MiB, 0.0%)** vs <=150 MiB/10% gate.
- Script result: `overall_pass: true` with all six passes true (no OOM, no restart, MemAvailable >= 300, swap growth <= 50 MiB, no throttle, RSS growth within limit). Soak/noisy-household false-wake gate **closed**.

### Laptop-mic acoustic cross-check (final ~21.6 min of soak)

- Recording: 16 kHz mono WAV, 1299.82 s (`15:30:33-15:52:13 UTC`); aligned to Pi telemetry by NTP UTC timestamps; 15/15 robot TTS outputs in the recording window were detected.
- Laptop built-in mic quality was poor: **91.1%** of raw idle energy was below 150 Hz (rumble/DC), and **median 27%** of samples in robot speech were clipped at full scale. After a 150 Hz high-pass and excluding the laptop rumble, acoustic onset/offset timing was usable.
- Acoustic onset vs telemetry `tts_first_audio`: **median +72.9 ms** (range **55.7-89.1 ms**); after fitting a **-60.9 ppm** recording-clock drift, intercept **+90.2 ms** with residual std **3.4 ms** (max 10.6 ms). Acoustic speech end occurs **189-358 ms before** telemetry `tts_completed` (median 280 ms, consistent with Piper trailing silence/drain); all 15 acoustic segments were present and continuous (no dropped output).
- Ambient transients during 764.7 s idle: 32 short events totaling 4.42 s (0.58% of idle), no sustained noise; combined with 0 wake detections confirms no false wake under light ambient activity, but not the formal noisy-household gate. Report: `phase1-soak-20261224T145045Z-acoustic.json` on Pi.
- The built-in laptop mic is not suitable for fine acoustic gates (clipping/rumble). For human WER/acoustic calibration, use a phone/second mic or lower the laptop capture gain.

### Floor gate 1D results (clear floor, batteries connected)

- **Async single trials** (`phase1-1d-async-20261224T193701Z.json`):
  - `turn_left` 90 deg @ speed 100: ACK **8.09 ms**, `async: true`, `motion.json` showed `turning_left`, stopped after **664.46 ms**.
  - `turn_left` 360 deg @ requested speed 50: ACK **8.24 ms**, `async: true`, `motion.json` showed `turning_left`, stopped after **4351.12 ms** with no socket timeout. Controller clamps requested 50% to `MIN_MOTOR_THRESHOLD=60`, so calibrated expected duration is **4333.3 ms** (the earlier runbook ~5.2 s estimate assumed unclamped 50%).
- **Overlap/stop repeats**: overlap forward-0.5s-then-immediate-turn 90 deg **10/10** clean (old timer did not stop new turn; turn ACK p50 **8.24 ms**, max **9.14 ms**); stop-during-motion **10/10** clean (stop ACK p50 **8.33 ms**, max **9.75 ms**; remains stopped; **20/20** total). Final `motion.json` `stopped`, no motion after timers.
- **Obstacle/explore regression** (`phase1-1d-obstacle-20261224T193634Z.json`): explore start/stop passed (ACK ~8 ms, `exploring` -> `stopped`, `explore_mode` cleared); approaching obstacle while moving forward triggered real avoidance at left obstacle (~46 cm -> threshold 20 cm): `moving_forward` -> stopped/obstacle-left -> `moving_backward` (~1.0 s) -> `turning_right` (~0.65 s) -> stopped; final sensors clear, `avoidance_in_progress=false`, `explore_mode=false`, final motion stopped.
- **`verify-robot.sh --with-motion`**: **PASS=18 WARN=0 FAIL=0** after fixing an async polling race in the test script (`scripts-helpers/verify-robot.sh` now waits up to 0.2 s for a 10 ms poll to observe the immediate async motion state before sending stop; recorded/deployed from repo). Earlier runs failed only that harness race (`No motion update observed`) while explore/telemetry showed motion worked.

### Human-speech corpus (true human WER, 2026-12-24)

- Recorded **30/30** real human utterances on the robot USB mic via `scripts-helpers/record-human-corpus` (repo helper installed to `/usr/local/bin/record-human-corpus`) into `/var/lib/ai-chatbot/voice-corpus/<id>.wav` (16 kHz mono, 3.2 s each; levels RMS 167-403, peaks 1762-4768, no clipping).
- Ran `sudo voice-bench --label phase1-human --repeats 1 --skip-llm --skip-tts --skip-wake`; report `/var/lib/ai-chatbot/voice-benchmark/phase1-human-20261224T194813Z.json`.
- Results: **30/30** recorded source (not synthetic), VOSK **WER mean 0.235 (23.5%)**, router category accuracy **21/30 (70.0%)**, ASR latency p50/p95 **793.31/993.04 ms** (max 1007.11 ms). Synthetic smoke baseline had router accuracy 75/90 (83.3%); human errors include `halt` -> `oh`, `power off` -> `mauer off`, `go forward` -> `go food`, `find my phone` -> `fine my phone`, etc. These are true human-speech baseline results (VOSK small model quality), not a pass/fail threshold; Phase 1 keeps the pinned model.

### Phone/second-mic acoustic calibration (2026-12-24)

- Phone recording: `~/Downloads/robot_phone_recording.m4a` (HE-AAC, 48 kHz stereo, 390.66 s) converted to 16 kHz mono WAV for analysis; raw phone file stays outside the repo. Scripted session: 20 valid physical-K1 barge-in trials (plus 2 retried attempts: one early press during ANSWERING, one no-interrupt; not counted). Evidence JSON: `/var/lib/ai-chatbot/voice-benchmark/phase1-acoustic-phone-20261224.json`.
- **Phone-to-Pi alignment:** matched the K1 release-click acoustic transient to the Pi `recording_stopped` telemetry timestamp across trials; **19/20** trials agreed within **+/-7 ms** median-offset residual (one click-detection outlier excluded from median). Alignment uncertainty includes button release/detection/handler latency (~<=15 ms).
- **Output pipeline latency calibration** (aplay/first-audio telemetry -> audible onset; `-40 dBFS` onset threshold): 20 trials, **p50 30.1 ms**, **p95 56.5 ms**, range **8.4-59.7 ms**.
- **K1 acoustic silence latency** (reference `cancel_start = turn_cancel_completed.ts - latency_ms/1000`; last audible frame above `-45 dBFS` after cancel; negative values clamped to 0 when already silent): 20 trials, **p50 58.0 ms**, **p95 137.9 ms**, **max 139.8 ms** vs target **<=200 ms** -> **PASS** (raw unclamped range -26.3 to 139.8 ms; ~15 ms alignment uncertainty still leaves p95 well under 200 ms).
- **Acoustic TTFA A/B (Gate 1C)** using existing 20-trial/mode instrumentation (`ttfa_mono_ms`) plus conservative calibrated output latency **+56.5 ms** (p95):
  - Non-stream baseline: acoustic p50 **1911.82 ms**, p95 **2900.83 ms**.
  - Streaming LLM+TTS: acoustic p50 **1487.64 ms**, p95 **1552.78 ms**.
  - p95 improvement **46.5%** (target >=25%; p50 improvement 22.2%); 0 TTS error trials in both modes -> **PASS**.

### Stuck-listening / recording-watchdog hardening (2026-12-25)

- **Incident observed on Pi:** wake word fired at 10:40:09, entered `listening` for
  a wake-word recording, but no speech/VAD/max-time log followed; at 10:40:30
  the watchdog logged `Recording stuck for 20.7s (source: wake_word) - forcing
  cleanup`. The old watchdog only cleared `is_recording`/`recording_source`,
  leaving `state=listening`, `qa-display LISTENING`, and `is_recording=false`;
  K1 `START_RECORDING`/`STOP_RECORDING` were then ignored because stale
  `LISTENING` was not an allowed start state. Restarting `ai-chatbot` restored
  `wake_listening`.
- **Fix:**
  - Wake loop now enforces max recording time before Silero VAD every cycle
    (so VAD errors/stalls cannot trap `LISTENING`); no-command/follow-up
    timeout and max-time paths log/metric as before.
  - Recording watchdog now polls every 2 s and fully recovers via
    `_cleanup_recording()` when a recording exceeds
    `max(15 s, recording_duration + 5 s)` or when `LISTENING`/`FOLLOW_UP`/
    `WAKE_DETECTED` persists without active recording for 5 s. Recovery emits
    `recording_watchdog_recovery`, `recording_discarded`, and
    `turn_ended(outcome=discarded)`, clears QA/VAD/audio/turn fields, applies
    2 s cooldown, and sets `wake_listening` (or `idle` when wake word disabled).
  - `_cleanup_recording()` clears `recording_start_time`, `current_audio_file`,
    `speech_started`, `last_speech_time`, and `wake_word_paused` in addition
    to existing fields.
  - K1 `START_RECORDING` accepts a stale `LISTENING` state without an active
    recording to recover immediately.
- **Validation:** 3 new unit tests cover full stuck-recording watchdog cleanup,
  stale `LISTENING` without recording recovery, and K1 stale-state recovery;
  full local suite **201 passed**; Ruff/`py_compile`/`git diff --check` passed;
  privacy scan 0 hits. Deployed via `deploy-to-rpi.sh` + step 08, restarted
  `ai-chatbot`, installed code confirmed (`BASE_STUCK_THRESHOLD`,
  `recording_watchdog_recovery`), state `wake_listening`, all 8 services
  active, `verify-robot.sh` **PASS=17 WARN=0 FAIL=0**. Manual audio-stall
  reproduction on live hardware remains a user-facing check; recovery paths
  are unit-tested and K1/watchdog code is deployed.

## 3. Formal Gate Status

| Gate | Status |
|---|---|
| 1A Follow-up after every reply 5 s, exit phrases, no wake word | **Passed controlled gate**: 20/20 acceptance, 20/20 exit, 10/10 timeout/tail, 0 tail false transcriptions. |
| 1B Unified cancellation, no orphans, state clean | **Passed controlled + acoustic gate**: 20/20 clean state/new turn, 0 orphans, state switch p95 5.64 ms; 20 physical-K1 phone trials acoustic silence p50 **58.0 ms**, p95 **137.9 ms**, max 139.8 ms (<=200 ms). |
| 1C Streaming LLM/TTS, no underrun/dropped last sentence | **Passed controlled + acoustic A/B**: server TTFA p95 improved 47.4%; with calibrated output latency (+56.5 ms) acoustic TTFA p95 **2900.83 -> 1552.78 ms** (**46.5%** faster, >=25% target); 0 TTS errors. |
| 1D Non-blocking motor actions | **Passed live floor gate**: 90 deg ACK 8.09 ms (stop 664 ms); 360 deg@50% ACK 8.24 ms (stop 4351 ms, no timeout); overlap/stop **20/20** clean; obstacle avoidance + explore regression passed; `verify-robot.sh --with-motion` **PASS=18 WARN=0 FAIL=0**. |
| 1E Natural responses/fillers | **Passed controlled gate**: 34/35 (97.1%) style rubric, 0 raw tool/markdown, fillers 10/10 at 1501-1506 ms and cleanly stopped. |
| 1F Pre-roll, filtered decimation, chime modes | **Passed controlled gate**: 20/20 immediate speech, 10/10 pre-roll, chime modes 10/10 each with 0 extra detections, decimation CPU +1.872%. |
| 60-minute soak / noisy household false wake gate | **Passed** on fourth run (living-room TV/people noise, threshold 0.5, `vm.swappiness=10`, `--cache-ram 0`): 25/25 actions, 20/20 exits, 0 false wakes, 0 OOM/restarts/throttle, swap growth 0 MiB, `MemAvailable` min 2147 MiB, `llama-server` RSS growth after 15 min **+0.1 MiB (0.0%)**. Earlier failed/invalid runs documented above. |
| Commit | **Ready** - all Phase 1 gates passed; not committed yet (explicit approval required). |

## 4. Rollback Flags

Set and restart `ai-chatbot`:

```ini
[conversation]
follow_up_enabled = false

[streaming]
llm_stream = false
tts_streaming = false
```
