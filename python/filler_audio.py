#!/usr/bin/env python3
"""
Pre-cached non-blocking filler audio player for RPi 5 AI Robot.
Synthesizes short waiting phrases to disk with Piper once (never during active
LLM/VLM inference) and plays them asynchronously via aplay while waiting.
"""

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import random
import subprocess
import threading
import time


DEFAULT_FILLER_PHRASES = [
    "Hmm...",
    "Uh, let me think...",
    "Hold on, warming up my neurons.",
    "One second, checking my circuits.",
    "Still thinking, please hold.",
]

DEFAULT_VOICE_MODEL = "/usr/share/piper-voices/default.onnx"
DEFAULT_PIPER_BIN = "/usr/local/bin/piper"
DEFAULT_CACHE_DIR = "/var/cache/ai-chatbot/fillers"


def parse_filler_phrases(raw_value):
    """Parse pipe- or newline-delimited filler phrases into a clean ASCII list."""
    if not raw_value:
        return list(DEFAULT_FILLER_PHRASES)
    if isinstance(raw_value, (list, tuple)):
        items = [str(p).strip() for p in raw_value]
    else:
        normalized = str(raw_value).replace("\n", "|")
        items = [part.strip() for part in normalized.split("|")]
    phrases = [p for p in items if p]
    return phrases or list(DEFAULT_FILLER_PHRASES)


def filler_cache_key(voice_model, phrase):
    """Build deterministic cache key from resolved voice model path and phrase."""
    resolved_voice = os.path.realpath(voice_model) if voice_model else ""
    payload = f"{resolved_voice}\n{phrase}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


class FillerSession:
    """Handle for a single request's background filler wait timer."""

    def __init__(self):
        self.cancel_event = threading.Event()
        self.proc_lock = threading.Lock()
        self.active_proc = None
        self.thread = None

    def terminate_active_proc(self):
        """Stop any currently playing aplay subprocess immediately."""
        with self.proc_lock:
            proc = self.active_proc
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass
        except Exception:
            pass

    def stop(self):
        """Cancel pending timers, stop active playback, and wait for thread exit."""
        self.cancel_event.set()
        self.terminate_active_proc()
        if self.thread and self.thread.is_alive() and self.thread is not threading.current_thread():
            self.thread.join(timeout=2.5)


class FillerAudioPlayer:
    """Manages startup pre-caching and interruptible playback of filler clips."""

    def __init__(
        self,
        enabled=True,
        phrases=None,
        initial_delay=1.5,
        repeat_min=4.0,
        repeat_max=6.0,
        max_count=3,
        cache_dir=DEFAULT_CACHE_DIR,
        voice_model=DEFAULT_VOICE_MODEL,
        piper_bin=DEFAULT_PIPER_BIN,
        audio_device=None,
        tts_lock=None,
        on_play_start=None,
        on_play_end=None,
        logger=None,
    ):
        self.enabled = bool(enabled)
        self.phrases = parse_filler_phrases(phrases)
        self.initial_delay = max(0.0, float(initial_delay))
        self.repeat_min = max(0.1, float(repeat_min))
        self.repeat_max = max(self.repeat_min, float(repeat_max))
        self.max_count = max(0, int(max_count))
        self.cache_dir = str(cache_dir)
        self.voice_model = str(voice_model)
        self.piper_bin = str(piper_bin)
        self._configured_audio_device = audio_device
        self._resolved_audio_device = None
        self.tts_lock = tts_lock
        self.on_play_start = on_play_start
        self.on_play_end = on_play_end
        self._logger = logger

        self._state_lock = threading.Lock()
        self._last_clip_path = None
        self._active_session = None
        self._precache_thread = None

    def _log(self, msg, level="INFO"):
        if self._logger:
            self._logger(msg, level)

    def _get_audio_device(self):
        if self._configured_audio_device and self._configured_audio_device != "auto":
            return self._configured_audio_device
        if self._resolved_audio_device:
            return self._resolved_audio_device
        try:
            res = subprocess.run(
                ["detect-audio.sh"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            dev = res.stdout.strip()
            if res.returncode == 0 and dev:
                self._resolved_audio_device = dev
                return dev
        except Exception:
            pass
        self._resolved_audio_device = "default"
        return "default"

    def wav_path_for(self, phrase):
        """Return persistent cache path for a phrase under the active voice."""
        key = filler_cache_key(self.voice_model, phrase)
        return os.path.join(self.cache_dir, f"{key}.wav")

    def _is_valid_wav(self, path):
        try:
            return os.path.isfile(path) and os.path.getsize(path) > 44
        except OSError:
            return False

    def precache_all(self):
        """Synthesize any missing filler WAVs to disk once (reuses existing files)."""
        if not self.enabled:
            return 0
        if not os.path.isfile(self.piper_bin) or not os.path.isfile(self.voice_model):
            self._log("Filler pre-cache skipped: Piper binary or voice model missing", "WARN")
            return 0

        try:
            Path(self.cache_dir).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._log(f"Failed to create filler cache dir {self.cache_dir}: {exc}", "WARN")
            return 0

        ready = 0
        synthesized = 0
        for phrase in self.phrases:
            target = self.wav_path_for(phrase)
            if self._is_valid_wav(target):
                ready += 1
                continue
            tmp_path = f"{target}.tmp.{os.getpid()}"
            try:
                res = subprocess.run(
                    [self.piper_bin, "--model", self.voice_model, "--output_file", tmp_path],
                    input=(phrase + "\n").encode("utf-8"),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                )
                if res.returncode == 0 and self._is_valid_wav(tmp_path):
                    os.replace(tmp_path, target)
                    ready += 1
                    synthesized += 1
                else:
                    self._log(f"Failed to synthesize filler phrase: {phrase}", "WARN")
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
            except Exception as exc:
                self._log(f"Filler synthesis error for '{phrase}': {exc}", "WARN")
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass

        self._log(
            f"Filler audio cache ready: {ready}/{len(self.phrases)} clips "
            f"(synthesized {synthesized}, dir={self.cache_dir})"
        )
        return ready

    def precache_async(self):
        """Start background pre-caching on startup without blocking boot."""
        if not self.enabled:
            return None
        thread = threading.Thread(
            target=self.precache_all,
            daemon=True,
            name="FillerPrecache",
        )
        self._precache_thread = thread
        thread.start()
        return thread

    def _get_cached_clips(self):
        clips = []
        for phrase in self.phrases:
            path = self.wav_path_for(phrase)
            if self._is_valid_wav(path):
                clips.append((phrase, path))
        return clips

    def _pick_next_clip(self, clips):
        with self._state_lock:
            candidates = clips
            if len(clips) > 1 and self._last_clip_path is not None:
                filtered = [c for c in clips if c[1] != self._last_clip_path]
                if filtered:
                    candidates = filtered
            chosen = random.choice(candidates)
            self._last_clip_path = chosen[1]
            return chosen

    def _play_cached_wav(self, phrase, wav_path, session):
        """Play one pre-cached WAV via aplay without overlapping TTS."""
        lock = self.tts_lock
        acquired = False
        try:
            if lock is not None:
                lock.acquire()
                acquired = True

            if session.cancel_event.is_set():
                return False

            audio_dev = self._get_audio_device()
            if self.on_play_start:
                self.on_play_start(phrase)

            proc = None
            try:
                cmd = ["aplay", "-q"]
                if audio_dev and audio_dev != "default":
                    cmd.extend(["-D", audio_dev])
                cmd.append(wav_path)

                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                with session.proc_lock:
                    session.active_proc = proc

                while proc.poll() is None:
                    if session.cancel_event.wait(0.05):
                        session.terminate_active_proc()
                        break
            except Exception as exc:
                self._log(f"Filler playback failed: {exc}", "WARN")
                return False
            finally:
                with session.proc_lock:
                    session.active_proc = None
                if proc is not None and proc.poll() is None:
                    session.terminate_active_proc()
                if self.on_play_end:
                    self.on_play_end(phrase)
            return True
        finally:
            if acquired and lock is not None:
                lock.release()

    def _run_session(self, session):
        if session.cancel_event.wait(self.initial_delay):
            return

        played = 0
        while played < self.max_count and not session.cancel_event.is_set():
            # Pre-cached audio only: never invoke Piper during active inference
            clips = self._get_cached_clips()
            if not clips:
                return

            phrase, wav_path = self._pick_next_clip(clips)
            if not self._play_cached_wav(phrase, wav_path, session):
                return

            played += 1
            if played < self.max_count and not session.cancel_event.is_set():
                wait_sec = random.uniform(self.repeat_min, self.repeat_max)
                if session.cancel_event.wait(wait_sec):
                    return

    def start_session(self):
        """Start a non-blocking filler wait session and return its handle."""
        self.stop_all()
        session = FillerSession()
        if not self.enabled or self.max_count <= 0:
            return session

        worker = threading.Thread(
            target=self._run_session,
            args=(session,),
            daemon=True,
            name="FillerWaitTimer",
        )
        session.thread = worker
        with self._state_lock:
            self._active_session = session
        worker.start()
        return session

    def stop_all(self):
        """Stop any currently active filler session and release audio device."""
        with self._state_lock:
            session = self._active_session
            self._active_session = None
        if session is not None:
            session.stop()

    @contextmanager
    def wait_session(self):
        """Context manager that starts fillers and guarantees clean cancellation."""
        session = self.start_session()
        try:
            yield session
        finally:
            session.stop()
            with self._state_lock:
                if self._active_session is session:
                    self._active_session = None
