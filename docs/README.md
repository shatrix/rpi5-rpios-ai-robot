# Documentation Index

Reference documentation for the Shatrox AI Robot. The `docs/` tree is organized
by purpose so current documentation stays separate from design history and
measured validation records.

## Current reference documentation

- [Hardware Connections](HARDWARE_CONNECTIONS.md) - wiring, pinout, GPIO safety,
  and parts reference
- [Bill of Materials (BOM)](BOM.md) - verified hardware inventory, Mid-2025 vs
  Dec 2026 DE/EU retail and cheapest single-number cost tables, and STL filament
  volumes
- [Voice Pipeline Architecture](VOICE_ARCHITECTURE.md) - current runtime
  component, state, routing, streaming, cancellation, motor, diagnostics,
  web-search, repeat-echo, vision/visual-clearance, telemetry, and deployment flows
- [Android Companion App and Remote API](ANDROID_APP.md) - app usage, TLS
  pairing, QR/manual pairing, remote API reference, MJPEG teleop, power
  control, light/dark brand themes, build/install, and troubleshooting
- [Verification Guide](../VERIFICATION_GUIDE.md) - hands-on tests and expected
  logs/telemetry
- [Project README](../README.md) - overview, setup, configuration, complete
  voice/socket command reference, and hardware gallery
- [Contributor and Agent Notes](../AGENTS.md) - repository conventions,
  verification workflow, and mandatory no-gaps closure rules
- [Brand Guide](../brand/README.md) - visual identity, assets, and usage rules
- [3D-Printable Enclosure CAD](../cad/README.md) - OpenSCAD sources (`cad/scad/`), production STLs (`cad/stl/`), Bambu Lab A1 PETG project (`cad/stl/robot-v2.3mf`), print guide, and [Head V2.3 Flat-Pi Draft](../cad/docs/HEAD_V2_DRAFT.md)

## Plans and roadmaps

Design and planning documents describe decisions, scope, and future work; where
a plan is implemented, the current behavior is documented in the reference docs
above and the evidence is under `results/`.

- [Voice Roadmap](plans/VOICE_ROADMAP.md) - Phase 2A/2B planned work and
  implemented Phase 2C (Parakeet ASR) / Phase 3 / repeat-command decisions
- [Pulse System Diagnostics Plan](plans/PULSE_SYSTEM_DIAGNOSTICS_PLAN.md) -
  deterministic self-awareness/diagnostics design
- [Repeat After Me Command Plan](plans/REPEAT_COMMAND_PLAN.md) - deterministic
  echo command design, grammar, tests, and rollback
- [Vision Navigation Hardening and Speed Plan](plans/VISION_NAVIGATION_PLAN.md) -
  settled-motion search/come-here design, cancel safety, and nav speed plan
- [Android Companion App and Remote API Plan](plans/ANDROID_APP_PLAN.md) -
  approved plan for the Android app, TLS pairing, MJPEG teleop, diagnostics,
  power control, brand design system, and phased verification
- [Motion, Obstacle Avoidance, and World-Awareness Roadmap](plans/MOTION_PERCEPTION_ROADMAP.md) -
  tiered roadmap: Tier 1 complete and floor-validated (Phase A1 `Twist` + APF,
  Phase A2 soak-validated `picamera2` hub, Phase A3 ONNX `YOLO11n` 11.2-12.0 Hz
  fast vision + rolling world memory, Phase A3b Gate 1 + Gate 2 + visual stall
  escape floor-validated) and planned Tier 2 I2C sensors (IMU, 8x8 ToF, INA219)
- [Power Supply and Battery Telemetry Options](plans/POWER_SUPPLY_PLAN.md) -
  research capture and BOM/wiring plan for a single battery source
  (Waveshare UPS Module 3S candidate, alternatives, I2C telemetry, in-place
  charging); decision pending
- [Production Engineering & Mass-Manufacturing Study](plans/PRODUCTION_DFM_PLAN.md) -
  reviewed pre-RFQ DFM/NPI architecture, 1k/10k COGS & NRE planning model,
  CM5 baseline vs EVT-gated RK3576 cost-down, compliance timelines, and
  6-station factory EOL plan
- [Arm Upgrade Plan](plans/ARM_UPGRADE_PLAN.md) - planned, not implemented arm
  extension
- [Rust Migration Evaluation](plans/RUST_MIGRATION_EVALUATION.md) - live Pi 5
  RSS/CPU baseline, component-by-component Rust trade-offs, verified Pi 5 crate
  guardrails, and targeted hybrid path (evaluation only, parked)

## Results and validation records

Measured baselines, phase results, gate-closure records, and live Pi validation
evidence live under `results/`:

- [Phase 0 Voice Baseline](results/VOICE_PHASE0_BASELINE.md) - measured
  pre-Phase-1 baseline and methodology
- [Phase 1 Voice Results](results/VOICE_PHASE1_RESULTS.md) - Phase 1 measured
  results and passed gate status
- [Phase 1 Gate Closure Runbook](results/VOICE_PHASE1_GATE_CLOSURE.md) -
  gate-closure procedure and evidence
- [Phase 2C ASR Upgrade Results](results/VOICE_PHASE2C_RESULTS.md) -
  Parakeet TDT-CTC 110M INT8 benchmark, live Pi 5 validation (6.5% human WER,
  27/30 router, 126 ms p50), coexistence, and VOSK rollback
- [Pulse Diagnostics Results](results/PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md) -
  Pulse local/Pi validation and package notes
- [Brave Web Search Results](results/WEB_SEARCH_RESULTS.md) - Phase 3
  implementation, live Pi measurements, privacy, and rollback
- [Vision Navigation Validation Results](results/VISION_NAVIGATION_RESULTS.md) -
  search/come-here hardening, capture/VLM benchmarks, and Pi validation
- [Visual Clearance Results](results/VISUAL_CLEARANCE_RESULTS.md) -
  Phase A3b Gate 1 (desk/coexistence/rollback), Gate 2 (live floor motion), and
  live floor re-test (visual stall escape, K1 lockout, `come here` calibration)
- [Android Companion App Results](results/ANDROID_APP_RESULTS.md) - local and
  device validation for the Android app, remote API, TLS pairing, live stream,
  power control, and themes
- [Arabic / Egyptian Feasibility Spike](results/ARABIC_EGYPTIAN_FEASIBILITY_SPIKE.md) -
  100% on-device Pi 5 4 GB feasibility benchmark for Egyptian Arabic TTS
  (`tiny-voca` ONNX + `espeak-ng-arz`), LLM (`Jais-3-0.9B` vs `Qwen3.5-0.8B` in
  Masri & English), and ASR (`moonshine-base-ar`, `faster-whisper-small-egy`,
  real-mic noise forensics, and `EgypTalk-ASR-v2` next step)

## Organization rule

- Keep current user/developer reference documentation at the top level of
  `docs/`.
- Put design documents, plans, and roadmaps in `docs/plans/`.
- Put baselines, measured results, validation records, and gate-closure
  evidence in `docs/results/`.
- Add every new document to this index and keep relative links valid.
