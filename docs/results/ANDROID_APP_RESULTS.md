# Android Companion App and Remote API Results

Status: **implemented and validated on RPi 5 and a physical Android 17 phone**
Recorded: 2026-12-25 (updated 2026-12-29 with v2 UI/UX, `hold_drive`, hotspot
auto-roaming, and hardening validation)

Plan: [plans/ANDROID_APP_PLAN.md](../plans/ANDROID_APP_PLAN.md)
Reference: [ANDROID_APP.md](../ANDROID_APP.md)

## 1. Local Automated Validation

- Python unit/HTTP/pairing/power/stream tests:
  `tests/unit/test_robot_api.py` and `tests/unit/test_camera_lease.py` cover
  HTTPS/TLS material, health/auth, live aggregation, diagnostics, motion and
  control validation, typed assistant commands, camera snapshot/stream
  framing, pair request/code exchange/attempt lockout/expiry/rate limit/QR
  overlay, hashed token storage, self-unpair, TLS pinning inputs, mDNS
  properties/lifecycle, confirmation-required shutdown/reboot, power prep
  failure/retry, SSE snapshots, and camera lease yielding.
- Chatbot tests cover `TEXT_QUERY` queueing/state guards/recovery,
  `ANNOUNCE` ordered speech with privacy-safe logging, and `POWER_PREP` quiet
  stop.
- Android JVM tests (`:app:testDebugUnitTest`): 16 tests passing across
  `PairingQrTest` (3), `CertificatePinningTest` (2), and
  `RobotRepositoryTest` (11: live/auth/TLS mismatch/login/pairing/identity
  mismatch/probe/connection test/power/photo/unpair/SSE/MJPEG parsing).

## 2. Local Android Validation

- `:app:testDebugUnitTest`: 16/16 passing.
- `:app:lintDebug`: passing (warnings only, including expected targetSdk 36 /
  dependency update notices).
- `:app:assembleDebug`, `:app:assembleDebugAndroidTest`, `:app:assembleRelease`:
  passing.
- apksim (`ANDROID_CLI_APKSIM=1 android apksim -- am --instance app-test
  instrument -w ...`): `UiScreensTest` **4/4 passing in 1.13 s** after updating
  Espresso/test runner for Android 17 compatibility.
- Full repo checks: `pytest -q` **264 passed**; `uvx ruff check python/ tests/
  tools/vision-nav-bench.py` passed; `py_compile`, `bash -n`, `git diff
  --check`, docs link/fence/privacy contract tests passed.

## 3. Physical Android 17 Device Validation

Device: physical Android 17 phone (API 37), connected via adb (wireless
debugging; `adb reverse` used for local mock HTTPS API).

- Instrumented Compose UI tests `UiScreensTest`: 4/4 passing on device.
- Manual end-to-end against local mock HTTPS robot API via
  `adb reverse tcp:18081 tcp:18081`:
  - Onboarding and manual address pairing: TLS certificate probe succeeded,
    robot pairing request triggered mock pairing overlay/speech logs
    (`Pairing mode...`), safety fingerprint `7C89-809E` matched, manual code
    + fingerprint confirmation paired successfully, mock robot logged
    `Your phone is now paired.`, token store contained only the SHA-256 hash
    of the issued per-device token, and the app transitioned to Monitor.
  - Monitor: live state, service status, conversation turns, camera snapshot
    (loaded from mock `/camera/latest`), and top bar STOP rendered.
  - Control: enabling live view displayed live MJPEG frames; background
    stream connection held while on Control; drive forward command reached the
    mock motor controller and returned `moving_forward` then timed `stopped`;
    assistant text command reached `/control/assistant` and updated state.
  - Settings: Test connection returned `Connected to Shatrox Demo (API 1,
    llamacpp).`; Light theme rendered the brand light palette across cards,
    buttons, switches, dialog surface, and bottom navigation (screenshot
    reviewed); status bar/font rendering correct.
  - Power dialog: `Shut down robot?` shows hold-to-confirm button
    (`Hold to shut down`), 3-second warning description, and Cancel; cancel
    dismissed without sending a power action.
  - Unpair: confirmation dialog revoked the device token
    (`POST /api/v1/pair/self -> 200`); mock token store became `{"tokens":{}}`
    and the app returned to onboarding.
  - Diagnostics screen presence verified; full diagnostic pass validation is
    included in unit tests and will be checked on the live Pi after deploy.

## 4. Pi Deployment and Live Validation

Deployed to the RPi 5 (4 GB, Debian 13 Trixie, Python 3.13.5) after backing up
the prior repo, `/etc/ai-chatbot`, installed robot scripts, QML assets, and
systemd units on the Pi.

- `deploy-to-rpi.sh` (build artifacts excluded) + `sudo ./setup.sh --force
  --step 08` completed:
  - installed `robot_api.py`, `camera_lease.py`, `shatrox-api.service`,
    `qrcode[pil]`, `zeroconf`;
  - migrated `[api]` config keys;
  - generated `api-tls/{cert.pem,key.pem,server_id}`, `api.token`, and
    `api_tokens.json` with `0700` dir / `0600` files (all `root:root`).
- Restarted only `shatrox-api`, `ai-chatbot`, and `shatrox-display`. All 9
  services active; QML journal ended with `Shatrox Tactile Amber Robot Face
  Started` and no QML parse errors; `shatrox-api` logged
  `Shatrox API listening on https://0.0.0.0:8081` and mDNS advertised
  `Shatrox-<id>._shatrox._tcp` on the Pi's LAN address with port 8081, TLS
  fingerprint, server ID, and API version.
- `verify-robot.sh`: **PASS=20 WARN=0 FAIL=0** (all services including
  `shatrox-api`, API TLS/token permissions, HTTPS health + authenticated
  `/info`, QML/display, IPC, GPIO/I2C, camera capture, llama-server SLA).
- Live physical-device (Android 17) pairing on the real robot:
  - mDNS discovery listed `Shatrox` with matching safety fingerprint; manual
    address pairing also verified.
  - Tapping **Pair** triggered `/api/v1/pair/request`, wrote
    `/run/ai-robot/pairing.json` (active, 120 s countdown) and
    `pairing-qr.png` (`0600`), and `ANNOUNCE` spoke the approved pairing
    prompt with wake word paused.
  - Wrong 6-digit code returned `400 incorrect_code` with the remaining-attempt
    message (4 attempts left) and left the pairing window active.
  - Correct code + fingerprint confirmation returned a per-device token;
    `api_tokens.json` stored only its SHA-256 hash and device metadata; robot
    spoke `Your phone is now paired.` (`ANNOUNCE chars=25`); pairing overlay
    returned to idle after the success hold; app opened Monitor with live
    state and real camera snapshot.
- Live Monitor/Control/Diagnostics on the real robot:
  - Monitor showed live state/service/sensors/volume and the real camera
    snapshot from `/api/v1/camera/latest`.
  - Control live view ran `rpicam-vid --codec mjpeg --width 480 --height 360
    --framerate 8 --quality 55 --rotation 180 --nopreview --timeout 0` and
    displayed real frames (Medium profile). *(Historical validation used the
    legacy Head V1 180-deg camera orientation; current Head V2.3 default is
    `[camera] rotation_180=false` -> `--rotation 0`.)*
  - Triggering `POST /api/v1/control/camera` while streaming succeeded
    (`ok=true`, ~14.9 s including capture + VLM description); camera lease
    preempted the stream, capture succeeded, and the app reconnected the
    MJPEG stream afterward. Leaving Control stopped the stream; no orphan
    `rpicam-vid`/`rpicam-still` processes remained (`pgrep` clean).
  - Full diagnostic from the app passed on the real robot
    (`full_tested=true`, camera capture test healthy, no warnings); summary
    included real vitals/network/device/system info.
  - Typed `what time is it` via `/api/v1/control/assistant` was accepted
    (`TEXT_QUERY` routed/spoken) and volume set to 65% returned `Volume set to
    65%`.
  - Invalid power confirmation (`confirm=nope`) returned `400
    confirmation_required` with no state change. Actual shutdown/reboot power
    actions were **not executed live** to avoid disrupting the running Pi;
    sequencing/timeout/hold-to-confirm behavior is covered by injected-runner
    unit tests and physical-device UI/API validation.
  - `shatrox-api` access logs show only method/path/status/latency (no tokens,
    codes, query strings, or bodies). SSE snapshot polling uses a short status
    cache to avoid excessive `STATUS` chatter.
- Rollback/backup remains on the Pi; no repository-wide commits were made.

## 5. v2 UI/UX, Hold-Drive, Hotspot Auto-Roaming, and Hardening Validation (2026-12-27 to 2026-12-29)

Subsequent milestones hardened the HTTPS API/TLS/pairing stack, added dead-man
`hold_drive` + silent stop, redesigned the Android UI to v2 (`Home`, `Drive`,
`Assistant`, `Health`, `Settings`, `Landscape FPV`, WCAG AA light/dark themes),
and added phone hotspot auto-roaming (`MdnsAdvertiser` IPv4 rebind +
`LocalSubnetDiscovery` `/24` probe + `scripts-helpers/add-wifi.sh`):

- **Python & Pi automated suite:** `pytest -q` **316 passed** (including
  stalled-TLS handshake protection, cross-process token-store `flock`,
  revocation stream disconnect, 64-bit safety codes, `hold_drive` dead-man TTL
  auto-stop, `_hw_lock` explore-resume cancellation, and stale camera-lease
  request protection). `py_compile`, `bash -n`, and `git diff --check` clean.
- **Android JVM & UI tests:**
  - `:app:testDebugUnitTest`: **23/23 passed** across 4 test classes:
    `CertificatePinningTest` (3), `DiscoverySubnetTest` (4), `PairingQrTest`
    (3), and `RobotRepositoryTest` (13).
  - `:app:lintDebug` and `:app:assembleDebug` clean.
  - Instrumented Compose UI tests (`UiScreensTest`): expanded from 4 to **7**
    screen tests covering Onboarding (discovery + pairing waiting/code), Home,
    Drive, Assistant, Health, and Settings.
- **Security & reliability hardening verified in code/tests:**
  - 64-bit safety fingerprint (`XXXX-XXXX-XXXX-XXXX`) derived locally from the
    pinned certificate (never server-supplied `/pair/request` text).
  - Streaming OkHttp clients use an `8 s` read timeout (`callTimeout(0)`) so
    dropped Wi-Fi recovers cleanly instead of hanging live state or MJPEG.
  - Profile-generation guards prevent stale live/photo/diagnostics/action
    responses from overwriting a newly paired or unpaired profile.
  - Drive lifecycle `ON_START`/`ON_STOP` pauses and resumes MJPEG with visible
    `CONNECTING`/`PAUSED`/`ERROR`/retry states; Step mode is D-Pad-only while
    Hold mode supports D-Pad and Virtual Analog Thumbstick with `rememberUpdatedState`
    and gesture-cancel cleanup; Landscape FPV respects `safeDrawing` insets and
    restores system-bar icon appearance on exit.
  - Light/dark theme tokens verified mathematically for WCAG AA contrast
    (Light `primary #8F6210` on `card #FDFBF7` = `5.18:1`, on `bg #F4EFE6` =
    `4.67:1`, on `primaryDim #FAEEC9` = `4.62:1`; `green #177847` = `5.33:1`;
    `orange #B03F11` = `5.70:1`; `textDim #6F6658` = `5.47:1`/`4.93:1`);
    FigCraft v2 source (`design/android-ui-v2/`) regenerated to match.
- **Live RPi 5 verification (2026-12-29):**
  - Deployed updated Python runtime, QML display (`qa_hold` precedence over
    `follow_up`), and `add-wifi.sh`; SHA-256 hashes verified 1:1 against repo; all
    9 systemd services active.
  - `sudo bash scripts-helpers/verify-robot.sh`: **PASS=20 WARN=0 FAIL=0**
    (including 64-bit safety code, API TLS/token `0600` perms, authenticated
    `/info`, camera capture, and live `llama-server` text/tool/vision SLA).
  - Phone hotspot roaming (`add-wifi.sh` + `MdnsAdvertiser` rebind +
    `LocalSubnetDiscovery` `/24` probe) and dead-man `hold_drive`/silent stop
    are covered by Python/JVM unit tests and Android build/UI checks; full
    live away-from-home hotspot handover and on-floor motor hold-drive checks
    remain manual steps in `VERIFICATION_GUIDE.md`.

## 6. Touch-Target, Accessibility Semantics, and Tab-State Polish (2026-12-30)

- **48 dp minimum touch targets:** TopAppBar `Back`, `STOP`, and `Settings` controls (`ShatroxApp.kt`), `DriveScreen` (`Tune`, `D-Pad/Stick` toggle, `Capture`, `Fullscreen FPV`), `HealthScreen` (`Full Check`, accordions), `AssistantScreen` (`Reset`, quick prompt chips), and `Common.kt` (`SegmentedControl`, `SelectionButton`).
- **Accessibility semantics:** `SegmentedControl` uses `selectableGroup()` + `selectable(selected, role = Role.RadioButton)`; `SelectionButton` exposes `selected`; `HealthScreen` accordions expose `Role.Button` + `stateDescription` (`Expanded`/`Collapsed`); `DriveScreen` D-Pad buttons and portrait/landscape Mic PTT expose `stateDescription` and `onClick` accessibility actions for assistive services.
- **Tab-state persistence:** `ShatroxApp.kt` wraps main tabs in `rememberSaveableStateHolder().SaveableStateProvider(key = currentTab.name)`, preserving Drive tuning/input-style, Health accordion state, and Assistant draft text across tab switches and opening/closing Settings while still running `DisposableEffect` cleanup (stopping MJPEG stream and hold-drive when leaving Drive).
- **Assistant IME fix:** Added `android:windowSoftInputMode="adjustResize"` in `AndroidManifest.xml` and `.consumeWindowInsets(contentPadding)` in `ShatroxApp.kt` after live Pixel testing caught window-panning overlap with the status bar and double bottom-bar/IME padding.
- **Automated & physical-device verification (JDK 21 + Pixel 10 Pro XL):**
  - `./gradlew testDebugUnitTest lintDebug assembleDebug assembleDebugAndroidTest assembleRelease` -> **BUILD SUCCESSFUL** (zero lint errors).
  - Live `UiScreensTest` on Pixel 10 Pro XL: **7/7 passed** (`9.37 s`, including selected/accordion semantics); test APK uninstalled after run.
  - Live physical-Pixel visual verification against the real robot: `Home` (`LIVE · SSE`, sonar), `Drive` (`LIVE · MED` MJPEG stream + 48 dp controls), `Health` (`All Systems Nominal`, 8/8 services, accordions), `Settings` (`ONLINE`, `TLS Pinned`, 48 dp segmented controls), `Assistant` (composer + quick chips sit flush above IME keyboard with TopAppBar intact), and tab-state persistence (`test draft` preserved across Settings -> Back). Live Wi-Fi-to-hotspot roaming remains `not verified`.
