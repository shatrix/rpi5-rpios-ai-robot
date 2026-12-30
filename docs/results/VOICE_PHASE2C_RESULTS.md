# Voice Pipeline Phase 2C Results (ASR Engine Upgrade)

Status: **implemented, deployed, and validated on Raspberry Pi 5** (2026-12-30).  
Scope: **Phase 2C** of [VOICE_ROADMAP.md](../plans/VOICE_ROADMAP.md) (primary offline ASR engine upgrade + router/target punctuation hardening). Phases `2A` (AEC) and `2B` (noisy wake/stop/double-clap threshold tuning) remain deferred until the incoming hardware-AEC conference speaker is installed.

## 1. Summary

Replaced the primary batch speech recognizer (`vosk-model-small-en-us-0.15`) with **NVIDIA Parakeet TDT-CTC 110M EN-36000 INT8** via `sherpa-onnx` behind a modular, feature-flagged `[asr]` layer (`python/asr_engine.py`). VOSK small remains loaded for streaming stop-control grammar during motion (`stop_control`) and as a one-step rollback/fallback backend (`[asr] backend = vosk`).

| Metric (30-phrase real human corpus on RPi 5) | VOSK small (baseline) | Parakeet CTC 110M INT8 | Change | Target |
|---|---:|---:|---|---|
| **Mean WER** | **23.5%** (`0.235`) | **6.5%** (`0.065`) | **-72.3% relative** | `<= 18.8%` (`>= 20%` rel. reduction) -> **PASS** |
| **Router category accuracy** | **19/30 (63.3%)** *(21/30 Phase 1)* | **27/30 (90.0%)** | **+26.7 pp** | `>= 85%` -> **PASS** |
| **ASR latency p50** | **795.59 ms** | **125.92 ms** | **6.3x faster (-670 ms)** | No regression -> **PASS** |
| **ASR latency p95** | **994.56 ms** | **133.69 ms** | **7.4x faster (-861 ms)** | No regression -> **PASS** |
| **ASR latency max** | **1008.30 ms** | **135.78 ms** | **7.4x faster** | Flat non-autoregressive tail |
| **Silence / noise hallucination** | n/a | **0/4 (`""` on 2 s/5 s zeros & low/med noise)** | Clean | Zero false speech |

## 2. Candidate Benchmark on RPi 5 (30-Phrase Real Human Corpus)

All 6 candidates were benchmarked in isolated subprocesses (`num_threads=3`) on Raspberry Pi 5 (4 GB, Debian 13 Trixie, kernel `6.18.65+rpt-rpi-2712`, `llama-server` active in RAM) against the fixed 30 human recordings in `/var/lib/ai-chatbot/voice-corpus/*.wav`:

| Candidate | Disk Size | Load (ms) | Peak RSS (`VmHWM`) | Latency p50 / p95 / max (ms) | Human WER | Router Accuracy |
|---|---:|---:|---:|---:|---:|---:|
| `vosk-model-small-en-us-0.15` (baseline) | 40 MB | 576 | 198.3 MiB | 812.8 / 991.4 / 996.6 | 24.5% *(23.5% via voice-bench)* | 19/30 (63.3%) |
| `moonshine-v2-tiny-en` (int8) | 43 MB | 656 | 191.4 MiB | 92.5 / 112.2 / 116.6 | 11.7% | 26/30 (86.7%) |
| `moonshine-v2-base-en` (int8) | 135 MB | 1116 | 418.5 MiB | 147.9 / 174.2 / 179.8 | 10.3% | 26/30 (86.7%) |
| `parakeet-tdt-transducer-110m-en` (int8) | 131 MB | 1681 | 326.5 MiB | 152.2 / 175.9 / 181.2 | **6.5%** | **27/30 (90.0%)** |
| **`parakeet-tdt-ctc-110m-en` (int8, chosen)** | **126 MB** | **1606** | **317.0 MiB** | **133.8 / 140.2 / 140.6** | **6.5%** | **27/30 (90.0%)** |
| `sense-voice-small` (int8) | 227 MB | 1978 | 428.4 MiB | 174.7 / 184.3 / 188.9 | 12.8% | 23/30 (76.7%) |

Why **`parakeet-tdt-ctc-110m-en` (int8)** won:
- Tied for lowest human WER (**6.5%**, 26/30 utterances word-for-word 0.00 WER) and highest router accuracy (**27/30 = 90.0%**) without overfitting router rules.
- The only 3 router misses (`halt -> Hold.`, `power off -> Bower off.`, `what is the distance -> What is a distance?`) occurred identically across all neural candidates due to room-mic acoustics.
- Single-file non-autoregressive CTC (`model.int8.onnx` 125.6 MiB + `tokens.txt` 9.7 KiB): flat latency (`max 135.8 ms` on 3.2 s clips; `404.2 ms` on 10 s speech = `0.04` RTF), zero decoder jitter, and zero hallucination on 2 s/5 s silence and low/medium noise.
- `num_threads=3` was verified as the optimal thread count (`133.7 ms` median, `458.5 MiB` combined `VmHWM` with VOSK vs `threads=4` at `147.4 ms` / `508.2 MiB`).
- Coexists cleanly in the same Python process with system `onnxruntime 1.32.0` (`YOLO11n` loaded alongside `sherpa_onnx 2.0.4` with zero symbol conflicts).

## 3. Implementation Details

- **`python/asr_engine.py`**: Thread-safe `ASREngine` supporting `parakeet` and `vosk`, `parse_asr_config()`, strict mono 16-bit PCM WAV checks, `cancel_event` checks before/after decoding, and automatic graceful fallback to VOSK if `sherpa_onnx` or model files are missing.
- **`python/ai-chatbot.py`**: Loads `self.asr_engine` inside `load_vosk_model()`, routes `transcribe_audio()` through `self.asr_engine` with direct VOSK fallback, logs `asr_backend` in startup/telemetry events, and exposes `"asr_backend"` in `STATUS` socket JSON. Code fallback defaults to `backend = vosk`; production template `config/ai-chatbot.ini` sets `backend = parakeet`.
- **`python/system_tools.py`**: Stripped trailing punctuation (`.,!?;:"'`) in `_extract_object_from_command()` so punctuated neural transcripts (e.g., `"Find my phone."`, `"Look for the red ball."`) extract clean target strings for COCO lookup and VLM prompts. Verified 0 router regressions across all `voice-bench-corpus.json` fixtures with capitalized/punctuated variants.
- **Packaging & scripts**:
  - `scripts/05-vosk-setup.sh` and `scripts/08-install-services.sh` install `sherpa-onnx>=1.12.0` non-fatally and install `python/asr_engine.py` + idempotently migrate `[asr]` while preserving explicit user rollback (`backend = vosk`).
  - `scripts/09-download-models.sh` downloads and SHA-256 verifies `/usr/share/asr-models/parakeet-tdt-ctc-110m-en-int8/{model.int8.onnx,tokens.txt}` (`9177a9146cf32ee0cc8152276ef95116f312018d316be37ccf57f7efea81fc1a` and `450e56bd2f036fe5b6aa821865838cc5aa9d8b0106134ce9a9ba0664abe6cd10`).
  - `scripts-helpers/voice-bench` supports `[asr]` config and `--asr-backend auto|parakeet|vosk`.
  - `scripts-helpers/verify-robot.sh` checks `[asr]` assets and `sherpa_onnx` availability.

## 4. Live Pi 5 Verification Evidence (2026-12-30)

- **Official `voice-bench` reports persisted on Pi (`/var/lib/ai-chatbot/voice-benchmark/`):**
  - Parakeet: `phase2c-parakeet-human-20261230T134334Z.json` -> `30/30` recorded clips, **WER `0.065` (6.5%)**, **Router `27/30` (90.0%)**, latency **p50 `125.92 ms` / p95 `133.69 ms` / max `135.78 ms`**.
  - VOSK comparison: `phase2c-vosk-human-20261230T134359Z.json` -> `30/30` recorded clips, **WER `0.235` (23.5%)**, **Router `19/30` (63.3%)**, latency **p50 `795.59 ms` / p95 `994.56 ms` / max `1008.30 ms`**.
- **Runtime coexistence (all 10 robot services active):**
  - `ai-chatbot`: `597.5 MiB` RSS (`HWM 597.5 MiB`, includes Parakeet CTC 110M + VOSK small + OpenWakeWord + Silero VAD; loaded Parakeet in `1568 ms`).
  - `llama-server`: `1480.2 MiB` RSS; `shatrox-camera`: `68.9 MiB` RSS; `shatrox-api`: `53.3 MiB` RSS.
  - `MemAvailable`: **`1913-1937 MiB`** (`Swap`: `0 MiB` used); temp `43.3 C` idle / `50.5 C` post-benchmark; `throttled=0x0`.
- **One-step rollback verified live:**
  - Set `[asr] backend = vosk`, ran `scripts/08-install-services.sh` (preserved `backend = vosk`), restarted `ai-chatbot` -> `STATUS` returned `"asr_backend": "vosk"`.
  - Restored `[asr] backend = parakeet`, restarted `ai-chatbot` -> `STATUS` returned `"asr_backend": "parakeet"`.
- **`scripts-helpers/verify-robot.sh`**: **`PASS=23 WARN=0 FAIL=0`** (including live `llama-server` text `0.47 s`, tool `6.01 s`, vision `6.57 s`, camera hub `warm=True`, and Parakeet ASR assets check).
- **60-minute mixed soak with Parakeet active**: `not verified` yet (quick post-install coexistence and benchmark gates passed with `MemAvailable ~1.92 GiB`, `Swap 0 MiB`, `throttled=0x0`; full 60-minute soak can be re-run alongside Phase `2A/2B` after the conference speaker arrives).

## 5. Rollback

Set in `/etc/ai-chatbot/config.ini` and restart `ai-chatbot`:

```ini
[asr]
backend = vosk
```

`scripts/08-install-services.sh` preserves an explicit `backend = vosk` rollback across future deployments.
