# Android Companion App and Remote API Results

Status: **implemented and validated on RPi 5 and a physical Android 17 phone**
Recorded: 2026-12-25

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
    displayed real frames (Medium profile).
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
