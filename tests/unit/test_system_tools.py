"""Unit tests for python/system_tools.py (routing, scoping, clamping, vision parsers)."""

import threading
from unittest.mock import MagicMock

import pytest
import system_tools


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("take a picture", "CAMERA_COMMAND"),
        ("what do you see", "CAMERA_COMMAND"),
        ("stop", "MOTOR_STOP"),
        ("stop moving", "MOTOR_STOP"),
        ("halt", "MOTOR_STOP"),
        ("shut down", "SHUTDOWN_COMMAND"),
        ("power off", "SHUTDOWN_COMMAND"),
        ("explore the room", "MOTOR_EXPLORE"),
        ("explore", "MOTOR_EXPLORE"),
        ("explode", "MOTOR_EXPLORE"),
        ("start exploding", "MOTOR_EXPLORE"),
        ("exploration mode", "MOTOR_EXPLORE"),
        ("wander around", "MOTOR_EXPLORE"),
        ("find my cup", "VISION_SEARCH"),
        ("look for the red ball", "VISION_SEARCH"),
        ("come here", "VISION_COME_HERE"),
        ("what time is it", "TIME_COMMAND"),
        ("what's the date today", "DATE_COMMAND"),
        ("how far is the wall", "DISTANCE_QUERY"),
        ("set volume to fifty", "VOLUME_COMMAND"),
        ("volume to forty percent", "VOLUME_COMMAND"),
        ("sit volume to forty percent", "VOLUME_COMMAND"),
        ("volume 40", "VOLUME_COMMAND"),
        ("turn volume up", "VOLUME_COMMAND"),
        ("what is volume", None),
        ("move forward 2 seconds", "MOTOR_FORWARD"),
        ("go back", "MOTOR_BACKWARD"),
        ("turn left", "MOTOR_LEFT"),
        ("rotate right", "MOTOR_RIGHT"),
        ("what is the capital of Egypt", None),
        ("tell me a joke about robots", None),
        ("why did the battery explode", None),
        # C4 safety & precedence regressions
        ("cancel exploring", "MOTOR_STOP"),
        ("stop exploration", "MOTOR_STOP"),
        ("stop now.", "MOTOR_STOP"),
        ("tell me about space exploration", None),
        ("what is reverse osmosis", None),
        ("don't shut down", None),
        ("do not move forward", None),
        ("never explore", None),
        ("how do I shut down Linux", None),
        ("how far is Mars", None),
        ("mute the volume", "VOLUME_COMMAND"),
        ("volume max", "VOLUME_COMMAND"),
        ("make it louder", "VOLUME_COMMAND"),
        ("a little quieter", "VOLUME_COMMAND"),
        # Anchored time/date/camera precision regressions
        ("what's the current time", "TIME_COMMAND"),
        ("what time is it right now please", "TIME_COMMAND"),
        ("could you tell me the time please", "TIME_COMMAND"),
        ("what day is it today", "DATE_COMMAND"),
        ("what is the date today please", "DATE_COMMAND"),
        ("what can you see right now", "CAMERA_COMMAND"),
        ("can you describe what you see", "CAMERA_COMMAND"),
        ("could you show me what you see right now please", "CAMERA_COMMAND"),
        ("what time does the store open", None),
        ("what date does the store open", None),
        ("what do you see in this city", None),
    ],
)
def test_detect_command_category(phrase, expected):
    assert system_tools.detect_command_category(phrase) == expected


def test_explicit_web_search_beats_action_and_time_regexes():
    assert (
        system_tools.detect_command_category(
            "search the web for what time the store opens",
            web_search_enabled=True,
            web_search_config={},
        )
        == "WEB_SEARCH"
    )
    assert (
        system_tools.detect_command_category(
            "search the web for Mars exploration",
            web_search_enabled=True,
            web_search_config={},
        )
        == "WEB_SEARCH"
    )


def test_motor_stop_beats_shutdown_precedence():
    assert system_tools.detect_command_category("stop") == "MOTOR_STOP"
    assert system_tools.detect_command_category("stop moving") == "MOTOR_STOP"
    assert system_tools.detect_command_category("shut down now") == "SHUTDOWN_COMMAND"


def test_get_tools_for_category_scoping_and_fallback():
    vol_tools = system_tools.get_tools_for_category("VOLUME_COMMAND")
    assert [t["function"]["name"] for t in vol_tools] == ["set_volume"]

    fwd_tools = system_tools.get_tools_for_category("MOTOR_FORWARD")
    assert [t["function"]["name"] for t in fwd_tools] == ["motor_forward"]

    # Unmapped categories fall back to all TOOL_DEFINITIONS
    all_tools = system_tools.get_tools_for_category("VISION_SEARCH")
    assert len(all_tools) == len(system_tools.TOOL_DEFINITIONS)


def test_set_volume_clamps_bounds(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        m = MagicMock()
        m.returncode = 0
        return m

    monkeypatch.setattr(system_tools.subprocess, "run", fake_run)

    assert "100%" in system_tools.set_volume(150)
    assert "100%" in calls[-1]
    assert "0%" in system_tools.set_volume(-20)
    assert "0%" in calls[-1]
    assert "50%" in system_tools.set_volume("50")
    assert "50%" in calls[-1]


def test_set_volume_falls_back_to_pcm_for_speakerphone(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        m = MagicMock()
        if cmd == ["aplay", "-l"]:
            m.returncode = 0
            m.stdout = "card 0: P3200 [Plantronics Calisto 3200], device 0: USB Audio [USB Audio]\n"
            m.stderr = ""
        elif "Speaker" in cmd:
            m.returncode = 1
            m.stderr = "amixer: Unable to find simple control 'Speaker',0"
            m.stdout = ""
        else:
            m.returncode = 0
            m.stderr = ""
            m.stdout = "Mono: Playback 13 [65%] [-14.00dB] [on]"
        return m

    monkeypatch.setattr(system_tools.subprocess, "run", fake_run)

    assert system_tools.set_volume(65) == "Volume set to 65%"
    assert calls == [
        ["aplay", "-l"],
        ["amixer", "-c", "0", "set", "Speaker", "65%", "unmute"],
        ["amixer", "-c", "0", "set", "PCM", "65%", "unmute"],
    ]

    calls.clear()
    assert system_tools.set_volume(0) == "Volume set to 0%"
    assert calls == [
        ["aplay", "-l"],
        ["amixer", "-c", "0", "set", "Speaker", "0%"],
        ["amixer", "-c", "0", "set", "PCM", "0%"],
    ]


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("set volume to 40%", 40),
        ("set volume to forty percent", 40),
        ("volume to forty percent", 40),
        ("sit volume to forty percent", 40),
        ("set volume too fifty", 50),
        ("change volume to thirty", 30),
        ("set volume to forty five percent", 45),
        ("turn volume to one hundred", 100),
        ("set volume to a hundred", 100),
        ("volume to zero", 0),
        ("mute the volume", 0),
        ("set volume to max", 100),
        ("set volume to 150", 100),
        ("volume 40", 40),
        ("turn volume up", None),
        ("turn volume up 10 percent", None),
        ("turn volume down 20 percent", None),
        ("volume up", None),
        ("set volume", None),
        ("what is volume", None),
        ("set volume to banana", None),
        ("play music at 40 percent", None),
    ],
)
def test_parse_volume_percentage_asr_tolerant(phrase, expected):
    assert system_tools.parse_volume_percentage(phrase) == expected


def test_extract_object_and_vision_response_parsers():
    assert system_tools._extract_object_from_command("find my blue mug") == "blue mug"
    assert system_tools._extract_object_from_command("look for the keys") == "keys"

    assert system_tools._parse_search_response("YES, I see a mug on the desk.") == (True, "ahead")
    assert system_tools._parse_search_response("YES, mug on the LEFT") == (True, "to my left")
    assert system_tools._parse_search_response("NO, nothing here.") == (False, "")

    assert system_tools._parse_come_here_response("YES, LEFT side of frame") == "LEFT"
    assert system_tools._parse_come_here_response("YES, RIGHT corner") == "RIGHT"
    assert system_tools._parse_come_here_response("YES, CENTER ahead") == "CENTER"
    assert system_tools._parse_come_here_response("YES, CLOSE right in front") == "CLOSE"
    assert system_tools._parse_come_here_response("NO person visible") == "NO"


def test_vision_cancel_event_lifecycle():
    ev = threading.Event()
    system_tools._register_vision_cancel_event(ev)
    assert system_tools.is_vision_interrupted(ev) is False

    system_tools.vision_stop()
    assert ev.is_set() is True
    assert system_tools.is_vision_interrupted(ev) is True


def test_execute_tool_unknown_returns_message():
    res = system_tools.execute_tool("nonexistent_tool", {})
    assert "Unknown function" in res
