#!/usr/bin/env python3
"""
Structured, privacy-aware voice-pipeline telemetry for Shatrox AI Robot.

Writes one JSON object per line with monotonic timestamps and turn IDs so
latency and reliability can be measured without changing robot behavior.
Transcripts are not written unless telemetry.include_text is explicitly true.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

SCHEMA_VERSION = 1
DEFAULT_EVENTS_FILE = "/var/log/robot-voice-metrics.jsonl"
DEFAULT_MODEL_CACHE = "/var/cache/ai-chatbot/telemetry-context.json"
MAX_STRING_CHARS = 400
MAX_FIELD_DEPTH = 4
_MAX_WRITE_ERRORS_LOGGED = 1

_TEXT_FIELDS = frozenset({
    "text", "transcript", "question", "answer", "phrase",
    "query", "prompt", "snippet", "snippets",
})
_SECRET_FIELDS = frozenset({
    "api_key", "apikey", "token", "secret", "password", "authorization",
    "brave_api_key", "tavily_api_key",
})


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except Exception:
        return None


def _read_meminfo():
    values = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if ":" not in line:
                    continue
                key, rest = line.split(":", 1)
                parts = rest.strip().split()
                if parts and parts[0].isdigit():
                    values[key] = int(parts[0])
    except Exception:
        pass
    return values


def _read_int(path):
    text = _read_text(path)
    if text is None:
        return None
    try:
        return int(text.split()[0])
    except Exception:
        return None


def _throttle_flags(mask):
    names = {
        0: "under_voltage_now",
        1: "arm_freq_capped_now",
        2: "throttled_now",
        3: "soft_temp_limit_now",
        16: "under_voltage_occurred",
        17: "arm_freq_capped_occurred",
        18: "throttled_occurred",
        19: "soft_temp_limit_occurred",
    }
    return [name for bit, name in names.items() if mask & (1 << bit)]


def snapshot_resources(include_vcgencmd=True):
    """Return lightweight Linux/Pi resource telemetry. Never raises."""
    out = {}
    try:
        temp_raw = _read_int("/sys/class/thermal/thermal_zone0/temp")
        if temp_raw is not None:
            out["temp_c"] = round(temp_raw / 1000.0, 1)
        freq_khz = _read_int("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
        if freq_khz is not None:
            out["cpu_freq_mhz"] = round(freq_khz / 1000.0, 1)
        mem = _read_meminfo()
        if "MemTotal" in mem:
            out["mem_total_mb"] = int(mem["MemTotal"] / 1024)
        if "MemAvailable" in mem:
            out["mem_available_mb"] = int(mem["MemAvailable"] / 1024)
        if "SwapTotal" in mem:
            out["swap_total_mb"] = int(mem["SwapTotal"] / 1024)
        if "SwapFree" in mem:
            out["swap_free_mb"] = int(mem["SwapFree"] / 1024)
        status = _read_text("/proc/self/status") or ""
        match = re.search(r"^VmRSS:\s+(\d+)\s+kB", status, re.MULTILINE)
        if match:
            out["process_rss_mb"] = round(int(match.group(1)) / 1024.0, 1)
        try:
            out["loadavg"] = [round(v, 2) for v in os.getloadavg()]
        except Exception:
            pass
        if include_vcgencmd and shutil.which("vcgencmd"):
            try:
                proc = subprocess.run(
                    ["vcgencmd", "get_throttled"],
                    capture_output=True,
                    text=True,
                    timeout=0.7,
                )
                match = re.search(r"throttled=(0x[0-9a-fA-F]+)", proc.stdout or "")
                if match:
                    raw = match.group(1).lower()
                    mask = int(raw, 16)
                    out["throttled_raw"] = raw
                    out["throttled"] = mask != 0
                    flags = _throttle_flags(mask)
                    if flags:
                        out["throttle_flags"] = flags
            except Exception:
                pass
    except Exception:
        pass
    return out


def snapshot_system_info():
    """Return stable platform context without hostname or network identifiers."""
    info = {
        "platform": sys.platform,
        "arch": platform.machine(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
    }
    board = _read_text("/proc/device-tree/model")
    if board:
        info["board"] = board.replace("\x00", "").strip()
    os_release = _read_text("/etc/os-release")
    if os_release:
        for line in os_release.splitlines():
            if line.startswith("PRETTY_NAME="):
                info["os"] = line.split("=", 1)[1].strip().strip('"')
                break
    return info


def file_sha256(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _read_model_cache(cache_path):
    if not cache_path:
        return {}
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_model_cache(cache_path, data):
    if not cache_path:
        return
    parent = os.path.dirname(cache_path) or "."
    try:
        os.makedirs(parent, mode=0o755, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, sort_keys=True)
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, cache_path)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    except Exception:
        pass


def resolve_model_context(model_path, cache_path=DEFAULT_MODEL_CACHE, compute_hash=True):
    """Describe a model file and return a cached SHA-256 when available."""
    if not model_path:
        return {}
    resolved = os.path.realpath(model_path)
    context = {"model_path": str(model_path), "model_realpath": resolved}
    try:
        st = os.stat(resolved)
        context["model_size_bytes"] = int(st.st_size)
        context["model_mtime_ns"] = int(st.st_mtime_ns)
    except Exception:
        return context
    if not compute_hash or not os.path.isfile(resolved):
        return context
    cache_key = f"{resolved}:{context['model_size_bytes']}:{context['model_mtime_ns']}"
    cache = _read_model_cache(cache_path)
    cached = cache.get(cache_key)
    if isinstance(cached, str) and len(cached) == 64:
        context["model_sha256"] = cached
        context["model_hash_cached"] = True
        return context
    try:
        digest = file_sha256(resolved)
        context["model_sha256"] = digest
        context["model_hash_cached"] = False
        cache[cache_key] = digest
        # Keep only the most recent few entries to bound cache growth.
        if len(cache) > 8:
            cache = dict(list(cache.items())[-8:])
        _write_model_cache(cache_path, cache)
    except Exception as exc:
        context["model_hash_error"] = type(exc).__name__
    return context


def build_runtime_context(config_path=None, script_path=None, service="ai-chatbot", version=None):
    context = {
        "service": service,
        "system": snapshot_system_info(),
    }
    if version:
        context["service_version"] = str(version)
    if config_path and os.path.isfile(config_path):
        try:
            context["config_path"] = str(config_path)
            context["config_sha256"] = file_sha256(config_path)
        except Exception:
            pass
    if script_path and os.path.isfile(script_path):
        try:
            context["service_artifact"] = os.path.basename(script_path)
            context["service_sha256"] = file_sha256(script_path)
            if "service_version" not in context:
                context["service_version"] = "artifact:" + context["service_sha256"][:12]
        except Exception:
            pass
    return context


def _json_safe(value, include_text=False, depth=0):
    if depth > MAX_FIELD_DEPTH:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, str):
        return value[:MAX_STRING_CHARS]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            key_str = str(key)
            low = key_str.lower()
            if low in _SECRET_FIELDS:
                continue
            if not include_text and low in _TEXT_FIELDS:
                continue
            result[key_str] = _json_safe(item, include_text=include_text, depth=depth + 1)
        return result
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        return [_json_safe(item, include_text=include_text, depth=depth + 1) for item in items[:100]]
    return str(value)[:MAX_STRING_CHARS]


def percentile(values, p):
    """Nearest-rank percentile for positive/zero numeric samples."""
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = max(1, min(len(ordered), int(math.ceil((p / 100.0) * len(ordered)))))
    return ordered[rank - 1]


def summarize_events(events_file):
    """Summarize a JSONL metrics file into event counts and latency percentiles."""
    event_counts = {}
    durations = {}
    outcomes = {}
    turn_ids = set()
    malformed = 0
    total = 0
    try:
        with open(events_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    malformed += 1
                    continue
                if not isinstance(item, dict):
                    malformed += 1
                    continue
                total += 1
                event = str(item.get("event", "unknown"))
                event_counts[event] = event_counts.get(event, 0) + 1
                turn_id = item.get("turn_id")
                if turn_id:
                    turn_ids.add(str(turn_id))
                if event == "turn_ended" and item.get("outcome"):
                    outcome = str(item["outcome"])
                    outcomes[outcome] = outcomes.get(outcome, 0) + 1
                for key, value in item.items():
                    if key == "mono_ms":
                        continue
                    if key.endswith("_ms") and isinstance(value, (int, float)):
                        durations.setdefault(event, {}).setdefault(key, []).append(float(value))
    except FileNotFoundError:
        return {"events_file": events_file, "exists": False, "total_events": 0}
    summary_durations = {}
    for event, fields in durations.items():
        summary_durations[event] = {}
        for key, values in fields.items():
            summary_durations[event][key] = {
                "count": len(values),
                "p50": round(float(percentile(values, 50)), 2),
                "p95": round(float(percentile(values, 95)), 2),
                "max": round(max(values), 2),
            }
    return {
        "events_file": events_file,
        "exists": True,
        "total_events": total,
        "malformed_lines": malformed,
        "turns": len(turn_ids),
        "event_counts": dict(sorted(event_counts.items())),
        "turn_outcomes": dict(sorted(outcomes.items())),
        "durations_ms": summary_durations,
    }


class VoiceMetrics:
    """Thread-safe JSONL event writer. All failures are swallowed by design."""

    def __init__(
        self,
        enabled=False,
        events_file=DEFAULT_EVENTS_FILE,
        include_text=False,
        log_resources=True,
        service="ai-chatbot",
        version=None,
        logger=None,
        clock=time.time,
        mono_clock=time.monotonic,
    ):
        self.enabled = bool(enabled)
        self.events_file = str(events_file or DEFAULT_EVENTS_FILE)
        self.include_text = bool(include_text)
        self.log_resources = bool(log_resources)
        self.service = str(service)
        self.version = str(version) if version else None
        self._logger = logger
        self._clock = clock
        self._mono_clock = mono_clock
        self._lock = threading.Lock()
        self._turn_seq = 0
        self._write_error_count = 0
        self._write_error_logged = 0

    def new_turn_id(self, source="utterance"):
        with self._lock:
            self._turn_seq += 1
            seq = self._turn_seq
        return f"{int(self._clock() * 1000)}-{seq:04d}-{uuid.uuid4().hex[:6]}"

    def _log_write_error(self, exc):
        self._write_error_count += 1
        if self._logger and self._write_error_logged < _MAX_WRITE_ERRORS_LOGGED:
            self._write_error_logged += 1
            try:
                self._logger(f"Telemetry write failed: {type(exc).__name__}: {exc}", "WARN")
            except Exception:
                pass

    def _write_line(self, payload):
        try:
            line = json.dumps(payload, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n"
        except Exception as exc:
            self._log_write_error(exc)
            return False
        try:
            parent = os.path.dirname(self.events_file) or "."
            os.makedirs(parent, mode=0o755, exist_ok=True)
            with self._lock:
                fd = os.open(self.events_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
                try:
                    os.write(fd, line.encode("utf-8"))
                finally:
                    os.close(fd)
            return True
        except Exception as exc:
            self._log_write_error(exc)
            return False

    def event(self, event, turn_id=None, with_resources=False, **fields):
        if not self.enabled:
            return False
        payload = {
            "schema": SCHEMA_VERSION,
            "event": str(event),
            "ts": round(float(self._clock()), 6),
            "mono_ms": round(float(self._mono_clock()) * 1000.0, 3),
            "pid": os.getpid(),
            "service": self.service,
        }
        if self.version:
            payload["service_version"] = self.version
        if turn_id:
            payload["turn_id"] = str(turn_id)
        safe_fields = _json_safe(fields, include_text=self.include_text)
        if isinstance(safe_fields, dict):
            payload.update(safe_fields)
        if with_resources and self.log_resources:
            payload["resources"] = snapshot_resources()
        return self._write_line(payload)

    def _emit_model_context(self, model_path, cache_path):
        try:
            context = resolve_model_context(model_path, cache_path=cache_path, compute_hash=True)
            if context:
                self.event("model_context", **context)
        except Exception:
            pass

    def log_startup_context(
        self,
        config_path=None,
        script_path=None,
        model_path=None,
        cache_path=DEFAULT_MODEL_CACHE,
        extra=None,
        async_model_hash=True,
    ):
        if not self.enabled:
            return None
        context = build_runtime_context(
            config_path=config_path,
            script_path=script_path,
            service=self.service,
            version=self.version,
        )
        fields = dict(context)
        if extra:
            fields.update(extra)
        self.event("service_started", with_resources=True, **fields)
        if model_path:
            if async_model_hash:
                thread = threading.Thread(
                    target=self._emit_model_context,
                    args=(model_path, cache_path),
                    daemon=True,
                    name="VoiceMetricsModelHash",
                )
                thread.start()
            else:
                self._emit_model_context(model_path, cache_path)
        return context


def _cli(argv):
    parser = argparse.ArgumentParser(description="Shatrox voice telemetry tools")
    subparsers = parser.add_subparsers(dest="command")

    summarize = subparsers.add_parser("summarize", help="Summarize a JSONL metrics file")
    summarize.add_argument("events_file", nargs="?", default=DEFAULT_EVENTS_FILE)

    subparsers.add_parser("resources", help="Print a resource snapshot as JSON")

    args = parser.parse_args(argv)
    if args.command == "resources" or args.command is None:
        print(json.dumps(snapshot_resources(), indent=2, sort_keys=True))
        return 0
    if args.command == "summarize":
        print(json.dumps(summarize_events(args.events_file), indent=2, sort_keys=True))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
