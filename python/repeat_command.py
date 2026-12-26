#!/usr/bin/env python3
"""Deterministic "repeat after me ..." echo command for Shatrox.

Stage 1 direct command: extracts the payload after a set of natural trigger
phrases and returns it for TTS without an LLM round-trip or any robot action.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass


DEFAULT_CONFIG = {
    "enabled": True,
    "max_chars": 400,
}

_PREFIX_RES = (
    re.compile(r"^\s*(?:hey|ok|okay|hi|yo)\s+jarvis\b[\s,:-]*", re.IGNORECASE),
    re.compile(r"^\s*jarvis\b[\s,:-]*", re.IGNORECASE),
    re.compile(
        r"^\s*(?:(?:can|could|would|will)\s+you(?:\s+please)?|please|kindly|just|now)\s+",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*i\s+(?:want|need)\s+you\s+to\s+", re.IGNORECASE),
)

_NEGATIVE_RE = re.compile(
    r"^\s*(?:do\s+not|don'?t|never|stop)\s+(?:repeat\w*|say\w*|echo\w*|copy\w*)\b",
    re.IGNORECASE,
)

# Ordered most-specific first. Each pattern is anchored at the start after
# wake/politeness prefixes and captures the payload in group 1.
_TRIGGER_RES = (
    ("repeat_after_me", re.compile(r"^repeat\s+after\s+me\b(.*)$", re.IGNORECASE | re.DOTALL)),
    (
        "repeat_what_i_say",
        re.compile(
            r"^repeat\s+(?:exactly\s+)?what\s+i\s+(?:say|said|tell\s+you)\b(.*)$",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    ("say_after_me", re.compile(r"^say\s+after\s+me\b(.*)$", re.IGNORECASE | re.DOTALL)),
    ("echo_after_me", re.compile(r"^echo\s+after\s+me\b(.*)$", re.IGNORECASE | re.DOTALL)),
    (
        "say_demonstrative",
        re.compile(
            r"^(?:say|echo)\s+(?:exactly\s+)?(?:this|that|the\s+following)\b(.*)$",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "say_exactly",
        re.compile(r"^(?:say|echo)\s+exactly\b(.*)$", re.IGNORECASE | re.DOTALL),
    ),
    (
        "repeat_demonstrative",
        re.compile(
            r"^repeat\s+(?:exactly\s+)?(?:this|that|the\s+following)\b(.*)$",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    ("repeat_exactly", re.compile(r"^repeat\s+exactly\b(.*)$", re.IGNORECASE | re.DOTALL)),
    (
        "repeat_phrase",
        re.compile(
            r"^repeat\s+the\s+(?:phrase|words?|sentence)\b(.*)$",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "repeat_back",
        re.compile(r"^repeat\s+back(?:\s+to\s+me)?\b(.*)$", re.IGNORECASE | re.DOTALL),
    ),
    ("repeat_me", re.compile(r"^repeat\s+me\b(.*)$", re.IGNORECASE | re.DOTALL)),
    (
        "copy_me",
        re.compile(r"^copy\s+(?:after\s+)?me\b(.*)$", re.IGNORECASE | re.DOTALL),
    ),
    ("echo", re.compile(r"^echo\b(.*)$", re.IGNORECASE | re.DOTALL)),
)

_LEADING_SEPARATOR_RE = re.compile(r"^(?:[\s,;:.!?–—]|-(?!\d))+")
_PLEASE_RE = re.compile(r"^please\b", re.IGNORECASE)
_SMART_REPLACEMENTS = (
    ("\u2019", "'"),
    ("\u2018", "'"),
    ("\u201c", '"'),
    ("\u201d", '"'),
    ("\u2013", "-"),
    ("\u2014", "-"),
    ("\u2026", "..."),
)


@dataclass(frozen=True)
class RepeatRequest:
    payload: str
    trigger: str
    too_long: bool = False


def _as_bool(value, default):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if value is None:
        return default
    return bool(value)


def resolve_config(config=None):
    cfg = dict(DEFAULT_CONFIG)
    if config is not None:
        try:
            items = config.items() if hasattr(config, "items") else {}
        except Exception:
            items = {}
        for key, value in items:
            if key in cfg:
                cfg[key] = value
    cfg["enabled"] = _as_bool(cfg.get("enabled"), True)
    try:
        max_chars = int(cfg.get("max_chars", 400))
    except Exception:
        max_chars = int(DEFAULT_CONFIG["max_chars"])
    cfg["max_chars"] = max(1, min(2000, max_chars))
    return cfg


def _strip_prefixes(text):
    value = (text or "").strip()
    changed = True
    while changed and value:
        changed = False
        for pattern in _PREFIX_RES:
            match = pattern.match(value)
            if match and match.end() > 0:
                value = value[match.end():].lstrip()
                changed = True
                break
    return value


def _clean_payload(raw):
    value = raw or ""
    for old, new in _SMART_REPLACEMENTS:
        value = value.replace(old, new)
    value = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    value = value.strip()
    value = _LEADING_SEPARATOR_RE.sub("", value)
    if _PLEASE_RE.match(value):
        raw_after = value[6:]
        after = raw_after.lstrip()
        if not after or raw_after[:1].isspace() or after[0] in ",;:.!?-\u2013\u2014":
            value = _LEADING_SEPARATOR_RE.sub("", after)
    value = re.sub(r"\s+", " ", value).strip()
    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in ("'", '"', "`")
        and value[0] not in value[1:-1]
    ):
        value = value[1:-1].strip()
    return value


def parse_repeat_command(text, config=None):
    """Return RepeatRequest for a repeat/say-after-me trigger, else None."""
    cfg = resolve_config(config)
    original = (text or "").strip()
    if not original:
        return None
    normalized_for_guard = original.replace("\u2019", "'")
    if _NEGATIVE_RE.search(normalized_for_guard):
        return None
    stripped = _strip_prefixes(original)
    if not stripped or _NEGATIVE_RE.search(stripped.replace("\u2019", "'")):
        return None
    for trigger, pattern in _TRIGGER_RES:
        match = pattern.match(stripped)
        if not match:
            continue
        payload = _clean_payload(match.group(1))
        # "say that again" / "repeat that again" is a request to repeat the
        # previous answer, not an echo of the literal word "again".
        if trigger in ("say_demonstrative", "repeat_demonstrative") and re.fullmatch(
            r"again(?:\s+please)?", payload, re.IGNORECASE
        ):
            return None
        return RepeatRequest(
            payload=payload,
            trigger=trigger,
            too_long=len(payload) > cfg["max_chars"],
        )
    return None


if __name__ == "__main__":  # pragma: no cover - manual helper
    import sys
    import configparser
    import os

    query_text = " ".join(sys.argv[1:]) or "repeat after me anything"
    cli_config = None
    cfg_path = "/etc/ai-chatbot/config.ini"
    if os.path.isfile(cfg_path):
        parser = configparser.ConfigParser()
        parser.read(cfg_path)
        if parser.has_section("repeat_command"):
            cli_config = dict(parser.items("repeat_command"))
    request = parse_repeat_command(query_text, config=cli_config)
    print(json.dumps({
        "matched": request is not None,
        "trigger": request.trigger if request else None,
        "payload": request.payload if request else None,
        "payload_chars": len(request.payload) if request else 0,
        "too_long": bool(request.too_long) if request else False,
    }, indent=2, sort_keys=True))
