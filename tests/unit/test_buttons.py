"""Unit tests for python/shatrox-buttons.py (GPIO map, K1-K4/K8, arbitration)."""

import time
from unittest.mock import MagicMock

import robot_ipc


def test_button_gpio_pin_mapping(buttons_module):
    assert buttons_module.BUTTON_MAP == {
        5: "K1",
        6: "K2",
        13: "K3",
        19: "K4",
        26: "K8",
    }
    assert 4 not in buttons_module.BUTTON_MAP


def test_k1_press_release_toggle_and_timeout(buttons_module, monkeypatch):
    sent = []
    monkeypatch.setattr(buttons_module, "send_ai_command", lambda cmd: (sent.append(cmd) or "OK"))

    fall = buttons_module.EdgeEvent.Type.FALLING_EDGE
    rise = buttons_module.EdgeEvent.Type.RISING_EDGE

    # Press starts recording, release stops recording
    buttons_module._handle_button_press_impl("K1", fall)
    assert sent == ["START_RECORDING"]
    assert buttons_module.k1_is_recording is True

    buttons_module._handle_button_press_impl("K1", rise)
    assert sent == ["START_RECORDING", "STOP_RECORDING"]
    assert buttons_module.k1_is_recording is False

    # Missed release -> second press acts as toggle fallback
    sent.clear()
    buttons_module._handle_button_press_impl("K1", fall)
    buttons_module._handle_button_press_impl("K1", fall)
    assert sent == ["START_RECORDING", "STOP_RECORDING"]
    assert buttons_module.k1_is_recording is False

    # Stuck recording exceeding K1_RECORDING_TIMEOUT -> forces stop then starts fresh
    sent.clear()
    buttons_module.k1_is_recording = True
    buttons_module.k1_recording_start_time = time.monotonic() - (buttons_module.K1_RECORDING_TIMEOUT + 5)
    buttons_module._handle_button_press_impl("K1", fall)
    assert sent == ["STOP_RECORDING", "START_RECORDING"]


def test_k1_failed_start_does_not_mark_recording_and_k8_sends_power_prep(
    buttons_module, monkeypatch
):
    sent_ai = []
    motor_stops = []
    shutdown_cmds = []

    monkeypatch.setattr(buttons_module, "send_ai_command", lambda cmd: (sent_ai.append(cmd) or None))
    monkeypatch.setattr(buttons_module, "send_motor_stop", lambda: (motor_stops.append(1) or "ok"))
    monkeypatch.setattr(
        buttons_module.subprocess,
        "run",
        lambda cmd, **kwargs: (shutdown_cmds.append(cmd) or MagicMock(returncode=0)),
    )
    buttons_module.k8_shutdown_started = False

    fall = buttons_module.EdgeEvent.Type.FALLING_EDGE
    buttons_module._handle_button_press_impl("K1", fall)
    assert sent_ai == ["START_RECORDING"]
    assert buttons_module.k1_is_recording is False

    # K8 sends POWER_PREP + motor stop before shutdown, and ignores duplicate presses
    sent_ai.clear()
    buttons_module._handle_button_press_impl("K8", fall)
    buttons_module._handle_button_press_impl("K8", fall)
    assert sent_ai == ["POWER_PREP"]
    assert motor_stops == [1]
    assert [c for c in shutdown_cmds if c and c[0] == "shutdown"] == [["shutdown", "-h", "now"]]


def test_k1_emergency_stop_response_does_not_start_recording(buttons_module, monkeypatch):
    sent = []
    monkeypatch.setattr(
        buttons_module,
        "send_ai_command",
        lambda cmd: (sent.append(cmd) or "STOPPED"),
    )
    buttons_module.k1_stop_lockout_until = 0.0
    fall = buttons_module.EdgeEvent.Type.FALLING_EDGE
    rise = buttons_module.EdgeEvent.Type.RISING_EDGE

    buttons_module._handle_button_press_impl("K1", fall)
    assert sent == ["START_RECORDING"]
    assert buttons_module.k1_is_recording is False
    assert buttons_module.k1_recording_start_time is None

    # Release after an emergency stop must not send STOP_RECORDING
    buttons_module._handle_button_press_impl("K1", rise)
    assert sent == ["START_RECORDING"]
    assert buttons_module.k1_is_recording is False

    # Rapid bounce / re-press during post-stop cooldown must not trigger recording
    buttons_module._handle_button_press_impl("K1", fall)
    assert sent == ["START_RECORDING"]
    assert buttons_module.k1_is_recording is False

    # Once cooldown expires, normal K1 recording works again
    buttons_module.k1_stop_lockout_until = 0.0
    monkeypatch.setattr(buttons_module, "send_ai_command", lambda cmd: (sent.append(cmd) or "OK"))
    buttons_module._handle_button_press_impl("K1", fall)
    assert sent == ["START_RECORDING", "START_RECORDING"]
    assert buttons_module.k1_is_recording is True
    buttons_module._handle_button_press_impl("K1", rise)


def test_k2_k4_k8_states_and_chatbot_arbitration(buttons_module, isolated_runtime, monkeypatch):
    state_file = str(isolated_runtime / "state.json")
    seen_states = []

    def fake_run(cmd, **kwargs):
        if cmd and cmd[0] == "speak":
            seen_states.append((cmd[1], robot_ipc.read_display_state(state_file)["state"]))
        m = MagicMock()
        m.returncode = 0
        return m

    monkeypatch.setattr(buttons_module.subprocess, "run", fake_run)
    fall = buttons_module.EdgeEvent.Type.FALLING_EDGE

    # K2 sets speaking then restores wake_listening
    buttons_module._handle_button_press_impl("K2", fall)
    assert seen_states[-1][1] == "speaking"
    assert robot_ipc.read_display_state(state_file)["state"] == "wake_listening"

    # K4 sets happy_speaking then restores wake_listening
    buttons_module._handle_button_press_impl("K4", fall)
    assert seen_states[-1][1] == "happy_speaking"
    assert robot_ipc.read_display_state(state_file)["state"] == "wake_listening"

    # Active chatbot speaking is NOT clobbered by K2
    robot_ipc.update_display_state(
        state="speaking",
        text="AI reply",
        answer="AI reply",
        owner="chatbot",
        state_file=state_file,
    )
    buttons_module._handle_button_press_impl("K2", fall)
    assert robot_ipc.read_display_state(state_file)["answer"] == "AI reply"
    assert robot_ipc.read_display_state(state_file)["owner"] == "chatbot"

    # K8 shutdown always overrides active state
    buttons_module.k8_shutdown_started = False
    monkeypatch.setattr(buttons_module, "send_ai_command", lambda cmd: "OK")
    monkeypatch.setattr(buttons_module, "send_motor_stop", lambda: "ok")
    buttons_module._handle_button_press_impl("K8", fall)
    assert robot_ipc.read_display_state(state_file)["state"] == "shutdown"
