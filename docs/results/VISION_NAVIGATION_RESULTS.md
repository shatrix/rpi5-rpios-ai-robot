# Vision Navigation Validation Results

Status: **implemented and validated** (2026-12-25)
Plan: [VISION_NAVIGATION_PLAN.md](../plans/VISION_NAVIGATION_PLAN.md)

## 1. Implementation Summary

- `python/system_tools.py`:
  - Added cancel-aware `_wait_for_motion_stopped()` / `_run_vision_motion()`
    helpers that wait for `motion.json` to report `stopped` and always stop
    motors on cancel/timeout.
  - Rewrote `vision_search_object()` and `vision_come_here()` to wait for
    settled motion before capture, abort cleanly on camera/model failures,
    stop on every abort path, restore search heading on miss, and search toward
    the last-seen side when a person is lost.
  - Added cancel-aware `rpicam-still` capture with configurable immediate mode,
    timeout, quality, `--thumb none`, and one retry; tightened nav VLM queries
    to `temperature=0.0`, `num_predict=8`, exact one-token prompts, with one
    retry on backend failure.
  - Fixed `_parse_search_response()` to accept exact `YES_LEFT`,
    `YES_CENTER`, and `YES_RIGHT` tokens as well as free-text answers.
- `python/ai-chatbot.py` + `config/ai-chatbot.ini`:
  - Defaults: `nav_vision_resolution = 224x168`,
    `nav_capture_timeout_ms = 50`, `nav_jpeg_quality = 75`,
    `nav_immediate_capture = true`.
  - Clamped config getters for timeout/quality/immediate capture.
  - Step 08 migrates old `280x210` default to `224x168` while preserving
    explicit custom values and adds missing keys.
- `tools/vision-nav-bench.py`: reproducible capture/VLM latency harness with
  JSON output.
- Tests: new `tests/unit/test_vision_navigation.py` plus config/migration
  contract coverage.

## 2. Local Validation

- `PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider`: **224 passed**
  (includes 21 vision-navigation tests covering wait/cancel/timeout, capture
  flags and cancellation, retries, search/come-here sequencing, stop paths,
  heading restoration, final-attempt scan behavior, blocked approach, and
  exact-token parsing).
- Ruff (`python/`, `tests/`, `tools/vision-nav-bench.py`), `py_compile`,
  `bash -n scripts/08-install-services.sh`, `git diff --check`: passed.

## 3. Pi Deployment and Verification

- Deployed with `./deploy-to-rpi.sh <RPI_IP> <user>` and
  `sudo ./setup.sh --force --step 08`.
- Step 08 migrated camera config keys:
  `camera.nav_capture_timeout_ms`, `camera.nav_jpeg_quality`,
  `camera.nav_immediate_capture`, `camera.nav_vision_resolution`; effective
  `/etc/ai-chatbot/config.ini` now has `224x168`, `50`, `75`, `true`.
- Restarted `ai-chatbot`; all 8 services active; state `wake_listening`.
- `sudo bash scripts-helpers/verify-robot.sh`: **PASS=17 WARN=0 FAIL=0**
  (live llama-server health/text/tool-call/vision SLA passed).
- Installed `_capture_vision_frame` smoke check on Pi succeeded with
  `224x168`, `--immediate`, `-q 75`, `-t 50` (551.7 ms first invocation,
  5656-byte JPEG, no errors).
- Floor-motion live voice tests (`find my ...`, `come here`/`follow me`,
  voice/K1/STOP_MOTION interrupt) remain a user-facing check requiring a clear
  floor; motion sequencing/cancel-stop behavior is unit-tested and the
  installed code/config/VLM/camera path is deployed and verified.

## 4. Pi Speed Benchmark (`tools/vision-nav-bench.py`)

All measurements on the robot with its fixed camera scene and local
`llama-server` (`Qwen3.5-0.8B` + `mmproj-F16`). Use first-run latency for cold
requests (repeats hit llama-server slot/prompt cache and are much faster).

| Mode | Capture | Person prompt tokens | Person first-run latency | Search prompt tokens | Search first-run latency |
|---|---|---|---|---|---|
| Baseline `280x210`, `-t 350`, q93, `max_tokens=16` | 601.7 ms | 119 | 3675.2 ms | 104 | 3368.2 ms |
| Optimized `224x168`, `--immediate -t 50`, q75, `max_tokens=8` | 539.2 ms first run (270-279 ms repeated capture probes) | 91 | 2476.8 ms | 76 | 2153.1 ms |
| Optional fast `160x120`, `--immediate -t 50`, q75, `max_tokens=8` | 391.8 ms | 76 | 1790.8 ms | 61 | 1626.0 ms |

- Default kept at `224x168` for a safer detail/accuracy balance: first-run VLM
  latency is ~33-36% faster than baseline and image prompt tokens drop ~23-27%;
  `160x120` is ~50% faster and remains available through
  `[camera] nav_vision_resolution` if extra speed is preferred.
- `--immediate` saves ~300 ms versus delayed preview capture in repeated
  capture probes (270-279 ms vs 570-665 ms at 224x168).
- Exact one-token prompts + `max_tokens=8` keep VLM decode short; no new Python
  packages or global `llama-server` token-cap flags were added, so normal
  camera description behavior is unchanged.
- Benchmark repeat runs showed prompt cache reuse (e.g. 119 -> 4 prompt tokens
  on repeat 2), so the table reports the cold first-run values.
