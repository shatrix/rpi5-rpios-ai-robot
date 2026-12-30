#!/usr/bin/env python3
"""
Modular offline ASR engine for Shatrox AI Robot (Phase 2C).

Supports two offline speech recognition backends on Raspberry Pi 5:
- ``parakeet``: NVIDIA Parakeet TDT-CTC 110M EN-36000 INT8 via ``sherpa-onnx``
  (non-autoregressive Conformer CTC; ~134 ms p50 on 3.2 s audio, 6.5% human WER,
  zero silence hallucination).
- ``vosk``: Pinned ``vosk-model-small-en-us-0.15`` fallback (also kept loaded in
  ``ai-chatbot.py`` for streaming stop-control grammar during motion).

When ``parakeet`` is configured but ``sherpa_onnx`` or the model files are
unavailable, the engine logs a warning and falls back gracefully to ``vosk`` so
the voice pipeline remains operational.
"""

from __future__ import annotations

import array
import json
import os
import threading
import time
import wave

try:
    import numpy as np
except Exception:  # pragma: no cover - optional fallback path
    np = None

try:
    import sherpa_onnx
except Exception:
    sherpa_onnx = None

try:
    from vosk import KaldiRecognizer, Model as VoskModel
except Exception:
    KaldiRecognizer = None
    VoskModel = None


DEFAULT_ASR_BACKEND = "vosk"
DEFAULT_PARAKEET_MODEL_DIR = "/usr/share/asr-models/parakeet-tdt-ctc-110m-en-int8"
DEFAULT_PARAKEET_THREADS = 3
SUPPORTED_ASR_BACKENDS = ("parakeet", "vosk")

PARAKEET_MODEL_FILENAME = "model.int8.onnx"
PARAKEET_TOKENS_FILENAME = "tokens.txt"
PARAKEET_MODEL_SHA256 = "9177a9146cf32ee0cc8152276ef95116f312018d316be37ccf57f7efea81fc1a"
PARAKEET_TOKENS_SHA256 = "450e56bd2f036fe5b6aa821865838cc5aa9d8b0106134ce9a9ba0664abe6cd10"


def parse_asr_config(config) -> dict:
    """Extract normalized ``[asr]`` settings from a ConfigParser or dict."""
    section = {}
    if config is not None:
        if hasattr(config, "has_section") and config.has_section("asr"):
            section = dict(config["asr"])
        elif isinstance(config, dict) and isinstance(config.get("asr"), dict):
            section = dict(config["asr"])

    raw_backend = str(section.get("backend", DEFAULT_ASR_BACKEND) or DEFAULT_ASR_BACKEND).strip().lower()
    if raw_backend not in SUPPORTED_ASR_BACKENDS:
        raw_backend = DEFAULT_ASR_BACKEND

    model_dir = str(section.get("model_dir", DEFAULT_PARAKEET_MODEL_DIR) or DEFAULT_PARAKEET_MODEL_DIR).strip()

    try:
        num_threads = int(str(section.get("num_threads", DEFAULT_PARAKEET_THREADS)).strip())
    except (TypeError, ValueError):
        num_threads = DEFAULT_PARAKEET_THREADS
    num_threads = max(1, min(4, num_threads))

    return {
        "backend": raw_backend,
        "model_dir": model_dir,
        "num_threads": num_threads,
    }


def parakeet_model_files(model_dir: str) -> tuple[str, str]:
    """Return ``(model_path, tokens_path)`` inside a Parakeet CTC model directory."""
    return (
        os.path.join(model_dir, PARAKEET_MODEL_FILENAME),
        os.path.join(model_dir, PARAKEET_TOKENS_FILENAME),
    )


def _pcm16_to_float32(raw_bytes: bytes):
    """Convert little-endian 16-bit signed PCM bytes to normalized float32 samples."""
    if np is not None and hasattr(np, "ndarray"):
        try:
            return np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            pass
    samples = array.array("h")
    samples.frombytes(raw_bytes)
    return [s / 32768.0 for s in samples]


def _default_log(message: str, level: str = "INFO") -> None:
    print(f"[ASR:{level}] {message}", flush=True)


class ASREngine:
    """Thread-safe offline speech recognizer supporting Parakeet CTC and VOSK."""

    def __init__(
        self,
        backend: str = DEFAULT_ASR_BACKEND,
        model_dir: str = DEFAULT_PARAKEET_MODEL_DIR,
        num_threads: int = DEFAULT_PARAKEET_THREADS,
        vosk_model=None,
        vosk_model_path: str | None = None,
        logger=None,
    ):
        self._log = logger or _default_log
        self._lock = threading.Lock()
        self.configured_backend = (
            backend.strip().lower()
            if isinstance(backend, str) and backend.strip().lower() in SUPPORTED_ASR_BACKENDS
            else DEFAULT_ASR_BACKEND
        )
        self.model_dir = model_dir or DEFAULT_PARAKEET_MODEL_DIR
        self.num_threads = max(1, min(4, int(num_threads)))
        self.vosk_model = vosk_model
        self.vosk_model_path = vosk_model_path
        self.parakeet_recognizer = None
        self.active_backend = "vosk"
        self.fallback_reason: str | None = None
        self.load_ms: float = 0.0

        self._initialize()

    def _initialize(self) -> None:
        t0 = time.monotonic()
        if self.configured_backend == "parakeet":
            if self._try_load_parakeet():
                self.active_backend = "parakeet"
                self.load_ms = round((time.monotonic() - t0) * 1000.0, 2)
                self._log(
                    f"Loaded Parakeet CTC ASR ({self.model_dir}, threads={self.num_threads}) in {self.load_ms:.0f} ms"
                )
                return
            self._log(
                f"Parakeet ASR unavailable ({self.fallback_reason}); falling back to VOSK",
                "WARN",
            )

        if self.vosk_model is None and self.vosk_model_path:
            if VoskModel is None:
                raise RuntimeError("vosk package is not installed")
            if not os.path.isdir(self.vosk_model_path):
                raise FileNotFoundError(f"VOSK model directory not found: {self.vosk_model_path}")
            self.vosk_model = VoskModel(self.vosk_model_path)

        self.active_backend = "vosk"
        self.load_ms = round((time.monotonic() - t0) * 1000.0, 2)

    def _try_load_parakeet(self) -> bool:
        if sherpa_onnx is None:
            self.fallback_reason = "sherpa_onnx_not_installed"
            return False
        model_path, tokens_path = parakeet_model_files(self.model_dir)
        if not os.path.isfile(model_path):
            self.fallback_reason = f"missing_model:{model_path}"
            return False
        if not os.path.isfile(tokens_path):
            self.fallback_reason = f"missing_tokens:{tokens_path}"
            return False
        try:
            self.parakeet_recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=model_path,
                tokens=tokens_path,
                num_threads=self.num_threads,
            )
            return True
        except Exception as exc:
            self.parakeet_recognizer = None
            self.fallback_reason = f"load_error:{type(exc).__name__}:{exc}"
            return False

    def model_info(self) -> dict:
        """Return safe non-secret metadata for status, telemetry, and benchmarks."""
        info = {
            "configured_backend": self.configured_backend,
            "active_backend": self.active_backend,
            "fallback_reason": self.fallback_reason,
            "load_ms": self.load_ms,
        }
        if self.active_backend == "parakeet":
            info["model_dir"] = self.model_dir
            info["num_threads"] = self.num_threads
        else:
            info["vosk_model_path"] = self.vosk_model_path
        return info

    def transcribe_wav(self, wav_path: str, cancel_event=None) -> str | None:
        """
        Transcribe a mono 16-bit PCM WAV file.

        Returns:
            ``str`` (possibly empty ``""`` for silence) when transcription finishes,
            or ``None`` if cancelled via ``cancel_event``.
        Raises:
            ``ValueError`` if the WAV file is not mono 16-bit PCM.
        """
        if cancel_event is not None and cancel_event.is_set():
            return None

        with wave.open(wav_path, "rb") as wf:
            if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                raise ValueError("Audio format must be mono 16-bit PCM WAV")
            sample_rate = wf.getframerate()

            if self.active_backend == "parakeet" and self.parakeet_recognizer is not None:
                raw_bytes = wf.readframes(wf.getnframes())
                if not raw_bytes:
                    return ""
                if cancel_event is not None and cancel_event.is_set():
                    return None
                samples = _pcm16_to_float32(raw_bytes)
                with self._lock:
                    if cancel_event is not None and cancel_event.is_set():
                        return None
                    stream = self.parakeet_recognizer.create_stream()
                    stream.accept_waveform(sample_rate, samples)
                    self.parakeet_recognizer.decode_stream(stream)
                    text = (stream.result.text or "").strip()
                if cancel_event is not None and cancel_event.is_set():
                    return None
                return text

            if KaldiRecognizer is None or self.vosk_model is None:
                raise RuntimeError("VOSK recognizer is unavailable")
            with self._lock:
                rec = KaldiRecognizer(self.vosk_model, sample_rate)
                rec.SetWords(True)
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        return None
                    data = wf.readframes(4000)
                    if not data:
                        break
                    rec.AcceptWaveform(data)
                if cancel_event is not None and cancel_event.is_set():
                    return None
                result = json.loads(rec.FinalResult())
            return (result.get("text") or "").strip()


def create_asr_engine(config=None, vosk_model=None, vosk_model_path: str | None = None, logger=None) -> ASREngine:
    """Create an ``ASREngine`` from INI/dict config."""
    cfg = parse_asr_config(config)
    return ASREngine(
        backend=cfg["backend"],
        model_dir=cfg["model_dir"],
        num_threads=cfg["num_threads"],
        vosk_model=vosk_model,
        vosk_model_path=vosk_model_path,
        logger=logger,
    )
