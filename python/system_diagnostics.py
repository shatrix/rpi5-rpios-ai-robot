#!/usr/bin/env python3
"""Pulse: deterministic, read-only self-awareness and diagnostics for Shatrox.

Pulse is a Stage 1 command category (``SYSTEM_DIAGNOSTICS``) layered on top of
the existing direct-command router. Common questions about the robot's own
vitals, storage, network, local IP, devices, and system identity are matched
deterministically and answered from read-only collectors without an LLM call.

Safety and privacy invariants:
- No shell; fixed argument lists with short timeouts.
- Read-only: never moves motors, changes volume/audio, saves photos, or
  shuts down. The explicit full diagnostic may capture one temporary camera
  frame and deletes it immediately.
- Never returns a public IP; local IP replies are private LAN IPv4 only.
- Collectors return structured data for callers/tests; only low-cardinality
  enum/count/timing fields are meant for telemetry (never IP/hostname/SSID).
"""

from __future__ import annotations

import ipaddress
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import robot_ipc


DEFAULT_THRESHOLD = 0.75

DEFAULT_CONFIG = {
    "enabled": True,
    "confidence_threshold": 0.75,
    "temp_warn_c": 70.0,
    "temp_critical_c": 80.0,
    "mem_warn_mb": 300,
    "storage_warn_percent": 85.0,
    "storage_critical_percent": 90.0,
    "internet_probe_host": "1.1.1.1",
    "internet_probe_port": 443,
    "internet_probe_timeout": 0.8,
    "pmic_min_voltage": 4.75,
    "llama_health_url": "http://127.0.0.1:8080/health",
}

SERVICE_NAMES = (
    "llama-server",
    "ai-chatbot",
    "shatrox-buttons",
    "shatrox-display",
    "shatrox-touch-monitor",
    "shatrox-volume-monitor",
    "shatrox-motor-control",
    "startup-sound",
)

SERVICE_LABELS = {
    "llama-server": "language model server",
    "ai-chatbot": "voice assistant",
    "shatrox-buttons": "button monitor",
    "shatrox-display": "display",
    "shatrox-touch-monitor": "touch monitor",
    "shatrox-volume-monitor": "volume monitor",
    "shatrox-motor-control": "motor controller",
    "startup-sound": "startup sound",
}

INTENT_ORDER = (
    "self_check",
    "vitals",
    "ip",
    "network",
    "storage",
    "devices",
    "system_info",
)
KNOWN_INTENTS = frozenset(INTENT_ORDER)


@dataclass(frozen=True)
class DiagnosticQuery:
    intents: tuple[str, ...]
    confidence: float
    matched_rules: tuple[str, ...]
    full_test: bool = False
    focuses: dict[str, tuple[str, ...]] = field(default_factory=dict)
    device_targets: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Safe helpers
# ---------------------------------------------------------------------------


def _run_cmd(args, timeout=1.5):
    """Run a fixed command without a shell. Never raises."""
    try:
        proc = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
            "timeout": False,
            "missing": False,
        }
    except FileNotFoundError:
        return {
            "ok": False,
            "returncode": None,
            "stdout": "",
            "stderr": "command not found",
            "timeout": False,
            "missing": True,
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "returncode": None,
            "stdout": "",
            "stderr": "timeout",
            "timeout": True,
            "missing": False,
        }
    except Exception as exc:  # pragma: no cover - defensive
        return {
            "ok": False,
            "returncode": None,
            "stdout": "",
            "stderr": type(exc).__name__,
            "timeout": False,
            "missing": False,
        }


def _run_first_available(commands, timeout=1.5):
    """Try fixed command candidates in order, falling back only when missing."""
    result = None
    for args in commands:
        result = _run_cmd(args, timeout=timeout)
        if not result.get("missing"):
            return result
    return result or {
        "ok": False,
        "returncode": None,
        "stdout": "",
        "stderr": "command not found",
        "timeout": False,
        "missing": True,
    }


def _read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
        return None


def _http_health(url, timeout=0.6):
    """Return True if the local llama-server health endpoint says status=ok."""
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", "replace")
            if resp.status != 200:
                return False
            try:
                payload = json.loads(body)
                if isinstance(payload, dict) and "status" in payload:
                    return str(payload.get("status", "")).lower() == "ok"
            except Exception:
                pass
            return True
    except Exception:
        return False


def _coerce_config(config):
    cfg = dict(DEFAULT_CONFIG)
    if config is None:
        return cfg
    try:
        items = config.items() if hasattr(config, "items") else {}
    except Exception:
        items = {}
    for key, value in items:
        if key in cfg:
            cfg[key] = value
    for key in (
        "confidence_threshold",
        "temp_warn_c",
        "temp_critical_c",
        "storage_warn_percent",
        "storage_critical_percent",
        "internet_probe_timeout",
        "pmic_min_voltage",
    ):
        try:
            cfg[key] = float(cfg[key])
        except Exception:
            cfg[key] = float(DEFAULT_CONFIG[key])
    try:
        cfg["mem_warn_mb"] = int(cfg["mem_warn_mb"])
    except Exception:
        cfg["mem_warn_mb"] = int(DEFAULT_CONFIG["mem_warn_mb"])
    try:
        cfg["internet_probe_port"] = int(cfg["internet_probe_port"])
    except Exception:
        cfg["internet_probe_port"] = int(DEFAULT_CONFIG["internet_probe_port"])
    if not 1 <= cfg["internet_probe_port"] <= 65535:
        cfg["internet_probe_port"] = int(DEFAULT_CONFIG["internet_probe_port"])
    if cfg["internet_probe_timeout"] <= 0:
        cfg["internet_probe_timeout"] = float(DEFAULT_CONFIG["internet_probe_timeout"])
    if not 0.0 < cfg["confidence_threshold"] <= 1.0:
        cfg["confidence_threshold"] = float(DEFAULT_CONFIG["confidence_threshold"])
    if isinstance(cfg.get("enabled"), str):
        cfg["enabled"] = cfg["enabled"].strip().lower() in ("1", "true", "yes", "on")
    else:
        cfg["enabled"] = bool(cfg.get("enabled", True))
    cfg["internet_probe_host"] = str(
        cfg.get("internet_probe_host") or DEFAULT_CONFIG["internet_probe_host"]
    ).strip()
    cfg["llama_health_url"] = str(
        cfg.get("llama_health_url") or DEFAULT_CONFIG["llama_health_url"]
    ).strip()
    return cfg


def config_threshold(config=None):
    """Return the validated Pulse confidence threshold for a config section."""
    return _coerce_config(config)["confidence_threshold"]


# ---------------------------------------------------------------------------
# Stage 1 deterministic parser
# ---------------------------------------------------------------------------

_PREFIX_RE = re.compile(
    r"^(?:hey\s+jarvis|ok\s+jarvis|okay\s+jarvis|hi\s+jarvis|jarvis)\b[\s,]*|"
    r"^(?:(?:can|could|would|will)\s+you(?:\s+please)?|please|kindly)\s+|"
    r"^(?:tell|show|give)\s+me\s+|"
    r"^(?:i\s+(?:want|need)\s+you\s+to)\s+"
)

_CONTRACTIONS = (
    (r"\bwhat's\b", "what is"),
    (r"\bwhats\b", "what is"),
    (r"\bhow's\b", "how is"),
    (r"\bhows\b", "how is"),
    (r"\byou're\b", "you are"),
    (r"\bi'm\b", "i am"),
    (r"\bdon't\b", "do not"),
    (r"\bdont\b", "do not"),
    (r"\bdoesn't\b", "does not"),
    (r"\bit's\b", "it is"),
    (r"\bthat's\b", "that is"),
    (r"\bcan't\b", "cannot"),
    (r"\bwon't\b", "will not"),
)

_ALIASES = (
    (r"\bwi\s*fi\b", "wifi"),
    (r"\bi\s+p\b", "ip"),
    (r"\beye\s+pee\b", "ip"),
    (r"\bip\s+adress(?:es)?\b", "ip address"),
    (r"\bipv4\s+adress\b", "ipv4 address"),
    (r"\brandom\s+access\s+memory\b", "ram"),
    (r"\bhard\s+drive\b", "disk"),
    (r"\bdisc\b", "disk"),
    (r"\bstorage\s+space\b", "storage"),
    (r"\bvital\s+signs?\b", "vitals"),
)

_NEGATIVE_RE = re.compile(
    r"(?:^\s*never\s+mind\b|"
    r"\b(?:do\s+not|never|stop)\b(?:\s+\w+){0,4}\s+"
    r"(?:diagnos\w*|vitals?|check\w*|test\w*|monitor\w*|status|internet|wifi|network|"
    r"devices?|hardware|storage|memory|ram|ip)\b)"
)

_GENERAL_KNOWLEDGE_RES = (
    re.compile(
        r"\b(?:what\s+is|what\s+are|how\s+does|how\s+do|explain|define|"
        r"definition\s+of|tell\s+me\s+about)\s+(?:an?\s+|the\s+)?"
        r"(?:internet|wifi|network|memory|ram|swap(?:\s+space)?|storage|"
        r"disk(?:\s+space)?|ip|ipv4|cloud\s+storage|vitals?|hardware|"
        r"peripherals?|computer\s+memory|operating\s+system|kernel|linux|"
        r"battery|batteries|temperature|uptime|load\s+average|space|"
        r"hostname|diagnostics?|self\s+check|system\s+check|system\s+test|"
        r"hardware\s+test)\b"
        r"(?!\s+(?:status|usage|level|speed|load|percent|percentage)\b)"
    ),
    re.compile(
        r"\b(?:what\s+is|what\s+are|how\s+does|how\s+do|explain|define|"
        r"definition\s+of|tell\s+me\s+about)\s+(?:a\s+|the\s+)?"
        r"(?:cpu|processor|gpu)\b(?!\s+(?:temp|temperature)\b)"
    ),
    re.compile(r"\b(?:what\s+is|what\s+are)\s+(?:the\s+)?vitals?\b"),
    re.compile(r"\bhow\s+.*\b(?:work|works)\b"),
    re.compile(r"\bwhat\s+is\s+(?:the\s+)?temperature\b"),
    re.compile(
        r"\bwhat\s+is\s+(?:the\s+)?(?:cpu|processor|system)\s+"
        r"(?:load|usage|status|frequency|clock|speed|architecture)\b"
    ),
    re.compile(
        r"\bwhat\s+is\s+(?:the\s+)?(?:free|available|used)\s+"
        r"(?:space|storage|disk\s+space)\b"
    ),
    re.compile(
        r"\bhow\s+much\s+(?:storage|disk(?:\s+space)?|space|ram|memory|swap)\s+"
        r"(?:does|do)\b(?!\s+you\b)"
    ),
    re.compile(
        r"\bhow\s+much\s+(?:storage|disk(?:\s+space)?|space|ram|memory|swap)\b"
        r".*\b(?:cost|costs|price|needed|need|required|require|weigh|weighs)\b"
    ),
    re.compile(r"\bhow\s+much\s+battery\s+(?:does|do)\b(?!\s+you\b)"),
    re.compile(r"\b(?:what\s+is|what\s+does)\s+(?:a\s+|an\s+|the\s+)?(?:full\s+|deep\s+)?"
               r"(?:diagnostic|diagnostics|test|check)\b"),
    re.compile(r"\btest\s+(?:my|your)\s+knowledge\b"),
    re.compile(r"\b(?:trick|technique|game|exercise|palace)\b.*\b(?:memory|ram)\b|"
               r"\b(?:memory|ram)\b.*\b(?:trick|technique|game|exercise|palace)\b"),
    re.compile(r"^\s*why\b"),
    re.compile(r"\b(?:how\s+to|how\s+do\s+you)\s+(?:access|use|connect|check)\b"),
)

_FULL_TEST_RES = (
    re.compile(
        r"\b(?:full|deep|complete|thorough)\s+"
        r"(?:diagnostic(?:s)?|system\s+(?:diagnostic(?:s)?|test|check)|"
        r"hardware\s+(?:test|check)|self\s+(?:test|check)|test|check)\b"
    ),
    re.compile(
        r"\b(?:run|do|perform|start|begin)\s+(?:a\s+|an\s+)?"
        r"(?:full|deep|complete|thorough)\s+"
        r"(?:diagnostic(?:s)?|test|check|system\s+test|hardware\s+test|self\s+test)\b"
    ),
)

_DEVICE_NOUNS = (
    r"(?:cameras?|microphones?|mics?|speakers?|audio|motors?|wheels?|sensors?|"
    r"ultrasonics?|displays?|screens?|buttons?|services?|usb)"
)

# (rule_id, intent, compiled regex, weight, focus)
_RULES = (
    # self_check / aggregate status
    (
        "status_check",
        "self_check",
        re.compile(
            r"\b(?:check|run|do|perform|start|give|show)\s+(?:me\s+)?(?:a\s+|an\s+)?"
            r"(?:self\s+check|self\s+diagnostic(?:s)?|self\s+test|system\s+diagnostic(?:s)?|"
            r"system\s+check|system\s+status|status\s+check|status\s+report|"
            r"health\s+check|health\s+report|diagnostic\s+report|diagnostic(?:s)?)\b"
        ),
        0.98,
        "general",
    ),
    (
        "status_phrase",
        "self_check",
        re.compile(
            r"\b(?:self\s+check|self\s+diagnostic(?:s)?|system\s+diagnostic(?:s)?|"
            r"system\s+status|status\s+report|system\s+check|health\s+report|"
            r"diagnostic\s+report)\b"
        ),
        0.94,
        "general",
    ),
    (
        "status_yourself",
        "self_check",
        re.compile(
            r"\bcheck\s+(?:yourself|your\s+self|your\s+status|your\s+overall\s+status)\b"
        ),
        0.96,
        "general",
    ),
    (
        "status_what",
        "self_check",
        re.compile(
            r"\b(?:what|how)\s+is\s+your\s+(?:overall\s+)?status\b"
        ),
        0.94,
        "general",
    ),
    (
        "status_all_ok",
        "self_check",
        re.compile(
            r"\b(?:everything(?:\s+is)?|(?:are\s+)?(?:all\s+)?(?:your\s+)?systems?"
            r"(?:\s+are)?)\s+"
            r"(?:okay|ok|healthy|fine|working|running|working\s+properly)\b|"
            r"\bhow\s+are\s+(?:your\s+|the\s+)?systems?\b"
        ),
        0.86,
        "general",
    ),
    # vitals
    (
        "vitals_word",
        "vitals",
        re.compile(
            r"\b(?:check|show|read|give|tell\s+me|what\s+are|how\s+are|run)\s+"
            r"(?:your\s+)?vitals?\b|\byour\s+vitals?\b"
        ),
        0.97,
        "general",
    ),
    (
        "vitals_feeling",
        "vitals",
        re.compile(
            r"\b(?:how\s+(?:is|are)\s+(?:your\s+health|you\s+feeling)|"
            r"check\s+your\s+health)\b|"
            r"\bare\s+you\s+(?:feeling\s+)?(?:okay|ok|healthy|alright|fine)\b"
            r"(?=$|\s+(?:and|please)\b)|"
            r"\bare\s+you\s+working\s+properly\b"
        ),
        0.86,
        "general",
    ),
    (
        "vitals_temp",
        "vitals",
        re.compile(
            r"\b(?:what\s+is|check|show|read|tell\s+me|how\s+is|how\s+hot\s+is)\s+"
            r"(?:your\s+|the\s+)?(?:(?:cpu|processor|core|soc|pi|system)\s+)?"
            r"temp(?:erature)?\b|"
            r"\b(?:your|cpu|processor|core|soc|pi|system)\s+temp(?:erature)?\b|"
            r"\bare\s+you\s+(?:too\s+)?(?:hot|overheating)\b|"
            r"\bhow\s+hot\s+are\s+you\b"
        ),
        0.94,
        "temperature",
    ),
    (
        "vitals_memory",
        "vitals",
        re.compile(
            r"\bhow\s+much\s+(?:ram|memory)\s+(?:do\s+you\s+have|have\s+you\s+got|"
            r"are\s+you\s+using|is\s+(?:available|free|used|left|remaining)|"
            r"does\s+(?:the\s+)?robot\s+have)\b|"
            r"\bhow\s+much\s+(?:free|available|used)\s+(?:ram|memory)\b|"
            r"\bhow\s+much\s+of\s+your\s+(?:ram|memory)\b|"
            r"\bhow\s+is\s+your\s+(?:ram|memory)(?:\s+usage)?\b|"
            r"\bwhat\s+is\s+your\s+(?:ram|memory)(?:\s+(?:usage|status))?\b|"
            r"\b(?:your|robot)\s+(?:ram|memory)\s+(?:usage|status|free|available|left)\b|"
            r"\b(?:check|show|read|tell\s+me|give\s+me)\b[^?]*\b(?:ram|memory)\b|"
            r"\bdo\s+you\s+have\s+enough\s+(?:ram|memory)\b|"
            r"\bare\s+you\s+(?:low\s+on|short\s+on|running\s+out\s+of)\s+(?:ram|memory)\b|"
            r"\b(?:ram|memory)\s+(?:usage|status)\b"
        ),
        0.93,
        "memory",
    ),
    (
        "vitals_swap",
        "vitals",
        re.compile(
            r"\bhow\s+much\s+swap(?:\s+space)?\b|"
            r"\b(?:what\s+is|check|show|tell\s+me|read)\s+(?:your\s+)?"
            r"swap(?:\s+(?:space|usage|status))?\b|"
            r"\byour\s+swap(?:\s+(?:space|usage|status))?\b|"
            r"\bswap\s+(?:usage|status)\b|"
            r"\b(?:are\s+you|am\s+i)\s+using\s+swap\b"
        ),
        0.9,
        "swap",
    ),
    (
        "vitals_uptime",
        "vitals",
        re.compile(
            r"\bhow\s+long\s+(?:have\s+you|you\s+have|has\s+(?:the\s+)?robot|has\s+it)\s+"
            r"been\s+(?:running|up|on|awake|alive)\b|"
            r"\bhow\s+long\s+since\s+(?:you\s+|the\s+robot\s+)?"
            r"(?:booted|started|rebooted|turned\s+on)\b|"
            r"\b(?:what\s+is|check|show|read|tell\s+me|give\s+me)\s+(?:your\s+)?uptime\b|"
            r"\byour\s+uptime\b|^\s*uptime\s*$"
        ),
        0.93,
        "uptime",
    ),
    (
        "vitals_throttle",
        "vitals",
        re.compile(
            r"\bare\s+you\s+(?:being\s+)?throttled\b|"
            r"\b(?:what\s+is|check|show|read|tell\s+me)\s+(?:your\s+)?"
            r"throttl(?:ed|ing)(?:\s+status)?\b|"
            r"\bthrottl(?:ed|ing)\s+status\b|"
            r"\bare\s+you\s+(?:under\s*voltage|undervolted)\b|"
            r"\b(?:what\s+is|check|show|tell\s+me|read)\s+(?:your\s+)?"
            r"(?:power(?!\s+(?:supply|draw|usage|consumption|button))|voltage)"
            r"(?:\s+status)?\b|"
            r"\bis\s+your\s+power\s+(?:okay|ok|healthy|good|fine)\b|"
            r"\bpower\s+status\b|\bunder\s*voltage\s+status\b"
        ),
        0.92,
        "throttle",
    ),
    (
        "vitals_power",
        "vitals",
        re.compile(
            r"\b(?:what\s+is|check|show|read|tell\s+me|how\s+is)\s+(?:your\s+)?"
            r"battery(?:\s+(?:level|status|voltage|percent|percentage))?\b|"
            r"\bhow\s+much\s+battery\s+(?:do\s+you\s+have|is\s+left|remains?)\b|"
            r"\b(?:is|are)\s+your\s+battery\s+(?:low|okay|ok|healthy|good|full|charging)\b|"
            r"\b(?:check|show|tell\s+me|what\s+is|read)\s+(?:your\s+)?"
            r"(?:input\s+voltage|5\s*volt\s+rail|5v\s+rail|pmic)\b|"
            r"\byour\s+(?:battery|power\s+supply|input\s+voltage|5\s*volt\s+rail|5v\s+rail|pmic)\b|"
            r"\bdo\s+you\s+have\s+a\s+battery(?:\s+(?:sensor|voltage\s+sensor))?\b|"
            r"^\s*(?:battery|battery\s+(?:level|status|voltage))\s*$"
        ),
        0.9,
        "power",
    ),
    (
        "vitals_cpu",
        "vitals",
        re.compile(
            r"\bwhat\s+is\s+your\s+(?:cpu|processor)\s+"
            r"(?:load|usage|status|frequency|clock|speed)\b|"
            r"\b(?:check|show|read|tell\s+me|how\s+is)\s+(?:your\s+)?"
            r"(?:cpu|processor)\s+(?:load|usage|status|frequency|clock|speed)\b|"
            r"\bhow\s+busy\s+is\s+(?:your\s+)?cpu\b|"
            r"\b(?:what\s+is|check|show|tell\s+me)\s+(?:your\s+)?load\s+average\b|"
            r"\b(?:your|the\s+robot'?s)\s+cpu\b(?!\s+temp(?:erature)?\b)"
            r"(?:\s+(?:load|usage|status|frequency|clock|speed))?|"
            r"^\s*load\s+average\s*$"
        ),
        0.9,
        "cpu",
    ),
    # storage
    (
        "storage_used",
        "storage",
        re.compile(
            r"\b(?:check|show|read|report|tell\s+me|give\s+me)\s+(?:your\s+|the\s+)?"
            r"(?:(?:current|used|free|available|remaining|left)\s+)*"
            r"(?:storage|disk(?:\s+space)?|space)\b|"
            r"\bwhat\s+is\s+(?:the\s+|your\s+)?(?:current\s+)?"
            r"(?:(?:used|free|available|remaining|left)\s+)*"
            r"(?:storage|disk(?:\s+space)?|space)"
            r"(?:\s+(?:usage|status|used|free|available|left|remaining|full))?\b|"
            r"\bhow\s+much\s+(?:storage|disk(?:\s+space)?|space)\b|"
            r"\bhow\s+much\s+(?:free|available|used|remaining)\s+(?:storage|disk\s+space|space)\b|"
            r"\b(?:current\s+)?(?:used|free|available|remaining|left)\s+"
            r"(?:storage|disk(?:\s+space)?|space)\b|"
            r"\b(?:storage|disk(?:\s+space)?)\s+"
            r"(?:usage|status|space|used|free|available|left|remaining|full)\b|"
            r"\bis\s+your\s+(?:disk|storage)(?:\s+space)?\s+(?:full|okay|ok|healthy|fine)\b|"
            r"\bdo\s+you\s+have\s+(?:enough\s+)?(?:free\s+)?(?:storage|disk\s+space|space)\b|"
            r"\b(?:check|show|report|read)\b[^?]*\b(?:storage|disk(?:\s+space)?)\b|"
            r"^\s*(?:storage|disk\s+space)\s*$"
        ),
        0.92,
        "storage",
    ),
    (
        "storage_full",
        "storage",
        re.compile(
            r"\bis\s+your\s+(?:disk|storage)(?:\s+space)?\s+full\b|"
            r"\bcheck\s+if\s+your\s+(?:disk|storage)\s+is\s+full\b"
        ),
        0.92,
        "full",
    ),
    # network / internet connectivity
    (
        "network_direct",
        "network",
        re.compile(
            r"\bdo\s+you\s+have\s+(?:an?\s+)?(?:internet|network|wifi)(?:\s+(?:connection|access))?\b|"
            r"\bdo\s+you\s+have\s+(?:a\s+)?(?:connection|internet\s+access|network\s+access|wifi\s+access)\b|"
            r"\bare\s+you\s+(?:online|offline)\b|"
            r"\bare\s+you\s+connected(?:\s+to\s+(?:the\s+)?(?:internet|network|wifi))?\b|"
            r"\bis\s+(?:(?:your|the)\s+)?(?:internet|network|wifi|connection)"
            r"(?:\s+connection)?\s+"
            r"(?:working|up|connected|online|ok|okay|down|available|fine)\b|"
            r"\b(?:can\s+you\s+)?access\s+(?:the\s+)?(?:internet|network|wifi)\b|"
            r"\bwhat\s+is\s+(?:(?:your|the)\s+)?(?:network|internet|wifi|connection)\s+status\b|"
            r"\b(?:(?:your|the)\s+)?(?:network|internet|wifi|connection)\s+status\b|"
            r"\bwhat\s+network\s+are\s+you\s+(?:on|using|connected\s+to)\b"
        ),
        0.95,
        "general",
    ),
    (
        "network_check",
        "network",
        re.compile(
            r"\b(?:check|test|show|read|report)\b[^?]*\b"
            r"(?:internet|network|wifi|connectivity)\b"
        ),
        0.88,
        "general",
    ),
    # local IP
    (
        "ip_self_context",
        "ip",
        re.compile(
            r"(?=.*\b(?:your|you|robot|local|lan|current)\b)"
            r"(?=.*\b(?:ip(?:v4)?(?:\s+address)?|network\s+address)\b)"
        ),
        0.96,
        "ip",
    ),
    (
        "ip_self_explicit",
        "ip",
        re.compile(
            r"\bwhat\s+address\s+are\s+you\s+on\b|"
            r"\b(?:which|what)\s+interface\s+are\s+you\s+on\b|"
            r"\bwhich\s+ip(?:v4)?(?:\s+address)?\s+are\s+you\s+(?:using|on)\b|"
            r"\bwhat\s+ip(?:v4)?(?:\s+address)?\s+are\s+you\s+(?:on|using)\b|"
            r"^\s*(?:ip|ipv4|ip\s+address|local\s+ip|local\s+ip\s+address)\s*$"
        ),
        0.94,
        "ip",
    ),
    (
        "ip_action",
        "ip",
        re.compile(
            r"\b(?:check|show|tell\s+me|give\s+me)\s+(?:your\s+)?"
            r"(?:local\s+|lan\s+)?ip(?:v4)?(?:\s+address)?\b"
        ),
        0.88,
        "ip",
    ),
    # connected-device inventory / health
    (
        "devices_check",
        "devices",
        re.compile(
            r"\b(?:check|test|inspect|verify|show|list|scan)\b[^?]*\b"
            r"(?:devices?|hardware|peripherals?|components?)\b|"
            r"\b(?:do|run|perform|start)\s+(?:a\s+|an\s+)?(?:test|check|inspection)"
            r"(?:\s+(?:for|of|on))?\s+(?:all\s+)?(?:the\s+|your\s+)?"
            r"(?:connected\s+)?(?:devices?|hardware|peripherals?|components?)\b|"
            r"\b(?:device|hardware|peripheral|component)\s+(?:test|check|status|inventory|report)\b|"
            r"\b(?:what|which)\s+(?:devices?|hardware|peripherals?|components?)\s+are\s+connected\b|"
            r"\bwhat\s+do\s+you\s+have\s+connected\b"
        ),
        0.94,
        "all",
    ),
    (
        "devices_your",
        "devices",
        re.compile(
            r"\b(?:are\s+)?(?:all\s+)?(?:your|the)\s+"
            r"(?:devices?|hardware|peripherals?|components?|services?)\s+"
            r"(?:working|connected|okay|ok|healthy|fine|detected|running|active|up|online)\b|"
            r"\b(?:are|is)\s+all\s+(?:your\s+)?services\s+"
            r"(?:running|active|up|working|online)\b|"
            r"\bare\s+(?:all\s+)?(?:your\s+)?services\s+"
            r"(?:running|active|up|working|online)\b|"
            r"\bcheck\s+your\s+(?:services|devices|hardware|peripherals|systems?)\b|"
            r"\bcheck\s+(?:the\s+)?services\b"
        ),
        0.92,
        "all",
    ),
    (
        "device_specific",
        "devices",
        re.compile(
            rf"\b(?:is|are)\s+(?:(?:your|the)\s+)?{_DEVICE_NOUNS}\b[^?]*\b"
            r"(?:working|connected|okay|ok|detected|running|active|up|online|healthy|fine)\b|"
            rf"\b(?:check|test|verify|inspect)\s+(?:(?:your|the)\s+)?{_DEVICE_NOUNS}\b|"
            rf"\b{_DEVICE_NOUNS}\s+(?:test|check|status)\b"
        ),
        0.93,
        "target",
    ),
    # system identity / info
    (
        "info_model",
        "system_info",
        re.compile(
            r"\b(?:what|which)\s+(?:hardware|device|model|board|raspberry\s*pi|pi)"
            r"(?:\s+(?:model|version|revision))?\s+"
            r"(?:are\s+you(?:\s+using)?|do\s+you\s+have|is\s+this|is\s+it|do\s+you\s+run)\b|"
            r"\bwhat\s+is\s+your\s+(?:hardware|model|board|device|raspberry\s*pi|pi\s+model)\b"
        ),
        0.94,
        "model",
    ),
    (
        "info_os",
        "system_info",
        re.compile(
            r"\b(?:what|which)\s+(?:operating\s+system|os|kernel|firmware|linux|"
            r"software(?:\s+version)?)\s+"
            r"(?:do\s+you\s+(?:run|use|have)|are\s+you(?:\s+(?:running|on))?|"
            r"you\s+(?:run|use)|is\s+this)\b|"
            r"\bwhat\s+is\s+your\s+(?:operating\s+system|os|kernel|firmware|linux|"
            r"software(?:\s+version)?)\b"
        ),
        0.94,
        "system",
    ),
    (
        "info_hostname",
        "system_info",
        re.compile(
            r"\b(?:what\s+is|check|show)\s+(?:your\s+|the\s+)?hostname\b|"
            r"\byour\s+hostname\b|"
            r"\bwhat\s+is\s+your\s+(?:device|computer)\s+name\b|"
            r"^\s*hostname\s*$"
        ),
        0.94,
        "hostname",
    ),
)

_MISS_HINT_RULES = (
    ("vitals", re.compile(
        r"\b(?:vitals?|temperature|temp|cpu|memory|ram|swap|uptime|throttl\w*|"
        r"battery|power|load\s+average)\b"
    )),
    ("storage", re.compile(r"\b(?:storage|disk|free\s+space)\b")),
    ("network", re.compile(r"\b(?:internet|wifi|network|online|offline|connectivity)\b")),
    ("ip", re.compile(r"\b(?:ip|ipv4|lan|local\s+address)\b")),
    ("devices", re.compile(
        r"\b(?:devices?|hardware|peripherals?|camera|microphone|speaker|motors?|"
        r"sensors?|display|services?|usb|diagnostic\w*|self\s+check)\b"
    )),
    ("system_info", re.compile(
        r"\b(?:operating\s+system|kernel|hostname|raspberry\s*pi|model)\b"
    )),
)


def _normalize_base(text):
    s = (text or "").strip().lower().replace("\u2019", "'")
    s = re.sub(r"[^a-z0-9'\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for pattern, replacement in _CONTRACTIONS:
        s = re.sub(pattern, replacement, s)
    s = s.replace("'", "")
    for pattern, replacement in _ALIASES:
        s = re.sub(pattern, replacement, s)
    return re.sub(r"\s+", " ", s).strip()


def _strip_prefixes(s):
    changed = True
    while changed and s:
        changed = False
        m = _PREFIX_RE.match(s)
        if m and m.end() > 0:
            s = s[m.end():].strip()
            changed = True
    return s


def normalize_text(text):
    """Normalize transcript text for deterministic Pulse matching."""
    return _strip_prefixes(_normalize_base(text))


def _is_guarded(text):
    if not text:
        return True
    if _NEGATIVE_RE.search(text):
        return True
    return any(pattern.search(text) for pattern in _GENERAL_KNOWLEDGE_RES)


def _extract_device_targets(s):
    targets = []
    mapping = (
        (r"cameras?", "camera"),
        (r"microphones?", "microphone"),
        (r"mics?", "microphone"),
        (r"speakers?", "speaker"),
        (r"audio", "audio"),
        (r"motors?", "motors"),
        (r"wheels?", "motors"),
        (r"ultrasonics?", "sensors"),
        (r"sensors?", "sensors"),
        (r"displays?", "display"),
        (r"screens?", "display"),
        (r"buttons?", "buttons"),
        (r"services?", "services"),
        (r"usb", "usb"),
    )
    for pattern, target in mapping:
        if re.search(r"\b" + pattern + r"\b", s) and target not in targets:
            targets.append(target)
    if "audio" in targets and ("speaker" in targets or "microphone" in targets):
        targets.remove("audio")
    return tuple(targets)


def parse_command(text, threshold=None):
    """Return DiagnosticQuery for high-confidence Pulse phrasings, else None."""
    base = _normalize_base(text)
    s = _strip_prefixes(base)
    if not s or _is_guarded(base) or _is_guarded(s):
        return None
    threshold = DEFAULT_THRESHOLD if threshold is None else float(threshold)

    for rule in _FULL_TEST_RES:
        if rule.search(s):
            return DiagnosticQuery(
                intents=("self_check",),
                confidence=0.99,
                matched_rules=("full_test",),
                full_test=True,
                focuses={"self_check": ("full_test",)},
            )

    scores = {}
    focuses = {}
    matched = []
    for rule_id, intent, pattern, weight, focus in _RULES:
        if pattern.search(s):
            matched.append(rule_id)
            if weight > scores.get(intent, 0.0):
                scores[intent] = weight
            focuses.setdefault(intent, [])
            if focus not in focuses[intent]:
                focuses[intent].append(focus)
    if not matched:
        return None
    intents = [intent for intent in INTENT_ORDER if scores.get(intent, 0.0) >= threshold]
    if not intents:
        return None
    matched_set = {
        rule_id for rule_id, intent, _, _, _ in _RULES
        if intent in intents and rule_id in matched
    }
    accepted_rules = tuple(rule_id for rule_id in matched if rule_id in matched_set)
    confidence = round(max(scores[intent] for intent in intents), 2)
    return DiagnosticQuery(
        intents=tuple(intents),
        confidence=confidence,
        matched_rules=accepted_rules,
        focuses={intent: tuple(focuses.get(intent, ("general",))) for intent in intents},
        device_targets=_extract_device_targets(s) if "devices" in intents else (),
    )


def diagnostic_miss_hint(text):
    """Return a privacy-safe keyword hint when a possible diagnostic missed.

    Only a low-cardinality enum is returned (never raw transcript text), and
    guarded negatives / matched commands return None.
    """
    if parse_command(text) is not None:
        return None
    base = _normalize_base(text)
    s = _strip_prefixes(base)
    if not s or _is_guarded(base) or _is_guarded(s):
        return None
    for hint, pattern in _MISS_HINT_RULES:
        if pattern.search(s):
            return hint
    return None


# ---------------------------------------------------------------------------
# Read-only collectors
# ---------------------------------------------------------------------------

_THROTTLE_BITS = (
    (0, "now", "under_voltage_now", "undervoltage"),
    (1, "now", "arm_freq_capped_now", "CPU frequency capping"),
    (2, "now", "throttled_now", "thermal throttling"),
    (3, "now", "soft_temp_limit_now", "soft temperature limit"),
    (16, "occurred", "under_voltage_occurred", "undervoltage"),
    (17, "occurred", "arm_freq_capped_occurred", "CPU frequency capping"),
    (18, "occurred", "throttled_occurred", "thermal throttling"),
    (19, "occurred", "soft_temp_limit_occurred", "soft temperature limit"),
)


def _parse_meminfo(text):
    values = {}
    for line in (text or "").splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if parts and parts[0].isdigit():
            values[key] = int(parts[0])
    return values


def _decode_throttle(mask):
    current = []
    occurred = []
    current_flags = []
    occurred_flags = []
    for bit, when, flag, label in _THROTTLE_BITS:
        if mask & (1 << bit):
            if when == "now":
                current_flags.append(flag)
                if label not in current:
                    current.append(label)
            else:
                occurred_flags.append(flag)
                if label not in occurred:
                    occurred.append(label)
    return {
        "current": current,
        "occurred": occurred,
        "current_flags": current_flags,
        "occurred_flags": occurred_flags,
    }


def collect_vitals(config=None):
    cfg = _coerce_config(config)
    warnings = []
    data = {
        "temp_c": None,
        "cpu_freq_mhz": None,
        "loadavg": None,
        "mem_total_mb": None,
        "mem_available_mb": None,
        "swap_total_mb": None,
        "swap_free_mb": None,
        "uptime_s": None,
        "throttle_mask": None,
        "throttle_current": [],
        "throttle_occurred": [],
        "throttle_current_flags": [],
        "throttle_occurred_flags": [],
        "pmic_ext5v": None,
        "battery_supported": False,
        "warnings": warnings,
    }

    raw = _read_text("/sys/class/thermal/thermal_zone0/temp")
    if raw:
        try:
            temp = float(raw.split()[0]) / 1000.0
            if -40.0 <= temp <= 150.0:
                data["temp_c"] = round(temp, 1)
        except Exception:
            pass
    if data["temp_c"] is None:
        res = _run_cmd(["vcgencmd", "measure_temp"], timeout=1.0)
        m = re.search(r"temp=([0-9.]+)", res.get("stdout", ""))
        if m:
            try:
                temp = float(m.group(1))
                if -40.0 <= temp <= 150.0:
                    data["temp_c"] = round(temp, 1)
            except Exception:
                pass

    raw = _read_text("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    if raw:
        try:
            khz = int(raw.split()[0])
            if khz > 0:
                data["cpu_freq_mhz"] = round(khz / 1000.0, 1)
        except Exception:
            pass
    if data["cpu_freq_mhz"] is None:
        res = _run_cmd(["vcgencmd", "measure_clock", "arm"], timeout=1.0)
        m = re.search(r"frequency\(\d+\)=(\d+)", res.get("stdout", ""))
        if m:
            try:
                data["cpu_freq_mhz"] = round(int(m.group(1)) / 1_000_000.0, 1)
            except Exception:
                pass

    raw = _read_text("/proc/loadavg")
    if raw:
        try:
            data["loadavg"] = [round(float(v), 2) for v in raw.split()[:3]]
        except Exception:
            pass
    if data["loadavg"] is None:
        try:
            data["loadavg"] = [round(v, 2) for v in os.getloadavg()]
        except Exception:
            pass

    mem = _parse_meminfo(_read_text("/proc/meminfo") or "")
    if "MemTotal" in mem:
        data["mem_total_mb"] = int(mem["MemTotal"] / 1024)
    if "MemAvailable" in mem:
        data["mem_available_mb"] = int(mem["MemAvailable"] / 1024)
    elif "MemFree" in mem:
        data["mem_available_mb"] = int(mem["MemFree"] / 1024)
    if "SwapTotal" in mem:
        data["swap_total_mb"] = int(mem["SwapTotal"] / 1024)
    if "SwapFree" in mem:
        data["swap_free_mb"] = int(mem["SwapFree"] / 1024)

    raw = _read_text("/proc/uptime")
    if raw:
        try:
            data["uptime_s"] = int(float(raw.split()[0]))
        except Exception:
            pass

    res = _run_cmd(["vcgencmd", "get_throttled"], timeout=1.0)
    m = re.search(r"throttled=(0x[0-9a-fA-F]+)", res.get("stdout", ""))
    if m:
        try:
            mask = int(m.group(1), 16)
            decoded = _decode_throttle(mask)
            data["throttle_mask"] = f"0x{mask:x}"
            data["throttle_current"] = decoded["current"]
            data["throttle_occurred"] = decoded["occurred"]
            data["throttle_current_flags"] = decoded["current_flags"]
            data["throttle_occurred_flags"] = decoded["occurred_flags"]
            if decoded["current"]:
                warnings.append(
                    "power or thermal throttling is active right now: "
                    + ", ".join(decoded["current"])
                )
            elif decoded["occurred"]:
                warnings.append(
                    "power or thermal warning occurred since boot: "
                    + ", ".join(decoded["occurred"])
                )
        except Exception:
            pass

    res = _run_cmd(["vcgencmd", "pmic_read_adc", "EXT5V_V"], timeout=1.0)
    m = re.search(r"=\s*([0-9.]+)\s*V", res.get("stdout", ""))
    if m:
        try:
            pmic = float(m.group(1))
            if 0.0 < pmic <= 10.0:
                data["pmic_ext5v"] = round(pmic, 2)
        except Exception:
            pass
    if data["pmic_ext5v"] is not None and data["pmic_ext5v"] < cfg["pmic_min_voltage"]:
        warnings.append(
            f"5-volt supply looks low at {data['pmic_ext5v']:.2f} volts"
        )

    temp = data["temp_c"]
    if temp is not None:
        if temp >= cfg["temp_critical_c"]:
            warnings.insert(0, f"CPU temperature is critical at {temp:.1f} degrees Celsius")
        elif temp >= cfg["temp_warn_c"]:
            warnings.insert(0, f"CPU temperature is high at {temp:.1f} degrees Celsius")
    avail = data["mem_available_mb"]
    if avail is not None and avail < cfg["mem_warn_mb"]:
        warnings.append(f"available memory is low at {avail} megabytes")
    return data


def collect_storage(config=None):
    cfg = _coerce_config(config)
    warnings = []
    data = {
        "total_bytes": None,
        "used_bytes": None,
        "free_bytes": None,
        "used_percent": None,
        "warnings": warnings,
    }
    try:
        usage = shutil.disk_usage("/")
        data.update({
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
            "used_percent": round(usage.used / usage.total * 100.0, 1) if usage.total else None,
        })
    except Exception:
        warnings.append("storage usage is unavailable")
    pct = data["used_percent"]
    if pct is not None:
        if pct >= cfg["storage_critical_percent"]:
            warnings.insert(0, f"storage is critically full at {pct:.0f} percent")
        elif pct >= cfg["storage_warn_percent"]:
            warnings.insert(0, f"storage is almost full at {pct:.0f} percent")
    return data


def _parse_ip_json(payload):
    try:
        data = json.loads(payload or "[]")
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _is_private_ipv4(value):
    try:
        addr = ipaddress.IPv4Address(value)
    except Exception:
        return False
    return bool(
        addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_unspecified
    )


_VIRTUAL_IFACE_PREFIXES = (
    "lo",
    "docker",
    "veth",
    "br-",
    "virbr",
    "lxcbr",
    "tailscale",
    "wg",
    "tun",
    "tap",
)


def _is_virtual_interface(name):
    low = str(name or "").lower()
    if not low or low == "lo":
        return True
    return any(low.startswith(prefix) for prefix in _VIRTUAL_IFACE_PREFIXES)


def collect_ip(config=None):
    warnings = []
    data = {
        "ipv4": None,
        "interface": None,
        "prefixlen": None,
        "default_interface": None,
        "warnings": warnings,
    }
    route_payload = _run_cmd(["ip", "-j", "route", "show", "default"], timeout=1.0)
    routes = _parse_ip_json(route_payload.get("stdout"))
    default_iface = None
    default_prefsrc = None
    if routes:
        for route in routes:
            if not isinstance(route, dict):
                continue
            dev = route.get("dev")
            if dev and not _is_virtual_interface(dev):
                default_iface = dev
                default_prefsrc = route.get("prefsrc")
                break
    data["default_interface"] = default_iface

    addr_payload = _run_cmd(["ip", "-j", "-4", "addr", "show"], timeout=1.0)
    addrs = _parse_ip_json(addr_payload.get("stdout"))
    candidates = []
    for iface in addrs:
        if not isinstance(iface, dict):
            continue
        name = iface.get("ifname")
        if not name or _is_virtual_interface(name):
            continue
        operstate = str(iface.get("operstate") or "").upper()
        if operstate == "DOWN":
            continue
        for info in iface.get("addr_info", []) or []:
            if not isinstance(info, dict) or info.get("family") != "inet":
                continue
            local = info.get("local")
            if _is_private_ipv4(local):
                candidates.append((name, local, info.get("prefixlen")))
    chosen = None
    if default_iface:
        for cand in candidates:
            if cand[0] == default_iface:
                chosen = cand
                break
    if chosen is None and candidates:
        chosen = candidates[0]
    if chosen:
        data["interface"], data["ipv4"], data["prefixlen"] = chosen
    elif default_prefsrc and _is_private_ipv4(default_prefsrc) and default_iface:
        data["interface"] = default_iface
        data["ipv4"] = default_prefsrc
    else:
        warnings.append("I do not have a private local IPv4 address right now")
    return data


def collect_network(config=None):
    cfg = _coerce_config(config)
    warnings = []
    ip_data = collect_ip(cfg)
    iface = ip_data.get("interface") or ip_data.get("default_interface")
    connection_type = None
    interface_state = None
    if iface:
        state = _read_text(f"/sys/class/net/{iface}/operstate")
        if state:
            interface_state = state.lower()
        if iface.startswith("wl") or "wifi" in iface:
            connection_type = "Wi-Fi"
        elif iface.startswith("en") or iface.startswith("eth"):
            connection_type = "ethernet"
    nmcli = _run_cmd(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status"], timeout=1.0)
    if nmcli.get("ok"):
        for line in nmcli.get("stdout", "").splitlines():
            parts = line.split(":", 2)
            if len(parts) < 3:
                continue
            dev, dev_type, state = parts
            if dev != iface:
                continue
            interface_state = state.split()[0].lower() if state else interface_state
            if dev_type == "wifi":
                connection_type = "Wi-Fi"
            elif dev_type == "ethernet":
                connection_type = "ethernet"
            break

    host = cfg["internet_probe_host"]
    port = cfg["internet_probe_port"]
    timeout = cfg["internet_probe_timeout"]
    probe_start = time.monotonic()
    online = False
    probe_error = None
    try:
        with socket.create_connection((host, port), timeout=timeout):
            online = True
    except Exception as exc:
        probe_error = type(exc).__name__
    probe_latency_ms = round((time.monotonic() - probe_start) * 1000.0, 1) if online else None
    local_network_up = bool(
        iface and (ip_data.get("ipv4") or ip_data.get("default_interface"))
    )
    if not online:
        warnings.append("I cannot reach the internet right now")
    if not local_network_up:
        warnings.append("no local network connection is up right now")
    return {
        "online": online,
        "probe_latency_ms": probe_latency_ms,
        "probe_error": probe_error,
        "interface": iface,
        "interface_state": interface_state,
        "connection_type": connection_type or "network",
        "local_network_up": local_network_up,
        "warnings": warnings,
    }


def _motor_status(timeout=0.7):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(robot_ipc.MOTOR_SOCKET)
            sock.sendall(json.dumps({"action": "get_status"}).encode("utf-8"))
            raw = sock.recv(4096).decode("utf-8")
        data = json.loads(raw)
        if data.get("status") == "ok":
            return {"ok": True, **data}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}
    return {"ok": False, "error": "invalid_response"}


_AUDIO_CARD_RE = re.compile(
    r"card\s+(\d+):[^\n]*(?:USB Audio|USB-Audio|Calisto|Plantronics|Poly|Jabra|Speakerphone)",
    re.IGNORECASE,
)
_PLAYBACK_MIXER_CONTROLS = ("Speaker", "PCM", "Master")


def _find_audio_card(text):
    match = _AUDIO_CARD_RE.search(text or "")
    return int(match.group(1)) if match else None


def _check_audio():
    playback = _run_cmd(["aplay", "-l"], timeout=0.8)
    capture = _run_cmd(["arecord", "-l"], timeout=0.8)
    playback_text = playback.get("stdout", "")
    capture_text = capture.get("stdout", "")
    playback_card = _find_audio_card(playback_text) if playback.get("ok") else None
    capture_card = _find_audio_card(capture_text) if capture.get("ok") else None
    playback_ok = playback_card is not None
    capture_ok = capture_card is not None
    capture_busy = bool(re.search(r"Subdevices:\s*0/\d+", capture_text))
    mixer_card = playback_card if playback_card is not None else 0
    mixer_text = ""
    mixer_control = None
    for control in _PLAYBACK_MIXER_CONTROLS:
        mixer = _run_cmd(["amixer", "-c", str(mixer_card), "sget", control], timeout=0.8)
        candidate = mixer.get("stdout", "") if mixer.get("ok") else ""
        if candidate:
            mixer_text = candidate
            mixer_control = control
            break
    mixer_ok = bool(mixer_text)
    speaker_on = "[on]" in mixer_text
    speaker_muted = "[off]" in mixer_text and not speaker_on
    percent = None
    m = re.search(r"\[(\d+)%\]", mixer_text)
    if m:
        percent = int(m.group(1))
    warnings = []
    if not playback_ok:
        warnings.append("speaker output device is not detected")
    elif speaker_muted:
        warnings.append("speaker is muted")
    elif playback_ok and not mixer_ok:
        warnings.append("speaker volume state is unavailable")
    if not capture_ok:
        warnings.append("microphone input device is not detected")
    return {
        "playback_ok": playback_ok,
        "capture_ok": capture_ok,
        "capture_busy": capture_busy,
        "playback_card": playback_card,
        "capture_card": capture_card,
        "mixer_ok": mixer_ok,
        "mixer_control": mixer_control,
        "speaker_on": speaker_on,
        "speaker_muted": speaker_muted,
        "speaker_percent": percent,
        "warnings": warnings,
    }


def _check_camera():
    res = _run_first_available(
        [["rpicam-hello", "--list-cameras"], ["libcamera-hello", "--list-cameras"]],
        timeout=1.8,
    )
    text = (res.get("stdout", "") + "\n" + res.get("stderr", "")).strip()
    models = re.findall(r"^\s*\d+\s*:\s*(\S+)", text, re.MULTILINE)
    ok = bool(
        res.get("ok")
        and models
        and "no cameras available" not in text.lower()
        and "no camera" not in text.lower()
    )
    return {
        "ok": ok,
        "models": models,
        "available": bool(res.get("ok")),
        "warning": None if ok else "camera is not detected",
    }


def _camera_capture_test():
    path = None
    try:
        rotation_arg = "0"
        try:
            import camera_hub
            try:
                rotation_arg = "180" if camera_hub.is_camera_rotation_180_enabled() else "0"
            except Exception:
                rotation_arg = "0"
            if camera_hub.is_hub_enabled():
                hub_data, _ = camera_hub.hub_capture_bytes(
                    width=336,
                    height=252,
                    quality=85,
                    timeout=6.0,
                )
                if (
                    hub_data
                    and len(hub_data) > 2000
                    and hub_data.startswith(b"\xff\xd8")
                    and hub_data.endswith(b"\xff\xd9")
                ):
                    return {
                        "ok": True,
                        "bytes": len(hub_data),
                        "source": "camera_hub",
                        "error": None,
                    }
        except ImportError:
            pass
        with tempfile.NamedTemporaryFile(prefix="pulse-camera-", suffix=".jpg", delete=False) as f:
            path = f.name
        try:
            from camera_lease import camera_capture_slot
            slot_cm = camera_capture_slot(timeout=8.0, wait_for_stream=6.0)
        except ImportError:
            from contextlib import nullcontext
            slot_cm = nullcontext(True)
        with slot_cm as acquired:
            if not acquired:
                return {"ok": False, "error": "camera_busy"}
            res = _run_first_available(
                [
                    [
                        "rpicam-still", "-o", path, "-t", "350",
                        "--width", "336", "--height", "252",
                        "--rotation", rotation_arg, "--nopreview",
                    ],
                    [
                        "libcamera-still", "-o", path, "-t", "350",
                        "--width", "336", "--height", "252",
                        "--rotation", rotation_arg, "--nopreview",
                    ],
                ],
                timeout=8.0,
            )
        if not res.get("ok") or not path:
            return {"ok": False, "error": "capture_failed"}
        try:
            data = Path(path).read_bytes()
        except Exception:
            return {"ok": False, "error": "read_failed"}
        ok = len(data) > 2000 and data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")
        return {
            "ok": ok,
            "bytes": len(data),
            "source": "rpicam_fallback",
            "error": None if ok else "invalid_jpeg",
        }
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}
    finally:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


def _read_ipc_status():
    try:
        state = json.loads(Path(robot_ipc.STATE_FILE).read_text(encoding="utf-8"))
        motion = json.loads(Path(robot_ipc.MOTION_FILE).read_text(encoding="utf-8"))
        ok = (
            isinstance(state, dict)
            and "state" in state
            and isinstance(motion, dict)
            and "action" in motion
        )
        return {
            "ok": ok,
            "state": state.get("state") if isinstance(state, dict) else None,
            "motion": motion.get("action") if isinstance(motion, dict) else None,
        }
    except Exception:
        return {"ok": False, "state": None, "motion": None}


def _check_services(timeout=1.5):
    res = _run_cmd(["systemctl", "is-active", *SERVICE_NAMES], timeout=timeout)
    lines = [line.strip() for line in res.get("stdout", "").splitlines() if line.strip()]
    if len(lines) == len(SERVICE_NAMES):
        return {name: (state == "active") for name, state in zip(SERVICE_NAMES, lines)}
    if res.get("missing") or res.get("timeout") or not lines:
        return {name: None for name in SERVICE_NAMES}
    services = {}
    for name in SERVICE_NAMES:
        single = _run_cmd(["systemctl", "is-active", name], timeout=0.5)
        state = (single.get("stdout", "").splitlines() or [""])[0].strip()
        services[name] = (state == "active") if state else None
    return services


def _check_usb_devices():
    res = _run_cmd(["lsusb"], timeout=0.8)
    devices = []
    if res.get("ok"):
        for line in res.get("stdout", "").splitlines():
            parts = line.split("ID ", 1)
            if len(parts) == 2:
                devices.append(parts[1].strip())
    return bool(res.get("ok")), devices


def collect_devices(config=None, full_test=False):
    cfg = _coerce_config(config)
    warnings = []

    def _safe(fn, fallback):
        try:
            return fn()
        except Exception:  # pragma: no cover - defensive
            return fallback

    audio_fallback = {
        "playback_ok": False,
        "capture_ok": False,
        "capture_busy": False,
        "playback_card": None,
        "capture_card": None,
        "mixer_ok": False,
        "speaker_on": False,
        "speaker_muted": False,
        "speaker_percent": None,
        "warnings": [],
    }
    camera_fallback = {"ok": False, "models": [], "available": False, "warning": None}
    with ThreadPoolExecutor(max_workers=6) as pool:
        f_services = pool.submit(_safe, _check_services, {})
        f_llama = pool.submit(
            _safe, lambda: _http_health(cfg["llama_health_url"], timeout=0.6), False
        )
        f_motor = pool.submit(_safe, _motor_status, {"ok": False})
        f_audio = pool.submit(_safe, _check_audio, audio_fallback)
        f_camera = pool.submit(_safe, _check_camera, camera_fallback)
        f_ipc = pool.submit(_safe, _read_ipc_status, {"ok": False, "state": None, "motion": None})
        f_usb = pool.submit(_safe, _check_usb_devices, (False, []))

        services = f_services.result()
        llama_health = bool(f_llama.result())
        motor = f_motor.result()
        audio = f_audio.result()
        camera = f_camera.result()
        ipc = f_ipc.result()
        usb_ok, usb_devices = f_usb.result()

    if not isinstance(services, dict):
        services = {}
    if not isinstance(motor, dict):
        motor = {"ok": False}
    if not isinstance(audio, dict):
        audio = audio_fallback
    if not isinstance(camera, dict):
        camera = camera_fallback
    if not isinstance(ipc, dict):
        ipc = {"ok": False, "state": None, "motion": None}
    if not isinstance(usb_devices, list):
        usb_devices = []
    services = {name: services.get(name) for name in SERVICE_NAMES}
    services_active = sum(1 for value in services.values() if value is True)
    failed_services = [name for name, value in services.items() if value is False]
    unknown_services = [name for name, value in services.items() if value is None]
    if failed_services:
        labels = [SERVICE_LABELS.get(name, name) for name in failed_services]
        warnings.append("services not running: " + ", ".join(labels))
    if unknown_services and len(unknown_services) == len(SERVICE_NAMES):
        warnings.append("service status is unavailable")
    elif unknown_services:
        labels = [SERVICE_LABELS.get(name, name) for name in unknown_services]
        warnings.append("service status is unavailable for: " + ", ".join(labels))

    if not llama_health and "llama-server" not in failed_services:
        warnings.append("the language model server health check failed")

    motor_ok = bool(motor.get("ok"))
    if not motor_ok:
        warnings.append("the motor controller is not responding")
    left = motor.get("distance_left_cm") if motor_ok else None
    right = motor.get("distance_right_cm") if motor_ok else None
    ultrasonic_ok = (
        motor_ok
        and isinstance(left, (int, float))
        and isinstance(right, (int, float))
        and left > 0
        and right > 0
    )
    if motor_ok and not ultrasonic_ok:
        warnings.append("ultrasonic sensor readings are unavailable")

    warnings.extend(audio.get("warnings", []))
    if not camera.get("ok") and camera.get("warning"):
        warnings.append(camera["warning"])
    if not ipc.get("ok"):
        warnings.append("runtime state files are missing or invalid")

    deep = {}
    if full_test:
        if camera.get("ok"):
            capture = _camera_capture_test()
            deep["camera_capture"] = capture
            if not capture.get("ok"):
                warnings.append("full camera capture test failed")
        else:
            deep["camera_capture"] = {
                "ok": False,
                "error": "skipped_camera_missing",
                "skipped": True,
            }

    return {
        "services": services,
        "services_active": services_active,
        "services_total": len(SERVICE_NAMES),
        "failed_services": failed_services,
        "unknown_services": unknown_services,
        "llama_health": llama_health,
        "motor": motor,
        "motor_ok": motor_ok,
        "ultrasonic_ok": ultrasonic_ok,
        "audio": audio,
        "camera": camera,
        "ipc": ipc,
        "usb_ok": usb_ok,
        "usb": usb_devices,
        "full_test": bool(full_test),
        "deep": deep,
        "warnings": warnings,
    }


def collect_system_info():
    model = _read_text("/proc/device-tree/model")
    if not model:
        cpuinfo = _read_text("/proc/cpuinfo") or ""
        m = re.search(r"^Model\s*:\s*(.+)$", cpuinfo, re.MULTILINE)
        model = m.group(1).strip() if m else None
    if model:
        model = model.replace("\x00", "").strip()
    os_name = None
    os_text = _read_text("/etc/os-release") or ""
    m = re.search(r'^PRETTY_NAME="?([^"\n]+)"?$', os_text, re.MULTILINE)
    if m:
        os_name = m.group(1).strip()
    try:
        hostname = socket.gethostname()
    except Exception:
        hostname = None
    return {
        "model": model,
        "os": os_name,
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "hostname": hostname,
    }


# ---------------------------------------------------------------------------
# Spoken formatting
# ---------------------------------------------------------------------------


def _fmt_number(value, decimals=1):
    text = f"{value:.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _fmt_temp(temp):
    return "unknown" if temp is None else f"{_fmt_number(temp)} degrees Celsius"


def _fmt_gb_from_mb(mb):
    if mb is None:
        return "unknown"
    if mb >= 1024:
        return f"{_fmt_number(mb / 1024.0)} gigabytes"
    return f"{int(mb)} megabytes"


def _fmt_bytes(n):
    if n is None:
        return "unknown"
    value = float(n)
    for suffix in ("bytes", "kilobytes", "megabytes", "gigabytes", "terabytes"):
        if value < 1024.0 or suffix == "terabytes":
            if suffix == "bytes":
                return f"{int(value)} bytes"
            return f"{_fmt_number(value)} {suffix}"
        value /= 1024.0
    return f"{_fmt_number(value)} terabytes"


def _fmt_duration(seconds):
    if seconds is None:
        return "unknown"
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} seconds"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minute" + ("" if minutes == 1 else "s")
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        text = f"{hours} hour" + ("" if hours == 1 else "s")
        if minutes:
            text += f" and {minutes} minute" + ("" if minutes == 1 else "s")
        return text
    days, hours = divmod(hours, 24)
    return f"{days} day" + ("" if days == 1 else "s")


def _fmt_vitals_focused(data, focus, compact=False):
    if focus == "temperature":
        temp = data.get("temp_c")
        if temp is None:
            return "I cannot read my CPU temperature right now."
        warn = next((w for w in data.get("warnings", []) if "temperature" in w), None)
        if warn:
            return warn.rstrip(".") + "."
        return f"My CPU temperature is {_fmt_temp(temp)}."
    if focus == "memory":
        avail = data.get("mem_available_mb")
        total = data.get("mem_total_mb")
        if avail is None:
            return "I cannot read my memory usage right now."
        warn = next((w for w in data.get("warnings", []) if "memory" in w), None)
        if warn:
            if total is not None:
                return f"{warn.rstrip('.')}: about {_fmt_gb_from_mb(avail)} of {_fmt_gb_from_mb(total)} available."
            return warn.rstrip(".") + "."
        if total is not None:
            return (
                f"I have about {_fmt_gb_from_mb(avail)} of memory available "
                f"out of {_fmt_gb_from_mb(total)}."
            )
        return f"I have about {_fmt_gb_from_mb(avail)} of memory available."
    if focus == "swap":
        total = data.get("swap_total_mb")
        free = data.get("swap_free_mb")
        if total is None:
            return "I cannot read my swap usage right now."
        if total == 0:
            return "Swap is not configured."
        used = max(0, total - free) if free is not None else None
        if used is None:
            return f"Swap has {_fmt_gb_from_mb(total)} total."
        if used == 0:
            return f"Swap is not in use; it has {_fmt_gb_from_mb(total)} total."
        return f"Swap is using about {_fmt_gb_from_mb(used)} of {_fmt_gb_from_mb(total)}."
    if focus == "uptime":
        if data.get("uptime_s") is None:
            return "I cannot read my uptime right now."
        return f"I have been up for about {_fmt_duration(data['uptime_s'])}."
    if focus == "throttle":
        if data.get("throttle_mask") is None:
            return "I cannot read my throttling status right now."
        current = data.get("throttle_current") or []
        occurred = data.get("throttle_occurred") or []
        if current:
            return "Power or thermal throttling is active right now: " + ", ".join(current) + "."
        if occurred:
            return "No current throttling, but " + ", ".join(occurred) + " occurred since boot."
        return "No, power and thermal throttling are clear right now."
    if focus == "power":
        pmic = data.get("pmic_ext5v")
        warn = next((w for w in data.get("warnings", []) if "5-volt supply" in w), None)
        if pmic is None:
            first = "I cannot read my 5-volt input rail right now."
        elif warn:
            first = warn.rstrip(".") + "."
        else:
            first = f"My 5-volt input rail is at about {pmic:.2f} volts."
        caveat = "I cannot measure the motor battery yet because I do not have a battery voltage sensor."
        if compact:
            return first.rstrip(".") + "; " + caveat
        return first + " " + caveat
    if focus == "cpu":
        freq = data.get("cpu_freq_mhz")
        load = data.get("loadavg")
        bits = []
        if freq is not None:
            bits.append(f"running at about {freq / 1000.0:.2f} gigahertz")
        if load:
            bits.append(f"load average {load[0]:.2f}")
        return ("My CPU is " + " with ".join(bits) + ".") if bits else "I cannot read my CPU status right now."
    return None


def _format_vitals(data, focuses=(), compact=False):
    warnings = data.get("warnings", [])
    if "general" in focuses or not focuses:
        focused = []
    else:
        focused = [focus for focus in focuses if focus not in ("", "general")]
    if focused:
        parts = []
        for focus in focused[:2]:
            text = _fmt_vitals_focused(data, focus, compact=compact or len(focused) > 1)
            if text:
                parts.append(text)
        if len(parts) == 1:
            return parts[0]
        if parts:
            return _combine_spoken(parts, [False] * len(parts))
        focused = []

    temp = data.get("temp_c")
    avail = data.get("mem_available_mb")
    total = data.get("mem_total_mb")
    uptime = data.get("uptime_s")
    throttle_mask = data.get("throttle_mask")
    current = data.get("throttle_current") or []
    occurred = data.get("throttle_occurred") or []
    if warnings:
        first = warnings[0].rstrip(".") + "."
        details = []
        if temp is not None:
            details.append(f"temperature {_fmt_temp(temp)}")
        if avail is not None:
            details.append(f"memory available {_fmt_gb_from_mb(avail)}")
        if uptime is not None and not compact:
            details.append(f"uptime {_fmt_duration(uptime)}")
        if not details:
            return first
        return first + " " + "; ".join(details).capitalize() + "."

    bits = []
    if temp is not None:
        bits.append(f"I'm at {_fmt_temp(temp)}")
    if throttle_mask == "0x0":
        bits.append("with no power or thermal throttling")
    elif current:
        bits.append("with a power or thermal warning")
    elif occurred:
        bits.append("with a previous power or thermal warning since boot")
    if avail is not None:
        mem = f"about {_fmt_gb_from_mb(avail)} of RAM available"
        if total is not None:
            mem += f" out of {_fmt_gb_from_mb(total)}"
        bits.append(f"and I have {mem}")
    sentence1 = ", ".join(bits) + "." if bits else "I could not read my core vitals right now."
    if compact:
        return sentence1
    if uptime is not None and bits:
        return sentence1 + f" I've been up for about {_fmt_duration(uptime)}."
    return sentence1


def _format_storage(data, focuses=()):
    pct = data.get("used_percent")
    used = data.get("used_bytes")
    total = data.get("total_bytes")
    free = data.get("free_bytes")
    warnings = data.get("warnings", [])
    if pct is None:
        return (warnings[0].rstrip(".") + ".") if warnings else "I cannot read storage usage right now."
    if "full" in focuses:
        warn = warnings[0] if warnings else ""
        if "critically" in warn:
            return (
                f"Yes, storage is critically full at {pct:.0f} percent, "
                f"with {_fmt_bytes(free)} free."
            )
        if "almost" in warn:
            return (
                f"Storage is almost full at {pct:.0f} percent, "
                f"with {_fmt_bytes(free)} free."
            )
        return (
            f"No, storage is only {pct:.0f} percent used, "
            f"with {_fmt_bytes(free)} free."
        )
    if warnings:
        warn = warnings[0].rstrip(".")
        if free is not None and total is not None:
            return f"{warn}: about {_fmt_bytes(used)} used of {_fmt_bytes(total)}, with {_fmt_bytes(free)} free."
        return warn + "."
    return (
        f"Storage is {pct:.0f} percent used: about {_fmt_bytes(used)} used of "
        f"{_fmt_bytes(total)}, with {_fmt_bytes(free)} free."
    )


def _format_network(data):
    if data.get("online"):
        conn = data.get("connection_type") or "network"
        if conn in ("Wi-Fi", "ethernet"):
            return f"Yes, I'm online through {conn}."
        return "Yes, I'm online."
    if data.get("local_network_up"):
        return "No, I cannot reach the internet right now, but my local network is up."
    return "No, I'm offline right now."


def _format_ip(data):
    if data.get("ipv4"):
        iface = data.get("interface")
        return f"My local address is {data['ipv4']}" + (f" on {iface}." if iface else ".")
    return "I do not have a private local IPv4 address right now."


def _device_target_clauses(data, target):
    audio = data.get("audio", {})
    camera = data.get("camera", {})
    motor = data.get("motor", {})
    services = data.get("services", {})
    if target == "camera":
        if camera.get("ok"):
            capture = (data.get("deep") or {}).get("camera_capture") or {}
            if data.get("full_test") and capture.get("ok"):
                return True, "my camera is present and the capture test passed"
            return True, "my camera is present"
        return False, "I cannot detect my camera right now"
    if target == "microphone":
        if audio.get("capture_ok"):
            if audio.get("capture_busy"):
                return True, "my microphone is present and in use by the assistant"
            return True, "my microphone is present"
        return False, "I cannot detect my microphone right now"
    if target == "speaker":
        if audio.get("playback_ok"):
            if audio.get("speaker_muted"):
                return False, "my speaker is connected but muted"
            percent = audio.get("speaker_percent")
            if audio.get("speaker_on") and percent is not None:
                return True, f"my speaker is connected and on at {percent} percent"
            return True, "my speaker is connected"
        return False, "I cannot detect my speaker right now"
    if target == "audio":
        if audio.get("playback_ok") and audio.get("capture_ok"):
            bits = ["my USB audio is present"]
            if audio.get("speaker_muted"):
                bits.append("the speaker is muted")
            else:
                percent = audio.get("speaker_percent")
                if audio.get("speaker_on") and percent is not None:
                    bits.append(f"the speaker is on at {percent} percent")
            if audio.get("capture_busy"):
                bits.append("the microphone is present and in use by the assistant")
            else:
                bits.append("the microphone is present")
            return True, " and ".join(bits)
        if audio.get("playback_ok"):
            return False, "my speaker is present, but I cannot detect my microphone right now"
        if audio.get("capture_ok"):
            return False, "my microphone is present, but I cannot detect my speaker right now"
        return False, "I cannot detect the USB audio adapter right now"
    if target == "motors":
        if motor.get("ok"):
            return True, "my motor controller is responding"
        return False, "my motor controller is not responding right now"
    if target == "sensors":
        if data.get("ultrasonic_ok"):
            left = motor.get("distance_left_cm", 0.0)
            right = motor.get("distance_right_cm", 0.0)
            return True, (
                f"my ultrasonic sensors are responding with left {left:.0f} centimeters "
                f"and right {right:.0f} centimeters"
            )
        return False, "I cannot read my ultrasonic sensors right now"
    if target == "display":
        if services.get("shatrox-display") is True and data.get("ipc", {}).get("ok"):
            return True, "my display service is running"
        return False, "my display service is not running"
    if target == "buttons":
        if services.get("shatrox-buttons") is True:
            return True, "my button monitor service is running"
        return False, "my button monitor service is not running"
    if target == "services":
        failed = data.get("failed_services") or []
        if not failed and data.get("unknown_services"):
            return False, "I cannot read the status of all services"
        if not failed:
            return True, f"all {data.get('services_total', 0)} services are active"
        labels = [SERVICE_LABELS.get(name, name) for name in failed]
        return False, "not running: " + ", ".join(labels)
    if target == "usb":
        if data.get("usb_ok"):
            count = len(data.get("usb") or [])
            noun = "device" if count == 1 else "devices"
            if audio.get("playback_ok") or audio.get("capture_ok"):
                return True, f"USB audio is detected along with {count} USB {noun}"
            return True, f"I see {count} USB {noun}"
        return False, "I cannot list USB devices right now"
    return None


def _format_device_summary(data, compact=False):
    warnings = data.get("warnings", [])
    if warnings:
        if len(warnings) > 2:
            first = (
                f"I found {len(warnings)} device issues, including "
                + warnings[0].rstrip(".")
                + " and "
                + warnings[1].rstrip(".")
                + "."
            )
            return first
        if len(warnings) == 2:
            return warnings[0].rstrip(".") + ". " + warnings[1].rstrip(".") + "."
        return warnings[0].rstrip(".") + ". Other core services and devices are responding."
    count = data.get("services_active", 0)
    summary = (
        f"All {count} services are running, and the motor controller, ultrasonic sensors, "
        f"camera, display, and USB audio are present."
    )
    if data.get("full_test"):
        summary = "Full diagnostic checks passed: " + summary[0].lower() + summary[1:]
        summary = summary.replace(
            "are present.", "are present, and the camera capture test passed."
        )
    if compact:
        return summary
    return summary + " No hardware problems detected."


def _format_devices(data, targets=(), compact=False):
    if targets:
        results = []
        for target in targets[:4]:
            item = _device_target_clauses(data, target)
            if item:
                results.append(item)
        if results:
            failures = [text for ok, text in results if not ok]
            successes = [text for ok, text in results if ok]
            if failures:
                cap_failures = [
                    text[0].upper() + text[1:] if text else text for text in failures
                ]
                if len(cap_failures) == 1 and not successes:
                    return cap_failures[0].rstrip(".") + "."
                if len(cap_failures) == 1:
                    return (
                        cap_failures[0].rstrip(".") + ". Other checked devices are responding."
                    )
                return "Device issues: " + "; ".join(cap_failures[:2]) + "."
            if len(successes) == 1:
                return successes[0][0].upper() + successes[0][1:] + "."
            if len(successes) == 2:
                return (
                    successes[0][0].upper() + successes[0][1:] + ", and " + successes[1] + "."
                )
            clauses = [successes[0][0].upper() + successes[0][1:]] + successes[1:-1]
            return ", ".join(clauses) + ", and " + successes[-1] + "."
    return _format_device_summary(data, compact=compact)


def _format_system_info(data, focuses=()):
    focused = [focus for focus in focuses if focus not in ("", "general")]
    if len(focused) == 1:
        focus = focused[0]
        if focus == "hostname":
            return f"My hostname is {data.get('hostname') or 'unknown'}."
        if focus == "model":
            return f"I am running on {data.get('model') or 'an unknown device'}."
        if focus == "system":
            os_name = re.sub(r"\(([^)]+)\)", r"\1", data.get("os") or "")
            bits = []
            if os_name:
                bits.append(os_name)
            if data.get("kernel"):
                bits.append(f"kernel {data['kernel']}")
            return ("I am running " + ", ".join(bits) + ".") if bits else (
                "I cannot read my software version right now."
            )
    bits = []
    if data.get("model"):
        bits.append(data["model"])
    if data.get("os"):
        bits.append(re.sub(r"\(([^)]+)\)", r"\1", data["os"]))
    if data.get("kernel"):
        bits.append(f"kernel {data['kernel']}")
    return ("I am running on " + ", ".join(bits) + ".") if bits else (
        "I cannot read my system information right now."
    )


def _format_self_check(results):
    warnings = []
    for data in results.values():
        warnings.extend(data.get("warnings", []))
    if warnings:
        if len(warnings) == 1:
            return warnings[0].rstrip(".") + ". Other core checks are healthy."
        first = "I found issues: " + "; ".join(w.rstrip(".") for w in warnings[:2])
        if len(warnings) > 2:
            first += "; plus " + str(len(warnings) - 2) + " more"
        return first + "."
    return (
        "Self-check looks good: temperature, memory, storage, network, and devices "
        "are healthy, with no warnings."
    )


def _format_full_test(results):
    warnings = []
    for data in results.values():
        warnings.extend(data.get("warnings", []))
    if warnings:
        if len(warnings) == 1:
            return warnings[0].rstrip(".") + ". Other core checks passed."
        first = "Full diagnostic found issues: " + "; ".join(
            w.rstrip(".") for w in warnings[:2]
        )
        if len(warnings) > 2:
            first += "; plus " + str(len(warnings) - 2) + " more"
        return first + "."
    return (
        "Full diagnostic passed: vitals, storage, network, devices, and camera capture "
        "are healthy, with no warnings."
    )


def _split_sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]


def _combine_spoken(parts, warning_flags, max_sentences=2):
    """Combine part text into at most max_sentences, warning-bearing parts first."""
    items = [
        (bool(flag), text.strip())
        for flag, text in zip(warning_flags, parts)
        if text and text.strip()
    ]
    if not items:
        return "I could not read that diagnostic right now."
    items.sort(key=lambda item: 0 if item[0] else 1)
    sentences = []
    for _, text in items:
        sentences.extend(_split_sentences(text))
    if not sentences:
        return "I could not read that diagnostic right now."
    if len(sentences) <= max_sentences:
        return " ".join(sentences)
    first = sentences[0]
    rest = [s.rstrip(".!?") for s in sentences[1:]]
    return first + " " + "; ".join(rest) + "."


def _finalize_spoken(text):
    spoken = re.sub(r"[^\x20-\x7e]", "", text or "")
    spoken = re.sub(r"\s+", " ", spoken).strip()
    if spoken:
        spoken = spoken[0].upper() + spoken[1:]
    if spoken and spoken[-1] not in ".!?":
        spoken += "."
    return spoken


# ---------------------------------------------------------------------------
# Runner / formatting
# ---------------------------------------------------------------------------


def _run_collector(intent, cfg, full_test):
    if intent == "vitals":
        return collect_vitals(cfg)
    if intent == "storage":
        return collect_storage(cfg)
    if intent == "network":
        return collect_network(cfg)
    if intent == "ip":
        return collect_ip(cfg)
    if intent == "devices":
        return collect_devices(cfg, full_test=full_test)
    if intent == "system_info":
        return collect_system_info()
    return {"warnings": [f"unknown diagnostic {intent}"]}


def _run_intents(
    intents,
    config=None,
    full_test=False,
    focuses=None,
    device_targets=(),
    parse_latency_ms=0.0,
    matched_rules=(),
    confidence=0.0,
):
    cfg = _coerce_config(config)
    t0 = time.monotonic()
    requested = [intent for intent in intents if intent in KNOWN_INTENTS]
    focuses = focuses or {}
    extras = [
        intent for intent in requested
        if intent not in ("self_check", "vitals", "storage", "network", "devices")
    ]
    if full_test or "self_check" in requested:
        run_intents = ["vitals", "storage", "network", "devices"] + extras
    else:
        run_intents = requested
    run_intents = list(dict.fromkeys(run_intents))

    def _run(intent):
        started = time.monotonic()
        try:
            data = _run_collector(intent, cfg, full_test)
        except Exception as exc:  # pragma: no cover - defensive
            data = {"warnings": [f"diagnostic check failed: {type(exc).__name__}"]}
        data = dict(data)
        return intent, data, round((time.monotonic() - started) * 1000.0, 1)

    data_by_intent = {}
    collector_timings = {}
    if len(run_intents) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(run_intents))) as pool:
            futures = [pool.submit(_run, intent) for intent in run_intents]
            for fut in futures:
                intent, data, elapsed = fut.result()
                data_by_intent[intent] = data
                collector_timings[intent] = elapsed
    else:
        for intent in run_intents:
            _, data, elapsed = _run(intent)
            data_by_intent[intent] = data
            collector_timings[intent] = elapsed

    warnings = []
    seen_warnings = set()
    for intent in run_intents:
        for warning in data_by_intent.get(intent, {}).get("warnings", []):
            if warning not in seen_warnings:
                warnings.append(warning)
                seen_warnings.add(warning)

    base_intents = ("vitals", "storage", "network", "devices")
    if full_test:
        base_results = {k: data_by_intent[k] for k in base_intents if k in data_by_intent}
        parts = [_format_full_test(base_results)]
        flags = [bool(warnings)]
        for intent in extras:
            data = data_by_intent.get(intent, {})
            parts.append(_format_intent(intent, data, focuses.get(intent, ()), compact=True))
            flags.append(bool(data.get("warnings")))
        spoken = _combine_spoken(parts, flags) if extras else parts[0]
    elif "self_check" in requested:
        base_results = {k: data_by_intent[k] for k in base_intents if k in data_by_intent}
        parts = [_format_self_check(base_results)]
        flags = [any(base_results[k].get("warnings") for k in base_results)]
        for intent in extras:
            data = data_by_intent.get(intent, {})
            parts.append(_format_intent(intent, data, focuses.get(intent, ()), compact=True))
            flags.append(bool(data.get("warnings")))
        spoken = _combine_spoken(parts, flags) if extras else parts[0]
    else:
        parts = []
        flags = []
        for intent in requested:
            data = data_by_intent.get(intent, {})
            use_compact = len(requested) > 1
            parts.append(
                _format_intent(
                    intent,
                    data,
                    focuses.get(intent, ()),
                    compact=use_compact,
                    device_targets=device_targets if intent == "devices" else (),
                )
            )
            flags.append(bool(data.get("warnings")))
        spoken = _combine_spoken(parts, flags)

    spoken = _finalize_spoken(spoken)
    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
    return {
        "ok": not warnings,
        "intents": requested,
        "full_test": bool(full_test),
        "warnings": warnings,
        "warnings_count": len(warnings),
        "spoken_text": spoken,
        "latency_ms": latency_ms,
        "parse_latency_ms": round(float(parse_latency_ms), 2),
        "collector_timings_ms": collector_timings,
        "matched_rules": list(matched_rules),
        "confidence": confidence,
        "data": data_by_intent,
    }


def _format_intent(intent, data, focuses, compact=False, device_targets=()):
    if intent == "vitals":
        return _format_vitals(data, focuses, compact=compact)
    if intent == "storage":
        return _format_storage(data, focuses)
    if intent == "network":
        return _format_network(data)
    if intent == "ip":
        return _format_ip(data)
    if intent == "devices":
        return _format_devices(data, device_targets, compact=compact)
    if intent == "system_info":
        return _format_system_info(data, focuses)
    return "I could not read that diagnostic right now."


def run_command(text, config=None):
    """Parse and run a Pulse voice/text diagnostic command."""
    cfg = _coerce_config(config)
    if not cfg["enabled"]:
        return {
            "ok": False,
            "disabled": True,
            "intents": [],
            "full_test": False,
            "warnings": ["diagnostics are disabled"],
            "warnings_count": 1,
            "spoken_text": "System diagnostics are currently disabled.",
            "latency_ms": 0.0,
            "parse_latency_ms": 0.0,
            "collector_timings_ms": {},
            "matched_rules": [],
            "confidence": 0.0,
            "data": {},
        }
    parse_start = time.monotonic()
    query = parse_command(text, threshold=cfg["confidence_threshold"])
    parse_latency_ms = round((time.monotonic() - parse_start) * 1000.0, 2)
    if query is None:
        return {
            "ok": False,
            "intents": [],
            "full_test": False,
            "warnings": ["I did not recognize a system diagnostic request"],
            "warnings_count": 1,
            "spoken_text": (
                "I'm not sure which system check you mean. You can ask for vitals, storage, "
                "internet, local IP, devices, or a full diagnostic."
            ),
            "latency_ms": parse_latency_ms,
            "parse_latency_ms": parse_latency_ms,
            "collector_timings_ms": {},
            "matched_rules": [],
            "confidence": 0.0,
            "data": {},
        }
    return _run_intents(
        query.intents,
        config=cfg,
        full_test=query.full_test,
        focuses=query.focuses,
        device_targets=query.device_targets,
        parse_latency_ms=parse_latency_ms,
        matched_rules=query.matched_rules,
        confidence=query.confidence,
    )


def get_system_status(checks=None, config=None, full_test=False):
    """Structured tool-ready entry point for explicit checks (no LLM parsing).

    ``checks`` is an optional list/tuple of intents from INTENT_ORDER. With
    None, the aggregate self-check set (vitals, storage, network, devices) is
    run and summarized warning-first.
    """
    cfg = _coerce_config(config)
    if checks is None:
        requested = ["self_check"]
    else:
        if isinstance(checks, str):
            checks = [checks]
        requested = [check for check in checks if check in KNOWN_INTENTS]
        if not requested:
            requested = ["self_check"]
    focuses = {intent: ("general",) for intent in requested if intent != "self_check"}
    return _run_intents(
        requested,
        config=cfg,
        full_test=bool(full_test),
        focuses=focuses,
        confidence=1.0,
    )


if __name__ == "__main__":  # pragma: no cover - manual helper
    import sys

    query_text = " ".join(sys.argv[1:]) or "check your vitals"
    result = run_command(query_text)
    print(json.dumps({
        "ok": result["ok"],
        "intents": result["intents"],
        "full_test": result["full_test"],
        "warnings": result["warnings"],
        "spoken_text": result["spoken_text"],
        "latency_ms": result["latency_ms"],
        "parse_latency_ms": result["parse_latency_ms"],
        "collector_timings_ms": result["collector_timings_ms"],
    }, indent=2, sort_keys=True))
