"""Unit tests for python/filler_audio.py (cache, selection, timing, cancellation)."""

import threading
import time
from unittest.mock import MagicMock

import filler_audio


def test_parse_phrases_and_cache_key_determinism():
    assert filler_audio.parse_filler_phrases("A | B | C") == ["A", "B", "C"]
    assert filler_audio.parse_filler_phrases("A\nB") == ["A", "B"]
    assert filler_audio.parse_filler_phrases("") == filler_audio.DEFAULT_FILLER_PHRASES

    k1 = filler_audio.filler_cache_key("/fake/voice.onnx", "Hmm...")
    k2 = filler_audio.filler_cache_key("/fake/voice.onnx", "Hmm...")
    k3 = filler_audio.filler_cache_key("/fake/other.onnx", "Hmm...")
    assert k1 == k2
    assert k1 != k3


def test_precache_synthesizes_once_and_reuses_existing_wavs(tmp_path, monkeypatch):
    piper_bin = tmp_path / "piper"
    piper_bin.write_text("#!/bin/sh\n")
    voice = tmp_path / "voice.onnx"
    voice.write_bytes(b"fake-model")
    cache_dir = tmp_path / "cache"

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        out_idx = cmd.index("--output_file") + 1
        with open(cmd[out_idx], "wb") as f:
            f.write(b"RIFF" + b"\x00" * 100)
        m = MagicMock()
        m.returncode = 0
        return m

    monkeypatch.setattr(filler_audio.subprocess, "run", fake_run)

    player = filler_audio.FillerAudioPlayer(
        enabled=True,
        phrases=["Hmm...", "Hold on..."],
        cache_dir=str(cache_dir),
        voice_model=str(voice),
        piper_bin=str(piper_bin),
    )

    assert player.precache_all() == 2
    assert len(calls) == 2

    # Second run reuses existing WAVs without calling Piper again
    assert player.precache_all() == 2
    assert len(calls) == 2


def test_pick_next_clip_does_not_repeat_back_to_back():
    player = filler_audio.FillerAudioPlayer(phrases=["A", "B"])
    clips = [("A", "/tmp/a.wav"), ("B", "/tmp/b.wav")]

    first = player._pick_next_clip(clips)
    second = player._pick_next_clip(clips)
    assert first != second


def test_wait_session_fast_cancel_plays_zero_clips(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    player = filler_audio.FillerAudioPlayer(
        enabled=True,
        phrases=["Hmm..."],
        initial_delay=0.5,
        repeat_min=0.2,
        repeat_max=0.2,
        max_count=3,
        cache_dir=str(cache_dir),
        audio_device="plughw:0,0",
    )
    wav = player.wav_path_for("Hmm...")
    with open(wav, "wb") as f:
        f.write(b"RIFF" + b"\x00" * 100)

    played = []
    monkeypatch.setattr(filler_audio.subprocess, "Popen", lambda *a, **kw: played.append(a))

    with player.wait_session():
        time.sleep(0.05)

    assert played == []


def test_wait_session_caps_at_max_count_and_terminates_cleanly(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    started = []
    ended = []
    lock = threading.Lock()

    player = filler_audio.FillerAudioPlayer(
        enabled=True,
        phrases=["One", "Two"],
        initial_delay=0.02,
        repeat_min=0.1,
        repeat_max=0.1,
        max_count=2,
        cache_dir=str(cache_dir),
        audio_device="plughw:0,0",
        tts_lock=lock,
        on_play_start=lambda p: started.append(p),
        on_play_end=lambda p: ended.append(p),
    )
    for phrase in player.phrases:
        with open(player.wav_path_for(phrase), "wb") as f:
            f.write(b"RIFF" + b"\x00" * 100)

    terminated = []

    class FakeProc:
        def __init__(self, hold=False):
            self._done = not hold

        def poll(self):
            return 0 if self._done else None

        def terminate(self):
            terminated.append(True)
            self._done = True

        def wait(self, timeout=None):
            self._done = True
            return 0

    monkeypatch.setattr(filler_audio.subprocess, "Popen", lambda *a, **kw: FakeProc(hold=False))

    with player.wait_session():
        time.sleep(0.28)

    assert len(started) == 2
    assert len(ended) == 2

    # Active playback is terminated immediately when session exits (no TTS overlap)
    monkeypatch.setattr(filler_audio.subprocess, "Popen", lambda *a, **kw: FakeProc(hold=True))
    with player.wait_session():
        time.sleep(0.08)

    assert len(terminated) >= 1
    assert not lock.locked()
