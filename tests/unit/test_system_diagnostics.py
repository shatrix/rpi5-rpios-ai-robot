"""Unit and integration tests for Pulse deterministic system diagnostics."""

import json
import re
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import robot_ipc
import system_diagnostics as diagnostics
import system_tools


REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_PATH = REPO_ROOT / "scripts-helpers" / "voice-bench-corpus.json"


def _load_corpus():
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _sentence_count(text):
    return len([s for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s])


def _write_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _vitals_data(**overrides):
    data = {
        "temp_c": 43.3,
        "cpu_freq_mhz": 2400.0,
        "loadavg": [0.42, 0.31, 0.25],
        "mem_total_mb": 4048,
        "mem_available_mb": 2400,
        "swap_total_mb": 2048,
        "swap_free_mb": 2048,
        "uptime_s": 3360,
        "throttle_mask": "0x0",
        "throttle_current": [],
        "throttle_occurred": [],
        "throttle_current_flags": [],
        "throttle_occurred_flags": [],
        "pmic_ext5v": 4.95,
        "battery_supported": False,
        "warnings": [],
    }
    data.update(overrides)
    return data


def _storage_data(**overrides):
    data = {
        "total_bytes": 503 * 1024**3,
        "used_bytes": 15 * 1024**3,
        "free_bytes": 488 * 1024**3,
        "used_percent": 3.0,
        "warnings": [],
    }
    data.update(overrides)
    return data


def _network_data(**overrides):
    data = {
        "online": True,
        "probe_latency_ms": 12.3,
        "probe_error": None,
        "interface": "wlan0",
        "interface_state": "connected",
        "connection_type": "Wi-Fi",
        "local_network_up": True,
        "warnings": [],
    }
    data.update(overrides)
    return data


def _ip_data(**overrides):
    data = {
        "ipv4": "203.0.113.50",
        "interface": "wlan0",
        "prefixlen": 24,
        "default_interface": "wlan0",
        "warnings": [],
    }
    data.update(overrides)
    return data


def _audio_data(**overrides):
    data = {
        "playback_ok": True,
        "capture_ok": True,
        "capture_busy": True,
        "playback_card": 0,
        "capture_card": 0,
        "mixer_ok": True,
        "speaker_on": True,
        "speaker_muted": False,
        "speaker_percent": 65,
        "warnings": [],
    }
    data.update(overrides)
    return data


def _devices_data(full_test=False, **overrides):
    data = {
        "services": {name: True for name in diagnostics.SERVICE_NAMES},
        "services_active": len(diagnostics.SERVICE_NAMES),
        "services_total": len(diagnostics.SERVICE_NAMES),
        "failed_services": [],
        "unknown_services": [],
        "llama_health": True,
        "motor": {"ok": True, "distance_left_cm": 57.1, "distance_right_cm": 47.4},
        "motor_ok": True,
        "ultrasonic_ok": True,
        "audio": _audio_data(),
        "camera": {"ok": True, "models": ["imx708"], "available": True, "warning": None},
        "ipc": {"ok": True, "state": "wake_listening", "motion": "stopped"},
        "usb_ok": True,
        "usb": ["device"] * 5,
        "full_test": full_test,
        "deep": {"camera_capture": {"ok": True, "bytes": 3000}} if full_test else {},
        "warnings": [],
    }
    data.update(overrides)
    return data


def _info_data(**overrides):
    data = {
        "model": "Raspberry Pi 5 Model B Rev 1.1",
        "os": "Debian GNU/Linux 13 (trixie)",
        "kernel": "6.18.65+rpt-rpi-2712",
        "architecture": "aarch64",
        "hostname": "example-robot",
    }
    data.update(overrides)
    return data


def _patch_healthy_collectors(monkeypatch):
    calls = {"full_test": []}

    def fake_devices(cfg=None, full_test=False):
        calls["full_test"].append(bool(full_test))
        return _devices_data(full_test=full_test)

    monkeypatch.setattr(diagnostics, "collect_vitals", lambda cfg=None: _vitals_data())
    monkeypatch.setattr(diagnostics, "collect_storage", lambda cfg=None: _storage_data())
    monkeypatch.setattr(diagnostics, "collect_ip", lambda cfg=None: _ip_data())
    monkeypatch.setattr(diagnostics, "collect_network", lambda cfg=None: _network_data())
    monkeypatch.setattr(diagnostics, "collect_devices", fake_devices)
    monkeypatch.setattr(diagnostics, "collect_system_info", lambda: _info_data())
    return calls


# ---------------------------------------------------------------------------
# Parser / routing corpus gates
# ---------------------------------------------------------------------------


def test_parser_matches_fixture_corpus_and_latency_gate():
    corpus = _load_corpus()
    fixtures = corpus["diagnostics_fixtures"]
    assert len(fixtures) >= 70
    intent_counts = {}
    matched = 0
    latencies_ms = []
    for _ in range(3):
        for fixture in fixtures:
            t0 = time.perf_counter()
            query = diagnostics.parse_command(fixture["text"])
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            if query is None:
                continue
            assert list(query.intents) == fixture["expected_intents"], fixture["id"]
            assert query.full_test is bool(fixture.get("expected_full_test", False)), fixture["id"]
            assert query.confidence >= diagnostics.DEFAULT_THRESHOLD, fixture["id"]
            assert query.matched_rules, fixture["id"]
            if _ < 1:
                matched += 1
                for intent in query.intents:
                    intent_counts[intent] = intent_counts.get(intent, 0) + 1
    catch_rate = matched / len(fixtures)
    assert catch_rate >= 0.95, f"Pulse catch rate {catch_rate:.1%} below 95%"
    assert catch_rate == 1.0
    for intent in ("vitals", "storage", "network", "ip", "devices", "self_check", "system_info"):
        assert intent_counts.get(intent, 0) >= 10, f"Too few fixtures for {intent}"
    ordered = sorted(latencies_ms)
    p95 = ordered[max(0, int(len(ordered) * 0.95) - 1)]
    assert p95 < 5.0, f"Pulse parse p95 {p95:.2f} ms exceeds 5 ms"


def test_parser_rejects_negative_fixture_corpus_without_hijacking():
    corpus = _load_corpus()
    negatives = corpus["diagnostics_negative_fixtures"]
    assert len(negatives) >= 40
    for fixture in negatives:
        query = diagnostics.parse_command(fixture["text"])
        assert query is None, f"Negative hijacked: {fixture['id']} -> {query}"
        category = system_tools.detect_command_category(fixture["text"])
        expected = fixture.get("existing_category")
        if expected is None:
            assert category != "SYSTEM_DIAGNOSTICS", fixture["id"]
        else:
            assert category == expected, (fixture["id"], category, expected)


def test_parser_miss_hints_are_privacy_safe_and_guard_general_questions():
    corpus = _load_corpus()
    for fixture in corpus["diagnostics_miss_fixtures"]:
        assert diagnostics.diagnostic_miss_hint(fixture["text"]) == fixture["expected_hint"]
    assert diagnostics.diagnostic_miss_hint("check your vitals") is None
    assert diagnostics.diagnostic_miss_hint("what is the internet") is None


def test_detect_command_category_pulse_precedence_and_feature_flag():
    assert system_tools.detect_command_category("check your vitals") == "SYSTEM_DIAGNOSTICS"
    assert (
        system_tools.detect_command_category("check your vitals", diagnostics_enabled=False)
        is None
    )
    assert (
        system_tools.detect_command_category(
            "check your vitals", diagnostics_enabled=True, diagnostics_config={"confidence_threshold": "0.99"}
        )
        is None
    )
    assert (
        system_tools.detect_command_category(
            "check your vitals", diagnostics_enabled=True, diagnostics_config={"confidence_threshold": "0.75"}
        )
        == "SYSTEM_DIAGNOSTICS"
    )
    # Existing action commands keep precedence over Pulse.
    precedence = {
        "what time is it": "TIME_COMMAND",
        "set volume to fifty": "VOLUME_COMMAND",
        "take a picture": "CAMERA_COMMAND",
        "stop moving": "MOTOR_STOP",
        "shut down": "SHUTDOWN_COMMAND",
        "how far is the obstacle": "DISTANCE_QUERY",
        "find my phone": "VISION_SEARCH",
        "come here": "VISION_COME_HERE",
        "go forward": "MOTOR_FORWARD",
    }
    for text, expected in precedence.items():
        assert system_tools.detect_command_category(text) == expected, text
    # Phase 3 boundary: connectivity is Pulse, actual web search is not.
    assert system_tools.detect_command_category("are you online") == "SYSTEM_DIAGNOSTICS"
    assert system_tools.detect_command_category("search the web for Raspberry Pi price") is None
    assert system_tools.detect_command_category("don't use the internet") is None


# ---------------------------------------------------------------------------
# Safe helpers and collectors
# ---------------------------------------------------------------------------


def test_run_cmd_uses_no_shell_and_handles_missing_and_timeout(monkeypatch):
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=" ok \n", stderr="")

    monkeypatch.setattr(diagnostics.subprocess, "run", fake_run)
    res = diagnostics._run_cmd(["echo", "hi"], timeout=0.5)
    assert res["ok"] is True and res["stdout"] == "ok"
    assert captured["args"] == ["echo", "hi"]
    assert "shell" not in captured["kwargs"]
    assert captured["kwargs"]["timeout"] == 0.5

    monkeypatch.setattr(
        diagnostics.subprocess, "run", MagicMock(side_effect=FileNotFoundError("nope"))
    )
    missing = diagnostics._run_cmd(["missing"])
    assert missing["missing"] is True and missing["ok"] is False

    monkeypatch.setattr(
        diagnostics.subprocess,
        "run",
        MagicMock(side_effect=subprocess.TimeoutExpired(cmd=["slow"], timeout=1)),
    )
    timed_out = diagnostics._run_cmd(["slow"], timeout=0.1)
    assert timed_out["timeout"] is True and timed_out["ok"] is False

    monkeypatch.setattr(
        diagnostics.subprocess, "run", MagicMock(side_effect=RuntimeError("boom"))
    )
    failed = diagnostics._run_cmd(["boom"])
    assert failed["ok"] is False and failed["stderr"] == "RuntimeError"


def test_run_first_available_falls_back_only_when_missing(monkeypatch):
    calls = []

    def fake_run_cmd(args, timeout=1.5):
        calls.append((args, timeout))
        if args[0] == "first":
            return {"ok": False, "missing": True, "timeout": False, "stdout": "", "stderr": ""}
        if args[0] == "second":
            return {"ok": True, "missing": False, "timeout": False, "stdout": "ok", "stderr": ""}
        return {"ok": False, "missing": False, "timeout": True, "stdout": "", "stderr": "timeout"}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_run_cmd)
    ok = diagnostics._run_first_available([["first"], ["second"]], timeout=1.2)
    assert ok["ok"] is True and ok["stdout"] == "ok"
    assert calls == [(["first"], 1.2), (["second"], 1.2)]

    calls.clear()
    timeout = diagnostics._run_first_available([["timeout"], ["second"]], timeout=1.2)
    assert timeout["timeout"] is True
    assert calls == [(["timeout"], 1.2)]


def test_collect_vitals_healthy_pi_and_formatting(monkeypatch):
    files = {
        "/sys/class/thermal/thermal_zone0/temp": "43300\n",
        "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq": "2400000\n",
        "/proc/loadavg": "0.42 0.31 0.25 1/100 12345\n",
        "/proc/meminfo": (
            "MemTotal:        4144112 kB\n"
            "MemAvailable:    2457600 kB\n"
            "SwapTotal:       2097152 kB\n"
            "SwapFree:        2097152 kB\n"
        ),
        "/proc/uptime": "3360.12 1200.00\n",
    }
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: files.get(path))

    def fake_cmd(args, timeout=1.0):
        if args[:2] == ["vcgencmd", "get_throttled"]:
            return {"ok": True, "stdout": "throttled=0x0", "missing": False, "timeout": False}
        if args[:2] == ["vcgencmd", "pmic_read_adc"]:
            return {"ok": True, "stdout": "EXT5V_V volt(24)=4.95398000V", "missing": False, "timeout": False}
        return {"ok": False, "stdout": "", "missing": True, "timeout": False}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)
    data = diagnostics.collect_vitals()
    assert data["temp_c"] == 43.3
    assert data["cpu_freq_mhz"] == 2400.0
    assert data["mem_total_mb"] == 4046
    assert data["mem_available_mb"] == 2400
    assert data["swap_total_mb"] == 2048
    assert data["uptime_s"] == 3360
    assert data["throttle_mask"] == "0x0"
    assert data["throttle_current"] == [] and data["throttle_occurred"] == []
    assert data["pmic_ext5v"] == 4.95
    assert data["battery_supported"] is False
    assert data["warnings"] == []

    text = diagnostics._format_vitals(data, ("general",))
    assert "43.3 degrees Celsius" in text
    assert "no power or thermal throttling" in text
    assert "2.3 gigabytes of RAM available" in text
    assert "56 minutes" in text
    assert _sentence_count(text) <= 2


def test_collect_vitals_warning_paths_and_focus(monkeypatch):
    files = {
        "/sys/class/thermal/thermal_zone0/temp": "76500\n",
        "/proc/meminfo": "MemTotal: 4144112 kB\nMemAvailable: 204800 kB\n",
        "/proc/uptime": "120.0 0.0\n",
        "/proc/loadavg": "1.0 0.5 0.2 1/1 1\n",
    }
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: files.get(path))

    def fake_cmd(args, timeout=1.0):
        if args[:2] == ["vcgencmd", "get_throttled"]:
            return {"ok": True, "stdout": "throttled=0x50000", "missing": False, "timeout": False}
        if args[:2] == ["vcgencmd", "pmic_read_adc"]:
            return {"ok": True, "stdout": "EXT5V_V volt(24)=4.60000000V", "missing": False, "timeout": False}
        return {"ok": False, "stdout": "", "missing": True, "timeout": False}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)
    data = diagnostics.collect_vitals()
    assert data["throttle_occurred"] == ["undervoltage", "thermal throttling"]
    assert data["throttle_current"] == []
    assert "CPU temperature is high at 76.5 degrees Celsius" in data["warnings"][0]
    assert any("warning occurred since boot" in w for w in data["warnings"])
    assert any("5-volt supply looks low" in w for w in data["warnings"])
    assert any("available memory is low" in w for w in data["warnings"])

    throttle = diagnostics._format_vitals(data, ("throttle",))
    assert throttle.startswith("No current throttling, but ") and _sentence_count(throttle) == 1
    temp = diagnostics._format_vitals(data, ("temperature",))
    assert temp.startswith("CPU temperature is high")
    summary = diagnostics._format_vitals(data, ("general",))
    assert summary.startswith("CPU temperature is high")
    assert _sentence_count(summary) <= 2
    power = diagnostics._format_vitals(data, ("power",))
    assert "low at 4.60 volts" in power
    assert "battery voltage sensor" in power
    assert _sentence_count(power) <= 2

    # Current throttle bits
    def fake_cmd_current(args, timeout=1.0):
        if args[:2] == ["vcgencmd", "get_throttled"]:
            return {"ok": True, "stdout": "throttled=0x4", "missing": False, "timeout": False}
        return {"ok": False, "stdout": "", "missing": True, "timeout": False}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd_current)
    current = diagnostics.collect_vitals()
    assert current["throttle_current"] == ["thermal throttling"]
    assert diagnostics._format_vitals(current, ("throttle",)).startswith(
        "Power or thermal throttling is active right now"
    )
    assert diagnostics._format_vitals(current, ("general",)).startswith(
        "CPU temperature is high"
    )

    # Missing Pi tooling: fail soft without warnings or crashes
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: None)
    monkeypatch.setattr(
        diagnostics,
        "_run_cmd",
        lambda args, timeout=1.0: {"ok": False, "stdout": "", "missing": True, "timeout": False},
    )
    missing = diagnostics.collect_vitals()
    assert missing["temp_c"] is None
    assert missing["throttle_mask"] is None
    assert missing["warnings"] == []
    assert diagnostics._format_vitals(missing, ("throttle",)) == (
        "I cannot read my throttling status right now."
    )
    assert diagnostics._format_vitals(missing, ("power",)).startswith(
        "I cannot read my 5-volt input rail right now."
    )


def test_collect_vitals_fallbacks_for_temperature_and_clock(monkeypatch):
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: None)
    calls = []

    def fake_cmd(args, timeout=1.0):
        calls.append(tuple(args))
        if args == ["vcgencmd", "measure_temp"]:
            return {"ok": True, "stdout": "temp=44.4'C", "missing": False, "timeout": False}
        if args == ["vcgencmd", "measure_clock", "arm"]:
            return {"ok": True, "stdout": "frequency(0)=2400020480", "missing": False, "timeout": False}
        return {"ok": False, "stdout": "", "missing": True, "timeout": False}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)
    data = diagnostics.collect_vitals()
    assert data["temp_c"] == 44.4
    assert data["cpu_freq_mhz"] == 2400.0
    assert ("vcgencmd", "measure_temp") in calls
    assert ("vcgencmd", "measure_clock", "arm") in calls


def test_collect_storage_healthy_warning_critical_and_full_question(monkeypatch):
    def usage(total, used):
        return SimpleNamespace(total=total, used=used, free=total - used)

    monkeypatch.setattr(diagnostics.shutil, "disk_usage", lambda path: usage(503 * 1024**3, 15 * 1024**3))
    healthy = diagnostics.collect_storage()
    assert healthy["warnings"] == []
    text = diagnostics._format_storage(healthy)
    assert "3 percent used" in text and _sentence_count(text) == 1
    full = diagnostics._format_storage(healthy, ("full",))
    assert full.startswith("No, storage is only 3 percent used")

    monkeypatch.setattr(diagnostics.shutil, "disk_usage", lambda path: usage(503 * 1024**3, 443 * 1024**3))
    warning = diagnostics.collect_storage()
    assert warning["warnings"] == ["storage is almost full at 88 percent"]
    text = diagnostics._format_storage(warning)
    assert text.startswith("storage is almost full at 88 percent")
    assert _sentence_count(text) == 1
    assert diagnostics._format_storage(warning, ("full",)).startswith(
        "Storage is almost full at 88 percent"
    )

    monkeypatch.setattr(diagnostics.shutil, "disk_usage", lambda path: usage(503 * 1024**3, 463 * 1024**3))
    critical = diagnostics.collect_storage()
    assert critical["warnings"][0].startswith("storage is critically full")
    assert diagnostics._format_storage(critical, ("full",)).startswith(
        "Yes, storage is critically full"
    )

    monkeypatch.setattr(
        diagnostics.shutil, "disk_usage", MagicMock(side_effect=OSError("unavailable"))
    )
    missing = diagnostics.collect_storage()
    assert missing["used_percent"] is None
    assert missing["warnings"] == ["storage usage is unavailable"]
    assert diagnostics._format_storage(missing) == "storage usage is unavailable."


def test_collect_ip_speaks_private_lan_address_only(monkeypatch):
    def fake_cmd(args, timeout=1.0):
        if args[:3] == ["ip", "-j", "route"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": json.dumps([{"dst": "default", "dev": "wlan0", "prefsrc": "203.0.113.50"}]),
            }
        if args[:4] == ["ip", "-j", "-4", "addr"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": json.dumps([
                    {
                        "ifname": "lo",
                        "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}],
                    },
                    {
                        "ifname": "wlan0",
                        "addr_info": [{"family": "inet", "local": "203.0.113.50", "prefixlen": 24}],
                    },
                    {
                        "ifname": "eth0",
                        "addr_info": [{"family": "inet", "local": "8.8.8.8", "prefixlen": 24}],
                    },
                ]),
            }
        return {"ok": False, "stdout": "", "missing": True, "timeout": False}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)
    data = diagnostics.collect_ip()
    assert data["ipv4"] == "203.0.113.50"
    assert data["interface"] == "wlan0"
    text = diagnostics._format_ip(data)
    assert text == "My local address is 203.0.113.50 on wlan0."
    assert _sentence_count(text) == 1

    # Route prefsrc fallback when addr JSON is unavailable (still private only)
    def prefsrc_only(args, timeout=1.0):
        if args[:3] == ["ip", "-j", "route"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": json.dumps([{"dst": "default", "dev": "wlan0", "prefsrc": "203.0.113.7"}]),
            }
        return {"ok": True, "missing": False, "timeout": False, "stdout": "[]"}

    monkeypatch.setattr(diagnostics, "_run_cmd", prefsrc_only)
    fallback = diagnostics.collect_ip()
    assert fallback["ipv4"] == "203.0.113.7" and fallback["interface"] == "wlan0"

    # Only public addresses present: never speak them
    def public_only(args, timeout=1.0):
        if args[:3] == ["ip", "-j", "route"]:
            return {"ok": True, "missing": False, "timeout": False, "stdout": json.dumps([])}
        return {
            "ok": True,
            "missing": False,
            "timeout": False,
            "stdout": json.dumps([
                {"ifname": "eth0", "addr_info": [{"family": "inet", "local": "8.8.8.8", "prefixlen": 24}]}
            ]),
        }

    monkeypatch.setattr(diagnostics, "_run_cmd", public_only)
    public = diagnostics.collect_ip()
    assert public["ipv4"] is None
    assert public["warnings"] == ["I do not have a private local IPv4 address right now"]
    assert "8.8.8.8" not in diagnostics._format_ip(public)
    assert diagnostics._format_ip(public) == "I do not have a private local IPv4 address right now."

    # Virtual/container and DOWN interfaces are ignored in favor of active LAN NIC
    docker_ip = ".".join(["172", "17", "0", "1"])
    down_ip = ".".join(["10", "0", "0", "5"])
    lan_ip = ".".join(["10", "0", "0", "42"])

    def mixed_ifaces(args, timeout=1.0):
        if args[:3] == ["ip", "-j", "route"]:
            return {"ok": True, "missing": False, "timeout": False, "stdout": "[]"}
        return {
            "ok": True,
            "missing": False,
            "timeout": False,
            "stdout": json.dumps([
                {"ifname": "docker0", "operstate": "UP", "addr_info": [{"family": "inet", "local": docker_ip, "prefixlen": 16}]},
                {"ifname": "tailscale0", "operstate": "UP", "addr_info": [{"family": "inet", "local": "100.64.0.1", "prefixlen": 32}]},
                {"ifname": "eth0", "operstate": "DOWN", "addr_info": [{"family": "inet", "local": down_ip, "prefixlen": 24}]},
                {"ifname": "wlan0", "operstate": "UP", "addr_info": [{"family": "inet", "local": lan_ip, "prefixlen": 24}]},
            ]),
        }

    monkeypatch.setattr(diagnostics, "_run_cmd", mixed_ifaces)
    chosen = diagnostics.collect_ip()
    assert chosen["interface"] == "wlan0"
    assert chosen["ipv4"] == lan_ip


def test_collect_network_online_offline_and_nmcli(monkeypatch):
    monkeypatch.setattr(diagnostics, "collect_ip", lambda cfg=None: _ip_data())
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: "up\n")

    def fake_cmd(args, timeout=1.0):
        assert args == ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status"]
        return {"ok": True, "missing": False, "timeout": False, "stdout": "wlan0:wifi:connected\n"}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    seen = {}

    def fake_connect(address, timeout):
        seen["address"] = address
        seen["timeout"] = timeout
        return FakeConn()

    monkeypatch.setattr(diagnostics.socket, "create_connection", fake_connect)
    online = diagnostics.collect_network()
    assert online["online"] is True
    assert online["connection_type"] == "Wi-Fi"
    assert online["local_network_up"] is True
    assert online["warnings"] == []
    assert seen["address"] == ("1.1.1.1", 443)
    assert seen["timeout"] == 0.8
    assert online["probe_error"] is None
    assert diagnostics._format_network(online) == "Yes, I'm online through Wi-Fi."

    # Config override and ethernet detection
    monkeypatch.setattr(diagnostics, "collect_ip", lambda cfg=None: _ip_data(interface="eth0"))
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: "unknown\n")
    monkeypatch.setattr(
        diagnostics,
        "_run_cmd",
        lambda args, timeout=1.0: {
            "ok": True,
            "missing": False,
            "timeout": False,
            "stdout": "eth0:ethernet:connected\n",
        },
    )
    ethernet = diagnostics.collect_network({"internet_probe_port": "8443", "internet_probe_timeout": "0.5"})
    assert ethernet["online"] is True and ethernet["connection_type"] == "ethernet"
    assert diagnostics._format_network(ethernet) == "Yes, I'm online through ethernet."
    assert seen["address"] == ("1.1.1.1", 8443)
    assert seen["timeout"] == 0.5

    # Offline but local network up
    monkeypatch.setattr(diagnostics, "collect_ip", lambda cfg=None: _ip_data())

    def fail_connect(address, timeout):
        raise OSError("network unreachable")

    monkeypatch.setattr(diagnostics.socket, "create_connection", fail_connect)
    offline = diagnostics.collect_network()
    assert offline["online"] is False
    assert offline["local_network_up"] is True
    assert offline["probe_error"] == "OSError"
    assert offline["warnings"] == ["I cannot reach the internet right now"]
    assert diagnostics._format_network(offline) == (
        "No, I cannot reach the internet right now, but my local network is up."
    )

    # Fully offline
    monkeypatch.setattr(
        diagnostics,
        "collect_ip",
        lambda cfg=None: _ip_data(
            ipv4=None,
            interface=None,
            default_interface=None,
            warnings=["I do not have a private local IPv4 address right now"],
        ),
    )
    offline = diagnostics.collect_network()
    assert offline["online"] is False and offline["local_network_up"] is False
    assert "no local network connection is up right now" in offline["warnings"]
    assert diagnostics._format_network(offline) == "No, I'm offline right now."


def test_check_audio_busy_mic_cards_muted_and_missing(monkeypatch):
    def fake_cmd(args, timeout=0.8):
        if args == ["aplay", "-l"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": (
                    "**** List of PLAYBACK Hardware Devices ****\n"
                    "card 0: Device [USB Audio Device], device 0: USB Audio [USB Audio]\n"
                ),
            }
        if args == ["arecord", "-l"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": (
                    "**** List of CAPTURE Hardware Devices ****\n"
                    "card 0: Device [USB Audio Device], device 0: USB Audio [USB Audio]\n"
                    "  Subdevices: 0/1\n"
                ),
            }
        if args[:3] == ["amixer", "-c", "0"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": "Front Left: Playback 24 [65%] [-13.00dB] [on]\n",
            }
        return {"ok": False, "missing": True, "timeout": False, "stdout": ""}

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)
    healthy = diagnostics._check_audio()
    assert healthy["playback_ok"] is True and healthy["capture_ok"] is True
    assert healthy["capture_busy"] is True
    assert healthy["playback_card"] == 0 and healthy["capture_card"] == 0
    assert healthy["speaker_on"] is True and healthy["speaker_percent"] == 65
    assert healthy["warnings"] == []

    # Busy subdevice is normal, not a microphone fault
    assert "microphone" not in " ".join(healthy["warnings"])

    # Muted state
    def muted_cmd(args, timeout=0.8):
        if args[:3] == ["amixer", "-c", "0"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": "Front Left: Playback 24 [65%] [-13.00dB] [off]\n",
            }
        return fake_cmd(args, timeout)

    monkeypatch.setattr(diagnostics, "_run_cmd", muted_cmd)
    muted = diagnostics._check_audio()
    assert muted["speaker_muted"] is True and muted["speaker_on"] is False
    assert muted["warnings"] == ["speaker is muted"]

    # Missing microphone + mixer unavailable
    seen_mixer_args = []

    def partial_cmd(args, timeout=0.8):
        if args == ["arecord", "-l"]:
            return {"ok": True, "missing": False, "timeout": False, "stdout": ""}
        if args[:2] == ["amixer", "-c"]:
            seen_mixer_args.append(args)
            return {"ok": False, "missing": False, "timeout": False, "stdout": ""}
        if args == ["aplay", "-l"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": "card 1: Device [USB Audio Device], device 0: USB Audio [USB Audio]\n",
            }
        return fake_cmd(args, timeout)

    monkeypatch.setattr(diagnostics, "_run_cmd", partial_cmd)
    partial = diagnostics._check_audio()
    assert partial["playback_ok"] is True and partial["capture_ok"] is False
    assert seen_mixer_args == [
        ["amixer", "-c", "1", "sget", "Speaker"],
        ["amixer", "-c", "1", "sget", "PCM"],
        ["amixer", "-c", "1", "sget", "Master"],
    ]
    assert "microphone input device is not detected" in partial["warnings"]
    assert "speaker volume state is unavailable" in partial["warnings"]


def test_check_audio_poly_calisto_3200_pcm_mixer(monkeypatch):
    def calisto_cmd(args, timeout=0.8):
        if args == ["aplay", "-l"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": (
                    "**** List of PLAYBACK Hardware Devices ****\n"
                    "card 0: P3200 [Plantronics Calisto 3200], device 0: USB Audio [USB Audio]\n"
                ),
            }
        if args == ["arecord", "-l"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": (
                    "**** List of CAPTURE Hardware Devices ****\n"
                    "card 0: P3200 [Plantronics Calisto 3200], device 0: USB Audio [USB Audio]\n"
                    "  Subdevices: 1/1\n"
                ),
            }
        if args == ["amixer", "-c", "0", "sget", "Speaker"]:
            return {"ok": False, "missing": False, "timeout": False, "stdout": ""}
        if args == ["amixer", "-c", "0", "sget", "PCM"]:
            return {
                "ok": True,
                "missing": False,
                "timeout": False,
                "stdout": (
                    "Simple mixer control 'PCM',0\n"
                    "  Mono: Playback 13 [65%] [-14.00dB] [on]\n"
                ),
            }
        return {"ok": False, "missing": True, "timeout": False, "stdout": ""}

    monkeypatch.setattr(diagnostics, "_run_cmd", calisto_cmd)
    res = diagnostics._check_audio()
    assert res["playback_ok"] is True and res["capture_ok"] is True
    assert res["playback_card"] == 0 and res["capture_card"] == 0
    assert res["mixer_ok"] is True and res["mixer_control"] == "PCM"
    assert res["speaker_on"] is True and res["speaker_muted"] is False
    assert res["speaker_percent"] == 65
    assert res["warnings"] == []


def test_check_camera_and_capture_test_cleanup(monkeypatch):
    calls = []

    def fake_cmd(args, timeout=1.8):
        calls.append(tuple(args))
        if args[0] == "rpicam-hello":
            return {"ok": False, "missing": True, "timeout": False, "stdout": "", "stderr": ""}
        return {
            "ok": True,
            "missing": False,
            "timeout": False,
            "stdout": "Available cameras\n0 : imx708 [4608x2592] (/path)\n",
            "stderr": "",
        }

    monkeypatch.setattr(diagnostics, "_run_cmd", fake_cmd)
    camera = diagnostics._check_camera()
    assert camera["ok"] is True and camera["models"] == ["imx708"]
    assert calls == [("rpicam-hello", "--list-cameras"), ("libcamera-hello", "--list-cameras")]

    monkeypatch.setattr(
        diagnostics,
        "_run_first_available",
        lambda commands, timeout=1.8: {
            "ok": True,
            "missing": False,
            "timeout": False,
            "stdout": "No cameras available",
            "stderr": "",
        },
    )
    missing = diagnostics._check_camera()
    assert missing["ok"] is False and missing["warning"] == "camera is not detected"

    # Capture test writes valid JPEG to temp path, validates, and deletes it
    written = {}

    def fake_capture(commands, timeout=8.0):
        assert timeout == 8.0
        args = commands[0]
        assert args[args.index("--rotation") + 1] == "0"
        out = args[args.index("-o") + 1]
        Path(out).write_bytes(b"\xff\xd8" + b"j" * 3000 + b"\xff\xd9")
        written["path"] = out
        return {"ok": True, "missing": False, "timeout": False, "stdout": "", "stderr": ""}

    monkeypatch.setattr(diagnostics, "_run_first_available", fake_capture)
    capture = diagnostics._camera_capture_test()
    assert capture["ok"] is True and capture["bytes"] > 2000
    assert not Path(written["path"]).exists()
    assert not list(Path(written["path"]).parent.glob("pulse-camera-*.jpg"))

    def fake_invalid(commands, timeout=8.0):
        args = commands[0]
        out = args[args.index("-o") + 1]
        Path(out).write_bytes(b"not a jpeg")
        written["path"] = out
        return {"ok": True, "missing": False, "timeout": False, "stdout": "", "stderr": ""}

    monkeypatch.setattr(diagnostics, "_run_first_available", fake_invalid)
    invalid = diagnostics._camera_capture_test()
    assert invalid["ok"] is False and invalid["error"] == "invalid_jpeg"
    assert not Path(written["path"]).exists()

    monkeypatch.setattr(
        diagnostics,
        "_run_first_available",
        lambda commands, timeout=8.0: {"ok": False, "missing": False, "timeout": True, "stdout": ""},
    )
    failed = diagnostics._camera_capture_test()
    assert failed["ok"] is False and failed["error"] == "capture_failed"
    assert not list(Path(written["path"]).parent.glob("pulse-camera-*.jpg"))


def test_check_services_parses_batch_and_handles_unavailable(monkeypatch):
    def batch(args, timeout=1.5):
        assert args[:2] == ["systemctl", "is-active"]
        return {
            "ok": True,
            "missing": False,
            "timeout": False,
            "stdout": "\n".join(["active"] * len(diagnostics.SERVICE_NAMES)),
        }

    monkeypatch.setattr(diagnostics, "_run_cmd", batch)
    services = diagnostics._check_services()
    assert services == {name: True for name in diagnostics.SERVICE_NAMES}

    def partial(args, timeout=1.5):
        lines = ["active"] * len(diagnostics.SERVICE_NAMES)
        lines[0] = "failed"
        return {"ok": False, "missing": False, "timeout": False, "stdout": "\n".join(lines)}

    monkeypatch.setattr(diagnostics, "_run_cmd", partial)
    services = diagnostics._check_services()
    assert services["llama-server"] is False and services["ai-chatbot"] is True

    monkeypatch.setattr(
        diagnostics,
        "_run_cmd",
        lambda args, timeout=1.5: {"ok": False, "missing": True, "timeout": False, "stdout": ""},
    )
    services = diagnostics._check_services()
    assert set(services.values()) == {None}


def test_motor_status_only_sends_get_status_and_fails_soft(monkeypatch):
    sent = []

    class FakeSocket:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def settimeout(self, timeout):
            sent.append(("timeout", timeout))

        def connect(self, path):
            sent.append(("connect", path))

        def sendall(self, payload):
            sent.append(("send", json.loads(payload.decode("utf-8"))))

        def recv(self, size):
            return json.dumps({
                "status": "ok",
                "distance_left_cm": 57.1,
                "distance_right_cm": 47.4,
            }).encode()

    monkeypatch.setattr(diagnostics.socket, "socket", FakeSocket)
    ok = diagnostics._motor_status()
    assert ok["ok"] is True and ok["distance_left_cm"] == 57.1
    assert any(item[0] == "send" and item[1] == {"action": "get_status"} for item in sent)

    class DeniedSocket(FakeSocket):
        def connect(self, path):
            raise PermissionError("denied")

    monkeypatch.setattr(diagnostics.socket, "socket", DeniedSocket)
    denied = diagnostics._motor_status()
    assert denied["ok"] is False and denied["error"] == "PermissionError"


def test_collect_devices_healthy_quick_full_and_failures(monkeypatch):
    monkeypatch.setattr(diagnostics, "_check_services", lambda timeout=1.5: {
        name: True for name in diagnostics.SERVICE_NAMES
    })
    monkeypatch.setattr(diagnostics, "_http_health", lambda url, timeout=0.6: True)
    monkeypatch.setattr(diagnostics, "_motor_status", lambda timeout=0.7: {
        "ok": True,
        "distance_left_cm": 57.1,
        "distance_right_cm": 47.4,
    })
    monkeypatch.setattr(diagnostics, "_check_audio", lambda: _audio_data())
    monkeypatch.setattr(diagnostics, "_check_camera", lambda: {
        "ok": True, "models": ["imx708"], "available": True, "warning": None
    })
    monkeypatch.setattr(diagnostics, "_read_ipc_status", lambda: {
        "ok": True, "state": "wake_listening", "motion": "stopped"
    })
    monkeypatch.setattr(diagnostics, "_check_usb_devices", lambda: (True, ["dev"] * 5))

    quick = diagnostics.collect_devices()
    assert quick["services_active"] == 8 and quick["warnings"] == []
    assert quick["motor_ok"] is True and quick["ultrasonic_ok"] is True
    assert quick["full_test"] is False and quick["deep"] == {}
    summary = diagnostics._format_devices(quick)
    assert "All 8 services are running" in summary
    assert "No hardware problems detected." in summary
    assert _sentence_count(summary) == 2

    capture_calls = []

    def fake_capture():
        capture_calls.append(True)
        return {"ok": True, "bytes": 3000, "error": None}

    monkeypatch.setattr(diagnostics, "_camera_capture_test", fake_capture)
    full = diagnostics.collect_devices(full_test=True)
    assert full["full_test"] is True and full["deep"]["camera_capture"]["ok"] is True
    assert capture_calls == [True]
    assert full["warnings"] == []
    full_text = diagnostics._format_full_test({"devices": full})
    assert full_text.startswith("Full diagnostic passed")
    assert "camera capture" in full_text and _sentence_count(full_text) == 1

    monkeypatch.setattr(diagnostics, "_camera_capture_test", lambda: {
        "ok": False, "error": "capture_failed"
    })
    failed_capture = diagnostics.collect_devices(full_test=True)
    assert "full camera capture test failed" in failed_capture["warnings"]
    failed_text = diagnostics._format_full_test({"devices": failed_capture})
    assert failed_text.startswith("full camera capture test failed") or failed_text.startswith(
        "Full diagnostic found issues"
    )
    assert _sentence_count(failed_text) <= 2

    # Camera missing -> full test skips capture rather than invoking the camera
    capture_calls.clear()
    monkeypatch.setattr(diagnostics, "_check_camera", lambda: {
        "ok": False, "models": [], "available": True, "warning": "camera is not detected"
    })
    skipped = diagnostics.collect_devices(full_test=True)
    assert capture_calls == []
    assert skipped["deep"]["camera_capture"]["skipped"] is True
    assert "camera is not detected" in skipped["warnings"]

    # Failures and unavailable checks
    monkeypatch.setattr(diagnostics, "_check_services", lambda timeout=1.5: {
        name: (name != "shatrox-display") for name in diagnostics.SERVICE_NAMES
    })
    monkeypatch.setattr(diagnostics, "_check_camera", lambda: {
        "ok": True, "models": ["imx708"], "available": True, "warning": None
    })
    monkeypatch.setattr(diagnostics, "_http_health", lambda url, timeout=0.6: False)
    monkeypatch.setattr(diagnostics, "_check_audio", lambda: _audio_data(
        speaker_muted=True, speaker_on=False, warnings=["speaker is muted"]
    ))
    monkeypatch.setattr(diagnostics, "_motor_status", lambda timeout=0.7: {"ok": False})
    monkeypatch.setattr(diagnostics, "_read_ipc_status", lambda: {
        "ok": False, "state": None, "motion": None
    })
    broken = diagnostics.collect_devices()
    assert broken["failed_services"] == ["shatrox-display"]
    assert broken["motor_ok"] is False and broken["ultrasonic_ok"] is False
    assert any("display" in w for w in broken["warnings"])
    assert "the language model server health check failed" in broken["warnings"]
    assert "the motor controller is not responding" in broken["warnings"]
    assert "speaker is muted" in broken["warnings"]
    assert "runtime state files are missing or invalid" in broken["warnings"]
    summary = diagnostics._format_devices(broken)
    assert summary.startswith("I found ") or summary.startswith("services not running")
    assert _sentence_count(summary) <= 2

    target_text = diagnostics._format_devices(broken, ("camera",))
    assert target_text == "My camera is present."
    failure_text = diagnostics._format_devices(broken, ("motors",))
    assert failure_text == "My motor controller is not responding right now."


def test_device_specific_target_formatting(monkeypatch):
    monkeypatch.setattr(diagnostics, "_check_services", lambda timeout=1.5: {
        name: True for name in diagnostics.SERVICE_NAMES
    })
    monkeypatch.setattr(diagnostics, "_http_health", lambda url, timeout=0.6: True)
    monkeypatch.setattr(diagnostics, "_motor_status", lambda timeout=0.7: {
        "ok": True, "distance_left_cm": 57.1, "distance_right_cm": 47.4
    })
    monkeypatch.setattr(diagnostics, "_check_audio", lambda: _audio_data())
    monkeypatch.setattr(diagnostics, "_check_camera", lambda: {
        "ok": True, "models": ["imx708"], "available": True, "warning": None
    })
    monkeypatch.setattr(diagnostics, "_read_ipc_status", lambda: {
        "ok": True, "state": "wake_listening", "motion": "stopped"
    })
    monkeypatch.setattr(diagnostics, "_check_usb_devices", lambda: (True, ["dev"] * 5))
    data = diagnostics.collect_devices()

    assert diagnostics._format_devices(data, ("camera",)) == "My camera is present."
    assert diagnostics._format_devices(data, ("microphone",)) == (
        "My microphone is present and in use by the assistant."
    )
    assert diagnostics._format_devices(data, ("speaker",)) == (
        "My speaker is connected and on at 65 percent."
    )
    assert diagnostics._format_devices(data, ("motors",)) == "My motor controller is responding."
    assert diagnostics._format_devices(data, ("sensors",)).startswith(
        "My ultrasonic sensors are responding"
    )
    assert diagnostics._format_devices(data, ("display",)) == "My display service is running."
    assert diagnostics._format_devices(data, ("buttons",)) == (
        "My button monitor service is running."
    )
    assert diagnostics._format_devices(data, ("services",)) == "All 8 services are active."
    assert "USB audio is detected" in diagnostics._format_devices(data, ("usb",))
    combined = diagnostics._format_devices(data, ("camera", "microphone"))
    assert combined == (
        "My camera is present, and my microphone is present and in use by the assistant."
    )
    assert _sentence_count(combined) == 1

    partial_audio = _audio_data(capture_ok=False, capture_busy=False)
    broken = _devices_data(audio=partial_audio)
    text = diagnostics._format_devices(broken, ("audio",))
    assert text == "My speaker is present, but I cannot detect my microphone right now."


def test_collect_system_info_and_formatting(monkeypatch):
    files = {
        "/proc/device-tree/model": "Raspberry Pi 5 Model B Rev 1.1\x00",
        "/etc/os-release": 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n',
    }
    monkeypatch.setattr(diagnostics, "_read_text", lambda path: files.get(path))
    monkeypatch.setattr(diagnostics.platform, "release", lambda: "6.18.65+rpt-rpi-2712")
    monkeypatch.setattr(diagnostics.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(diagnostics.socket, "gethostname", lambda: "example-robot")
    info = diagnostics.collect_system_info()
    assert info["model"] == "Raspberry Pi 5 Model B Rev 1.1"
    assert info["os"] == "Debian GNU/Linux 13 (trixie)"
    assert info["kernel"] == "6.18.65+rpt-rpi-2712"
    assert info["hostname"] == "example-robot"
    model_text = diagnostics._format_system_info(info, ("model",))
    assert model_text == "I am running on Raspberry Pi 5 Model B Rev 1.1."
    system_text = diagnostics._format_system_info(info, ("system",))
    assert "Debian GNU/Linux 13 trixie" in system_text
    assert "kernel 6.18.65+rpt-rpi-2712" in system_text
    assert _sentence_count(system_text) == 1
    host_text = diagnostics._format_system_info(info, ("hostname",))
    assert host_text == "My hostname is example-robot."


# ---------------------------------------------------------------------------
# Runner, formatting, full diagnostic, tool-ready API
# ---------------------------------------------------------------------------


def test_run_command_healthy_and_combined_and_warning_first(monkeypatch):
    calls = _patch_healthy_collectors(monkeypatch)

    vitals = diagnostics.run_command("check your vitals")
    assert vitals["ok"] is True and vitals["intents"] == ["vitals"]
    assert _sentence_count(vitals["spoken_text"]) <= 2
    assert "43.3 degrees Celsius" in vitals["spoken_text"]
    assert vitals["parse_latency_ms"] >= 0
    assert vitals["collector_timings_ms"]["vitals"] >= 0
    assert vitals["matched_rules"] == ["vitals_word"]

    combined = diagnostics.run_command("check your vitals and tell me your ip")
    assert combined["intents"] == ["vitals", "ip"]
    assert set(combined["collector_timings_ms"]) == {"vitals", "ip"}
    assert "43.3 degrees Celsius" in combined["spoken_text"]
    assert "203.0.113.50" in combined["spoken_text"]
    assert _sentence_count(combined["spoken_text"]) <= 2

    full = diagnostics.run_command("run full diagnostic")
    assert full["full_test"] is True and calls["full_test"][-1] is True
    assert full["ok"] is True and full["spoken_text"].startswith("Full diagnostic passed")
    assert set(full["collector_timings_ms"]) == {"vitals", "storage", "network", "devices"}
    assert _sentence_count(full["spoken_text"]) <= 2

    self_check = diagnostics.run_command("check yourself")
    assert self_check["intents"] == ["self_check"]
    assert "Self-check looks good" in self_check["spoken_text"]
    assert _sentence_count(self_check["spoken_text"]) == 1

    # Warning-first ordering across combined intents and sentence cap
    monkeypatch.setattr(
        diagnostics,
        "collect_storage",
        lambda cfg=None: _storage_data(
            used_percent=92.0,
            warnings=["storage is critically full at 92 percent"],
        ),
    )
    warned = diagnostics.run_command("check storage and network")
    assert warned["ok"] is False and warned["warnings_count"] == 1
    assert warned["spoken_text"].startswith("Storage is critically full at 92 percent")
    assert "online through Wi-Fi" in warned["spoken_text"]
    assert _sentence_count(warned["spoken_text"]) <= 2

    # Multiple intents collapse into at most two sentences
    triple = diagnostics.run_command("what is your storage and network status")
    assert triple["intents"] == ["network", "storage"]
    assert _sentence_count(triple["spoken_text"]) <= 2

    # Multi-focus vitals with battery caveat remains within two sentences
    monkeypatch.setattr(diagnostics, "collect_vitals", lambda cfg=None: _vitals_data())
    battery_temp = diagnostics.run_command("what is your battery and cpu temperature")
    assert battery_temp["intents"] == ["vitals"]
    assert "4.95 volts" in battery_temp["spoken_text"]
    assert "battery voltage sensor" in battery_temp["spoken_text"]
    assert _sentence_count(battery_temp["spoken_text"]) <= 2


def test_run_command_disabled_and_unrecognized(monkeypatch):
    disabled = diagnostics.run_command("check your vitals", {"enabled": "false"})
    assert disabled["disabled"] is True and disabled["ok"] is False
    assert disabled["spoken_text"] == "System diagnostics are currently disabled."
    assert disabled["intents"] == []

    unknown = diagnostics.run_command("what is the capital of egypt")
    assert unknown["ok"] is False and unknown["intents"] == []
    assert "not sure which system check" in unknown["spoken_text"]


def test_get_system_status_structured_entry_point(monkeypatch):
    _patch_healthy_collectors(monkeypatch)
    res = diagnostics.get_system_status(checks=["vitals", "storage"])
    assert res["intents"] == ["vitals", "storage"]
    assert "43.3 degrees Celsius" in res["spoken_text"]
    assert "3 percent used" in res["spoken_text"]
    assert _sentence_count(res["spoken_text"]) <= 2
    assert res["confidence"] == 1.0

    full = diagnostics.get_system_status(full_test=True)
    assert full["full_test"] is True and full["intents"] == ["self_check"]
    assert full["spoken_text"].startswith("Full diagnostic passed")

    assert system_tools.get_system_status(checks=["vitals"]) is not None


def test_spoken_formatting_privacy_and_no_raw_commands(monkeypatch):
    _patch_healthy_collectors(monkeypatch)
    queries = [
        "check your vitals",
        "what is your battery voltage",
        "what's the current used storage",
        "do you have internet connection",
        "what is your local IP address",
        "check your devices",
        "run full diagnostic",
        "what operating system do you run",
        "what is your hostname",
    ]
    for query in queries:
        spoken = diagnostics.run_command(query)["spoken_text"]
        assert spoken.isascii()
        assert _sentence_count(spoken) <= 2, (query, spoken)
        for forbidden in ("vcgencmd", "systemctl", "/proc", "/sys/", "http://", "**", "```"):
            assert forbidden not in spoken, (query, forbidden, spoken)


# ---------------------------------------------------------------------------
# ai-chatbot integration, telemetry privacy, and feature-flag rollback
# ---------------------------------------------------------------------------


def _make_diag_bot(chatbot_module, tmp_path, monkeypatch, enabled=True, events_file=None):
    config = tmp_path / "config.ini"
    events_section = ""
    if events_file is not None:
        events_section = (
            "[telemetry]\n"
            "enabled = true\n"
            f"events_file = {events_file}\n"
            "include_text = false\n"
            "log_resources = false\n"
        )
    config.write_text(
        events_section
        + "[diagnostics]\n"
        + f"enabled = {'true' if enabled else 'false'}\n"
        + "confidence_threshold = 0.75\n"
        + "[behavior]\n"
        + "chat_history_timeout = 300\n"
        + "max_history_messages = 10\n"
        + "[conversation]\n"
        + "follow_up_enabled = false\n"
        + "[streaming]\n"
        + "llm_stream = false\n"
        + "tts_streaming = false\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(chatbot_module, "CONFIG_FILE", str(config))
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    spoken = []
    fake_proc = MagicMock()
    fake_proc.returncode = 0

    def fake_run(cmd, **kwargs):
        if cmd and cmd[0] == "speak":
            spoken.append(cmd[1])
        return fake_proc

    monkeypatch.setattr(chatbot_module.subprocess, "run", fake_run)
    bot = chatbot_module.AIChatBot()
    bot.wake_word_enabled = False
    bot.set_state(chatbot_module.State.IDLE)
    return bot, spoken


def test_chatbot_direct_diagnostics_bypasses_llm_and_logs_safe_telemetry(
    chatbot_module, tmp_path, monkeypatch
):
    events = tmp_path / "events.jsonl"
    bot, spoken = _make_diag_bot(chatbot_module, tmp_path, monkeypatch, enabled=True, events_file=events)
    llm_calls = []
    monkeypatch.setattr(
        bot,
        "_llamacpp_chat",
        lambda *a, **kw: (llm_calls.append("llamacpp") or {"message": {"content": "LLM"}}),
    )
    llm_calls_stream = []
    monkeypatch.setattr(
        bot,
        "_llamacpp_chat_stream",
        lambda *a, **kw: (llm_calls_stream.append("stream") or {"message": {"content": "LLM"}}),
    )
    _patch_healthy_collectors(monkeypatch)

    bot.answer_question("check your vitals")
    assert llm_calls == [] and llm_calls_stream == []
    assert len(spoken) == 1
    assert "43.3 degrees Celsius" in spoken[0]
    assert bot.conversation_history[-1] == {"role": "assistant", "content": spoken[0]}
    assert not bot._turn_active

    rows = _write_jsonl(events)
    names = [row["event"] for row in rows]
    assert "route_selected" in names and "diagnostic_completed" in names and "direct_command_completed" in names
    assert "llm_request_started" not in names
    assert "llm_first_delta" not in names
    route = next(row for row in rows if row["event"] == "route_selected")
    assert route["category"] == "SYSTEM_DIAGNOSTICS" and route["route"] == "command"
    completed = next(row for row in rows if row["event"] == "diagnostic_completed")
    assert completed["intents"] == ["vitals"]
    assert completed["intent_count"] == 1 and completed["multi_intent"] is False
    assert completed["full_test"] is False and completed["ok"] is True
    assert completed["warnings_count"] == 0
    assert completed["latency_ms"] >= 0 and completed["parse_latency_ms"] >= 0
    assert "vitals" in completed["collector_timings_ms"]
    assert completed["matched_rules"] == ["vitals_word"]
    direct = next(row for row in rows if row["event"] == "direct_command_completed")
    assert direct["category"] == "SYSTEM_DIAGNOSTICS" and direct["intents"] == ["vitals"]
    for row in rows:
        assert "data" not in row and "spoken_text" not in row and "question" not in row

    # Local IP/hostname values reach speech but never telemetry or logs
    fake_ip = "203.0.113.42"
    monkeypatch.setattr(diagnostics, "collect_ip", lambda cfg=None: _ip_data(ipv4=fake_ip))
    bot.answer_question("what is your local IP address")
    assert fake_ip in spoken[-1]
    raw = events.read_text(encoding="utf-8")
    assert fake_ip not in raw
    assert "what is your local ip address" not in raw
    log_text = Path(chatbot_module.LOG_FILE).read_text(encoding="utf-8")
    assert fake_ip not in log_text


def test_chatbot_full_diagnostic_read_only_flag_and_telemetry(
    chatbot_module, tmp_path, monkeypatch
):
    events = tmp_path / "events-full.jsonl"
    bot, spoken = _make_diag_bot(chatbot_module, tmp_path, monkeypatch, enabled=True, events_file=events)
    monkeypatch.setattr(
        bot, "_llamacpp_chat", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("LLM called"))
    )
    calls = _patch_healthy_collectors(monkeypatch)
    bot.answer_question("run full diagnostic")
    assert calls["full_test"] == [True]
    assert spoken[-1].startswith("Full diagnostic passed")
    rows = _write_jsonl(events)
    completed = next(row for row in rows if row["event"] == "diagnostic_completed")
    assert completed["full_test"] is True
    assert set(completed["collector_timings_ms"]) == {"vitals", "storage", "network", "devices"}
    assert "llm_request_started" not in [row["event"] for row in rows]


def test_chatbot_diagnostics_disabled_falls_back_to_existing_chat_path(
    chatbot_module, tmp_path, monkeypatch
):
    events = tmp_path / "events-off.jsonl"
    bot, spoken = _make_diag_bot(chatbot_module, tmp_path, monkeypatch, enabled=False, events_file=events)
    assert bot.diagnostics_enabled is False
    monkeypatch.setattr(
        chatbot_module,
        "run_system_diagnostics",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Pulse called while disabled")),
    )
    llm_calls = []
    responses = [{"message": {"content": "I think I am fine."}}]
    monkeypatch.setattr(
        bot,
        "_llamacpp_chat",
        lambda *a, **kw: (llm_calls.append("llamacpp") or responses[0]),
    )
    bot.answer_question("check your vitals")
    assert llm_calls == ["llamacpp"]
    assert spoken[-1] == "I think I am fine."
    rows = _write_jsonl(events)
    names = [row["event"] for row in rows]
    assert "diagnostic_completed" not in names
    assert "llm_request_started" in names
    route = next(row for row in rows if row["event"] == "route_selected")
    assert route["category"] == "CHAT"


def test_chatbot_miss_hint_is_privacy_safe(chatbot_module, tmp_path, monkeypatch):
    events = tmp_path / "events-miss.jsonl"
    bot, _ = _make_diag_bot(chatbot_module, tmp_path, monkeypatch, enabled=True, events_file=events)
    monkeypatch.setattr(
        bot, "_llamacpp_chat", lambda *a, **kw: {"message": {"content": "It is fast enough."}}
    )
    bot.answer_question("how fast is your internet")
    rows = _write_jsonl(events)
    missed = next(row for row in rows if row["event"] == "diagnostic_route_missed")
    assert missed["hint"] == "network"
    assert missed["question_chars"] == len("how fast is your internet")
    raw = events.read_text(encoding="utf-8")
    assert "how fast is your internet" not in raw
    assert "diagnostic_completed" not in [row["event"] for row in rows]
