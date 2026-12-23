"""Unit tests for python/motor_controller.py (calibration, polarity, avoidance, INI)."""

import configparser
import re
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
