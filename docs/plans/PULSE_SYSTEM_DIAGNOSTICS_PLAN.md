# Pulse - System Self-Awareness & Diagnostics

Status: **implemented and validated** (2026-12-24)
Measured results: [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](../results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md)

**Pulse** is a fast, deterministic, read-only self-awareness layer for Shatrox.
It lets Jarvis answer questions about its own health, connected hardware,
network, local IP, storage, services, and runtime state as **Stage 1 system
commands** — without a `llama-server` round-trip for the common phrasings.

This is an implemented pre-Phase-2 feature. It is additive to existing direct
commands (time/date/distance/stop/camera/motor) and does not replace Phase 2
acoustic work or Phase 3 Brave web search.

Related documents:
- [VOICE_ARCHITECTURE.md](../VOICE_ARCHITECTURE.md) - current routing/runtime flow
- [VOICE_PHASE1_RESULTS.md](../results/VOICE_PHASE1_RESULTS.md) - measured baseline
- [VOICE_ROADMAP.md](VOICE_ROADMAP.md) - implemented Phase 2C/3 voice work and deferred Phase 2A/2B acoustic work
- [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](../results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md) - Pi live measurements, gates, and package notes
- [VERIFICATION_GUIDE.md](../../VERIFICATION_GUIDE.md) - on-device verification

---

## 1. Desired Behavior (Like Jarvis / EV)

The robot should feel aware of itself and answer in plain, honest spoken
language in under a second on the direct path, for example:

- "Check your vitals." -> "I'm at 44 degrees, memory and CPU look healthy, and
  there's no power or thermal throttling. I've been up for about 56 minutes."
- "Do a test for your connected devices." -> "All services are running; the
  motor controller, ultrasonic sensors, camera, and USB audio are present. I
  can run a deeper hardware test if you want."
- "Do you have internet connection?" -> "Yes, I'm online through Wi-Fi."
- "What is your local IP address?" -> "My local address is `<LAN_IP>` on
  `wlan0`."
- "What's the current used storage?" -> "Storage is 3 percent used: about 12
  gigabytes of 503, with 470 gigabytes free."
- "How is your memory?" / "What's your CPU temperature?" / "Are you
  throttled?" / "How long have you been running?" -> individual vitals.
- "Check your devices and internet." -> combined short answer.
- "Check yourself" / "Run a self diagnostic" / "System status" -> aggregate
  health summary with warnings first.

### Tone and accuracy rules

- **Never fabricate a metric.** If a sensor/command is unavailable, say so
  plainly (for example motor battery voltage is not currently sensed).
- **Lead with problems** if temperature/throttling/disk/services are unhealthy;
  otherwise start with the direct answer.
- **Default to at most two short spoken sentences**, matching the existing
  response rubric. Warnings may replace a second informational sentence.
- **Warnings first:** undervoltage/throttling, critical temperature, storage
  >90%, failed services, offline state.
- **No raw command output, markdown, units with excessive decimals, or local
  file paths** in spoken replies.
- **Local IP only** for IP questions; never return a public IP unless a future
  explicit feature adds it.
- **No actions from diagnostics:** reading health never starts motors,
  changes volume, captures/saves a photo, or shuts down. "Run a device test"
  is read-only unless a separately confirmed deep-test command is added.

---

## 2. Research Summary

### Deterministic routing for voice latency

Research on voice-agent routing consistently recommends a **pattern-first
router with LLM fallback**:

- Normalize text, then use compiled regexes/keyword sets and short-circuiting
  rules for known intents; deterministic routing can stay in single-digit
  milliseconds at p95, compared with hundreds of milliseconds to seconds for
  an LLM classification call.
- Keep deterministic rules coarse and high-precision; send only true ambiguity
  to the LLM fallback. Track match/no-match/multi-match outcomes so rules can
  be improved from real misses without logging raw private text.
- Classification must finish on the completed utterance/turn; do not classify
  partial transcripts repeatedly. If a fallback classifier is slow, answer
  with the LLM path rather than leaving long silence.
- Guard against false positives with negative examples (for example general
  knowledge questions containing "memory", "internet", "IP", or "storage").
- Build capability wording from what is actually wired up; only the
  deterministic collector may report a metric/action as done.

Useful references reviewed:
- Raspberry Pi OS documentation (`vcgencmd`, `df`, `vcgencmd get_throttled`,
  Pi 5 PMIC ADC): https://www.raspberrypi.com/documentation/computers/os.html
- Pattern-first deterministic router with LLM fallback:
  https://www.craftedbydaniel.com/blog/my-voice-router-that-refuses-to-think-patternfirst-multiagent-orchestration-for-subsecond-latency
- Deterministic command matching:
  https://coentrify.com/standards/ai/match-known-commands-deterministically-classify-the-rest
- Voice intent classification before the LLM:
  https://micdrop.dev/blog/intent-classification-voice-agent
- Raspberry Pi health-check command examples:
  https://github.com/tagawa/Pi-Health-Check

### Raspberry Pi 5 read-only command/data research (verified on this Pi)

Verified available/readable sources on the target robot:

- `vcgencmd measure_temp` -> `temp=44.4'C`
- `vcgencmd get_throttled` -> `throttled=0x0` (bit mask for undervoltage/freq
  cap/thermal/soft-limit; decode both current and since-boot bits)
- `vcgencmd measure_clock arm` -> current CPU frequency in Hz
- `vcgencmd pmic_read_adc EXT5V_V` -> Pi 5 5V input rail voltage reading
- `/proc/loadavg`, `/proc/meminfo`, `/proc/uptime`, `/proc/swaps`
- `df -B1 /` / `shutil.disk_usage('/')` -> root/NVMe capacity/used/free
- `ip -j -4 addr show` and `ip route show default` -> interface/local IPv4
- `nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device status` -> Wi-Fi/Ethernet
  state (preferred over `iwgetid`, which is not installed)
- `rpicam-hello --list-cameras` -> detects IMX708 quickly without capturing
- `aplay -l`, `arecord -l`, `amixer -c <card> sget <Speaker|PCM|Master>` -> USB
  audio presence and auto-detected playback mixer state (supports both USB
  conference speakerphones such as Poly Calisto 3200 using `PCM` and legacy USB
  audio adapters using `Speaker`). Note: while `ai-chatbot` holds the microphone,
  `arecord -l` reports `Subdevices: 0/1`; this is expected/busy, not a
  microphone fault. Use service/card presence rather than trying to open the
  busy capture device.
- `systemctl is-active ...` for the 8 services + `llama-server`, motor Unix
  socket `get_status` for PCA9685/ultrasonic health, and `lsusb` for USB
  devices.
- `vcgencmd` is Pi-specific; wrappers must handle missing commands gracefully.

Motor battery voltage is **not currently measured** by hardware; Phase 1 has
no motor-battery ADC. Pulse must report that honestly (or optionally add an
INA219 later as a separate hardware change).

---

## 3. Architecture

```mermaid
flowchart LR
    A["VOSK transcript"] --> B["Normalize text"]
    B --> C["Stage 1 Pulse rule ladder<br/>compiled regex + keyword scoring"]
    C -->|"high confidence"| D["Parse one or more intents"]
    C -->|"low confidence / no match"| E["Existing route / LLM fallback"]
    D --> F["system_diagnostics.py<br/>read-only collectors"]
    F --> G["Structured result + warnings"]
    G --> H["Natural spoken formatter (<=2 sentences)"]
    H --> I["Existing TTS / follow-up pipeline"]
    G --> J["Telemetry: route/diagnostic timing<br/>no secrets/IP values"]
```

### Files as implemented

| File | Change |
|---|---|
| `python/system_diagnostics.py` (new) | Deterministic parser (`parse_command`), safe read-only collectors, spoken formatter, `run_command`, `diagnostic_miss_hint`, tool-ready `get_system_status` |
| `python/system_tools.py` | Add `SYSTEM_DIAGNOSTICS` Stage 1 category (checked last so action commands keep precedence), config-aware diagnostics threshold, wrappers |
| `python/ai-chatbot.py` | Direct handler for `SYSTEM_DIAGNOSTICS` before Stage 2 LLM/tool path; `diagnostic_completed` + `direct_command_completed` telemetry; privacy-safe missed-route hint; naturalized reply + existing TTS/follow-up |
| `config/ai-chatbot.ini` | Add `[diagnostics]` section (template `enabled = true`; code defaults off for tests/CI); setup migration adds missing keys |
| `scripts/08-install-services.sh` | Installs `/usr/local/bin/system_diagnostics.py` (0644) and migrates `[diagnostics]` keys |
| `scripts-helpers/voice-bench-corpus.json` | 147 positive diagnostic fixtures, 70 negative/guard fixtures, 3 privacy-safe miss-hint fixtures |
| `tests/unit/test_system_diagnostics.py`, `tests/e2e/test_chatbot_e2e.py`, `tests/unit/test_contracts.py` | Parser/gate, collector, formatter, privacy, timeout, no-LLM, telemetry, rollback, install/migration tests |
| `docs/VOICE_ARCHITECTURE.md`, `VERIFICATION_GUIDE.md`, `README.md`, `AGENTS.md`, `docs/plans/VOICE_ROADMAP.md` | Flow diagram, config keys, examples, verification commands, package notes; kept in sync |

No new external Python packages are required. Use stdlib plus existing
`requests` only if needed for an optional HTTP health check; prefer
`urllib`/sockets for tiny probes. No `shell=True`; fixed argument lists only;
all commands wrapped with short timeouts (e.g., 0.5-2.0 s).

---

## 4. Intent Schema and Phrase Coverage

Feature name: **Pulse**. Stage 1 category: **`SYSTEM_DIAGNOSTICS`**.
Sub-intents are a set so combined questions work:

| Sub-intent | Example phrasings (to build a broader phrase library) | Primary source |
|---|---|---|
| `vitals` | "check your vitals", "check your vital signs", "how are you feeling", "are you healthy", "how's your health", "what's your CPU temperature", "are you hot", "how much RAM do you have", "how is your memory", "how much swap", "how long have you been running", "what's your uptime", "are you throttled", "is your power okay" | `/sys/class/thermal`, `vcgencmd`, `/proc/meminfo`, `/proc/loadavg`, `/proc/uptime`, `/proc/swaps`, PMIC 5V rail |
| `storage` | "what's the current used storage", "how much storage is used", "how much disk space is left", "check storage", "is your disk full", "how much free space" | `shutil.disk_usage('/')`; optional bounded app-dir breakdown |
| `network` | "do you have internet connection", "are you online", "are you connected", "is the internet down", "is Wi-Fi connected", "check network", "do you have network" | default route, `nmcli`, short TCP/DNS probe |
| `ip` | "what is your local IP address", "what's your IP", "what is your IP address", "local IP", "which IP are you using", "what address are you on", "what interface are you on" | `ip -j -4 addr show` + default route; LAN IPv4 only |
| `devices` | "do a test/check for connected devices", "check your devices", "check your hardware", "check your peripherals", "are your motors working", "is your camera working", "is the microphone working", "is the speaker working", "is the display working", "are all services running", "check your systems" | services, audio/camera/motor/sensor surface checks, USB devices |
| `self_check` / `status` | "check yourself", "self check", "system status", "status report", "run a diagnostic", "run diagnostics", "do a system check", "what's your status", "everything okay" | aggregate `vitals` + `storage` + `network` + `devices` (warning-first summary) |
| `system_info` | "what hardware are you", "what model are you", "what operating system do you run", "how long have you been running", "what's your hostname" | Pi model/kernel/OS, hostname (keep hostname out of telemetry), uptime |

Also expose these as tool-like structured operations for future use (and
optional LLM fallback):

- `get_system_status(checks: list[str])` -> structured JSON/dict + spoken text
- Individual deterministic sub-intents above

### Parser design

1. **Normalize**:
   - lowercase, collapse whitespace, strip punctuation/control chars;
   - strip wake/filler prefixes (`hey jarvis`, `jarvis`, `can you`, `could you`,
     `would you`, `please`, `tell me`, `do`, `run`, `give me`);
   - normalize contractions (`what's` -> `what is`, `how's` -> `how is`);
   - normalize ASR-friendly variants: `i p`/`ip address`/`ip adress`, `wi fi`
     -> `wifi`, `ram`/`memory`, `disc`/`disk`, `diagnostic(s)`, `self check`;
   - preserve quantity/qualifier words (`local`, `current`, `free`, `used`).

2. **Rule ladder with compiled patterns + token scoring**:
   - Each rule returns `{intents: [...], score, rule_id}`.
   - Strong phrase matches (e.g. `check your vitals`, `what is your local ip
     address`, `do you have internet connection`, `what is the current used
     storage`, `check your devices`, `check yourself`) get high confidence.
   - Token combinations require a **self/device context** plus a domain noun
     (e.g. `storage`/`disk`/`space` + `used`/`free`/`left`/`check`; `internet`/
     `online` + `you`/`have`/`connection`/`connected`; `ip` + `your`/`local`/
     `address`/`which`; `memory`/`ram` + `your`/`how much`/`usage`).
   - Explicit negative/guard rules prevent hijacking:
     - general trivia (`what is the internet`, `how does memory work`,
       `what is an ip address` unless clearly asking the robot's own address
       — for this first version prefer LLM fallback for ambiguous general
       knowledge);
     - unrelated actions (`set volume`, `shut down`, `take a picture`,
       `stop`, `find my phone`);
     - negated requests (`don't check`, `never mind`, `stop diagnostics`)
       fall through or respond safely.
   - Threshold and precedence: require a configurable confidence threshold
     (target `0.75`); on tie/ambiguity prefer explicit command category
     (`MOTOR_STOP`, `SHUTDOWN_COMMAND`, `CAMERA_COMMAND`, etc.) over Pulse;
     multi-match of distinct diagnostic intents combines results in a fixed
     order (`self_check/status` first if present; otherwise `vitals`, `ip`,
     `network`, `storage`, `devices`, `system_info`) and caps to at most ~3
     detailed sections or summarizes.

3. **No-match / observability**:
   - Record `route_selected` with `category="SYSTEM_DIAGNOSTICS"` and
     `route="command"`; include matched `intents` list/count and rule id in
     the new `diagnostic_completed` event, **not raw text**.
   - Log counts of no-match/multi-match (without raw transcripts/PII) so real
     misses can be added to the fixture corpus later.
   - Keep routing decision target **<5 ms p95**; no LLM call for matched
     queries; `llm_request_started` must stay absent.

4. **Fallback**:
   - If no strong match, do not guess: existing chat/LLM path handles it.
   - Optional later scoped `get_system_status` tool can be offered only for a
     broad low-confidence diagnostic hint if real misses remain; it must return
     real collector data and never fabricate. Do not make it the primary path.

---

## 5. Data Collectors (Read-Only, Safe)

All collectors return a structured dict, are independently testable, and use
per-operation timeouts. They never write files, change audio settings, move
motors, take photos, or call an LLM.

### 5.1 Vitals

- CPU temperature from `/sys/class/thermal/thermal_zone0/temp` fallback
  `vcgencmd measure_temp`.
- CPU frequency from `/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq`
  fallback `vcgencmd measure_clock arm`.
- Throttle/undervoltage bits from `vcgencmd get_throttled` decoded into
  human categories (current vs since-boot; `0x0` healthy).
- Pi 5 5V input rail `vcgencmd pmic_read_adc EXT5V_V` when available; report
  under-voltage warning only through decoded/defined thresholds.
- Memory: `MemTotal`, `MemAvailable`, `MemFree`, buffers/cache from
  `/proc/meminfo`; swap from `/proc/swaps` and/or `SwapFree`.
- Load average and uptime from `/proc/loadavg` and `/proc/uptime`.
- Optional: CPU idle/usage snapshot (not required for v1).
- Battery: report "not available" honestly (`motor battery voltage is not
  sensed`); do not reuse Pi 5V rail as motor battery.

Spoken shape: concise numbers rounded to useful precision (C, GB/MB,
minutes/hours), warnings first.

### 5.2 Storage

- Root filesystem usage via `shutil.disk_usage('/')`: used/total/free and
  percentage; unit formatting KB/MB/GB/TB.
- Optional bounded app footprint (`/var/lib/ai-chatbot/voice-benchmark`,
  `/var/lib/ai-chatbot/voice-corpus`, `/var/log/robot-voice-metrics.jsonl`,
  model directory) only if fast and timeout-guarded; skip on timeout.
- Warn if free percentage/used threshold is unhealthy (proposed >85% warn,
  >90% critical; confirm in config).
- Do not run destructive disk checks (`badblocks`, `fsck`, write tests) in
  Pulse; those require explicit maintenance commands.

### 5.3 Network / Internet

- Interface state and default route via `ip -j route show default` and
  `nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device status`.
- Local IPv4 via `ip -j -4 addr show`; choose address on default-route
  interface, exclude `lo`; report interface name; speak private/LAN IPv4 only.
- Internet probe: short timeout (default ~0.8 s) TCP connect to a configurable
  public endpoint/port (proposed `1.1.1.1:443`, no HTTP payload sent), plus
  DNS resolution check if desired; distinguish "local network up, internet
  unreachable" from "offline". Configurable in `[diagnostics]`; never log
  public IP or send user data.
- Wi-Fi signal/SSID optional for terminal/QML, but avoid speaking SSID by
  default; no public IP lookup.
- Note: "are you online" is a Pulse connectivity question; "search the web
  for..." belongs to Phase 3 Brave search. Coordinate precedence with the
  Phase 3 roadmap.

### 5.4 Device / Service Check

Default quick read-only check (target <=1.5 s total; ideally <500 ms):

- `systemctl is-active` for `llama-server`, `ai-chatbot`,
  `shatrox-buttons`, `shatrox-display`, `shatrox-touch-monitor`,
  `shatrox-volume-monitor`, `shatrox-motor-control`, `startup-sound`;
  optional `llama-server /health` GET with 0.5 s timeout.
- Motor controller/ultrasonics via existing motor Unix socket `get_status`
  (cached sensor reads; never call move commands); I2C PCA9685 at `0x40`
  inferred from motor service/socket health (avoid racing the controller's
  I2C transactions).
- USB audio: `/proc/asound/cards`, `aplay -l`, `amixer` speaker state;
  capture device presence from `/proc/asound/cards` / `arecord -l` while
  interpreting `Subdevices: 0/1` as "in use by ai-chatbot" when the service is
  active, not as missing hardware.
- Camera: `rpicam-hello --list-cameras` quick presence check (no image file);
  a deep capture test is optional explicit mode.
- Display/QML, buttons/touch/volume services via `systemctl is-active` + IPC
  schema/readability check; GPIO consumers via optional `gpioinfo -c
  gpiochip4` if available.
- USB devices via `lsusb` (summarize adapter/camera presence if needed).
- Optional output: "All 8 services are running, camera/audio/motor/sensors
  respond. No problems found." or list failed items first; no deep dump.

Optional **deep self-test** (explicit phrase `run full diagnostic` / `deep
test`; not default; safe, read-only/no-motion):
- Reuse safe checks from `verify-robot.sh` (camera capture to temp, llama
  health/text/tool/vision SLA?) but avoid long/heavy VLM or audio playback that
  would interrupt the user; keep an overall timeout and report which checks
  ran/skipped. Never trigger motors from voice self-test; floor motion remains
  a separate manually confirmed gate.

### 5.5 System Identity / Info

- Pi model/revision from `/proc/device-tree/model` or `/proc/cpuinfo`; OS from
  `/etc/os-release`; kernel from `os.uname()`; hostname via `socket.gethostname()`
  (not logged in telemetry by default); uptime.
- "What hardware are you?" can be answered directly without LLM; keep
  technical identifiers compact and spoken-friendly.

---

## 6. Spoken Formatting and Examples

Formatter takes structured results + warnings and produces natural plain ASCII
text (existing `_sanitize_spoken_text` also runs). Examples (values
illustrative):

| Query | Draft reply |
|---|---|
| "Check your vitals." | "I'm at 44 degrees with no throttling or undervoltage, and I have about 2.4 gigabytes of RAM available. I've been up for about 56 minutes." |
| "Are you throttled?" | "No, power and thermal throttling are clear right now." |
| "How much RAM do you have?" | "I have about 2.4 gigabytes of memory available out of 4 gigabytes." |
| "What's the current used storage?" | "Storage is 3 percent used: about 12 gigabytes of 503, with 470 gigabytes free." |
| "Do you have internet connection?" | "Yes, I'm online through Wi-Fi; the default route is up." |
| "What is your local IP address?" | "My local address is `<LAN_IP>` on `wlan0`." |
| "Check your devices." | "All services are running; the motor controller, ultrasonic sensors, camera, display, and USB audio are present. No hardware problems detected." |
| "Check your devices and internet." | "All services and devices are healthy, and I'm online through Wi-Fi. No problems detected." |
| "Check yourself." | "Self-check looks good: temperature, memory, storage, network, and devices are healthy. No warnings." |
| "Is your disk full?" | "No, the root filesystem is only 3 percent used, with 470 gigabytes free." |
| Unsupported battery query | "I can't measure the motor battery voltage yet because I don't have a battery sensor; the Pi 5 input rail is at about 5 volts." |

Rules:
- Prefer positive summary in sentence 1 and at most one key detail in sentence
  2; lead with warning sentence if any.
- No raw command names/paths/units beyond simple spoken units; no markdown or
  URLs.
- For combined requests, cap detail; user can ask "tell me more" in follow-up.
- Existing follow-up window opens after reply like any other direct command.

---

## 7. Telemetry, Privacy, and Security

- Existing telemetry: `route_selected` with `category="SYSTEM_DIAGNOSTICS"`,
  `route="command"`; `direct_command_completed` with category + subtype/intents
  and latency; optionally a new additive `diagnostic_completed` event with
  `intents`, `ok`, `warnings_count`, `latency_ms`, `collector_timings_ms`.
- **Do not log** raw IP address, hostname, SSID, or raw command output in
  telemetry; keep `include_text=false` behavior. Only counts/enums/timings.
- No secrets from `/etc/ai-chatbot/secrets.env` are read or touched by Pulse.
- Read-only subprocesses use fixed argument arrays, short timeouts, and no
  shell; failures are caught per-check and reported as "couldn't read X"
  rather than crashing the turn.
- No network payload to third parties beyond a minimal connectivity probe
  (TCP handshake/DNS; no HTTP body/data). Probe target/timeouts configurable.
- Feature-flag rollback: `[diagnostics] enabled = false` skips Pulse parsing
  and sends all queries through the existing path.

---

## 8. Test and Gate Plan

### 8.1 Parser / routing fixtures

Add a fixed corpus to `scripts-helpers/voice-bench-corpus.json` (or a new
`diagnostics_fixtures.json` loaded by unit tests) with:

- 10-20 positive phrasings per sub-intent, including ASR-style typos,
  contractions, leading wake/filler phrases, and combined requests.
- **Negative corpus** of at least 40 phrases that must *not* be caught:
  general knowledge (`what is the internet`, `how does memory work`, `what is
  an ip address`), existing commands (`what time is it`, `how far is the
  obstacle`, `stop moving`, `set volume to fifty`), and chat/trivia.
- Existing 30 ASR fixtures and 30-turn 1E rubric must have no new command
  hijacks.

**Confirmed gates and measured outcomes (see results doc):**
- Deterministic catch rate **>=95%** of core system-diagnostic phrasing
  fixtures (excluding deliberately ambiguous/fallback cases) via Stage 1 —
  **147/147 (100%)**.
- **0** false positives on existing fixture corpus + negative corpus —
  **0/70 negatives**, all existing ASR categories unchanged.
- Routing decision p95 **<5 ms**; no `llm_request_started` and no
  `llm_first_delta` events on matched queries — passed locally and on Pi
  (Pi parse 0.10-0.33 ms).
- direct_command_completed latency p95 **<300 ms** for vitals/IP/storage/
  network; device check p95 **<1.5 s**; end-to-end first-audio improvement
  versus LLM chat path measured on Pi — Pi p95: vitals **13.0 ms**,
  storage **0.0 ms**, IP **16.7 ms**, network **87.3 ms**, devices
  **139.8 ms**; full diagnostic **665-847 ms**. No-LLM path is structural
  (direct handler returns before LLM calls; verified by unit/E2E tests).
- Combined intent tests (vitals+IP, storage+network, devices+internet) return
  both values in <=2 spoken sentences (or warning priority) — verified by
  fixture/integration tests and Pi live outputs.

### 8.2 Collector tests

- Unit tests with mocked `/proc`/`/sys`/subprocess outputs for healthy,
  warning, degrading, missing-command, timeout, non-Pi, busy-mic, and
  offline cases.
- No LLM calls during collector tests; ensure monkeypatched subprocess never
  runs shell.
- Pi live checks: compare each field against manual `vcgencmd`, `ip`, `df`,
  `systemctl`, motor socket status; verify diagnostics do not disturb active
  voice/motion and leave services active.
- Privacy contract: run diagnostics with telemetry enabled and grep JSONL to
  ensure no IP/hostname/SSID/secret values are logged.
- Regression: full `pytest`, `py_compile`, `bash -n`, Pi `verify-robot.sh`
  (`PASS=17 WARN=0 FAIL=0` baseline), existing Phase 1 gate harnesses, and
  10-60 min soak if collectors add background/thread activity (they should
  not run periodic background checks by default; on-demand only).

### 8.3 Human speech / voice

- Record at least 10 human system-diagnostic commands with
  `record-human-corpus`-style workflow and measure VOSK recognition/router
  coverage; ensure common misrecognitions are covered with safe aliases or
  fallback.
- Spoken answers checked by the 1E style rubric (<=2 sentences, no raw output,
  answer first); add diagnostics to VERIFICATION_GUIDE hands-on checklist.

---

## 9. Implementation Phases

### Pulse 1 - Parser + core scalar collectors (first implementation)
- Create `python/system_diagnostics.py` with safe command wrappers and
  collectors: `vitals`, `storage`, `network`, `ip`, `system_info`.
- Add `SYSTEM_DIAGNOSTICS` rule ladder + parser to `system_tools.py` and direct
  handling in `ai-chatbot.py`; add config/flags; telemetry events.
- Add fixtures, unit tests, Pi live checks, docs; measure latency and bypass
  rate. Verify no existing command hijacks/regressions.

### Pulse 2 - Device check + aggregate self-check
- Add `devices` quick read-only collector (services/audio/camera/motor/sensor/
  display/USB) and `self_check` aggregate warning-first summary.
- Add combined-intent formatting/caps and follow-up clarity.
- Run Pi integration tests, verify-robot regression, and noisy/quiet voice
  phrasing tests.

### Pulse 3 (optional / explicit only) - Deep self-test + extras
- Add explicit "run full diagnostic/deep test" with bounded safe hardware
  checks (camera temp capture, audio presence/mixer; no motor motion unless
  separately confirmed).
- Optional future additions: INA219 motor-battery sensing, QML status card,
  periodic background warning alerts (only with user approval and resource
  gates), custom phrasing expansion from anonymized no-match counts.
- Re-run full gates and update roadmap/results docs.

---

## 10. Confirmed Decisions (2026-12-24) and Implementation Notes

All seven open decisions were confirmed before implementation:

1. **Name/category:** **Pulse**, Stage 1 category `SYSTEM_DIAGNOSTICS`.
2. **Device check scope:** "check/test your connected devices" is the quick
   read-only inventory/health path. **"run full diagnostic"** is the explicit
   deeper read-only pass: adds a temporary camera capture test (validated then
   deleted) while keeping vitals/storage/network/devices/llama-health checks.
   It never moves motors, changes volume, saves user photos, or shuts down.
3. **Internet probe:** configurable TCP handshake to `1.1.1.1:443`, default
   0.8 s timeout, no HTTP payload/data. Wi-Fi SSID/connection name is not read
   into results or speech; only "online/offline" and interface type are spoken.
   Local IP replies are private LAN IPv4 only.
4. **Storage thresholds:** `storage_warn_percent = 85`,
   `storage_critical_percent = 90`. No app-directory breakdown in v1; the
   structured data already has used/total/free and is easy to extend.
5. **Spoken detail:** at most two short sentences, warnings first; combined
   intents are compacted/semicolon-joined into <=2 sentences.
6. **Motor battery:** reported honestly as unavailable (no voltage sensor);
   power answers include the Pi 5 5-volt input rail and the caveat.
7. **Fallback policy:** deterministic-only in v1. `get_system_status()` is
   exposed as a tool-ready structured Python entry point, but not registered
   in the LLM `TOOL_DEFINITIONS` schema yet. Miss observability uses the
   privacy-safe `diagnostic_route_missed` event with a low-cardinality `hint`
   enum and `question_chars` only (no raw transcripts); add a scoped LLM tool
   only if measured real-world misses warrant it.

### Actual implementation details

- **Config:** `[diagnostics]` has `enabled`, `confidence_threshold`,
  `temp_warn_c`, `temp_critical_c`, `mem_warn_mb`, `storage_warn_percent`,
  `storage_critical_percent`, `internet_probe_host`, `internet_probe_port`,
  `internet_probe_timeout`, `pmic_min_voltage`, `llama_health_url`.
  Production template `enabled = true`; code fallback `false` matches the
  Phase 0/1 pattern (setup step 08 migrates missing keys and preserves an
  explicit `false` rollback). Rollback: set `enabled = false` and restart
  `ai-chatbot`; Pulse parsing is skipped and phrases follow the existing path.
- **Telemetry:** `route_selected(category=SYSTEM_DIAGNOSTICS, route=command)`,
  `diagnostic_completed(intents, intent_count, multi_intent, full_test, ok,
  warnings_count, latency_ms, parse_latency_ms, collector_timings_ms,
  matched_rules, confidence)`, `direct_command_completed(category,
  latency_ms, intents, full_test, ok, warnings_count)`, and
  `diagnostic_route_missed(hint, question_chars)`. No IP, hostname, SSID,
  spoken text, raw question, or collector data is logged.
- **Read-only safety:** fixed command arrays, no shell, 0.6-8.0 s bounded
  timeouts, per-check fail-soft handling; services checked with a single
  `systemctl is-active <units...>` call; motor checked only via
  `get_status`; audio checks presence/mixer only and treats
  `Subdevices: 0/N` as "in use by assistant" when `ai-chatbot` holds the mic.
- **No new runtime packages:** Pi already had `vcgencmd` (`raspi-utils-core`),
  `ip` (`iproute2`), `nmcli` (`network-manager`), `rpicam-hello`/`rpicam-still`
  (`rpicam-apps-core`), `aplay`/`arecord`/`amixer` (`alsa-utils`), `lsusb`
  (`usbutils`), `systemctl`, procfs/sysfs, and `iw`/`ethtool` installed.
  Optional future package: `smartmontools` (`smartctl`) would add NVMe SMART
  wear/error health to a later full-diagnostic revision; not required now.

### Remaining manual check

Human microphone phrasing/acoustic validation (speaking the Pulse phrases into
the real room mic) is a hands-on check in `VERIFICATION_GUIDE.md`; automated
validation covers deterministic parser fixtures, mocked E2E with real HTTP
stub/telemetry, and live Pi collector execution. No gate was lowered.
