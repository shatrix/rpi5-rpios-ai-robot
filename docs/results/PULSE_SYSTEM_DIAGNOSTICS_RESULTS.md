# Pulse - System Self-Awareness & Diagnostics Results

Status: **implemented and validated** (2026-12-24)  
Design and decisions: [PULSE_SYSTEM_DIAGNOSTICS_PLAN.md](../plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md)

This is the validation record for the pre-Phase-2 Pulse feature. It adds a
deterministic Stage 1 `SYSTEM_DIAGNOSTICS` command category for vitals,
storage, network/internet, local IP, connected devices/services, aggregate
self-check, system identity, and the explicit `run full diagnostic` command.
No LLM call is made on matched queries. Phase 2 roadmap scope is unchanged;
Phase 3 Brave web search was implemented separately and keeps the
"are you online" -> Pulse boundary ([VOICE_ROADMAP.md](../plans/VOICE_ROADMAP.md),
[WEB_SEARCH_RESULTS.md](WEB_SEARCH_RESULTS.md)).

---

## 1. Repository and CI Validation

| Check | Result |
|---|---|
| `pytest -v` (local, Python 3.14.4) | **141 passed** |
| `python3 -m py_compile python/*.py` | passed |
| `bash -n` all setup/deploy/script/helper/QML shell files | passed |
| Ruff lint (`python/`, `tests/`, CI rule set) | passed |
| ShellCheck warning severity (CI rule set) | passed |
| New unit/integration tests | `tests/unit/test_system_diagnostics.py` (27 tests) |
| Mocked E2E direct path | `test_chatbot_e2e_direct_diagnostic_bypasses_http_llm` with real HTTP stub server, verifies zero `llama-server` requests and telemetry events |
| Config/install contracts | `tests/unit/test_contracts.py` updated for `[diagnostics]`, step 08 migration, and `/usr/local/bin/system_diagnostics.py` install |

### Deterministic parser gates

Fixed corpus in `scripts-helpers/voice-bench-corpus.json`:

| Corpus | Count | Result |
|---|---|---|
| Positive diagnostic fixtures (all sub-intents + full diagnostic + combined) | **147** | **147/147 matched (100%)** vs >=95% gate |
| Negative/guard fixtures (general knowledge, existing commands, web search, negations) | **70** | **70/70 rejected (0 false positives)**; existing ASR category fixtures unchanged |
| Privacy-safe miss-hint fixtures | 3 | 3/3 matched; guarded general questions return no hint |

Sub-intent coverage: vitals 30, storage 15, network 18, IP 14, devices 24,
self-check/full diagnostic 20, system info 14, combined 12 (some fixtures
exercise multiple intents).

Local parser latency over 2,940 sampled matches (20 passes over 147 fixtures):

| Metric | Value |
|---|---|
| p50 | **0.042 ms** |
| p95 | **0.071 ms** (gate **<5 ms**) |
| max | 0.152 ms |

Safety/format tests cover: no shell subprocess calls, missing-command and
timeout fail-soft behavior, private-IPv4-only filtering (public addresses never
spoken), camera temp capture validation/cleanup, busy-mic `Subdevices: 0/N`
handling, warning thresholds, warnings-first ordering, <=2 spoken sentences,
ASCII-only output, no raw command/path leakage, feature-flag rollback, LLM-bypass
assertions, and telemetry/log privacy (no raw question/IP/hostname/data).

---

## 2. Raspberry Pi 5 Live Validation

Deployed from repo with `./deploy-to-rpi.sh <RPI_IP> <user>` then
`sudo ./setup.sh --force --step 08`; config migration added all 12
`[diagnostics]` keys with `enabled = true`, and
`/usr/local/bin/system_diagnostics.py` was installed. `ai-chatbot` restarted
active.

### Live collector cross-check

Read-only live collection matched the real system state:

- 8/8 services active; `llama-server` `/health` ok.
- Model/OS/kernel detected: `Raspberry Pi 5 Model B Rev 1.1`,
  `Debian GNU/Linux 13 (trixie)`, `6.18.65+rpt-rpi-2712`.
- Vitals: CPU temperature ~45-47 C, throttle mask `0x0`, PMIC 5V rail ~4.95-5.0 V,
  swap not in use, available RAM ~2.2 GiB, uptime consistent.
- Storage: ~2-3% used of ~469 GiB (used/free/total cross-checked against root
  filesystem usage).
- Local IP/interface: private LAN IPv4 on `wlan0`; network probe online through
  Wi-Fi; SSID is never read into speech/telemetry.
- Devices: camera `imx708` present, USB audio playback/capture present
  (`capture_busy=true` because `ai-chatbot` owns the mic, treated as normal),
  speaker on at 65%, motor socket `get_status` distances positive, display/
  button/service health active, USB list available, runtime IPC JSON valid.
- Full diagnostic 3/3 passed with no warnings; temporary `pulse-camera-*.jpg`
  files were removed and `motion.json` was unchanged (no motor movement).

### Live direct-command latency (20 repeats each)

Measured as `system_diagnostics.run_command()` direct deterministic path
(parse + read-only collectors + formatter) on the Pi as root:

| Query | p50 | p95 | max | Gate |
|---|---|---|---|---|
| `check your vitals` | 4.8 ms | **13.0 ms** | 14.2 ms | <300 ms |
| `what is the current used storage` | 0.0 ms | **0.0 ms** | 0.1 ms | <300 ms |
| `what is your local ip address` | 10.05 ms | **16.7 ms** | 16.9 ms | <300 ms |
| `do you have internet connection` | 51.4 ms | **87.3 ms** | 312.5 ms | <300 ms |
| `check your devices` | 131.95 ms | **139.8 ms** | 140.0 ms | <1500 ms |
| `run full diagnostic` (3 runs) | - | **665-847 ms** | 847.3 ms | explicit deep pass |

Pi parser decision time (`parse_latency_ms`) was **0.10-0.33 ms** across live
queries. A slower network-probe outlier (312 ms max) is still bounded by the
0.8 s TCP timeout; p95 is 87.3 ms. Matched queries never enter the LLM path.

Representative live replies:

- Vitals: `"I'm at 46.9 degrees Celsius, with no power or thermal throttling,
  and I have about 2.2 gigabytes of RAM available out of 4 gigabytes. I've
  been up for about 43 minutes."`
- Storage: `"Storage is 2 percent used: about 11.7 gigabytes used of 469.2
  gigabytes, with 438.4 gigabytes free."`
- Network: `"Yes, I'm online through Wi-Fi."`
- IP: `"My local address is <LAN_IP> on wlan0."`
- Devices: `"All 8 services are running, and the motor controller, ultrasonic
  sensors, camera, display, and USB audio are present. No hardware problems
  detected."`
- Full diagnostic: `"Full diagnostic passed: vitals, storage, network, devices,
  and camera capture are healthy, with no warnings."`

### On-device regression suite

`sudo bash scripts-helpers/verify-robot.sh` after deployment:

```text
=== Summary: PASS=17 WARN=0 FAIL=0 ===
```

All services remained active after Pulse checks; no OOM/restarts/thermal
events were observed. The existing Phase 1 architecture and tests are intact
(additive feature; `pytest` includes all previous suites).

---

## 3. System Package Assessment

**No extra Raspberry Pi OS packages are required for Pulse.** Verified present
and used on the target image:

- `vcgencmd` via `raspi-utils-core` (temperature, throttling, clock, PMIC rail)
- `ip` via `iproute2` (default route, IPv4 addresses)
- `nmcli` via `network-manager` (interface type/state; connection name not read)
- `rpicam-hello` / `rpicam-still` via `rpicam-apps-core` (camera presence and
  temporary full-diagnostic capture)
- `aplay` / `arecord` / `amixer` via `alsa-utils` (USB audio presence/mixer)
- `lsusb` via `usbutils`; `systemctl`/systemd; procfs/sysfs; standard Python
  library only (no new pip packages)

`iw` and `ethtool` are already installed but not needed for this phase. Optional
future package: `smartmontools` (`smartctl`) would add NVMe SMART health/wear
to a later full-diagnostic revision; it is intentionally not added now to keep
dependencies minimal and the SPI/rootfs scope unchanged.

---

## 4. Remaining Manual Check

Automated and live collector validation is complete. The one non-automated item
is speaking the new phrases into the real room microphone to confirm acoustic
VOSK recognition/pronunciation (instructions and expected logs are in
[VERIFICATION_GUIDE.md](../../VERIFICATION_GUIDE.md) under "Pulse System
Diagnostics Verification"). This is a hands-on acoustic check, not a code gate
failure; the deterministic router corpus and Pi live execution passed.

---

## 5. Evidence Locations

- Local results: `pytest -v`, `tests/unit/test_system_diagnostics.py`,
  `tests/e2e/test_chatbot_e2e.py`, `tests/unit/test_contracts.py`
- Fixtures: `scripts-helpers/voice-bench-corpus.json`
  (`diagnostics_fixtures`, `diagnostics_negative_fixtures`,
  `diagnostics_miss_fixtures`)
- Pi runtime telemetry: `/var/log/robot-voice-metrics.jsonl` events
  `route_selected`, `diagnostic_completed`, `direct_command_completed`, and
  (for suspected misses only) `diagnostic_route_missed`
- Pi logs: `/var/log/robot-ai.log` (`SYSTEM_DIAGNOSTICS command - executing
  directly (no LLM needed)`, `Diagnostics completed: intents=...`)
- Config template and installed config: `config/ai-chatbot.ini`,
  `/etc/ai-chatbot/config.ini` `[diagnostics]`
