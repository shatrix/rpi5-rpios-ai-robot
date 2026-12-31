# Shatrox Voice Roadmap: Phase 2 and Phase 3

Status: **Phase 2C (Parakeet ASR upgrade) implemented and validated (2026-12-30); Poly Calisto 3200 USB conference speakerphone installed & auto-detecting audio stack implemented (2026-12-31, live Pi 2A/2B acoustic verification next); Phase 3 implemented and validated (2026-12-24); repeat-after-me echo command implemented and validated (2026-12-25)**
Recorded: 2026-12-24 (updated 2026-12-31)

This document preserves the next voice-pipeline phases and their locked
constraints. Phase 0 (baseline/telemetry), Phase 1 (conversational voice
pipeline), the pre-Phase-2 Pulse deterministic self-awareness/diagnostics
layer, Phase 3 Brave web search, and the deterministic repeat-after-me echo
command are implemented and validated; see
[VOICE_PHASE1_RESULTS.md](../results/VOICE_PHASE1_RESULTS.md),
[VOICE_PHASE1_GATE_CLOSURE.md](../results/VOICE_PHASE1_GATE_CLOSURE.md),
[PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](PULSE_SYSTEM_DIAGNOSTICS_PLAN.md),
[PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](../results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md),
[WEB_SEARCH_RESULTS.md](../results/WEB_SEARCH_RESULTS.md), and
[REPEAT_COMMAND_PLAN.md](REPEAT_COMMAND_PLAN.md). The complete command
reference is in [README.md](../../README.md#controls-and-voice-commands) and the
routing/precedence chart is in
[VOICE_ARCHITECTURE.md](../VOICE_ARCHITECTURE.md#11-command-routing-and-precedence).

**Scope:** Phase 2 = acoustic robustness and ASR quality. Phase 2C
(Parakeet ASR) is implemented and validated; the Poly Calisto 3200 USB
conference speakerphone is installed with auto-detecting audio support
(2026-12-31), and live Phase 2A/2B acoustic/AEC verification is next. Phase 3 =
Brave web search -- implemented and validated because it is independent and
feature-flagged. Exact 2A/2B thresholds marked *(proposed)* must be confirmed
before implementation; existing Phase 0/1 gates must never be weakened.

---

## 1. Inherited Rules (from `AGENTS.md`)

Every phase/sub-phase must remain:

- **Additive or measurable-upgrade only**; preserve all existing capabilities.
- **Feature-flagged** with a one-step rollback in `/etc/ai-chatbot/config.ini`.
- **Measured on the real Pi 5 under `llama-server` load** with p50/p95/max,
  success counts, temperature/frequency/throttle/RSS/swap, and artifact/config/
  model hashes.
- **Separately measured quiet and noisy-household conditions**; synthetic TTS
  is a smoke baseline only. True human WER/acoustic/end-turn/barge-in tests use
  real room/mic recordings in `/var/lib/ai-chatbot/voice-corpus/<id>.wav`.
- **Gated:** local `pytest`, `py_compile`, `bash -n`, Pi
  `scripts-helpers/verify-robot.sh` (`FAIL=0`, no new WARN), and 60-minute soak
  gates where applicable. Never lower a gate to pass.
- **Locked hardware/product baseline:** RPi 5 4 GB. Poly Calisto 3200 USB
  conference speakerphone is installed with live Phase 2A/2B acoustic/AEC
  verification pending; legacy USB mic/speakers remain supported automatically
  as fallback, and if AEC fails its gate, keep K1 + follow-up and report. Pinned
  local `llama-server`
  `Qwen3.5-0.8B-UD-Q4_K_XL.gguf` + `mmproj-F16.gguf` unless a measured
  replacement is approved, English only, wake phrase "Hey Jarvis", follow-up
  listening after every reply with 5 s timeout, only shutdown requires spoken
  confirmation.

**Evidence locations:** `/var/lib/ai-chatbot/voice-benchmark/` for reports,
`/var/log/robot-voice-metrics.jsonl` for telemetry, `/var/log/robot-ai.log` and
`journalctl` for state transitions. Reusable regression harnesses live in
[`tools/phase1-gates/`](../../tools/phase1-gates/README.md).

---

## 2. Starting Baseline (End of Phase 1)

| Area | Measured Phase 1 starting point |
|---|---|
| Wake-word false triggers | Threshold **0.5**; **0** `wake_word_detected` events in 60-minute living-room noisy soak (TV on, people talking/moving) |
| K1 cancellation | 20/20 clean; acoustic silence p50 **58.0 ms**, p95 **137.9 ms**, max **139.8 ms** (<=200 ms target) |
| Acoustic TTFA | Output pipeline latency p50 **30.1 ms**, p95 **56.5 ms**; streaming acoustic TTFA p95 **1552.78 ms** vs non-stream **2900.83 ms** (**46.5%** faster) |
| Follow-up | 20/20 accepted without wake word, 20/20 exit, 10/10 timeout/tail guard, 0 tail false transcripts |
| Audio hygiene | Filtered 48k -> 16k decimation (+1.872% of one core), K1 pre-roll 0.3 s, chime modes blocking/async/off |
| Human speech corpus | 30/30 recorded; true human VOSK WER **23.5%**, router category accuracy **21/30 (70.0%)**, ASR p50/p95 **793/991 ms** |
| Memory/thermal | 60-minute fixed baseline: swap growth 0 MiB, `MemAvailable` min 2147 MiB, `llama-server` RSS growth **+0.1 MiB** after 15 min, 0 OOM/restart/throttle, temp 40.8-46.9 C |
| Runtime defaults | `wake_word.threshold=0.5`, `audio_auto_gain=0`, `audio_noise_suppression=0`, `--cache-ram 0`, `vm.swappiness=10` |

Known gaps entering Phase 2/3:

- No software AEC/echo-suppression implementation or acoustic echo gate yet;
  self-echo during sustained TTS/stop-while-moving needs verification.
- Noisy wake/stop recall and false-trigger tradeoff at threshold 0.5 have
  limited dedicated sample size compared with the 60-minute soak.
- Human ASR/router accuracy was 23.5% WER / 70% router on the small-VOSK
  baseline; Phase 2C Parakeet improved this to 6.5% WER / 90.0% router with
  VOSK retained as fallback and stop-control grammar.
- Custom OpenWakeWord training for "Hey Jarvis" is documented as future work
  and not implemented.

Pre-Phase-2 Pulse boundary (implemented): deterministic direct answers cover
own vitals/storage/network/IP/devices/self-check/system info and explicit
`run full diagnostic` without LLM calls. Connectivity questions such as
"are you online" route to Pulse; actual web search intents ("search the web
for ...", "look up ...", weather/news questions) are Phase 3 and do not route
to Pulse. Phase 2A/2B acoustic verification below is now unblocked by the installed Poly
Calisto 3200 speakerphone; Phase 2C ASR is implemented and validated.

Phase 3 Brave web search (implemented ahead of Phase 2): feature-flagged
`[web_search]` direct path with secure secret loading from
`/etc/ai-chatbot/secrets.env` (`0600 root:root`, raw or `BRAVE_API_KEY=...`),
bounded HTTP timeout/result/size limits, sanitized untrusted snippets,
local-LLM grounded summary with source attribution, graceful offline/HTTP/empty
fallback, and privacy-safe telemetry. See
[WEB_SEARCH_RESULTS.md](../results/WEB_SEARCH_RESULTS.md). Phase 3 is independent of
Phase 2; only a final re-run of voice acceptance is recommended if Phase 2
changes ASR/wake behavior.

Repeat-after-me echo command (implemented alongside Phase 3): feature-flagged
`[repeat_command]` Stage 1 `REPEAT_COMMAND` with earliest routing precedence,
deterministic payload extraction/echo, no LLM/tools/network, payload isolation,
and privacy-safe length-only telemetry. See
[REPEAT_COMMAND_PLAN.md](REPEAT_COMMAND_PLAN.md).

Vision navigation hardening/speed (implemented, 2026-12-25): `VISION_SEARCH`
and `VISION_COME_HERE` now wait for settled async motion before capture, stop
motors on all cancel/error paths, retry camera/VLM once then abort cleanly,
restore search heading, search toward the last-seen side, and use faster nav
capture/VLM settings (`224x168`, `--immediate`, `-q 75`, `max_tokens 8`,
exact-token prompts). See
[VISION_NAVIGATION_PLAN.md](VISION_NAVIGATION_PLAN.md) and
[VISION_NAVIGATION_RESULTS.md](../results/VISION_NAVIGATION_RESULTS.md).

---

## 3. Phase 2 - Acoustic Robustness, Wake/Stop Reliability, ASR Quality

Status: **2C implemented and validated (2026-12-30, see [VOICE_PHASE2C_RESULTS.md](../results/VOICE_PHASE2C_RESULTS.md)); Poly Calisto 3200 speakerphone installed (2026-12-31), live 2A/2B acoustic/AEC verification pending**

### Goal

Make voice interaction reliable when the robot is speaking, moving, or in a
normal noisy household, using only the existing USB microphone/speakers and
software processing.

### Workstreams

#### 2A. Software AEC / echo suppression

- Evaluate and integrate a software AEC/echo-suppression path that works with
  the existing USB mic/speakers and audio stack; no hardware purchase.
- Reduce robot TTS self-echo reaching the wake word, VAD/end-of-speech, and
  stop-control listeners.
- Define fallback behavior if AEC cannot meet the gate: keep K1 + follow-up and
  report plainly (locked decision).

**Gate (from Phase 0 targets):**
- **0 false wake/stop triggers during 60 minutes of representative TTS
  playback** (quiet and noisy household separately).
- **20/20 stop-word recall once AEC passes**, without regressions to K1/button
  emergency stop.
- Compare AEC on/off for wake recall, false triggers, VAD end-of-speech latency,
  CPU/RSS/thermal impact, and any audio artifacts; document rollback flag.

#### 2B. Wake/stop reliability in quiet and noisy rooms

- Re-measure wake recall, threshold tradeoff, stop-word recall, and double-clap
  false-trigger rate in quiet and normal household noise at the deployed
  threshold 0.5.
- Verify stop controls while moving/exploring and while TTS is playing or
  echoing; confirm shutdown still requires spoken confirmation and explore does
  not.
- Document whether threshold adjustment is needed after AEC/ASR changes.

**Proposed gate to confirm:**
- Documented quiet/noisy false-wake count and stop-word recall with sample size
  >=20 per condition; no regression from Phase 1 (0 false wakes in 60-min noisy
  soak; 20/20 K1 stop; existing stop-control tests pass).
- 60-minute mixed soak passes all memory/thermal/restart criteria.

#### 2C. ASR / endpointing quality follow-up (implemented & validated, 2026-12-30)

- **Implemented:** Modular `python/asr_engine.py` with **NVIDIA Parakeet TDT-CTC 110M EN-36000 INT8** (`sherpa-onnx`, `num_threads=3`, SHA-256 verified by step 09) as default `[asr] backend = parakeet`, keeping VOSK small for streaming stop-control grammar and one-step rollback (`[asr] backend = vosk`).
- **Measured on Pi 5 (30-phrase real human corpus, `llama-server` active):** human WER dropped **23.5% -> 6.5%** (**-72.3% relative** vs `>=20%` target), router accuracy rose **19/30 (63.3%) / 21/30 (70.0%) -> 27/30 (90.0%)** (vs `>=85%` target), transcription latency improved **795.6 -> 125.9 ms p50** / **994.6 -> 133.7 ms p95** (**6.3x-7.4x faster**), `MemAvailable` `1913-1937 MiB`, `Swap 0 MiB`, `throttled=0x0`, `verify-robot.sh PASS=23 WARN=0 FAIL=0`, and live VOSK rollback verified. See [VOICE_PHASE2C_RESULTS.md](../results/VOICE_PHASE2C_RESULTS.md).
- *Note:* Fine endpointing/VAD re-check and a 60-minute soak can now be run alongside Phase `2A/2B` on the installed Poly Calisto 3200 hardware.

#### 2D. Custom OpenWakeWord (only if needed)

- Keep the spoken wake phrase "Hey Jarvis".
- If false-trigger/recall needs cannot be solved by AEC/threshold tuning,
  document and evaluate custom OpenWakeWord training for "Hey Jarvis";
  otherwise defer and record why.

### Phase 2 feature flags / rollback (2C implemented; 2A/2B names proposed)

- `[audio] aec_enabled = false` (rollback to pre-AEC path, proposed).
- `[wake_word] threshold = 0.5` (keep a known-good value for rollback).
- `[asr] backend = vosk` (implemented one-step rollback from Parakeet to VOSK;
  `[vosk] model_path` remains selectable with the pinned small model preserved).

### Phase 2 evidence to append

- Quiet and noisy gate JSONs under `/var/lib/ai-chatbot/voice-benchmark/`,
  including 60-minute soak CSV/JSON and human-corpus comparison.
- New/updated architecture and gate-closure documentation, plus curated
  repeatable harnesses if new gates are added.

---

## 4. Phase 3 - Brave Web Search Integration

Status: **implemented and validated (2026-12-24)**
Results: [WEB_SEARCH_RESULTS.md](../results/WEB_SEARCH_RESULTS.md)

### Goal

Let Shatrox answer current/web-search questions through the **Brave Search
API** on the Pi, safely and with the same spoken-reply quality and offline
fallback as the rest of the voice stack.

### Locked constraints

- Web search uses **Brave Search API only** (no LAN SearXNG, no headless
  browser on the Pi).
- API key lives on the Pi in `/etc/ai-chatbot/secrets.env` (`0600 root:root`).
  The loader accepts both raw-key and `BRAVE_API_KEY=...` formats (the current
  Pi file uses `BRAVE_API_KEY=...`). Never print, log, or commit the key;
  `python/voice_metrics.py` redacts `brave_api_key`, `api_key`, `query`,
  `prompt`, `snippet`, `snippets`, and text fields.
- Keep local/offline behavior as default; search is a feature-flagged
  deterministic direct path (`WEB_SEARCH`) with no generic LLM tool schema in
  v1 and no robot tools exposed to the local summary model.
- Weather defaults to Celsius with Pi-local `default_location` and optional
  `default_country` (both blank in the public template; no GPS/IP geolocation);
  explicit locations win.
- Existing locked decisions still apply: only shutdown requires spoken
  confirmation, explore does not; "Hey Jarvis" wake phrase; English only.

### Implemented flow

```mermaid
flowchart LR
    U["User question / source follow-up"] --> R["Stage 1 router<br/>explicit search phrases, current-info hints, source follow-up"]
    R -->|"no match"| F["Existing router / local chat"]
    R -->|"source follow-up"| SRC["Remembered source names<br/>no API call"]
    R -->|"query"| C{"In-memory cache hit?"}
    C -->|yes| S["Local llama-server summary<br/>sanitized snippets, no tools, 1-2 sentences"]
    C -->|"no"| K["Secret loader<br/>/etc/ai-chatbot/secrets.env"]
    K --> B["Brave Search API<br/>query + count only; timeout/size/result bounds"]
    B --> P["Parse + sanitize untrusted snippets<br/>strip HTML/URLs/control chars"]
    P --> CACHE["Bounded TTL cache<br/>300 s / 32 entries / memory only"]
    CACHE --> S
    S --> O["Sanitize + source attribution<br/>or grounded snippet fallback"]
    O --> T["Existing TTS / follow-up pipeline"]
    B -->|"timeout/HTTP/empty/invalid"| E["Plain spoken fallback<br/>no fabricated citation"]
    E --> T
```

### Implemented scope

- Feature-flagged `[web_search]` config section (`enabled`, `endpoint`,
  `api_key_file`, `default_location`, `default_country`, `temperature_unit`,
  `timeout`, `max_results`, query/title/snippet bounds, `max_response_bytes`,
  `cache_ttl_seconds`, `cache_max_entries`, `auto_search`, `summary_max_tokens`).
- Deterministic explicit triggers, high-precision current-info hints when
  `auto_search=true`, and local source follow-ups; negations/statements/
  ordinary chat do not trigger external requests.
- Secure secret loader; only sanitized query text + result count leave the Pi;
  timeout/response-size/result bounds; snippets treated as untrusted data and
  passed to the local summary model with no robot tools.
- Spoken answers sanitized (no markdown/URLs) with source name matched to the
  answer facts; deterministic grounded snippet fallback; graceful offline/
  timeout/HTTP/empty/429 fallbacks with no fabricated citation.
- Weather query rewriting with Pi-local defaults, target-unit hints, Brave
  `units`/`country`, snippet/answer unit conversion, and unitless-number guard.
- Graceful offline/timeout/HTTP errors preserving all Phase 1 direct-command
  and voice behavior.

### Validated gates

Results and measurements are recorded in
[WEB_SEARCH_RESULTS.md](../results/WEB_SEARCH_RESULTS.md):

- Secret handling: raw-key and `BRAVE_API_KEY=...` formats tested; key never
  appears in stdout/stderr/logs/telemetry JSONL/Pi repo; telemetry redaction
  verified.
- Mocked Brave API tests in CI for success, cache, timeout, HTTP 429/500,
  malformed/empty/oversized responses, and prompt-injection-style snippets; no
  live key required in CI.
- Live Pi verification with real Brave queries: latency, success counts,
  Celsius weather validation, key-leak audit, and clean fallback behavior.
- Safety: search snippets cannot trigger motor/shutdown/volume tools; summary
  path exposes no tools; privacy review shows only query text leaves the Pi.
- No regressions: full local suite, Pi `verify-robot.sh` (`FAIL=0`, no new
  WARN), Phase 1 gate regressions; no 60-minute soak was run for the on-demand
  search path (documented caveat).
- Rollback: `web_search.enabled = false` returns behavior to local-only chat.

---

## 5. Ordering, Dependencies, and Open Decisions

- **Ordering:** Phase 3 was implemented before Phase 2 at the user's request.
  Phase 2C ASR was implemented and validated on 2026-12-30; the Poly Calisto
  3200 USB conference speakerphone is now installed and live Phase 2A/2B
  acoustic/AEC verification is next. If Phase 2A/2B later changes wake/audio
  behavior, re-run Phase 3 voice acceptance checks against the final audio
  baseline.
- **Phase 3 depended on:** Pi-local secret file format, `requests` (already an
  existing dependency), and the existing local LLM/TTS/follow-up pipeline.
  No new Raspberry Pi OS or pip package was required.
- **Phase 2 open decisions to confirm before coding (2A/2B; 2C resolved):**
  1. Hardware AEC vs supplemental software AEC behavior on the installed Poly
     Calisto 3200 within the 4 GB Pi CPU budget.
  2. Exact 2A/2B numeric targets for noisy wake/stop sample counts.
  3. Whether custom OpenWakeWord training is deferred with 2A/2B.
- **Phase 3 decisions confirmed/implemented (details in
  [WEB_SEARCH_RESULTS.md](../results/WEB_SEARCH_RESULTS.md)):**
  1. Trigger policy: explicit search phrases plus high-precision current-info
     question hints (`auto_search=true`), deterministic routing; no generic LLM
     tool schema in v1. Production template enables the feature, code fallback
     is off for tests/CI.
  2. Citation style: source name only, naturally in the answer; no domains or
     raw URLs spoken. Default result limit is 3 (configurable 1-10). Default
     weather unit is Celsius (`temperature_unit=celsius`) with target-unit
     query/API hints, snippet pre-conversion, explicit conversion, unitless
     number guarding, and citation matched to the result numbers used; weather
     queries without a location use Pi-local `default_location` and optional
     `default_country` (template blank; explicit locations win).
  3. Cache: bounded in-memory TTL cache allowed (300 s, max 32 entries, no disk
     writes); source follow-up questions reuse remembered source names without
     a new API call.
- **Separate hardware track:** the arm upgrade is documented in
  [ARM_UPGRADE_PLAN.md](ARM_UPGRADE_PLAN.md) (planned/not implemented) and is
  independent of these voice phases.

---

## 6. Post-Phase-2 English Stack Upgrade Candidates (2026-12-30 Review)

Status: **Evaluated and parked pending live Phase 2A/2B verification on the installed Poly Calisto 3200 speakerphone.** External model releases, licenses, and file sizes below were verified against GitHub, Hugging Face, and PyPI on 2026-12-30; all third-party Pi 5/Pi 4 WER, RTF, Elo, and RSS claims are **`not verified`** on our hardware until gated locally.

### Summary Verdict for 4 GB Pi 5

- **Keep as-is:** **Parakeet CTC 110M INT8** ASR (`6.5%` human WER, `90.0%` router, `126 ms` p50, `317 MiB` peak, zero silence hallucination) and **`Qwen3.5-0.8B-UD-Q4_K_XL` + `mmproj`** VLM (`1.43 GiB`, `9.2-10.2 tok/s` measured live; losing VLM breaks `what do you see`, `find` System 2 fallback, and `come here` false-positive guarding).
- **Highest-value upgrades:** **TTS naturalness & streaming**, **wake-word recall**, **end-of-turn latency**, and **freeing idle VOSK RAM**.

### Candidate Matrix

| Component | Current Bottleneck | Candidate Upgrade (Verified Source / License / Size) | Trade-Offs & Gating Notes |
|---|---|---|---|
| **TTS (highest naturalness payoff)** | Archived Piper `2023.11.14-2` (`en_US-ryan-medium`); `tts_stream.py` spawns a fresh `piper` process per sentence (reloads `63 MB` ONNX each time) | 1. **OHF-Voice `piper1-gpl` `v1.9.3`** (`2026-12-28`, `aarch64` wheel `34.8 MB`, split-voice streaming, persistent `libpiper`, audition `lessac-high`/`libritts_r-medium`)<br>2. **`gradium/phonon-31m-en`** (`64.5 MB` q8 GGUF / `55.1 MB` q4k, Apache-2.0, Rust `gradium-ai/xn-ptts` 80 ms streaming)<br>3. Backup: **`VoxRT/LinnetTTS` `linnet-en-35m`** (`linnet-tts 0.4.0`, Apache-2.0, `83 MB` fp16) | Piper `1.9.3` is lowest-risk immediate TTFA win. Phonon 31M is the strongest human-naturalness candidate on 4 GB (`not verified` on our Pi: measure RSS, CPU alongside `llama-server`, cancellation, and safe RMS on speaker/dongle). Keep Piper as one-step fallback. Avoid Kokoro-82M (too slow/heavy on Pi 5 CPU). |
| **Idle stop-control RAM** | `ai-chatbot.py` loads VOSK unconditionally at boot even when Parakeet is primary (~`140-198 MiB` idle RAM) | Lazy-load VOSK only when motion starts (or replace stop grammar with a tiny streaming KWS) | Free idle RAM win with zero ASR accuracy trade-off; keep `asr.backend = vosk` rollback intact. |
| **Wake word** | OpenWakeWord `0.6.0` (`hey_jarvis_v0.1.onnx`, 2024); 0 false wakes in 60-min soak but older recall/noise curve | **`livekit/livekit-wakeword` `v2.2.0`** (`2026-12-16`, Apache-2.0, `hey_jarvis.onnx` `7.41 MB`, offline streaming ONNX) | Same wake phrase; drop-in A/B behind config flag with OWW rollback. Wait for Poly Calisto 3200 before tuning thresholds on real room audio. |
| **VAD & end-of-turn** | Fixed `silence_threshold = 1.5 s` in `config/ai-chatbot.ini` adds dead air after commands and cuts mid-sentence pauses | **Silero VAD `v6.3`** (`2026-11-23`; check `pysilero-vad 3.4.1` bundled model) + optional **`pipecat-ai/smart-turn-v3`** (`smart-turn-v3.2-cpu.onnx`, `8.7 MB`, BSD-2) | Wait for Poly Calisto 3200. Watch `Smart Turn v3.2` ARM64 CPU latency (Whisper-Tiny encoder, `not verified` on Pi 5 -- likely `150-400 ms`); compare against simpler Silero v6.3 + adaptive silence timeout. Avoid LiveKit Turn Detector (license restricts to LiveKit Agents; ~`310-340 MiB`). |
| **ASR (optional accuracy escalation)** | Parakeet CTC 110M INT8 is already near-optimal for 4 GB | Only if noisy-room WER still hurts after Calisto 3200: trial **`FluidVoice-Labs/fluid-speech-mini-onnx`** or **`fluid-speech-pro-onnx`** (`CC-BY-4.0`, Pro encoder `746 MB` int8) or **`CohereLabs/cohere-transcribe-2.0-nano`** | Costs `+160-700 MiB` RAM and 2-8x slower latency (`not verified` on our Pi); do not adopt unless noisy household WER/router win clearly justifies reduced soak margin. |
| **LLM / VLM** | `Qwen3.5-0.8B` has weak general knowledge in non-thinking mode (`9.2-10.2 tok/s` measured live) | Text-only alternatives: **`IFM/Jais-3-0.9B`** (Apache-2.0; beat Qwen3.5 `5-2-1` in our English head-to-head at `11.0-11.7 tok/s`, `1.25 GiB`), **`LiquidAI/LFM2.5-1.2B-Instruct`** (non-Apache license), **`openbmb/MiniCPM5-1B`** | All lose VLM vision; do not run two LLMs resident on 4 GB. Keep `Qwen3.5-0.8B + mmproj` as default on 4 GB unless vision is dropped or hardware moves to 8 GB (CM5/Pi 5 8 GB). |

### Recommended Execution Order

1. **Independent software-only wins:** Lazy-load VOSK during motion only; upgrade Piper to persistent `1.9.3` split-voice streaming; run an isolated `/var/lib/ai-chatbot/` spike of **`gradium/phonon-31m-en`** on the Pi speaker.
2. **Acoustic & endpointing upgrades (now unblocked by Poly Calisto 3200):** Complete Phase 2A/2B acoustics & AEC verification first, then A/B **LiveKit WakeWord 2 (`hey_jarvis.onnx`)** and **Silero v6.3** (+ benchmark **Smart Turn v3.2** latency on Pi 5).
3. **Mandatory gates for every swap:** 30 human English clips + noisy household clips, WER/router, p50/p95 ASR & acoustic TTFA, blind listening check (for TTS), `MemAvailable >= 300 MiB`, swap growth `<= 50 MiB`, zero throttling, 60-minute soak, and one-step config rollback.

---

## 7. Related Documents

- [VOICE_ARCHITECTURE.md](../VOICE_ARCHITECTURE.md) - current Phase 1 runtime flows
- [VOICE_PHASE0_BASELINE.md](../results/VOICE_PHASE0_BASELINE.md) - measured baseline and
  Phase 2 input / target origins
- [VOICE_PHASE1_RESULTS.md](../results/VOICE_PHASE1_RESULTS.md) - Phase 1 measurements and
  evidence paths
- [VOICE_PHASE1_GATE_CLOSURE.md](../results/VOICE_PHASE1_GATE_CLOSURE.md) - gate rules and
  closure runbook
- [VOICE_PHASE2C_RESULTS.md](../results/VOICE_PHASE2C_RESULTS.md) - Phase 2C Parakeet CTC
  110M INT8 validation and VOSK rollback
- [ARABIC_EGYPTIAN_FEASIBILITY_SPIKE.md](../results/ARABIC_EGYPTIAN_FEASIBILITY_SPIKE.md) -
  on-device Pi 5 Egyptian Arabic TTS/LLM/ASR feasibility spike (includes live `Jais-3-0.9B` vs `Qwen3.5-0.8B` English head-to-head)
- [../tools/phase1-gates/README.md](../../tools/phase1-gates/README.md) - reusable
  regression harnesses
- [../AGENTS.md](../../AGENTS.md) - locked product decisions and project rules
- [PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](PULSE_SYSTEM_DIAGNOSTICS_PLAN.md) - implemented pre-Phase-2 self-awareness/system diagnostics design and confirmed decisions
- [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](../results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md) - Pulse local/Pi validation results and package assessment
- [WEB_SEARCH_RESULTS.md](../results/WEB_SEARCH_RESULTS.md) - Phase 3 Brave web-search decisions, implementation, validation, and rollback
