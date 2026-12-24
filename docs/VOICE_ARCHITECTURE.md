# Shatrox Voice Pipeline Architecture (Phase 1)

This document is the source of truth for the runtime voice flow after Phase 0
(telemetry/baseline) and Phase 1 (follow-up, streaming LLM -> Piper, unified
cancellation, non-blocking actions, audio hygiene). It complements the code in
`python/ai-chatbot.py`, `python/tts_stream.py`, `python/motor_controller.py`,
`python/voice_metrics.py`, and `qml/shatrox-display.qml`.

Related docs:
- [VOICE_PHASE0_BASELINE.md](VOICE_PHASE0_BASELINE.md) - measured pre-Phase-1 baseline
- [VOICE_PHASE1_RESULTS.md](VOICE_PHASE1_RESULTS.md) - Phase 1 measured results, evidence, and passed gate status
- [VOICE_PHASE1_GATE_CLOSURE.md](VOICE_PHASE1_GATE_CLOSURE.md) - gate-closure runbook (all gates passed 2026-12-24)

## 1. Component / Process Overview

```mermaid
flowchart LR
    MIC["USB mic card 0<br/>48 kHz mono PCM"]
    WAKE["wake_word_loop<br/>filtered 48k -> 16k<br/>OpenWakeWord + Silero VAD"]
    ASR["VOSK ASR<br/>batch WAV -> text"]
    ROUTER["AIChatBot router<br/>Stage 1 regex / Stage 2 LLM tools"]
    LLM["llama-server :8080<br/>Qwen3.5-0.8B + mmproj<br/>non-stream + SSE stream"]
    CHUNK["SentenceChunker<br/>sentence / clause chunks"]
    TTS["TTSStreamer<br/>piper synth prefetch<br/>aplay process groups<br/>spoken ledger"]
    SPK["USB speaker card 0"]
    ACT["Action layer<br/>system_tools + motor_controller<br/>generation-checked async motion"]
    QML["QML Tactile Amber face<br/>state.json / motion.json"]
    MET["VoiceMetrics<br/>/var/log/robot-voice-metrics.jsonl"]
    CFG["/etc/ai-chatbot/config.ini<br/>[conversation] [streaming] [telemetry]"]

    MIC --> WAKE
    WAKE --> ASR
    ASR --> ROUTER
    ROUTER -->|"direct commands"| ACT
    ROUTER -->|"chat / tools"| LLM
    LLM -->|"SSE deltas"| CHUNK
    CHUNK --> TTS
    ROUTER -->|"direct reply text"| TTS
    TTS --> SPK
    ACT --> QML
    WAKE --> QML
    ROUTER --> QML
    WAKE --> MET
    ROUTER --> MET
    TTS --> MET
    ACT --> MET
    CFG -.-> ROUTER
    CFG -.-> WAKE
    CFG -.-> TTS
```

Key processes:

| Process / file | Owns | Notes |
|---|---|---|
| `ai-chatbot.py` | Audio stream, wake loop, recording, ASR, router, turn state, cancellation, follow-up | Single audio thread reads 48 kHz chunks; post-recording worker runs transcribe/route/LLM/TTS under `_processing_lock` |
| `tts_stream.py` | `SentenceChunker` and `TTSStreamer` synthesis/playback threads | Per-sentence Piper prefetch while previous sentence plays; process-group cancel; only fully played sentences enter history |
| `motor_controller.py` | PCA9685 motors, ultrasonic safety, motion JSON, motor Unix socket | Timed socket moves/turns ACK immediately (`async: true`); generation-checked stop timer |
| `system_tools.py` | Tool functions, command regex category detection, motor socket client | Naturalized response text before TTS; vision cancel events |
| `voice_metrics.py` | Privacy-aware JSONL telemetry and summarizer | `include_text=false` by default |
| `qml/shatrox-display.qml` | Robot face and Q&A drawer | Boots with the Rox app-icon badge (fades into the live face); `follow_up` renders as listening |

## 2. Turn State Machine

```mermaid
stateDiagram-v2
    [*] --> WAKE_LISTENING

    WAKE_LISTENING --> WAKE_DETECTED: wake word detected
    WAKE_LISTENING --> LISTENING: K1 START_RECORDING

    WAKE_DETECTED --> LISTENING: chime + VAD init
    LISTENING --> TRANSCRIBING: VAD silence / max time / K1 release
    FOLLOW_UP --> TRANSCRIBING: VAD speech end
    FOLLOW_UP --> WAKE_LISTENING: 5 s timeout / exit phrase
    FOLLOW_UP --> IDLE: exit phrase when wake word disabled

    WAKE_LISTENING --> FOLLOW_UP: timer after reply + 0.4 s

    TRANSCRIBING --> ANSWERING: transcription text
    TRANSCRIBING --> WAKE_LISTENING: empty ASR -> cooldown

    ANSWERING --> SPEAKING: TTSStreamer started
    ANSWERING --> CAMERA: camera command
    ANSWERING --> WAKE_LISTENING: no answer / error
    ANSWERING --> IDLE: no answer / error (wake disabled)

    SPEAKING --> WAKE_LISTENING: playback complete
    SPEAKING --> IDLE: playback complete (wake disabled)
    SPEAKING --> LISTENING: K1 barge-in cancel + new K1 turn
    SPEAKING --> WAKE_LISTENING: cancelled / emergency stop

    CAMERA --> ANSWERING: VLM analysis starts
    CAMERA --> WAKE_LISTENING: camera error

    ANSWERING --> LISTENING: K1 interrupt
    TRANSCRIBING --> WAKE_LISTENING: follow-up timeout / discard
```

State notes:

- `FOLLOW_UP` is a real `State` value (`follow_up` in `state.json`); QML maps it
  to the listening face. It is skipped when `is_motion_active()` is true so
  motion stop controls and voice safety remain active.
- Every turn has `turn_id`, `_turn_cancel_event`, and a `_turn_active` flag.
  Old workers compare `turn_id` and the cancel event before mutating display,
  history, or state.
- A follow-up turn is a new turn (`source=follow_up`), closed by
  `follow_up_timeout`, `follow_up_exit`, or a normal answer.

## 3. Wake -> Reply -> Follow-Up Sequence

```mermaid
sequenceDiagram
    actor U as User
    participant W as wake_word_loop
    participant B as AIChatBot
    participant L as llama-server
    participant T as TTSStreamer
    participant S as USB speaker
    participant M as VoiceMetrics

    U->>W: "Hey Jarvis"
    W->>B: wake_word_detected_handler(model, score)
    B->>M: wake_word_detected + turn_started
    B->>W: state WAKE_DETECTED -> LISTENING (VAD)
    U->>W: "what time is it"
    W->>W: VAD speech end (1.5 s silence)
    W->>B: stop_recording
    B->>M: recording_stopped
    B->>B: transcribe_audio (VOSK)
    B->>M: transcription_completed
    B->>B: answer_question -> Stage 1 direct TIME_COMMAND

    alt Regular chat (streaming enabled)
        B->>L: POST /v1/chat/completions stream=true
        loop SSE tokens
            L-->>B: delta content
            B->>B: SentenceChunker.feed(delta)
            B->>T: enqueue sentence/clause chunk
        end
        T->>T: piper prefetch thread + aplay playback thread
    else Direct command / tool result
        B->>B: naturalize result text
        B->>T: split_sentences -> enqueue all
        T->>T: piper prefetch + aplay playback
    end

    T-->>S: first audible chunk (aplay)
    B->>M: tts_completed(first_audio_ms)
    B->>B: turn_ended(outcome=spoken)
    B->>W: state WAKE_LISTENING
    B->>B: _schedule_follow_up(delay=0.4 s)

    Note over B,W: timer fires -> state FOLLOW_UP (new turn)
    W->>B: no wake word required
    U->>W: "what is the date today?"
    W->>B: stop_recording -> transcribe -> DATE_COMMAND
    B->>T: answer
    B->>B: _schedule_follow_up again

    U->>W: "that's all"
    W->>B: stop_recording -> transcribe -> _is_exit_phrase
    B->>T: speak "Okay." (allow_follow_up=False)
    B->>M: follow_up_exit + turn_ended
    B->>W: state WAKE_LISTENING
```

The production flags enabling this path are:

```ini
[conversation]
follow_up_enabled = true
follow_up_timeout = 5.0
post_tts_listen_delay = 0.4
exit_phrases = that's all | thank you | stop listening

[streaming]
llm_stream = true
tts_streaming = true
```

With `llm_stream=false` / `tts_streaming=false`, the legacy single-process
`speak` wrapper path is used (kept for rollback and tests).

## 4. Streaming TTS Pipeline and Cancellation

```mermaid
flowchart LR
    SSE["llama-server SSE deltas"] --> CH["SentenceChunker.feed()"]
    CH -->|sentence or clause| PEND["pending deque"]
    PEND --> SYN["TTSStreamSynth thread<br/>piper --model ... --output_file tmp.wav"]
    SYN --> READY["ready deque<br/>ordered (seq, text, wav)"]
    READY --> PLAY["TTSStreamPlay thread<br/>aplay -q -D dev tmp.wav"]
    PLAY --> OUT["USB speaker"]
    PLAY --> LEDGER["played ledger<br/>spoken_text() / spoken_sentences()"]
    CANCEL["turn cancel_event / streamer.cancel()"] -.->|SIGTERM/SIGKILL process group| SYN
    CANCEL -.->|SIGTERM/SIGKILL process group| PLAY
    CANCEL -.->|clear queues + delete temp WAVs| PEND
    CANCEL -.-> READY
```

Guarantees:

- Only sentences whose `aplay` process finished before cancellation are added
  to the spoken ledger and retained in conversation history.
- `TTSStreamer.cancel()` clears pending/ready queues, terminates active process
  groups, and wakes both threads; `wait()` joins and removes the temp directory.
- No shell interpolation of text: sentence text is passed over stdin to Piper.
- Temp WAV files live under `/run/ai-robot/recordings/tts-*` (`0750` runtime dir).

## 5. K1 Barge-In and Turn Cancellation

```mermaid
sequenceDiagram
    actor U as User
    participant S as Chatbot socket thread
    participant B as AIChatBot (turn N)
    participant T as TTSStreamer (turn N)
    participant W as Old PostRecordingWorker
    participant N as New turn N+1

    U->>S: K1 / START_RECORDING
    S->>B: handle_command("START_RECORDING")
    alt Motion active
        B->>B: _emergency_stop("K1 while moving")
        B-->>S: STOPPED
        S-->>U: STOPPED (motors/vision/explore cancelled)
    else Active transcribing / answering / speaking
        S->>B: _cancel_current_turn("k1_interrupt")
        B->>B: cancel_event.set(); _end_turn("cancelled")
        B->>T: streamer.cancel()
        T->>T: killpg(piper/aplay); clear queues
        S->>B: ring_buffer.clear() (avoid TTS tail)
        S->>B: start_recording(source="k1_button")
        B->>B: _begin_turn -> new turn_id N+1
        B->>B: state LISTENING, pre-roll 0.3 s appended
        Note over W: old worker notices cancelled event or<br/>turn_id mismatch and cannot mutate new state
    else Idle / wake listening / follow-up recording
        S->>B: start_recording() (takes over follow-up if needed)
        B->>N: new turn_id
    end
```

Cancellation decision flow:

```mermaid
flowchart TD
    K1["K1 START_RECORDING"] --> MO{"is_motion_active()?"}
    MO -->|yes| ES["_emergency_stop()<br/>stop motors + vision + explore<br/>STOPPED"]
    MO -->|no| BUSY{"state in TRANSCRIBING /<br/>ANSWERING / SPEAKING?"}
    BUSY -->|yes| CAN["_cancel_current_turn()<br/>cancel event + kill TTS + clear filler<br/>turn_ended=cancelled"]
    CAN --> CLR["ring_buffer.clear()"]
    CLR --> START
    BUSY -->|no| START["start_recording()<br/>new turn_id + 0.3s pre-roll"]
    START --> LIST["state LISTENING"]
```

## 6. Async Motor Commands

```mermaid
sequenceDiagram
    participant B as Chatbot / system_tools
    participant M as motor_controller
    participant G as Generation counter
    participant T as Timed stop thread

    B->>M: {"action":"turn_left","speed":50,"angle":360}
    M->>G: _next_motion_generation() -> N
    M->>M: set directions, motion.json=turning_left
    M-->>B: {"status":"ok","action":"turn_left","async":true}
    Note over B: immediate acknowledgement / TTS reply
    T->>T: sleep(duration ~4.33 s; speed clamped to MIN_MOTOR_THRESHOLD=60)
    T->>G: is current generation still N?
    alt still current
        T->>M: stop motors, motion.json=stopped
    else superseded by stop/new motion/avoidance/explore
        T->>T: ignore completion (old timer stale)
    end
    B->>M: {"action":"stop"}
    M->>G: generation++ (invalidates pending timer)
    M->>M: stop motors immediately
    M-->>B: {"status":"ok","action":"stop"}
```

Direct Python `move_forward()` / `turn_left()` methods remain blocking for
tests and `test-motors.sh`; only the Unix socket path is non-blocking.

## 7. Telemetry Flow

```mermaid
flowchart LR
    EV["VoiceMetrics.event()<br/>turn_id + ts + mono_ms"] --> SAN["_json_safe()<br/>strip text/secret fields unless include_text=true"]
    SAN --> CON["O_APPEND single-line JSONL<br/>thread lock"]
    CON --> FILE["/var/log/robot-voice-metrics.jsonl<br/>logrotate weekly"]
    FILE --> SUM["voice_metrics.py summarize<br/>counts + p50/p95/max"]
    SUM --> BENCH["voice-bench / gate reports"]
```

Event chain per turn:

`turn_started` -> `wake_word_detected` -> `recording_started` ->
`recording_stopped` -> `speech_end` -> `transcription_started/completed` ->
`route_selected` -> (`llm_request_started/completed` + `llm_first_delta` + `tool_*`)
-> `answer_generated` -> `tts_started` -> `tts_first_audio` ->
`tts_completed(first_audio_ms)` -> `turn_ended(outcome, resources)`.

Cancellation adds `turn_cancelled`, `tts_cancelled` (when active),
`llm_request_cancelled` or `answer_interrupted`, and `turn_cancel_completed`
(with cancellation latency); follow-up adds `follow_up_started`,
`follow_up_timeout`, `follow_up_exit`, `follow_up_skipped`; waiting audio adds
`filler_started`/`filler_finished`.

## 8. Module Ownership / Change Map

| Concern | Owner | Tests |
|---|---|---|
| Chat router / Stage 1 categories / tools | `python/system_tools.py` | `tests/unit/test_system_tools.py` |
| Turn state, follow-up, cancellation, LLM/VLM client, TTS integration | `python/ai-chatbot.py` | `tests/unit/test_chatbot_client.py`, `tests/e2e/test_chatbot_e2e.py`, `tests/unit/test_phase1_voice.py` |
| Sentence chunking, Piper prefetch, process-group cancel | `python/tts_stream.py` | `tests/unit/test_phase1_voice.py` |
| Async motor socket + generation timers | `python/motor_controller.py` | `tests/unit/test_motor_controller.py`, `tests/e2e/test_motor_e2e.py`, `tests/unit/test_phase1_voice.py` |
| Telemetry schema/privacy/summary | `python/voice_metrics.py` | `tests/unit/test_voice_metrics.py` |
| QML follow-up listening state | `qml/shatrox-display.qml` | `tests/unit/test_phase1_voice.py` config/QML contract test |
| Baseline/bench commands | `scripts-helpers/voice-bench`, `voice-bench-corpus.json` | smoke via Pi runs |
| Human corpus recording | `scripts-helpers/record-human-corpus` | `tests/unit/test_contracts.py` install-contract check |
| Install/config migration + sysctl | `scripts/08-install-services.sh`, `configs/sysctl-ai-robot.conf` | `tests/unit/test_contracts.py` |
| llama-server memory safety | `services/llama-server.service` (`--cache-ram 0`) | `tests/unit/test_contracts.py`, 60-min soak evidence |

## 9. Feature Flags and Rollback

| Flag | Production value | Off behavior |
|---|---|---|
| `[conversation] follow_up_enabled` | `true` | Legacy wake-word-only turn taking |
| `[conversation] wake_chime_mode` | `blocking` | `async` starts capture during chime; `off` silent |
| `[streaming] llm_stream` | `true` | Non-streaming `_llamacpp_chat` for chat |
| `[streaming] tts_streaming` | `true` | Legacy `speak` wrapper subprocess path |
| `[telemetry] enabled` | `true` | No JSONL events written (`include_text=false` always default) |

Rollback procedure: edit `/etc/ai-chatbot/config.ini`, set the flags to false,
and `sudo systemctl restart ai-chatbot`; no schema/database migration is
required.

## 10. Deployment, Config Migration, and Memory Safety

```mermaid
flowchart LR
    REPO["repo source of truth"] -->|"./deploy-to-rpi.sh"| PI["~/rpi5-rpios-ai-robot on Pi"]
    PI -->|"sudo ./setup.sh --force --step 08"| INST["Install runtime code, QML, services, helpers"]
    INST --> CFG["Config migration: old prompts -> final spoken prompt<br/>threshold 0.3 -> 0.5<br/>audio_auto_gain 15 -> 0; audio_noise_suppression 2 -> 0"]
    INST --> SVC["llama-server.service:<br/>--cache-ram 0; drop --cache-reuse 256"]
    INST --> SYS["/etc/sysctl.d/99-ai-robot.conf:<br/>vm.swappiness = 10"]
    CFG --> RUN["Restart affected services; verify-robot.sh"]
    SVC --> RUN
    SYS --> RUN
```

- **Wake threshold:** production and template use `wake_word.threshold = 0.5`
  (previous Pi config `0.3` false-triggered 4 times/2.5 min in noisy baseline).
  Step 08 migrates old `0.3` to the repo default, and the verified 60-minute
  living-room noisy soak had **0** `wake_word_detected` events.
- **Memory safety:** `configs/sysctl-ai-robot.conf` sets `vm.swappiness = 10`
  (persisted to `/etc/sysctl.d/99-ai-robot.conf` and applied by step 08).
  `services/llama-server.service` passes `--cache-ram 0` and removes
  `--cache-reuse 256`: llama.cpp 1.2.0-dev's prompt cache grew RSS ~38-78 MiB
  per request on the 4 GB Pi; disabling it kept `llama-server` RSS at
  **1554.4 -> 1554.5 MiB (+0.1 MiB)** over the final 45 minutes of the
  60-minute soak, with **0 MiB** swap growth.
- **Audio defaults:** verified baseline uses `audio_auto_gain = 0` and
  `audio_noise_suppression = 0`; step 08 migrates legacy template values
  `15`/`2` to `0`/`0`.
- **Evidence and reproducible helpers:** `scripts-helpers/record-human-corpus`
  records the 30-phrase human corpus; `scripts-helpers/voice-bench` produces
  true-human WER/router results; phone acoustic session/K1 calibration and
  soak gate JSON/CSV reports live under `/var/lib/ai-chatbot/voice-benchmark/`
  on the Pi and are summarized in [VOICE_PHASE1_RESULTS.md](VOICE_PHASE1_RESULTS.md).
