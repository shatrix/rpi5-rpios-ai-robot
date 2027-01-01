# Shatrox Android Companion App and Remote API Plan

Status: **implemented and validated** (v1 baseline 2026-12-25; v2 UI/UX,
`hold_drive`, 64-bit safety codes, and phone hotspot auto-roaming validated
2026-12-27 to 2026-12-29 in
[results/ANDROID_APP_RESULTS.md](../results/ANDROID_APP_RESULTS.md))
Recorded: 2026-12-25 (historical v1 plan; see [ANDROID_APP.md](../ANDROID_APP.md)
for the current v2 screen map `Home`/`Drive`/`Assistant`/`Health`/`Settings`,
Landscape FPV, WCAG AA `#8F6210` light theme, `hold_drive`, and hotspot
auto-roaming)

This document is the full implementation plan for the Shatrox Android
companion app and the Raspberry Pi remote API that backs it. It follows the
brand identity in [brand/README.md](../../brand/README.md), the runtime
architecture in [VOICE_ARCHITECTURE.md](../VOICE_ARCHITECTURE.md), and the
closure rules in [AGENTS.md](../../AGENTS.md).

## 1. Goals

- Give the phone a production-grade way to monitor, control, diagnose and
  operate the Shatrox robot over the local network.
- Keep the robot local-first: no cloud services, no Play Services, no
  external analytics.
- Provide secure Wi-Fi discovery, certificate-pinned HTTPS pairing, per-device
  revocable tokens, MJPEG live camera teleop, diagnostics, and confirmed
  shutdown/reboot.
- Match the existing Shatrox identity (`Tactile Amber`, Rox, Sora, IBM Plex
  Mono) instead of a generic Material template.
- Deliver a sideloaded Android app in `android/` with local-only checks and
  no GitHub Actions changes.

### Non-goals for v1

- No Bluetooth transport or Bluetooth provisioning.
- No multi-robot simultaneous control (one active robot profile).
- No cloud accounts, push notifications, telemetry, or Play Store release.
- No voice commands for pairing or unpairing (phone app controls both).
- No languages other than English in v1 (strings still externalized).
- No hardware purchase or robot redesign.

## 2. Locked Product Decisions

| Area | Decision |
|---|---|
| Android SDK levels | Keep `minSdk = 26`, `compileSdk = 36`, `targetSdk = 36` as started. On Android 17 devices, targetSdk 36 receives implicit local-network access through `INTERNET`; no Android 17-only API is needed for v1. Future targetSdk 37 work adds `ACCESS_LOCAL_NETWORK`. |
| Transport security | Self-signed TLS generated on the Pi, HTTPS only, certificate pinning in the Android app. |
| Pairing | Per-device revocable tokens; 6-digit one-time code plus QR code displayed on the robot screen; robot speaks during pairing; app starts the whole flow; unpair button lives in the app. |
| Manual-code verification | Robot screen and app show a short certificate safety fingerprint for visual comparison when entering the 6-digit code. |
| Live camera | MJPEG teleop stream via `rpicam-vid` in v1 with camera arbitration and preemption. |
| Power control | Shutdown and reboot in v1, with explicit app confirmation and robot-spoken warning. |
| Robot scope | Single active paired robot profile in the app. |
| Theme / language | Light and dark brand themes in v1 (default follows system; in-app System / Light / Dark preference), both using the brand palette; English only, strings externalized. |
| Distribution / CI | Sideloaded APK only; local checks only; no CI workflow changes. |
| Pairing trigger | Only the Android app starts pairing/unpairing; no voice pairing commands. |

## 3. Architecture

```mermaid
flowchart LR
    APP["Android app<br/>Kotlin + Jetpack Compose + Material 3<br/>MVVM/UDF + Retrofit/OkHttp + DataStore"]
    MDNS["mDNS _shatrox._tcp<br/>name, id, port, cert fingerprint, pairing state"]
    API["shatrox-api.service<br/>python/robot_api.py<br/>HTTPS + REST + SSE + MJPEG"]
    PAIR["Pairing manager<br/>6-digit code, QR PNG, hashed per-device tokens"]
    CAM["Camera lease manager<br/>rpicam-vid stream + still capture arbitration"]
    TTS["Chatbot announce path<br/>Piper TTS, wake-word pause"]
    IPC["/run/ai-robot UNIX sockets and JSON files"]
    DIAG["Pulse diagnostics collectors<br/>read-only"]
    HW["Robot services / hardware<br/>motor, sensors, camera, audio, display"]

    APP -->|"NsdManager discovery"| MDNS
    APP <-->|"HTTPS + pinned cert<br/>REST / SSE / MJPEG"| API
    MDNS --> API
    API --> PAIR
    API --> CAM
    API --> TTS
    API --> IPC
    API --> DIAG
    IPC --> HW
    CAM --> HW
    TTS --> HW
```

### 3.1 Robot-side components

- `python/robot_api.py` as `shatrox-api.service` (9th systemd unit):
  - HTTPS `ThreadingHTTPServer` with TLS from `/etc/ai-chatbot/api-tls/`
    (`cert.pem`, `key.pem`, `0600 root:root`).
  - mDNS/DNS-SD advertisement for `_shatrox._tcp.local` with API version,
    server ID, friendly robot name, port, certificate SHA-256 fingerprint, and
    pairing state.
  - Pairing manager, QR PNG generation (`qrcode`), pairing overlay JSON/PNG
    under `/run/ai-robot/`, and token hash storage.
  - REST endpoints under `/api/v1`, optional SSE event stream, snapshot
    endpoints, and MJPEG camera stream with lease arbitration.
  - Read-only diagnostics reuse `system_diagnostics.get_system_status`.
  - Control endpoints wrap the existing chatbot and motor Unix sockets; a new
    `TEXT_QUERY: <text>` chatbot socket command routes typed commands through
    the existing Stage 1/Stage 2 router and TTS pipeline without logging raw
    command text.
- `python/ai-chatbot.py`:
  - `TEXT_QUERY:` handling with state guards, worker thread, turn handling,
    error recovery, and privacy-safe logging.
  - System announcement socket command for pairing/power speech using the
    existing Piper/TTS pipeline with wake-word pause/cooldown, so pairing
    prompts never interrupt active conversation or self-trigger the wake word.
- `qml/shatrox-display.qml`:
  - Pairing overlay driven by atomic `/run/ai-robot/pairing.json` and
    `/run/ai-robot/pairing-qr.png`: Tactile Amber overlay, large QR, 6-digit
    code in IBM Plex Mono, countdown, waiting/success/timeout/error states.
  - Overlay takes visual priority while active; normal face resumes after.
- `scripts/08-install-services.sh`:
  - Install `robot_api.py` and `shatrox-api.service`; generate TLS cert/key and
    initial API token once and preserve existing files on updates; install
    pairing QR dependency; keep `[api] enabled=false` rollback and preserve
    explicit user values during config migration.
- `config/ai-chatbot.ini` `[api]` section:
  - `enabled`, `host`, `port`, `token_file`, TLS paths, pairing TTL/attempts,
    camera stream resolution/fps/quality, and event stream settings.

### 3.2 API v1 contract

All authenticated endpoints require `Authorization: Bearer <token>` and HTTPS.
Errors use `{"ok": false, "error": "<code>", "message": "<safe text>"}` with
meaningful HTTP status codes (400, 401, 403, 404, 409, 413, 422, 429, 500, 503,
504). Request bodies are bounded JSON; access logs never contain tokens,
pairing codes, query strings, or command text.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Public minimal health/version/enabled status |
| POST | `/api/v1/pair/request` | Unauthenticated, rate-limited pairing window request that triggers robot screen + speech |
| POST | `/api/v1/pair` | Exchange valid 6-digit code for a per-device token over pinned HTTPS |
| POST | `/api/v1/pair/self` | Revoke the calling device's own token (app Unpair) |
| GET | `/api/v1/info` | Robot identity, API version, backend/model, feature capabilities |
| GET | `/api/v1/live` | State, motion, motor status, chatbot status, volume, camera metadata, warnings |
| GET | `/api/v1/events` | SSE live update stream with polling fallback |
| GET | `/api/v1/diagnostics?checks=...` | Structured read-only Pulse collectors |
| POST | `/api/v1/diagnostics/full` | Full read-only diagnostic including temporary camera capture |
| GET | `/api/v1/camera/latest` | Latest JPEG snapshot |
| GET | `/api/v1/camera/stream` | Authenticated MJPEG teleop stream with camera lease |
| POST | `/api/v1/control/motion` | Validated move/turn command |
| POST | `/api/v1/control/stop` | Emergency stop (`STOP_MOTION` plus motor stop fallback) |
| POST | `/api/v1/control/explore` | Start/stop explore mode |
| POST | `/api/v1/control/obstacle-behavior` | Set stop_only/backup/backup_and_turn |
| POST | `/api/v1/control/volume` | Set speaker volume |
| POST | `/api/v1/control/camera` | Capture + VLM description |
| POST | `/api/v1/control/assistant` | Typed command via `TEXT_QUERY` router path |
| POST | `/api/v1/control/listen` | Start/stop robot listening |
| POST | `/api/v1/control/reset` | Reset conversation memory |
| POST | `/api/v1/system/power` | Confirmed shutdown or reboot (`action` + `confirm`) |

## 4. Discovery, TLS and Pairing

```mermaid
sequenceDiagram
    actor U as User
    participant A as Android app
    participant R as Robot API
    participant S as Robot screen
    participant V as Robot TTS
    participant T as Token store

    A->>R: mDNS discovery (_shatrox._tcp)
    U->>A: Tap Pair
    A->>R: POST /api/v1/pair/request (rate-limited, no secret)
    R->>S: Show QR + 6-digit code + fingerprint + countdown (120 s)
    R->>V: "Pairing mode. Scan the QR code on my screen or enter the six digit code in the app."
    U->>A: Scan QR or enter 6-digit code
    A->>R: HTTPS pinned cert + POST /api/v1/pair {code, device}
    R->>T: Store SHA-256(token), device name/id
    R-->>A: {token, server_id, api_version}
    R->>S: Success state
    R->>V: "Your phone is now paired."
    A->>A: Keystore-encrypt token, store pinned cert + profile
```

- Pairing window is **120 seconds**, one active window, max **5 attempts**,
  constant-time code verification, rate limiting, and no code logged.
- QR payload contains endpoint URL, server ID, certificate fingerprint, pairing
  code, and API version. The app pins the certificate fingerprint from the QR
  before sending the code.
- Manual 6-digit code entry shows a short certificate safety fingerprint on
  both robot screen and app for visual confirmation.
- Tokens are 256-bit random values; the Pi stores only hashes with device
  name/id, timestamps, and revocation state in
  `/etc/ai-chatbot/api_tokens.json` (`0600 root:root`).
- App token storage uses Android Keystore-backed encryption; no token in logs,
  exports, or backups (`allowBackup=false`).
- Certificate mismatch, robot reinstall, or pinned-cert change never silently
  trusts a new server: app shows identity mismatch and requires explicit
  forget/re-pair.
- App Unpair action revokes its own token via API and clears local credentials;
  admin CLI remains only an optional recovery fallback for a lost-phone edge
  case, never part of normal user flow.
- Pairing is app-driven only; robot speech is an announcement path, not voice
  pairing commands. Pairing overlay visuals are on the robot screen only.
- Pairing trigger homes for all timing use server-relative remaining time so
  phone clock skew cannot break the 120 s window.

## 5. Robot Control and Power

- Existing motor safety (ultrasonic avoidance, K1/voice/clap stop) remains
  authoritative; app endpoints only wrap existing socket actions.
- Emergency Stop is always enabled, bypasses action locks, calls
  `STOP_MOTION` + motor stop fallback, and is reachable from every main screen.
- Motion requests validate action, speed, duration, and angle; blocked/obstacle
  responses surface clearly in the UI.
- Assistant text commands use `TEXT_QUERY: <text>` through the existing router,
  with busy responses and turn cancellation handled normally.
- **Shutdown/reboot:**
  - Placed under Settings, never next to drive controls.
  - Destructive confirmation dialog with hold-to-confirm button.
  - API requires `{"action": "shutdown" | "reboot", "confirm": "SHUTDOWN" | "REBOOT"}`.
  - Pi sequence: cancel active turn/TTS, cancel vision/explore, stop motors,
    speak `"Shutting down in 3 seconds."` or `"Rebooting in 3 seconds."`,
    schedule `shutdown -h now` / `systemctl reboot`, return 202 before going
    offline.
  - App disables controls, shows progress/offline state, and reconnects after
    reboot.
  - Tests inject a fake power runner; no test invokes real host shutdown.

## 6. Live Camera Teleop (MJPEG)

- `GET /api/v1/camera/stream` returns
  `multipart/x-mixed-replace; boundary=...` JPEG frames over authenticated TLS.
- Pi uses `rpicam-vid` (`--codec mjpeg`, `--rotation 0` by default for Head V2.3; `--rotation 180` only when `[camera] rotation_180 = true` for legacy Head V1, `--nopreview`,
  `--inline`), configurable resolution/fps/quality with low defaults
  (e.g. 320x240 at 5-10 fps, quality 40-60).
- Camera lease manager guarantees one camera owner:
  - Stream releases/pauses when `CAMERA_CAPTURE`, voice vision search/come-here,
    or full diagnostic needs the camera, then resumes.
  - Client disconnect/timeout/service stop always terminates the capture
    process and releases the lease.
  - Capability flags are reported by `/api/v1/info`.
- Android streaming:
  - OkHttp/Okio multipart JPEG parsing on a background dispatcher; render only
    the newest frame and drop stale frames.
  - Stream only while Control screen is visible and live view enabled; stop on
    background/lock.
  - Auto-reconnect with bounded backoff; clear paused/preempted/unavailable/low
    bandwidth states; quality selector.
  - Control commands and Emergency Stop use separate HTTP calls and never wait
    for the stream.

## 7. Android App Architecture

- Location: `android/`, package `dev.shatrox.robot`, app label `Shatrox`.
- Build: Gradle 8.13 wrapper, AGP 8.13.2, Kotlin 2.0.21, JDK 21 for builds;
  version catalog; compileSdk/targetSdk 36, minSdk 26; R8 release config.
- Single Gradle module with production-oriented package layers:
  - `data/`: DTOs, Retrofit API, OkHttp TLS pinning/interceptors, error
    mapping, DataStore settings, Keystore token encryption, NsdManager
    discovery, SSE/MJPEG clients.
  - `domain/`: connection/reconnect policy, pairing logic, action models and
    validation, state mapping.
  - `ui/`: dark Tactile Amber theme, brand fonts/assets, design-system
    components, screens, ViewModels with immutable `UiState` + one-shot
    `UiEvent`.
  - `app/`: application container (manual DI, explicit factories),
    `MainActivity`, navigation shell.
- Stack: Kotlin Coroutines/Flow, Jetpack Compose + Material 3,
  Lifecycle/ViewModel, Retrofit + OkHttp + kotlinx.serialization, DataStore,
  Android Keystore, NsdManager, Okio, CameraX/ML Kit or ZXing for QR scanning.
- Permissions: `INTERNET`, `ACCESS_NETWORK_STATE`, `CAMERA` (optional QR
  scanning; manual code path works without it). TargetSdk 36 keeps implicit
  local network access on Android 17; targetSdk 37 upgrade path documented as
  future hardening.
- Security: pinned certificate fingerprint per robot, Keystore-encrypted
  per-device token, `allowBackup=false`, no analytics/crash reporting to
  external services, no secrets in logs, strict input validation.

## 8. Identity, Visual Design and UX

### 8.1 Brand foundation

- Source of truth: [brand/README.md](../../brand/README.md) and
  `qml/shatrox-display.qml` Tactile Amber palette.
- Palette: Obsidian `#000000`, Warm Ink `#0E0D0A`, Tactile Amber `#F5B82E`,
  Amber Bright `#FFE08A`, Signal Orange `#FF7A2F`, Warm Mist `#F4EFE6`,
  Muted Sand `#9C9486`, Deep Amber `#5C4A20`, HUD Gray `#8E8472`, Burnt Amber
  `#B8841E`.
- **Dark theme:** Obsidian/Warm Ink surfaces, Warm Mist text, Tactile Amber
  primary, Amber Bright highlights, Signal Orange alerts, Muted Sand/HUD Gray
  secondary labels, matching the robot face.
- **Light theme:** Warm Mist/white surfaces with Warm Ink text and deep
  accents per the brand light-surface rules: Burnt Amber `#B8841E` for
  accent/primary containers (using Warm Ink content for contrast), Deep Amber
  `#5C4A20` for secondary text/interactive accents, Amber Bright `#FFE08A`
  highlights, Signal Orange `#FF7A2F` alerts with Warm Ink content, and brand
  neutrals for hairlines/outlines. Contrast is verified for WCAG AA in both
  themes; dynamic Material You colors are disabled to preserve the brand.
- Theme preference in Settings: **System default / Light / Dark**; both themes
  are first-class in v1 and all screens/components must support both.
- Brand light-surface rule respected: light-mode brand marks use the
  Warm Ink/Burnt Amber/Amber Bright treatment; no recoloring or effects.
- Typography: bundled Sora (Regular/SemiBold/Bold/ExtraBold) for headings and
  actions; IBM Plex Mono for HUD values, labels, pairing code and diagnostics;
  OFL license files included.
- Status semantics: Tactile Amber/Burnt Amber = active/healthy, Signal Orange =
  warning/error/stop, Muted Sand/Deep Amber = inactive/secondary; always paired
  with icon and text, never color-only.
- App icon/adaptive icon/splash from canonical Rox assets
  (`brand/logo/shatrox-app-icon.svg`), generated with ArtCraft/VectorCraft
  workflow; no redrawing/recoloring of brand SVGs. In-app robot-specific icons
  use a consistent 24 dp rounded style; universal actions use Material icons.
- Motion: subtle connection pulse, amber success feedback, Signal Orange
  obstacle/stop feedback, short transitions, reduced-motion support, haptics
  on emergency/important controls.

### 8.2 Screen map

- **Onboarding:** Welcome (Rox badge) -> discovery/list (mDNS) with manual
  address fallback -> pairing (QR scanner + 6-digit code + fingerprint
  confirmation) -> success/profile.
- **Monitor:** state hero with question/answer, motion/obstacle/service
  health, sensor distances, camera snapshot with Capture & describe/refresh,
  warnings, pull-to-refresh.
- **Control:** persistent Emergency Stop, drive pad with speed/duration/angle,
  MJPEG live view toggle/quality, explore and obstacle behavior, volume,
  assistant typed command, listening start/stop, reset conversation.
- **Diagnostics:** warnings-first summary, Refresh/Full diagnostic, vitals,
  storage, network/IP, services, devices, system info, optional sanitized
  report share.
- **Settings:** single saved robot profile, connection test, certificate
  fingerprint/identity, Unpair phone, appearance (System / Light / Dark),
  preferences (live view defaults, stream quality, haptics), Robot power
  (shutdown/reboot with hold-to-confirm), About/licenses, troubleshooting/help.
- Global top bar: connection status + robot name + persistent STOP action.
  Bottom navigation: Monitor, Control, Diagnostics, Settings. Tablet/landscape
  uses navigation rail and responsive layouts.

### 8.3 Accessibility

TalkBack semantics/content descriptions, 48 dp touch targets, 200% font scale
support, WCAG AA contrast, no color-only status, focus order, reduced motion,
haptics optional, actionable error copy.

## 9. Corner Cases and Failure Handling

- **Network:** wrong Wi-Fi, AP isolation, guest network, VPN, mDNS blocked,
  DHCP IP change (re-resolve via mDNS stable ID), mobile data handoff, slow
  robot, offline, multiple discovered robots (choose one active).
- **TLS/pairing:** expired code, wrong code, attempt limit, rate limit, pairing
  window closed, cancelled request, certificate mismatch/rotation, revoked
  token, robot reinstall, clock skew (server-relative expiry), camera
  permission denied for QR (manual code path still works).
- **Robot services:** Pi offline, API disabled, chatbot down while motor works,
  motor down while chatbot works, llama-server unhealthy, corrupt/missing IPC
  JSON, camera missing, audio missing, low RAM/low disk/thermal throttling.
- **Commands:** validation errors, double taps, rapid input, busy assistant,
  motion blocked by obstacle, explore blocked, Emergency Stop during any
  operation, app killed mid-request, robot reboot mid-command, voice command
  from room concurrently.
- **Camera stream:** camera preempted by voice/vision/full diagnostic, multiple
  viewers, partial frames, decode failure, reconnect storms, background/lock,
  thermal/CPU load with llama-server, no camera, low bandwidth quality fallback.
- **Power:** double confirmation request, shutdown while moving (stop first),
  shutdown during active turn (cancel first), reboot reconnect loop, offline
  after shutdown, failed power command reported honestly.
- **App lifecycle:** process death (restore profile/reconnect), rotation,
  multi-window/foldable, background/Doze, Airplane mode, accessibility services.
- **Privacy/security:** no token/code/query text in logs or crash output,
  `allowBackup=false`, sanitized diagnostics export, no external SDKs.

## 10. Phases

Each phase is a gate: code + tests + docs updated before moving on. No commits
unless explicitly requested.

### Phase 0 - Plan and contracts
- This approved plan document, docs index entry, contract-test updates, final
  API/pairing/TLS contracts.
- Exit: plan reviewed and linked from docs index; no implementation drift.

### Phase 1 - Robot API core (`shatrox-api`)
- Implement `python/robot_api.py`, `shatrox-api.service`, `[api]` config +
  step 08 install/config migration/token generation/TLS cert generation,
  versioned REST endpoints, validation/error envelopes, health/info/live/
  diagnostics/camera snapshot/control endpoints, `TEXT_QUERY` chatbot path.
- Tests: pytest unit + real HTTP/Unix-socket integration, contract tests,
  privacy/log scan, `py_compile`, ruff, shell checks.
- Exit: local suite green; deployable to Pi with `[api] enabled=false`
  rollback.

### Phase 2 - TLS, discovery, pairing, QML overlay and speech
- mDNS advertisement/discovery with cert fingerprint and pairing state;
  certificate-pinned HTTPS server; pairing request/code/attempt limits/TTL;
  hashed per-device tokens; app self-revoke endpoint; pairing QR PNG and atomic
  pairing overlay JSON; QML pairing overlay with countdown/success/timeout;
  chatbot system announcement speech with wake-word pause; setup step 08
  integration and migration; voice-bench/docs contracts.
- Tests: TLS pinning/mismatch, pair request rate limit, code expiry/attempts,
  token hashing/revocation, overlay state/permissions, announcement TTS path
  without interrupting active speech, Android manual/QR pairing UX.
- Exit: physical Android 17 device discovers, pairs via QR/code, sees screen overlay
  and hears "Your phone is now paired.", and can unpair via app.

### Phase 3 - Android foundation and design system
- Finalize Gradle/Compose app (compile/target 36, minSdk 26), dark AND light
  brand themes with System/Light/Dark preference, bundled fonts, adaptive
  icon/splash, custom vector icons via ArtCraft/VectorCraft, shared components,
  navigation shell, network stack with certificate pinning, Keystore storage,
  error taxonomy, DataStore profile, unit tests.
- Exit: local debug/release build, lint, unit tests, visual screenshot checks
  in both light and dark modes.

### Phase 4 - Core app features
- Monitor, Control, Diagnostics, Settings, onboarding/pairing screens; polling
  + SSE with fallback; typed assistant command, camera snapshots, explore/
  avoidance/volume/diagnostics; shutdown/reboot UI and safe power endpoint;
  lifecycle/reconnect/error UX.
- Tests: repository/ViewModel unit tests with MockWebServer, Compose UI tests
  locally via apksim and emulator, E2E against a local fake robot API, physical
  physical-device smoke test.
- Exit: all screens functional against mock robot and physical Pi when online;
  power confirmation flow verified with injected runner.

### Phase 5 - MJPEG teleop stream
- Pi camera lease manager + `/api/v1/camera/stream` (`rpicam-vid`), preemption
  by existing camera consumers, cleanup; Android stream client, latest-frame
  rendering, backpressure, quality selector, lifecycle stop, reconnect.
- Tests: parser/backpressure/reconnect unit tests, preemption integration with
  camera capture/vision/full diagnostic, Pi CPU/RAM/thermal/bandwidth
  benchmarks under `llama-server` load, real driving test.
- Exit: stream works while driving, stops cleanly, coexists with voice/vision
  capture and Emergency Stop.

### Phase 6 - Production hardening and polish
- Accessibility audit (TalkBack, font scale, contrast, touch targets) in both
  light and dark themes, responsive layouts, motion/haptics, complete
  empty/loading/error states, privacy/security audit, battery/performance, R8
  release build verification, signing instructions, licenses/about, sanitized
  diagnostic export if approved.
- Exit: accessibility/security checklists signed off; release APK runs on
  physical Android 17 device; fault-injection suite passes.

### Phase 7 - Full verification, deployment and docs closure
- Repo checks: `pytest`, `py_compile`, `ruff`, `bash -n`, ShellCheck,
  `git diff --check`, Markdown fences/links/privacy/secret scans, docs
  contract tests.
- Android: JVM unit tests, lint, assemble release/debug, apksim instrumented
  tests, emulator checks, physical Android 17 device tests.
- Pi: deploy via `deploy-to-rpi.sh` + `setup.sh --force --step 08`, restart
  services, `verify-robot.sh` (`FAIL=0`, no new WARN), live pairing/control/
  diagnostics/MJPEG/power checks.
- Update all affected docs/charts/tests per `AGENTS.md` section 8, including
  new `docs/ANDROID_APP.md`, `docs/results/ANDROID_APP_RESULTS.md`, README,
  AGENTS, VERIFICATION_GUIDE, VOICE_ARCHITECTURE, docs index, and contract
  tests. No CI workflow changes.
- Exit: all gates green and evidenced; commit only on explicit request.

## 11. Verification Strategy

- **Robot/backend:** pytest unit, real HTTP + Unix socket integration, TLS
  pinning and auth failure tests, pairing rate limit/TTL/attempt tests,
  injected power-runner tests, camera lease/preemption tests, privacy log
  assertions, `verify-robot.sh` on Pi.
- **Android JVM:** DTO tolerance, Retrofit error mapping/auth, SSE/MJPEG
  parsers, reconnect/backoff policy, pairing/token storage, ViewModel state
  transitions with coroutines-test + MockWebServer.
- **Android UI:** Compose semantics tests; apksim headless instrumented tests
  for fast loops; emulator for rendering and permission flows; physical
  Android 17 device for local network behavior, QR camera scanning, TLS
  pinning, lifecycle, and live stream.
- **End-to-end:** local fake robot API with switchable failure modes for
  emulator/device tests; real Pi validation for all endpoints and camera stream
  under load.
- **Performance targets to record:** LAN command round-trip p95 (excluding
  robot physical action/speech), Emergency Stop independence from stream and
  other requests, reconnect time after network return, no ANR/crash under
  fault injection, zero token/code leakage in logs.
- **Local only:** no GitHub Actions workflow changes; Android commands will be
  documented runnable locally.

## 12. Documentation Closure

- New reference doc `docs/ANDROID_APP.md` (app usage, build/install, pairing,
  API reference, security, troubleshooting).
- New validation record `docs/results/ANDROID_APP_RESULTS.md` after testing.
- Update `README.md`, `AGENTS.md`, `VERIFICATION_GUIDE.md`,
  `docs/README.md`, `docs/VOICE_ARCHITECTURE.md`,
  `docs/HARDWARE_CONNECTIONS.md` where affected, and this plan with status.
- Update contract tests for new config keys, systemd unit, QML IPC paths,
  docs organization/links/fences, command inventory notes, and privacy scans.
