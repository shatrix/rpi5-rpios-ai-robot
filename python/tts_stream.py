#!/usr/bin/env python3
"""
Streaming, cancellable Piper TTS playback for Shatrox AI Robot.

Synthesizes queued sentences in order with a prefetch thread while playing
completed WAVs through aplay. Cancellation kills active process groups and
clears queued audio, and records only sentences that fully finished playing.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections import deque


# Require trailing whitespace in incremental feed() so decimals ("3." + "14")
# are not split mid-stream; flush() emits the final sentence at end-of-text.
_SENTENCE_BOUNDARY = re.compile(r'[.!?]+["\')\]]*(?=\s)')
_ABBREV_RE = re.compile(r'(?:^|\s)(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|etc|e\.g|i\.e)\.$', re.IGNORECASE)
_CLAUSE_BOUNDARY = re.compile(r'[,;:](?=\s)')


class SentenceChunker:
    """Turn incremental LLM token text into speakable sentence/clause chunks."""

    def __init__(self, min_clause_chars=24, max_chunk_chars=160):
        self.min_clause_chars = max(8, int(min_clause_chars))
        self.max_chunk_chars = max(self.min_clause_chars, int(max_chunk_chars))
        self._buffer = ""

    def feed(self, text):
        if not text:
            return []
        self._buffer += str(text)
        chunks = []
        while self._buffer:
            sentence = None
            search_pos = 0
            while search_pos < len(self._buffer):
                cand = _SENTENCE_BOUNDARY.search(self._buffer, search_pos)
                if not cand:
                    break
                if _ABBREV_RE.search(self._buffer[:cand.end()]):
                    search_pos = cand.end()
                    continue
                sentence = cand
                break
            if sentence:
                end = sentence.end()
                chunk = self._buffer[:end].strip()
                self._buffer = self._buffer[end:].lstrip()
                if chunk:
                    chunks.append(chunk)
                continue
            if len(self._buffer) >= self.min_clause_chars:
                clause = _CLAUSE_BOUNDARY.search(self._buffer)
                if clause and clause.end() >= self.min_clause_chars:
                    end = clause.end()
                    chunk = self._buffer[:end].strip()
                    self._buffer = self._buffer[end:].lstrip()
                    if chunk:
                        chunks.append(chunk)
                    continue
            if len(self._buffer) >= self.max_chunk_chars:
                cut = self._buffer.rfind(" ", 0, self.max_chunk_chars)
                if cut < self.min_clause_chars:
                    cut = self.max_chunk_chars
                chunk = self._buffer[:cut].strip()
                self._buffer = self._buffer[cut:].lstrip()
                if chunk:
                    chunks.append(chunk)
                continue
            break
        return chunks

    def flush(self):
        chunk = self._buffer.strip()
        self._buffer = ""
        return [chunk] if chunk else []


def split_sentences(text, min_clause_chars=24, max_chunk_chars=160):
    """Split complete text into speakable chunks (deterministic helper)."""
    chunker = SentenceChunker(min_clause_chars=min_clause_chars, max_chunk_chars=max_chunk_chars)
    return chunker.feed(text) + chunker.flush()


def _terminate_process_group(proc):
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=0.35)
        return
    except Exception:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=0.5)
    except Exception:
        pass


class TTSStreamer:
    """Play queued sentences with prefetch synthesis and immediate cancellation."""

    def __init__(
        self,
        piper_bin="/usr/local/bin/piper",
        voice_model="/usr/share/piper-voices/default.onnx",
        audio_device=None,
        output_dir=None,
        aplay_bin="aplay",
        cancel_event=None,
        piper_timeout=30.0,
        aplay_timeout=120.0,
        logger=None,
        on_first_audio=None,
        on_sentence_played=None,
        on_error=None,
    ):
        self.piper_bin = str(piper_bin)
        self.voice_model = str(voice_model)
        self.audio_device = audio_device
        self.aplay_bin = str(aplay_bin)
        self.cancel_event = cancel_event
        self.piper_timeout = max(1.0, float(piper_timeout))
        self.aplay_timeout = max(5.0, float(aplay_timeout))
        self._logger = logger
        self._on_first_audio = on_first_audio
        self._on_sentence_played = on_sentence_played
        self._on_error = on_error
        self._started_at = time.monotonic()

        base_dir = output_dir or tempfile.gettempdir()
        os.makedirs(base_dir, exist_ok=True)
        self._work_dir = tempfile.mkdtemp(prefix="tts-", dir=base_dir)

        self._cond = threading.Condition()
        self._pending = deque()
        self._ready = deque()
        self._input_done = False
        self._synth_done = False
        self._cancel_requested = threading.Event()
        self._finished = threading.Event()
        self._played = []
        self._errors = []
        self._active_synth = None
        self._active_play = None
        self._proc_lock = threading.Lock()
        self._first_audio_ms = None

        self._synth_thread = threading.Thread(
            target=self._synth_loop, daemon=True, name="TTSStreamSynth"
        )
        self._play_thread = threading.Thread(
            target=self._play_loop, daemon=True, name="TTSStreamPlay"
        )
        self._synth_thread.start()
        self._play_thread.start()

    def _log(self, msg, level="INFO"):
        if self._logger:
            try:
                self._logger(msg, level)
            except Exception:
                pass

    def _is_cancelled(self):
        return self._cancel_requested.is_set() or (
            self.cancel_event is not None and self.cancel_event.is_set()
        )

    def _first_audio_latency_ms(self):
        if self._first_audio_ms is not None:
            return self._first_audio_ms
        return round((time.monotonic() - self._started_at) * 1000.0, 2)

    def enqueue(self, text):
        text = (text or "").strip()
        if not text:
            return False
        with self._cond:
            if self._is_cancelled() or self._input_done:
                return False
            self._pending.append(text)
            self._cond.notify_all()
        return True

    def finish(self):
        with self._cond:
            self._input_done = True
            self._cond.notify_all()

    def cancel(self):
        self._cancel_requested.set()
        with self._proc_lock:
            synth = self._active_synth
            play = self._active_play
        _terminate_process_group(synth)
        _terminate_process_group(play)
        with self._cond:
            self._pending.clear()
            self._cond.notify_all()

    def _cleanup_ready_files(self):
        with self._cond:
            items = list(self._ready)
            self._ready.clear()
        for _, _, path in items:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass

    def _synth_loop(self):
        seq = 0
        try:
            while True:
                with self._cond:
                    while (
                        not self._pending
                        and not self._input_done
                        and not self._is_cancelled()
                    ):
                        self._cond.wait(0.1)
                    if self._is_cancelled():
                        break
                    if not self._pending and self._input_done:
                        break
                    text = self._pending.popleft()
                wav_path = os.path.join(self._work_dir, f"{seq:04d}.wav")
                seq += 1
                ok = self._synthesize(text, wav_path)
                if self._is_cancelled():
                    try:
                        if os.path.exists(wav_path):
                            os.remove(wav_path)
                    except OSError:
                        pass
                    break
                if ok:
                    with self._cond:
                        self._ready.append((seq, text, wav_path))
                        self._cond.notify_all()
        finally:
            with self._cond:
                self._synth_done = True
                self._cond.notify_all()

    def _synthesize(self, text, wav_path):
        cmd = [
            self.piper_bin,
            "--model",
            self.voice_model,
            "--output_file",
            wav_path,
        ]
        proc = None
        try:
            with self._proc_lock:
                if self._is_cancelled():
                    return False
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    start_new_session=True,
                )
                self._active_synth = proc
            try:
                proc.communicate(input=(text + "\n").encode("utf-8"), timeout=self.piper_timeout)
            except subprocess.TimeoutExpired:
                _terminate_process_group(proc)
                self._record_error("piper_timeout")
                return False
            if self._is_cancelled():
                return False
            if proc.returncode != 0:
                self._record_error(f"piper_exit_{proc.returncode}")
                return False
            try:
                if not os.path.isfile(wav_path) or os.path.getsize(wav_path) <= 44:
                    self._record_error("piper_empty_audio")
                    return False
            except OSError:
                self._record_error("piper_missing_audio")
                return False
            return True
        except Exception as exc:
            self._record_error(f"piper_{type(exc).__name__}")
            return False
        finally:
            with self._proc_lock:
                if self._active_synth is proc:
                    self._active_synth = None
            if proc is not None and proc.poll() is None:
                _terminate_process_group(proc)

    def _record_error(self, code):
        with self._cond:
            self._errors.append(str(code))
        self._log(f"TTS stream error: {code}", "WARN")
        if self._on_error:
            try:
                self._on_error(code)
            except Exception:
                pass

    def _play_loop(self):
        try:
            while True:
                with self._cond:
                    while (
                        not self._ready
                        and not self._synth_done
                        and not self._is_cancelled()
                    ):
                        self._cond.wait(0.1)
                    if self._is_cancelled():
                        break
                    if not self._ready and self._synth_done:
                        break
                    _, text, wav_path = self._ready.popleft()
                ok = self._play_wav(wav_path)
                try:
                    if os.path.exists(wav_path):
                        os.remove(wav_path)
                except OSError:
                    pass
                if self._is_cancelled():
                    break
                if ok:
                    with self._cond:
                        self._played.append(text)
                        self._cond.notify_all()
                    if self._on_sentence_played:
                        try:
                            self._on_sentence_played(text)
                        except Exception:
                            pass
        finally:
            self._cleanup_ready_files()
            self._finished.set()
            # Ensure work_dir is always cleaned up once both synth and play are done,
            # even if caller wait(timeout) returned early on cancel/timeout.
            if self._synth_done:
                shutil.rmtree(self._work_dir, ignore_errors=True)

    def _play_wav(self, wav_path):
        cmd = [self.aplay_bin, "-q"]
        if self.audio_device and self.audio_device != "default":
            cmd.extend(["-D", str(self.audio_device)])
        cmd.append(wav_path)
        proc = None
        play_t0 = time.monotonic()
        try:
            with self._proc_lock:
                if self._is_cancelled():
                    return False
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                self._active_play = proc
            if self._first_audio_ms is None:
                self._first_audio_ms = round((play_t0 - self._started_at) * 1000.0, 2)
                if self._on_first_audio:
                    try:
                        self._on_first_audio(self._first_audio_ms)
                    except Exception:
                        pass
            while proc.poll() is None:
                if self._is_cancelled():
                    _terminate_process_group(proc)
                    return False
                if (time.monotonic() - play_t0) > self.aplay_timeout:
                    _terminate_process_group(proc)
                    self._record_error("aplay_timeout")
                    return False
                self._cancel_requested.wait(0.02)
            if self._is_cancelled():
                return False
            if proc.returncode != 0:
                self._record_error(f"aplay_exit_{proc.returncode}")
                return False
            return True
        except Exception as exc:
            self._record_error(f"aplay_{type(exc).__name__}")
            return False
        finally:
            with self._proc_lock:
                if self._active_play is proc:
                    self._active_play = None
            if proc is not None and proc.poll() is None:
                _terminate_process_group(proc)

    def wait(self, timeout=None):
        completed = self._finished.wait(timeout)
        if completed:
            self._synth_thread.join(timeout=1.0)
            self._play_thread.join(timeout=1.0)
            self._cleanup_ready_files()
            shutil.rmtree(self._work_dir, ignore_errors=True)
        elif self._is_cancelled():
            # Force-kill any straggling processes and clean up once threads exit
            self.cancel()
            self._synth_thread.join(timeout=0.5)
            self._play_thread.join(timeout=0.5)
            if not self._synth_thread.is_alive() and not self._play_thread.is_alive():
                self._cleanup_ready_files()
                shutil.rmtree(self._work_dir, ignore_errors=True)
        return completed

    @property
    def was_cancelled(self):
        return self._is_cancelled()

    @property
    def errors(self):
        with self._cond:
            return list(self._errors)

    def spoken_text(self):
        with self._cond:
            return " ".join(self._played).strip()

    def spoken_sentences(self):
        with self._cond:
            return list(self._played)

    @property
    def first_audio_latency_ms(self):
        return self._first_audio_latency_ms()
