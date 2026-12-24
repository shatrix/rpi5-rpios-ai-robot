# Shatrox Voice Pipeline Architecture (Phase 1 + Pulse + Phase 3 Web Search)

This document is the source of truth for the runtime voice flow after Phase 0
(telemetry/baseline), Phase 1 (follow-up, streaming LLM -> Piper, unified
cancellation, non-blocking actions, audio hygiene), the pre-Phase-2 Pulse
deterministic self-awareness/diagnostics layer, and Phase 3 Brave web search.
It complements the code in `python/ai-chatbot.py`,
`python/system_diagnostics.py`, `python/web_search.py`,
`python/system_tools.py`, `python/tts_stream.py`,
`python/motor_controller.py`, `python/voice_metrics.py`, and
`qml/shatrox-display.qml`.

Related docs:
- [VOICE_PHASE0_BASELINE.md](VOICE_PHASE0_BASELINE.md) - measured pre-Phase-1 baseline
- [VOICE_PHASE1_RESULTS.md](VOICE_PHASE1_RESULTS.md) - Phase 1 measured results, evidence, and passed gate status
- [VOICE_PHASE1_GATE_CLOSURE.md](VOICE_PHASE1_GATE_CLOSURE.md) - gate-closure runbook (all gates passed 2026-12-24)
- [PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](PULSE_SYSTEM_DIAGNOSTICS_PLAN.md) - Pulse design/decisions
- [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md) - Pulse live measurements and validation
- [WEB_SEARCH_RESULTS.md](WEB_SEARCH_RESULTS.md) - Phase 3 Brave web-search results, privacy, and rollback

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
    PULSE["Pulse system_diagnostics.py<br/>deterministic parser + read-only collectors"]
    WEB["web_search.py<br/>Brave client + sanitizer<br/>grounded summary path"]
    BRAVE["Brave Search API<br/>api.search.brave.com<br/>query text only"]
    QML["QML Tactile Amber face<br/>state.json / motion.json"]
    MET["VoiceMetrics<br/>/var/log/robot-voice-metrics.jsonl"]
    CFG["/etc/ai-chatbot/config.ini<br/>[conversation] [streaming] [telemetry]<br/>[diagnostics] [web_search]"]

    MIC --> WAKE
    WAKE --> ASR
    ASR --> ROUTER
    ROUTER -->|"direct commands"| ACT
    ROUTER -->|"SYSTEM_DIAGNOSTICS direct"| PULSE
    ROUTER -->|"WEB_SEARCH direct"| WEB
    WEB -->|"sanitized snippets / summary prompt"| LLM
    WEB -->|"query + count only"| BRAVE
    ROUTER -->|"chat / tools"| LLM
    LLM -->|"SSE deltas"| CHUNK
    CHUNK --> TTS
    ROUTER -->|"direct reply text"| TTS
    PULSE -->|"direct reply text"| TTS
    WEB -->|"spoken reply"| TTS
    TTS --> SPK
    ACT --> QML
    WAKE --> QML
    ROUTER --> QML
    WAKE --> MET
    ROUTER --> MET
    PULSE --> MET
    WEB --> MET
    TTS --> MET
    ACT --> MET
    CFG -.-> ROUTER
    CFG -.-> WAKE
    CFG -.-> TTS
    CFG -.-> PULSE
    CFG -.-> WEB
```

Key processes:

| Process / file | Owns | Notes |
|---|---|---|
| `ai-chatbot.py` | Audio stream, wake loop, recording, ASR, router, turn state, cancellation, follow-up | Single audio thread reads 48 kHz chunks; post-recording worker runs transcribe/route/LLM/TTS under `_processing_lock`; direct `SYSTEM_DIAGNOSTICS` handler bypasses LLM |
| `system_diagnostics.py` | Pulse deterministic parser, read-only collectors, formatter, full diagnostic | Normalizes transcripts, compiled regex/keyword rules with general-knowledge/negative guards, fixed subprocess timeouts/no shell, warning-first <=2-sentence output, safe miss-hint telemetry |
| `web_search.py` | Brave Search API client, secret loader, trigger parser, sanitizer, prompt/fallback helpers | Query text/count only leaves Pi; raw/prefixed key file formats; bounded timeout/results/size; in-memory TTL cache; snippets treated as untrusted data; no robot tools exposed; optional default-location weather rewrite and Celsius/Fahrenheit conversion |
| `tts_stream.py` | `SentenceChunker` and `TTSStreamer` synthesis/playback threads | Per-sentence Piper prefetch while previous sentence plays; process-group cancel; only fully played sentences enter history |
| `motor_controller.py` | PCA9685 motors, ultrasonic safety, motion JSON, motor Unix socket | Timed socket moves/turns ACK immediately (`async: true`); generation-checked stop timer |
| `system_tools.py` | Tool functions, command regex category detection, Pulse Stage 1 category, motor socket client | Naturalized response text before TTS; Pulse checked last so explicit action commands keep precedence; vision cancel events |
| `voice_metrics.py` | Privacy-aware JSONL telemetry and summarizer | `include_text=false` by default; text/secret fields redacted |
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
    T["Completed VOSK transcript"] --> N["Normalize:<br/>contractions, aliases, wake/filler prefixes"]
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
  (`MOTOR_STOP`, `SHUTDOWN_COMMAND`, `CAMERA_COMMAND`, etc.) retain precedence.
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
  upside-down JPEG capture that is validated and deleted. It never moves
  motors, changes volume/mixer, saves user photos, or shuts down. Camera
  missing skips capture with a warning.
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
    T["Completed VOSK transcript"] --> R["Router: explicit search phrases<br/>or high-precision current-info hints<br/>or source follow-up"]
    R -->|"no match"| F["Existing local chat / tools"]
    R -->|"source follow-up"| SRC["Remembered source names<br/>local answer, no API call"]
    R -->|"web query"| C{"Cache hit?"}
    C -->|yes| SUM
    C -->|no| K["Secret loader<br/>/etc/ai-chatbot/secrets.env<br/>raw key or BRAVE_API_KEY=..."]
    K --> B["Brave API request<br/>q + count only; timeout/byte/result limits"]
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
  Existing action commands keep precedence; `are you online` remains Pulse
  diagnostics. DATE/TIME regexes use word boundaries so "today"/"uptime" are
  not misrouted. Weather/forecast queries without a location get Pi-local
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
  telemetry. Only sanitized query text + result count leave the Pi to Brave;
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

## 9. Telemetry Flow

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
`filler_started`/`filler_finished`. Pulse direct commands add
`diagnostic_completed` (plus `route_selected`/`direct_command_completed` with
`category=SYSTEM_DIAGNOSTICS`) and replace the LLM chain — no
`llm_request_started`/`llm_first_delta` events occur. Suspected diagnostic
misses may add `diagnostic_route_missed(hint, question_chars)` only. Phase 3
web search adds `web_search_completed` (plus
`route_selected`/`direct_command_completed` with `category=WEB_SEARCH`) and
uses local `llm_request_started/completed` only for the grounded summary after
search results are sanitized; source follow-ups and query-empty/error paths do
not call the LLM.

## 10. Module Ownership / Change Map

| Concern | Owner | Tests |
|---|---|---|
| Chat router / Stage 1 categories / tools | `python/system_tools.py` | `tests/unit/test_system_tools.py` |
| Pulse deterministic parser, collectors, formatter, full diagnostic | `python/system_diagnostics.py` | `tests/unit/test_system_diagnostics.py`, `tests/unit/test_voice_metrics.py` corpus invariant |
| Phase 3 Brave client, secret loader, trigger parser, sanitizer, cache | `python/web_search.py` | `tests/unit/test_web_search.py`, `tests/unit/test_voice_metrics.py` |
| Turn state, follow-up, cancellation, LLM/VLM client, TTS integration, Pulse/web-search direct handlers/telemetry | `python/ai-chatbot.py` | `tests/unit/test_chatbot_client.py`, `tests/e2e/test_chatbot_e2e.py`, `tests/unit/test_phase1_voice.py`, `tests/unit/test_system_diagnostics.py`, `tests/unit/test_web_search.py` |
| Sentence chunking, Piper prefetch, process-group cancel | `python/tts_stream.py` | `tests/unit/test_phase1_voice.py` |
| Async motor socket + generation timers | `python/motor_controller.py` | `tests/unit/test_motor_controller.py`, `tests/e2e/test_motor_e2e.py`, `tests/unit/test_phase1_voice.py` |
| Telemetry schema/privacy/summary | `python/voice_metrics.py` | `tests/unit/test_voice_metrics.py` |
| QML follow-up listening state | `qml/shatrox-display.qml` | `tests/unit/test_phase1_voice.py` config/QML contract test |
| Baseline/bench commands | `scripts-helpers/voice-bench`, `voice-bench-corpus.json` | smoke via Pi runs |
| Human corpus recording | `scripts-helpers/record-human-corpus` | `tests/unit/test_contracts.py` install-contract check |
| Install/config migration + sysctl | `scripts/08-install-services.sh`, `configs/sysctl-ai-robot.conf` | `tests/unit/test_contracts.py` |
| llama-server memory safety | `services/llama-server.service` (`--cache-ram 0`) | `tests/unit/test_contracts.py`, 60-min soak evidence |

## 11. Feature Flags and Rollback

| Flag | Production value | Off behavior |
|---|---|---|
| `[conversation] follow_up_enabled` | `true` | Legacy wake-word-only turn taking |
| `[conversation] wake_chime_mode` | `blocking` | `async` starts capture during chime; `off` silent |
| `[streaming] llm_stream` | `true` | Non-streaming `_llamacpp_chat` for chat |
| `[streaming] tts_streaming` | `true` | Legacy `speak` wrapper subprocess path |
| `[telemetry] enabled` | `true` | No JSONL events written (`include_text=false` always default) |
| `[diagnostics] enabled` | `true` (template; code fallback `false`) | Pulse parsing skipped; diagnostic phrases follow existing chat/tool path |
| `[web_search] enabled` | `true` (template; code fallback `false`) | No WEB_SEARCH routing/API calls; search phrases follow local chat path |

Rollback procedure: edit `/etc/ai-chatbot/config.ini`, set the flags to false,
and `sudo systemctl restart ai-chatbot`; no schema/database migration is
required.

## 12. Deployment, Config Migration, and Memory Safety

```mermaid
flowchart LR
    REPO["repo source of truth"] -->|"./deploy-to-rpi.sh"| PI["~/rpi5-rpios-ai-robot on Pi"]
    PI -->|"sudo ./setup.sh --force --step 08"| INST["Install runtime code, QML, services, helpers"]
    INST --> CFG["Config migration: old prompts -> final spoken prompt<br/>threshold 0.3 -> 0.5<br/>audio_auto_gain 15 -> 0; audio_noise_suppression 2 -> 0<br/>adds [diagnostics] keys (enabled=true)<br/>adds [web_search] keys (enabled=true)"]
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
- **Pulse diagnostics:** step 08 installs `system_diagnostics.py` and adds
  missing `[diagnostics]` keys (preserving an explicit `enabled=false`
  rollback); results and package assessment are in
  [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md).
- **Phase 3 web search:** step 08 installs `web_search.py` and adds missing
  `[web_search]` keys (preserving an explicit `enabled=false` rollback); the
  host secret file stays Pi-local and unmodified. Results and rollback checks
  are in [WEB_SEARCH_RESULTS.md](WEB_SEARCH_RESULTS.md).
- **Evidence and reproducible helpers:** `scripts-helpers/record-human-corpus`
  records the 30-phrase human corpus; `scripts-helpers/voice-bench` produces
  true-human WER/router results; phone acoustic session/K1 calibration and
  soak gate JSON/CSV reports live under `/var/lib/ai-chatbot/voice-benchmark/`
  on the Pi and are summarized in [VOICE_PHASE1_RESULTS.md](VOICE_PHASE1_RESULTS.md).
