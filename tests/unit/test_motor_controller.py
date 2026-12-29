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

    mc.move_forward(speed=70, duration=0)
    assert robot_ipc.read_motion_state(motion_file)["action"] == "moving_forward"

    mc.stop()
    assert robot_ipc.read_motion_state(motion_file)["action"] == "stopped"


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
