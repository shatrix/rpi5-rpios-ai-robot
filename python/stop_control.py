#!/usr/bin/env python3
"""
Stop-control helpers for Shatrox AI Robot.

Provides a lightweight voice phrase matcher and an adaptive double-clap
detector. Both operate on the existing 16 kHz mono audio frames in
ai-chatbot.py and are only active while the robot is moving.
"""

import math
import re
import time


DEFAULT_STOP_PHRASES = [
    "stop",
    "stop now",
    "stop moving",
    "halt",
    "cancel",
    "cancel search",
    "cancel exploring",
]


def parse_stop_phrases(raw_value):
    """Parse pipe-, comma-, or newline-delimited stop phrases into a clean list."""
    if not raw_value:
        return list(DEFAULT_STOP_PHRASES)
    if isinstance(raw_value, (list, tuple)):
        items = [str(p) for p in raw_value]
    else:
        normalized = str(raw_value).replace("\n", "|").replace(",", "|")
        items = [part.strip() for part in normalized.split("|")]
    phrases = [p for p in items if p]
    return phrases or list(DEFAULT_STOP_PHRASES)


def _normalize_text(text):
    normalized = re.sub(r"[^a-z0-9\s']+", " ", str(text or "").lower())
    return re.sub(r"\s+", " ", normalized).strip()


def contains_stop_phrase(text, phrases=None):
    """Return True when normalized text contains a configured stop phrase as words."""
    normalized = _normalize_text(text)
    if not normalized:
        return False
    for phrase in (phrases or DEFAULT_STOP_PHRASES):
        p = _normalize_text(phrase)
        if not p:
            continue
        if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", normalized):
            return True
    return False


class ClapDetector:
    """Adaptive double-clap detector operating on one audio frame per call."""

    def __init__(
        self,
        enabled=True,
        min_rms=800.0,
        noise_factor=6.0,
        rise_factor=2.0,
        high_ratio_min=0.45,
        min_gap_ms=120,
        max_gap_ms=700,
        cooldown_ms=1500,
        initial_noise_floor=20.0,
    ):
        self.enabled = bool(enabled)
        self.min_rms = max(1.0, float(min_rms))
        self.noise_factor = max(1.0, float(noise_factor))
        self.rise_factor = max(1.0, float(rise_factor))
        self.high_ratio_min = max(0.0, float(high_ratio_min))
        self.min_gap_ms = max(1, int(min_gap_ms))
        self.max_gap_ms = max(self.min_gap_ms, int(max_gap_ms))
        self.cooldown_ms = max(0, int(cooldown_ms))
        self.initial_noise_floor = max(0.0, float(initial_noise_floor))
        self.reset()

    def reset(self):
        """Reset detector timing and adaptive state."""
        self._noise_floor = self.initial_noise_floor
        self._prev_rms = 0.0
        self._has_prev = False
        self._first_clap_ts = None
        self._last_trigger_ts = 0.0

    def _frame_stats(self, samples):
        n = len(samples)
        if n < 2:
            return 0.0, 0.0
        total = 0.0
        diff_total = 0.0
        prev = None
        for sample in samples:
            value = float(sample)
            total += value * value
            if prev is not None:
                delta = value - prev
                diff_total += delta * delta
            prev = value
        rms = math.sqrt(total / n)
        high_rms = math.sqrt(diff_total / (n - 1))
        return rms, high_rms

    def process(self, samples, now=None):
        """Process one frame of samples; return True on a confirmed double clap."""
        if not self.enabled:
            return False
        stats = self._frame_stats(samples)
        if stats is None:
            return False
        rms, high_rms = stats
        if now is None:
            now = time.monotonic()

        threshold = max(self.min_rms, self._noise_floor * self.noise_factor)
        high_ratio = high_rms / max(rms, 1.0)

        if not self._has_prev:
            # Warm up from the first frame without treating it as a clap onset.
            self._has_prev = True
            self._prev_rms = rms
            self._noise_floor = 0.95 * self._noise_floor + 0.05 * min(rms, threshold)
            return False

        is_clap = (
            rms >= threshold
            and rms >= self._prev_rms * self.rise_factor
            and high_ratio >= self.high_ratio_min
        )
        self._prev_rms = rms

        if not is_clap:
            if rms < threshold:
                self._noise_floor = 0.95 * self._noise_floor + 0.05 * rms
            return False

        if self._last_trigger_ts and (now - self._last_trigger_ts) * 1000.0 < self.cooldown_ms:
            return False

        first = self._first_clap_ts
        if first is None or (now - first) * 1000.0 > self.max_gap_ms:
            self._first_clap_ts = now
            return False

        gap_ms = (now - first) * 1000.0
        if gap_ms >= self.min_gap_ms:
            self._first_clap_ts = None
            self._last_trigger_ts = now
            return True
        return False
