"""Unit tests for python/stop_control.py (stop phrases and double-clap detector)."""

import math

from stop_control import ClapDetector, contains_stop_phrase, parse_stop_phrases


def test_parse_stop_phrases_pipe_comma_newline():
    assert parse_stop_phrases("stop | halt, cancel\nstop now") == ["stop", "halt", "cancel", "stop now"]
    assert parse_stop_phrases("") == [
        "stop",
        "stop now",
        "stop moving",
        "halt",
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
