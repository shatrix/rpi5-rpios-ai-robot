"""Unit tests for python/motor_controller.py (calibration, polarity, avoidance, INI)."""

import configparser
import json
import re
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import robot_ipc


class FakePCA:
    def __init__(self, addr, debug=False):
        self.addr = addr
        self.freq = None
        self.duties = {}
        self.levels = {}

    def setPWMFreq(self, freq):
        self.freq = freq

    def setDutycycle(self, channel, duty):
        self.duties[channel] = duty

    def setLevel(self, channel, level):
        self.levels[channel] = level


def _make_controller(motor_module, monkeypatch, config_text=None, tmp_path=None):
    monkeypatch.setattr(motor_module, "WavesharePCA9685", FakePCA)
    monkeypatch.setattr(motor_module, "MOTOR_LIBS_AVAILABLE", True)
    monkeypatch.setattr(motor_module, "GPIOD_AVAILABLE", True)
    if config_text is not None and tmp_path is not None:
        cfg_file = tmp_path / "motor.ini"
        cfg_file.write_text(config_text)
        monkeypatch.setattr(motor_module, "MOTOR_CONFIG_FILE", str(cfg_file))
    return motor_module.MotorController()


def test_speed_threshold_compensation_and_clamping(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)

    # Below MIN_MOTOR_THRESHOLD (60) -> bumped to 60; left boosted by 1.2 -> 72
    mc.set_motor_speed(0, 30)
    mc.set_motor_speed(1, 30)
    assert mc.pca.duties[mc.PWMA] == 72
    assert mc.pca.duties[mc.PWMB] == 60

    # Zero stays zero
    mc.set_motor_speed(0, 0)
    mc.set_motor_speed(1, 0)
    assert mc.pca.duties[mc.PWMA] == 0
    assert mc.pca.duties[mc.PWMB] == 0

    # Above 100 clamps cleanly
    mc.set_motor_speed(0, 150)
    mc.set_motor_speed(1, 150)
    assert mc.pca.duties[mc.PWMA] == 100
    assert mc.pca.duties[mc.PWMB] == 100


def test_turn_polarity_matches_hardware_wiring(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module.time, "sleep", lambda _: None)

    recorded = []
    orig_dir = mc.set_motor_direction

    def spy_dir(motor, direction):
        recorded.append((motor, direction))
        return orig_dir(motor, direction)

    monkeypatch.setattr(mc, "set_motor_direction", spy_dir)

    # Physical polarity: turn_left = Left fwd + Right rev; turn_right = Left rev + Right fwd
    mc.turn_left(speed=100, angle=90)
    assert (0, "forward") in recorded and (1, "backward") in recorded

    recorded.clear()
    mc.turn_right(speed=100, angle=90)
    assert (0, "backward") in recorded and (1, "forward") in recorded


def test_obstacle_avoidance_behaviors_and_alternation(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module.time, "sleep", lambda _: None)

    actions = []
    monkeypatch.setattr(mc, "_raw_move_backward", lambda s, d: actions.append("backup"))
    monkeypatch.setattr(mc, "_raw_turn_left", lambda s, d: actions.append("turn_left"))
    monkeypatch.setattr(mc, "_raw_turn_right", lambda s, d: actions.append("turn_right"))
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", lambda speed=50: actions.append("resume"))

    # stop_only
    mc.obstacle_behavior = motor_module.OBSTACLE_BEHAVIOR_STOP
    mc.obstacle_left = True
    mc.obstacle_right = False
    mc.perform_obstacle_avoidance()
    assert actions == []

    # backup_and_turn: left blocked -> backup + turn_right
    mc.obstacle_behavior = motor_module.OBSTACLE_BEHAVIOR_AVOID
    mc.perform_obstacle_avoidance()
    assert actions == ["backup", "turn_right"]

    # right blocked -> backup + turn_left
    actions.clear()
    mc.obstacle_left = False
    mc.obstacle_right = True
    mc.perform_obstacle_avoidance()
    assert actions == ["backup", "turn_left"]

    # both blocked -> alternates direction & auto-resumes in explore_mode
    actions.clear()
    mc.obstacle_left = True
    mc.obstacle_right = True
    mc.explore_mode = True
    mc.running = True
    mc.last_turn_was_left = True
    mc.perform_obstacle_avoidance()
    assert actions == ["backup", "turn_right", "resume"]

    actions.clear()
    mc.perform_obstacle_avoidance()
    assert actions == ["backup", "turn_left", "resume"]


def test_optional_motor_ini_overrides(motor_module, tmp_path, monkeypatch):
    cfg = """
[sensors]
obstacle_distance_cm = 25

[motors]
default_speed = 65

[avoidance]
behavior = backup
"""
    mc = _make_controller(motor_module, monkeypatch, config_text=cfg, tmp_path=tmp_path)
    assert mc.obstacle_distance_cm == 25.0
    assert mc.current_speed == 65
    assert mc.obstacle_behavior == "backup"


def test_motor_setup_template_matches_runtime_config_parser(motor_module, tmp_path, monkeypatch):
    script = (Path(__file__).resolve().parents[2] / "scripts" / "11-motor-setup.sh").read_text(encoding="utf-8")
    match = re.search(r"cat > /etc/motor-control/config\.ini << 'EOF'\n(.*?)\nEOF", script, re.DOTALL)
    assert match, "motor setup template heredoc not found"
    cfg_text = match.group(1)

    cfg = configparser.ConfigParser()
    cfg.read_string(cfg_text)
    assert cfg.getint("motors", "default_speed") == 70
    assert cfg.getfloat("sensors", "obstacle_distance_cm") == 20.0
    assert cfg.get("avoidance", "behavior") == "backup_and_turn"

    cfg_file = tmp_path / "motor.ini"
    cfg_file.write_text(cfg_text, encoding="utf-8")
    monkeypatch.setattr(motor_module, "MOTOR_CONFIG_FILE", str(cfg_file))
    mc = _make_controller(motor_module, monkeypatch)
    assert mc.current_speed == 70
    assert mc.obstacle_distance_cm == 20.0
    assert mc.obstacle_behavior == "backup_and_turn"


def test_motion_state_published_on_init_and_actions(motor_module, isolated_runtime, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module.time, "sleep", lambda _: None)
    motion_file = str(isolated_runtime / "motion.json")

    st0 = robot_ipc.read_motion_state(motion_file)
    assert st0["action"] == "stopped"
    assert st0["obstacle"] == "none"
    assert st0["explore"] is False

    mc.move_forward(speed=70, duration=0)
    assert robot_ipc.read_motion_state(motion_file)["action"] == "moving_forward"

    mc.stop()
    assert robot_ipc.read_motion_state(motion_file)["action"] == "stopped"

    # Explore flag is published in motion.json and cleared on stop/explore_stop.
    resp = mc.handle_command(json.dumps({"action": "explore_start"}))
    assert resp["status"] == "ok"
    assert robot_ipc.read_motion_state(motion_file)["explore"] is True
    mc.stop()
    assert robot_ipc.read_motion_state(motion_file)["explore"] is False


def test_visual_hint_validation_ttl_clear_and_explore_only(motor_module, isolated_runtime, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(mc, "read_distance_left", lambda: 120.0)
    monkeypatch.setattr(mc, "read_distance_right", lambda: 120.0)
    motion_file = str(isolated_runtime / "motion.json")
    mc.running = True

    # Ignored unless explore_mode is active.
    resp = mc.handle_command(json.dumps({
        "action": "set_visual_hint", "steer": 0.5, "speed_scale": 0.8, "blocked": False, "ttl": 0.6,
    }))
    assert resp == {"status": "ignored", "reason": "not_exploring"}

    mc.explore_mode = True
    # Invalid boolean/number types and non-finite values rejected.
    for bad_cmd in (
        {"action": "set_visual_hint", "steer": 0.2, "blocked": "false", "ttl": 0.6},
        {"action": "set_visual_hint", "steer": float("inf"), "blocked": False, "ttl": 0.6},
        {"action": "set_visual_hint", "steer": 0.2, "blocked": False, "ttl": float("nan")},
        {"action": "set_visual_hint", "steer": "0.2", "blocked": False, "ttl": 0.6},
    ):
        bad = mc.handle_command(json.dumps(bad_cmd, allow_nan=True))
        assert bad["status"] == "error"

    # Values clamp to safe bounds instead of driving extreme motion.
    resp = mc.handle_command(json.dumps({
        "action": "set_visual_hint", "steer": 5.0, "speed_scale": -2.0, "blocked": False, "ttl": 5.0,
    }))
    assert resp["status"] == "ok"
    assert resp["steer"] == 1.0 and resp["speed_scale"] == 0.25 and resp["ttl"] == 1.0
    status = mc.handle_command(json.dumps({"action": "get_status"}))
    assert status["visual_hint_active"] is True

    # Ignored while ultrasonic avoidance owns the motion layer.
    mc.avoidance_in_progress = True
    resp = mc.set_visual_hint(0.1, 0.9, False, 0.6)
    assert resp == {"status": "ignored", "reason": "avoidance"}
    mc.avoidance_in_progress = False

    # TTL expiry makes the hint inactive without explicitly clearing it.
    mc.set_visual_hint(0.4, 0.8, False, 0.2)
    assert mc._get_active_visual_hint() is not None
    mc._visual_hint_expires_at = time.monotonic() - 0.01
    assert mc._get_active_visual_hint() is None
    assert mc.handle_command(json.dumps({"action": "get_status"}))["visual_hint_active"] is False

    # Hints are cleared by stop, explore_stop, explore_start, and avoidance.
    mc.set_visual_hint(0.4, 0.8, False, 1.0)
    mc.stop()
    assert mc._get_active_visual_hint() is None
    mc.running = True
    assert mc.handle_command(json.dumps({"action": "explore_start"}))["status"] == "ok"
    mc.set_visual_hint(0.4, 0.8, False, 1.0)
    assert mc.handle_command(json.dumps({"action": "explore_stop"}))["status"] == "ok"
    assert mc._get_active_visual_hint() is None
    assert robot_ipc.read_motion_state(motion_file)["explore"] is False
    mc.running = True
    assert mc.handle_command(json.dumps({"action": "explore_start"}))["status"] == "ok"
    mc.set_visual_hint(0.4, 0.8, False, 1.0)
    monkeypatch.setattr(mc, "_stop_motors", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_wait_avoidance", lambda *a, **k: True)
    monkeypatch.setattr(mc, "_raw_move_backward", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_raw_turn_left", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_raw_turn_right", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", lambda *a, **k: None)
    mc.obstacle_behavior = motor_module.OBSTACLE_BEHAVIOR_STOP
    mc.perform_obstacle_avoidance()
    assert mc._get_active_visual_hint() is None
    mc.stop()


def test_visual_hint_blends_apf_and_visual_valley_turn(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True

    # Visual right steer must make the right side faster/left slower than neutral.
    mc._apply_explore_apf(150.0, 150.0)
    neutral = (mc._target_left, mc._target_right)
    mc.set_visual_hint(-0.5, 0.6, False, 1.0)
    mc._apply_explore_apf(150.0, 150.0)
    assert mc._target_left < neutral[0]
    assert mc._target_right > neutral[1]

    # Confirmed visual block turns toward the clearer side and resumes explore.
    calls = []
    monkeypatch.setattr(mc, "_stop_motors", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_wait_avoidance", lambda *a, **k: True)
    monkeypatch.setattr(mc, "_raw_turn_left", lambda speed, duration: calls.append(("left", speed, duration)))
    monkeypatch.setattr(mc, "_raw_turn_right", lambda speed, duration: calls.append(("right", speed, duration)))
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", lambda speed=50: calls.append(("resume", speed)))
    mc.set_visual_hint(0.85, 0.25, True, 1.0)
    mc._perform_visual_valley_turn(prefer_left=False)
    assert calls[0][0] == "right"
    assert calls[-1][0] == "resume"
    calls.clear()
    mc.set_visual_hint(0.85, 0.25, True, 1.0)
    mc._perform_visual_valley_turn(prefer_left=True)
    assert calls[0][0] == "left"


def test_visual_valley_turn_aborts_and_does_not_resume_after_stop(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True
    resume_calls = []
    turn_started = threading.Event()

    def fake_raw_turn(speed, duration):
        turn_started.set()
        cancel = mc._active_avoidance_cancel
        assert cancel is not None and cancel.wait(1.0) is True

    monkeypatch.setattr(mc, "_stop_motors", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_raw_turn_left", fake_raw_turn)
    monkeypatch.setattr(mc, "_raw_turn_right", fake_raw_turn)
    monkeypatch.setattr(
        mc, "_raw_move_forward_continuous", lambda speed=50: resume_calls.append(speed)
    )
    worker = threading.Thread(target=mc._perform_visual_valley_turn, kwargs={"prefer_left": True})
    worker.start()
    assert turn_started.wait(1.0)
    mc.stop()
    worker.join(timeout=1.5)
    assert not worker.is_alive()
    assert resume_calls == []
    assert mc.avoidance_in_progress is False
    assert mc._get_active_visual_hint() is None


def test_visual_stall_hint_validation_and_backup_turn_escape(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True

    # Non-boolean stalled rejected
    bad = mc.handle_command(json.dumps({"action": "set_visual_hint", "steer": 0.2, "stalled": "yes"}))
    assert bad["status"] == "error"

    # Valid stalled hint accepted while exploring
    ok = mc.handle_command(
        json.dumps({"action": "set_visual_hint", "steer": -0.4, "speed_scale": 0.25, "stalled": True, "ttl": 0.6})
    )
    assert ok["status"] == "ok" and ok["stalled"] is True
    assert mc._get_active_visual_stall() == (True, -0.4)

    # Escape routine stops, backs up, turns toward clearer side, then resumes explore
    seq = []
    monkeypatch.setattr(mc, "_stop_motors", lambda *a, **k: seq.append("stop"))
    monkeypatch.setattr(mc, "_wait_avoidance", lambda d, ev: True)
    monkeypatch.setattr(mc, "_raw_move_backward", lambda spd, dur: seq.append(("back", spd, dur)))
    monkeypatch.setattr(mc, "_raw_turn_left", lambda speed, duration: seq.append(("left", speed, duration)))
    monkeypatch.setattr(mc, "_raw_turn_right", lambda speed, duration: seq.append(("right", speed, duration)))
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", lambda speed=50: seq.append(("resume", speed)))

    mc._perform_visual_stall_escape(prefer_left=False)
    assert seq[0] == "stop"
    assert seq[1][0] == "back" and seq[1][2] == 0.9
    assert seq[2][0] == "right"
    assert seq[3][0] == "resume"
    assert mc._get_active_visual_stall() == (False, 0.0)


def test_visual_stall_escape_aborts_and_does_not_resume_after_stop(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True
    resume_calls = []
    turn_calls = []
    backup_started = threading.Event()

    def fake_raw_backup(speed, duration):
        backup_started.set()
        cancel = mc._active_avoidance_cancel
        assert cancel is not None and cancel.wait(1.0) is True

    monkeypatch.setattr(mc, "_stop_motors", lambda *a, **k: None)
    monkeypatch.setattr(mc, "_raw_move_backward", fake_raw_backup)
    monkeypatch.setattr(mc, "_raw_turn_left", lambda speed, duration: turn_calls.append("left"))
    monkeypatch.setattr(mc, "_raw_turn_right", lambda speed, duration: turn_calls.append("right"))
    monkeypatch.setattr(
        mc, "_raw_move_forward_continuous", lambda speed=50: resume_calls.append(speed)
    )
    worker = threading.Thread(target=mc._perform_visual_stall_escape, kwargs={"prefer_left": True})
    worker.start()
    assert backup_started.wait(1.0)
    mc.stop()
    worker.join(timeout=1.5)
    assert not worker.is_alive()
    assert turn_calls == []
    assert resume_calls == []
    assert mc.avoidance_in_progress is False
    assert mc._get_active_visual_stall() == (False, 0.0)


def test_stop_immediately_aborts_active_obstacle_avoidance(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module, "BACKUP_DURATION", 2.0)
    monkeypatch.setattr(motor_module, "AVOID_TURN_DURATION", 2.0)

    turned = []
    resumed = []
    orig_turn_right = mc._raw_turn_right
    orig_resume = mc._raw_move_forward_continuous

    def spy_turn(speed, duration):
        turned.append(True)
        return orig_turn_right(speed, duration)

    def spy_resume(speed=50):
        resumed.append(True)
        return orig_resume(speed)

    monkeypatch.setattr(mc, "_raw_turn_right", spy_turn)
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", spy_resume)

    mc.running = True
    mc.explore_mode = True
    mc.obstacle_behavior = motor_module.OBSTACLE_BEHAVIOR_AVOID
    mc.obstacle_left = True
    mc.obstacle_right = False

    t0 = time.monotonic()
    avoid_thread = threading.Thread(target=mc.perform_obstacle_avoidance, daemon=True)
    avoid_thread.start()
    time.sleep(0.05)
    mc.stop()
    avoid_thread.join(timeout=1.0)
    elapsed = time.monotonic() - t0

    assert not avoid_thread.is_alive()
    assert elapsed < 0.8
    assert turned == []
    assert resumed == []
    assert mc.explore_mode is False
    assert mc.is_moving_forward is False


def test_explore_corner_obstacle_retriggers_without_lunging_into_wall(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module, "INTER_SENSOR_DELAY", 0.005)
    monkeypatch.setattr(motor_module, "SENSOR_READ_INTERVAL", 0.005)
    monkeypatch.setattr(motor_module, "BACKUP_DURATION", 0.01)
    monkeypatch.setattr(motor_module, "AVOID_TURN_DURATION", 0.01)

    avoid_count = []
    resumes = []
    orig_avoid = mc.perform_obstacle_avoidance
    orig_resume = mc._raw_move_forward_continuous

    def spy_avoid(verify_clear=False):
        avoid_count.append(verify_clear)
        return orig_avoid(verify_clear=verify_clear)

    def spy_resume(speed=50):
        resumes.append(speed)
        return orig_resume(speed)

    monkeypatch.setattr(mc, "perform_obstacle_avoidance", spy_avoid)
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", spy_resume)

    # Persistent corner wall on both sensors (<20cm)
    monkeypatch.setattr(mc, "read_distance_left", lambda: 10.0)
    monkeypatch.setattr(mc, "read_distance_right", lambda: 10.0)

    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True
    loop_thread = threading.Thread(target=mc.obstacle_monitoring_loop, daemon=True)
    loop_thread.start()
    try:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and len(avoid_count) < 2:
            time.sleep(0.02)
        assert len(avoid_count) >= 2, "corner obstacle must re-trigger avoidance"
        assert resumes == [], "must not lunge forward while path stays blocked"
    finally:
        mc.running = False
        mc.stop()
        loop_thread.join(timeout=1.5)


def test_motor_input_validation_speed_zero_and_reverse_flags(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.explore_mode = True
    mc.is_moving_forward = True

    # Reverse and turn clear forward/explore flags
    mc.start_move_backward(speed=60, duration=0)
    assert mc.is_moving_forward is False
    assert mc.explore_mode is False

    # speed=0 stops motors instead of falling back to default speed
    mc.start_move_forward(speed=0, duration=0)
    assert mc.pca.duties[mc.PWMA] == 0
    assert mc.pca.duties[mc.PWMB] == 0
    assert mc.is_moving_forward is False

    # Invalid NaN/inf/negative inputs rejected cleanly
    for bad in (
        {"action": "move_forward", "duration": -1},
        {"action": "move_forward", "duration": float("nan")},
        {"action": "turn_left", "angle": 0},
        {"action": "turn_right", "angle": float("inf")},
        {"action": "move_forward", "speed": True},
    ):
        resp = mc.handle_command(json.dumps(bad, allow_nan=True))
        assert resp["status"] == "error", bad

    # get_sensors honors configured obstacle_distance_cm
    mc.obstacle_distance_cm = 35.0
    mc.last_distance_left = 30.0
    mc.last_distance_right = 50.0
    mc.running = False
    monkeypatch.setattr(mc, "read_distance_left", lambda: 30.0)
    monkeypatch.setattr(mc, "read_distance_right", lambda: 50.0)
    sensors = mc.handle_command(json.dumps({"action": "get_sensors"}))
    assert sensors["obstacle_left"] is True
    assert sensors["obstacle_right"] is False


def test_hold_drive_auto_stops_on_ttl_and_respects_obstacles(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)

    # Blocked forward when obstacle detected
    mc.obstacle_detected = True
    resp = mc.handle_command(json.dumps({
        "action": "hold_drive",
        "direction": "move_forward",
        "speed": 80,
        "ttl": 0.2,
    }))
    assert resp["status"] == "blocked"
    assert mc.pca.duties.get(mc.PWMA, 0) == 0

    # Clear path: hold drive moves forward and auto-stops after TTL expires
    mc.obstacle_detected = False
    resp = mc.handle_command(json.dumps({
        "action": "hold_drive",
        "direction": "move_forward",
        "speed": 80,
        "ttl": 0.2,
    }))
    assert resp["status"] == "ok"
    assert mc.is_moving_forward is True
    assert mc.pca.duties[mc.PWMB] == 80

    # Wait for dead-man TTL expiry
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline and mc.pca.duties[mc.PWMB] > 0:
        time.sleep(0.02)
    assert mc.pca.duties[mc.PWMA] == 0
    assert mc.pca.duties[mc.PWMB] == 0
    assert mc.is_moving_forward is False

    # Refreshing heartbeat extends motion; explicit stop cancels immediately
    resp = mc.handle_command(json.dumps({
        "action": "hold_drive",
        "direction": "turn_left",
        "speed": 75,
        "ttl": 0.5,
    }))
    assert resp["status"] == "ok"
    assert mc.pca.duties[mc.PWMB] == 75
    mc.stop()
    assert mc.pca.duties[mc.PWMA] == 0
    assert mc.pca.duties[mc.PWMB] == 0
    assert mc._hold_timer is None


def test_raw_explore_resume_refuses_after_stop_or_cancel(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.running = True
    mc.explore_mode = True
    mc._raw_move_forward_continuous(50)
    assert mc.is_moving_forward is True

    mc.stop()
    duties_before = dict(mc.pca.duties)
    mc._raw_move_forward_continuous(50)
    assert mc.is_moving_forward is False
    assert mc.pca.duties == duties_before

    # Cancellation event set while explore_mode still true must also block resume.
    mc.running = True
    mc.explore_mode = True
    cancel = threading.Event()
    cancel.set()
    mc._active_avoidance_cancel = cancel
    mc._raw_move_forward_continuous(50)
    assert mc.is_moving_forward is False
    assert mc.pca.duties == duties_before


def test_phase_a1_pwm_freq_and_config_overrides(motor_module, tmp_path, monkeypatch):
    mc_default = _make_controller(motor_module, monkeypatch)
    assert mc_default.pca.freq == 1000
    assert mc_default.pwm_freq_hz == 1000
    assert mc_default.apf_enabled is True
    assert mc_default.median_window == 3

    cfg = """
[motors]
default_speed = 65
pwm_freq_hz = 50
min_motor_threshold = 40
ramp_rate_pct_per_s = 0
emergency_brake_ms = 0

[sensors]
obstacle_distance_cm = 22
median_window = 1

[avoidance]
behavior = backup_and_turn
apf_enabled = false
caution_distance_cm = 55
apf_steer_gain = 0.5
"""
    mc = _make_controller(motor_module, monkeypatch, config_text=cfg, tmp_path=tmp_path)
    assert mc.pca.freq == 50
    assert mc.min_motor_threshold == 40
    assert mc.ramp_rate_pct_per_s == 0.0
    assert mc.emergency_brake_ms == 0
    assert mc.median_window == 1
    assert mc.apf_enabled is False
    assert mc.caution_distance_cm == 55.0
    assert mc.apf_steer_gain == 0.5

    monkeypatch.setattr(mc, "read_distance_left", lambda: 120.0)
    monkeypatch.setattr(mc, "read_distance_right", lambda: 120.0)
    status = mc.handle_command(json.dumps({"action": "get_status"}))
    assert status["pwm_freq_hz"] == 50
    assert status["apf_enabled"] is False
    assert status["caution_distance_cm"] == 55.0
    assert status["ramp_rate_pct_per_s"] == 0.0


def test_phase_a1_trapezoidal_ramping_and_emergency_short_brake(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.ramp_rate_pct_per_s = 200.0
    mc.emergency_brake_ms = 40

    # Simulate an active control loop via deterministic _ramp_step(dt) calls
    mc._target_left = 90.0
    mc._target_right = 90.0
    mc._current_left = 0.0
    mc._current_right = 0.0

    # Tick 1 from rest skips stalled deadband -> jumps to min_motor_threshold (60%)
    assert mc._ramp_step(0.1) is True
    assert mc._current_right == 60.0
    assert mc.pca.duties[mc.PWMB] == 60
    assert mc.pca.levels[mc.BIN1] == 0 and mc.pca.levels[mc.BIN2] == 1

    # Tick 2 ramps smoothly +20% (200%/s * 0.1s) -> 80%
    assert mc._ramp_step(0.1) is True
    assert mc._current_right == 80.0
    assert mc.pca.duties[mc.PWMB] == 80

    # Reversing target ramps down through zero (snapping cleanly below stall cutoff), then reverses
    mc._target_left = -80.0
    mc._target_right = -80.0
    assert mc._ramp_step(0.1) is True
    assert mc._current_right == 60.0
    assert mc._ramp_step(0.1) is True
    assert mc._current_right == 0.0
    assert mc.pca.duties[mc.PWMB] == 0
    assert mc._ramp_step(0.1) is True
    assert mc._current_right == -60.0
    assert mc.pca.levels[mc.BIN1] == 1 and mc.pca.levels[mc.BIN2] == 0

    # Emergency stop bypasses ramp with brief TB6612FNG short-brake then coast release
    mc.stop()
    assert mc._target_left == 0.0 and mc._current_left == 0.0
    assert mc.pca.duties[mc.PWMA] == 0 and mc.pca.duties[mc.PWMB] == 0
    assert mc.pca.levels[mc.AIN1] == 1 and mc.pca.levels[mc.AIN2] == 1
    assert mc.pca.levels[mc.BIN1] == 1 and mc.pca.levels[mc.BIN2] == 1

    deadline = time.monotonic() + 0.5
    while time.monotonic() < deadline and (
        mc.pca.levels[mc.AIN1] != 0 or mc.pca.levels[mc.BIN1] != 0
    ):
        time.sleep(0.01)
    assert mc.pca.levels[mc.AIN1] == 0 and mc.pca.levels[mc.AIN2] == 0
    assert mc.pca.levels[mc.BIN1] == 0 and mc.pca.levels[mc.BIN2] == 0


def test_phase_a1_drive_twist_polarity_mixing_ttl_and_obstacles(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    mc.last_distance_left = 150.0
    mc.last_distance_right = 150.0

    # ROS CCW turn left (angular > 0): matches hardware turn_left (Ch0 fwd, Ch1 bwd)
    resp = mc.handle_command(json.dumps({
        "action": "drive_twist",
        "linear": 0.0,
        "angular": 1.0,
        "ttl": 0.25,
    }))
    assert resp["status"] == "ok"
    assert mc.is_moving_forward is False
    assert mc.pca.levels[mc.AIN1] == 0 and mc.pca.levels[mc.AIN2] == 1  # Ch0 fwd
    assert mc.pca.levels[mc.BIN1] == 1 and mc.pca.levels[mc.BIN2] == 0  # Ch1 bwd
    assert mc.pca.duties[mc.PWMA] == 100
    assert mc.pca.duties[mc.PWMB] == 100

    # Forward-left arc (linear=0.7, angular=0.3): Ch0 > Ch1, both forward
    resp = mc.handle_command(json.dumps({
        "action": "drive_twist",
        "linear": 0.7,
        "angular": 0.3,
        "ttl": 0.25,
    }))
    assert resp["status"] == "ok"
    assert mc.is_moving_forward is True
    assert mc._target_left > mc._target_right > 0

    # Wait for TTL auto-stop
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline and mc.pca.duties[mc.PWMB] > 0:
        time.sleep(0.02)
    assert mc.pca.duties[mc.PWMA] == 0 and mc.pca.duties[mc.PWMB] == 0
    assert mc.is_moving_forward is False

    # Forward blocked on obstacle, but in-place spin/reverse still permitted
    mc.obstacle_detected = True
    blocked = mc.handle_command(json.dumps({
        "action": "drive_twist",
        "linear": 0.8,
        "angular": 0.0,
        "ttl": 0.2,
    }))
    assert blocked["status"] == "blocked"
    rev = mc.handle_command(json.dumps({
        "action": "drive_twist",
        "linear": -0.6,
        "angular": 0.0,
        "ttl": 0.2,
    }))
    assert rev["status"] == "ok"
    mc.stop()

    # Caution-zone forward speed scaling reduces linear speed vs clear path
    mc.obstacle_detected = False
    mc.last_distance_left = 150.0
    mc.last_distance_right = 150.0
    mc.start_drive_twist(1.0, 0.0, ttl=0.5)
    clear_target = mc._target_right
    mc.last_distance_left = 30.0
    mc.last_distance_right = 30.0
    mc.start_drive_twist(1.0, 0.0, ttl=0.5)
    caution_target = mc._target_right
    assert caution_target < clear_target
    mc.stop()

    # Validation rejects out-of-range / NaN
    for bad in (
        {"action": "drive_twist", "linear": 1.5, "angular": 0.0},
        {"action": "drive_twist", "linear": 0.0, "angular": float("nan")},
        {"action": "drive_twist", "linear": 0.2, "angular": 0.0, "ttl": 5.0},
    ):
        assert mc.handle_command(json.dumps(bad, allow_nan=True))["status"] == "error"


def test_phase_a1_median_filter_apf_steering_and_corner_escalation(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module.time, "sleep", lambda _: None)

    # 3-sample median rejects single-ping spike, accepts 2nd consecutive close hit
    assert mc._push_filtered_distance(mc._left_window, 120.0) == 120.0
    assert mc._push_filtered_distance(mc._left_window, 120.0) == 120.0
    assert mc._push_filtered_distance(mc._left_window, 8.0) == 120.0
    assert mc._push_filtered_distance(mc._left_window, 8.0) == 8.0

    # Explore APF in clear space uses calm EXPLORE_SPEED (not inflated 85% duty)
    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True
    mc._apply_explore_apf(120.0, 120.0)
    assert mc._target_left == 60.0 and mc._target_right == 60.0

    # Explore APF steers away from closer side (left closer -> angular < 0 -> Ch0 < Ch1)
    mc._apply_explore_apf(30.0, 120.0)
    assert mc._target_right > mc._target_left

    # Right closer -> angular > 0 -> Ch0 > Ch1
    mc._apply_explore_apf(120.0, 30.0)
    assert mc._target_left > mc._target_right

    # Ramp turn compensation adds time when ramping > floor, zero when ramp disabled
    mc.ramp_rate_pct_per_s = 220.0
    mc.min_motor_threshold = 60
    comp = mc._ramp_compensated_duration(100, 0.65)
    assert 0.66 < comp < 0.75
    mc.ramp_rate_pct_per_s = 0.0
    assert mc._ramp_compensated_duration(100, 0.65) == 0.65

    # Corner-escape turn escalation when blocked twice within 4 s
    turn_durations = []
    monkeypatch.setattr(mc, "_raw_move_backward", lambda s, d: None)
    monkeypatch.setattr(mc, "_raw_turn_right", lambda s, d: turn_durations.append(d))
    monkeypatch.setattr(mc, "_raw_move_forward_continuous", lambda speed=50: None)
    mc.obstacle_behavior = motor_module.OBSTACLE_BEHAVIOR_AVOID
    mc.obstacle_left = True
    mc.obstacle_right = False
    mc.explore_mode = False
    mc._last_avoidance_ts = 0.0
    mc.perform_obstacle_avoidance()
    mc.perform_obstacle_avoidance()
    assert len(turn_durations) == 2
    assert turn_durations[1] > turn_durations[0] * 1.4


def test_phase_a1_single_stray_echo_on_empty_window_does_not_trigger_avoidance(motor_module, monkeypatch):
    mc = _make_controller(motor_module, monkeypatch)
    monkeypatch.setattr(motor_module, "INTER_SENSOR_DELAY", 0.002)
    monkeypatch.setattr(motor_module, "SENSOR_READ_INTERVAL", 0.002)

    avoid_calls = []
    monkeypatch.setattr(mc, "perform_obstacle_avoidance", lambda verify_clear=False: avoid_calls.append(True))

    # One stray close echo right after startup (window empty -> len 1), followed by clear pings
    left_seq = iter([8.0, 120.0, 120.0, 120.0])
    def read_left():
        try:
            return next(left_seq)
        except StopIteration:
            mc.running = False
            return 120.0

    monkeypatch.setattr(mc, "read_distance_left", read_left)
    monkeypatch.setattr(mc, "read_distance_right", lambda: 120.0)

    mc.running = True
    mc.is_moving_forward = True
    mc.obstacle_monitoring_loop()
    assert avoid_calls == []


def test_phase_a1_motor_config_migration_preserves_overrides(tmp_path):
    import subprocess

    script = (Path(__file__).resolve().parents[2] / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    match = re.search(
        r"python3 - /etc/motor-control/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.DOTALL,
    )
    assert match, "motor config migration snippet not found in step 08"
    snippet = match.group(1)

    ini = tmp_path / "config.ini"
    ini.write_text("[motors]\ndefault_speed = 65\npwm_freq_hz = 50\n\n[sensors]\nobstacle_distance_cm = 25\n\n[avoidance]\nbehavior = backup\napf_enabled = false\n", encoding="utf-8")
    proc = subprocess.run(["python3", "-c", snippet, str(ini)], capture_output=True, text=True, check=True)
    assert "Migrated motor config keys" in proc.stdout

    cfg = configparser.ConfigParser()
    cfg.read(ini)
    # Preserved explicit user values / rollbacks
    assert cfg.getint("motors", "default_speed") == 65
    assert cfg.getint("motors", "pwm_freq_hz") == 50
    assert cfg.getfloat("sensors", "obstacle_distance_cm") == 25.0
    assert cfg.get("avoidance", "behavior") == "backup"
    assert cfg.getboolean("avoidance", "apf_enabled") is False
    # Added missing Phase A1 keys
    assert cfg.getint("motors", "min_motor_threshold") == 60
    assert cfg.getint("motors", "ramp_rate_pct_per_s") == 220
    assert cfg.getint("motors", "control_hz") == 30
    assert cfg.getint("motors", "emergency_brake_ms") == 150
    assert cfg.getfloat("motors", "turn_duration_90deg") == 0.70
    assert cfg.getint("sensors", "median_window") == 3
    assert cfg.getfloat("avoidance", "caution_distance_cm") == 60.0
    assert cfg.getfloat("avoidance", "apf_steer_gain") == 0.75


def test_floor_polish_avoidance_timings_and_visual_steer_blend(motor_module, monkeypatch):
    """Regression guard for floor-verified avoidance timings and 0.80 visual steer blend."""
    assert motor_module.BACKUP_DURATION == 0.65
    assert motor_module.AVOID_PRE_BACKUP_WAIT_S == 0.10
    assert motor_module.AVOID_POST_TURN_WAIT_S == 0.30

    mc = _make_controller(motor_module, monkeypatch)
    mc.running = True
    mc.explore_mode = True
    mc.is_moving_forward = True
    mc.avoidance_in_progress = False

    mixed_calls = []
    orig_mix = mc._mix_twist

    def spy_mix(linear, angular):
        mixed_calls.append((linear, angular))
        return orig_mix(linear, angular)

    monkeypatch.setattr(mc, "_mix_twist", spy_mix)
    monkeypatch.setattr(mc, "_get_active_visual_hint", lambda: (0.5, 1.0, False))

    mc._apply_explore_apf(120.0, 120.0)
    assert len(mixed_calls) == 1
    linear, angular = mixed_calls[0]
    assert abs(linear - 0.35) < 1e-6
    # 0.5 * 0.80 = 0.40 (within [-0.55, 0.55] cap, no sonar steer in clear space)
    assert abs(angular - 0.40) < 1e-6
