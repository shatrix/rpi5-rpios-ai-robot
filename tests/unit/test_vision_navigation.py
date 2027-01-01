"""Unit tests for safe, cancel-aware vision navigation (search / come-here)."""

import configparser
import os
import threading
import time
from types import SimpleNamespace

import pytest
import robot_ipc
import system_tools


class FakeChatbot:
    def __init__(self, resolution=("224", "168")):
        self.logs = []
        self.notifications = []
        self._resolution = resolution

    def log(self, message, level="INFO"):
        self.logs.append((level, message))

    def speak_notification(self, text):
        self.notifications.append(text)

    def get_nav_vision_resolution(self):
        return self._resolution

    def get_nav_capture_timeout_ms(self):
        return 50

    def get_nav_jpeg_quality(self):
        return 75

    def get_nav_immediate_capture(self):
        return True


@pytest.fixture
def nav_env(tmp_path, isolated_runtime, monkeypatch):
    camera_dir = tmp_path / "camera"
    camera_dir.mkdir()
    monkeypatch.setattr(system_tools, "_CAMERA_DIR", str(camera_dir))
    monkeypatch.setattr(system_tools, "_LATEST_PHOTO_LINK", str(tmp_path / "latest-photo.jpg"))
    monkeypatch.setattr(system_tools, "_PHOTO_TRIGGER_FILE", str(tmp_path / "photo-trigger"))
    monkeypatch.setattr(system_tools, "_VISION_SETTLE_SECONDS", 0.0)
    monkeypatch.setattr(system_tools, "_detect_camera_cmd", lambda: "rpicam-still")
    bot = FakeChatbot()
    commands = []

    def fake_send(command):
        commands.append(dict(command))
        return {"status": "ok", "action": command.get("action")}

    monkeypatch.setattr(system_tools, "_send_motor_command", fake_send)
    monkeypatch.setattr(
        robot_ipc, "read_motion_state", lambda *args, **kwargs: {"action": "stopped"}
    )
    return SimpleNamespace(bot=bot, commands=commands, tmp_path=tmp_path)


def _install_capture(monkeypatch, tmp_path, fail_first=0):
    calls = []

    def fake_capture(camera_cmd, prefix, chatbot, cancel_event=None, limit=2):
        calls.append((camera_cmd, prefix))
        if len(calls) <= fail_first:
            return None
        path = tmp_path / f"{prefix}_{len(calls)}.jpg"
        path.write_bytes(b"\xff\xd8\xff\xd9")
        return str(path)

    monkeypatch.setattr(system_tools, "_capture_nav_frame_with_retry", fake_capture)
    return calls


def _install_model(monkeypatch, responses):
    calls = []
    queue = list(responses)

    def fake_query(chatbot, image_path, prompt):
        calls.append(prompt)
        if not queue:
            return "NO"
        value = queue.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(system_tools, "_query_nav_vision_with_retry", fake_query)
    return calls


def test_wait_for_motion_stopped_poll_cancel_and_timeout(isolated_runtime, monkeypatch):
    states = iter([{"action": "turning_right"}, {"action": "stopped"}])
    monkeypatch.setattr(robot_ipc, "read_motion_state", lambda *a, **k: next(states))
    ev = threading.Event()
    assert (
        system_tools._wait_for_motion_stopped(cancel_event=ev, timeout=1.0, poll_interval=0.001)
        == "stopped"
    )

    cancelled = threading.Event()
    cancelled.set()
    assert (
        system_tools._wait_for_motion_stopped(
            cancel_event=cancelled, timeout=1.0, poll_interval=0.001
        )
        == "cancelled"
    )

    monkeypatch.setattr(robot_ipc, "read_motion_state", lambda *a, **k: {"action": "moving_forward"})
    assert (
        system_tools._wait_for_motion_stopped(timeout=0.01, poll_interval=0.001) == "timeout"
    )


def test_run_vision_motion_waits_and_stops_on_cancel_timeout_and_blocked(monkeypatch):
    calls = []
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: (calls.append(dict(cmd)) or {"status": "ok"}),
    )

    monkeypatch.setattr(system_tools, "_wait_for_motion_stopped", lambda **kw: "stopped")
    ok = system_tools._run_vision_motion({"action": "turn_right", "angle": 45}, threading.Event())
    assert ok["status"] == "ok"
    assert calls == [{"action": "turn_right", "angle": 45}]

    monkeypatch.setattr(system_tools, "_wait_for_motion_stopped", lambda **kw: "cancelled")
    cancelled = system_tools._run_vision_motion(
        {"action": "move_forward", "speed": 60, "duration": 1.0}, threading.Event()
    )
    assert cancelled["status"] == "cancelled"
    assert calls[-1] == {"action": "stop"}

    monkeypatch.setattr(system_tools, "_wait_for_motion_stopped", lambda **kw: "timeout")
    timed_out = system_tools._run_vision_motion(
        {"action": "move_forward", "speed": 60, "duration": 1.0}, threading.Event()
    )
    assert timed_out["status"] == "timeout"
    assert calls[-1] == {"action": "stop"}

    monkeypatch.setattr(
        system_tools, "_send_motor_command", lambda cmd: {"status": "blocked", "message": "obstacle"}
    )
    blocked = system_tools._run_vision_motion(
        {"action": "move_forward", "speed": 60, "duration": 1.0}, threading.Event()
    )
    assert blocked["status"] == "blocked"


def test_capture_vision_frame_uses_nav_speed_flags_and_cancel(nav_env, monkeypatch):
    seen = {}

    class FakeProc:
        def __init__(self, args, **kwargs):
            seen["args"] = list(args)
            seen["kwargs"] = kwargs
            self.returncode = 0
            out = args[args.index("-o") + 1]
            with open(out, "wb") as f:
                f.write(b"\xff\xd8\xff\xd9")
            self._poll_n = 0

        def poll(self):
            self._poll_n += 1
            return None if self._poll_n == 1 else 0

        def communicate(self, timeout=None):
            return "", ""

        def terminate(self):
            self.returncode = -15

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

    monkeypatch.setattr(system_tools.subprocess, "Popen", FakeProc)
    path = system_tools._capture_vision_frame("rpicam-still", "search", nav_env.bot)
    assert path and os.path.exists(path)
    args = seen["args"]
    assert args[0] == "rpicam-still"
    assert "--immediate" in args
    assert "-q" in args and args[args.index("-q") + 1] == "75"
    assert "-t" in args and args[args.index("-t") + 1] == "50"
    assert args[args.index("--width") + 1] == "224"
    assert args[args.index("--height") + 1] == "168"
    assert args[args.index("--rotation") + 1] == "0"
    assert "--thumb" in args and args[args.index("--thumb") + 1] == "none"
    assert "--nopreview" in args

    legacy_cfg = configparser.ConfigParser()
    legacy_cfg["camera"] = {"rotation_180": "true"}
    nav_env.bot.config = legacy_cfg
    path_legacy = system_tools._capture_vision_frame("rpicam-still", "search_legacy", nav_env.bot)
    assert path_legacy and os.path.exists(path_legacy)
    assert seen["args"][seen["args"].index("--rotation") + 1] == "180"

    class HangingProc(FakeProc):
        def poll(self):
            return None

        def __init__(self, args, **kwargs):
            super().__init__(args, **kwargs)

    monkeypatch.setattr(system_tools.subprocess, "Popen", HangingProc)
    cancelled = threading.Event()
    cancelled.set()
    assert system_tools._capture_vision_frame(
        "rpicam-still", "search", nav_env.bot, cancel_event=cancelled
    ) is None


def test_capture_nav_frame_retries_once_then_aborts(nav_env, monkeypatch):
    calls = []

    def fake_capture(camera_cmd, prefix, chatbot, cancel_event=None):
        calls.append(prefix)
        return None if len(calls) == 1 else f"/tmp/{prefix}_{len(calls)}.jpg"

    monkeypatch.setattr(system_tools, "_capture_vision_frame", fake_capture)
    assert (
        system_tools._capture_nav_frame_with_retry(
            "rpicam-still", "search", nav_env.bot, threading.Event()
        )
        == "/tmp/search_2.jpg"
    )
    assert len(calls) == 2

    calls.clear()
    monkeypatch.setattr(
        system_tools, "_capture_vision_frame", lambda *a, **k: (calls.append("x") or None)
    )
    assert (
        system_tools._capture_nav_frame_with_retry(
            "rpicam-still", "search", nav_env.bot, threading.Event()
        )
        is None
    )
    assert len(calls) == 2


def test_query_nav_vision_retries_once_without_rotating(nav_env, monkeypatch):
    answers = iter([None, "YES_CENTER"])
    calls = []

    def fake_query(chatbot, image_path, prompt):
        calls.append(prompt)
        return next(answers, None)

    monkeypatch.setattr(system_tools, "_query_vision_model", fake_query)
    assert (
        system_tools._query_nav_vision_with_retry(nav_env.bot, "frame.jpg", "prompt")
        == "YES_CENTER"
    )
    assert len(calls) == 2

    calls.clear()
    monkeypatch.setattr(
        system_tools, "_query_vision_model", lambda *a, **k: (calls.append("x") or None)
    )
    assert system_tools._query_nav_vision_with_retry(nav_env.bot, "frame.jpg", "prompt") is None
    assert len(calls) == 2


def test_query_vision_model_uses_tight_low_latency_limits():
    bot = FakeChatbot()
    seen = {}

    def fake_chat(messages, **kwargs):
        seen["messages"] = messages
        seen.update(kwargs)
        return {"message": {"content": " yes_center "}}

    bot.ollama_chat = fake_chat
    assert system_tools._query_vision_model(bot, "frame.jpg", "prompt") == "YES_CENTER"
    assert seen["model_type"] == "vision"
    assert seen["temperature"] == 0.0
    assert seen["num_predict"] == 8


def test_vision_search_found_on_first_position(nav_env, monkeypatch):
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["YES_LEFT"])
    overlays = []
    monkeypatch.setattr(
        system_tools, "_show_photo_overlay", lambda path, chatbot: overlays.append(path)
    )

    result = system_tools.vision_search_object("find my phone", nav_env.bot)

    assert result == "Found it! The phone is to my left."
    assert len(captures) == 1
    assert len(overlays) == 1
    assert nav_env.commands == []
    assert nav_env.bot.notifications == ["Searching for phone"]


def test_vision_search_waits_for_turns_and_restores_heading_on_miss(nav_env, monkeypatch):
    events = []
    monkeypatch.setattr(
        system_tools,
        "_capture_nav_frame_with_retry",
        lambda *a, **k: events.append("capture") or str(nav_env.tmp_path / f"f_{len(events)}.jpg"),
    )

    def fake_query(chatbot, image_path, prompt):
        events.append("query")
        return "NO"

    monkeypatch.setattr(system_tools, "_query_nav_vision_with_retry", fake_query)

    result = system_tools.vision_search_object("find my phone", nav_env.bot)

    assert "I couldn't find the phone" in result
    captures = [e for e in events if e == "capture"]
    queries = [e for e in events if e == "query"]
    assert len(captures) == 8
    assert len(queries) == 8
    # 7 scan turns + 1 restore-to-original-heading turn.
    assert len(nav_env.commands) == 8
    assert all(
        cmd["action"] == "turn_right" and cmd["angle"] == 45 for cmd in nav_env.commands
    )
    # Every turn completes via _run_vision_motion before the next capture.
    assert events[:4] == ["capture", "query", "capture", "query"]


def test_vision_search_cancelled_during_turn_stops_and_does_not_capture_again(
    nav_env, monkeypatch
):
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["NO"])
    cancel = threading.Event()

    def fake_run_motion(command, cancel_event, timeout=system_tools._VISION_MOTION_TIMEOUT_S):
        cancel_event.set()
        return {"status": "cancelled", "response": {"status": "ok"}}

    monkeypatch.setattr(system_tools, "_run_vision_motion", fake_run_motion)
    result = system_tools.vision_search_object("find my phone", nav_env.bot, cancel_event=cancel)
    assert result == "Search cancelled."
    assert len(captures) == 1


def test_vision_search_camera_and_model_failures_abort_with_stop(nav_env, monkeypatch):
    _install_capture(monkeypatch, nav_env.tmp_path, fail_first=99)
    result = system_tools.vision_search_object("find my phone", nav_env.bot)
    assert result == "Camera capture failed."
    assert nav_env.commands[-1] == {"action": "stop"}

    nav_env.commands.clear()
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    calls = []

    def fail_model(chatbot, image_path, prompt):
        calls.append(prompt)
        return None

    monkeypatch.setattr(system_tools, "_query_nav_vision_with_retry", fail_model)
    result = system_tools.vision_search_object("find my phone", nav_env.bot)
    assert result == "Vision model is unavailable right now."
    assert len(calls) == 1
    assert len(captures) == 1
    assert nav_env.commands[-1] == {"action": "stop"}


def test_vision_come_here_left_moves_after_turn_and_stops_when_close(nav_env, monkeypatch):
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["YES_LEFT", "YES_CLOSE"])

    result = system_tools.vision_come_here(nav_env.bot)

    assert result == "I'm here!"
    assert len(captures) == 2
    assert nav_env.commands == [
        {"action": "turn_left", "speed": 100, "angle": 20},
        {"action": "move_forward", "speed": 60, "duration": 1.0},
        {"action": "stop"},
    ]
    assert nav_env.bot.notifications == ["Looking for you"]


def test_vision_come_here_center_waits_for_forward_then_closes(nav_env, monkeypatch):
    events = []
    monkeypatch.setattr(
        system_tools,
        "_capture_nav_frame_with_retry",
        lambda *a, **k: events.append("capture") or str(nav_env.tmp_path / f"f_{len(events)}.jpg"),
    )
    _install_model(monkeypatch, ["YES_CENTER", "YES_CLOSE"])
    real_run = system_tools._run_vision_motion

    def tracked_run(command, cancel_event, timeout=system_tools._VISION_MOTION_TIMEOUT_S):
        events.append("motion_start:" + command["action"])
        result = real_run(command, cancel_event, timeout=timeout)
        events.append("motion_done:" + command["action"])
        return result

    monkeypatch.setattr(system_tools, "_run_vision_motion", tracked_run)
    result = system_tools.vision_come_here(nav_env.bot)
    assert result == "I'm here!"
    assert nav_env.commands == [
        {"action": "move_forward", "speed": 60, "duration": 1.5},
        {"action": "stop"},
    ]
    # Next capture happens only after the forward motion is fully settled.
    assert events[:4] == [
        "capture",
        "motion_start:move_forward",
        "motion_done:move_forward",
        "capture",
    ]


def test_vision_come_here_searches_toward_last_seen_side(nav_env, monkeypatch):
    _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["YES_LEFT", "NO", "YES_CLOSE"])

    result = system_tools.vision_come_here(nav_env.bot)

    assert result == "I'm here!"
    assert nav_env.commands[:3] == [
        {"action": "turn_left", "speed": 100, "angle": 20},
        {"action": "move_forward", "speed": 60, "duration": 1.0},
        {"action": "turn_left", "speed": 100, "angle": 45},
    ]
    assert nav_env.commands[-1] == {"action": "stop"}


def test_vision_come_here_cancel_during_forward_stops_motors(nav_env, monkeypatch):
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["YES_CENTER"])
    cancel = threading.Event()

    def fake_wait(cancel_event=None, timeout=system_tools._VISION_MOTION_TIMEOUT_S):
        cancel_event.set()
        return "cancelled"

    monkeypatch.setattr(system_tools, "_wait_for_motion_stopped", fake_wait)
    result = system_tools.vision_come_here(nav_env.bot, cancel_event=cancel)
    assert result == "Coming to you cancelled."
    assert len(captures) == 1
    assert nav_env.commands == [
        {"action": "move_forward", "speed": 60, "duration": 1.5},
        {"action": "stop"},
    ]


def test_vision_come_here_camera_and_model_failures_abort_with_stop(nav_env, monkeypatch):
    _install_capture(monkeypatch, nav_env.tmp_path, fail_first=99)
    result = system_tools.vision_come_here(nav_env.bot)
    assert result == "Camera capture failed."
    assert nav_env.commands[-1] == {"action": "stop"}

    nav_env.commands.clear()
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    calls = []

    def fail_model(chatbot, image_path, prompt):
        calls.append(prompt)
        return None

    monkeypatch.setattr(system_tools, "_query_nav_vision_with_retry", fail_model)
    result = system_tools.vision_come_here(nav_env.bot)
    assert result == "Vision model is unavailable right now."
    assert len(calls) == 1
    assert len(captures) == 1
    assert nav_env.commands[-1] == {"action": "stop"}


def test_vision_come_here_blocked_forward_reports_obstacle_or_arrival(nav_env, monkeypatch):
    _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["NO", "YES_CENTER"])
    seen = []

    def fake_run(command, cancel_event, timeout=system_tools._VISION_MOTION_TIMEOUT_S):
        seen.append(command["action"])
        if command["action"] == "turn_right":
            return {"status": "ok", "response": {"status": "ok"}}
        return {"status": "blocked", "response": {"status": "blocked"}}

    monkeypatch.setattr(system_tools, "_run_vision_motion", fake_run)
    result = system_tools.vision_come_here(nav_env.bot)
    assert result == "I'm here!"
    assert seen == ["turn_right", "move_forward"]
    assert nav_env.commands[-1] == {"action": "stop"}


def test_vision_search_cancel_before_start_stops_without_capture(nav_env, monkeypatch):
    calls = []
    monkeypatch.setattr(
        system_tools,
        "_capture_nav_frame_with_retry",
        lambda *a, **k: (calls.append("capture") or None),
    )
    cancel = threading.Event()
    cancel.set()
    result = system_tools.vision_search_object("find my phone", nav_env.bot, cancel_event=cancel)
    assert result == "Search cancelled."
    assert calls == []
    assert nav_env.commands == [{"action": "stop"}]


def test_vision_search_turn_error_stops_and_reports_motor_unavailable(nav_env, monkeypatch):
    _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["NO"])
    monkeypatch.setattr(
        system_tools,
        "_run_vision_motion",
        lambda *a, **k: {"status": "error", "response": {"status": "error", "message": "down"}},
    )
    result = system_tools.vision_search_object("find my phone", nav_env.bot)
    assert result == "I cannot turn to keep searching because the motor controller is unavailable."
    assert nav_env.commands[-1] == {"action": "stop"}


def test_vision_come_here_never_finds_person_skips_final_turn_and_stops(
    nav_env, monkeypatch
):
    captures = _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["NO"])
    result = system_tools.vision_come_here(nav_env.bot)
    assert result == "I couldn't find you. Please make sure you're visible and try again."
    assert len(captures) == 15
    # 14 scan turns (skips a useless turn after attempt 15) + final stop.
    assert len(nav_env.commands) == 15
    assert nav_env.commands[:-1] == [
        {"action": "turn_right", "speed": 100, "angle": 45} for _ in range(14)
    ]
    assert nav_env.commands[-1] == {"action": "stop"}


def test_vision_come_here_turn_timeout_stops_safely(nav_env, monkeypatch):
    _install_capture(monkeypatch, nav_env.tmp_path)
    _install_model(monkeypatch, ["NO"])
    monkeypatch.setattr(
        system_tools,
        "_run_vision_motion",
        lambda *a, **k: {"status": "timeout", "response": {"status": "ok"}},
    )
    result = system_tools.vision_come_here(nav_env.bot)
    assert result == "Motor controller is unavailable."
    assert nav_env.commands[-1] == {"action": "stop"}


def test_visual_parsers_accept_exact_token_variants():
    assert system_tools._parse_search_response("YES_CENTER") == (True, "straight ahead")
    assert system_tools._parse_search_response("YES_RIGHT") == (True, "to my right")
    assert system_tools._parse_search_response("YES_LEFT") == (True, "to my left")
    assert system_tools._parse_search_response("NO") == (False, "")
