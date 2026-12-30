"""Unit tests for python/stop_control.py (stop phrases and double-clap detector)."""

import array
import math

from stop_control import ClapDetector, contains_stop_phrase, parse_stop_phrases


def test_parse_stop_phrases_pipe_comma_newline():
    assert parse_stop_phrases("stop | halt, cancel\nstop now") == ["stop", "halt", "cancel", "stop now"]
    assert parse_stop_phrases("") == [
        "stop",
        "stop now",
        "stop moving",
        "cancel",
        "cancel search",
        "cancel exploring",
    ]


def test_contains_stop_phrase_word_boundaries():
    phrases = parse_stop_phrases("stop | stop moving | halt | cancel")
    assert contains_stop_phrase("stop", phrases)
    assert contains_stop_phrase("Please STOP now!", phrases)
    assert contains_stop_phrase("robot stop moving", phrases)
    assert contains_stop_phrase("cancel", phrases)
    assert not contains_stop_phrase("stopwatch", phrases)
    assert not contains_stop_phrase("nonstop buzz", phrases)
    assert not contains_stop_phrase("hello there", phrases)


def _frame(amplitude, length=1280, alternating=False):
    if alternating:
        return [amplitude if i % 2 == 0 else -amplitude for i in range(length)]
    return [amplitude] * length


def test_clap_detector_requires_two_claps_and_respects_gap():
    detector = ClapDetector(
        enabled=True,
        min_rms=800,
        noise_factor=6.0,
        rise_factor=2.0,
        high_ratio_min=0.45,
        min_gap_ms=120,
        max_gap_ms=700,
        cooldown_ms=1500,
    )
    quiet = _frame(2, alternating=True)
    clap = _frame(5000, alternating=True)

    # Warm-up + first clap
    assert detector.process(quiet, now=0.00) is False
    assert detector.process(quiet, now=0.08) is False
    assert detector.process(clap, now=0.16) is False
    assert detector.process(quiet, now=0.24) is False

    # Second clap within the window triggers
    assert detector.process(clap, now=0.34) is True
    assert detector.process(quiet, now=0.42) is False

    # Cooldown blocks immediate repeat pair
    assert detector.process(clap, now=0.50) is False
    assert detector.process(quiet, now=0.58) is False
    assert detector.process(clap, now=0.68) is False
    assert detector.process(quiet, now=0.76) is False
    assert detector.process(clap, now=0.86) is False


def test_clap_detector_rejects_single_clap_speech_tone_and_wide_gap():
    detector = ClapDetector(enabled=True, min_rms=800, high_ratio_min=0.45)
    quiet = _frame(2, alternating=True)
    clap = _frame(5000, alternating=True)
    # Low-frequency speech-like tone has a low high-frequency ratio
    tone = [int(3000 * math.sin(2 * math.pi * 200 * i / 16000)) for i in range(1280)]

    assert detector.process(quiet, now=0.00) is False
    assert detector.process(clap, now=0.16) is False
    assert detector.process(quiet, now=0.24) is False
    # Single clap does not trigger
    assert detector.process(quiet, now=0.40) is False
    # Speech-like tone is ignored
    assert detector.process(tone, now=0.48) is False
    assert detector.process(quiet, now=0.56) is False
    # Two claps too far apart do not trigger
    assert detector.process(quiet, now=0.90) is False
    assert detector.process(clap, now=0.98) is False


def test_clap_detector_can_be_disabled():
    detector = ClapDetector(enabled=False, min_rms=800)
    quiet = _frame(2, alternating=True)
    clap = _frame(5000, alternating=True)
    detector.process(quiet, now=0.0)
    assert detector.process(clap, now=0.16) is False
    detector.process(quiet, now=0.24)
    assert detector.process(clap, now=0.34) is False


def test_voice_stop_requires_two_consecutive_partials_or_final(chatbot_module, monkeypatch):
    import threading

    bot = chatbot_module.AIChatBot.__new__(chatbot_module.AIChatBot)
    bot.voice_stop_enabled = True
    bot.clap_stop_enabled = False
    bot.clap_detector = None
    bot.stop_phrases = ["stop", "cancel"]
    bot._wake_pause_lock = threading.Lock()
    bot._wake_pause_count = 0
    bot.is_recording = False
    bot.tts_cooldown_until = 0.0
    bot._stop_listener_cooldown_until = 0.0
    bot._stop_listener_active = False
    bot._stop_voice_recognizer = None
    bot._stop_partial_hits = 0
    monkeypatch.setattr(bot, "is_motion_active", lambda: True)
    triggered = []
    monkeypatch.setattr(bot, "_trigger_stop_control", lambda reason: triggered.append(reason) or True)

    class FakeRec:
        def __init__(self, steps):
            self._steps = iter(steps)
            self._cur = (False, "")

        def AcceptWaveform(self, _data):
            self._cur = next(self._steps)
            return self._cur[0]

        def Result(self):
            return f'{{"text": "{self._cur[1]}"}}'

        def PartialResult(self):
            return f'{{"partial": "{self._cur[1]}"}}'

    # Single noisy partial followed by clear does NOT trigger; 2 consecutive partials DO trigger.
    rec = FakeRec([(False, "stop"), (False, ""), (False, "stop"), (False, "stop")])
    monkeypatch.setattr(bot, "_create_stop_recognizer", lambda: rec)

    assert bot.process_stop_controls(b"\x00\x00") is False
    assert triggered == []
    assert bot.process_stop_controls(b"\x00\x00") is False
    assert bot.process_stop_controls(b"\x00\x00") is False
    assert bot.process_stop_controls(b"\x00\x00") is True
    assert triggered == ["voice phrase 'stop'"]

    # Finalized utterance triggers immediately on 1 frame.
    triggered.clear()
    bot._stop_voice_recognizer = FakeRec([(True, "cancel")])
    assert bot.process_stop_controls(b"\x00\x00") is True
    assert triggered == ["voice phrase 'cancel'"]


def test_explore_pause_keeps_motion_active_stop_listener_and_k1_emergency_stop(
    chatbot_module, monkeypatch
):
    """Externally started explore (explore_active=False) paused mid-avoidance must stay motion-active."""
    import threading

    bot = chatbot_module.AIChatBot.__new__(chatbot_module.AIChatBot)
    bot.voice_stop_enabled = True
    bot.clap_stop_enabled = True
    bot.clap_detector = ClapDetector(enabled=True, min_rms=800)
    bot.stop_phrases = ["stop", "cancel"]
    bot._wake_pause_lock = threading.Lock()
    bot._wake_pause_count = 0
    bot.is_recording = False
    bot.tts_cooldown_until = 0.0
    bot._stop_listener_cooldown_until = 0.0
    bot._stop_listener_active = False
    bot._stop_voice_recognizer = None
    bot._stop_partial_hits = 0
    bot.explore_active = False  # Android/direct motor explore bypasses ai-chatbot._execute_motor_explore
    bot.vision_nav_lock = threading.Lock()
    bot.vision_nav_thread = None
    bot.state = chatbot_module.State.WAKE_LISTENING
    bot._k1_stop_lockout_until = 0.0
    bot.log = lambda *a, **k: None

    motion_state = {"action": "exploring", "explore": True}
    monkeypatch.setattr(chatbot_module.robot_ipc, "read_motion_state", lambda _p=None: dict(motion_state))

    rec_creations = []

    class QuietRec:
        def AcceptWaveform(self, _data):
            return False

        def PartialResult(self):
            return '{"partial": ""}'

    def create_rec():
        rec = QuietRec()
        rec_creations.append(rec)
        return rec

    monkeypatch.setattr(bot, "_create_stop_recognizer", create_rec)
    reset_calls = []
    orig_reset = bot.clap_detector.reset

    def tracked_reset():
        reset_calls.append(1)
        return orig_reset()

    monkeypatch.setattr(bot.clap_detector, "reset", tracked_reset)

    quiet = array.array("h", _frame(2, alternating=True))
    # Active exploring tick initializes recognizer once and resets clap detector once on activation
    assert bot.is_motion_active() is True
    assert bot.process_stop_controls(quiet) is False
    assert len(rec_creations) == 1
    assert len(reset_calls) == 1

    # Simulate avoidance pause: action="stopped" while explore=True (externally started)
    motion_state["action"] = "stopped"
    assert bot.is_motion_active() is True
    assert bot.process_stop_controls(quiet) is False
    # Resume moving again -> must NOT have reset clap detector or rebuilt VOSK grammar
    motion_state["action"] = "moving_backward"
    assert bot.process_stop_controls(quiet) is False
    assert len(rec_creations) == 1
    assert len(reset_calls) == 1

    # K1 START_RECORDING during the explore pause must trigger _emergency_stop, not start_recording
    motion_state["action"] = "stopped"
    estop_calls = []
    rec_started = []
    monkeypatch.setattr(
        bot,
        "_emergency_stop",
        lambda reason="", async_speak=False: estop_calls.append((reason, async_speak)),
    )
    monkeypatch.setattr(bot, "start_recording", lambda: rec_started.append(True))

    assert bot.handle_command("START_RECORDING") == "STOPPED"
    assert estop_calls == [("K1 while moving", True)]
    assert rec_started == []

    # Once explore also ends (action="stopped", explore=False), motion is inactive
    motion_state["explore"] = False
    assert bot.is_motion_active() is False
