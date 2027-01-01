# Shatrox Voice Pipeline Architecture (Phase 1 + Pulse + Phase 3 Web Search + Repeat Echo + Vision/Clearance)

This document is the source of truth for the runtime voice flow after Phase 0
(telemetry/baseline), Phase 1 (follow-up, streaming LLM -> Piper, unified
cancellation, non-blocking actions, audio hygiene), the pre-Phase-2 Pulse
deterministic self-awareness/diagnostics layer, Phase 3 Brave web search, the
deterministic repeat-after-me echo command, Phase A3 two-speed vision/world
memory, and Phase A3b on-demand explore-mode visual clearance. It complements
the code in `python/ai-chatbot.py`, `python/system_diagnostics.py`,
`python/web_search.py`, `python/repeat_command.py`, `python/system_tools.py`,
`python/tts_stream.py`, `python/motor_controller.py`, `python/depth_clearance.py`,
`python/voice_metrics.py`, and `qml/shatrox-display.qml`.

Related docs:
- [VOICE_PHASE0_BASELINE.md](results/VOICE_PHASE0_BASELINE.md) - measured pre-Phase-1 baseline
- [VOICE_PHASE1_RESULTS.md](results/VOICE_PHASE1_RESULTS.md) - Phase 1 measured results, evidence, and passed gate status
- [VOICE_PHASE1_GATE_CLOSURE.md](results/VOICE_PHASE1_GATE_CLOSURE.md) - gate-closure runbook (all gates passed 2026-12-24)
- [PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md) - Pulse design/decisions
- [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md) - Pulse live measurements and validation
- [WEB_SEARCH_RESULTS.md](results/WEB_SEARCH_RESULTS.md) - Phase 3 Brave web-search results, privacy, and rollback
- [REPEAT_COMMAND_PLAN.md](plans/REPEAT_COMMAND_PLAN.md) - deterministic repeat-after-me echo command design, tests, and rollback

## 1. Component / Process Overview

```mermaid
flowchart LR
    MIC["USB audio input card 0<br/>16 kHz native or 48 kHz mono PCM"]
    WAKE["wake_word_loop<br/>auto 16k native / filtered 48k -> 16k<br/>OpenWakeWord + Silero VAD"]
    ASR["ASR Engine (asr_engine.py)<br/>Parakeet CTC 110M INT8 / VOSK fallback<br/>batch WAV -> text"]
    ROUTER["AIChatBot router<br/>Stage 1 regex / Stage 2 LLM tools"]
    LLM["llama-server :8080<br/>Qwen3.5-0.8B + mmproj<br/>non-stream + SSE stream"]
    CHUNK["SentenceChunker<br/>sentence / clause chunks"]
    TTS["TTSStreamer<br/>piper synth prefetch<br/>aplay process groups<br/>spoken ledger"]
    SPK["USB speakerphone / speaker card 0"]
    ACT["Action layer<br/>system_tools + motor_controller<br/>generation-checked async motion"]
    PULSE["Pulse system_diagnostics.py<br/>deterministic parser + read-only collectors"]
    WEB["web_search.py<br/>Brave client + sanitizer<br/>grounded summary path"]
    REPEAT["repeat_command.py<br/>deterministic echo parser<br/>no LLM / no actions"]
    BRAVE["Brave Search API<br/>api.search.brave.com<br/>query text only"]
    DEPTH["depth_clearance.py (on-demand subprocess)<br/>Depth Anything V2 Small ONNX 168x126<br/>explore_mode only / nice +10 / 3 threads"]
    CAMHUB["camera_hub.py (shatrox-camera)<br/>snapshot_lores RGB24"]
    ANDROID["Android companion app<br/>TLS pinning / QR pairing / MJPEG"]
    API["robot_api.py (shatrox-api)<br/>HTTPS REST/SSE/pairing/camera lease"]
    PAIR["Pairing manager<br/>6-digit code / QR PNG / hashed tokens"]
    QML["QML Tactile Amber face (root 180 deg rotation)<br/>state.json / motion.json / pairing overlay"]
    MET["VoiceMetrics<br/>/var/log/robot-voice-metrics.jsonl"]
    CFG["/etc/ai-chatbot/config.ini<br/>[conversation] [streaming] [telemetry]<br/>[diagnostics] [web_search] [repeat_command] [api]<br/>[vision_nav] [world_state] [visual_explore]"]

    MIC --> WAKE
    WAKE --> ASR
    ASR --> ROUTER
    ANDROID <-->|"pinned HTTPS LAN"| API
    API -->|"PAIR_REQUEST/PAIR -> pairing state"| PAIR
    API -->|"TEXT_QUERY / ANNOUNCE / POWER_PREP"| ROUTER
    API -->|"motor socket"| ACT
    API -->|"Pulse collectors"| PULSE
    API -->|"rpicam-vid MJPEG + camera lease"| ACT
    PAIR -->|"pairing.json / pairing-qr.png"| QML
    ROUTER -->|"direct commands (time/date/distance/camera/stop/explore/volume/vision)"| ACT
    ROUTER -->|"SYSTEM_DIAGNOSTICS direct"| PULSE
    ROUTER -->|"WEB_SEARCH direct"| WEB
    ROUTER -->|"REPEAT_COMMAND direct"| REPEAT
    WEB -->|"sanitized snippets / summary prompt"| LLM
    WEB -->|"query + count (+ weather units/country)"| BRAVE
    ROUTER -->|"chat / tools"| LLM
    LLM -->|"SSE deltas"| CHUNK
    CHUNK --> TTS
    ROUTER -->|"direct reply text"| TTS
    PULSE -->|"direct reply text"| TTS
    WEB -->|"spoken reply"| TTS
    REPEAT -->|"echoed payload / prompt / refusal"| TTS
    TTS --> SPK
    ACT --> QML
    WAKE --> QML
    ROUTER --> QML
    WAKE --> MET
    ROUTER --> MET
    PULSE --> MET
    WEB --> MET
    REPEAT --> MET
    TTS --> MET
    ACT --> MET
    ACT -->|"motion.json explore flag"| ROUTER
    ROUTER -->|"0.5 s manager poll; spawn/terminate"| DEPTH
    DEPTH -->|"snapshot_lores (never CSI directly)"| CAMHUB
    DEPTH -->|"set_visual_hint (TTL, explore only)"| ACT
    CFG -.-> ROUTER
    CFG -.-> WAKE
    CFG -.-> TTS
    CFG -.-> PULSE
    CFG -.-> WEB
    CFG -.-> REPEAT
    CFG -.-> API
    CFG -.-> DEPTH
```

Key processes:

| Process / file | Owns | Notes |
|---|---|---|
| `ai-chatbot.py` | Audio stream (with USB hot-plug PortAudio recovery), wake loop, recording, ASR, router, turn state, cancellation, follow-up, on-demand explore depth-worker manager | Single audio thread auto-negotiates native 16 kHz (e.g. Poly Calisto 3200, zero decimation) or 48 kHz decimated 3x chunks and automatically reopens PortAudio + restores `Mic`/`Headset` capture state after hot-unplug/replug; post-recording worker runs transcribe/route/LLM/TTS under `_processing_lock`; direct `SYSTEM_DIAGNOSTICS`/`WEB_SEARCH`/`REPEAT_COMMAND` handlers bypass LLM; ExploreVisionManager polls `motion.json["explore"]` every 0.5 s and spawns/terminates `depth_clearance.py` with backoff + cleanup |
| `system_diagnostics.py` | Pulse deterministic parser, read-only collectors, formatter, full diagnostic | Normalizes transcripts, compiled regex/keyword rules with general-knowledge/negative guards, fixed subprocess timeouts/no shell, warning-first <=2-sentence output, safe miss-hint telemetry |
| `web_search.py` | Brave Search API client, secret loader, trigger parser, sanitizer, prompt/fallback helpers | Query text/count only leaves Pi; raw/prefixed key file formats; bounded timeout/results/size; in-memory TTL cache; snippets treated as untrusted data; no robot tools exposed; optional default-location weather rewrite and Celsius/Fahrenheit conversion |
| `repeat_command.py` | Deterministic repeat-after-me parser, payload cleaner, config/CLI helper | Earliest-priority `REPEAT_COMMAND`; anchored triggers after wake/politeness prefixes, negation/ambiguous-again guards, exact payload preservation with bound; no LLM/tools/network |
| `tts_stream.py` | `SentenceChunker` and `TTSStreamer` synthesis/playback threads | Per-sentence Piper prefetch while previous sentence plays; process-group cancel; only fully played sentences enter history |
| `motor_controller.py` | PCA9685 motors (1000 Hz PWM, 30 Hz ramping, TB6612FNG short-brake), median-filtered dual ultrasonic safety + APF steering, TTL-guarded visual clearance hint layer, motion JSON (`explore` flag), motor Unix socket | Timed socket moves/turns ACK immediately (`async: true`); `hold_drive` and continuous `drive_twist(linear, angular)` dead-man watchdogs; generation-checked stop timers; `set_visual_hint` is ML-free, clamped, TTL-guarded, explore-only, and ignored during avoidance while ultrasonic `<20 cm`, K1/voice/API stop, `explore_stop`, shutdown, and power always win |
| `system_tools.py` | Tool functions, command regex category detection, Pulse/web/repeat Stage 1 categories, motor socket client | Naturalized response text before TTS; repeat checked first when enabled so payload command words are never actions; Pulse checked last so explicit action commands keep precedence; vision cancel events |
| `voice_metrics.py` | Privacy-aware JSONL telemetry and summarizer | `include_text=false` by default; text/secret fields redacted |
| `qml/shatrox-display.qml` | Robot face, Q&A drawer, and pairing overlay | Boots with the Rox app-icon badge (fades into the live face); root `displayRotation: 180` rotates all layers as one unit for the physically inverted Head V2.3 panel (set `0` for upright mounting); `follow_up` renders as listening (or retains the `qa_hold` answer while a post-speech Q&A hold is active); polls `pairing.json`/`pairing-qr.png` to show QR, 6-digit code, fingerprint, countdown, and success/timeout/error states |
| `robot_api.py` | `shatrox-api.service` HTTPS API, mDNS advertisement, pairing/token manager, SSE live stream, diagnostics proxy, camera stream lease, confirmed power | TLS-only; per-device tokens stored hashed; pairing app-driven with robot screen/speech; access logs omit tokens/codes/bodies |
| `camera_hub.py` | `shatrox-camera.service` persistent Picamera2 dual-stream hub (`640x480` main + `320x240` lores RGB888, `/run/ai-robot/camera-hub.sock`) | Serves MJPEG FPV, VLM/nav stills, vision navigation, explore depth clearance, and full diagnostics simultaneously with zero stream restarts and idle auto-sleep; camera orientation follows `[camera] rotation_180` (default false/0 deg for Head V2.3; true/180 deg legacy Head V1); rollback via `[camera] hub_enabled = false` |
| `fast_vision.py` | Phase A3 System 1 on-demand `YOLO11n` ONNX detector (`onnxruntime`), COCO alias mapping, NMS, ROS REP-103 visual servoing, thermal/RAM guard | Loads `/usr/share/yolo-models/yolo11n_320.onnx` lazily and unloads after every run (zero idle RAM); ~22 Hz warm on Pi 5; rollback via `[vision_nav] fast_tracker_enabled = false` |
| `depth_clearance.py` | Phase A3b on-demand explore-mode depth worker (`Depth Anything V2 Small uint8` ONNX, 168x126, 3 threads, nice +10) | Spawned only when `motion.json["explore"]` is true and terminated on explore end (zero idle RAM); reads `camera_hub` `snapshot_lores` only; 8-column EMA/deadband/slew/4-frame-block hint math; TTL-guarded `set_visual_hint`; thermal/RAM guard; rollback via `[visual_explore] enabled = false` |
| `world_state.py` | Phase A3 rolling in-RAM room memory (`/run/ai-robot/world_state.json`) and deterministic spatial awareness/recall answers | Cross-process flocked atomic JSON (20-entry ring, 600 s TTL, zero disk logs); deterministic answers for `what is around you`/`what blocked you`/`what did you see earlier`; grounded prompt for `did you see ...`; rollback via `[world_state] enabled = false` |
| `camera_lease.py` | Fallback cross-process camera arbitration and JPEG frame parser | Single camera owner fallback (`rpicam-vid` yields to `rpicam-still`) when `[camera] hub_enabled = false` |
| `android/` (`dev.shatrox.robot`) | Kotlin/Compose companion app | mDNS + `/24` hotspot discovery/auto-roaming, TLS-pinned pairing/QR scanner (64-bit safety code), Home/Drive/Assistant/Health/Settings, Hold/Step + Landscape FPV MJPEG, power dialogs, WCAG AA light/dark Tactile Amber themes |

## 2. Turn State Machine

```mermaid
stateDiagram-v2
    [*] --> WAKE_LISTENING

    WAKE_LISTENING --> WAKE_DETECTED: wake word detected
    WAKE_LISTENING --> LISTENING: K1 START_RECORDING

    WAKE_DETECTED --> LISTENING: chime + VAD init
    LISTENING --> TRANSCRIBING: VAD silence / max time / K1 release
    FOLLOW_UP --> TRANSCRIBING: VAD speech end
    FOLLOW_UP --> WAKE_LISTENING: 5 s timeout / exit phrase / watchdog cleanup
    FOLLOW_UP --> IDLE: exit phrase when wake word disabled

    WAKE_LISTENING --> FOLLOW_UP: timer after reply + 0.4 s

    TRANSCRIBING --> ANSWERING: transcription text
    TRANSCRIBING --> WAKE_LISTENING: empty ASR / cancelled / discard
    TRANSCRIBING --> LISTENING: K1 interrupt

    LISTENING --> WAKE_LISTENING: no-command timeout / watchdog cleanup
    WAKE_DETECTED --> WAKE_LISTENING: watchdog cleanup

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
```

State notes:

- `FOLLOW_UP` is a real `State` value (`follow_up` in `state.json`); QML maps it
  to the listening face. It is skipped when `is_motion_active()` is true so
  motion stop controls and voice safety remain active. `is_motion_active()`
  treats non-idle `motion.json["action"]`, `motion.json["explore"]` true
  (including Android/external explore sessions and mid-avoidance `stopped`
  pauses where `explore_active` is false), `explore_active`, or running vision
  navigation as active. This keeps K1 emergency stop, VOSK/clap stop-listener
  state, and follow-up suppression continuous across avoidance pauses.
- Every turn has `turn_id`, `_turn_cancel_event`, and a `_turn_active` flag.
  Old workers compare `turn_id` and the cancel event before mutating display,
  history, or state.
- A follow-up turn is a new turn (`source=follow_up`), closed by
  `follow_up_timeout`, `follow_up_exit`, or a normal answer.
- Wake-loop max-recording enforcement runs before Silero VAD every cycle, so a
  VAD error or stall cannot leave the robot recording past
  `max_recording_time` (10 s default). The recording watchdog (2 s poll)
  independently recovers any recording stuck past max(15 s, configured max +
  5 s) and any `LISTENING`/`FOLLOW_UP`/`WAKE_DETECTED` state held without an
  active recording for 5 s: it discards the audio, ends the turn, clears
  QA/VAD/audio/turn fields, applies a 2 s cooldown, and returns to
  `WAKE_LISTENING` (or `IDLE` when wake word is disabled). K1
  `START_RECORDING` also recovers a stale `LISTENING` state without active
  recording.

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
    B->>B: transcribe_audio (Parakeet CTC / VOSK)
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
        B->>B: cancel_event.set() and _end_turn("cancelled")
        B->>T: streamer.cancel()
        T->>T: killpg(piper/aplay), clear queues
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
    K1["K1 START_RECORDING"] --> MO{"is_motion_active()?<br/>action != stopped OR explore<br/>OR explore_active OR vision"}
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
    T->>T: sleep(duration ~4.33 s, speed clamped to MIN_MOTOR_THRESHOLD=60)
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
Explore mode publishes `explore: true` in `motion.json`, which is the only
trigger for the on-demand Phase A3b depth worker. `set_visual_hint` is a
hint-only socket path: it never energizes motors, expires after its TTL, is
cleared by stop/explore_start/explore_stop/avoidance, and is ignored outside
`explore_mode` or while avoidance owns the hardware (see section 10.1).

Absolute volume commands are direct deterministic Stage 1 -> handler actions:
`system_tools.parse_volume_percentage()` accepts digits/number words, `%`,
`mute`/`max`/`min`, and ASR-tolerant forms (`volume to forty percent`,
`sit volume to forty percent`, `set volume too fifty`), and `ai-chatbot.py`
calls `set_volume()` without an LLM round-trip. Relative commands (`turn volume
up`/down) still use the scoped Stage 2 LLM `set_volume` tool path.

## 7. Pulse Deterministic System Diagnostics

Pulse is a Stage 1 deterministic direct-command path implemented in
`python/system_diagnostics.py` and wired in `python/system_tools.py` and
`python/ai-chatbot.py`. Matched queries answer from read-only collectors with
no `llama-server` call. Feature flag: `[diagnostics] enabled` (production
template `true`, code fallback `false`; set `false` for one-step rollback).

```mermaid
flowchart LR
    T["Completed ASR transcript"] --> N["Normalize:<br/>contractions, aliases, wake/filler prefixes"]
    N --> G{"Negative / general-knowledge<br/>guards pass?"}
    G -->|no| F["Existing router / LLM path"]
    G -->|yes| R["Compiled Pulse rule ladder<br/>weights + per-intent focus"]
    R -->|no match| F
    R -->|full/deep phrase| FT["full_test = true"]
    R -->|"1..N intents"| C["Read-only collector pool:<br/>vitals / storage / network / ip / devices / info"]
    FT --> C
    C --> W["Aggregate unique warnings<br/>(warning-first ordering)"]
    W --> S["Natural formatter <=2 sentences<br/>ASCII, no raw command output/paths"]
    S --> TTS["Existing TTS / history / follow-up"]
    C --> M["Telemetry: route_selected, diagnostic_completed,<br/>direct_command_completed (no IP/hostname/text)"]
```

- **Category/sub-intents:** `SYSTEM_DIAGNOSTICS` with `vitals`, `storage`,
  `network`, `ip`, `devices`, `self_check`, `system_info`; combined requests
  collect multiple intents and compact to <=2 spoken sentences. Offline/general
  questions (`what is the internet`, `how does memory work`,
  `what is an IP address`) fall through; existing action categories
  (`MOTOR_STOP`, `SHUTDOWN_COMMAND`, `CAMERA_COMMAND`, etc.), repeat/absolute
  volume, and web search retain precedence because Pulse is checked last.
- **Collectors (all read-only, fixed args, no shell, bounded timeouts):**
  - `vitals`: `/sys/class/thermal`, `/proc/meminfo`, `/proc/loadavg`,
    `/proc/uptime`, `vcgencmd measure_temp/get_throttled/measure_clock` (with
    sysfs fallback), Pi 5 PMIC `EXT5V_V`. Motor battery voltage is reported
    unavailable (no sensor).
  - `storage`: `shutil.disk_usage('/')` with 85% warn / 90% critical thresholds.
  - `network`/`ip`: `ip -j route/addr`, `nmcli` device/type/state (connection
    name/SSID not read), short TCP probe to configurable `1.1.1.1:443` (0.8 s);
    IP replies are private LAN IPv4 only.
  - `devices`: one batched `systemctl is-active` call for the 8 services,
    `llama-server /health`, motor socket `get_status` only (cached ultrasonic
    distances, never motion), `aplay -l`/`arecord -l`/`amixer` USB audio
    presence (busy mic `Subdevices: 0/N` is normal while `ai-chatbot` runs),
    `rpicam-hello --list-cameras` (fallback `libcamera-hello`), IPC JSON
    readability, `lsusb`.
  - `system_info`: `/proc/device-tree/model`, `/etc/os-release`, kernel,
    architecture, hostname (hostname only spoken on explicit request; never
    logged in telemetry).
- **`run full diagnostic`:** explicit `full_test` path runs all base checks
  plus one temporary `rpicam-still` (fallback `libcamera-still`) 336x252
  orientation-corrected JPEG capture that is validated and deleted. It never
  moves motors, changes volume/mixer, saves user photos, or shuts down.
  Camera missing skips capture with a warning.
- **Observability/privacy:** `diagnostic_completed` carries intent names,
  `intent_count`/`multi_intent`, `full_test`, `ok`, warning count, parse/collect
  timings, `matched_rules`, and confidence. Suspected unmatched diagnostics may
  emit `diagnostic_route_missed` with only a low-cardinality `hint` enum and
  `question_chars`; no raw transcript/IP/hostname/data is logged.

## 8. Phase 3 Brave Web Search Flow

Phase 3 is implemented in `python/web_search.py` and wired through
`WEB_SEARCH` in `system_tools.py` and `_handle_web_search` in `ai-chatbot.py`.
It is feature-flagged by `[web_search] enabled` (template true, code fallback
false; `false` rolls back to local-only chat). No generic LLM tool schema is
exposed in v1; snippets cannot call robot tools.

```mermaid
flowchart LR
    T["Completed ASR transcript"] --> R["Router: explicit search phrases<br/>or high-precision current-info hints<br/>or source follow-up"]
    R -->|"no match"| F["Existing local chat / tools"]
    R -->|"source follow-up"| SRC["Remembered source names<br/>local answer, no API call"]
    R -->|"web query"| C{"Cache hit?"}
    C -->|yes| SUM
    C -->|no| K["Secret loader<br/>/etc/ai-chatbot/secrets.env<br/>raw key or BRAVE_API_KEY=..."]
    K --> B["Brave API request<br/>q + count (+ weather units/country);<br/>HTTPS only, no redirects, timeout/byte/result limits"]
    B --> P["Parse + sanitize untrusted snippets<br/>strip HTML/URLs/control chars; bound size"]
    P --> CACHE["Bounded in-memory TTL cache<br/>300 s / max 32 entries / no disk"]
    CACHE --> SUM["Local LLM summary (no tools)<br/>untrusted-data framing, <=2 sentences"]
    SUM --> OUT["Sanitize markdown/URLs + source attribution<br/>or grounded snippet fallback"]
    OUT --> TTS["Existing TTS / history / follow-up"]
    B -->|"timeout/HTTP/empty/invalid"| ERR["Graceful spoken fallback<br/>no fabricated citation"]
    ERR --> TTS
    SUM --> MET["Telemetry: route_selected, web_search_completed,<br/>direct_command_completed (no query/snippet/key)"]
```

- **Triggers:** explicit phrases (`search the web for ...`, `search online
  for ...`, `look up ...`, `google ...`, `web search ...`, `find information
  about ...`), high-precision current-info hints when `auto_search = true`
  (current/today weather/forecast, is-it-raining, latest/breaking news,
  prices, scores, latest version), and local source follow-ups (`where did
  you find that`) using remembered source names with no new request.
  Negations/statements and ordinary chat do not trigger external requests.
  Existing action commands, repeat echo, absolute volume, and time/date
  categories keep precedence; `WEB_SEARCH` is checked before vision search so
  "look up the latest ..." is not treated as a physical object search, and
  `are you online` remains Pulse diagnostics. DATE/TIME regexes use word
  boundaries so "today"/"uptime" are not misrouted. Weather/forecast queries
  without a location get Pi-local
  `default_location` appended (explicit locations are preserved); the public
  template leaves `default_location` and optional `default_country` blank.
  Weather queries also receive target-unit phrasing (e.g. `in celsius`), Brave
  requests use `units=metric`/`imperial` (plus configured `country`),
  snippets/titles are pre-converted with `apply_temperature_unit()`, the
  summary prompt instructs the model to ignore unitless temperature numbers,
  and answers are post-converted for explicit F/C values (including dual
  `47 F (9 C)` notation). `ensure_source_attribution()` chooses the result
  whose converted snippet numbers overlap the answer (falling back to the top
  source) so the cited source matches the facts spoken.
- **Secrets/network:** key loaded from `api_key_file` (default
  `/etc/ai-chatbot/secrets.env`, `0600 root:root`; raw key or
  `BRAVE_API_KEY=...`, optional `export`/quotes); key is sent only in the
  `X-Subscription-Token` header to Brave and never logged/returned in errors or
  telemetry. Only sanitized query text, result count, and optional weather
  units/country leave the Pi to Brave (HTTPS only, redirects disabled);
  sanitized snippets stay local to `llama-server`.
- **Bounds/config:** `timeout=5.0 s`, `max_results=3` (1-10),
  `max_query_chars=240`, `max_title_chars=100`, `max_snippet_chars=220`,
  `max_response_bytes=262144` (streamed read aborts when exceeded),
  `summary_max_tokens=60`, `default_location` and `default_country` (Pi-local,
  template blank), `temperature_unit=celsius` (or `fahrenheit`). In-memory
  cache defaults to 300 s TTL, max 32 entries (zero TTL disables).
- **Fallback/error codes:** `missing_key`, `invalid_key`, `key_unreadable`,
  `misconfigured`, `timeout`, `network_error`, `http_error` (includes Brave
  rate-limit 429), `empty_results`, `invalid_response`, `response_too_large`,
  `internal_error`, `query_empty`. If local LLM summary fails but results
  exist, a deterministic grounded snippet fallback with source is spoken;
  refusals never get a fabricated source. HTTP errors/offline/empty results
  produce plain fallbacks with no citation. Brave free-tier rate limiting was
  observed for rapid successive queries; voice queries are naturally spaced
  and 429 is handled gracefully.
- **Telemetry/privacy:** `web_search_completed(trigger, ok, error, cached,
  result_count, source_count, query_chars, parse_latency_ms,
  search_latency_ms, total_latency_ms, llm_used, fallback_reason)` plus
  `route_selected`/`direct_command_completed(category=WEB_SEARCH)`; no raw
  query, snippet, source name, answer, or key is logged. `voice_metrics`
  also redacts `query`/`prompt`/`snippet`/`snippets` when `include_text=false`.
  The local summary `llama-server` request still emits normal `llm_*` telemetry
  (summary-only; web content is never passed tools).

## 9. Repeat After Me (Echo) Command

The deterministic echo command is implemented in `python/repeat_command.py`
and wired through earliest-priority `REPEAT_COMMAND` routing in
`python/system_tools.py` and `_handle_repeat_command` in
`python/ai-chatbot.py`. It is feature-flagged by `[repeat_command] enabled`
(production template `true`, code fallback `false`; `false` rolls back to the
existing chat path). It never calls `llama-server`, tools, or the network.

```mermaid
flowchart LR
    T["Completed ASR transcript"] --> P["Strip wake/politeness prefixes<br/>hey jarvis / can you / please ..."]
    P --> N{"Anchored negation?<br/>don't / do not / never / stop + repeat/say/echo/copy"}
    N -->|yes| F["Existing router / chat path"]
    N -->|no| M["Anchored trigger match<br/>repeat after me / what I say / say / echo / copy ..."]
    M -->|no match or ambiguous 'that again'| F
    M -->|match| X["Clean payload:<br/>preserve case/punctuation/contractions<br/>strip separators + outer quotes, bound max_chars"]
    X --> H["Direct handler (no LLM/tools/network)"]
    H -->|"payload"| ECHO["Echo payload text unchanged<br/>no added terminal period"]
    H -->|"empty"| ASK["What would you like me to repeat?"]
    H -->|"too long"| REFUSE["That's too long for me to repeat."]
    ECHO --> TTS["Existing TTS / history / follow-up"]
    ASK --> TTS
    REFUSE --> TTS
    H --> MET["Telemetry: route_selected, repeat_command_completed,<br/>direct_command_completed (lengths/enums only)"]
```

- **Precedence/payload isolation:** when enabled, repeat parsing runs before
  every other Stage 1 category, so payload text such as `stop moving`,
  `take a picture`, `what time is it`, `set volume to forty percent`,
  `search the web for news`, or `check your vitals` is only spoken and never
  executed. Non-repeat commands and questions (`what does repeat after me
  mean`, `repeat the time`, `say hello`, `copy that`, `say that again`) fall
  through unchanged.
- **Accepted variants:** `repeat after me ...`; `repeat what I say/said/tell
  you ...`; `say/echo after me ...`; `say/echo exactly ...`; `say/echo
  this/that/the following ...`; `repeat this/that/the following/exactly/the
  phrase/words/sentence/back/back to me/me ...`; `copy me/copy after me ...`;
  `echo ...`. Case-insensitive triggers and wake/politeness prefixes are
  normalized; payload case/punctuation/contractions are preserved, smart
  quotes/dashes become ASCII, repeated whitespace collapses, leading
  separators and optional leading `please` are stripped, and one matching pair
  of outer quotes is removed. `max_chars` (default 400, clamped 1-2000) bounds
  the payload.
- **Direct handler/telemetry:** `_handle_repeat_command` checks cancellation
  and turn validity, records only `trigger`, `payload_chars`, `empty`,
  `too_long`, `result_chars`, and `latency_ms` in
  `repeat_command_completed`, plus `route_selected` and
  `direct_command_completed(category=REPEAT_COMMAND)`. Raw payload/answer text
  is never logged or emitted in telemetry; the normal Q&A display shows the
  spoken reply. No `llm_request_started`/`llm_first_delta` events occur.

## 10. Vision Navigation Flow (Two-Speed System 1 + System 2)

Vision search (`VISION_SEARCH`: `find my ...`, `look for ...`) and come-here
(`VISION_COME_HERE`: `come here`, `follow me`) run in an interruptible
background worker implemented in `python/system_tools.py`, paired with System 1
on-demand `YOLO11n` ONNX detection (`python/fast_vision.py`) and rolling in-RAM
room memory (`python/world_state.py`, `/run/ai-robot/world_state.json`).

- **System 1 (Fast ONNX, `[vision_nav] fast_tracker_enabled = true`):** runs
  `/usr/share/yolo-models/yolo11n_320.onnx` via `onnxruntime` over `camera_hub`
  `320x240` lores RGB24 frames (~22 Hz warm closed-loop, `< 70 C` /
  `MemAvailable >= 400 MiB` budget guard, unloaded after every run for zero
  idle RSS). `come here` uses zero-blur 45-degree step-and-peek acquisition
  when searching, then continuous ROS REP-103 `drive_twist(linear, angular =
  -Kp * x_err)` visual servoing with ultrasonic (`35 cm`) + sonar-gated
  box-height (`0.92`, gated `<= 55 cm` when sonar is valid) arrival stop;
  immediate/first-frame or full-width person arrivals are verified by one
  System 2 VLM frame (`_verify_person_with_vlm`) to reject close-up furniture
  false positives, while normal multi-frame approaches stay on System 1;
  `find <COCO item>` runs a zero-blur 8-position
  45-degree step-and-peek scan (3 sharp frames per position, 2-hit confirmation,
  ~5 s full 360 deg, checking last-known `world_state` side first, stopping
  facing the target on hit with a 10 ms hub photo overlay, and restoring
  starting heading on miss). Cancellation is re-checked immediately after
  inference before any motor command or overlay write.
- **System 2 (VLM fallback / open-vocabulary):** open-vocabulary items not in
  the 80 COCO classes (e.g. `keys`, `wallet`) or `[vision_nav]
  fast_tracker_enabled = false` run the settled 45-degree scan / step approach
  via `Qwen3.5-0.8B` (`nav_vision_resolution=224x168`, `temperature=0.0`,
  `num_predict=8`).
- **Rolling World-State Memory (`[world_state] enabled = true`):** flocked
  atomic tmpfs ring (`/run/ai-robot/world_state.json`, 20 entries, 600 s TTL)
  records scenes, throttled detections (`<= 1 Hz`), searches, and active-motion
  obstacles. Spatial queries (`what is around you`, `what blocked you`,
  `what did you see earlier`) answer deterministically using live ultrasonic +
  1-frame fast scan + room memory; specific recall (`did you see ...`) wraps a
  grounded physical-robot prompt for the LLM; normal chat stays token-neutral.

```mermaid
flowchart TD
    CMD["VISION_SEARCH or VISION_COME_HERE"] --> REG["Register per-run cancel event; return to wake_listening"]
    REG --> ROUTE{"fast_tracker_enabled &<br/>camera_hub & COCO/person?"}
    ROUTE -->|"yes (System 1)"| S1["fast_vision.py YOLO11n ONNX<br/>camera_hub 320x240 lores RGB24"]
    S1 --> S1C{"cancel_ev set<br/>post-inference?"}
    S1C -->|yes| STOP["Stop motors; unload detector; return cancelled"]
    S1C -->|no| S1ACT["come-here: step-and-peek acquire + continuous drive_twist<br/>find COCO: 8-pos zero-blur step-and-peek + heading restore"]
    S1ACT -->|"arrived / found"| S1DONE["Stop motors; overlay + world_state; unload"]
    S1ACT -->|"obstacle blocked"| SAFE["Return obstacle blocked; unload"]
    S1ACT -->|"budget / hub fallback"| CAP
    ROUTE -->|"no / open-vocab (System 2)"| CAP["_capture_vision_frame<br/>camera_hub snapshot (fallback: rpicam-still)"]
    CAP -->|"2 failures"| CAMERR["Stop motors<br/>'Camera capture failed.'"]
    CAP --> VLM["_query_nav_vision_with_retry<br/>exact one-token prompt, max_tokens 8"]
    VLM -->|"2 failures"| LLMERR["Stop motors<br/>'Vision model is unavailable right now.'"]
    VLM --> DECIDE["Parse token and decide next action"]
    DECIDE -->|"search found"| FOUND["Show overlay; record world_state; return found"]
    DECIDE -->|"search miss (steps 1-7)"| TURN["_run_vision_motion turn_right 45"]
    DECIDE -->|"search miss (step 8)"| NOTFOUND["_run_vision_motion turn_right 45<br/>restore heading; return not found"]
    DECIDE -->|"come-here person visible"| APPROACH["_run_vision_motion turn + forward"]
    DECIDE -->|"come-here no person (<15)"| SCAN["_run_vision_motion turn toward<br/>last-seen side or right 45"]
    DECIDE -->|"come-here 15 attempts"| MAXATT["Stop motors; return could not reach"]
    DECIDE -->|"come-here close"| CLOSE["Stop motors; return 'I'm here!'"]
    TURN --> WAIT["_wait_for_motion_stopped<br/>poll motion.json; cancel-aware"]
    APPROACH --> WAIT
    SCAN --> WAIT
    WAIT -->|"stopped + settle"| CAP
    WAIT -->|"cancel"| STOP
    WAIT -->|"timeout/error/blocked"| SAFE
    S1DONE --> MET["Telemetry: vision_navigation_started/completed/cancelled"]
    FOUND --> MET
    NOTFOUND --> MET
    MAXATT --> MET
    CAMERR --> MET
    LLMERR --> MET
    CLOSE --> MET
    STOP --> MET
    SAFE --> MET
```

- **Search:** 8 positions (45-degree right turns) with capture only after the
  turn settles; exact-token VLM prompt `YES_LEFT/YES_CENTER/YES_RIGHT/NO`
  (parser also accepts free text); found frame becomes the photo overlay; on
  miss the final 45-degree turn returns the robot to its starting heading.
- **Come-here:** waits for every turn/forward move to settle before the next
  capture; `YES_CLOSE` stops with `I'm here!`; left/right turn 20 degrees then
  move forward 1.0 s at 60%; centered moves 1.5 s; generic person 1.0 s; no
  person rotates 45 degrees toward the last-seen side (or right if none);
  up to 15 attempts; obstacle-blocked/timeout/error stops safely.
- **Cancel and failure safety:** every cancel/error path sends motor stop;
  camera frames are captured with a cancel-aware `rpicam-still` process and
  deleted after use (except the found overlay); one retry is allowed for
  camera or VLM failures, then the command aborts cleanly. Search/come-here
  never expose robot tools to the VLM.
- **Speed:** nav resolution `224x168` (vs normal camera description
  `336x252`), immediate capture (`--immediate`, `-q 75`, `--thumb none`, small
  `-t`), and tight output limits cut Pi first-run VLM latency by ~33-36%
  (baseline benchmark and rollback in
  [results/VISION_NAVIGATION_RESULTS.md](results/VISION_NAVIGATION_RESULTS.md)).

### 10.1 Phase A3b Visual Clearance Explorer (Explore Mode)

Phase A3b adds optional monocular depth guidance only while `explore_mode` is
active. It is implemented by `python/depth_clearance.py` (short-lived worker
process) + `ai-chatbot.py` (0.5 s manager polling `motion.json["explore"]`) +
`python/motor_controller.py` (TTL-guarded hint blending and full-block valley
turn), with one-step rollback `[visual_explore] enabled = false`. No new
systemd service is added, and `motor_controller.py` remains ML-free.

```mermaid
flowchart TD
    CMD["Explore command: voice MOTOR_EXPLORE / Android / CLI explore"] --> START["motor_controller explore_start<br/>explore_mode=true"]
    START --> MJ["motion.json explore=true<br/>{version, action, obstacle, explore, ts}"]
    MJ --> MANAGER["ai-chatbot ExploreVisionManager<br/>0.5 s poll (run() thread)"]
    MANAGER --> ENABLED{"[visual_explore]<br/>enabled?"}
    ENABLED -->|"no"| FALLBACK["Ultrasonic/APF-only explore<br/>(no worker process)"]
    ENABLED -->|"yes"| ASSETS{"model + script present<br/>and explore=true?"}
    ASSETS -->|"no"| WARN["WARN once / backoff<br/>safe fallback"]
    ASSETS -->|"yes"| SPAWN["spawn python depth_clearance.py --config ...<br/>nice +10, 3 ONNX threads"]
    SPAWN --> BUDGET{"SoC under 70 C and<br/>MemAvailable >= 400 MiB?"}
    BUDGET -->|"no"| EXIT0["Log warning; exit 0<br/>manager backs off"]
    BUDGET -->|"yes"| FRAME["camera_hub snapshot_lores<br/>320x240 RGB24 (never CSI)"]
    FRAME --> ONNX["Depth Anything V2 Small uint8 ONNX<br/>168x126, 8 horizon columns + floor ref"]
    ONNX --> HINT["compute_clearance_hint + frame luma MAD<br/>EMA + deadband + slew cap<br/>4-frame block confirm + 2.5 s stall check"]
    HINT --> SEND["motor socket set_visual_hint<br/>steer/speed_scale/blocked/stalled/ttl=0.6s"]
    SEND --> CHECK{"motor explore_mode true<br/>and not avoidance?"}
    CHECK -->|"no"| IGNORE["ignored not_exploring/avoidance<br/>exit on not_exploring; reset stall on avoidance"]
    CHECK -->|"yes"| APPLY["Clamp bounds + TTL expiry<br/>APF blend, valley turn, or stall backup+turn"]
    APPLY --> SAFETY["Layer 1 always wins:<br/>ultrasonic under 20 cm avoidance, K1/voice/API stop,<br/>explore_stop, shutdown/power; hints cleared"]
    IGNORE --> LOOP["Loop ~target_fps (10 Hz)<br/>budget re-check every 3 s"]
    APPLY --> LOOP
    LOOP -->|"explore=true and running"| FRAME
    LOOP -->|"explore=false / SIGTERM / budget"| TERM["Worker exits ~0 MiB idle<br/>manager reaps/terminates within ~0.5 s"]
    SAFETY --> MJ
    TERM --> FALLBACK
```

- **Lifecycle:** any explore trigger (voice, Android `control/explore`, CLI
  `explore`, or socket `EXPLORE`) sets `explore_mode` via `motor_controller`,
  which publishes `motion.json["explore"]`. The manager spawns one worker at a
  time, does not duplicate while running, terminates it on explore end or
  `enabled=false`, respawns crashed workers with 5 s doubling to 30 s backoff,
  and stops/joins in `cleanup()`. Missing model/script logs once and falls
  back; worker budget/resource failure, repeated camera-hub failures, or
  repeated inference errors exit safely for manager backoff.
- **Worker loop:** depth model is loaded once per explore session (cold load
  ~338 ms on Pi 5), frames come exclusively from `camera_hub`
  `snapshot_lores` (`320x240` RGB24), and `run_worker` exits cleanly on
  `ignored/not_exploring` (not on `ignored/avoidance`) or signal/explore end.
  `--oneshot` runs one frame for desk-safe diagnostics; `--motion-file` and
  `--motor-socket` override runtime IPC paths for isolated gate checks.
- **Hint semantics:** inverse depth is sampled in 8 horizon columns and
  normalized by the 75th-percentile near-floor band; degenerate/dark/non-finite
  input yields neutral `steer=0`, `speed_scale=0.7`, `blocked=false`. Normal
  hints blend STEER/speed scaling into explore APF (combined clamp `+-0.65`
  angular); a 4-frame confirmed full-center block (`blocked=true`,
  `speed_scale=0.25`, `steer=+-0.85` away from closer side) triggers a
  controlled `~0.75 * 90 deg` in-place turn toward the clearer valley then
  resumes explore if still active and clear.
- **Layer-1 safety and rollback:** `set_visual_hint` rejects non-boolean
  `blocked`/`stalled` and non-finite/non-numeric fields, clamps finite `steer`
  to `[-1, 1]`, `speed_scale` to `[0.25, 1.0]`, `ttl` to `[0.2, 1.0]` s, returns
  `ignored/not_exploring` outside explore, returns `ignored/avoidance` during
  avoidance, and expires stale hints. Sustained static camera frames during
  active forward explore (`stalled=true`) trigger a cancellable 0.9 s backup +
  ~112 deg turn escape. Stop/K1/voice/API/explore_stop/shutdown clear hints;
  ultrasonic `<20 cm` avoidance clears hints and always preempts. Rollback via
  `[visual_explore] enabled = false` + restart leaves explore on ultrasonic/APF
  only. Gate 1 (desk/coexistence/rollback), Gate 2 (live floor motion), and
  the post-floor re-test (visual stall escape, K1 lockout, `come here`
  calibration) measurements are in
  [VISUAL_CLEARANCE_RESULTS.md](results/VISUAL_CLEARANCE_RESULTS.md).

## 11. Command Routing and Precedence

`detect_command_category()` in `python/system_tools.py` evaluates Stage 1 in
a fixed priority order. The complete map of every voice command category,
its trigger shape, execution path, and LLM use is below; the optional direct
command features (`diagnostics`, `web_search`, `repeat_command`) default to
`true` in the production template and `false` in code/test defaults (see
section 13 for rollback). Button and socket commands (`START_RECORDING`,
`STOP_RECORDING`, `STOP_MOTION`, `EXPLORE`, `CAMERA_CAPTURE`, `STATUS`,
`RESET`) enter the same turn/action layer.

```mermaid
flowchart TD
    T["Completed ASR transcript"] --> R["Stage 1 router<br/>fixed priority order"]
    R -->|"1 REPEAT_COMMAND (enabled + match)"| REP["Direct echo handler<br/>payload / empty prompt / refusal<br/>no LLM, tools, or network"]
    R -->|"2 Negation guard (don't / never + action)"| CHAT["Regular local LLM chat<br/>no robot tools"]
    R -->|"3 Explicit WEB_SEARCH / source follow-up (enabled)"| WEB["Direct web search handler<br/>source follow-up or Brave + local summary/fallback"]
    R -->|"4 VOLUME_COMMAND"| VP{"Absolute percent parsed?"}
    VP -->|yes| VOL["Direct set_volume()<br/>no LLM"]
    VP -->|no| S2["Stage 2 LLM<br/>scoped tool schema only"]
    R -->|"5-7 TIME / DATE / CAMERA"| D1["Direct zero-parameter handlers<br/>time / date / camera capture + VLM"]
    R -->|"8 MOTOR_STOP"| STOP["Direct motor stop / emergency stop"]
    R -->|"9 SHUTDOWN_COMMAND"| SHUT["Two-turn spoken confirmation<br/>ask yes/no -> yes executes shutdown"]
    R -->|"10-13 MOTOR_FORWARD/BACKWARD/LEFT/RIGHT"| S2
    R -->|"14 MOTOR_EXPLORE"| EXPL["Direct explore mode"]
    R -->|"15 DISTANCE_QUERY"| DIST["Direct ultrasonic distance"]
    R -->|"16 Auto WEB_SEARCH hints (enabled + auto_search)"| WEB
    R -->|"17-18 VISION_SEARCH / VISION_COME_HERE"| VIS["Direct background vision worker<br/>interruptible with stop or K1"]
    R -->|"19 SYSTEM_DIAGNOSTICS (enabled)"| PULSE["Direct read-only Pulse diagnostics"]
    R -->|"no category"| CHAT
    REP --> OUT["TTS / Q&A display / telemetry / follow-up"]
    VOL --> OUT
    D1 --> OUT
    STOP --> OUT
    SHUT --> OUT
    EXPL --> OUT
    DIST --> OUT
    WEB --> OUT
    VIS --> OUT
    PULSE --> OUT
    CHAT --> OUT
    S2 --> TOOL["Scoped tool execution"] --> OUT
```

| Priority | Category | Example triggers | Execution path | LLM? |
|---|---|---|---|---|
| 1 | `REPEAT_COMMAND` | "repeat after me anything", "say after me hello", "echo hello", "copy me good night" | Direct `_handle_repeat_command`; payload echo/empty prompt/too-long refusal; no tools/network/actions | No |
| 2 | Negation guard | "don't shut down", "do not move forward", "never turn left" | Prevents negated actions from triggering commands; falls through to regular chat | Yes (chat) |
| 3 | `WEB_SEARCH` (explicit / source) | "search the web for ...", "look up ...", "google ...", "where did you find that" | Direct `_handle_web_search`: source follow-up from memory, or Brave query + sanitized local summary/fallback; no robot tools exposed | Summary only |
| 4 | `VOLUME_COMMAND` | "set volume to 50%", "volume to forty percent", "sit volume to forty percent", "turn volume up" | Absolute percent parsed -> direct `set_volume()`; relative -> Stage 2 scoped `set_volume` tool | Only relative |
| 5 | `TIME_COMMAND` | "what time is it", "tell me the time" | Direct `get_current_time()` | No |
| 6 | `DATE_COMMAND` | "what's the date today", "what day is it" | Direct `get_current_date()` | No |
| 7 | `CAMERA_COMMAND` | "take a picture", "use camera", "what do you see" | Direct `capture_camera()` + VLM description | No command parser (VLM describes) |
| 8 | `MOTOR_STOP` | "stop", "halt", "stop moving", "cancel search", "cancel exploring" | Direct `motor_stop()` / emergency stop | No |
| 9 | `SHUTDOWN_COMMAND` | "shutdown system", "shut down", "power off", "turn off the robot" | Two-turn spoken confirmation (`"Are you sure you want to shut down?"` -> `"yes"` calls `shutdown_system()`, `"no"`/timeout cancels) | No |
| 10 | `MOTOR_FORWARD` | "go forward", "move forward 2 seconds", "move ahead" | Stage 2 scoped `motor_forward` (speed/duration) | Yes |
| 11 | `MOTOR_BACKWARD` | "go back", "move backward", "reverse", "back up" | Stage 2 scoped `motor_backward` (speed/duration) | Yes |
| 12 | `MOTOR_LEFT` | "turn left", "rotate left 90 degrees", "left turn" | Stage 2 scoped `motor_left` (speed/angle) | Yes |
| 13 | `MOTOR_RIGHT` | "turn right", "spin right", "right turn" | Stage 2 scoped `motor_right` (speed/angle) | Yes |
| 14 | `MOTOR_EXPLORE` | "explore", "start exploring", "roam around", "wander around" | Direct `motor_explore()` -> `explore_start`; `motion.json["explore"]` starts optional on-demand depth worker (section 10.1) | No |
| 15 | `DISTANCE_QUERY` | "how far is the obstacle", "what's the distance", "check distance" | Direct `get_distance()` | No |
| 16 | `WEB_SEARCH` (auto hints) | current/today weather/forecast, latest news, prices, scores | Direct `_handle_web_search` when `[web_search] auto_search = true` | Summary only |
| 17 | `VISION_SEARCH` | "find my phone", "look for the red ball", "scan for my keys" | Direct background vision worker: System 1 zero-blur 8-position `YOLO11n` step-and-peek (~5 s, smart side, heading restore) for COCO items or System 2 VLM for open-vocab/rollback; interruptible with `stop`/K1 | No command parser |
| 18 | `VISION_COME_HERE` | "come here", "come to me", "follow me" | Direct background vision worker: System 1 continuous `drive_twist` visual servoing (~12 Hz, ultrasonic + box-height arrival stop) or System 2 VLM settled steps; interruptible with `stop`/K1 | No command parser |
| 19 | `SYSTEM_DIAGNOSTICS` | "check your vitals", "check your devices", "what is your local IP", "run full diagnostic" | Direct read-only Pulse collectors/formatter | No |
| none | `CHAT` / `world_state` | "tell me a joke", "what is around you", "what did you see earlier", "what blocked you" | Deterministic live surroundings/obstacle/general recall when `[world_state] enabled = true`; grounded recall prompt for specific `"did you see ..."` queries; normal local LLM chat (no robot tools) otherwise | Only for chat / specific recall |

**Precedence guarantees:** repeat echo is first so payload words (`stop
moving`, `take a picture`, `shut down`, etc.) can never trigger actions;
`MOTOR_STOP` is next so "stop" always wins; negated action phrases fall through
to chat instead of triggering motors or shutdown; explicit `WEB_SEARCH` phrases
run before action regexes so `"search the web for how to shut down"` is
searched rather than executed; `SHUTDOWN_COMMAND` requires explicit two-turn
spoken confirmation before powering off; and `SYSTEM_DIAGNOSTICS` is last so
explicit action commands keep precedence. Stage 2 receives only the matching
tool schema (`CATEGORY_TOOL_MAP`); if the LLM returns no tool call, the chatbot
asks for clarification. Regular chat never exposes tools.

**Android remote API entry points:** the Android app does not add voice
categories. Its paired HTTPS `POST /api/v1/control/assistant` sends
`TEXT_QUERY: <text>` to `ai-chatbot.sock`, which enters the same
`answer_question()` router/TTS/follow-up pipeline shown above when the robot
is idle/wake-listening (busy states return `BUSY: <state>`). Pairing speech uses
`ANNOUNCE: <text>` (ordered Piper speech, wake word paused, no history), and
power actions use `POWER_PREP` (quiet cancel + motor stop without the
emergency-stop spoken notice). Pairing/unpairing themselves are app-only; no
voice pairing command categories exist.

## 12. Telemetry Flow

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
`filler_started`/`filler_finished`. Stuck-recording recovery emits
`recording_watchdog_recovery(reason, source, state, elapsed_ms,
was_recording)`, `recording_discarded(reason)`, and
`turn_ended(outcome=discarded)` with no raw audio/text fields. Pulse direct commands add
`diagnostic_completed` (plus `route_selected`/`direct_command_completed` with
`category=SYSTEM_DIAGNOSTICS`) and replace the LLM chain — no
`llm_request_started`/`llm_first_delta` events occur. Suspected diagnostic
misses may add `diagnostic_route_missed(hint, question_chars)` only. Phase 3
web search adds `web_search_completed` (plus
`route_selected`/`direct_command_completed` with `category=WEB_SEARCH`) and
uses local `llm_request_started/completed` only for the grounded summary after
search results are sanitized; source follow-ups and query-empty/error paths do
not call the LLM. Repeat-after-me adds `repeat_command_completed` (plus
`route_selected`/`direct_command_completed` with `category=REPEAT_COMMAND`)
and never calls the LLM or tools; only lengths/enums/timings are recorded.
Vision navigation adds `vision_navigation_started/completed/cancelled` (only
mode/result char length, never object/person names or image content); its
internal VLM requests still emit normal `llm_*` events. Phase A3b visual
clearance is a motor-only subprocess path with no voice turn/telemetry events
(worker/manager logs only; no image content or depth frames are logged).

## 13. Module Ownership / Change Map

| Concern | Owner | Tests |
|---|---|---|
| Chat router / Stage 1 categories / tools / vision navigation | `python/system_tools.py`, `python/fast_vision.py`, `python/world_state.py` | `tests/unit/test_system_tools.py`, `tests/unit/test_vision_navigation.py`, `tests/unit/test_phase_a3_vision_memory.py` |
| Pulse deterministic parser, collectors, formatter, full diagnostic | `python/system_diagnostics.py` | `tests/unit/test_system_diagnostics.py`, `tests/unit/test_voice_metrics.py` corpus invariant |
| Phase 3 Brave client, secret loader, trigger parser, sanitizer, cache | `python/web_search.py` | `tests/unit/test_web_search.py`, `tests/unit/test_voice_metrics.py` |
| Repeat-after-me parser, payload cleaner, config/CLI | `python/repeat_command.py` | `tests/unit/test_repeat_command.py` |
| Turn state, follow-up, cancellation, LLM/VLM client, TTS integration, Pulse/web-search/repeat direct handlers/telemetry | `python/ai-chatbot.py` | `tests/unit/test_chatbot_client.py`, `tests/e2e/test_chatbot_e2e.py`, `tests/unit/test_phase1_voice.py`, `tests/unit/test_system_diagnostics.py`, `tests/unit/test_web_search.py`, `tests/unit/test_repeat_command.py` |
| Sentence chunking, Piper prefetch, process-group cancel | `python/tts_stream.py` | `tests/unit/test_phase1_voice.py` |
| Async motor socket + generation timers + TTL visual hints + explore motion flag | `python/motor_controller.py`, `python/robot_ipc.py` | `tests/unit/test_motor_controller.py`, `tests/e2e/test_motor_e2e.py`, `tests/unit/test_phase1_voice.py`, `tests/unit/test_robot_ipc.py` |
| On-demand explore depth worker, hint math, manager lifecycle | `python/depth_clearance.py`, `python/ai-chatbot.py` | `tests/unit/test_visual_explore.py`, `tests/unit/test_contracts.py` |
| Telemetry schema/privacy/summary | `python/voice_metrics.py` | `tests/unit/test_voice_metrics.py` |
| QML follow-up listening state | `qml/shatrox-display.qml` | `tests/unit/test_phase1_voice.py` config/QML contract test |
| QML root 180-degree display rotation (Head V2.3 inverted panel) | `qml/shatrox-display.qml`, `qml/shatrox-display-start` | `tests/unit/test_contracts.py` QML display-rotation contract |
| Camera orientation `[camera] rotation_180` (default 0 deg for Head V2.3) | `camera_hub.py`, `system_tools.py`, `ai-chatbot.py`, `robot_api.py`, `system_diagnostics.py` | `tests/unit/test_camera_hub.py`, `tests/unit/test_vision_navigation.py`, `tests/unit/test_robot_api.py`, `tests/unit/test_contracts.py` |
| Baseline/bench commands | `scripts-helpers/voice-bench`, `voice-bench-corpus.json` | smoke via Pi runs |
| Human corpus recording | `scripts-helpers/record-human-corpus` | `tests/unit/test_contracts.py` install-contract check |
| Install/config migration + sysctl | `scripts/08-install-services.sh`, `configs/sysctl-ai-robot.conf` | `tests/unit/test_contracts.py` |
| llama-server memory safety | `services/llama-server.service` (`--cache-ram 0`) | `tests/unit/test_contracts.py`, 60-min soak evidence |
| Remote HTTPS API, TLS pairing, tokens, SSE, power, mDNS | `python/robot_api.py`, `services/shatrox-api.service` | `tests/unit/test_robot_api.py`, `tests/unit/test_contracts.py` |
| Camera lease arbitration, MJPEG framing/preemption | `python/camera_lease.py`, `python/robot_api.py`, capture callers | `tests/unit/test_camera_lease.py`, `tests/unit/test_vision_navigation.py`, `tests/unit/test_system_diagnostics.py` |
| Android app (TLS pinning, pairing QR/manual, screens, live MJPEG, power, themes) | `android/` | `android/app/src/test/...`, `android/app/src/androidTest/.../UiScreensTest.kt` |
| Pairing overlay UI | `qml/shatrox-display.qml` | `tests/unit/test_contracts.py` QML path contract, `tests/unit/test_robot_api.py` overlay state |

## 14. Feature Flags and Rollback

| Flag | Production value | Off behavior |
|---|---|---|
| `[conversation] follow_up_enabled` | `true` | Legacy wake-word-only turn taking |
| `[conversation] wake_chime_mode` | `blocking` | `async` starts capture during chime; `off` silent |
| `[streaming] llm_stream` | `true` | Non-streaming `_llamacpp_chat` for chat |
| `[streaming] tts_streaming` | `true` | Legacy `speak` wrapper subprocess path |
| `[telemetry] enabled` | `true` | No JSONL events written (`include_text=false` always default) |
| `[diagnostics] enabled` | `true` (template; code fallback `false`) | Pulse parsing skipped; diagnostic phrases follow existing chat/tool path |
| `[web_search] enabled` | `true` (template; code fallback `false`) | No WEB_SEARCH routing/API calls; search phrases follow local chat path |
| `[repeat_command] enabled` | `true` (template; code fallback `false`) | No REPEAT_COMMAND routing; repeat phrases follow existing chat path |
| `[api] enabled` | `true` (template; code fallback `true`) | `shatrox-api` still answers `/api/v1/health` with `enabled=false`; all other endpoints return HTTP 503 `api_disabled`; no pairing/control/stream from the app |
| `[visual_explore] enabled` | `true` (template; code fallback `false`) | No depth worker spawned; explore runs ultrasonic/APF-only (existing behavior); `model_path`/input/threads/FPS/hint tuning keys also configurable |
| `[camera] rotation_180` | `false` | `false` applies 0-deg software rotation for Head V2.3; `true` restores the legacy Head V1 180-deg camera flip (restart `shatrox-camera`, `ai-chatbot`, `shatrox-api`) |
| `qml/shatrox-display.qml` `displayRotation` | `180` | `0` restores the original upright display mounting (redeploy step 08 + restart `shatrox-display`; keeps overlay `rotate=0`) |

Rollback procedure: edit `/etc/ai-chatbot/config.ini`, set the flags to false
(or `rotation_180 = true` for legacy Head V1 camera orientation), and restart
the affected services (`ai-chatbot`; `shatrox-api` for `[api]`/camera stream;
`shatrox-camera` for camera hub orientation); no schema/database migration is
required. For the display flip, set `displayRotation: 0` in
`qml/shatrox-display.qml`, run `sudo ./setup.sh --force --step 08`, and
restart `shatrox-display`.

## 15. Deployment, Config Migration, and Memory Safety

```mermaid
flowchart LR
    REPO["repo source of truth"] -->|"./deploy-to-rpi.sh"| PI["~/rpi5-rpios-ai-robot on Pi"]
    PI -->|"sudo ./setup.sh --force --step 08"| INST["Install runtime code, QML, services, helpers<br/>includes depth_clearance.py (/usr/local/bin)"]
    INST --> CFG["Config migration: old prompts -> final spoken prompt<br/>threshold 0.3 -> 0.5<br/>audio_auto_gain 15 -> 0; audio_noise_suppression 2 -> 0<br/>adds [diagnostics] keys (enabled=true)<br/>adds [web_search] keys (enabled=true)<br/>adds [repeat_command] keys (enabled=true)<br/>adds [api] keys (enabled=true, TLS/pairing/stream)<br/>adds [visual_explore] keys (enabled=true)<br/>adds camera.rotation_180=false (Head V2.3)<br/>camera nav keys + 280x210 -> 224x168"]
    PI -->|"sudo ./setup.sh --force --step 09"| MODEL["Download + SHA-256 verify ONNX models:<br/>yolo11n_320.onnx + depth_anything_v2_small_uint8.onnx<br/>(depth failure warns; safe fallback)"]
    INST --> SVC["llama-server.service:<br/>--cache-ram 0; drop --cache-reuse 256<br/>shatrox-api.service: HTTPS API"]
    INST --> SYS["/etc/sysctl.d/99-ai-robot.conf:<br/>vm.swappiness = 10"]
    INST --> APIKEY["API init: /etc/ai-chatbot/api-tls/{cert,key,server_id}<br/>api.token (0600); api_tokens.json; qrcode + zeroconf installed"]
    CFG --> RUN["Restart affected services; verify-robot.sh"]
    MODEL --> RUN
    SVC --> RUN
    SYS --> RUN
    APIKEY --> RUN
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
- **Pulse diagnostics:** step 08 installs `system_diagnostics.py` and adds
  missing `[diagnostics]` keys (preserving an explicit `enabled=false`
  rollback); results and package assessment are in
  [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md).
- **Phase 3 web search:** step 08 installs `web_search.py` and adds missing
  `[web_search]` keys (preserving an explicit `enabled=false` rollback); the
  host secret file stays Pi-local and unmodified. Results and rollback checks
  are in [WEB_SEARCH_RESULTS.md](results/WEB_SEARCH_RESULTS.md).
- **Repeat-after-me echo:** step 08 installs `repeat_command.py` and adds
  missing `[repeat_command]` keys (preserving an explicit `enabled=false`
  rollback). Parser/router/Pi validation and rollback are in
  [REPEAT_COMMAND_PLAN.md](plans/REPEAT_COMMAND_PLAN.md).
- **Vision navigation tuning:** step 08 adds `[camera]`
  `nav_capture_timeout_ms`, `nav_jpeg_quality`, `nav_immediate_capture`, and
  migrates the old default `nav_vision_resolution=280x210` to `224x168` while
  preserving explicit custom values. Rollback to the old defaults is config-only
  (`280x210`, `350`, `93`, `false`); benchmark/validation results are in
  [VISION_NAVIGATION_RESULTS.md](results/VISION_NAVIGATION_RESULTS.md).
- **Phase A3b visual clearance:** step 08 installs `depth_clearance.py` and
  adds missing `[visual_explore]` keys (preserving explicit `enabled=false`
  rollback); step 09 downloads and SHA-256 verifies
  `/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx` (27,258,801
  bytes, `fcf51f1b...47f20d`) and warns/falls back if the optional download
  fails. Gate 1 (desk/coexistence/rollback) and Gate 2 (live floor motion)
  validation evidence is in
  [VISUAL_CLEARANCE_RESULTS.md](results/VISUAL_CLEARANCE_RESULTS.md).
- **Android companion / remote API:** step 08 installs `robot_api.py`,
  `camera_lease.py`, `shatrox-api.service`, `qrcode`, and `zeroconf`, and runs
  `robot_api.py --init` to create/preserve TLS material, server ID, bootstrap
  token, and paired token store. Step 08 adds missing `[api]` config keys while
  preserving an explicit `enabled=false` rollback. The QML pairing overlay reads
  `/run/ai-robot/pairing.json` and `pairing-qr.png`. Full details are in
  [ANDROID_APP.md](ANDROID_APP.md), the design in
  [plans/ANDROID_APP_PLAN.md](plans/ANDROID_APP_PLAN.md), and validation in
  [results/ANDROID_APP_RESULTS.md](results/ANDROID_APP_RESULTS.md).
- **Evidence and reproducible helpers:** `scripts-helpers/record-human-corpus`
  records the 30-phrase human corpus; `scripts-helpers/voice-bench` produces
  true-human WER/router results; phone acoustic session/K1 calibration and
  soak gate JSON/CSV reports live under `/var/lib/ai-chatbot/voice-benchmark/`
  on the Pi and are summarized in [VOICE_PHASE1_RESULTS.md](results/VOICE_PHASE1_RESULTS.md).

## 16. Android Companion App and Remote API Flow

The Android app (`android/`, `dev.shatrox.robot`) drives the HTTPS-only
`robot_api.py` service. Pairing is app-driven only; the robot displays the QR
and code on its QML face and speaks through the existing Piper TTS path.

```mermaid
sequenceDiagram
    actor U as User
    participant A as Android app
    participant R as robot_api (HTTPS)
    participant C as ai-chatbot
    participant S as QML robot screen
    participant T as Token store

    A->>R: mDNS discovery (_shatrox._tcp) or /24 local-subnet probe or manual address
    U->>A: Tap Pair
    A->>R: TLS probe + POST /api/v1/pair/request (pinned cert)
    R->>C: STATUS check idle/wake_listening
    R->>S: pairing.json active + QR PNG + 6-digit code + 64-bit safety code + 120 s countdown
    R->>C: ANNOUNCE "Pairing mode. Scan the QR code on my screen or enter the six digit code in the app."
    U->>A: Scan QR (pins cert + fills code) or enter 6-digit code + confirm fingerprint
    A->>R: POST /api/v1/pair {code, device_name, device_id}
    R->>T: store SHA-256(token) + device metadata
    R-->>A: {token, server_id, robot_name, api_version}
    R->>S: pairing.json success state
    R->>C: ANNOUNCE "Your phone is now paired."
    A->>A: Keystore-encrypt token, save single robot profile
```

```mermaid
flowchart LR
    A["Android app<br/>Home / Drive / Assistant / Health / Settings"] -->|"GET /live + /events (SSE) + polling fallback"| R["robot_api HTTPS"]
    A -->|"POST /control/*"| R
    A -->|"GET /camera/latest"| R
    A -->|"GET /camera/stream (MJPEG, Drive / Landscape FPV)"| R
    A -->|"POST /system/power (confirm + hold)"| R
    A -.->|"auto-roam: mDNS + /24 subnet probe (pinned fp + sid)"| R
    R -->|"chatbot socket: STATUS / TEXT_QUERY / ANNOUNCE / POWER_PREP / STOP_MOTION / START_RECORDING / STOP_RECORDING / CAMERA_CAPTURE / RESET"| C["ai-chatbot"]
    R -->|"motor socket: get_status / move / hold_drive / drive_twist / stop / explore / behavior"| M["motor_controller"]
    R -->|"read-only Pulse collectors"| D["system_diagnostics"]
    R -->|"camera_hub stream (fallback: camera_lease + rpicam-vid)"| CAM["Camera Module 3 / shatrox-camera"]
    C -->|"camera_hub snapshot (fallback: camera_capture_slot)"| CAM
    D -->|"camera_hub snapshot (fallback: camera_capture_slot)"| CAM
    V["vision navigation captures"] -->|"camera_hub snapshot (fallback: camera_capture_slot)"| CAM
    R -->|"MJPEG frames"| ST["Android stream client"]
    ST -->|"conflated newest-frame decode + 8 s read timeout + backoff reconnect"| A
    R -->|"202 accepted: POWER_PREP + motor stop + 3 s spoken warning"| PWR["shutdown -h now / systemctl reboot"]
```

- **Token auth:** per-device tokens are returned once at pairing and stored
  hashed (`api_tokens.json`, `0600`); the bootstrap token remains for CLI
  checks. `POST /api/v1/pair/self` revokes the calling device's token and
  re-checks drop any active SSE or MJPEG stream for that token. Pairing uses a
  64-bit safety code (`XXXX-XXXX-XXXX-XXXX`) and fails cleanly on bad codes
  (5-attempt limit), expiry (`pairing_expired` spoken timeout), active pairing
  collision (`409 pairing_already_active`), rate limit (429), and busy robot
  (409, no screen change). No raw tokens/codes are logged.
- **Live camera:** `rpicam-vid --codec mjpeg` per selected Low/Medium/High
  profile; `camera_lease.py` makes the live stream yield when a still capture,
  vision navigation, or full diagnostic needs the camera. App rendering keeps
  only the newest frame and reconnects with backoff; Emergency Stop and drive
  controls use separate HTTPS calls and never wait for the stream.
- **Power:** requires exact `confirm: SHUTDOWN|REBOOT`; the server sends
  `POWER_PREP`, stops motors with fallback, returns 202, and speaks the
  3-second warning before invoking the OS power action. If neither stop path
  can be confirmed, it returns 503 `power_prep_failed` and does not power off.
- **Themes and roaming:** the app ships WCAG AA dark and light Shatrox Tactile
  Amber themes with a System/Light/Dark setting; dynamic Material You colors
  are disabled. `MdnsAdvertiser` rebinds `_shatrox._tcp.local` when the Pi's
  primary IPv4 changes (home Wi-Fi <-> phone hotspot configured via
  `add-wifi.sh`), and the app auto-roams via mDNS plus a bounded `/24`
  local-subnet probe after verifying the pinned certificate fingerprint and
  `server_id`.
