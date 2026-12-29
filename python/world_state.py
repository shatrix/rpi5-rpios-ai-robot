#!/usr/bin/env python3
"""
Phase A3 Rolling Spatial & Episodic World-State Memory.

Stores recent visual observations, scene descriptions, searches, and obstacle
events in tmpfs (/run/ai-robot/world_state.json) using cross-process flocked
read-modify-write atomic JSON updates via robot_ipc. Zero disk telemetry
writes, bounded ring buffer, TTL expiry, deterministic live surroundings /
obstacle / general recall answers, and strict spatial-recall gating so normal
chat prompts stay token-neutral.
"""

import configparser
import fcntl
import json
import os
import re
import time

import robot_ipc

DEFAULT_CONFIG_PATH = "/etc/ai-chatbot/config.ini"
DEFAULT_MAX_ENTRIES = 20
DEFAULT_TTL_SECONDS = 600.0
DEFAULT_COALESCE_SECONDS = 5.0
OBSTACLE_COALESCE_SECONDS = 30.0
MAX_PROMPT_CHARS = 360

_SURROUNDINGS_PATTERNS = (
    re.compile(r"\bwhat(?:'s|\s+is|\s+are)\s+(?:around|near|nearby|in\s+front\s+of|next\s+to|beside)\s+(?:you|here)\b", re.I),
    re.compile(r"\bwhat(?:'s|\s+is)\s+around\b", re.I),
    re.compile(r"\bdescribe\s+(?:your\s+)?surroundings\b", re.I),
    re.compile(r"\banything\s+(?:around|near)\s+you\b", re.I),
)

_OBSTACLE_RECALL_PATTERNS = (
    re.compile(r"\bwhat\s+(?:blocked|stopped|hit|was\s+blocking)\s+you\b", re.I),
    re.compile(r"\b(?:why\s+did\s+you\s+stop|last\s+obstacle|recent\s+obstacle)\b", re.I),
)

_GENERAL_RECALL_PATTERNS = (
    re.compile(r"\bwhat\s+(?:did\s+you|have\s+you)\s+(?:see|seen|spot|spotted|notice|noticed|find|found)(?:\s+(?:earlier|before|recently|just\s+now|last))?\s*[?.!]*$", re.I),
    re.compile(r"\bwhat\s+do\s+you\s+(?:remember|recall)\s+seeing\b", re.I),
    re.compile(r"\b(?:last|recent)\s+(?:observation|observations|thing\s+you\s+saw|scene)\b", re.I),
)

_SPECIFIC_RECALL_PATTERNS = (
    re.compile(r"\b(?:did|do|have)\s+you\s+(?:see|seen|spot|spotted|notice|noticed|find|found)\b", re.I),
    re.compile(r"\bwhat\s+(?:was|is)\s+(?:behind|in\s+front\s+of|next\s+to)\s+you\b", re.I),
    re.compile(r"\b(?:where\s+(?:is|was|did\s+you\s+see)\s+(?:my|the|a|an)\s+\w+)\b", re.I),
    re.compile(r"\b(?:remember|recall)\s+(?:seeing|what\s+you\s+saw|any)\b", re.I),
)

# Media/abstract nouns that indicate general chat rather than robot camera recall
# (e.g. "did you see the game?", "have you seen that movie?").
_NON_SPATIAL_SEE_GUARD_RE = re.compile(
    r"\b(?:game|match|movie|film|show|episode|series|video|trailer|news|headline|"
    r"weather|score|goal|race|fight|concert|meme|post|tweet|article|story|forecast|"
    r"eclipse|documentary|commercial|clip|song|album)\b",
    re.I,
)
_EXPLICIT_ROOM_CUE_RE = re.compile(
    r"\b(?:here|around|room|earlier|before|camera|behind|front|left|right|desk|floor|table|couch)\b",
    re.I,
)


def is_enabled(config_path=DEFAULT_CONFIG_PATH, default=False):
    """Return True if [world_state] enabled is true in config_path."""
    if not config_path or not os.path.exists(config_path):
        return bool(default)
    cfg = configparser.ConfigParser()
    try:
        cfg.read(config_path)
        return cfg.getboolean("world_state", "enabled", fallback=bool(default))
    except Exception:
        return bool(default)


def _world_state_path(path=None):
    return path or os.path.join(robot_ipc.RUNTIME_DIR, "world_state.json")


def _clean_text(value, max_len=160):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > max_len:
        return text[: max_len - 3].rstrip() + "..."
    return text


def _format_age(seconds):
    sec = max(0, int(round(seconds)))
    if sec < 5:
        return "just now"
    if sec < 60:
        return f"{sec}s ago"
    mins = sec // 60
    if mins < 60:
        return f"{mins}m ago"
    hours = mins // 60
    return f"{hours}h ago"


def classify_spatial_query(text):
    """Classify a spatial awareness/recall question, or return None for normal chat."""
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    if not cleaned:
        return None
    if any(pat.search(cleaned) for pat in _SURROUNDINGS_PATTERNS):
        return "surroundings"
    if any(pat.search(cleaned) for pat in _OBSTACLE_RECALL_PATTERNS):
        return "obstacle"
    if any(pat.search(cleaned) for pat in _GENERAL_RECALL_PATTERNS):
        return "recall_general"
    if any(pat.search(cleaned) for pat in _SPECIFIC_RECALL_PATTERNS):
        if _NON_SPATIAL_SEE_GUARD_RE.search(cleaned) and not _EXPLICIT_ROOM_CUE_RE.search(cleaned):
            return None
        return "recall_specific"
    return None


def is_spatial_recall_question(text):
    """Return True only for spatial/room-memory questions (keeps normal chat untouched)."""
    return classify_spatial_query(text) is not None


def _default_world_state():
    return {
        "version": 1,
        "updated_ts": 0.0,
        "entries": [],
        "last_scene": None,
        "last_obstacle": None,
    }


def _load_unlocked(target, ttl_seconds, now_ts):
    default = _default_world_state()
    if not os.path.exists(target):
        return default
    try:
        with open(target, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            return default
    except Exception:
        return default

    cutoff = now_ts - max(1.0, float(ttl_seconds))
    entries = []
    for item in data.get("entries") or []:
        if isinstance(item, dict) and float(item.get("ts") or 0.0) >= cutoff:
            entries.append(item)

    last_scene = data.get("last_scene")
    if not isinstance(last_scene, dict) or float(last_scene.get("ts") or 0.0) < cutoff:
        last_scene = None

    last_obstacle = data.get("last_obstacle")
    if not isinstance(last_obstacle, dict) or float(last_obstacle.get("ts") or 0.0) < cutoff:
        last_obstacle = None

    return {
        "version": 1,
        "updated_ts": float(data.get("updated_ts") or 0.0),
        "entries": entries,
        "last_scene": last_scene,
        "last_obstacle": last_obstacle,
    }


def load_world_state(path=None, ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
    """Read and TTL-prune world_state.json; returns a clean default dict if missing."""
    now_ts = time.time() if now is None else float(now)
    return _load_unlocked(_world_state_path(path), ttl_seconds=ttl_seconds, now_ts=now_ts)


def _update_world_state(mutator, path=None, ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
    """Cross-process flocked load -> mutate -> atomic-write transaction."""
    now_ts = time.time() if now is None else float(now)
    target = _world_state_path(path)
    parent = os.path.dirname(target) or "."
    try:
        os.makedirs(parent, mode=0o755, exist_ok=True)
        lock_path = f"{target}.lock"
        with open(lock_path, "a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            try:
                state = _load_unlocked(target, ttl_seconds=ttl_seconds, now_ts=now_ts)
                mutator(state, now_ts)
                robot_ipc._atomic_write_json_unlocked(target, state, mode=0o644)
                return True
            finally:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        return False


def _coalesce_append(entries, entry, now_ts, coalesce_window):
    for idx in range(len(entries) - 1, -1, -1):
        prev = entries[idx]
        if (now_ts - float(prev.get("ts") or 0.0)) > coalesce_window:
            break
        if (
            prev.get("kind") == entry["kind"]
            and prev.get("label") == entry["label"]
            and prev.get("side") == entry["side"]
        ):
            entries[idx] = entry
            return
    entries.append(entry)


def record_entry(
    kind,
    label,
    side="unknown",
    confidence=None,
    approx_distance_cm=None,
    summary="",
    path=None,
    max_entries=DEFAULT_MAX_ENTRIES,
    ttl_seconds=DEFAULT_TTL_SECONDS,
    now=None,
):
    """Atomically append or coalesce one observation entry into world_state.json."""
    clean_kind = _clean_text(kind, 24).lower() or "object"
    clean_label = _clean_text(label, 64).lower()
    clean_side = _clean_text(side, 24).lower() or "unknown"
    clean_summary = _clean_text(summary, 160)
    limit = max(1, int(max_entries))
    coalesce_window = OBSTACLE_COALESCE_SECONDS if clean_kind == "obstacle" else DEFAULT_COALESCE_SECONDS

    def _mutate(state, now_ts):
        entry = {
            "ts": round(now_ts, 3),
            "kind": clean_kind,
            "label": clean_label,
            "side": clean_side,
            "confidence": round(float(confidence), 3) if confidence is not None else None,
            "approx_distance_cm": round(float(approx_distance_cm), 1) if approx_distance_cm is not None else None,
            "summary": clean_summary,
        }
        entries = state["entries"]
        _coalesce_append(entries, entry, now_ts, coalesce_window)
        if len(entries) > limit:
            entries = entries[-limit:]
        state["entries"] = entries
        state["updated_ts"] = round(now_ts, 3)
        if clean_kind == "scene" and clean_summary:
            state["last_scene"] = {"ts": round(now_ts, 3), "summary": clean_summary}
        elif clean_kind == "obstacle":
            state["last_obstacle"] = {
                "ts": round(now_ts, 3),
                "side": clean_side,
                "distance_cm": entry["approx_distance_cm"],
            }

    return _update_world_state(_mutate, path=path, ttl_seconds=ttl_seconds, now=now)


def record_detections(
    detections,
    approx_distance_cm=None,
    path=None,
    max_entries=DEFAULT_MAX_ENTRIES,
    ttl_seconds=DEFAULT_TTL_SECONDS,
    now=None,
):
    """Atomically record top detections from FastDetector into world_state.json."""
    if not detections:
        return False
    limit = max(1, int(max_entries))
    ordered = sorted(detections, key=lambda d: d.confidence, reverse=True)

    def _mutate(state, now_ts):
        entries = state["entries"]
        seen = set()
        for det in ordered:
            key = (det.label, det.side)
            if key in seen:
                continue
            seen.add(key)
            entry = {
                "ts": round(now_ts, 3),
                "kind": "object",
                "label": _clean_text(det.label, 64).lower(),
                "side": det.side,
                "confidence": round(float(det.confidence), 3),
                "approx_distance_cm": (
                    round(float(approx_distance_cm), 1)
                    if approx_distance_cm is not None and det.side == "center"
                    else None
                ),
                "summary": "",
            }
            _coalesce_append(entries, entry, now_ts, DEFAULT_COALESCE_SECONDS)
            if len(seen) >= 5:
                break
        if len(entries) > limit:
            entries = entries[-limit:]
        state["entries"] = entries
        state["updated_ts"] = round(now_ts, 3)

    return _update_world_state(_mutate, path=path, ttl_seconds=ttl_seconds, now=now)


def record_scene(summary, path=None, max_entries=DEFAULT_MAX_ENTRIES, ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
    clean = _clean_text(summary, 160)
    if not clean:
        return False
    return record_entry(
        kind="scene",
        label="scene",
        side="front",
        summary=clean,
        path=path,
        max_entries=max_entries,
        ttl_seconds=ttl_seconds,
        now=now,
    )


def record_obstacle(side, distance_cm=None, path=None, max_entries=DEFAULT_MAX_ENTRIES, ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
    return record_entry(
        kind="obstacle",
        label="obstacle",
        side=side or "front",
        approx_distance_cm=distance_cm,
        path=path,
        max_entries=max_entries,
        ttl_seconds=ttl_seconds,
        now=now,
    )


def format_prompt_context(path=None, ttl_seconds=DEFAULT_TTL_SECONDS, max_chars=MAX_PROMPT_CHARS, now=None):
    """Build a compact 2-3 line summary of recent room observations, or '' if empty."""
    now_ts = time.time() if now is None else float(now)
    state = load_world_state(path=path, ttl_seconds=ttl_seconds, now=now_ts)
    entries = state.get("entries") or []
    last_scene = state.get("last_scene")
    last_obstacle = state.get("last_obstacle")
    if not entries and not last_scene and not last_obstacle:
        return ""

    parts = []
    seen_labels = set()
    for item in reversed(entries):
        kind = item.get("kind")
        if kind not in ("object", "search"):
            continue
        label = item.get("label") or ""
        if not label or label in seen_labels:
            continue
        seen_labels.add(label)
        age = _format_age(now_ts - float(item.get("ts") or now_ts))
        side = item.get("side") or "ahead"
        dist = item.get("approx_distance_cm")
        dist_str = f", ~{int(round(dist))} cm" if dist is not None else ""
        parts.append(f"{age}: {label} ({side}{dist_str})")
        if len(parts) >= 5:
            break

    if last_obstacle:
        age = _format_age(now_ts - float(last_obstacle.get("ts") or now_ts))
        side = last_obstacle.get("side") or "front"
        dist = last_obstacle.get("distance_cm")
        dist_str = f" at {int(round(dist))} cm" if dist is not None else ""
        parts.append(f"{age}: obstacle on {side}{dist_str}")

    if last_scene and last_scene.get("summary"):
        age = _format_age(now_ts - float(last_scene.get("ts") or now_ts))
        parts.append(f"{age}: last camera view: {last_scene['summary']}")

    if not parts:
        return ""

    header = "Recent robot room memory (may be outdated): "
    result = header
    for chunk in parts:
        sep = "; " if result != header else ""
        if len(result) + len(sep) + len(chunk) > max_chars:
            break
        result += sep + chunk
    return result if result != header else ""


def _article_noun(label):
    word = str(label or "").strip()
    if not word:
        return "something"
    prefix = "an" if word[0].lower() in "aeiou" else "a"
    return f"{prefix} {word}"


def _side_phrase(side):
    if side == "left":
        return "to my left"
    if side == "right":
        return "to my right"
    if side == "center":
        return "straight ahead"
    return "nearby"


def _format_sensor_sentence(left_cm, right_cm):
    l_ok = isinstance(left_cm, (int, float)) and 2.0 <= left_cm < 400.0
    r_ok = isinstance(right_cm, (int, float)) and 2.0 <= right_cm < 400.0
    if not l_ok and not r_ok:
        return ""
    l_close = l_ok and left_cm < 35.0
    r_close = r_ok and right_cm < 35.0
    if l_close and r_close:
        return f"My front sensors detect something close ahead at about {int(round(min(left_cm, right_cm)))} centimeters."
    if l_close:
        return f"My left sensor detects something about {int(round(left_cm))} centimeters away."
    if r_close:
        return f"My right sensor detects something about {int(round(right_cm))} centimeters away."
    min_cm = min([d for d, ok in ((left_cm, l_ok), (right_cm, r_ok)) if ok])
    if min_cm < 100.0:
        return f"The nearest object in front is about {int(round(min_cm))} centimeters away."
    return "The space directly in front of me is clear."


def answer_surroundings(
    live_detections=None,
    left_cm=None,
    right_cm=None,
    path=None,
    ttl_seconds=DEFAULT_TTL_SECONDS,
    now=None,
):
    """Deterministic 1-2 sentence answer for 'what is around you' from live sensors + vision."""
    now_ts = time.time() if now is None else float(now)
    sentences = []

    if live_detections:
        seen = set()
        items = []
        for det in sorted(live_detections, key=lambda d: d.confidence, reverse=True):
            key = (det.label, det.side)
            if key in seen:
                continue
            seen.add(key)
            items.append(f"{_article_noun(det.label)} {_side_phrase(det.side)}")
            if len(items) >= 3:
                break
        if len(items) == 1:
            sentences.append(f"Right now I see {items[0]}.")
        elif len(items) == 2:
            sentences.append(f"Right now I see {items[0]} and {items[1]}.")
        elif items:
            sentences.append(f"Right now I see {', '.join(items[:-1])}, and {items[-1]}.")
    else:
        state = load_world_state(path=path, ttl_seconds=ttl_seconds, now=now_ts)
        last_scene = state.get("last_scene")
        if last_scene and last_scene.get("summary"):
            age = _format_age(now_ts - float(last_scene.get("ts") or now_ts))
            sentences.append(f"My last camera view from {age} showed: {last_scene['summary'].rstrip('.')}.")

    sensor_sentence = _format_sensor_sentence(left_cm, right_cm)
    if sensor_sentence:
        sentences.append(sensor_sentence)

    if not sentences:
        return "I don't see any recognized objects right in front of me right now."
    return " ".join(sentences[:2])


def answer_obstacle_recall(
    left_cm=None,
    right_cm=None,
    path=None,
    ttl_seconds=DEFAULT_TTL_SECONDS,
    now=None,
):
    """Deterministic answer for 'what blocked you' from world_state + live ultrasonic."""
    now_ts = time.time() if now is None else float(now)
    state = load_world_state(path=path, ttl_seconds=ttl_seconds, now=now_ts)
    last_obs = state.get("last_obstacle")
    if last_obs:
        age = _format_age(now_ts - float(last_obs.get("ts") or now_ts))
        side = last_obs.get("side") or "front"
        side_txt = "both front sides" if side == "both" else f"my {side} side"
        dist = last_obs.get("distance_cm")
        dist_txt = f" at about {int(round(dist))} centimeters" if dist is not None else ""
        if age == "just now":
            return f"Just now, an obstacle on {side_txt}{dist_txt} blocked me."
        return f"About {age}, an obstacle on {side_txt}{dist_txt} blocked me."

    sensor_sentence = _format_sensor_sentence(left_cm, right_cm)
    if sensor_sentence and "detect" in sensor_sentence:
        return f"Nothing blocked me while moving recently, though {sensor_sentence[0].lower()}{sensor_sentence[1:]}"
    return "Nothing has blocked me recently."


def answer_general_recall(path=None, ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
    """Deterministic summary for 'what did you see earlier' from world_state."""
    now_ts = time.time() if now is None else float(now)
    state = load_world_state(path=path, ttl_seconds=ttl_seconds, now=now_ts)
    last_scene = state.get("last_scene")
    entries = state.get("entries") or []

    sentences = []
    if last_scene and last_scene.get("summary"):
        age = _format_age(now_ts - float(last_scene.get("ts") or now_ts))
        when = "just now" if age == "just now" else f"about {age}"
        sentences.append(f"Earlier, {when}, I saw: {last_scene['summary'].rstrip('.')}.")

    seen_labels = set()
    objs = []
    for item in reversed(entries):
        if item.get("kind") not in ("object", "search"):
            continue
        label = item.get("label") or ""
        if not label or label in seen_labels:
            continue
        seen_labels.add(label)
        objs.append(f"{_article_noun(label)} {_side_phrase(item.get('side'))}")
        if len(objs) >= 3:
            break
    if objs:
        joined = (
            objs[0]
            if len(objs) == 1
            else (f"{objs[0]} and {objs[1]}" if len(objs) == 2 else f"{', '.join(objs[:-1])}, and {objs[-1]}")
        )
        sentences.append(f"I also spotted {joined}.")

    if not sentences:
        return "I haven't recorded any camera views or objects recently."
    return " ".join(sentences[:2])


def build_grounded_recall_prompt(question, world_context):
    """Wrap a specific spatial recall question with strict physical-robot grounding."""
    return (
        "You are Shatrox, a physical wheeled home robot with a camera and ultrasonic sensors. "
        "Never say you lack a physical body. Answer in one short spoken sentence using ONLY "
        "the observations below; if the item is not listed, say you did not notice it.\n"
        f"{world_context}\n"
        f"Question: {question}"
    )
