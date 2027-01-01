#!/usr/bin/env python3
"""
AI Chatbot Orchestration Service
Handles voice chat and camera vision with state machine
Modified for VOSK ASR (offline speech recognition)
"""

import os
import re
import sys
import time
import base64
import unicodedata
import socket
import threading
import subprocess
import configparser
import json
import signal
import wave
from pathlib import Path
from datetime import datetime
from enum import Enum
from collections import deque
from types import SimpleNamespace

# HTTP client for llama-server (OpenAI-compatible API)
try:
    import requests
except ImportError:
    requests = None

# VOSK imports
try:
    from vosk import Model, KaldiRecognizer
except ImportError:
    print("ERROR: VOSK not installed. Run: pip3 install vosk")
    sys.exit(1)

# Modular ASR engine (Phase 2C: Parakeet CTC 110M + VOSK fallback)
try:
    import asr_engine
except ImportError:
    asr_engine = None

# Ollama import (optional when using llama-server backend)
try:
    import ollama
    OLLAMA_AVAILABLE = True
except ImportError:
    ollama = None
    OLLAMA_AVAILABLE = False

# Wake word detection and audio processing imports
try:
    from openwakeword.model import Model as WakeWordModel
    import pyaudio
    import numpy as np
    from scipy.signal import decimate
    WAKE_WORD_AVAILABLE = True
except ImportError:
    print("WARNING: OpenWakeWord not installed. Wake word detection disabled.")
    print("Install with: pip3 install openwakeword pyaudio numpy scipy")
    WAKE_WORD_AVAILABLE = False

# Voice Activity Detection - Silero VAD (better than webrtcvad)
try:
    from pysilero_vad import SileroVoiceActivityDetector
    SILERO_VAD_AVAILABLE = True
except ImportError:
    print("WARNING: pysilero-vad not installed. Using timer-based recording.")
    print("Install with: pip3 install pysilero-vad")
    SILERO_VAD_AVAILABLE = False

# Audio enhancement (noise suppression and auto gain)
try:
    from webrtc_noise_gain import AudioProcessor
    WEBRTC_AUDIO_AVAILABLE = True
except ImportError:
    print("WARNING: webrtc-noise-gain not installed. Skipping audio enhancement.")
    WEBRTC_AUDIO_AVAILABLE = False

# Ring buffer size for pre-speech audio (2 seconds at 80 ms chunks, 16 kHz or 48 kHz)
RING_BUFFER_SECONDS = 2
RING_BUFFER_FRAMES = int(16000 * RING_BUFFER_SECONDS / 1280)  # 25 frames (80 ms each)

# System tools for function calling
try:
    from system_tools import (
        TOOL_DEFINITIONS,
        execute_tool,
        detect_command_category,
        get_tools_for_category,
        get_current_time,
        get_current_date,
        get_distance,
        set_volume,
        parse_volume_percentage,
        run_system_diagnostics,
        diagnostic_miss_hint,
    )
except ImportError:
    print("ERROR: system_tools.py not found. Function calling will not work.")
    TOOL_DEFINITIONS = []
    execute_tool = None
    detect_command_category = None
    get_tools_for_category = None
    get_current_time = None
    get_current_date = None
    get_distance = None
    set_volume = None
    parse_volume_percentage = None
    run_system_diagnostics = None
    diagnostic_miss_hint = None

# Phase 3: Brave web search (feature-flagged)
try:
    import web_search
except ImportError:
    web_search = None

# Repeat-after-me echo command (feature-flagged, deterministic, no LLM)
try:
    import repeat_command
except ImportError:
    repeat_command = None

# Pre-cached filler audio player for long LLM/VLM waits
try:
    from filler_audio import FillerAudioPlayer, DEFAULT_FILLER_PHRASES
except ImportError:
    FillerAudioPlayer = None
    DEFAULT_FILLER_PHRASES = []

# Always-listening stop controls (voice keywords + optional double clap)
try:
    from stop_control import ClapDetector, contains_stop_phrase, parse_stop_phrases
except ImportError:
    ClapDetector = None
    contains_stop_phrase = None
    parse_stop_phrases = None


import robot_ipc

# Cross-process camera arbitration for still captures and MJPEG teleop stream
try:
    from camera_lease import camera_capture_slot
except ImportError:
    camera_capture_slot = None

# Persistent Picamera2 camera hub client (Phase A2; optional with rpicam-still fallback)
try:
    import camera_hub
except ImportError:
    camera_hub = None

# Rolling spatial/episodic world-state memory (Phase A3; feature-flagged)
try:
    import world_state
except ImportError:
    world_state = None


def _camera_capture_context(timeout=8.0, wait_for_stream=6.0):
    """Return a camera capture lease context (no-op if module unavailable)."""
    if camera_capture_slot is None:
        from contextlib import nullcontext
        return nullcontext(True)
    return camera_capture_slot(timeout=timeout, wait_for_stream=wait_for_stream)


# Structured, privacy-aware voice telemetry (no behavior change when disabled)
try:
    from voice_metrics import VoiceMetrics, DEFAULT_EVENTS_FILE
except ImportError:
    VoiceMetrics = None
    DEFAULT_EVENTS_FILE = "/var/log/robot-voice-metrics.jsonl"

# Streaming, cancellable Piper TTS (Phase 1)
try:
    from tts_stream import TTSStreamer, SentenceChunker, split_sentences
except ImportError:
    TTSStreamer = None
    SentenceChunker = None
    split_sentences = None

# Configuration
CONFIG_FILE = "/etc/ai-chatbot/config.ini"
SOCKET_PATH = robot_ipc.CHATBOT_SOCKET
LOG_FILE = "/var/log/robot-ai.log"
RECORDINGS_DIR = robot_ipc.RECORDINGS_DIR
CAMERA_DIR = robot_ipc.CAMERA_DIR
VOSK_MODEL_PATH = "/usr/share/vosk-models/default"
QA_DISPLAY_FILE = robot_ipc.QA_DISPLAY_FILE  # Legacy Q&A display fallback
DISPLAY_STATE_FILE = robot_ipc.STATE_FILE    # Atomic structured state for QML face
DISPLAY_LOG = robot_ipc.DISPLAY_LOG
LATEST_PHOTO_LINK = robot_ipc.LATEST_PHOTO_LINK
PHOTO_TRIGGER_FILE = robot_ipc.PHOTO_TRIGGER_FILE
MOTION_STATE_FILE = robot_ipc.MOTION_FILE

class State(Enum):
    WAKE_LISTENING = "wake_listening"  # NEW: Listening for wake word
    WAKE_DETECTED = "wake_detected"   # NEW: Wake word just detected
    IDLE = "idle"
    LISTENING = "listening"            # Recording command after wake word or button
    FOLLOW_UP = "follow_up"            # Listening without wake word after a reply
    TRANSCRIBING = "transcribing"
    ANSWERING = "answering"
    SPEAKING = "speaking"
    CAMERA = "camera"


class TurnCancelled(Exception):
    """Raised internally when the active turn is interrupted by K1/stop/new turn."""


class AIChatBot:
    def __init__(self):
        self.state = State.IDLE
        self.config = self.load_config()
        self.socket_server = None
        self.recording_process = None
        self.current_audio_file = None
        self.conversation_history = []
        self.last_interaction_time = time.time()
        self.vosk_model = None
        self.asr_engine = None
        
        # Wake word detection attributes
        self.wake_word_enabled = self.config['wake_word'].getboolean('enabled', fallback=False)
        self.wake_word_thread = None
        self.wake_word_running = False
        self._wake_pause_lock = threading.Lock()
        self._wake_pause_count = 0
        self._wake_debug_counter = 0   # For debug logging
        
        # Audio buffer for PyAudio recording (unified for wake word + K1)
        self.audio_buffer = []
        self.recording_start_time = None
        self.recording_duration = 5.0  # Default fallback (if VAD disabled)
        self.is_recording = False
        
        # Thread-safe recording & ring-buffer state management
        self.recording_lock = threading.RLock()  # Reentrant guard for short atomic flag updates
        self._ring_lock = threading.Lock()       # Guards ring_buffer across wake loop & K1 thread
        self.recording_source = None  # 'wake_word' or 'k1_button' - tracks who started recording
        
        # Ring buffer for pre-speech audio (captures audio BEFORE wake word)
        self.ring_buffer = deque(maxlen=RING_BUFFER_FRAMES)
        # Resolved capture stream parameters (auto-negotiated in _open_wake_audio_stream:
        # 16000 Hz / 1280 frames / factor 1 on native 16 kHz speakerphones like Poly Calisto 3200,
        # or 48000 Hz / 3840 frames / factor 3 on legacy 48 kHz USB audio adapters).
        self._capture_rate = 16000
        self._capture_decimation = 1
        self._capture_frames_per_buffer = 1280
        
        # Silero VAD for end-of-speech detection (replaces webrtcvad)
        self.silero_vad = None
        self._vad_remainder = b""
        self.vad_trigger_count = 0
        self.vad_trigger_level = int(self.config['wake_word'].get('vad_trigger_level', 2))
        self.last_speech_time = None
        self.speech_started = False
        
        # Wake-to-command timeout (seconds to wait for speech after wake word)
        self.wake_command_timeout = float(self.config['wake_word'].get('wake_command_timeout', 5.0))
        self.wake_detected_time = None
        
        # Refractory period (prevent duplicate wake word triggers)
        self.refractory_seconds = float(self.config['wake_word'].get('refractory_seconds', 2.0))
        self.last_wake_word_time = 0
        
        # Audio enhancement processor (noise suppression and auto gain)
        self.audio_processor = None
        if WEBRTC_AUDIO_AVAILABLE:
            try:
                auto_gain = int(self.config['wake_word'].get('audio_auto_gain', 0))
                noise_suppression = int(self.config['wake_word'].get('audio_noise_suppression', 0))
                if auto_gain > 0 or noise_suppression > 0:
                    # AudioProcessor takes positional args: (auto_gain, noise_suppression)
                    self.audio_processor = AudioProcessor(auto_gain, noise_suppression)
                    self.log(f"Audio enhancement initialized (auto_gain={auto_gain}, noise_suppression={noise_suppression})")
            except Exception as e:
                self.log(f"Failed to init audio enhancement: {e}", "WARN")
        
        # Current Q&A and structured state for QML display
        self.current_question = None
        self._display_lock = threading.Lock()
        self._display_state = "idle"
        self._display_text = ""
        self._display_question = ""
        self._display_answer = ""
        self._display_event = ""
        self._display_event_ts = 0.0
        
        self.shutdown_event = threading.Event()
        
        # Cooldown after TTS to prevent false wake word triggers
        self.tts_cooldown_until = 0  # timestamp when cooldown ends
        self.tts_lock = threading.Lock()
        
        # Background thread for interruptible vision navigation (search / come-here)
        self.vision_nav_thread = None
        self.vision_nav_lock = threading.Lock()
        self._processing_lock = threading.Lock()
        self._processing_thread = None
        self.explore_active = False
        self._pending_shutdown_until = 0.0
        self._shutdown_confirm_timeout = 15.0
        self._announce_lock = threading.Lock()
        self._announce_queue = deque()
        self._announce_running = False
        self._announce_thread = None

        # Phase A3b on-demand visual clearance subprocess manager (explore_mode only)
        self._explore_worker_lock = threading.Lock()
        self._explore_worker_proc = None
        self._explore_worker_thread = None
        self._explore_worker_backoff_until = 0.0
        self._explore_worker_backoff_s = 5.0
        self._explore_worker_model_warned = False

        # Always-listening stop controls for moving/exploring robot
        stop_cfg = self.config['stop_control'] if self.config.has_section('stop_control') else {}
        self.voice_stop_enabled = self.config['stop_control'].getboolean('voice_stop_enabled', fallback=True)
        raw_stop_phrases = stop_cfg.get('stop_phrases', '')
        self.stop_phrases = parse_stop_phrases(raw_stop_phrases) if parse_stop_phrases else []
        self.stop_listener_cooldown = float(stop_cfg.get('stop_listener_cooldown', 1.5))
        self.clap_stop_enabled = self.config['stop_control'].getboolean('clap_stop_enabled', fallback=True)
        self.clap_detector = None
        if ClapDetector is not None:
            try:
                self.clap_detector = ClapDetector(
                    enabled=self.clap_stop_enabled,
                    min_rms=float(stop_cfg.get('clap_min_rms', 800)),
                    noise_factor=float(stop_cfg.get('clap_noise_factor', 6.0)),
                    rise_factor=float(stop_cfg.get('clap_rise_factor', 2.0)),
                    high_ratio_min=float(stop_cfg.get('clap_high_ratio_min', 0.45)),
                    min_gap_ms=int(stop_cfg.get('clap_min_gap_ms', 120)),
                    max_gap_ms=int(stop_cfg.get('clap_max_gap_ms', 700)),
                    cooldown_ms=int(stop_cfg.get('clap_cooldown_ms', 1500)),
                )
            except Exception as e:
                self.log(f"Failed to initialize clap detector: {e}", "WARN")
                self.clap_detector = None
        self._stop_voice_recognizer = None
        self._stop_listener_active = False
        self._stop_listener_cooldown_until = 0.0
        
        # Pre-cached filler audio player (non-blocking audio while waiting on LLM/VLM)
        self.filler_player = self._init_filler_player()
        
        # Create directories
        Path(RECORDINGS_DIR).mkdir(parents=True, exist_ok=True)
        Path(CAMERA_DIR).mkdir(parents=True, exist_ok=True)
        
        # DEFENSIVE FIX: Clear any stale listening state from previous crashes/restarts
        # This prevents the mic indicator from being stuck on display after service restart
        try:
            with open(QA_DISPLAY_FILE, 'w') as f:
                f.write("")  # Clear the file to prevent stale "LISTENING..." state
            self._write_display_state(
                state="wake_listening" if self.wake_word_enabled else "idle",
                text="",
                question="",
                answer="",
            )
            self.log("Cleared stale display state on startup", "INFO")
        except Exception as e:
            self.log(f"Failed to clear display state on startup: {e}", "WARN")
        
        # Load VOSK model
        self.load_vosk_model()
        
        # Initialize LLM backend ('llamacpp' default or 'ollama') and runtime options
        self.llm_backend = self.config['llm'].get('backend', 'llamacpp').strip().lower()
        self.llamacpp_url = self.config['llamacpp'].get('server_url', 'http://127.0.0.1:8080').rstrip('/')
        self.llamacpp_model = self.config['llamacpp'].get('model_name', 'qwen3.5')
        self.llamacpp_timeout = int(self.config['llamacpp'].get('timeout', 60))
        self._http_session = requests.Session() if requests is not None else None
        self.use_network_ollama = self.config['ollama']['ollama_host'] != 'local'
        self.ollama_client = self.init_ollama_client() if (self.llm_backend == 'ollama' or self.use_network_ollama) else None
        self.llm_think = self.config['llm'].getboolean('think', fallback=False)
        self.llm_num_ctx = int(self.config['llm'].get('num_ctx', 2048))
        raw_keep_alive = self.config['llm'].get('keep_alive', '-1').strip()
        try:
            self.llm_keep_alive = int(raw_keep_alive)
        except ValueError:
            self.llm_keep_alive = raw_keep_alive

        # Turn/latency telemetry state (Phase 0: additive, feature-flagged)
        self._turn_lock = threading.Lock()
        self._turn_seq = 0
        self.current_turn_id = None
        self._turn_active = False
        self._turn_start_mono = None
        self._listen_start_mono = None
        self._turn_cancel_event = threading.Event()
        self._active_llm_resp = None
        self._active_llm_lock = threading.Lock()
        self._cleanup_lock = threading.Lock()
        self._cleaned_up = False
        self._last_recording_source = None
        self._last_speech_mono = None
        self.metrics = None
        self._init_metrics()

        # Phase 1 conversation/streaming/cancellation settings (feature-flagged)
        conversation = self.config['conversation'] if self.config.has_section('conversation') else {}
        streaming = self.config['streaming'] if self.config.has_section('streaming') else {}
        self.follow_up_enabled = self.config['conversation'].getboolean('follow_up_enabled', fallback=False)
        self.follow_up_timeout = float(conversation.get('follow_up_timeout', 5.0))
        self.post_tts_listen_delay = float(conversation.get('post_tts_listen_delay', 0.4))
        self.pre_roll_seconds = float(conversation.get('pre_roll_seconds', 0.3))
        self.wake_chime_mode = str(conversation.get('wake_chime_mode', 'blocking')).strip().lower()
        raw_exit = conversation.get('exit_phrases', "that's all | thank you | stop listening")
        self.exit_phrases = [p.strip().lower() for p in raw_exit.split('|') if p.strip()]
        self.streaming_llm_enabled = self.config['streaming'].getboolean('llm_stream', fallback=False)
        self.tts_streaming_enabled = self.config['streaming'].getboolean('tts_streaming', fallback=False)
        self.streaming_clause_split = self.config['streaming'].getboolean('clause_split_enabled', fallback=True)
        self.streaming_max_chars = int(streaming.get('sentence_max_chars', 160))
        self.piper_bin = streaming.get('piper_bin', '/usr/local/bin/piper')
        self.piper_voice_model = streaming.get('voice_model', '/usr/share/piper-voices/default.onnx')
        self._follow_up_timer = None
        self._follow_up_token = None
        self._follow_up_timer_lock = threading.Lock()
        self._tts_streamer = None
        self._tts_streamer_lock = threading.Lock()
        self._speaker_device_cache = None
        self._wake_chime_proc = None

        # Pulse read-only system diagnostics (feature-flagged; production template on)
        diagnostics = self.config['diagnostics'] if self.config.has_section('diagnostics') else {}
        self.diagnostics_enabled = self.config['diagnostics'].getboolean('enabled', fallback=False)
        self.diagnostics_config = dict(diagnostics.items()) if diagnostics else {}

        # Phase 3 Brave web search (feature-flagged; production template on)
        web_search_cfg = self.config['web_search'] if self.config.has_section('web_search') else {}
        self.web_search_enabled = self.config['web_search'].getboolean('enabled', fallback=False)
        self.web_search_config = dict(web_search_cfg.items()) if web_search_cfg else {}
        self.web_search_client = None
        self._last_web_sources = []
        if web_search is not None and self.web_search_enabled:
            try:
                self.web_search_client = web_search.BraveSearchClient(self.web_search_config)
            except Exception as e:
                self.log(f"Web search init failed: {type(e).__name__}", "WARN")

        # Deterministic repeat-after-me command (feature-flagged; template on)
        repeat_cfg = self.config['repeat_command'] if self.config.has_section('repeat_command') else {}
        self.repeat_command_enabled = self.config['repeat_command'].getboolean('enabled', fallback=False)
        self.repeat_command_config = dict(repeat_cfg.items()) if repeat_cfg else {}

    def _init_metrics(self):
        """Initialize optional JSONL telemetry from [telemetry] config."""
        if VoiceMetrics is None:
            return
        section = self.config['telemetry'] if self.config.has_section('telemetry') else {}
        enabled = False
        try:
            enabled = self.config['telemetry'].getboolean('enabled', fallback=False)
        except Exception:
            enabled = False
        options = {
            'enabled': enabled,
            'events_file': section.get('events_file', DEFAULT_EVENTS_FILE),
            'include_text': section.get('include_text', 'false').lower() in ('1', 'true', 'yes', 'on'),
            'log_resources': section.get('log_resources', 'true').lower() in ('1', 'true', 'yes', 'on'),
            'service': 'ai-chatbot',
            'version': os.environ.get('SHATROX_BUILD_VERSION'),
            'logger': self.log,
        }
        self.metrics = VoiceMetrics(**options)
        if not enabled:
            return
        model_path = None
        if self.llm_backend == 'llamacpp':
            model_path = '/usr/share/llama-models/model.gguf'
        else:
            model_path = self.config['llm'].get('text_model', '')
        self.metrics.log_startup_context(
            config_path=CONFIG_FILE,
            script_path=os.path.realpath(__file__),
            model_path=model_path,
            cache_path='/var/cache/ai-chatbot/telemetry-context.json',
            extra={
                'llm_backend': self.llm_backend,
                'llm_model': self.llamacpp_model if self.llm_backend == 'llamacpp' else model_path,
                'telemetry_include_text': self.metrics.include_text,
            },
            async_model_hash=True,
        )

    def _metric_event(self, event, with_resources=False, turn_id=None, **fields):
        """Emit a telemetry event for a turn; never affects robot behavior."""
        try:
            metrics = getattr(self, 'metrics', None)
            if metrics is None:
                return False
            tid = turn_id if turn_id is not None else getattr(self, 'current_turn_id', None)
            return metrics.event(
                event,
                turn_id=tid,
                with_resources=with_resources,
                **fields,
            )
        except Exception:
            return False

    def _cancel_follow_up_timer(self):
        with self._follow_up_timer_lock:
            timer = getattr(self, '_follow_up_timer', None)
            self._follow_up_timer = None
        if timer is not None:
            try:
                timer.cancel()
            except Exception:
                pass

    @property
    def wake_word_paused(self):
        with self._wake_pause_lock:
            return self._wake_pause_count > 0

    @wake_word_paused.setter
    def wake_word_paused(self, value):
        with self._wake_pause_lock:
            self._wake_pause_count = 1 if value else 0

    def _pause_wake_word(self):
        with self._wake_pause_lock:
            self._wake_pause_count += 1

    def _resume_wake_word(self):
        with self._wake_pause_lock:
            self._wake_pause_count = max(0, self._wake_pause_count - 1)

    @staticmethod
    def _decimate_to_int16(audio_48k, factor=3):
        """Filtered 48kHz -> 16kHz decimation with safe int16 clipping (no wraparound)."""
        decimated = decimate(audio_48k, factor)
        if hasattr(np, "clip") and hasattr(np, "rint"):
            return np.clip(np.rint(decimated), -32768, 32767).astype(np.int16)
        return decimated.astype(np.int16) if hasattr(decimated, "astype") else decimated

    def _begin_turn(self, source="utterance", **context):
        """Start a new telemetry turn and create a fresh cancellation event."""
        self._cancel_follow_up_timer()
        with self._turn_lock:
            was_active = self._turn_active
            old_turn_id = self.current_turn_id
        if was_active:
            self._end_turn("superseded", turn_id=old_turn_id)
        metrics = getattr(self, 'metrics', None)
        turn_id = metrics.new_turn_id(source) if metrics is not None else None
        with self._turn_lock:
            if not turn_id:
                self._turn_seq += 1
                turn_id = f"{source}-{self._turn_seq}"
            self.current_turn_id = turn_id
            self._turn_active = True
            self._turn_start_mono = time.monotonic()
            self._turn_cancel_event = threading.Event()
        fields = {'source': source}
        fields.update(context)
        self._metric_event("turn_started", turn_id=turn_id, **fields)
        return turn_id

    def _ensure_turn(self, source="utterance", **context):
        """Return active turn_id, creating one for socket/direct-triggered flows."""
        with self._turn_lock:
            active = self._turn_active and self.current_turn_id is not None
            turn_id = self.current_turn_id
        if not active:
            turn_id = self._begin_turn(source, **context)
        return turn_id

    def _turn_is_current(self, turn_id):
        if turn_id is None:
            return False
        with self._turn_lock:
            return (
                self._turn_active
                and self.current_turn_id == turn_id
                and not self._turn_cancel_event.is_set()
            )

    def _get_turn_cancel_event(self, turn_id=None):
        with self._turn_lock:
            if turn_id is not None and self.current_turn_id != turn_id:
                ev = threading.Event()
                ev.set()
                return ev
            return self._turn_cancel_event

    def _end_turn(self, outcome="completed", turn_id=None, **fields):
        """Close the active turn once and emit its duration."""
        with self._turn_lock:
            if not self._turn_active:
                return None
            if turn_id is not None and self.current_turn_id != turn_id:
                return None
            tid = self.current_turn_id
            start_mono = self._turn_start_mono
            self._turn_active = False
            self._turn_start_mono = None
        duration_ms = None
        if start_mono is not None:
            duration_ms = round((time.monotonic() - start_mono) * 1000.0, 2)
        self._metric_event(
            "turn_ended",
            turn_id=tid,
            outcome=outcome,
            turn_duration_ms=duration_ms,
            with_resources=True,
            **fields,
        )
        return tid

    def _cancel_current_turn(self, reason="interrupted"):
        """Cancel active LLM/TTS/filler work and mark the turn cancelled."""
        with self._turn_lock:
            turn_id = self.current_turn_id
            cancel_event = self._turn_cancel_event
            was_active = self._turn_active
        if cancel_event is not None:
            cancel_event.set()
        with self._active_llm_lock:
            active_resp = self._active_llm_resp
            self._active_llm_resp = None
        if active_resp is not None:
            try:
                active_resp.close()
            except Exception:
                pass
        self._cancel_follow_up_timer()
        if self.filler_player is not None:
            try:
                self.filler_player.stop_all()
            except Exception:
                pass
        with self._tts_streamer_lock:
            streamer = self._tts_streamer
        cancel_t0 = time.monotonic()
        if streamer is not None:
            try:
                streamer.cancel()
            except Exception:
                pass
        cancel_latency_ms = round((time.monotonic() - cancel_t0) * 1000.0, 2)
        if turn_id:
            self._metric_event("turn_cancelled", turn_id=turn_id, reason=reason)
            self._metric_event(
                "turn_cancel_completed",
                turn_id=turn_id,
                reason=reason,
                latency_ms=cancel_latency_ms,
            )
        if was_active:
            self._end_turn("cancelled", turn_id=turn_id, reason=reason)
        return turn_id

    def load_vosk_model(self):
        """Load VOSK speech recognition model and configured primary ASR engine."""
        self.log("Loading VOSK model...")
        vosk_path = self.config['vosk'].get('model_path', VOSK_MODEL_PATH) if self.config.has_section('vosk') else VOSK_MODEL_PATH
        try:
            if not os.path.exists(vosk_path):
                self.log(f"VOSK model not found at {vosk_path}", "ERROR")
                sys.exit(1)

            self.vosk_model = Model(vosk_path)
            self.log(f"VOSK model loaded from {vosk_path}")
        except Exception as e:
            self.log(f"Failed to load VOSK model: {e}", "ERROR")
            sys.exit(1)

        if asr_engine is not None:
            try:
                self.asr_engine = asr_engine.create_asr_engine(
                    config=self.config,
                    vosk_model=self.vosk_model,
                    vosk_model_path=vosk_path,
                    logger=self.log,
                )
                self.log(
                    f"Primary ASR backend ready: {self.asr_engine.active_backend} "
                    f"(configured={self.asr_engine.configured_backend})"
                )
            except Exception as e:
                self.asr_engine = None
                self.log(f"ASR engine init failed ({e}); using direct VOSK fallback", "WARN")
    
    def init_ollama_client(self):
        """Initialize Ollama client (network or local) when Ollama backend is enabled"""
        if not OLLAMA_AVAILABLE:
            self.log("Ollama Python package not installed; using llama.cpp backend only", "WARN")
            return None
        ollama_host = self.config['ollama']['ollama_host']
        
        if ollama_host != 'local':
            # Network Ollama server
            net_timeout = float(self.config['ollama'].get('network_timeout', 5))
            self.log(f"Using network Ollama server: {ollama_host} (timeout={net_timeout}s)")
            return ollama.Client(host=f"http://{ollama_host}", timeout=net_timeout)
        else:
            # Local Ollama
            local_timeout = float(self.config['llamacpp'].get('timeout', 60))
            self.log(f"Using local Ollama server (timeout={local_timeout}s)")
            return ollama.Client(timeout=local_timeout)
    
    def load_config(self):
        """Load configuration from INI file"""
        config = configparser.ConfigParser()
        
        # Defaults
        config['llamacpp'] = {
            'server_url': 'http://127.0.0.1:8080',
            'model_name': 'qwen3.5',
            'timeout': '60'
        }
        config['ollama'] = {
            'ollama_host': 'local',
            'network_vision_model': 'qwen3.5:0.8b-q8_0',
            'network_text_model': 'qwen3.5:0.8b-q8_0',
            'network_timeout': '5'
        }
        config['llm'] = {
            'backend': 'llamacpp',
            'system_prompt': 'You are Jarvis, Shatrox, a friendly home robot assistant. Reply in at most two short spoken sentences total. Put the answer first. Use plain speech with no markdown, lists, links, emojis, or extra questions. Never add an offer to help or a closing question.',
            'text_model': 'qwen3.5:0.8b-q8_0',
            'vision_model': 'qwen3.5:0.8b-q8_0',
            'keep_alive': '-1',
            'think': 'false',
            'num_ctx': '2048',
            'max_tokens': '60',
            'temperature': '0.7'
        }
        config['vosk'] = {
            'model_path': VOSK_MODEL_PATH,
            'sample_rate': '16000'
        }
        config['asr'] = {
            'backend': 'vosk',
            'model_dir': '/usr/share/asr-models/parakeet-tdt-ctc-110m-en-int8',
            'num_threads': '3'
        }
        config['audio'] = {
            'microphone_device': 'plughw:0,0',
            'speaker_device': 'auto',
            'sample_rate': '16000'
        }
        config['camera'] = {
            'enable': 'true',
            'resolution': '640x480',
            'vision_resolution': '336x252',
            'nav_vision_resolution': '224x168',
            'nav_capture_timeout_ms': '50',
            'nav_jpeg_quality': '75',
            'nav_immediate_capture': 'true'
        }
        config['behavior'] = {
            'chat_history_timeout': '300',
            'max_history_messages': '10'
        }
        config['wake_word'] = {
            'enabled': 'false',  # Will be true after setup
            'model_path': '/usr/share/openwakeword-models/hey_jarvis_v0.1.onnx',
            'threshold': '0.5',
            'feedback_sound': '/usr/share/sounds/wake.wav',
            'wake_command_timeout': '5',
            'refractory_seconds': '2.0',
            'vad_trigger_level': '2',
            'silence_threshold': '1.5',
            'max_recording_time': '10',
            'audio_auto_gain': '0',
            'audio_noise_suppression': '0'
        }
        config['stop_control'] = {
            'voice_stop_enabled': 'true',
            'stop_phrases': 'stop | stop now | stop moving | cancel | cancel search | cancel exploring',
            'stop_listener_cooldown': '1.5',
            'clap_stop_enabled': 'true',
            'clap_min_rms': '800',
            'clap_noise_factor': '6.0',
            'clap_rise_factor': '2.0',
            'clap_high_ratio_min': '0.45',
            'clap_min_gap_ms': '120',
            'clap_max_gap_ms': '700',
            'clap_cooldown_ms': '1500'
        }
        config['fillers'] = {
            'enabled': 'true',
            'initial_delay': '1.5',
            'repeat_min': '4.0',
            'repeat_max': '6.0',
            'max_count': '3',
            'cache_dir': '/var/cache/ai-chatbot/fillers',
            'phrases': ' | '.join(DEFAULT_FILLER_PHRASES) if DEFAULT_FILLER_PHRASES else 'Hmm... | Uh, let me think... | Hold on, warming up my neurons. | Still thinking, please hold.'
        }
        # Phase 0 telemetry defaults off in code so tests/CI never touch /var/log;
        # production template enables it and setup migration adds missing keys.
        config['telemetry'] = {
            'enabled': 'false',
            'events_file': DEFAULT_EVENTS_FILE,
            'include_text': 'false',
            'log_resources': 'true',
        }
        config['conversation'] = {
            'follow_up_enabled': 'false',
            'follow_up_timeout': '5.0',
            'post_tts_listen_delay': '0.4',
            'pre_roll_seconds': '0.3',
            'wake_chime_mode': 'blocking',
            'exit_phrases': "that's all | thank you | stop listening",
        }
        config['streaming'] = {
            'llm_stream': 'false',
            'tts_streaming': 'false',
            'clause_split_enabled': 'true',
            'sentence_max_chars': '160',
            'piper_bin': '/usr/local/bin/piper',
            'voice_model': '/usr/share/piper-voices/default.onnx',
        }
        # Pulse diagnostics defaults off in code so existing tests/configs opt in;
        # production template enables it and setup migration adds missing keys.
        config['diagnostics'] = {
            'enabled': 'false',
            'confidence_threshold': '0.75',
            'temp_warn_c': '70',
            'temp_critical_c': '80',
            'mem_warn_mb': '300',
            'storage_warn_percent': '85',
            'storage_critical_percent': '90',
            'internet_probe_host': '1.1.1.1',
            'internet_probe_port': '443',
            'internet_probe_timeout': '0.8',
            'pmic_min_voltage': '4.75',
            'llama_health_url': 'http://127.0.0.1:8080/health',
        }
        # Phase 3 web search defaults off in code so existing tests/configs opt
        # in; production template enables it and setup migration adds keys.
        config['web_search'] = {
            'enabled': 'false',
            'endpoint': 'https://api.search.brave.com/res/v1/web/search',
            'api_key_file': '/etc/ai-chatbot/secrets.env',
            'default_location': '',
            'default_country': '',
            'temperature_unit': 'celsius',
            'timeout': '5.0',
            'max_results': '3',
            'max_query_chars': '240',
            'max_title_chars': '100',
            'max_snippet_chars': '220',
            'max_response_bytes': '262144',
            'cache_ttl_seconds': '300',
            'cache_max_entries': '32',
            'auto_search': 'true',
            'summary_max_tokens': '60',
        }
        # Repeat-after-me echo defaults off in code for tests/CI; production
        # template enables it and setup migration adds missing keys.
        config['repeat_command'] = {
            'enabled': 'false',
            'max_chars': '400',
        }
        # Phase A3b visual clearance explorer defaults off in code so tests opt in;
        # production template enables it and setup migration adds missing keys.
        config['visual_explore'] = {
            'enabled': 'false',
            'model_path': '/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx',
            'input_width': '168',
            'input_height': '126',
            'num_threads': '3',
            'target_fps': '10',
            'ema_alpha': '0.45',
            'caution_ratio': '0.85',
            'block_ratio': '1.05',
            'block_confirm_frames': '4',
            'steer_gain': '0.90',
            'deadband': '0.12',
            'max_steer_delta': '0.28',
            'hint_ttl_s': '0.6',
        }
        
        # Load from file if exists
        if os.path.exists(CONFIG_FILE):
            config.read(CONFIG_FILE)
            
        return config
    
    def log(self, message, level="INFO"):
        """Write to log file and stdout"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_msg = f"[{timestamp}] [{level}] {message}"
        print(log_msg)
        
        try:
            with open(LOG_FILE, 'a') as f:
                f.write(log_msg + "\n")
        except Exception as e:
            print(f"Failed to write to log: {e}")
    
    def _clean_display_text(self, text):
        """Strip leading non-ASCII symbol prefixes for crisp embedded TFT rendering."""
        return robot_ipc.clean_display_text(text)

    def _write_display_state(self, state=None, text=None, question=None, answer=None, event=None):
        """Atomically persist structured display state for QML face UI via shared robot_ipc."""
        try:
            with self._display_lock:
                if state is not None:
                    self._display_state = str(state)
                if text is not None:
                    self._display_text = self._clean_display_text(text)
                if question is not None:
                    self._display_question = self._clean_display_text(question)
                if answer is not None:
                    self._display_answer = self._clean_display_text(answer)
                if event is not None:
                    self._display_event = str(event)
                written_ts = robot_ipc.update_display_state(
                    state=self._display_state,
                    text=self._display_text,
                    question=self._display_question,
                    answer=self._display_answer,
                    event=event,
                    owner="chatbot",
                    state_file=DISPLAY_STATE_FILE,
                )
                if event is not None and written_ts is not None:
                    self._display_event_ts = written_ts
        except Exception as e:
            self.log(f"Failed to write display state: {e}", "DEBUG")

    def trigger_display_event(self, event_name):
        """Emit a transient UI expression event (e.g. 'confused') that survives immediate idle return."""
        self._write_display_state(event=event_name)

    def update_display(self, status, text=""):
        """Send status update to QML display via atomic state file and legacy log file"""
        self._write_display_state(state=status, text=text)
        try:
            display_msg = {
                "type": "chat_status",
                "state": status,
                "text": text,
                "timestamp": time.time()
            }
            
            # Write to shared log file (bounded to 64KB in tmpfs)
            mode = 'a'
            try:
                if os.path.exists(DISPLAY_LOG) and os.path.getsize(DISPLAY_LOG) >= 65536:
                    mode = 'w'
            except OSError:
                pass
            with open(DISPLAY_LOG, mode) as f:
                f.write(f"CHAT_STATUS:{json.dumps(display_msg)}\n")
                
        except Exception as e:
            self.log(f"Failed to update display: {e}", "ERROR")
    
    def update_qa_display(self, question=None, answer=None, listening=False, clear=False):
        """Update Q&A display file for current interaction only"""
        try:
            if clear or listening:
                # Clear screen or show listening indicator
                if listening:
                    # ASCII art microphone for visual feedback
                    content = """
       🎙️
      ╔═══╗
      ║   ║
      ║ ● ║
      ╚═╦═╝
        ║
      ══╩══

   LISTENING...
"""
                    self._write_display_state(state="listening", text="Listening...", question="", answer="")
                else:
                    content = ""
                    self._write_display_state(question="", answer="")
                with open(QA_DISPLAY_FILE, 'w') as f:
                    f.write(content)
                return
            
            # Build current Q&A display
            lines = []
            if question:
                lines.append(f"❓ {question}")
            if answer:
                lines.append(f"💬 {answer}")
            
            if question is not None and answer is None:
                self._write_display_state(question=question, answer="")
            else:
                self._write_display_state(question=question, answer=answer)
            
            # Write to file (replaces previous content)
            with open(QA_DISPLAY_FILE, 'w') as f:
                f.write('\n\n'.join(lines))
                
        except Exception as e:
            self.log(f"Failed to update Q&A display: {e}", "ERROR")
    
    def _return_to_idle_state(self, turn_id=None):
        """Return to WAKE_LISTENING when wake word is enabled, otherwise IDLE."""
        if turn_id is not None and not self._turn_is_current(turn_id):
            return
        self._cancel_follow_up_timer()
        self._end_turn("idle", turn_id=turn_id)
        if self.wake_word_enabled:
            self.set_state(State.WAKE_LISTENING)
        else:
            self.set_state(State.IDLE)

    def _safe_return_to_idle(self, turn_id=None):
        """Call _return_to_idle_state(turn_id) while tolerating 0-arg test doubles."""
        try:
            self._return_to_idle_state(turn_id=turn_id)
        except TypeError:
            self._return_to_idle_state()

    def _get_speaker_device(self):
        if self._speaker_device_cache:
            return self._speaker_device_cache
        device = self.config['audio'].get('speaker_device', 'auto').strip()
        if not device or device == 'auto':
            try:
                res = subprocess.run(
                    ['detect-audio.sh'], capture_output=True, text=True, timeout=3
                )
                device = (res.stdout or '').strip() if res.returncode == 0 else 'default'
            except Exception:
                device = 'default'
        if not device:
            device = 'default'
        self._speaker_device_cache = device
        return device

    def _create_tts_streamer(self, turn_id, cancel_event):
        if TTSStreamer is None:
            return None
        piper_bin = self.piper_bin
        if not os.path.isfile(piper_bin):
            import shutil
            found = shutil.which('piper')
            if found:
                piper_bin = found
        if not os.path.isfile(piper_bin) or not os.path.isfile(self.piper_voice_model):
            return None
        def _on_first_audio(ms):
            self._metric_event(
                "tts_first_audio",
                turn_id=turn_id,
                latency_ms=ms,
            )

        streamer = TTSStreamer(
            piper_bin=piper_bin,
            voice_model=self.piper_voice_model,
            audio_device=self._get_speaker_device(),
            output_dir=RECORDINGS_DIR,
            cancel_event=cancel_event,
            logger=self.log,
            on_first_audio=_on_first_audio,
        )
        with self._tts_streamer_lock:
            self._tts_streamer = streamer
        return streamer

    def _clear_tts_streamer(self, streamer):
        with self._tts_streamer_lock:
            if self._tts_streamer is streamer:
                self._tts_streamer = None

    def _finish_tts_stream(self, streamer, turn_id, cancel_event, tts_t0,
                           allow_follow_up=True, timeout=120.0):
        """Wait for a TTSStreamer to finish, handling cancel/timeout/follow-up.

        Returns (spoken_text, cancelled, timed_out).
        """
        deadline = time.monotonic() + timeout
        cancelled = False
        timed_out = False
        while True:
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                cancelled = True
                streamer.cancel()
                streamer.wait(2.0)
                break
            if streamer.wait(timeout=0.1):
                break
            if time.monotonic() > deadline:
                timed_out = True
                streamer.cancel()
                streamer.wait(2.0)
                break
        spoken = streamer.spoken_text()
        errors = streamer.errors
        was_cancelled = cancelled or cancel_event.is_set() or streamer.was_cancelled
        self._clear_tts_streamer(streamer)
        self._resume_wake_word()

        if timed_out:
            self.log("TTS stream timeout", "ERROR")
            self._metric_event(
                "tts_failed",
                turn_id=turn_id,
                latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                error_type="timeout",
                errors=errors,
            )
            if self._turn_is_current(turn_id):
                self._end_turn("tts_timeout", turn_id=turn_id)
                self.set_state(State.WAKE_LISTENING if self.wake_word_enabled else State.IDLE)
            return spoken, False, True

        if was_cancelled:
            self._metric_event(
                "tts_cancelled",
                turn_id=turn_id,
                latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                spoken_chars=len(spoken),
                errors=errors,
            )
            return spoken, True, False

        if not self._turn_is_current(turn_id):
            return spoken, True, False

        self._metric_event(
            "tts_completed",
            turn_id=turn_id,
            latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
            first_audio_ms=streamer.first_audio_latency_ms,
            text_chars=len(spoken),
            sentences_played=len(streamer.spoken_sentences()),
            errors=errors,
        )
        self.log("Finished speaking")
        cooldown_seconds = 1.5
        self.tts_cooldown_until = time.time() + cooldown_seconds
        self.log(f"Wake word cooldown for {cooldown_seconds}s")
        self.log("Wake word detection RESUMED")

        if self._turn_is_current(turn_id):
            if self.wake_word_enabled:
                self.set_state(State.WAKE_LISTENING)
            else:
                self.set_state(State.IDLE)
            self._end_turn("spoken", turn_id=turn_id)
            self._schedule_follow_up(allow=allow_follow_up)
        return spoken, False, False

    def _schedule_follow_up(self, allow=True):
        self._cancel_follow_up_timer()
        if not allow or not self.follow_up_enabled or self.shutdown_event.is_set():
            return False
        if self.is_motion_active():
            self._metric_event("follow_up_skipped", reason="motion_active")
            return False
        if self.state not in (State.WAKE_LISTENING, State.IDLE):
            return False
        delay = max(0.0, self.post_tts_listen_delay)
        token = object()
        with self._follow_up_timer_lock:
            self._follow_up_token = token
            timer = threading.Timer(delay, self._enter_follow_up, args=(token,))
            timer.daemon = True
            self._follow_up_timer = timer
        timer.start()
        return True

    def _enter_follow_up(self, token):
        with self._follow_up_timer_lock:
            if self._follow_up_token is not token:
                return
            self._follow_up_timer = None
            self._follow_up_token = None
        if self.shutdown_event.is_set() or not self.follow_up_enabled:
            return
        self._start_follow_up_window()

    def _start_follow_up_window(self):
        if self.is_motion_active() or self.wake_word_paused:
            self._metric_event("follow_up_skipped", reason="busy_or_moving")
            return False
        now_wall = time.time()
        now_mono = time.monotonic()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        with self.recording_lock:
            if self.is_recording or self.state not in (State.WAKE_LISTENING, State.IDLE):
                self._metric_event("follow_up_skipped", reason="not_idle")
                return False
            turn_id = self._begin_turn("follow_up")
            self.recording_source = 'follow_up'
            self._last_recording_source = 'follow_up'
            # Initialize every timing/audio field before exposing is_recording so the
            # wake loop cannot observe stale state from the previous turn.
            self.silero_vad = None
            self._vad_remainder = b""
            self.vad_trigger_count = 0
            self.last_speech_time = now_wall
            self._last_speech_mono = None
            self.speech_started = False
            self.wake_detected_time = now_wall
            self.audio_buffer = []
            self.recording_start_time = now_wall
            self._listen_start_mono = now_mono
            self.recording_duration = float(self.config['wake_word'].get('max_recording_time', 10))
            self.current_audio_file = os.path.join(RECORDINGS_DIR, f"recording_{timestamp}.wav")
            self.is_recording = True
        # Perform state/display/VAD initialization outside recording_lock
        self.set_state(State.FOLLOW_UP)
        self.update_qa_display(listening=True)
        self.update_display("follow_up", "Listening...")
        vad_instance = None
        if SILERO_VAD_AVAILABLE:
            try:
                vad_instance = SileroVoiceActivityDetector()
            except Exception as e:
                self.log(f"Failed to init Silero VAD for follow-up: {e}", "WARN")
        with self._ring_lock:
            self.ring_buffer.clear()
        with self.recording_lock:
            if self.recording_source != 'follow_up' or not self.is_recording:
                return False
            if not self._turn_is_current(turn_id):
                return False
            # Refresh timing after VAD init so the 5 s window starts complete.
            now_wall = time.time()
            self.silero_vad = vad_instance
            self._vad_remainder = b""
            self.vad_trigger_count = 0
            self.last_speech_time = now_wall
            self._last_speech_mono = None
            self.speech_started = False
            self.wake_detected_time = now_wall
            self.recording_start_time = now_wall
            self._listen_start_mono = time.monotonic()
        self._metric_event("follow_up_started", timeout_s=self.follow_up_timeout)
        self.log(f"Follow-up listening window ({self.follow_up_timeout:.1f}s, no wake word)")
        return True

    def _is_exit_phrase(self, text):
        normalized = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
        normalized = re.sub(r"\s+", " ", normalized).strip()
        if not normalized:
            return False
        for phrase in self.exit_phrases:
            p = re.sub(r"[^a-z0-9\s]", " ", phrase.lower())
            p = re.sub(r"\s+", " ", p).strip()
            if p and normalized == p:
                return True
        return False

    def _strip_unspeakable(self, text):
        """Remove non-ASCII symbols/emojis while preserving whitespace for streaming."""
        normalized = unicodedata.normalize("NFC", text or "")
        return "".join(ch for ch in normalized if ord(ch) < 128 or ch in "\n\t")

    def _sanitize_spoken_text(self, text):
        """Normalize spoken text to printable ASCII with clean spacing."""
        s = self._strip_unspeakable(text)
        s = re.sub(r"[ \t]+", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s

    def _naturalize_response(self, text):
        """Make tool/direct status strings sound natural when spoken."""
        s = self._sanitize_spoken_text(text)
        if not s:
            return s
        patterns = [
            (r'^The current time is (.+)$', r"It's \1."),
            (r'^Volume set to (\d+)%$', r'Volume is set to \1 percent.'),
            (r'^Moving forward at \d+% speed for (.+) seconds$', r"Okay, moving forward for \1 seconds."),
            (r'^Moving backward at \d+% speed for (.+) seconds$', r"Okay, moving backward for \1 seconds."),
            (r'^Turning left (.+) degrees$', r"Okay, turning left \1 degrees."),
            (r'^Turning right (.+) degrees$', r"Okay, turning right \1 degrees."),
            (r'^Motors stopped$', r"Stopped."),
        ]
        for pattern, replacement in patterns:
            m = re.match(pattern, s)
            if m:
                s = m.expand(replacement)
                break
        if s and s[-1].isalnum():
            s += '.'
        return s

    def _init_filler_player(self):
        """Initialize pre-cached filler audio player from [fillers] config."""
        if FillerAudioPlayer is None:
            return None
        section = self.config['fillers'] if self.config.has_section('fillers') else {}
        speaker_dev = self.config['audio'].get('speaker_device', 'auto')
        return FillerAudioPlayer(
            enabled=self.config['fillers'].getboolean('enabled', fallback=True),
            phrases=section.get('phrases', ''),
            initial_delay=float(section.get('initial_delay', 1.5)),
            repeat_min=float(section.get('repeat_min', 4.0)),
            repeat_max=float(section.get('repeat_max', 6.0)),
            max_count=int(section.get('max_count', 3)),
            cache_dir=section.get('cache_dir', '/var/cache/ai-chatbot/fillers'),
            audio_device=speaker_dev,
            tts_lock=self.tts_lock,
            on_play_start=self._on_filler_play_start,
            on_play_end=self._on_filler_play_end,
            logger=self.log,
        )

    def _on_filler_play_start(self, phrase):
        """Pause wake word detection while a cached filler clip plays."""
        self._pause_wake_word()
        self.log(f"Playing filler: {phrase}", "DEBUG")
        self._metric_event("filler_started", phrase_chars=len(phrase or ""))
        self.update_display("thinking_filler", phrase)

    def _on_filler_play_end(self, phrase):
        """Apply post-playback cooldown and restore thinking status if still waiting."""
        self.tts_cooldown_until = time.time() + 1.5
        self._resume_wake_word()
        self._metric_event("filler_finished", phrase_chars=len(phrase or ""))
        if self.state == State.ANSWERING:
            self.update_display("answering", "Thinking...")

    def _filler_wait(self):
        """Return a filler wait context manager (or a no-op context if unavailable)."""
        if self.filler_player is not None:
            return self.filler_player.wait_session()
        from contextlib import nullcontext
        return nullcontext()

    def set_state(self, new_state):
        """Change state and update display"""
        old_state = self.state
        self.state = new_state
        self.log(f"State: {old_state.value} -> {new_state.value}")
        
        # RELIABILITY FIX: Clear all recording-related states when leaving LISTENING
        # Uses mutex lock to ensure thread-safe cleanup
        if old_state in (State.LISTENING, State.FOLLOW_UP) and new_state not in (State.LISTENING, State.FOLLOW_UP):
            try:
                with self.recording_lock:
                    self.is_recording = False
                    self.recording_source = None
                self.update_qa_display(clear=True)
                self.log("Auto-cleared recording state on LISTENING/FOLLOW_UP exit", "DEBUG")
            except Exception as e:
                self.log(f"Failed to auto-clear recording state: {e}", "WARN")
        
        # DEFENSIVE: Clear display when entering WAKE_LISTENING or IDLE (reset states)
        if new_state in (State.WAKE_LISTENING, State.IDLE):
            try:
                self.update_qa_display(clear=True)
            except Exception:
                pass  # Silent cleanup
        
        self.update_display(new_state.value)
    
    def start_recording(self):
        """Start audio recording (K1 button triggered)"""
        # Thread-safe recording with K1 priority (keep recording_lock short; no display I/O inside)
        capture_rate = float(getattr(self, "_capture_rate", 16000) or 16000)
        frames_per_buf = float(getattr(self, "_capture_frames_per_buffer", 1280) or 1280)
        pre_roll_chunks = max(0, int(round(self.pre_roll_seconds * capture_rate / frames_per_buf)))
        with self._ring_lock:
            pre_roll_data = list(self.ring_buffer)[-pre_roll_chunks:] if pre_roll_chunks else []

        with self.recording_lock:
            # K1 button takes priority - if wake word started recording, take over
            if self.is_recording:
                if self.recording_source == 'k1_button':
                    self.log("K1 start_recording ignored - K1 already recording", "DEBUG")
                    return
                else:
                    # Wake word was recording, K1 takes over (user explicitly pressed button)
                    self.log("K1 taking over from wake word recording", "INFO")
                    self._metric_event(
                        "recording_source_changed",
                        from_source=self.recording_source,
                        to_source="k1_button",
                    )
            else:
                self._begin_turn("k1_button")

            # Disable VAD for K1 button - recording stops on button RELEASE only
            self.silero_vad = None
            self._vad_remainder = b""
            self.vad_trigger_count = 0
            self.last_speech_time = None
            self._last_speech_mono = None
            self.speech_started = False
            self.wake_detected_time = None

            self.audio_buffer = pre_roll_data
            self.recording_start_time = time.time()
            self._listen_start_mono = time.monotonic()
            self.is_recording = True
            self.recording_source = 'k1_button'  # Track source for priority handling
            self._last_recording_source = 'k1_button'
            self.recording_duration = 10.0  # K1 button: record for 10 seconds max or until button release

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            self.current_audio_file = os.path.join(RECORDINGS_DIR, f"recording_{timestamp}.wav")
            pre_roll_count = len(self.audio_buffer)

        self.set_state(State.LISTENING)
        self.update_qa_display(listening=True)
        self.update_display(State.LISTENING.value, "Listening...")
        self.log("Started recording (K1 button, no VAD - waits for release)")
        self._metric_event(
            "recording_started",
            source="k1_button",
            vad_enabled=False,
            max_recording_s=self.recording_duration,
            pre_roll_chunks=pre_roll_count,
        )

    def stop_recording(self):
        """Stop audio recording and save buffer to WAV file"""
        # Thread-safe recording state check
        with self.recording_lock:
            if not self.is_recording:
                self.log("Stop recording called but not currently recording")
                return

            # Clear recording flags atomically FIRST to prevent race conditions
            self.is_recording = False
            recording_source = self.recording_source  # Save for logging
            self.recording_source = None

            # Reset VAD state to prevent stale values in next session
            self.silero_vad = None
            self._vad_remainder = b""
            self.vad_trigger_count = 0
            self.last_speech_time = None
            self.speech_started = False

            # Copy buffer and active turn id atomically with clearing is_recording so a
            # new K1/wake turn cannot take over this old audio under its own turn id.
            audio_data = list(self.audio_buffer)
            audio_file = self.current_audio_file
            self.audio_buffer = []
            self._last_recording_source = recording_source
            listen_start = getattr(self, '_listen_start_mono', None)
            self._listen_start_mono = None
            with self._turn_lock:
                turn_id = self.current_turn_id if self._turn_active else None

        if turn_id is None:
            turn_id = self._ensure_turn(recording_source or "recording")

        # Processing happens outside the lock to avoid blocking other threads
        self.log(f"Stopped recording (was: {recording_source})")
        listen_duration_ms = round((time.monotonic() - listen_start) * 1000.0, 2) if listen_start else None
        self._metric_event(
            "recording_stopped",
            turn_id=turn_id,
            source=recording_source,
            listen_duration_ms=listen_duration_ms,
            audio_chunks=len(audio_data),
        )

        # DEFENSIVE FIX: Use try/finally to ensure cleanup always happens
        try:
            # Check if we have any audio data
            if not audio_data or len(audio_data) == 0:
                self.log("No audio data recorded", "WARN")
                self._metric_event("recording_discarded", turn_id=turn_id, reason="no_audio")
                self._end_turn("no_audio", turn_id=turn_id)
                self.update_qa_display(clear=True)  # Clear listening indicator
                if self.wake_word_enabled:
                    self.set_state(State.WAKE_LISTENING)
                else:
                    self.set_state(State.IDLE)
                return

            # Save buffered audio to WAV file using captured local path
            try:
                self.save_audio_buffer_to_wav(audio_data=audio_data, audio_file=audio_file)

                # Check file size
                file_size = os.path.getsize(audio_file)
                if file_size < 1000:  # Less than 1KB
                    self.log(f"Recording too small ({file_size} bytes), no usable audio", "WARN")
                    self._metric_event("recording_discarded", turn_id=turn_id, reason="too_small", file_bytes=file_size)
                    self._end_turn("too_short", turn_id=turn_id)
                    os.remove(audio_file)
                    self.update_qa_display(clear=True)  # Clear listening indicator
                    if self.wake_word_enabled:
                        self.set_state(State.WAKE_LISTENING)
                    else:
                        self.set_state(State.IDLE)
                    return

                if not self._turn_is_current(turn_id):
                    if audio_file and os.path.exists(audio_file):
                        os.remove(audio_file)
                    return

                # Hand off transcription + LLM + TTS to a background worker so the
                # PyAudio wake-word capture loop keeps draining audio cleanly.
                self.set_state(State.TRANSCRIBING)
                self._start_post_recording_worker(audio_file, turn_id=turn_id)

            except Exception as e:
                self.log(f"Error saving/transcribing audio: {e}", "ERROR")
                self._metric_event("recording_failed", turn_id=turn_id, error_type=type(e).__name__)
                self._end_turn("audio_error", turn_id=turn_id)
                self.update_qa_display(clear=True)  # Clear listening indicator
                if self.wake_word_enabled:
                    self.set_state(State.WAKE_LISTENING)
                else:
                    self.set_state(State.IDLE)

        finally:
            try:
                if self.state != State.TRANSCRIBING:
                    self.update_qa_display(clear=True)
                    self.log("Ensured listening indicator cleared in finally block", "DEBUG")
            except Exception as e:
                self.log(f"Failed to clear indicator in finally block: {e}", "WARN")
                self.set_state(State.IDLE)

    def _start_post_recording_worker(self, audio_file, turn_id=None):
        """Run transcribe -> route -> LLM -> TTS off the PyAudio capture thread."""
        def _worker():
            with self._processing_lock:
                try:
                    if turn_id is not None and not self._turn_is_current(turn_id):
                        if audio_file and os.path.exists(audio_file):
                            os.remove(audio_file)
                        return
                    try:
                        self.transcribe_audio(audio_file=audio_file, turn_id=turn_id)
                    except TypeError:
                        self.transcribe_audio(audio_file=audio_file)
                except Exception as e:
                    self.log(f"Post-recording worker error: {e}", "ERROR")
                    if turn_id is None or self._turn_is_current(turn_id):
                        self.trigger_display_event("confused")
                        self._safe_return_to_idle(turn_id=turn_id)

        worker = threading.Thread(target=_worker, daemon=True, name="PostRecordingWorker")
        self._processing_thread = worker
        worker.start()

    def save_audio_buffer_to_wav(self, audio_data=None, audio_file=None):
        """Convert captured PyAudio buffer (16 kHz native or 48 kHz) to 16 kHz mono WAV."""
        if audio_data is None:
            audio_data = self.audio_buffer
        if audio_file is None:
            audio_file = self.current_audio_file

        capture_rate = int(getattr(self, "_capture_rate", 48000) or 48000)
        decimation = int(getattr(self, "_capture_decimation", max(1, capture_rate // 16000)) or 1)

        # Concatenate all audio chunks
        audio_bytes = b''.join(audio_data)
        audio_raw = np.frombuffer(audio_bytes, dtype=np.int16)

        # Decimate only when capturing above 16 kHz (e.g. 48 kHz -> 16 kHz legacy dongle)
        if decimation > 1:
            audio_16k = self._decimate_to_int16(audio_raw, decimation)
        else:
            audio_16k = audio_raw

        # Save to WAV file
        with wave.open(audio_file, 'wb') as wf:
            wf.setnchannels(1)  # Mono
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(16000)  # 16kHz
            wf.writeframes(audio_16k.tobytes())

        self.log(f"Saved {len(audio_raw)/capture_rate:.1f}s of audio ({capture_rate}Hz) to {audio_file}")

    def transcribe_audio(self, audio_file=None, turn_id=None):
        """Transcribe audio with VOSK using a captured local file path and turn_id guard."""
        target_audio_file = audio_file or self.current_audio_file
        if turn_id is None:
            turn_id = self._ensure_turn("transcription")
        elif not self._turn_is_current(turn_id):
            if target_audio_file and os.path.exists(target_audio_file):
                os.remove(target_audio_file)
            return
        cancel_event = self._get_turn_cancel_event(turn_id)
        transcribe_t0 = time.monotonic()
        active_asr_backend = "vosk"
        self._metric_event("transcription_started", turn_id=turn_id)
        self.set_state(State.TRANSCRIBING)
        self.update_display("transcribing", "🔄 Transcribing...")

        try:
            if not target_audio_file:
                self.log("No audio file provided for transcription", "ERROR")
                self._metric_event(
                    "transcription_failed",
                    turn_id=turn_id,
                    asr_backend=active_asr_backend,
                    error_type="missing_file",
                )
                self._end_turn("transcription_error", turn_id=turn_id)
                self._safe_return_to_idle(turn_id=turn_id)
                return

            active_asr_backend = (
                self.asr_engine.active_backend
                if self.asr_engine is not None
                else "vosk"
            )

            if self.asr_engine is not None:
                try:
                    transcribed_text = self.asr_engine.transcribe_wav(
                        target_audio_file,
                        cancel_event=cancel_event,
                    )
                except ValueError as fmt_err:
                    self.log(str(fmt_err), "ERROR")
                    self._metric_event(
                        "transcription_failed",
                        turn_id=turn_id,
                        asr_backend=active_asr_backend,
                        error_type="bad_audio_format",
                    )
                    self._end_turn("transcription_error", turn_id=turn_id)
                    self._safe_return_to_idle(turn_id=turn_id)
                    return
                if transcribed_text is None or cancel_event.is_set() or not self._turn_is_current(turn_id):
                    return
            else:
                # Direct VOSK fallback path (also used when load_vosk_model is mocked in unit tests)
                with wave.open(target_audio_file, "rb") as wf:
                    if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                        self.log("Audio format must be mono PCM WAV", "ERROR")
                        self._metric_event(
                            "transcription_failed",
                            turn_id=turn_id,
                            asr_backend=active_asr_backend,
                            error_type="bad_audio_format",
                        )
                        self._end_turn("transcription_error", turn_id=turn_id)
                        self._safe_return_to_idle(turn_id=turn_id)
                        return

                    rec = KaldiRecognizer(self.vosk_model, wf.getframerate())
                    rec.SetWords(True)

                    while True:
                        if cancel_event.is_set() or not self._turn_is_current(turn_id):
                            return
                        data = wf.readframes(4000)
                        if len(data) == 0:
                            break
                        rec.AcceptWaveform(data)

                if cancel_event.is_set() or not self._turn_is_current(turn_id):
                    return

                result = json.loads(rec.FinalResult())
                transcribed_text = result.get("text", "").strip()

            transcribe_ms = round((time.monotonic() - transcribe_t0) * 1000.0, 2)

            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return

            if transcribed_text:
                self.log(f"Transcribed ({active_asr_backend}, {transcribe_ms:.0f}ms): {transcribed_text}")
                self._metric_event(
                    "transcription_completed",
                    turn_id=turn_id,
                    asr_backend=active_asr_backend,
                    latency_ms=transcribe_ms,
                    text=transcribed_text,
                    text_chars=len(transcribed_text),
                    word_count=len(transcribed_text.split()),
                )
                if self._is_exit_phrase(transcribed_text):
                    self.log("Follow-up exit phrase detected")
                    self._metric_event("follow_up_exit", turn_id=turn_id, text=transcribed_text)
                    self._cancel_follow_up_timer()
                    self.update_qa_display(clear=True)
                    if self.wake_word_enabled:
                        self.set_state(State.WAKE_LISTENING)
                    else:
                        self.set_state(State.IDLE)
                    self.speak_answer("Okay.", allow_follow_up=False)
                    return
                self.update_display("transcribing", transcribed_text)
                try:
                    self.answer_question(transcribed_text, turn_id=turn_id)
                except TypeError:
                    self.answer_question(transcribed_text)
            else:
                self.log("No speech detected", "WARN")
                self._metric_event(
                    "transcription_empty",
                    turn_id=turn_id,
                    asr_backend=active_asr_backend,
                    latency_ms=transcribe_ms,
                )
                self._end_turn("no_speech", turn_id=turn_id)
                self.trigger_display_event("confused")
                self.update_qa_display(clear=True)  # FIX: Clear listening indicator
                # Return to wake listening if enabled, otherwise IDLE
                if self.wake_word_enabled:
                    # Add cooldown to prevent wake word from immediately re-triggering
                    self.tts_cooldown_until = time.time() + 1.0
                    self.log("Setting 1s cooldown to prevent wake word re-trigger")
                    self.set_state(State.WAKE_LISTENING)
                else:
                    self.set_state(State.IDLE)

        except Exception as e:
            self.log(f"Transcription failed: {e}", "ERROR")
            self._metric_event(
                "transcription_failed",
                turn_id=turn_id,
                asr_backend=active_asr_backend,
                latency_ms=round((time.monotonic() - transcribe_t0) * 1000.0, 2),
                error_type=type(e).__name__,
            )
            if self._turn_is_current(turn_id):
                self._end_turn("transcription_error", turn_id=turn_id)
                self.update_qa_display(clear=True)  # FIX: Clear listening indicator
                self._safe_return_to_idle(turn_id=turn_id)
        finally:
            # Clean up only the captured audio file (never a newer recording's path)
            if target_audio_file and os.path.exists(target_audio_file):
                os.remove(target_audio_file)
    
    def _parse_resolution(self, key, default_w, default_h):
        res = self.config['camera'].get(key, f"{default_w}x{default_h}").lower()
        try:
            w, h = res.split('x', 1)
            return str(int(w)), str(int(h))
        except Exception:
            return str(default_w), str(default_h)

    def get_vision_resolution(self):
        """Parse [camera] vision_resolution (default '336x252') into (width, height) strings"""
        return self._parse_resolution('vision_resolution', 336, 252)

    def get_nav_vision_resolution(self):
        """Parse [camera] nav_vision_resolution (default '224x168') into (width, height) strings"""
        return self._parse_resolution('nav_vision_resolution', 224, 168)

    def get_nav_capture_timeout_ms(self):
        """Parse [camera] nav_capture_timeout_ms (default 50 ms, clamped 1-2000)."""
        camera = self.config['camera'] if self.config.has_section('camera') else {}
        try:
            value = int(camera.get('nav_capture_timeout_ms', 50))
        except Exception:
            value = 50
        return max(1, min(2000, value))

    def get_nav_jpeg_quality(self):
        """Parse [camera] nav_jpeg_quality (default 75, clamped 10-100)."""
        camera = self.config['camera'] if self.config.has_section('camera') else {}
        try:
            value = int(camera.get('nav_jpeg_quality', 75))
        except Exception:
            value = 75
        return max(10, min(100, value))

    def get_nav_immediate_capture(self):
        """Parse [camera] nav_immediate_capture (default true)."""
        if not self.config.has_section('camera'):
            return True
        try:
            return self.config['camera'].getboolean('nav_immediate_capture', fallback=True)
        except Exception:
            return True

    def _call_ollama(self, client, model, messages, options, tools=None):
        """Invoke Ollama chat with keep_alive and think flags (with safe fallback for older SDKs)"""
        kwargs = {
            'model': model,
            'messages': messages,
            'options': options,
            'keep_alive': self.llm_keep_alive,
            'think': self.llm_think,
        }
        if tools is not None:
            kwargs['tools'] = tools
        try:
            return client.chat(**kwargs)
        except TypeError:
            kwargs.pop('think', None)
            return client.chat(**kwargs)

    def _encode_messages_openai(self, messages):
        """Convert internal/Ollama-style messages (including image file paths) to OpenAI format."""
        oai_messages = []
        for msg in messages:
            role = msg.get('role', 'user')
            content = msg.get('content', '')
            images = msg.get('images')
            if images:
                parts = []
                for img_path in images:
                    with open(img_path, 'rb') as f:
                        b64 = base64.b64encode(f.read()).decode('ascii')
                    parts.append({
                        'type': 'image_url',
                        'image_url': {'url': f'data:image/jpeg;base64,{b64}'},
                    })
                if content:
                    parts.append({'type': 'text', 'text': content})
                oai_messages.append({'role': role, 'content': parts})
            else:
                oai_messages.append({'role': role, 'content': content})
        return oai_messages

    def _llamacpp_chat(self, messages, tools=None, temperature=None, num_predict=None):
        """Call local llama-server OpenAI-compatible /v1/chat/completions endpoint."""
        temp = float(self.config['llm'].get('temperature', 0.7)) if temperature is None else temperature
        payload = {
            'model': self.llamacpp_model,
            'messages': self._encode_messages_openai(messages),
            'temperature': temp,
        }
        if num_predict is not None:
            payload['max_tokens'] = int(num_predict)
        if tools is not None:
            payload['tools'] = tools

        url = f"{self.llamacpp_url}/v1/chat/completions"
        if self._http_session is not None:
            resp = self._http_session.post(url, json=payload, timeout=self.llamacpp_timeout)
            resp.raise_for_status()
            data = resp.json()
        else:
            import urllib.request
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode('utf-8'),
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(req, timeout=self.llamacpp_timeout) as r:
                data = json.loads(r.read().decode('utf-8'))

        choice_msg = data['choices'][0]['message']
        norm_msg = {'content': choice_msg.get('content') or ''}
        raw_calls = choice_msg.get('tool_calls') or []
        if raw_calls:
            parsed_calls = []
            for tc in raw_calls:
                fn = tc.get('function', {})
                raw_args = fn.get('arguments', {})
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        parsed_args = {}
                elif isinstance(raw_args, dict):
                    parsed_args = raw_args
                else:
                    parsed_args = {}
                parsed_calls.append(
                    SimpleNamespace(function=SimpleNamespace(name=fn.get('name', ''), arguments=parsed_args))
                )
            norm_msg['tool_calls'] = parsed_calls
        return {'message': norm_msg, 'timings': data.get('timings', {})}

    def _llamacpp_chat_stream(self, messages, temperature=None, num_predict=None,
                              cancel_event=None, on_text_delta=None):
        """Stream text tokens from local llama-server SSE endpoint."""
        temp = float(self.config['llm'].get('temperature', 0.7)) if temperature is None else temperature
        payload = {
            'model': self.llamacpp_model,
            'messages': self._encode_messages_openai(messages),
            'temperature': temp,
            'stream': True,
        }
        if num_predict is not None:
            payload['max_tokens'] = int(num_predict)
        url = f"{self.llamacpp_url}/v1/chat/completions"
        if self._http_session is None:
            raise RuntimeError("HTTP client unavailable for streaming")
        resp = self._http_session.post(
            url, json=payload, timeout=(5.0, self.llamacpp_timeout), stream=True
        )
        with self._active_llm_lock:
            self._active_llm_resp = resp
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise TurnCancelled()
            resp.raise_for_status()
            content_parts = []
            timings = {}
            usage = {}
            for raw_line in resp.iter_lines(decode_unicode=False):
                if cancel_event is not None and cancel_event.is_set():
                    raise TurnCancelled()
                if not raw_line:
                    continue
                if isinstance(raw_line, bytes):
                    line = raw_line.decode('utf-8', errors='replace').strip()
                else:
                    line = str(raw_line).strip()
                if not line.startswith('data:'):
                    continue
                data_str = line[5:].strip()
                if data_str == '[DONE]':
                    break
                if not data_str:
                    continue
                try:
                    data = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if isinstance(data.get('timings'), dict):
                    timings = data['timings']
                if isinstance(data.get('usage'), dict):
                    usage = data['usage']
                choices = data.get('choices') or []
                if not choices:
                    continue
                delta = choices[0].get('delta') or {}
                text = delta.get('content')
                if text:
                    content_parts.append(text)
                    if on_text_delta is not None:
                        on_text_delta(text)
            return {
                'message': {'content': ''.join(content_parts)},
                'timings': timings,
                'usage': usage,
            }
        except (OSError, Exception):
            if cancel_event is not None and cancel_event.is_set():
                raise TurnCancelled() from None
            raise
        finally:
            with self._active_llm_lock:
                if self._active_llm_resp is resp:
                    self._active_llm_resp = None
            try:
                resp.close()
            except Exception:
                pass

    def ollama_chat(self, messages, model_type='text', tools=None, temperature=None,
                    num_predict=None, stream_callback=None, cancel_event=None):
        """Unified LLM/VLM chat helper supporting llama.cpp (default) and Ollama (+ optional LAN fallback)."""
        options = {
            'num_ctx': self.llm_num_ctx,
            'temperature': float(self.config['llm'].get('temperature', 0.7)) if temperature is None else temperature,
        }
        if num_predict is not None:
            options['num_predict'] = num_predict

        self._ensure_turn("llm")
        llm_t0 = time.monotonic()
        self._metric_event(
            "llm_request_started",
            backend=self.llm_backend,
            model_type=model_type,
            tool_count=len(tools or []),
            num_ctx=self.llm_num_ctx,
            num_predict=num_predict,
            temperature=options['temperature'],
            streaming=stream_callback is not None,
        )
        try:
            result = self._ollama_chat_dispatch(
                messages, model_type, tools, options, num_predict,
                stream_callback=stream_callback, cancel_event=cancel_event,
            )
        except TurnCancelled:
            self._metric_event(
                "llm_request_cancelled",
                latency_ms=round((time.monotonic() - llm_t0) * 1000.0, 2),
                backend=self.llm_backend,
                model_type=model_type,
            )
            raise
        except Exception as e:
            self._metric_event(
                "llm_request_failed",
                latency_ms=round((time.monotonic() - llm_t0) * 1000.0, 2),
                backend=self.llm_backend,
                model_type=model_type,
                error_type=type(e).__name__,
            )
            raise

        latency_ms = round((time.monotonic() - llm_t0) * 1000.0, 2)
        fields = {
            'latency_ms': latency_ms,
            'backend': self.llm_backend,
            'model_type': model_type,
            'tool_count': len(tools or []),
        }
        if isinstance(result, dict):
            if isinstance(result.get('usage'), dict):
                fields['usage'] = result['usage']
            if isinstance(result.get('timings'), dict):
                fields['timings'] = result['timings']
        self._metric_event("llm_request_completed", **fields)
        return result

    def _ollama_chat_dispatch(self, messages, model_type, tools, options, num_predict,
                              stream_callback=None, cancel_event=None):
        """Backend dispatch for ollama_chat (kept separate for telemetry wrapping)."""
        local_key = 'vision_model' if model_type == 'vision' else 'text_model'
        net_key = 'network_vision_model' if model_type == 'vision' else 'network_text_model'
        local_model = self.config['llm'][local_key]
        
        if self.use_network_ollama and self.ollama_client is not None:
            net_model = self.config['ollama'][net_key]
            self.log(f"Using network Ollama ({model_type}): {net_model}")
            try:
                resp = self._call_ollama(self.ollama_client, net_model, messages, options, tools=tools)
                self.log("Network Ollama success")
                if stream_callback is not None:
                    text = (resp.get('message', {}).get('content') or '')
                    if text:
                        stream_callback(text)
                return resp
            except Exception as e:
                self.log(f"Network Ollama failed: {e}, falling back to local backend ({self.llm_backend})", "WARN")
                self._metric_event("llm_network_fallback", error_type=type(e).__name__)
        
        if self.llm_backend == 'llamacpp':
            self.log(f"Using local llama-server ({model_type}): {self.llamacpp_url}")
            if stream_callback is not None and tools is None:
                return self._llamacpp_chat_stream(
                    messages,
                    temperature=options['temperature'],
                    num_predict=num_predict,
                    cancel_event=cancel_event,
                    on_text_delta=stream_callback,
                )
            result = self._llamacpp_chat(
                messages, tools=tools, temperature=options['temperature'], num_predict=num_predict
            )
            if stream_callback is not None:
                text = (result.get('message', {}).get('content') or '')
                if text:
                    stream_callback(text)
            return result
        
        if not OLLAMA_AVAILABLE:
            raise RuntimeError("Ollama backend selected but ollama Python package is not installed")
        self.log(f"Using local Ollama ({model_type}): {local_model}")
        resp = self._call_ollama(ollama, local_model, messages, options, tools=tools)
        if stream_callback is not None:
            text = (resp.get('message', {}).get('content') or '')
            if text:
                stream_callback(text)
        return resp

    def _execute_motor_explore(self):
        """Run the explore command action (shared by voice and socket/CLI triggers)."""
        self._ensure_turn("explore")
        self.log("Motor EXPLORE command - executing directly (no LLM needed)")
        from system_tools import motor_explore
        result = motor_explore()
        self.explore_active = result.lower().startswith("explor")
        self.conversation_history.append({"role": "assistant", "content": result})
        question = self.current_question or "explore"
        self.update_qa_display(question=question, answer=result)
        self.speak_answer(result)
        return result

    def _visual_explore_enabled(self):
        try:
            return self.config.getboolean('visual_explore', 'enabled', fallback=False)
        except Exception:
            return False

    def _visual_explore_model_path(self):
        try:
            return str(
                self.config.get(
                    'visual_explore',
                    'model_path',
                    fallback='/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx',
                )
            ).strip()
        except Exception:
            return '/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx'

    def _resolve_depth_clearance_script(self):
        installed = "/usr/local/bin/depth_clearance.py"
        if os.path.isfile(installed):
            return installed
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "depth_clearance.py")

    def _motion_explore_requested(self):
        try:
            motion = robot_ipc.read_motion_state(MOTION_STATE_FILE)
            return bool(motion.get("explore", False))
        except Exception:
            return False

    @staticmethod
    def _terminate_explore_worker_proc(proc):
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
        except Exception:
            pass

    def _stop_explore_worker(self, reason="shutdown"):
        with self._explore_worker_lock:
            proc = self._explore_worker_proc
            self._explore_worker_proc = None
        if proc is not None:
            self._terminate_explore_worker_proc(proc)
            self.log(f"Explore vision worker stopped ({reason})")

    def _poll_explore_worker(self):
        """One manager tick: start/stop the on-demand depth worker from motion.json."""
        now = time.monotonic()
        pid_started = None
        stop_reason = None
        with self._explore_worker_lock:
            proc = self._explore_worker_proc
            if proc is not None:
                rc = proc.poll()
                if rc is not None:
                    self._explore_worker_proc = None
                    self.log(f"Explore vision worker exited (code={rc})")
                    if self._visual_explore_enabled() and self._motion_explore_requested():
                        self._explore_worker_backoff_until = now + self._explore_worker_backoff_s
                        self._explore_worker_backoff_s = min(30.0, self._explore_worker_backoff_s * 2.0)
                    proc = None
            enabled = self._visual_explore_enabled()
            exploring = self._motion_explore_requested()
            if not exploring:
                self._explore_worker_backoff_until = 0.0
                self._explore_worker_backoff_s = 5.0
                self._explore_worker_model_warned = False
            if proc is not None and (not enabled or not exploring):
                self._explore_worker_proc = None
                self._terminate_explore_worker_proc(proc)
                stop_reason = "disabled" if not enabled else "explore ended"
                proc = None
            if stop_reason or not enabled or not exploring:
                pass
            elif self._explore_worker_proc is not None:
                pass
            elif now < self._explore_worker_backoff_until:
                pass
            else:
                model_path = self._visual_explore_model_path()
                script_path = self._resolve_depth_clearance_script()
                if not os.path.isfile(model_path):
                    if not self._explore_worker_model_warned:
                        self.log(f"Explore vision worker skipped: model missing ({model_path})", "WARN")
                        self._explore_worker_model_warned = True
                elif not os.path.isfile(script_path):
                    if not self._explore_worker_model_warned:
                        self.log(f"Explore vision worker skipped: script missing ({script_path})", "WARN")
                        self._explore_worker_model_warned = True
                else:
                    env = os.environ.copy()
                    env["PYTHONUNBUFFERED"] = "1"
                    try:
                        new_proc = subprocess.Popen(
                            [sys.executable, script_path, "--config", CONFIG_FILE],
                            env=env,
                        )
                    except Exception as e:
                        self.log(f"Explore vision worker start failed: {e}", "WARN")
                        self._explore_worker_backoff_until = now + self._explore_worker_backoff_s
                        self._explore_worker_backoff_s = min(30.0, self._explore_worker_backoff_s * 2.0)
                    else:
                        self._explore_worker_proc = new_proc
                        pid_started = getattr(new_proc, "pid", "?")
        if stop_reason:
            self.log(f"Explore vision worker stopped ({stop_reason})")
        if pid_started is not None:
            self.log(f"Explore vision worker started (pid={pid_started})")

    def _explore_worker_manager_loop(self):
        self.log("Explore vision manager started")
        while not self.shutdown_event.wait(0.5):
            try:
                self._poll_explore_worker()
            except Exception as e:
                self.log(f"Explore vision manager error: {e}", "WARN")
        try:
            self._stop_explore_worker("shutdown")
        except Exception:
            pass

    def _answer_question_streaming(self, chat_messages, max_tokens, turn_id,
                                   cancel_event, answer_t0):
        """Stream LLM tokens into sentence-chunked Piper TTS with cancellation."""
        if self.filler_player is not None:
            self.filler_player.stop_all()
        self._cancel_follow_up_timer()
        streamer = self._create_tts_streamer(turn_id, cancel_event)
        if streamer is None:
            return False
        self._pause_wake_word()
        self.log("Streaming LLM response into sentence-chunked TTS")
        chunker = SentenceChunker(
            min_clause_chars=24 if self.streaming_clause_split else 100000,
            max_chunk_chars=self.streaming_max_chars,
        )
        full_parts = []
        first_delta_ms = None
        tts_t0 = None
        tts_started = False

        def enqueue_chunk(chunk):
            nonlocal tts_t0, tts_started
            if not chunk or cancel_event.is_set():
                return
            if not tts_started:
                tts_t0 = time.monotonic()
                tts_started = True
                self._metric_event("tts_started", turn_id=turn_id, streaming=True)
                if self._turn_is_current(turn_id):
                    self.set_state(State.SPEAKING)
                    self.update_display("speaking", "".join(full_parts).strip() or "...")
            streamer.enqueue(chunk)

        def on_delta(delta):
            nonlocal first_delta_ms
            if cancel_event.is_set():
                return
            if first_delta_ms is None:
                first_delta_ms = round((time.monotonic() - answer_t0) * 1000.0, 2)
                self._metric_event(
                    "llm_first_delta", turn_id=turn_id, latency_ms=first_delta_ms
                )
            delta = self._strip_unspeakable(delta)
            full_parts.append(delta)
            for chunk in chunker.feed(delta):
                enqueue_chunk(chunk)

        with self.tts_lock:
            try:
                self.ollama_chat(
                    chat_messages,
                    model_type='text',
                    num_predict=max_tokens,
                    stream_callback=on_delta,
                    cancel_event=cancel_event,
                )
                if cancel_event.is_set() or not self._turn_is_current(turn_id):
                    streamer.cancel()
                    streamer.wait(2.0)
                    spoken = streamer.spoken_text()
                    self._clear_tts_streamer(streamer)
                    self._resume_wake_word()
                    if spoken:
                        self.conversation_history.append({"role": "assistant", "content": spoken})
                    self._metric_event(
                        "answer_interrupted", turn_id=turn_id, spoken_chars=len(spoken)
                    )
                    return True
                for chunk in chunker.flush():
                    enqueue_chunk(chunk)
                answer = self._sanitize_spoken_text("".join(full_parts))
                if not answer:
                    streamer.finish()
                    streamer.wait(1.0)
                    self._clear_tts_streamer(streamer)
                    self._resume_wake_word()
                    self.log("No valid answer generated (stream empty)", "WARN")
                    self._metric_event("answer_empty", turn_id=turn_id)
                    self._safe_return_to_idle(turn_id=turn_id)
                    return True
                if not tts_started:
                    # Complete response without sentence punctuation fallback
                    enqueue_chunk(answer)
                streamer.finish()
                self.update_qa_display(question=self.current_question, answer=answer)
                self.update_display("speaking", answer)
                self._metric_event(
                    "answer_generated",
                    turn_id=turn_id,
                    latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                    answer_chars=len(answer),
                    streaming=True,
                    first_delta_ms=first_delta_ms,
                )
                spoken, cancelled, timed_out = self._finish_tts_stream(
                    streamer, turn_id, cancel_event, tts_t0 or time.monotonic(),
                    allow_follow_up=True,
                )
                if cancelled:
                    if spoken:
                        self.conversation_history.append({"role": "assistant", "content": spoken})
                    self._metric_event(
                        "answer_interrupted", turn_id=turn_id, spoken_chars=len(spoken)
                    )
                    return True
                if timed_out:
                    if spoken:
                        self.conversation_history.append({"role": "assistant", "content": spoken})
                    return True
                self.conversation_history.append({"role": "assistant", "content": spoken or answer})
                self.log(f"Answer: {answer}")
                return True
            except TurnCancelled:
                streamer.cancel()
                streamer.wait(2.0)
                spoken = streamer.spoken_text()
                self._clear_tts_streamer(streamer)
                self._resume_wake_word()
                if spoken:
                    self.conversation_history.append({"role": "assistant", "content": spoken})
                self._metric_event(
                    "answer_interrupted", turn_id=turn_id, spoken_chars=len(spoken)
                )
                self.log("Streaming LLM response cancelled")
                return True
            except Exception:
                streamer.cancel()
                streamer.wait(1.0)
                self._clear_tts_streamer(streamer)
                self._resume_wake_word()
                raise

    def _handle_repeat_command(self, question, turn_id, cancel_event, answer_t0, command_category):
        """Handle a deterministic repeat-after-me command without an LLM."""
        handler_t0 = time.monotonic()
        parsed = None
        if repeat_command is not None:
            try:
                parsed = repeat_command.parse_repeat_command(
                    question, config=self.repeat_command_config
                )
            except Exception as exc:
                self.log(f"Repeat command parse failed: {type(exc).__name__}", "WARN")
        trigger = parsed.trigger if parsed else "unknown"
        payload = parsed.payload if parsed else ""
        too_long = bool(parsed and parsed.too_long)
        if parsed is None:
            answer = "What would you like me to repeat?"
            empty = True
        elif too_long:
            answer = "That's too long for me to repeat."
            empty = False
        elif not payload:
            answer = "What would you like me to repeat?"
            empty = True
        else:
            answer = self._sanitize_spoken_text(payload)
            if not answer:
                answer = "What would you like me to repeat?"
                empty = True
            else:
                empty = False
        if cancel_event.is_set() or not self._turn_is_current(turn_id):
            return
        total_ms = round((time.monotonic() - handler_t0) * 1000.0, 2)
        self._metric_event(
            "repeat_command_completed",
            trigger=trigger,
            payload_chars=len(payload),
            empty=empty,
            too_long=too_long,
            result_chars=len(answer),
            latency_ms=total_ms,
        )
        self._metric_event(
            "direct_command_completed",
            category=command_category,
            latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
            payload_chars=len(payload),
            empty=empty,
            too_long=too_long,
        )
        self.log(
            f"REPEAT command - executing directly (payload_chars={len(payload)} "
            f"empty={empty} too_long={too_long} latency_ms={total_ms}, no LLM needed)"
        )
        self.conversation_history.append({"role": "assistant", "content": answer})
        self.update_qa_display(question=self.current_question, answer=answer)
        self.speak_answer(answer)

    def _log_web_search_summary(self, trigger, ok, result_count, cached, llm_used, error, latency_ms):
        self.log(
            f"Web search completed: trigger={trigger} ok={ok} results={result_count} "
            f"cached={cached} llm_used={llm_used} error={error or 'none'} "
            f"latency_ms={latency_ms}"
        )

    def _finish_web_search_answer(self, answer):
        answer = self._naturalize_response(answer)
        self.conversation_history.append({"role": "assistant", "content": answer})
        self.update_qa_display(question=self.current_question, answer=answer)
        self.speak_answer(answer)

    def _handle_web_search(self, question, turn_id, cancel_event, answer_t0, command_category):
        """Handle a Phase 3 WEB_SEARCH command: Brave lookup -> grounded summary."""
        handler_t0 = time.monotonic()
        parse_t0 = time.monotonic()
        parsed = None
        if web_search is not None:
            try:
                parsed = web_search.parse_search_query(question, config=self.web_search_config)
            except Exception as exc:
                self.log(f"Web search parse failed: {type(exc).__name__}", "WARN")
        parse_ms = round((time.monotonic() - parse_t0) * 1000.0, 2)

        if parsed is None:
            answer = "I'm not sure what to search for. Please say search the web for, followed by your question."
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return
            total_ms = round((time.monotonic() - handler_t0) * 1000.0, 2)
            self._metric_event(
                "web_search_completed",
                trigger="unknown",
                ok=False,
                error="parse_failed",
                cached=False,
                result_count=0,
                source_count=0,
                query_chars=0,
                parse_latency_ms=parse_ms,
                search_latency_ms=0.0,
                total_latency_ms=total_ms,
                llm_used=False,
                fallback_reason="parse_failed",
            )
            self._metric_event(
                "direct_command_completed",
                category=command_category,
                latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                trigger="unknown",
                result_count=0,
                llm_used=False,
            )
            self._log_web_search_summary("unknown", False, 0, False, False, "parse_failed", total_ms)
            self._finish_web_search_answer(answer)
            return

        if parsed.trigger == "source_followup":
            sources = list(dict.fromkeys(s for s in self._last_web_sources if s))[:3]
            if not sources:
                answer = "I haven't searched the web recently, so I don't have a source for that yet."
            elif len(sources) == 1:
                answer = f"I found that from {sources[0]}."
            elif len(sources) == 2:
                answer = f"I found that from {sources[0]} and {sources[1]}."
            else:
                answer = f"I found that from {sources[0]}, {sources[1]}, and {sources[2]}."
            if web_search is not None:
                answer = web_search.sanitize_spoken_answer(answer)
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return
            total_ms = round((time.monotonic() - handler_t0) * 1000.0, 2)
            self._metric_event(
                "web_search_completed",
                trigger="source_followup",
                ok=True,
                error=None,
                cached=False,
                result_count=0,
                source_count=len(sources),
                query_chars=0,
                parse_latency_ms=parse_ms,
                search_latency_ms=0.0,
                total_latency_ms=total_ms,
                llm_used=False,
                fallback_reason=None,
            )
            self._metric_event(
                "direct_command_completed",
                category=command_category,
                latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                trigger="source_followup",
                result_count=0,
                llm_used=False,
            )
            self._log_web_search_summary("source_followup", True, 0, False, False, None, total_ms)
            self._finish_web_search_answer(answer)
            return

        query = parsed.query
        if not query:
            answer = (
                web_search.error_message("query_empty")
                if web_search is not None
                else "What would you like me to search for?"
            )
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return
            total_ms = round((time.monotonic() - handler_t0) * 1000.0, 2)
            self._metric_event(
                "web_search_completed",
                trigger=parsed.trigger,
                ok=False,
                error="query_empty",
                cached=False,
                result_count=0,
                source_count=0,
                query_chars=0,
                parse_latency_ms=parse_ms,
                search_latency_ms=0.0,
                total_latency_ms=total_ms,
                llm_used=False,
                fallback_reason="query_empty",
            )
            self._metric_event(
                "direct_command_completed",
                category=command_category,
                latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                trigger=parsed.trigger,
                result_count=0,
                llm_used=False,
            )
            self._log_web_search_summary(parsed.trigger, False, 0, False, False, "query_empty", total_ms)
            self._finish_web_search_answer(answer)
            return

        self.log(
            f"WEB_SEARCH command - executing directly "
            f"(trigger={parsed.trigger}, query_chars={len(query)})"
        )
        self.update_display("answering", "Searching the web...")
        self._last_web_sources = []
        results = []
        cached = False
        search_latency = 0.0
        search_error = None
        llm_used = False
        fallback_reason = None
        answer = ""
        effective_query = query
        temp_unit = "celsius"
        if self.web_search_client is not None:
            temp_unit = self.web_search_client.config.get("temperature_unit", "celsius")

        with self._filler_wait():
            if web_search is None or self.web_search_client is None:
                search_error = "misconfigured"
            else:
                try:
                    search_res = self.web_search_client.search(query)
                    effective_query = search_res.get("query") or query
                    results = list(search_res.get("results") or [])
                    cached = bool(search_res.get("cached"))
                    search_latency = float(search_res.get("latency_ms", 0.0))
                    if not results:
                        search_error = "empty_results"
                except web_search.WebSearchError as exc:
                    search_error = exc.code
                except Exception as exc:
                    search_error = "internal_error"
                    self.log(f"Web search request failed: {type(exc).__name__}", "WARN")
            if search_error is None and results:
                try:
                    summary_messages = web_search.build_summary_messages(
                        effective_query, results, config=self.web_search_client.config
                    )
                    max_tokens = self.web_search_client.config.get("summary_max_tokens", 60)
                    response = self.ollama_chat(
                        summary_messages,
                        model_type='text',
                        temperature=0.2,
                        num_predict=max_tokens,
                        cancel_event=cancel_event,
                    )
                    raw_answer = response.get('message', {}).get('content') or ''
                    is_weather_q = web_search._is_weather_query(effective_query)
                    if is_weather_q:
                        raw_answer = web_search.apply_temperature_unit(raw_answer, temp_unit)
                    answer = web_search.sanitize_spoken_answer(raw_answer)
                    if answer:
                        answer = web_search.ensure_source_attribution(
                            answer, results, unit=temp_unit
                        )
                        llm_used = True
                    else:
                        answer = web_search.format_fallback_answer(effective_query, results)
                        if is_weather_q:
                            answer = web_search.apply_temperature_unit(answer, temp_unit)
                        answer = web_search.sanitize_spoken_answer(answer)
                        fallback_reason = "llm_empty"
                except Exception as exc:
                    self.log(f"Web search summary failed: {type(exc).__name__}", "WARN")
                    answer = web_search.format_fallback_answer(effective_query, results)
                    if web_search._is_weather_query(effective_query):
                        answer = web_search.apply_temperature_unit(answer, temp_unit)
                    answer = web_search.sanitize_spoken_answer(answer)
                    fallback_reason = "llm_failed"
            if search_error is not None:
                answer = (
                    web_search.error_message(search_error)
                    if web_search is not None
                    else "I couldn't search the web right now."
                )
                if fallback_reason is None:
                    fallback_reason = search_error

        if cancel_event.is_set() or not self._turn_is_current(turn_id):
            return
        if search_error is None and results:
            self._last_web_sources = list(dict.fromkeys(
                str(item.get("source") or "").strip()
                for item in results
                if str(item.get("source") or "").strip()
            ))[:3]
        sources = {
            str(item.get("source") or "").strip()
            for item in results
            if str(item.get("source") or "").strip()
        }
        ok = search_error is None and bool(results)
        total_ms = round((time.monotonic() - handler_t0) * 1000.0, 2)
        self._metric_event(
            "web_search_completed",
            trigger=parsed.trigger,
            ok=ok,
            error=search_error,
            cached=cached,
            result_count=len(results),
            source_count=len(sources),
            query_chars=len(query),
            parse_latency_ms=parse_ms,
            search_latency_ms=round(search_latency, 2),
            total_latency_ms=total_ms,
            llm_used=llm_used,
            fallback_reason=fallback_reason,
        )
        self._metric_event(
            "direct_command_completed",
            category=command_category,
            latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
            trigger=parsed.trigger,
            result_count=len(results),
            llm_used=llm_used,
        )
        self._log_web_search_summary(
            parsed.trigger, ok, len(results), cached, llm_used, search_error, total_ms
        )
        self._finish_web_search_answer(answer)

    def _clear_pending_shutdown(self):
        """Clear any pending spoken shutdown confirmation."""
        self._pending_shutdown_until = 0.0

    @staticmethod
    def _parse_shutdown_confirmation(text):
        """Classify a reply during shutdown confirmation: 'confirm', 'cancel', or 'other'."""
        cleaned = re.sub(r"[^a-z0-9'\s]", " ", (text or "").lower())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        cleaned = re.sub(r"^(?:(?:hey|ok|okay|hi)\s+jarvis|jarvis)\s+", "", cleaned).strip()
        if not cleaned:
            return "cancel"
        if re.fullmatch(
            r"(?:no|nope|nah|cancel|cancel\s+shutdown|never\s*mind|stop|abort|wait|"
            r"not\s+now|don't|do\s+not|don't\s+shut\s*down|do\s+not\s+shut\s*down|"
            r"no\s+thanks|no\s+don't)",
            cleaned,
        ):
            return "cancel"
        if re.fullmatch(
            r"(?:yes|yeah|yep|yup|confirm|confirmed|do\s+it|go\s+ahead|sure|proceed|"
            r"yes\s+please|yes\s+shut\s*down|yes\s+power\s+off|ok\s+shut\s*down|"
            r"okay\s+shut\s*down|shut\s*down|shut\s*down\s+now|power\s+off)",
            cleaned,
        ):
            return "confirm"
        return "other"

    def _begin_shutdown_confirmation(self, turn_id, cancel_event, answer_t0):
        """Ask for explicit second-turn confirmation before shutting down."""
        self._pending_shutdown_until = time.monotonic() + self._shutdown_confirm_timeout
        prompt = "Are you sure you want to shut down? Say yes to confirm or no to cancel."
        self.log("SHUTDOWN_COMMAND received - awaiting second-turn confirmation")
        self._metric_event(
            "direct_command_completed",
            category="SHUTDOWN_COMMAND",
            latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
            awaiting_confirmation=True,
        )
        if cancel_event.is_set() or not self._turn_is_current(turn_id):
            self._clear_pending_shutdown()
            return
        self.conversation_history.append({"role": "assistant", "content": prompt})
        self.update_qa_display(question=self.current_question, answer=prompt)
        self.speak_answer(prompt)

    def _handle_pending_shutdown_reply(self, question, turn_id, cancel_event, answer_t0):
        """Handle a follow-up reply while shutdown confirmation is pending.

        Returns True if the reply was consumed (confirmed or cancelled), or
        False if the pending state expired / was cleared by an unrelated query.
        """
        if self._pending_shutdown_until <= 0.0:
            return False
        now = time.monotonic()
        if now > self._pending_shutdown_until:
            self._clear_pending_shutdown()
            return False
        decision = self._parse_shutdown_confirmation(question)
        self._clear_pending_shutdown()
        if decision == "cancel":
            self.log("Shutdown cancelled by user")
            msg = "Shutdown cancelled."
            self._metric_event(
                "direct_command_completed",
                category="SHUTDOWN_COMMAND",
                latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                confirmed=False,
            )
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return True
            self.conversation_history.append({"role": "assistant", "content": msg})
            self.update_qa_display(question=self.current_question, answer=msg)
            self.speak_answer(msg)
            return True
        if decision == "confirm":
            self.log("Shutdown confirmed by user - stopping motors and shutting down")
            self.explore_active = False
            try:
                self.cancel_vision_navigation(wait=False)
            except Exception:
                pass
            try:
                from system_tools import motor_stop
                motor_stop()
                robot_ipc.update_motion_state(
                    "stopped", force=True, motion_file=MOTION_STATE_FILE, explore=False
                )
            except Exception as e:
                self.log(f"Motor stop before confirmed shutdown failed: {e}", "WARN")
            self.update_display("shutdown", "Shutting down...")
            result = execute_tool("shutdown_system", {}) if execute_tool else "System will shut down shortly."
            self._metric_event(
                "direct_command_completed",
                category="SHUTDOWN_COMMAND",
                latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                confirmed=True,
            )
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return True
            spoken = self._naturalize_response(str(result))
            self.conversation_history.append({"role": "assistant", "content": spoken})
            self.update_qa_display(question=self.current_question, answer=spoken)
            self.speak_answer(spoken)
            return True
        self.log("Pending shutdown cleared by unrelated query")
        return False

    def answer_question(self, question, turn_id=None):
        """Get answer from LLM with tool calling support"""
        if turn_id is None:
            turn_id = self._ensure_turn("question")
        elif not self._turn_is_current(turn_id):
            return
        cancel_event = self._get_turn_cancel_event(turn_id)
        if cancel_event.is_set() or not self._turn_is_current(turn_id):
            return
        answer_t0 = time.monotonic()
        self._metric_event("routing_started", turn_id=turn_id, question_chars=len(question or ""))
        self.set_state(State.ANSWERING)
        self.update_display("answering", "🤔 Thinking...")
        
        # Check if we should reset history (before updating timestamp)
        timeout = int(self.config['behavior']['chat_history_timeout'])
        if time.time() - self.last_interaction_time > timeout:
            self.log("Resetting conversation history (timeout)")
            self.conversation_history = []
            self._last_web_sources = []
            self._clear_pending_shutdown()
        
        # Update last interaction time
        self.last_interaction_time = time.time()
        
        # Add to conversation history
        self.conversation_history.append({"role": "user", "content": question})
        
        # Store and display current question
        self.current_question = question
        self.update_qa_display(question=question)
        
        # Limit history
        max_history = int(self.config['behavior']['max_history_messages'])
        if len(self.conversation_history) > max_history:
            self.conversation_history = self.conversation_history[-max_history:]
        
        try:
            # Handle active second-turn spoken shutdown confirmation before Stage 1
            if self._handle_pending_shutdown_reply(question, turn_id, cancel_event, answer_t0):
                return

            # STAGE 1: Detect command CATEGORY using regex (loose matching)
            command_category = None
            if detect_command_category:
                try:
                    command_category = detect_command_category(
                        question,
                        diagnostics_enabled=self.diagnostics_enabled,
                        diagnostics_config=self.diagnostics_config,
                        web_search_enabled=self.web_search_enabled,
                        web_search_config=self.web_search_config,
                        repeat_command_enabled=self.repeat_command_enabled,
                        repeat_command_config=self.repeat_command_config,
                    )
                except TypeError:
                    # Backward-compatible call shape if an older system_tools is present
                    command_category = detect_command_category(question)
            
            if command_category:
                self._metric_event("route_selected", category=command_category, route="command")

                # Deterministic repeat-after-me echo command (no LLM, no actions)
                if command_category == 'REPEAT_COMMAND':
                    self._handle_repeat_command(
                        question, turn_id, cancel_event, answer_t0, command_category
                    )
                    return

                # OPTIMIZATION: Pulse deterministic diagnostics bypass LLM entirely
                if command_category == 'SYSTEM_DIAGNOSTICS':
                    self.log("SYSTEM_DIAGNOSTICS command - executing directly (no LLM needed)")
                    self.update_display("answering", "Checking systems...")
                    diag_t0 = time.monotonic()
                    diag_result = None
                    if run_system_diagnostics:
                        try:
                            diag_result = run_system_diagnostics(
                                question, config=self.diagnostics_config
                            )
                        except Exception as e:
                            self.log(f"System diagnostics failed: {e}", "WARN")
                    diag_elapsed = round((time.monotonic() - diag_t0) * 1000.0, 2)
                    if cancel_event.is_set() or not self._turn_is_current(turn_id):
                        return
                    if not diag_result or not diag_result.get("spoken_text"):
                        diag_result = {
                            "ok": False,
                            "intents": [],
                            "full_test": False,
                            "warnings_count": 1,
                            "latency_ms": diag_elapsed,
                            "parse_latency_ms": 0.0,
                            "collector_timings_ms": {},
                            "matched_rules": [],
                            "confidence": 0.0,
                            "spoken_text": "I could not read my system diagnostics right now.",
                        }
                    diag_intents = list(diag_result.get("intents") or [])
                    diag_full = bool(diag_result.get("full_test"))
                    diag_ok = bool(diag_result.get("ok"))
                    diag_warnings = int(
                        diag_result.get("warnings_count", len(diag_result.get("warnings") or []))
                    )
                    self._metric_event(
                        "diagnostic_completed",
                        intents=diag_intents,
                        intent_count=len(diag_intents),
                        multi_intent=len(diag_intents) > 1,
                        full_test=diag_full,
                        ok=diag_ok,
                        warnings_count=diag_warnings,
                        latency_ms=round(float(diag_result.get("latency_ms", diag_elapsed)), 2),
                        parse_latency_ms=round(float(diag_result.get("parse_latency_ms", 0.0)), 2),
                        collector_timings_ms=diag_result.get("collector_timings_ms") or {},
                        matched_rules=list(diag_result.get("matched_rules") or []),
                        confidence=float(diag_result.get("confidence", 0.0)),
                    )
                    self.log(
                        f"Diagnostics completed: intents={','.join(diag_intents) or 'none'} "
                        f"full_test={diag_full} ok={diag_ok} warnings={diag_warnings} "
                        f"latency_ms={diag_elapsed}"
                    )
                    self._metric_event(
                        "direct_command_completed",
                        category=command_category,
                        latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                        intents=diag_intents,
                        full_test=diag_full,
                        ok=diag_ok,
                        warnings_count=diag_warnings,
                    )
                    result = self._naturalize_response(diag_result["spoken_text"])
                    self.conversation_history.append({"role": "assistant", "content": result})
                    self.update_qa_display(question=self.current_question, answer=result)
                    self.speak_answer(result)
                    return

                # Phase 3: Brave web search with grounded local summary
                if command_category == 'WEB_SEARCH':
                    self._handle_web_search(
                        question, turn_id, cancel_event, answer_t0, command_category
                    )
                    return

                # Absolute spoken volume values bypass the LLM deterministically
                # (ASR-tolerant: digits or number words, with/without "set").
                if command_category == 'VOLUME_COMMAND' and set_volume and parse_volume_percentage:
                    percent = parse_volume_percentage(question)
                    if percent is not None:
                        self.log(
                            f"VOLUME command - executing directly (percent={percent}, no LLM needed)"
                        )
                        result = set_volume(percent)
                        self._metric_event(
                            "direct_command_completed",
                            category=command_category,
                            latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                            percent=percent,
                            direct=True,
                        )
                        if cancel_event.is_set() or not self._turn_is_current(turn_id):
                            return
                        result = self._naturalize_response(result)
                        self.conversation_history.append({"role": "assistant", "content": result})
                        self.update_qa_display(question=self.current_question, answer=result)
                        self.speak_answer(result)
                        return

                # OPTIMIZATION: Camera command can bypass LLM (no parameters, instant trigger)
                if command_category == 'CAMERA_COMMAND':
                    self.log("Camera command - executing directly (no LLM needed)")
                    self.capture_camera()
                    return
                
                # OPTIMIZATION: Motor stop/explore bypass LLM (no parameters, prevents AI confusion)
                if command_category == 'MOTOR_STOP':
                    self.log("Motor STOP command - executing directly (no LLM needed)")
                    self.explore_active = False
                    from system_tools import motor_stop
                    result = motor_stop()
                    self._metric_event(
                        "direct_command_completed",
                        category=command_category,
                        latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                    )
                    if cancel_event.is_set() or not self._turn_is_current(turn_id):
                        return
                    result = self._naturalize_response(result)
                    self.conversation_history.append({"role": "assistant", "content": result})
                    self.update_qa_display(question=self.current_question, answer=result)
                    self.speak_answer(result)
                    return
                
                if command_category == 'SHUTDOWN_COMMAND':
                    self._begin_shutdown_confirmation(turn_id, cancel_event, answer_t0)
                    return

                if command_category == 'MOTOR_EXPLORE':
                    self._execute_motor_explore()
                    return
                
                # OPTIMIZATION: Zero-parameter queries bypass LLM for instant offline response
                if command_category == 'TIME_COMMAND' and get_current_time:
                    self.log("TIME command - executing directly (no LLM needed)")
                    result = get_current_time()
                    self._metric_event(
                        "direct_command_completed",
                        category=command_category,
                        latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                    )
                    if cancel_event.is_set() or not self._turn_is_current(turn_id):
                        return
                    result = self._naturalize_response(result)
                    self.conversation_history.append({"role": "assistant", "content": result})
                    self.update_qa_display(question=self.current_question, answer=result)
                    self.speak_answer(result)
                    return
                
                if command_category == 'DATE_COMMAND' and get_current_date:
                    self.log("DATE command - executing directly (no LLM needed)")
                    result = get_current_date()
                    self._metric_event(
                        "direct_command_completed",
                        category=command_category,
                        latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                    )
                    if cancel_event.is_set() or not self._turn_is_current(turn_id):
                        return
                    result = self._naturalize_response(result)
                    self.conversation_history.append({"role": "assistant", "content": result})
                    self.update_qa_display(question=self.current_question, answer=result)
                    self.speak_answer(result)
                    return
                
                if command_category == 'DISTANCE_QUERY' and get_distance:
                    self.log("DISTANCE query - executing directly (no LLM needed)")
                    result = get_distance()
                    self._metric_event(
                        "direct_command_completed",
                        category=command_category,
                        latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                    )
                    if cancel_event.is_set() or not self._turn_is_current(turn_id):
                        return
                    result = self._naturalize_response(result)
                    self.conversation_history.append({"role": "assistant", "content": result})
                    self.update_qa_display(question=self.current_question, answer=result)
                    self.speak_answer(result)
                    return
                
                # =================================================================
                # VISION-BASED COMMANDS (use camera + vision model, interruptible)
                # =================================================================
                
                if command_category == 'VISION_SEARCH':
                    self.log("Vision SEARCH command - launching background worker")
                    self.start_vision_navigation('search', question)
                    return
                
                if command_category == 'VISION_COME_HERE':
                    self.log("Vision COME HERE command - launching background worker")
                    self.start_vision_navigation('come_here', question)
                    return
                
                # STAGE 2: For parameterized/confirmation commands, pass only the matching tool schema
                # to cut CPU prompt-eval tokens from ~1150 down to ~150 on RPi 5
                self.log(f"Command category detected: {command_category} (needs LLM parsing)")
                scoped_tools = get_tools_for_category(command_category) if get_tools_for_category else TOOL_DEFINITIONS
                
                tool_messages = [
                    {
                        'role': 'system',
                        'content': 'You are a robot assistant. The user is giving you a system command. Use the available tool to execute it. Handle variations and typos intelligently (e.g., "too" -> "to", "fifty" -> 50).'
                    },
                    {
                        'role': 'user',
                        'content': question
                    }
                ]
                with self._filler_wait():
                    response = self.ollama_chat(
                        tool_messages,
                        model_type='text',
                        tools=scoped_tools,
                        temperature=0.3,
                        num_predict=80,
                    )
                if cancel_event.is_set() or not self._turn_is_current(turn_id):
                    return
                
                # Check if AI returned tool calls
                if 'tool_calls' in response.get('message', {}) and execute_tool:
                    tool_calls = response['message']['tool_calls']
                    self.log(f"AI parsed {len(tool_calls)} tool call(s)")
                    self._metric_event("tool_plan_received", tool_call_count=len(tool_calls))
                    
                    tool_results = []
                    for tool_call in tool_calls:
                        if cancel_event.is_set() or not self._turn_is_current(turn_id):
                            return
                        func_name = tool_call.function.name
                        func_args = tool_call.function.arguments
                        
                        self.log(f"Executing: {func_name}({func_args})")
                        self.update_display("answering", f"Running {func_name}...")
                        tool_t0 = time.monotonic()
                        self._metric_event("tool_started", tool=func_name)
                        
                        # Special handling for camera and shutdown visual state
                        if func_name == 'take_picture':
                            self.log("Tool: take_picture - triggering camera")
                            self._metric_event(
                                "tool_completed",
                                tool=func_name,
                                latency_ms=round((time.monotonic() - tool_t0) * 1000.0, 2),
                                result_chars=0,
                                error=False,
                            )
                            self.capture_camera()
                            return  # Camera handles the rest
                        if func_name == 'shutdown_system':
                            # Defense-in-depth: never execute shutdown via Stage 2 without two-turn confirmation
                            self._begin_shutdown_confirmation(turn_id, cancel_event, answer_t0)
                            return
                        
                        # Execute other tools
                        result = execute_tool(func_name, func_args)
                        self.log(f"Result: {result}")
                        self._metric_event(
                            "tool_completed",
                            tool=func_name,
                            latency_ms=round((time.monotonic() - tool_t0) * 1000.0, 2),
                            result_chars=len(str(result)),
                            error=str(result).lower().startswith("error"),
                        )
                        tool_results.append(result)
                    
                    # Speak combined results
                    if tool_results:
                        combined_result = " ".join(
                            self._naturalize_response(str(r)) for r in tool_results if str(r).strip()
                        )
                        if cancel_event.is_set() or not self._turn_is_current(turn_id):
                            return
                        self.conversation_history.append({"role": "assistant", "content": combined_result})
                        self.update_qa_display(question=self.current_question, answer=combined_result)
                        self.speak_answer(combined_result)
                    else:
                        self._safe_return_to_idle(turn_id=turn_id)
                else:
                    # AI couldn't parse the command - fallback to best guess
                    self.log("AI couldn't parse command, asking for clarification", "WARN")
                    fallback_msg = "Sorry, I didn't quite understand the details. Could you say that again?"
                    if cancel_event.is_set() or not self._turn_is_current(turn_id):
                        return
                    self.conversation_history.append({"role": "assistant", "content": fallback_msg})
                    self.update_qa_display(question=self.current_question, answer=fallback_msg)
                    self.speak_answer(fallback_msg)
            
            else:
                # NOT a command - regular question, use AI WITHOUT tools (with recent conversation history)
                if self.diagnostics_enabled and diagnostic_miss_hint:
                    try:
                        miss_hint = diagnostic_miss_hint(question)
                    except Exception:
                        miss_hint = None
                    if miss_hint:
                        self._metric_event(
                            "diagnostic_route_missed",
                            hint=miss_hint,
                            question_chars=len(question or ""),
                        )
                self.log("Regular question detected (no command category)")
                self._metric_event("route_selected", category="CHAT", route="chat")

                # Phase A3: deterministic live surroundings / obstacle / general recall
                # and strictly grounded specific-item recall when [world_state] enabled.
                ws_enabled = (
                    world_state is not None
                    and self.config.getboolean('world_state', 'enabled', fallback=False)
                )
                spatial_kind = world_state.classify_spatial_query(question) if ws_enabled else None
                if spatial_kind in ("surroundings", "obstacle", "recall_general"):
                    try:
                        from system_tools import answer_world_state_query
                        handled, ws_answer = answer_world_state_query(question, self)
                    except Exception as e:
                        self.log(f"World-state query failed: {e}", "WARN")
                        handled, ws_answer = False, None
                    if handled and ws_answer:
                        self.log(f"World-state direct answer ({spatial_kind}): {ws_answer}")
                        self.conversation_history.append({'role': 'assistant', 'content': ws_answer})
                        self.update_qa_display(question=question, answer=ws_answer)
                        self.speak_answer(ws_answer)
                        return

                system_prompt = self.config['llm'].get(
                    'system_prompt',
                    'You are Jarvis, Shatrox, a friendly home robot assistant. Answer in 1-2 short spoken sentences. Put the answer first. Use plain speech with no markdown, lists, or URLs. Ask at most one question.'
                )
                max_tokens = int(self.config['llm'].get('max_tokens', 60))
                chat_messages = [{'role': 'system', 'content': system_prompt}] + self.conversation_history[-6:]
                if ws_enabled and spatial_kind == "recall_specific":
                    try:
                        ws_ttl = self.config.getfloat('world_state', 'ttl_seconds', fallback=600.0)
                        ws_ctx = world_state.format_prompt_context(ttl_seconds=ws_ttl)
                        if not ws_ctx:
                            empty_reply = "I haven't spotted anything recently yet."
                            self.conversation_history.append({'role': 'assistant', 'content': empty_reply})
                            self.update_qa_display(question=question, answer=empty_reply)
                            self.speak_answer(empty_reply)
                            return
                        grounded_user = world_state.build_grounded_recall_prompt(question, ws_ctx)
                        chat_messages = [
                            {'role': 'system', 'content': system_prompt},
                            {'role': 'user', 'content': grounded_user},
                        ]
                        self.log("Grounded specific spatial recall prompt with world-state memory")
                    except Exception as e:
                        self.log(f"World-state context skipped: {e}", "WARN")
                if (self.streaming_llm_enabled and self.tts_streaming_enabled
                        and self.llm_backend == 'llamacpp'
                        and TTSStreamer is not None and SentenceChunker is not None):
                    if self._answer_question_streaming(
                        chat_messages, max_tokens, turn_id, cancel_event, answer_t0
                    ):
                        return
                with self._filler_wait():
                    response = self.ollama_chat(
                        chat_messages,
                        model_type='text',
                        num_predict=max_tokens,
                    )
                if cancel_event.is_set() or not self._turn_is_current(turn_id):
                    return
                
                # Regular chat response
                answer = self._sanitize_spoken_text(response['message']['content'])
                
                if answer:
                    self.log(f"Answer: {answer}")
                    self._metric_event(
                        "answer_generated",
                        latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                        answer_chars=len(answer),
                    )
                    self.conversation_history.append({"role": "assistant", "content": answer})
                    self.update_qa_display(question=self.current_question, answer=answer)
                    self.speak_answer(answer)
                else:
                    self.log(f"No valid answer (got: {response['message']['content'][:100]})", "WARN")
                    self._metric_event("answer_empty")
                    self._return_to_idle_state()
                
        except Exception as e:
            self.log(f"LLM failed: {e}", "ERROR")
            self._metric_event(
                "answer_failed",
                latency_ms=round((time.monotonic() - answer_t0) * 1000.0, 2),
                error_type=type(e).__name__,
            )
            import traceback
            self.log(traceback.format_exc(), "ERROR")
            if self._turn_is_current(turn_id):
                self.trigger_display_event("confused")
                self._safe_return_to_idle(turn_id=turn_id)

    
    def speak_notification(self, text):
        """Speak a short status message without changing chatbot listening state"""
        if self.filler_player is not None:
            self.filler_player.stop_all()
        with self.tts_lock:
            tts_t0 = time.monotonic()
            self._pause_wake_word()
            try:
                subprocess.run(['speak', text], timeout=30)
                self.tts_cooldown_until = time.time() + 1.5
                self._metric_event(
                    "notification_tts_completed",
                    latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                    text_chars=len(text or ""),
                )
            except Exception as e:
                self.log(f"Status TTS failed: {e}", "WARN")
                self._metric_event(
                    "notification_tts_failed",
                    latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                    error_type=type(e).__name__,
                )
            finally:
                self._resume_wake_word()

    def cancel_vision_navigation(self, wait=False):
        """Cancel any active background vision navigation task"""
        try:
            from system_tools import vision_stop
            vision_stop()
        except Exception:
            pass
        
        if wait:
            with self.vision_nav_lock:
                thread = self.vision_nav_thread
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=6.0)

    def is_motion_active(self):
        """Return True while motors are moving, exploring, or vision navigation is active."""
        try:
            motion = robot_ipc.read_motion_state(MOTION_STATE_FILE)
            if motion.get("action", "stopped") != "stopped" or motion.get("explore", False):
                return True
        except Exception:
            pass
        if getattr(self, "explore_active", False):
            return True
        with self.vision_nav_lock:
            thread = self.vision_nav_thread
        return bool(thread and thread.is_alive())

    def _reset_stop_listener(self):
        """Reset always-listening stop recognizer/detector when motion stops or pauses."""
        self._stop_voice_recognizer = None
        self._stop_listener_active = False
        self._stop_partial_hits = 0
        if self.clap_detector is not None:
            self.clap_detector.reset()

    def _create_stop_recognizer(self):
        if not self.stop_phrases:
            return None
        grammar = list(self.stop_phrases) + ["[unk]"]
        try:
            return KaldiRecognizer(self.vosk_model, 16000, json.dumps(grammar))
        except Exception as e:
            self.log(f"Failed to create stop listener recognizer: {e}", "WARN")
            return None

    def _trigger_stop_control(self, reason):
        """Trigger emergency stop from a voice phrase or double clap."""
        now = time.time()
        if now < self._stop_listener_cooldown_until:
            return False
        self._stop_listener_cooldown_until = now + self.stop_listener_cooldown
        self.log(f"STOP CONTROL triggered: {reason}")
        thread = threading.Thread(
            target=self._emergency_stop,
            args=(reason,),
            kwargs={"async_speak": True},
            daemon=True,
            name="StopControlEmergencyStop",
        )
        self._stop_control_thread = thread
        thread.start()
        return True

    def _emergency_stop(self, reason="", async_speak=False):
        """Stop motors immediately, cancel explore/vision mode, and clear motion state."""
        self.log(f"Emergency stop: {reason}" if reason else "Emergency stop")
        try:
            self._cancel_current_turn("emergency_stop")
        except Exception:
            pass
        self.explore_active = False
        self._clear_pending_shutdown()
        try:
            self.cancel_vision_navigation(wait=False)
        except Exception:
            pass
        stop_ok = False
        try:
            from system_tools import motor_stop
            result = motor_stop()
            self.log(f"Emergency stop motor result: {result}")
            stop_ok = str(result).startswith("Motors stopped")
            if stop_ok:
                # Ensure IPC state is stopped even if motor_controller was already stopped.
                robot_ipc.update_motion_state(
                    "stopped", force=True, motion_file=MOTION_STATE_FILE, explore=False
                )
        except Exception as e:
            self.log(f"Emergency stop motor error: {e}", "ERROR")
        try:
            self._stop_explore_worker("emergency_stop")
        except Exception:
            pass
        if self.is_recording:
            try:
                self._cleanup_recording("Emergency stop")
            except Exception:
                pass
        try:
            self.update_qa_display(clear=True)
            if self.state in (State.IDLE, State.WAKE_LISTENING):
                self.update_display("wake_listening", "")
        except Exception:
            pass
        self._reset_stop_listener()
        msg = "Stopped." if stop_ok else "Stop failed."
        if async_speak:
            def _speak_stop():
                try:
                    self.speak_notification(msg)
                except Exception as e:
                    self.log(f"Emergency stop announcement failed: {e}", "WARN")

            threading.Thread(target=_speak_stop, daemon=True, name="StopControlAnnounce").start()
        else:
            try:
                self.speak_notification(msg)
            except Exception as e:
                self.log(f"Emergency stop announcement failed: {e}", "WARN")
        if not self.is_recording and self.state not in (State.WAKE_LISTENING, State.IDLE):
            self._safe_return_to_idle()
        return "STOPPED"

    def process_stop_controls(self, audio_16k):
        """Listen for stop phrases/claps while the robot is moving (no wake word needed)."""
        if not (self.voice_stop_enabled or self.clap_stop_enabled):
            return False
        now = time.time()
        should_run = (
            self.is_motion_active()
            and not self.wake_word_paused
            and not self.is_recording
            and now >= self.tts_cooldown_until
            and now >= self._stop_listener_cooldown_until
        )
        if not should_run:
            if self._stop_listener_active:
                self._reset_stop_listener()
            return False

        if not self._stop_listener_active:
            self._stop_listener_active = True
            self._stop_voice_recognizer = None
            self._stop_partial_hits = 0
            if self.clap_detector is not None:
                self.clap_detector.reset()

        if self.voice_stop_enabled and contains_stop_phrase and self.stop_phrases:
            if self._stop_voice_recognizer is None:
                self._stop_voice_recognizer = self._create_stop_recognizer()
            recognizer = self._stop_voice_recognizer
            if recognizer is not None:
                try:
                    audio_bytes = audio_16k.tobytes() if hasattr(audio_16k, "tobytes") else bytes(audio_16k)
                    is_final = bool(recognizer.AcceptWaveform(audio_bytes))
                    if is_final:
                        text = json.loads(recognizer.Result()).get("text", "")
                    else:
                        text = json.loads(recognizer.PartialResult()).get("partial", "")
                    if contains_stop_phrase(text, self.stop_phrases):
                        if is_final:
                            self._stop_partial_hits = 0
                            if self._trigger_stop_control(f"voice phrase '{text.strip()}'"):
                                return True
                        else:
                            self._stop_partial_hits = getattr(self, "_stop_partial_hits", 0) + 1
                            if self._stop_partial_hits >= 2:
                                self._stop_partial_hits = 0
                                if self._trigger_stop_control(f"voice phrase '{text.strip()}'"):
                                    return True
                    else:
                        self._stop_partial_hits = 0
                except Exception as e:
                    self.log(f"Stop listener error: {e}", "WARN")
                    self._stop_voice_recognizer = None
                    self._stop_partial_hits = 0

        if self.clap_stop_enabled and self.clap_detector is not None:
            try:
                if self.clap_detector.process(audio_16k):
                    if self._trigger_stop_control("double clap"):
                        return True
            except Exception as e:
                self.log(f"Clap detector error: {e}", "WARN")
        return False

    def start_vision_navigation(self, mode, question):
        """Run vision search / come-here in a daemon thread so voice 'stop' and K1 stay active"""
        from system_tools import (
            _extract_object_from_command,
            _register_vision_cancel_event,
            vision_search_object,
            vision_come_here,
        )
        
        # Validate search target before launching background worker
        status_text = "Coming to you..."
        if mode == 'search':
            target = _extract_object_from_command(question)
            if not target:
                msg = "I'm not sure what you want me to find. Please say 'find my' followed by the object name."
                self.conversation_history.append({"role": "assistant", "content": msg})
                self.update_qa_display(question=self.current_question, answer=msg)
                self.speak_answer(msg)
                return
            status_text = f"Searching for {target}..."
        
        # Stop any previous vision navigation loop before starting a new one
        self.cancel_vision_navigation(wait=True)
        
        # Register per-run cancel event before starting worker so immediate 'stop' cannot race
        cancel_event = _register_vision_cancel_event()
        
        # Immediately return to listening state so wake word ("stop") and K1 remain responsive
        if self.wake_word_enabled:
            self.set_state(State.WAKE_LISTENING)
        else:
            self.set_state(State.IDLE)
        
        display_state = "searching" if mode == 'search' else "approaching"
        self.update_display(display_state, status_text)
        self.update_qa_display(question=question, answer=status_text)
        self._metric_event("vision_navigation_started", mode=mode)
        
        def _worker():
            try:
                if mode == 'search':
                    result = vision_search_object(question, self, cancel_event=cancel_event)
                else:
                    result = vision_come_here(self, cancel_event=cancel_event)
                
                # Wait briefly if user is actively speaking (e.g. saying "stop")
                wait_deadline = time.time() + 5.0
                while (
                    not cancel_event.is_set()
                    and time.time() < wait_deadline
                    and (self.is_recording or self.state in (State.LISTENING, State.WAKE_DETECTED, State.TRANSCRIBING, State.ANSWERING))
                ):
                    cancel_event.wait(0.1)
                
                if cancel_event.is_set():
                    self.log(f"Vision {mode} cancelled; suppressing completion TTS")
                    self._metric_event("vision_navigation_cancelled", mode=mode)
                    self._end_turn("vision_cancelled")
                    return
                
                # Mark vision navigation inactive BEFORE speaking the completion result so
                # follow-up listening is allowed and K1 acts as normal barge-in.
                with self.vision_nav_lock:
                    if self.vision_nav_thread is threading.current_thread():
                        self.vision_nav_thread = None

                self._metric_event("vision_navigation_completed", mode=mode, result_chars=len(str(result)))
                self.conversation_history.append({"role": "assistant", "content": result})
                self.update_qa_display(question=question, answer=result)
                self.speak_answer(result)
            except Exception as e:
                self.log(f"Vision {mode} worker failed: {e}", "ERROR")
            finally:
                with self.vision_nav_lock:
                    if self.vision_nav_thread is threading.current_thread():
                        self.vision_nav_thread = None
        
        worker = threading.Thread(target=_worker, daemon=True, name=f"VisionNav-{mode}")
        with self.vision_nav_lock:
            self.vision_nav_thread = worker
        worker.start()

    def speak_answer(self, text, allow_follow_up=True):
        """Convert text to speech and play (streaming when enabled, legacy fallback)."""
        text = self._sanitize_spoken_text(text)
        turn_id = self._ensure_turn("speech")
        cancel_event = self._get_turn_cancel_event(turn_id)
        if cancel_event.is_set() or not self._turn_is_current(turn_id):
            return None
        # Ensure any active filler playback has stopped before opening ALSA
        if self.filler_player is not None:
            self.filler_player.stop_all()

        if (self.tts_streaming_enabled and TTSStreamer is not None
                and split_sentences is not None):
            streamer = self._create_tts_streamer(turn_id, cancel_event)
            if streamer is not None:
                self._cancel_follow_up_timer()
                self.set_state(State.SPEAKING)
                self.update_display("speaking", text)
                tts_t0 = time.monotonic()
                self._metric_event(
                    "tts_started",
                    turn_id=turn_id,
                    text_chars=len(text or ""),
                    streaming=True,
                )
                self._pause_wake_word()
                self.log("Wake word detection PAUSED (speaking)")
                chunks = split_sentences(
                    text,
                    min_clause_chars=24 if self.streaming_clause_split else 100000,
                    max_chunk_chars=self.streaming_max_chars,
                )
                with self.tts_lock:
                    for chunk in chunks:
                        streamer.enqueue(chunk)
                    streamer.finish()
                    spoken, cancelled, timed_out = self._finish_tts_stream(
                        streamer,
                        turn_id,
                        cancel_event,
                        tts_t0,
                        allow_follow_up=allow_follow_up,
                    )
                return spoken

        # Legacy single-process path (kept for flag-off fallback and tests)
        self._cancel_follow_up_timer()
        self.set_state(State.SPEAKING)
        self.update_display("speaking", text)
        tts_t0 = time.monotonic()
        self._metric_event("tts_started", turn_id=turn_id, text_chars=len(text or ""))
        
        with self.tts_lock:
            self._pause_wake_word()
            try:
                # Mute wake word detection during TTS to prevent audio feedback loop
                self.log("Wake word detection PAUSED (speaking)")
                
                # Use 'speak' command (Piper TTS wrapper)
                subprocess.run(['speak', text], timeout=30)
                
                self.log("Finished speaking")
                self._metric_event(
                    "tts_completed",
                    turn_id=turn_id,
                    latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                    text_chars=len(text or ""),
                )
                
                # Add cooldown to prevent TTS audio from triggering wake word
                cooldown_seconds = 1.5  # Wait 1.5 seconds before accepting wake words
                self.tts_cooldown_until = time.time() + cooldown_seconds
                self.log(f"Wake word cooldown for {cooldown_seconds}s")
                
                # Return to wake listening only if this turn was not superseded
                if self._turn_is_current(turn_id):
                    if self.wake_word_enabled:
                        self.set_state(State.WAKE_LISTENING)
                    else:
                        self.set_state(State.IDLE)
                    self._end_turn("spoken", turn_id=turn_id)
                    self._schedule_follow_up(allow=allow_follow_up)
                
            except subprocess.TimeoutExpired:
                self.log("TTS timeout", "ERROR")
                self._metric_event(
                    "tts_failed",
                    turn_id=turn_id,
                    latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                    error_type="timeout",
                )
                if self._turn_is_current(turn_id):
                    self._end_turn("tts_timeout", turn_id=turn_id)
                    self.set_state(State.WAKE_LISTENING if self.wake_word_enabled else State.IDLE)
            except Exception as e:
                self.log(f"TTS failed: {e}", "ERROR")
                self._metric_event(
                    "tts_failed",
                    turn_id=turn_id,
                    latency_ms=round((time.monotonic() - tts_t0) * 1000.0, 2),
                    error_type=type(e).__name__,
                )
                if self._turn_is_current(turn_id):
                    self._end_turn("tts_error", turn_id=turn_id)
                    self.set_state(State.WAKE_LISTENING if self.wake_word_enabled else State.IDLE)
            finally:
                self._resume_wake_word()
                self.log("Wake word detection RESUMED")
    
    def capture_camera(self):
        """Capture image and describe it"""
        if self.config['camera']['enable'].lower() != 'true':
            self.log("Camera disabled in config", "WARN")
            return
        self._ensure_turn("camera")
        self._metric_event("camera_capture_started")
        
        # Ensure any active vision navigation releases the camera first
        self.cancel_vision_navigation(wait=True)
        
        self.set_state(State.CAMERA)
        self.update_display("camera", "📷 Capturing...")
        
        # Show Q&A message immediately
        self.update_qa_display(question="[Camera] Analyzing captured image...")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        image_path = os.path.join(CAMERA_DIR, f"capture_{timestamp}.jpg")
        
        try:
            # Capture image at vision_resolution (fast VLM prefill & fits 400x300 display)
            cam_w, cam_h = self.get_vision_resolution()
            captured_via_hub = False
            if (
                camera_hub is not None
                and self.config.getboolean('camera', 'hub_enabled', fallback=False)
            ):
                hub_ok, hub_meta = camera_hub.hub_capture_to_file(
                    image_path,
                    width=int(cam_w),
                    height=int(cam_h),
                    quality=85,
                    timeout=6.0,
                )
                if hub_ok:
                    captured_via_hub = True
                    self.log(
                        f"Captured image via camera hub: {image_path} "
                        f"(warm={hub_meta.get('warm')}, age_ms={hub_meta.get('age_ms')})"
                    )
                else:
                    self.log(
                        f"Camera hub capture unavailable ({hub_meta.get('error')}); falling back to rpicam-still",
                        "WARN",
                    )

            if not captured_via_hub:
                # Detect camera command (rpicam-still for new RPi OS, libcamera-still for old)
                camera_cmd = None
                if subprocess.run(['which', 'rpicam-still'], capture_output=True).returncode == 0:
                    camera_cmd = 'rpicam-still'
                elif subprocess.run(['which', 'libcamera-still'], capture_output=True).returncode == 0:
                    camera_cmd = 'libcamera-still'
                else:
                    self.log("Neither rpicam-still nor libcamera-still found!", "ERROR")
                    self._return_to_idle_state()
                    return
                with _camera_capture_context(timeout=8.0, wait_for_stream=6.0) as camera_ok:
                    if not camera_ok:
                        raise RuntimeError("Camera is busy")
                    rotation_180 = False
                    try:
                        rotation_180 = bool(
                            self.config.getboolean('camera', 'rotation_180', fallback=False)
                        )
                    except Exception:
                        rotation_180 = False
                    subprocess.run([
                        camera_cmd,
                        '-o', image_path,
                        '-t', '350',
                        '--width', cam_w,
                        '--height', cam_h,
                        '--rotation', '180' if rotation_180 else '0',
                        '--nopreview'
                    ], timeout=10, check=True)
                self.log(f"Captured image: {image_path}")
        
            # Atomically update symlink for QML display overlay & prune old captures
            try:
                tmp_link = f"{LATEST_PHOTO_LINK}.tmp.{os.getpid()}"
                if os.path.lexists(tmp_link):
                    os.remove(tmp_link)
                os.symlink(image_path, tmp_link)
                os.replace(tmp_link, LATEST_PHOTO_LINK)
                # Write trigger timestamp for QML to detect
                with open(PHOTO_TRIGGER_FILE, "w") as f:
                    f.write(f"{time.time()}\n")
                os.chmod(PHOTO_TRIGGER_FILE, 0o644)
                try:
                    from system_tools import _prune_camera_dir
                    _prune_camera_dir(CAMERA_DIR, keep=20, preserve_path=image_path)
                except Exception:
                    pass
                self.log("Created photo symlink for display overlay")
            except Exception as e:
                self.log(f"Failed to create photo symlink: {e}", "WARN")
            
            # Describe image with vision model
            self.describe_image(image_path)
            
        except subprocess.TimeoutExpired:
            self.log("Camera capture timeout", "ERROR")
            self.trigger_display_event("confused")
            self._return_to_idle_state()
        except Exception as e:
            self.log(f"Camera capture failed: {e}", "ERROR")
            self.trigger_display_event("confused")
            self._return_to_idle_state()
    
    def describe_image(self, image_path):
        """Use vision model to describe image"""
        turn_id = self._ensure_turn("vision")
        cancel_event = self._get_turn_cancel_event(turn_id)
        self.set_state(State.ANSWERING)
        self.update_display("answering", "Analyzing image...")
        
        # Concise prompt avoids mid-sentence truncation and keeps decode under 3s on RPi 5
        prompt = "Describe what you see in 1 short sentence (under 20 words)."
        description = None
        
        try:
            max_tokens = min(45, int(self.config['llm'].get('max_tokens', 60)))
            with self._filler_wait():
                response = self.ollama_chat(
                    [{'role': 'user', 'content': prompt, 'images': [image_path]}],
                    model_type='vision',
                    temperature=0.3,
                    num_predict=max_tokens,
                )
            if cancel_event.is_set() or not self._turn_is_current(turn_id):
                return
            description = response['message']['content'].strip()
            
            if description:
                description = self._sanitize_spoken_text(description)
                self.log(f"Image description: {description}")
                if (
                    world_state is not None
                    and self.config.getboolean('world_state', 'enabled', fallback=False)
                ):
                    try:
                        ws_max = self.config.getint('world_state', 'max_entries', fallback=20)
                        ws_ttl = self.config.getfloat('world_state', 'ttl_seconds', fallback=600.0)
                        world_state.record_scene(description, max_entries=ws_max, ttl_seconds=ws_ttl)
                    except Exception as e:
                        self.log(f"Failed to record scene to world_state: {e}", "WARN")
                # Update Q&A display with answer (question was already shown at capture time)
                self.update_qa_display(answer=description)
                self.speak_answer(description)
            else:
                self.log("No description generated", "WARN")
                self._return_to_idle_state()
                
        except Exception as e:
            self.log(f"Vision model failed: {e}", "ERROR")
            self.trigger_display_event("confused")
            self._return_to_idle_state()
    
    def wake_word_detected_handler(self, detected_model=None, score=None):
        """Called when wake word is detected by wake word thread"""
        current_time = time.time()

        # Check refractory period (prevent duplicate triggers)
        if (current_time - self.last_wake_word_time) < self.refractory_seconds:
            self.log("Wake word ignored - refractory period", "DEBUG")
            return

        self.log("🔔 Wake word detected!", "INFO")

        # Short atomic reservation under recording_lock (K1 button keeps priority).
        # Release recording_lock BEFORE set_state(), chime playback, and Silero VAD init
        # so K1/watchdog are never blocked and set_state() cannot deadlock.
        with self.recording_lock:
            if self.is_recording:
                if self.recording_source == 'k1_button':
                    self.log("Wake word ignored - K1 button recording active", "DEBUG")
                    return
                else:
                    self.log("Wake word ignored - already recording from wake word", "DEBUG")
                    return
            self.last_wake_word_time = current_time
            self.wake_detected_time = current_time
            turn_id = self._begin_turn("wake_word")

        self._metric_event(
            "wake_word_detected",
            turn_id=turn_id,
            model=detected_model,
            score=round(float(score), 4) if score is not None else None,
        )

        # Transition to WAKE_DETECTED and play wake chime outside recording_lock
        self.set_state(State.WAKE_DETECTED)
        self._play_wake_chime()
        self.update_display("wake_detected", "🔔 Listening for command...")
        self.update_qa_display(listening=True)

        # Initialize Silero VAD outside recording_lock
        vad_instance = None
        if SILERO_VAD_AVAILABLE:
            try:
                vad_instance = SileroVoiceActivityDetector()
                self.log("Silero VAD initialized")
            except Exception as e:
                self.log(f"Failed to init Silero VAD: {e}, using timer", "WARN")
        else:
            self.log("Silero VAD not available, using timer-based recording")

        with self._ring_lock:
            self.ring_buffer.clear()

        with self.recording_lock:
            # If K1 or emergency stop took over while the chime/VAD ran, bail cleanly.
            if (self.is_recording and self.recording_source == 'k1_button') or not self._turn_is_current(turn_id):
                self.log("Wake word superseded during chime/VAD init", "DEBUG")
                return
            self.silero_vad = vad_instance
            self._vad_remainder = b""
            self.vad_trigger_count = 0
            self.last_speech_time = time.time()
            self._last_speech_mono = None
            self.speech_started = False
            self.audio_buffer = []
            self.recording_start_time = time.time()
            self._listen_start_mono = time.monotonic()
            self.is_recording = True
            self.recording_source = 'wake_word'
            self._last_recording_source = 'wake_word'
            self.recording_duration = float(self.config['wake_word'].get('max_recording_time', 10))
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            self.current_audio_file = os.path.join(RECORDINGS_DIR, f"recording_{timestamp}.wav")
            vad_enabled = self.silero_vad is not None

        self.log("Ring buffer cleared, starting fresh recording")
        self.set_state(State.LISTENING)
        silence_threshold = float(self.config['wake_word'].get('silence_threshold', 0.8))
        self.log(f"Recording... (stop after {silence_threshold}s silence, max {self.recording_duration}s)")
        self._metric_event(
            "recording_started",
            turn_id=turn_id,
            source="wake_word",
            vad_enabled=vad_enabled,
            silence_threshold_s=silence_threshold,
            max_recording_s=self.recording_duration,
        )
    
    def _play_wake_chime(self):
        """Play wake feedback chime according to [conversation] wake_chime_mode."""
        feedback_sound = self.config['wake_word'].get('feedback_sound', '')
        if not feedback_sound or not os.path.exists(feedback_sound):
            return
        mode = self.wake_chime_mode
        if mode in ('off', 'none', 'disabled'):
            return
        try:
            if mode == 'async' and getattr(self, 'current_turn_id', None):
                # Start capture immediately; chime plays concurrently on the speaker.
                self._wake_chime_proc = subprocess.Popen(
                    ['aplay', '-q', feedback_sound],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.log("Playing wake feedback sound (async)")
            else:
                subprocess.run(['aplay', '-q', feedback_sound], timeout=2)
                self.log("Played wake feedback sound")
        except Exception as e:
            self.log(f"Failed to play feedback sound: {e}", "WARN")

    def _cleanup_recording(self, reason=""):
        """Clean up recording state without processing audio"""
        with self.recording_lock:
            self.is_recording = False
            self.recording_source = None
            self.audio_buffer = []
            self.silero_vad = None
            self._vad_remainder = b""
            self.wake_detected_time = None
            self.vad_trigger_count = 0
            self.last_speech_time = None
            self.speech_started = False
            self.recording_start_time = None
            self.current_audio_file = None
            self._last_speech_mono = None
            self._listen_start_mono = None
        
        self.log(f"Recording cleanup: {reason}")
        self._metric_event("recording_discarded", reason=str(reason or "cleanup")[:120])
        if getattr(self, '_last_recording_source', None) == 'follow_up':
            self._metric_event("follow_up_timeout")
        self._end_turn("discarded")
        self.update_qa_display(clear=True)
        
        # Add cooldown to prevent immediate re-triggering (feedback sound can trigger wake word)
        self.tts_cooldown_until = time.time() + 2.0
        self.log("Wake word cooldown for 2.0s after cleanup")
        
        if self.wake_word_enabled:
            self.set_state(State.WAKE_LISTENING)
        else:
            self.set_state(State.IDLE)
    
    def _stop_recording_safe(self):
        """Safely stop recording with error handling"""
        try:
            self.stop_recording()
        except Exception as e:
            self.log(f"Error in stop_recording: {e}", "ERROR")
            self._cleanup_recording(f"Error: {e}")
    
    @staticmethod
    def _close_wake_audio_stream(audio, stream):
        """Safely stop/close PyAudio stream and terminate PortAudio context."""
        if stream is not None:
            try:
                stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if audio is not None:
            try:
                audio.terminate()
            except Exception:
                pass

    @staticmethod
    def _find_input_device(audio):
        """Find best capture device: prefer USB input, then index 0, then first input."""
        try:
            count = int(audio.get_device_count())
        except Exception:
            count = 0
        fallback_zero = None
        fallback_any = None
        for idx in range(count):
            try:
                info = audio.get_device_info_by_index(idx)
            except Exception:
                continue
            if int(info.get("maxInputChannels", 0)) <= 0:
                continue
            name = str(info.get("name", ""))
            name_lower = name.lower()
            if any(tok in name_lower for tok in ("usb", "calisto", "plantronics", "poly", "p3200", "jabra", "anker", "speakerphone")):
                return idx, info
            if idx == 0 and fallback_zero is None:
                fallback_zero = (idx, info)
            if fallback_any is None:
                fallback_any = (idx, info)
        if fallback_zero is not None:
            return fallback_zero
        if fallback_any is not None:
            return fallback_any
        return None, None

    def _restore_usb_mic_mixer(self, device_name=""):
        """Best-effort restore of USB mic / conference speakerphone capture state."""
        match = re.search(r"hw:(\d+),", str(device_name or ""))
        card = match.group(1) if match else "0"
        for cmd in (
            ["amixer", "-c", card, "sset", "Mic", "30", "cap"],
            ["amixer", "-c", card, "sset", "Headset", "cap"],
        ):
            try:
                subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            except Exception:
                pass

    def _open_wake_audio_stream(self, native_rate=None, frames_per_buffer=None, restore_mixer=False):
        """Open a fresh PyAudio context and input stream, negotiating 16 kHz or 48 kHz capture."""
        audio = pyaudio.PyAudio()
        try:
            dev_idx, info = self._find_input_device(audio)
            if dev_idx is None:
                raise OSError("No audio capture device available")
            if restore_mixer:
                self._restore_usb_mic_mixer(info.get("name", ""))
            if native_rate is None:
                candidate_rates = [16000, 48000]
            else:
                req_rate = int(native_rate)
                candidate_rates = [req_rate] + [r for r in (16000, 48000) if r != req_rate]
            last_err = None
            for rate in candidate_rates:
                factor = max(1, rate // 16000)
                chunk = (
                    int(frames_per_buffer)
                    if (frames_per_buffer is not None and native_rate is not None and rate == int(native_rate))
                    else (1280 * factor)
                )
                try:
                    stream = audio.open(
                        format=pyaudio.paInt16,
                        channels=1,
                        rate=rate,
                        input=True,
                        input_device_index=dev_idx,
                        frames_per_buffer=chunk,
                    )
                    self._capture_rate = rate
                    self._capture_decimation = factor
                    self._capture_frames_per_buffer = chunk
                    return audio, stream, dev_idx, info
                except Exception as exc:
                    last_err = exc
            raise last_err if last_err is not None else OSError("Unable to open audio capture stream")
        except Exception:
            self._close_wake_audio_stream(audio, None)
            raise

    @staticmethod
    def _is_fatal_stream_error(err):
        msg = str(err or "").lower()
        return any(
            marker in msg
            for marker in (
                "stream closed",
                "-9988",
                "unanticipated host error",
                "-9999",
                "device unavailable",
                "-9985",
                "invalid device",
                "-9996",
                "no such device",
                "input/output error",
            )
        )

    def wake_word_loop(self):
        """Wake word detection thread - runs continuously with USB hot-plug recovery."""
        if not WAKE_WORD_AVAILABLE:
            self.log("Wake word detection not available (OpenWakeWord not installed)", "ERROR")
            return

        self.log("Starting wake word detection thread...")
        audio = None
        stream = None

        try:
            # Load wake word model
            model_path = self.config['wake_word']['model_path']
            if not os.path.exists(model_path):
                self.log(f"Wake word model not found: {model_path}", "ERROR")
                return

            threshold = float(self.config['wake_word'].get('threshold', 0.5))

            self.log(f"Loading wake word model from {model_path}")
            inference_fw = "onnx" if model_path.endswith(".onnx") else "tflite"
            try:
                oww_model = WakeWordModel(wakeword_models=[model_path], inference_framework=inference_fw)
            except TypeError:
                oww_model = WakeWordModel(wakeword_model_paths=[model_path])
            model_name = list(oww_model.models.keys())[0]
            self.log(f"Loaded wake word model: {model_name} (threshold: {threshold})")

            # Auto-negotiate native capture rate (16 kHz preferred for conference
            # speakerphones like Poly Calisto 3200; 48 kHz -> 16 kHz decimation fallback
            # for legacy USB audio adapters). Both deliver exact 80 ms chunks.
            REOPEN_MIN_BACKOFF = getattr(self, "_audio_reopen_min_backoff", 1.0)
            REOPEN_MAX_BACKOFF = getattr(self, "_audio_reopen_max_backoff", 5.0)

            self.wake_word_running = True

            def _reopen_stream(is_recovery=False):
                nonlocal audio, stream
                self._close_wake_audio_stream(audio, stream)
                audio = None
                stream = None
                if is_recovery:
                    with self._ring_lock:
                        self.ring_buffer.clear()
                    if self.is_recording:
                        self._cleanup_recording("USB audio input disconnected")
                backoff = REOPEN_MIN_BACKOFF
                attempts = 0
                last_log = 0.0
                while self.wake_word_running and not self.shutdown_event.is_set():
                    attempts += 1
                    try:
                        audio, stream, dev_idx, info = self._open_wake_audio_stream(
                            restore_mixer=is_recovery,
                        )
                        rate_desc = f"{self._capture_rate}Hz (decimation x{self._capture_decimation})"
                        if is_recovery:
                            self.log(
                                f"Recovered audio input stream on device {dev_idx}: {info['name']} "
                                f"@ {rate_desc} (after {attempts} attempt(s))"
                            )
                            self._metric_event(
                                "audio_stream_recovered",
                                device_index=dev_idx,
                                attempts=attempts,
                                capture_rate=self._capture_rate,
                            )
                        else:
                            self.log(f"Using audio device {dev_idx}: {info['name']} @ {rate_desc}")
                        return True
                    except Exception as open_err:
                        now_mono = time.monotonic()
                        if attempts == 1 or (now_mono - last_log) >= 30.0:
                            self.log(
                                f"Waiting for USB audio input device ({open_err}); "
                                f"retrying in {backoff:.1f}s...",
                                "WARN",
                            )
                            last_log = now_mono
                        if self.shutdown_event.wait(backoff):
                            return False
                        backoff = min(REOPEN_MAX_BACKOFF, backoff * 2.0)
                return False

            if not _reopen_stream(is_recovery=False):
                return

            self.log("Wake word detection active - say wake phrase to activate")
            self.set_state(State.WAKE_LISTENING)
            consecutive_read_errors = 0

            while self.wake_word_running and not self.shutdown_event.is_set():
                frames_per_buffer = getattr(self, "_capture_frames_per_buffer", 1280)
                decimation_factor = getattr(self, "_capture_decimation", 1)
                # Always read audio from stream (never pause - needed for buffering)
                try:
                    audio_data = stream.read(frames_per_buffer, exception_on_overflow=False)
                    consecutive_read_errors = 0
                except Exception as read_err:
                    if not self.wake_word_running or self.shutdown_event.is_set():
                        break
                    consecutive_read_errors += 1
                    if consecutive_read_errors >= 3 or self._is_fatal_stream_error(read_err):
                        self.log(
                            f"Audio input stream lost ({read_err}) - reopening PortAudio stream",
                            "WARN",
                        )
                        self._metric_event(
                            "audio_stream_lost",
                            consecutive_errors=consecutive_read_errors,
                        )
                        consecutive_read_errors = 0
                        if not _reopen_stream(is_recovery=True):
                            break
                    else:
                        self.log(f"Wake word audio read error: {read_err}", "ERROR")
                        time.sleep(0.1)
                    continue

                try:
                    audio_array = np.frombuffer(audio_data, dtype=np.int16)

                    # Native 16 kHz passes straight through; higher rates (e.g. 48 kHz) use filtered decimation
                    if decimation_factor > 1:
                        try:
                            audio_16k_raw = self._decimate_to_int16(audio_array, decimation_factor)
                        except Exception:
                            audio_16k_raw = audio_array[::decimation_factor]
                    else:
                        audio_16k_raw = audio_array
                    audio_16k = audio_16k_raw
                    
                    # Apply audio enhancement (noise suppression) if available
                    if self.audio_processor:
                        try:
                            enhanced = self.audio_processor.process(audio_16k_raw.tobytes())
                            audio_16k = np.frombuffer(enhanced, dtype=np.int16)
                        except Exception:
                            pass  # Use original if processing fails

                    # Always-listening stop controls while moving/exploring
                    if self.process_stop_controls(audio_16k):
                        continue

                    # Snapshot recording fields under recording_lock so concurrent cleanup/K1
                    # cannot race with audio_buffer/ring_buffer/recording_start_time reads.
                    with self.recording_lock:
                        is_rec = self.is_recording
                        rec_start = self.recording_start_time
                        rec_dur = self.recording_duration
                        rec_source = self.recording_source
                        wake_time = self.wake_detected_time
                        speech_started = self.speech_started
                        vad_obj = self.silero_vad
                        if is_rec:
                            self.audio_buffer.append(audio_data)

                    if not is_rec:
                        with self._ring_lock:
                            self.ring_buffer.append(audio_data)
                    else:
                        if rec_start is None:
                            continue
                        elapsed = time.time() - rec_start
                        
                        # Check wake/follow-up timeout when no speech has started yet
                        if not speech_started and wake_time:
                            time_since_wake = time.time() - wake_time
                            command_timeout = (
                                self.follow_up_timeout
                                if rec_source == 'follow_up'
                                else self.wake_command_timeout
                            )
                            if time_since_wake >= command_timeout:
                                reason = (
                                    "No follow-up speech detected"
                                    if rec_source == 'follow_up'
                                    else "No command detected"
                                )
                                self.log(f"No speech {command_timeout:.1f}s after wake/follow-up - timeout")
                                self._cleanup_recording(reason)
                                continue

                        # Hard wall-clock max enforced before VAD so a VAD error or
                        # stall can never leave the robot stuck in LISTENING forever.
                        if elapsed >= rec_dur:
                            self.log(f"Max recording time reached ({elapsed:.1f}s)")
                            silence_duration = time.time() - (self.last_speech_time or time.time())
                            if self._last_speech_mono is not None:
                                self._metric_event(
                                    "speech_end",
                                    speech_end_mono_ms=round(self._last_speech_mono * 1000.0, 3),
                                    reason="max_recording",
                                    silence_ms=round(silence_duration * 1000.0, 2),
                                )
                            self._stop_recording_safe()
                            continue
                        
                        # Silero VAD-based end-of-speech detection (with remainder carry-over
                        # so 256/1280 samples per 80ms frame are never dropped).
                        if vad_obj is not None:
                            try:
                                SILERO_CHUNK_BYTES = 512 * 2  # 512 int16 samples
                                vad_buf = self._vad_remainder + audio_16k.tobytes()
                                vad_threshold = 0.5  # probability threshold
                                
                                is_speech = False
                                offset = 0
                                while offset + SILERO_CHUNK_BYTES <= len(vad_buf):
                                    chunk = vad_buf[offset:offset + SILERO_CHUNK_BYTES]
                                    offset += SILERO_CHUNK_BYTES
                                    prob = vad_obj(chunk)
                                    if prob > vad_threshold:
                                        is_speech = True
                                self._vad_remainder = vad_buf[offset:]
                                
                                if is_speech:
                                    self.vad_trigger_count += 1
                                    if self.vad_trigger_count >= self.vad_trigger_level:
                                        if not self.speech_started:
                                            self.speech_started = True
                                            self.log("Speech detected, listening...")
                                        self.last_speech_time = time.time()
                                        self._last_speech_mono = time.monotonic()
                                else:
                                    self.vad_trigger_count = max(0, self.vad_trigger_count - 1)
                                
                                # Check silence threshold (only after speech started)
                                silence_threshold = float(self.config['wake_word'].get('silence_threshold', 0.8))
                                silence_duration = time.time() - (self.last_speech_time or time.time())
                                
                                if self.speech_started and silence_duration >= silence_threshold:
                                    self.log(f"End of speech detected ({silence_duration:.1f}s silence)")
                                    if self._last_speech_mono is not None:
                                        self._metric_event(
                                            "speech_end",
                                            speech_end_mono_ms=round(self._last_speech_mono * 1000.0, 3),
                                            silence_ms=round(silence_duration * 1000.0, 2),
                                        )
                                    self._stop_recording_safe()
                            except Exception as e:
                                self.log(f"VAD error: {e}", "ERROR")
                    
                    # Only do wake word detection if in WAKE_LISTENING state and not in cooldown
                    if self.state == State.WAKE_LISTENING and not self.wake_word_paused:
                        # Feed filtered 16kHz audio (1280 samples) to wake word model
                        prediction = oww_model.predict(audio_16k_raw)
                        
                        # Check TTS cooldown - still feed audio to model (to clear buffers)
                        # but ignore predictions during cooldown period
                        if time.time() < self.tts_cooldown_until:
                            # Still in cooldown, discard predictions to clear model buffers
                            continue
                        
                        # Check if wake word detected (check all predictions for threshold)
                        max_score = max(prediction.values()) if prediction else 0
                        if max_score > threshold:
                            # Wake word detected!
                            detected_model = max(prediction.items(), key=lambda x: x[1])[0]
                            self.log(f"WAKE WORD DETECTED! Model: {detected_model}, Score: {max_score:.3f}")
                            self.wake_word_detected_handler(detected_model=detected_model, score=max_score)
                            # No blocking wait - continue reading audio for recording
                            # The recording timer will auto-stop and process the audio
                
                except Exception as e:
                    self.log(f"Wake word detection error: {e}", "ERROR")
                    time.sleep(0.1)

        except Exception as e:
            self.log(f"Wake word thread failed: {e}", "ERROR")
            import traceback
            self.log(traceback.format_exc(), "ERROR")
        finally:
            self._close_wake_audio_stream(audio, stream)
            self.log("Wake word detection thread stopped")
    
    def _queue_announcement(self, text):
        """Queue a short system announcement through the standard TTS path."""
        text = " ".join(str(text or "").split()).strip()
        if not text:
            return "EMPTY"
        if len(text) > 300:
            text = text[:300]
        with self._announce_lock:
            if len(self._announce_queue) >= 4:
                return "BUSY"
            self._announce_queue.append(text)
            if not self._announce_running:
                self._announce_running = True
                worker = threading.Thread(
                    target=self._announce_worker, daemon=True, name="SystemAnnounceWorker"
                )
                worker.start()
                self._announce_thread = worker
        return "QUEUED"

    def _announce_worker(self):
        while True:
            with self._announce_lock:
                if not self._announce_queue:
                    self._announce_running = False
                    self._announce_thread = None
                    return
                text = self._announce_queue.popleft()
            try:
                # Never abort an active voice recording/listening capture
                wait_until = time.monotonic() + 5.0
                while (
                    not self.shutdown_event.is_set()
                    and time.monotonic() < wait_until
                    and (self.is_recording or self.state in (State.LISTENING, State.WAKE_DETECTED, State.FOLLOW_UP))
                ):
                    time.sleep(0.05)
                if self.shutdown_event.is_set():
                    return
                if self.is_recording or self.state in (State.LISTENING, State.WAKE_DETECTED, State.FOLLOW_UP):
                    self.speak_notification(text)
                else:
                    with self._processing_lock:
                        self.speak_answer(text, allow_follow_up=False)
            except Exception as e:
                self.log(f"System announcement failed: {type(e).__name__}", "WARN")

    def _power_prep(self):
        """Quietly cancel active work and stop motors before shutdown/reboot."""
        self.log("POWER_PREP received")
        try:
            self._cancel_current_turn("power_prep")
        except Exception:
            pass
        self.explore_active = False
        self._clear_pending_shutdown()
        try:
            self.cancel_vision_navigation(wait=False)
        except Exception:
            pass
        stop_ok = False
        try:
            from system_tools import motor_stop
            result = motor_stop()
            stop_ok = str(result).startswith("Motors stopped")
            if stop_ok:
                robot_ipc.update_motion_state(
                    "stopped", force=True, motion_file=MOTION_STATE_FILE, explore=False
                )
        except Exception as e:
            self.log(f"POWER_PREP motor stop error: {e}", "ERROR")
        try:
            self._stop_explore_worker("power_prep")
        except Exception:
            pass
        if self.is_recording:
            try:
                self._cleanup_recording("Power action")
            except Exception:
                pass
        try:
            self.update_qa_display(clear=True)
            self._return_to_idle_state()
        except Exception:
            pass
        self._reset_stop_listener()
        return "OK" if stop_ok else "STOP_FAILED"

    def _start_text_query(self, text):
        """Queue a typed assistant command through the normal router/TTS pipeline."""
        if not text:
            return "EMPTY"
        if len(text) > 500:
            return "TOO_LONG"
        if self.state not in (State.IDLE, State.WAKE_LISTENING):
            return f"BUSY: {self.state.value}"
        self._cancel_follow_up_timer()
        turn_id = self._begin_turn("text_query")
        self.set_state(State.TRANSCRIBING)
        self.update_display("transcribing", text[:120])
        self.log(f"TEXT_QUERY accepted (chars={len(text)})")

        def _worker():
            with self._processing_lock:
                try:
                    if not self._turn_is_current(turn_id):
                        return
                    try:
                        self.answer_question(text, turn_id=turn_id)
                    except TypeError:
                        self.answer_question(text)
                except Exception as e:
                    self.log(f"Text query worker error: {e}", "ERROR")
                    if self._turn_is_current(turn_id):
                        self.trigger_display_event("confused")
                        self._safe_return_to_idle(turn_id=turn_id)

        worker = threading.Thread(target=_worker, daemon=True, name="TextQueryWorker")
        self._processing_thread = worker
        worker.start()
        return "QUEUED"

    def handle_command(self, command):
        """Handle incoming socket commands"""
        if isinstance(command, str) and command.startswith("TEXT_QUERY:"):
            text = " ".join(command[len("TEXT_QUERY:"):].split()).strip()
            self.log(f"Received command: TEXT_QUERY (chars={len(text)})")
            return self._start_text_query(text)

        if isinstance(command, str) and command.startswith("ANNOUNCE:"):
            text = command[len("ANNOUNCE:"):].strip()
            self.log(f"Received command: ANNOUNCE (chars={len(text)})")
            return self._queue_announcement(text)

        if command == "POWER_PREP":
            self.log("Received command: POWER_PREP")
            return self._power_prep()

        self.log(f"Received command: {command}")
        
        if command == "START_RECORDING":
            # K1 doubles as an immediate emergency stop while the robot is moving.
            if self.is_motion_active():
                self.log("K1 pressed while moving - emergency stop instead of recording")
                self._k1_stop_lockout_until = time.monotonic() + 1.5
                self._emergency_stop("K1 while moving", async_speak=True)
                return "STOPPED"
            if time.monotonic() < getattr(self, "_k1_stop_lockout_until", 0.0):
                self.log("Ignoring START_RECORDING during K1 post-stop cooldown")
                return "STOPPED"
            # K1 barge-in: cancel active thinking/speaking/action then start listening
            if self.state in (State.TRANSCRIBING, State.ANSWERING, State.SPEAKING):
                self.log(f"K1 interrupting active state {self.state.value}")
                self._cancel_current_turn("k1_interrupt")
                with self._ring_lock:
                    self.ring_buffer.clear()
                self.update_qa_display(clear=True)
            # Manual trigger from K1 button (bypass wake word), or take over follow-up/wake recording.
            # Include stale LISTENING state without an active recording so K1 can recover it.
            if (self.state in (State.IDLE, State.WAKE_LISTENING, State.FOLLOW_UP, State.LISTENING)
                    or self.is_recording or self.state in (State.TRANSCRIBING, State.ANSWERING, State.SPEAKING)):
                self.start_recording()
        
        elif command == "STOP_RECORDING":
            if self.state in (State.LISTENING, State.FOLLOW_UP) or self.is_recording:
                self.stop_recording()

        elif command == "STOP_MOTION":
            self._emergency_stop("STOP_MOTION command", async_speak=True)
            return "OK"

        elif command == "EXPLORE":
            if self.state == State.IDLE or self.state == State.WAKE_LISTENING:
                self.current_question = "explore"
                return self._execute_motor_explore()
            return f"BUSY: {self.state.value}"
        
        elif command == "CAMERA_CAPTURE":
            if self.state == State.IDLE or self.state == State.WAKE_LISTENING:
                threading.Thread(
                    target=self.capture_camera, daemon=True, name="CameraCaptureWorker"
                ).start()
                return "QUEUED"
            return f"BUSY: {self.state.value}"
        
        elif command == "STATUS":
            return json.dumps({
                "state": self.state.value,
                "conversation_length": len(self.conversation_history),
                "wake_word_enabled": self.wake_word_enabled,
                "asr_backend": self.asr_engine.active_backend if self.asr_engine is not None else "vosk",
            })
        
        elif command == "RESET":
            self._clear_pending_shutdown()
            self._cancel_follow_up_timer()
            self._cancel_current_turn("reset")
            self.cancel_vision_navigation(wait=False)
            self.conversation_history = []
            self._last_web_sources = []
            self.log("Conversation history reset")
            if self.wake_word_enabled:
                self.set_state(State.WAKE_LISTENING)
            else:
                self.set_state(State.IDLE)
        
        return "OK"
    
    def socket_handler(self, conn):
        """Handle socket client connection"""
        try:
            data = conn.recv(4096).decode('utf-8').strip()
            if data:
                response = self.handle_command(data)
                conn.sendall((response or "OK").encode('utf-8'))
        except Exception as e:
            self.log(f"Socket handler error: {e}", "ERROR")
        finally:
            conn.close()
    
    def start_socket_server(self):
        """Start Unix socket server for commands"""
        # Remove existing socket if present
        os.makedirs(os.path.dirname(SOCKET_PATH) or ".", mode=0o755, exist_ok=True)
        if os.path.exists(SOCKET_PATH):
            os.remove(SOCKET_PATH)
        
        self.socket_server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket_server.bind(SOCKET_PATH)
        os.chmod(SOCKET_PATH, 0o660)
        self.socket_server.listen(5)
        
        self.log(f"Socket server listening on {SOCKET_PATH}")
        
        while True:
            try:
                conn, _ = self.socket_server.accept()
                # Handle in separate thread to not block
                thread = threading.Thread(target=self.socket_handler, args=(conn,))
                thread.daemon = True
                thread.start()
            except Exception as e:
                if self.socket_server:  # Only log if not shutting down
                    self.log(f"Socket server error: {e}", "ERROR")
                break
    
    def recording_watchdog(self):
        """Background thread to detect and fully recover from stuck recording states"""
        WATCHDOG_INTERVAL = 2  # Check every 2 seconds
        BASE_STUCK_THRESHOLD = 15.0  # max(15s, max_recording + 5s)
        INCONSISTENT_STATE_GRACE = 5.0
        
        # Wait up to 30s for wake word loop to finish cold boot model loading
        for _ in range(60):
            if self.wake_word_running or self.shutdown_event.is_set():
                break
            time.sleep(0.5)
        
        if not self.wake_word_running:
            self.log("Recording watchdog: wake word loop not started, exiting", "WARN")
            return
        
        self.log("Recording watchdog started")
        inconsistent_since = None
        
        while self.wake_word_running:
            time.sleep(WATCHDOG_INTERVAL)
            if not self.wake_word_running:
                break

            now = time.time()
            with self.recording_lock:
                is_recording = self.is_recording
                recording_source = self.recording_source
                recording_start = self.recording_start_time
                recording_duration = float(self.recording_duration or 10.0)
                state = self.state
                elapsed = (now - recording_start) if (is_recording and recording_start) else 0.0
            recovery_reason = None
            recovery_elapsed = None
            if is_recording and recording_start:
                inconsistent_since = None
                threshold = max(BASE_STUCK_THRESHOLD, recording_duration + 5.0)
                if elapsed > threshold:
                    recovery_reason = (
                        f"Recording stuck for {elapsed:.1f}s (source: {recording_source})"
                    )
                    recovery_elapsed = elapsed
            elif state in (State.LISTENING, State.WAKE_DETECTED, State.FOLLOW_UP):
                if inconsistent_since is None:
                    inconsistent_since = now
                elif now - inconsistent_since >= INCONSISTENT_STATE_GRACE:
                    recovery_reason = (
                        f"Stuck in {state.value} state without active recording"
                    )
                    recovery_elapsed = now - inconsistent_since
            else:
                inconsistent_since = None

            if recovery_reason:
                self.log(f"WATCHDOG: {recovery_reason} - forcing cleanup", "ERROR")
                self._metric_event(
                    "recording_watchdog_recovery",
                    reason=recovery_reason,
                    source=recording_source or "unknown",
                    state=state.value,
                    elapsed_ms=round((recovery_elapsed or 0.0) * 1000.0, 2),
                    was_recording=bool(is_recording),
                )
                self._cleanup_recording(recovery_reason)
                inconsistent_since = None
                continue
                        
            # Check if display is stuck showing listening indicator when not recording
            if not is_recording and state not in (State.LISTENING, State.WAKE_DETECTED, State.TRANSCRIBING, State.ANSWERING, State.SPEAKING):
                try:
                    # Read display file and check if it shows listening
                    if os.path.exists(QA_DISPLAY_FILE):
                        with open(QA_DISPLAY_FILE, 'r') as f:
                            content = f.read()
                        if 'LISTENING' in content:
                            self.log("WATCHDOG: Stale listening indicator detected - clearing", "WARN")
                            self.update_qa_display(clear=True)
                except Exception:
                    pass  # Don't log file read errors in watchdog
        
        self.log("Recording watchdog stopped")
    
    def cleanup(self):
        """Cleanup resources (idempotent; safe across signal + finally)."""
        with self._cleanup_lock:
            if self._cleaned_up:
                return
            self._cleaned_up = True
        self.log("Shutting down...")
        self.shutdown_event.set()
        self._cancel_follow_up_timer()
        self._cancel_current_turn("shutdown")
        explore_worker_thread = getattr(self, "_explore_worker_thread", None)
        if getattr(self, "_explore_worker_proc", None) is not None or (
            explore_worker_thread is not None and explore_worker_thread.is_alive()
        ):
            self._stop_explore_worker("shutdown")
            if (
                explore_worker_thread is not None
                and explore_worker_thread.is_alive()
                and explore_worker_thread is not threading.current_thread()
            ):
                explore_worker_thread.join(timeout=2.0)
        if getattr(self, '_wake_chime_proc', None) is not None:
            try:
                if self._wake_chime_proc.poll() is None:
                    self._wake_chime_proc.terminate()
            except Exception:
                pass
            self._wake_chime_proc = None
        
        # Stop any active filler playback or vision navigation loop
        if self.filler_player is not None:
            self.filler_player.stop_all()
        self.cancel_vision_navigation(wait=True)
        
        # Stop wake word thread
        if self.wake_word_thread:
            self.wake_word_running = False
            self.wake_word_thread.join(timeout=2)
        
        if self.recording_process:
            self.recording_process.terminate()
        
        if self.socket_server:
            self.socket_server.close()
        
        if os.path.exists(SOCKET_PATH):
            os.remove(SOCKET_PATH)
    
    def preload_local_model(self):
        """Ensure local inference backend is warm and ready in RAM after boot/start."""
        deadline = time.time() + 60.0
        if self.llm_backend == 'llamacpp':
            health_url = f"{self.llamacpp_url}/health"
            self.log(f"Waiting for local llama-server health: {health_url}")
            t0 = time.monotonic()
            while time.time() < deadline and not self.shutdown_event.is_set():
                try:
                    if self._http_session is not None:
                        r = self._http_session.get(health_url, timeout=2)
                        ok = r.status_code == 200
                    else:
                        import urllib.request
                        with urllib.request.urlopen(health_url, timeout=2) as r:
                            ok = r.status == 200
                    if ok:
                        dt = time.monotonic() - t0
                        self.log(f"Local llama-server ready in RAM ({dt:.2f}s)")
                        return
                except Exception:
                    pass
                if self.shutdown_event.wait(1.0):
                    return
            self.log("llama-server health wait timed out", "WARN")
            return

        if not OLLAMA_AVAILABLE:
            return
        model = self.config['llm']['text_model']
        self.log(f"Preloading local Ollama model in background: {model}")
        while time.time() < deadline and not self.shutdown_event.is_set():
            try:
                t0 = time.monotonic()
                self._call_ollama(ollama, model, [], {'num_ctx': self.llm_num_ctx})
                dt = time.monotonic() - t0
                self.log(f"Local Ollama model ready in RAM: {model} ({dt:.2f}s)")
                return
            except Exception as e:
                self.log(f"Waiting for Ollama preload ({model}): {e}", "DEBUG")
                if self.shutdown_event.wait(2.0):
                    return
        self.log(f"Ollama preload timed out for model: {model}", "WARN")

    def run(self):
        """Main run loop"""
        self.log("AI Chatbot service started")
        self.log("="*50)
        self.log("AI Chatbot Service Started")
        if self.asr_engine is not None:
            self.log(
                f"ASR: {self.asr_engine.active_backend} "
                f"(configured={self.asr_engine.configured_backend}, vosk_stop_grammar={VOSK_MODEL_PATH})"
            )
        else:
            self.log(f"ASR: VOSK (model: {VOSK_MODEL_PATH})")
        self.log(f"LLM Backend: {self.llm_backend}")
        if self.llm_backend == 'llamacpp':
            self.log(f"Local llama-server: {self.llamacpp_url} (model={self.llamacpp_model})")
        else:
            self.log(f"Text LLM: {self.config['llm']['text_model']} (local Ollama)")
            self.log(f"Vision LLM: {self.config['llm']['vision_model']} (local Ollama)")
        if self.use_network_ollama:
            self.log(f"Network Ollama Override: {self.config['ollama']['ollama_host']} (with local fallback)")
        
        # Preload local model into RAM so first voice request after boot has no cold-load delay
        if not self.use_network_ollama:
            threading.Thread(target=self.preload_local_model, daemon=True, name="OllamaPreload").start()
        
        # Pre-cache filler WAV clips to disk on startup (never synthesized during active inference)
        if self.filler_player is not None:
            self.filler_player.precache_async()

        # Start on-demand visual clearance worker manager (spawns only during explore_mode)
        if self._visual_explore_enabled():
            self._explore_worker_thread = threading.Thread(
                target=self._explore_worker_manager_loop,
                daemon=True,
                name="ExploreVisionManager",
            )
            self._explore_worker_thread.start()
        
        # Start wake word detection if enabled
        if self.wake_word_enabled and WAKE_WORD_AVAILABLE:
            self.log("Wake word detection ENABLED")
            self.log(f"Model: {self.config['wake_word']['model_path']}")
            self.wake_word_thread = threading.Thread(target=self.wake_word_loop, daemon=True)
            self.wake_word_thread.start()
            
            # Start recording watchdog thread for stuck state recovery
            self.watchdog_thread = threading.Thread(target=self.recording_watchdog, daemon=True)
            self.watchdog_thread.start()
        else:
            if not WAKE_WORD_AVAILABLE:
                self.log("Wake word detection disabled (OpenWakeWord not installed)", "WARN")
            else:
                self.log("Wake word detection disabled (enable in config.ini)")
        
        # Setup signal handlers (avoid taking locks or running full cleanup inside signal context)
        def _signal_stop(signum, frame):
            self.shutdown_event.set()
            self.wake_word_running = False
            sock = self.socket_server
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

        signal.signal(signal.SIGTERM, _signal_stop)
        signal.signal(signal.SIGINT, _signal_stop)
        
        try:
            self.start_socket_server()
        except KeyboardInterrupt:
            pass
        finally:
            self.cleanup()

if __name__ == "__main__":
    bot = AIChatBot()
    bot.run()
