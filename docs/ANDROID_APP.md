# Shatrox Android Companion App and Remote API

Reference documentation for the Android companion app in `android/` and the
HTTPS remote API service `shatrox-api.service` in `python/robot_api.py`.
This is the current user/developer reference; see
[plans/ANDROID_APP_PLAN.md](plans/ANDROID_APP_PLAN.md) for design decisions and
[results/ANDROID_APP_RESULTS.md](results/ANDROID_APP_RESULTS.md) for measured
validation evidence.

## 1. Overview

The companion app lets an Android phone on the same local Wi-Fi network or
phone hotspot:

- discover the robot via mDNS/DNS-SD, a bounded `/24` local-subnet probe
  (for phone hotspots where Android `NsdManager` does not query), or a manually
  entered address, with automatic IP roaming when switching between home Wi-Fi
  and a phone hotspot;
- pair securely over certificate-pinned HTTPS with a robot-screen QR code or
  one-time 6-digit code, a 64-bit safety fingerprint, and spoken robot prompts;
- monitor live state, animated robot face, dual-arc front sonar radar,
  question/answer, motion, obstacle sensors, volume, and camera snapshots;
- drive with press-and-hold dead-man control (`hold_drive` with ~550 ms
  auto-stop watchdog) via D-Pad or Virtual Analog Stick, or Step D-Pad mode,
  plus emergency stop, explore mode, obstacle behavior, speaker volume, camera
  capture, typed assistant commands, and press-and-hold Robot Mic PTT;
- run read-only Pulse diagnostics and a full diagnostic pass;
- view a low-latency MJPEG camera stream in portrait or full-bleed Landscape
  FPV while driving, with foreground/background pause/resume and camera lease
  preemption;
- shut down or reboot the robot with an explicit hold-to-confirm action;
- switch between WCAG AA light and dark Shatrox Tactile Instrument brand
  themes.

The app is sideloaded only. There are no cloud services, Play Services, or
external analytics. The robot API uses the existing local Unix sockets,
runtime IPC files, camera capture paths, and Pulse collectors.

## 2. Architecture

```mermaid
flowchart LR
    APP["Android app<br/>Kotlin + Compose + Material 3"]
    MDNS["mDNS _shatrox._tcp<br/>auto-rebind on IPv4 change"]
    PROBE["Local /24 subnet probe<br/>hotspot auto-roaming"]
    API["shatrox-api.service<br/>HTTPS + REST + SSE + MJPEG"]
    PAIR["Pairing manager<br/>6-digit code, QR PNG, hashed tokens"]
    CAM["Camera lease manager<br/>rpicam-vid stream + still captures"]
    SPEECH["ai-chatbot ANNOUNCE<br/>Piper TTS pairing speech"]
    IPC["Existing /run/ai-robot IPC<br/>and Pulse collectors"]

    APP -->|"NsdManager discovery"| MDNS
    APP -->|"port 8081 probe (pinned fp + sid)"| PROBE
    PROBE --> API
    APP <-->|"pinned HTTPS REST/SSE/MJPEG"| API
    API -->|"advertises"| MDNS
    API --> PAIR
    API --> CAM
    API --> SPEECH
    API --> IPC
```

### Robot-side service

- `services/shatrox-api.service` runs `/usr/local/bin/robot_api.py` as root.
- Configuration section `[api]` in `/etc/ai-chatbot/config.ini`:
  `enabled`, `host`, `port`, `robot_name`, `token_file`,
  `tls_cert_file`, `tls_key_file`, `server_id_file`, `token_store_file`,
  `pairing_ttl_seconds`, `pairing_max_attempts`, `pairing_rate_limit`,
  `pairing_rate_window_seconds`, and `stream_profile`.
- `scripts/08-install-services.sh` installs `robot_api.py`,
  `camera_lease.py`, `shatrox-api.service`, and the `qrcode`/`zeroconf`
  packages; generates the self-signed TLS certificate/key, server ID,
  bootstrap token, and token store once; and preserves them on later updates.
- `python/camera_lease.py` arbitrates the single camera between
  `rpicam-vid` MJPEG streaming and still captures (`rpicam-still` in the
  assistant, vision navigation, and full diagnostics).
- `python/ai-chatbot.py` adds `ANNOUNCE: <text>` for pairing/power speech via
  the existing Piper TTS path (wake word paused, no conversation history),
  `TEXT_QUERY: <text>` for typed commands through the normal router/TTS
  pipeline, and `POWER_PREP` to quietly cancel active work and stop motors
  before power actions.
- `qml/shatrox-display.qml` polls `/run/ai-robot/pairing.json` and shows the
  pairing overlay: QR code (`/run/ai-robot/pairing-qr.png`), large 6-digit
  code, safety fingerprint, countdown, and success/timeout/error states. The
  overlay is part of the same QML root as the robot face, so it follows the
  `displayRotation: 180` compensation for the inverted Head V2.3 display.

### Android app structure

- Location: `android/`, package `dev.shatrox.robot`, app label `Shatrox`.
- Build: Gradle 8.13, AGP 8.13.2, Kotlin 2.0.21, JDK 21 for builds,
  `minSdk = 26`, `compileSdk = 36`, `targetSdk = 36`.
- Single Gradle module with package layers: `data/` (DTOs, Retrofit API,
  certificate pinning with 8 s streaming read timeout, repository, settings
  store, mDNS + `/24` local-subnet discovery/auto-roaming, QR parser),
  `ui/` (theme, components, screens, ViewModel), `app/` (`MainActivity`,
  `ShatroxApplication`).
- Dependencies: Jetpack Compose, Material 3, Lifecycle/ViewModel, Retrofit +
  OkHttp + kotlinx.serialization, DataStore, Android Keystore AES-GCM token
  encryption, CameraX + ZXing for QR scanning.
- Permissions: `INTERNET`, `ACCESS_NETWORK_STATE`, `CAMERA` (optional QR
  scanning; manual 6-digit entry works when camera permission is denied).
- TargetSdk 36 receives implicit local-network access on Android 17 through
  `INTERNET`; no `ACCESS_LOCAL_NETWORK` runtime permission is required at this
  target level. A future targetSdk 37 upgrade adds that permission flow.

## 3. Pairing

Pairing is app-driven only; there are no voice pairing/unpairing commands.
The robot screen and speech guide the user:

1. The app discovers robots via mDNS `_shatrox._tcp.local` or the user enters
   the robot IP/hostname and port manually (default `8081`).
2. Tapping **Pair** probes the robot certificate (pinned by its SHA-256
   fingerprint), shows the 64-bit certificate safety code (`XXXX-XXXX-XXXX-XXXX`),
   sends `POST /api/v1/pair/request`, and the robot enters a 120-second pairing
   window.
3. The robot screen switches to the pairing overlay and the robot speaks:
   `Pairing mode. Scan the QR code on my screen or enter the six digit code in the app.`
4. The user scans the QR code (auto-pins the certificate and fills the code)
   or enters the 6-digit code and confirms the 64-bit safety fingerprint matches
   the robot screen.
5. The app submits `POST /api/v1/pair` over pinned HTTPS. On success the robot
   speaks `Your phone is now paired.`, shows a success state briefly, stores
   only the SHA-256 hash of a new 256-bit per-device token, and returns the
   token once to the app. The app encrypts the token with Android Keystore.
6. Failures: wrong codes decrement attempts with a clear message; five wrong
   attempts lock the window and the robot speaks `Pairing failed.`; expiry
   returns `pairing_expired` and the robot speaks `Pairing timed out.`; rate
   limits return HTTP 429; a busy robot or already-active pairing window
   returns HTTP 409 (`robot_busy` or `pairing_already_active`) without
   overwriting the active pairing session.
7. **Unpair:** Settings has **Unpair phone**, which calls
   `POST /api/v1/pair/self`, revokes that device token on the robot (closing
   any active SSE or MJPEG stream using that token), and clears the local
   profile. **Forget robot locally** clears only phone data for offline
   recovery. An admin recovery command
   `python3 /usr/local/bin/robot_api.py --revoke-all` revokes all device
   tokens if the phone is lost.

TLS certificate pinning is mandatory: the API only listens on HTTPS, and the
app trusts only the paired robot certificate fingerprint. A certificate or
identity mismatch shows an explicit error and requires unpair/re-pair; the app
never silently trusts a changed certificate.

### Away-from-home showcase (Phone Hotspot + Auto-Roaming)

To showcase Shatrox outside your home Wi-Fi with full live MJPEG FPV, low-latency
hold-to-drive, and internet access for Brave web search:

1. Configure your phone hotspot to use **2.4 GHz & 5 GHz** (not 6 GHz-only, as
   Raspberry Pi 5 is Wi-Fi 5) and **WPA2/WPA3-Personal** (or WPA2-Personal).
2. Add your phone hotspot as a lower-priority secondary Wi-Fi profile on the Pi
   (home Wi-Fi defaults to priority `0`; hotspot defaults to `-10` so home Wi-Fi
   always wins at home):
   ```bash
   sudo add-wifi.sh "<YourHotspotSSID>"
   ```
3. Away from home, enable your phone hotspot. The Pi connects automatically in
   ~5-10 seconds and `MdnsAdvertiser` rebinds `_shatrox._tcp.local` to the new
   IPv4 address.
4. When the app detects the saved home IP is unreachable, it runs both mDNS
   (`_shatrox._tcp.local`) and a bounded parallel `/24` local-subnet probe
   (covering phone hotspot interfaces `ap0`/`wlan1`/`swlan0` where Android
   `NsdManager` does not query), matches the already-pinned 256-bit certificate
   fingerprint and `server_id`, verifies `/health` + `/info` over pinned TLS,
   and updates the saved host address with no re-pairing. Settings also provides
   **Find on network** and **Switch address** for manual switching.
5. Returning home: turn off your phone hotspot and NetworkManager automatically
   rejoins your higher-priority home Wi-Fi (~10 s), and the app roams back.

## 4. API Reference

Base URL: `https://<robot-ip>:8081/api/v1`

All authenticated endpoints require `Authorization: Bearer <token>` where the
token is either a per-device paired token or the bootstrap token in
`/etc/ai-chatbot/api.token`. Errors use
`{"ok": false, "error": "<code>", "message": "<safe text>"}` with appropriate
HTTP status codes. Access logs never contain tokens, codes, query strings, or
request bodies.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | no | Public health/version/enabled status |
| POST | `/pair/request` | no | Rate-limited pairing window trigger (screen + speech); requires robot idle |
| POST | `/pair` | no | Exchange a valid 6-digit code for a per-device token over pinned HTTPS |
| POST | `/pair/self` | yes | Revoke the calling device's own token |
| GET | `/info` | yes | Robot identity, certificate fingerprint, backend/model, capabilities |
| GET | `/live` | yes | State, motion, motor status, chatbot status, volume, camera metadata, warnings |
| GET | `/events` | yes | SSE stream of `snapshot` events (app falls back to polling) |
| GET | `/diagnostics?checks=...` | yes | Structured read-only Pulse diagnostics |
| POST | `/diagnostics/full` | yes | Full read-only diagnostic including temporary camera capture |
| GET | `/camera/latest` | yes | Latest JPEG snapshot |
| GET | `/camera/stream?profile=low\|medium\|high` | yes | MJPEG teleop stream with camera lease/preemption |
| POST | `/control/motion` | yes | `{action, speed?, duration?, angle?, hold?, linear?, angular?, ttl?}` timed move/turn, dead-man `hold_drive` (`hold: true`), or continuous `drive_twist` (`linear`/`angular` `-1..1`, `ttl: 0.2..1.0` s) |
| POST | `/control/stop` | yes | Emergency stop (`STOP_MOTION` + motor stop fallback) |
| POST | `/control/explore` | yes | `{enabled: bool}` explore start/stop; while exploring, `motion.json["explore"]` also spawns/terminates the on-demand depth clearance worker (no API change) |
| POST | `/control/obstacle-behavior` | yes | `{behavior: stop_only\|backup\|backup_and_turn}` |
| POST | `/control/volume` | yes | `{percent: 0..100}` speaker volume |
| POST | `/control/camera` | yes | Capture frame + local VLM description |
| POST | `/control/assistant` | yes | `{text}` typed command via `TEXT_QUERY` |
| POST | `/control/listen` | yes | `{action: start\|stop}` robot listening |
| POST | `/control/reset` | yes | Reset conversation memory |
| POST | `/system/power` | yes | `{action: shutdown\|reboot, confirm: SHUTDOWN\|REBOOT}` |

### Pairing overlay files

- `/run/ai-robot/pairing.json` (`0600`): atomic state
  `{version, state: idle|active|success|expired|error, code, qr_path,
  safety_code, fingerprint, robot_name, server_id, phone_name, expires_at,
  remaining_ms, updated_at}`.
- `/run/ai-robot/pairing-qr.png` (`0600`): QR PNG present only while active.
  Payload: `shatrox://pair?v=1&host=<host>&port=<port>&fp=<sha256>&code=<6
  digits>&sid=<server-id>&name=<robot-name>`.

### Camera streaming and preemption

- Profiles: `low` 320x240@5 fps q45, `medium` 480x360@8 fps q55, `high`
  640x480@10 fps q65 (configured in `robot_api.py`; default from
  `[api] stream_profile`).
- When `[camera] hub_enabled = true` (default), `shatrox-camera.service`
  (`python/camera_hub.py`) owns Camera Module 3 persistently via `picamera2`
  (full-FoV `2304x1296` sensor -> `640x480` main + `320x240` lores RGB888,
  orientation from `[camera] rotation_180` default `false`/0 deg for Head V2.3,
  TurboJPEG encode, 15 s idle auto-sleep). Android MJPEG streaming, assistant
  captures, vision navigation, and full diagnostics all share the warm hub
  over `/run/ai-robot/camera-hub.sock` with **zero stream restarts**
  (`capabilities.camera_hub = true` in `/api/v1/info`). `/api/v1/info` also
  reports `camera_rotation_180` from the same `[camera]` config section.
- Fallback (`[camera] hub_enabled = false` with `shatrox-camera` stopped):
  `robot_api.py` falls back automatically to `rpicam-vid` + `camera_lease.py`
  lock files under `/run/ai-robot` (same `[camera] rotation_180` setting ->
  `--rotation 0` for Head V2.3, `--rotation 180` for legacy Head V1); when a
  still capture requests the camera, the stream pauses and reconnects
  automatically afterward. Control commands
  use separate HTTPS requests, Emergency Stop uses a dedicated short-timeout
  client, and backgrounding the app pauses live SSE and MJPEG streams
  automatically and resumes live view with a visible connecting/error/retry
  state on return.

### Power sequence

`POST /system/power` validates the confirmation string, sends `POWER_PREP` to
the assistant (cancel active turn/TTS/vision/explore and stop motors), calls
motor stop as a fallback, rejects the action if neither stop path can be
confirmed, then schedules the Pi warning and power action:
- shutdown speaks `Shutting down in 3 seconds.` then runs `shutdown -h now`;
- reboot speaks `Rebooting in 3 seconds.` then runs `systemctl reboot`.
The API returns HTTP 202 before the Pi goes offline. The app requires a
destructive confirmation dialog with a hold-to-confirm button and disables
controls while waiting.

## 5. App UI

- **Navigation:** 4 bottom tabs (`Home`, `Drive`, `Assistant`, `Health`) with
  custom 24 dp Shatrox vector icons, plus TopAppBar persistent Signal-Orange
  `STOP` pill and `Settings` gear icon.
- **Onboarding:** 3-step indicator (`1 Discover`, `2 Verify`, `3 Paired`),
  nearby mDNS discovery, manual address entry, 2-line 64-bit safety fingerprint
  card, prominent QR scan CTA with corner-bracket viewfinder, and 6-box
  monospace OTP code input.
- **Home:** pull-to-refresh live animated robot face mirroring QML state/gaze,
  dual-arc front sonar radar card, 4 quick actions (`Capture`, `Explore`,
  `Come here`, `Listen`), latest snapshot card with pinch-to-zoom fullscreen
  viewer, and last exchange preview linking into Assistant.
- **Drive:** zero-scroll FPV cockpit with pinned MJPEG viewport (`Off`/`Low`/
  `Medium`/`High` quality selector), floating L/R sonar proximity HUD, compact
  `60`/`80`/`100%` speed + `Hold`/`Step` mode + `Tune` modal bottom sheet
  (step duration, turn angle, obstacle avoidance), D-Pad for Hold and Step
  modes plus Hold-mode Virtual Analog Thumbstick sending continuous
  `drive_twist(linear, angular)` when `/api/v1/info` advertises
  `capabilities.twist_drive = true` (falling back to 4-way `hold_drive`
  otherwise, `~550 ms` Pi auto-stop watchdog) and center `STOP` puck, bottom quick dock (`Explore`,
  press-and-hold `Mic PTT`, `Volume` bottom sheet), plus auto/toggled
  full-bleed **Landscape FPV** controller.
- **Assistant:** conversation bubble feed (with `PULSE`/`VISION`/`SHATROX`
  tags and inline zoomable vision snapshots), quick command chips (`Around you?`,
  `What do you see?`, `Seen earlier?`, `Find phone`, `Come here`, `Vitals`,
  `Weather`, `Time`, `Explore`), and IME-pinned composer bar with dedicated
  press-and-hold Robot Mic PTT.
- **Health (Pulse):** pull-to-refresh status banner + `Full Check`, 2x2 visual
  telemetry gauges (CPU Thermal, Memory, Storage, 5V Power & Uptime), 8-service
  2-column matrix, and collapsible Network/Hardware/System accordion cards.
- **Settings:** connection card with 64-bit safety fingerprint copy, Test
  connection, Unpair phone, Forget locally, Theme (`System`/`Light`/
  `Dark` WCAG AA brand themes), default stream quality, default drive mode
  (`Hold`/`Step`), live view and haptic toggles, and hold-to-confirm Robot
  power danger zone.
- **Design kit:** editable FigCraft v2 UI/UX spec lives in
  `design/android-ui-v2/shatrox-android-v2.figcraft` (generated reproducibly
  by `design/android-ui-v2/build_ui_kit.py`).
- **Branding:** dark (`#000000` / `#171511` / `#F5B82E`) and WCAG AA light
  (`#F4EFE6` / `#FDFBF7` / `#8F6210`) Tactile Instrument themes use the
  Shatrox brand palette from `brand/README.md`, bundled Sora and IBM Plex Mono
  fonts (tabular numerals) with OFL licenses, and canonical Rox assets. Dynamic
  Material You colors are disabled to preserve the brand.

### Screenshots

Screenshots use a local demo API (loopback address, synthetic robot data, and
a clearly labeled synthetic demo camera frame); no real robot IP, device data,
or camera imagery is included. Status bars are cropped for a clean docs frame.

The README hero is the 1024x500 landscape campaign banner
[`images/android/shatrox-android-feature-graphic.png`](../images/android/shatrox-android-feature-graphic.png);
a 1080x1920 portrait poster is also available at
[`images/android/shatrox-android-hero.png`](../images/android/shatrox-android-hero.png).
Both are built with ArtCraft FigCraft from the clean dark Home screen and
the Shatrox brand lockup/palette. Editable source:
`design/android-campaign/android-campaign.figcraft`; reproducible generator:
`design/android-campaign/build_campaign.py` (`python3 design/android-campaign/build_campaign.py`,
requires `figcraft-cli` and the bundled Sora / IBM Plex Mono fonts installed for fontconfig).

<table>
<tr>
<td width="50%">

![Home dark](../images/android/shatrox-android-monitor-dark.png)
*Home: live animated robot face, dual-arc sonar radar, quick actions, and snapshot*

</td>
<td width="50%">

![Drive Cockpit dark](../images/android/shatrox-android-control-dark.png)
*Drive Cockpit: live MJPEG viewport, sonar HUD, hold-to-drive D-Pad/Stick, and quick dock*

</td>
</tr>
<tr>
<td width="50%">

![Assistant dark](../images/android/shatrox-android-assistant-dark.png)
*Assistant: conversation bubbles, inline vision snapshot, quick chips, and Mic PTT*

</td>
<td width="50%">

![Health dark](../images/android/shatrox-android-diagnostics-dark.png)
*Health (Pulse): nominal banner, 2x2 telemetry gauges, 8-service grid, and accordions*

</td>
</tr>
<tr>
<td width="50%">

![Settings dark](../images/android/shatrox-android-settings-dark.png)
*Settings: 64-bit safety fingerprint, WCAG AA themes, drive defaults, and robot power*

</td>
<td width="50%">

![Home light](../images/android/shatrox-android-monitor-light.png)
*Light theme (WCAG AA): Home*

</td>
</tr>
<tr>
<td width="50%">

![Drive Cockpit light](../images/android/shatrox-android-control-light.png)
*Light theme (WCAG AA): Drive Cockpit*

</td>
<td width="50%">

</td>
</tr>
</table>

## 6. Build, Install and Test

Requirements: Android SDK at `/path/to/Android/Sdk` (set `ANDROID_HOME` and
`ANDROID_SDK_ROOT`), JDK 21 for Gradle (`JAVA_HOME=/path/to/jdk-21`), and the
Gradle wrapper in `android/`.

```bash
cd android
export ANDROID_HOME=/path/to/Android/Sdk
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export JAVA_HOME=/path/to/jdk-21

./gradlew --no-daemon :app:testDebugUnitTest
./gradlew --no-daemon :app:lintDebug
./gradlew --no-daemon :app:assembleDebug
./gradlew --no-daemon :app:assembleDebugAndroidTest

# Sideload debug APK
adb install -r app/build/outputs/apk/debug/app-debug.apk

# Instrumented Compose UI tests on a connected device
adb shell am instrument -w -e class dev.shatrox.robot.UiScreensTest \
  dev.shatrox.robot.test/androidx.test.runner.AndroidJUnitRunner
```

Local testing with the robot offline: run a mock HTTPS robot API on the
laptop, use `adb reverse tcp:18081 tcp:18081`, and pair the app against
`127.0.0.1:18081`. `apksim` (Android CLI `ANDROID_CLI_APKSIM=1 android apksim`)
can run APK UI tests headlessly when compatible; a physical Android 17
device is the reference for permissions, TLS, mDNS, and live stream tests.

## 7. Configuration Example

```ini
[api]
enabled = true
host = 0.0.0.0
port = 8081
robot_name = Shatrox
token_file = /etc/ai-chatbot/api.token
tls_cert_file = /etc/ai-chatbot/api-tls/cert.pem
tls_key_file = /etc/ai-chatbot/api-tls/key.pem
server_id_file = /etc/ai-chatbot/api-tls/server_id
token_store_file = /etc/ai-chatbot/api_tokens.json
pairing_ttl_seconds = 120
pairing_max_attempts = 5
pairing_rate_limit = 6
pairing_rate_window_seconds = 60
stream_profile = medium
```

## 8. Security Notes

- Bind the API only on a trusted LAN; never expose port `8081` to the
  internet. There is no cloud relay.
- TLS certificate/key, bootstrap token, and token store are `0600 root:root`
  in `/etc/ai-chatbot/`; pairing overlay files are `0600 root:root` under
  `/run/ai-robot`.
- Per-device tokens are stored hashed on the Pi; plaintext tokens are never
  logged or written to disk on the robot.
- The app stores the device token encrypted with Android Keystore and sets
  `allowBackup=false` plus data-extraction exclusions.
- Access logs contain only method, path, status, and latency.
- Pairing speech uses the existing TTS path; wake word detection is paused
  during speech and no raw pairing code is logged.

## 9. Rollback and Troubleshooting

- **Rollback API:** set `[api] enabled = false` in
  `/etc/ai-chatbot/config.ini` and restart `shatrox-api`:

  ```bash
  sudo systemctl restart shatrox-api
  ```

  `/api/v1/health` remains reachable and reports `enabled=false`; all other
  endpoints return HTTP 503 `api_disabled`. To stop the service completely:
  `sudo systemctl disable --now shatrox-api`.
- **Rollback Camera Hub:** set `[camera] hub_enabled = false` in
  `/etc/ai-chatbot/config.ini`, stop/disable the hub so IMX708 is released,
  and restart the API and chatbot (or rerun `sudo ./setup.sh --force --step 08`):

  ```bash
  sudo systemctl disable --now shatrox-camera
  sudo systemctl restart ai-chatbot shatrox-api
  ```

  (`camera_hub.py` also exits cleanly on start if `[camera] hub_enabled = false`.)
- **Pairing problems:** confirm the phone and robot are on the same LAN and
  mDNS is not blocked; use manual address entry. Check
  `sudo journalctl -u shatrox-api -n 100 --no-pager`. If the certificate
  changed after reinstall, unpair and pair again.
- **TLS errors:** the app reports certificate fingerprint mismatch and refuses
  to connect; do not disable pinning.
- **Camera stream:** 409/busy means another capture or vision task owns the
  camera; the app shows a `PAUSED` state and retries automatically (or tap to
  retry). Streaming OkHttp clients use an 8 s read timeout so dropped Wi-Fi
  transitions to `ERROR`/reconnect rather than hanging on a stale frame. Check
  `ls -l /run/ai-robot/camera.*` lock files and
  `sudo journalctl -u shatrox-api -n 100 --no-pager`.
- **Discovery / hotspot roaming:** `LocalSubnetDiscovery` probes port `8081`
  across local `/24` interfaces (prioritizing hotspot interfaces) and ignores
  robots reporting `enabled=false`. If auto-roam does not find the robot after
  switching networks, use Settings **Find on network** or **Switch address**.
- **Power:** if `power_prep_failed` is returned, the robot could not confirm
  motors stopped; check `shatrox-motor-control` and `ai-chatbot` services
  before retrying. Use physical K8 or the existing voice shutdown as fallback.
- **App logs:** `adb logcat` filtered by `dev.shatrox.robot`; no tokens or
  codes are logged.
