"""Unit tests for Phase 2C modular ASR engine (Parakeet CTC 110M + VOSK fallback)."""

from __future__ import annotations

import configparser
import json
import subprocess
import sys
import threading
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_DIR = REPO_ROOT / "python"
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

import asr_engine  # noqa: E402
import system_tools  # noqa: E402


def _write_mono_wav(path: Path, sample_rate: int = 16000, frames: int = 1600, channels: int = 1, width: int = 2):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(width)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frames * channels)


def test_parse_asr_config_defaults_and_clamping():
    cfg = asr_engine.parse_asr_config(None)
    assert cfg["backend"] == "vosk"
    assert cfg["model_dir"] == asr_engine.DEFAULT_PARAKEET_MODEL_DIR
    assert cfg["num_threads"] == 3

    parser = configparser.ConfigParser()
    parser["asr"] = {
        "backend": "PARAKEET",
        "model_dir": "/custom/parakeet",
        "num_threads": "99",
    }
    parsed = asr_engine.parse_asr_config(parser)
    assert parsed["backend"] == "parakeet"
    assert parsed["model_dir"] == "/custom/parakeet"
    assert parsed["num_threads"] == 4

    parser["asr"]["backend"] = "unknown_backend"
    parser["asr"]["num_threads"] = "invalid"
    fallback = asr_engine.parse_asr_config(parser)
    assert fallback["backend"] == "vosk"
    assert fallback["num_threads"] == 3


def test_parakeet_falls_back_cleanly_when_sherpa_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(asr_engine, "sherpa_onnx", None)
    logs = []
    fake_vosk_model = object()
    engine = asr_engine.ASREngine(
        backend="parakeet",
        model_dir=str(tmp_path),
        vosk_model=fake_vosk_model,
        logger=lambda msg, lvl="INFO": logs.append((lvl, msg)),
    )
    assert engine.configured_backend == "parakeet"
    assert engine.active_backend == "vosk"
    assert engine.fallback_reason == "sherpa_onnx_not_installed"
    assert any(lvl == "WARN" for lvl, _ in logs)


def test_parakeet_falls_back_cleanly_when_model_files_missing(monkeypatch, tmp_path):
    fake_sherpa = SimpleNamespace(OfflineRecognizer=SimpleNamespace(from_nemo_ctc=lambda **kw: object()))
    monkeypatch.setattr(asr_engine, "sherpa_onnx", fake_sherpa)
    engine = asr_engine.ASREngine(
        backend="parakeet",
        model_dir=str(tmp_path),
        vosk_model=object(),
        logger=lambda *_args, **_kwargs: None,
    )
    assert engine.active_backend == "vosk"
    assert engine.fallback_reason.startswith("missing_model:")


def test_parakeet_transcribe_wav_and_cancellation(monkeypatch, tmp_path):
    model_dir = tmp_path / "parakeet"
    model_dir.mkdir()
    (model_dir / "model.int8.onnx").write_bytes(b"fake-onnx")
    (model_dir / "tokens.txt").write_text("<blk> 0\n", encoding="utf-8")

    calls = []

    class FakeStream:
        def __init__(self):
            self.result = SimpleNamespace(text="")
            self.sr = None
            self.n_samples = 0

        def accept_waveform(self, sr, samples):
            self.sr = sr
            self.n_samples = len(samples)

    class FakeRecognizer:
        def create_stream(self):
            return FakeStream()

        def decode_stream(self, stream):
            calls.append((stream.sr, stream.n_samples))
            stream.result = SimpleNamespace(text="  What time is it?  ")

    fake_sherpa = SimpleNamespace(
        OfflineRecognizer=SimpleNamespace(from_nemo_ctc=lambda **kw: FakeRecognizer())
    )
    monkeypatch.setattr(asr_engine, "sherpa_onnx", fake_sherpa)

    engine = asr_engine.ASREngine(
        backend="parakeet",
        model_dir=str(model_dir),
        num_threads=3,
        vosk_model=object(),
        logger=lambda *_args, **_kwargs: None,
    )
    assert engine.active_backend == "parakeet"
    assert engine.fallback_reason is None
    assert engine.model_info()["active_backend"] == "parakeet"

    wav = tmp_path / "clip.wav"
    _write_mono_wav(wav, sample_rate=16000, frames=800)
    assert engine.transcribe_wav(str(wav)) == "What time is it?"
    assert calls == [(16000, 800)]

    # Pre-cancelled event must bail without calling decoder
    cancel_ev = threading.Event()
    cancel_ev.set()
    assert engine.transcribe_wav(str(wav), cancel_event=cancel_ev) is None
    assert len(calls) == 1

    # Stereo WAV rejected
    stereo = tmp_path / "stereo.wav"
    _write_mono_wav(stereo, channels=2)
    with pytest.raises(ValueError, match="mono 16-bit PCM WAV"):
        engine.transcribe_wav(str(stereo))


def test_vosk_backend_transcribe_wav_and_cancellation(monkeypatch, tmp_path):
    class FakeKaldi:
        def __init__(self, model, sr):
            self.sr = sr
            self.chunks = 0

        def SetWords(self, flag):
            pass

        def AcceptWaveform(self, data):
            self.chunks += 1

        def FinalResult(self):
            return json.dumps({"text": "go forward"})

    monkeypatch.setattr(asr_engine, "KaldiRecognizer", FakeKaldi)
    engine = asr_engine.ASREngine(
        backend="vosk",
        vosk_model=object(),
        logger=lambda *_args, **_kwargs: None,
    )
    assert engine.active_backend == "vosk"

    wav = tmp_path / "clip.wav"
    _write_mono_wav(wav, frames=4000)
    assert engine.transcribe_wav(str(wav)) == "go forward"

    cancel_ev = threading.Event()
    cancel_ev.set()
    assert engine.transcribe_wav(str(wav), cancel_event=cancel_ev) is None


def test_extract_object_from_command_strips_asr_punctuation():
    assert system_tools._extract_object_from_command("Find my phone.") == "phone"
    assert system_tools._extract_object_from_command("Look for the red ball.") == "red ball"
    assert system_tools._extract_object_from_command("Where is my cup?") == "cup"
    assert system_tools._extract_object_from_command("Locate the water bottle!") == "water bottle"
    assert system_tools._extract_object_from_command("Search for my keys please.") == "keys"


def test_config_template_and_step08_asr_migration_preserves_vosk_rollback(tmp_path):
    template_cfg = configparser.ConfigParser()
    template_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    assert template_cfg.get("asr", "backend") == "parakeet"
    assert template_cfg.get("asr", "model_dir") == "/usr/share/asr-models/parakeet-tdt-ctc-110m-en-int8"
    assert template_cfg.get("asr", "num_threads") == "3"

    # Extract and execute step 08 Python migration snippet against:
    # (1) a legacy config lacking [asr] -> receives parakeet defaults
    # (2) a rolled-back config with [asr] backend = vosk -> preserves vosk
    script_text = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    start = script_text.index("import configparser, sys\ndefault_path, target_path")
    end = script_text.index("\nPYEOF\n", start)
    migration_code = script_text[start:end]

    legacy_ini = tmp_path / "legacy.ini"
    legacy_ini.write_text("[vosk]\nmodel_path = /usr/share/vosk-models/default\n", encoding="utf-8")
    subprocess.run(
        [sys.executable, "-c", migration_code, str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(legacy_ini)],
        check=True,
    )
    migrated = configparser.ConfigParser()
    migrated.read(legacy_ini)
    assert migrated.get("asr", "backend") == "parakeet"

    rollback_ini = tmp_path / "rollback.ini"
    rollback_ini.write_text("[asr]\nbackend = vosk\n", encoding="utf-8")
    subprocess.run(
        [sys.executable, "-c", migration_code, str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(rollback_ini)],
        check=True,
    )
    preserved = configparser.ConfigParser()
    preserved.read(rollback_ini)
    assert preserved.get("asr", "backend") == "vosk"
    assert preserved.get("asr", "num_threads") == "3"
