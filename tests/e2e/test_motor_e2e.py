"""Mocked E2E tests: real MotorController Unix socket + system_tools + obstacle avoidance."""

import socket
import threading
import time

import robot_ipc
import system_tools


class FakePCA:
    def __init__(self, addr, debug=False):
        self.duties = {}
        self.levels = {}

    def setPWMFreq(self, freq):
        pass

    def setDutycycle(self, channel, duty):
        self.duties[channel] = duty

    def setLevel(self, channel, level):
        self.levels[channel] = level


def test_motor_socket_e2e_explore_obstacle_avoidance_and_motion_json(
    motor_module, isolated_runtime, monkeypatch
):
    monkeypatch.setattr(motor_module, "WavesharePCA9685", FakePCA)
    monkeypatch.setattr(motor_module, "MOTOR_LIBS_AVAILABLE", True)
    monkeypatch.setattr(motor_module, "GPIOD_AVAILABLE", True)
    monkeypatch.setattr(system_tools, "MOTOR_SOCKET", str(isolated_runtime / "shatrox-motor-control.sock"))

    # Speed up obstacle avoidance sleeps so E2E completes in milliseconds
    real_sleep = time.sleep
    monkeypatch.setattr(motor_module, "INTER_SENSOR_DELAY", 0.005)
    monkeypatch.setattr(motor_module, "SENSOR_READ_INTERVAL", 0.005)
    monkeypatch.setattr(motor_module, "BACKUP_DURATION", 0.01)
    monkeypatch.setattr(motor_module, "AVOID_TURN_DURATION", 0.01)

    mc = motor_module.MotorController()

    # Record every published motion transition for sequence assertion
    motion_history = []
    orig_write = mc._write_motion_state

    def record_motion(action=None, obstacle=None, force=False):
        before = (mc._motion_action, mc._motion_obstacle)
        orig_write(action=action, obstacle=obstacle, force=force)
        after = (mc._motion_action, mc._motion_obstacle)
        if force or after != before:
            motion_history.append(after)

    monkeypatch.setattr(mc, "_write_motion_state", record_motion)

    # Controllable dual ultrasonic readings
    sensor_state = {"left": 120.0, "right": 120.0}
    monkeypatch.setattr(mc, "read_distance_left", lambda: sensor_state["left"])
    monkeypatch.setattr(mc, "read_distance_right", lambda: sensor_state["right"])

    mc.running = True
    sensor_thread = threading.Thread(target=mc.obstacle_monitoring_loop, daemon=True)
    socket_thread = threading.Thread(target=mc.socket_server_loop, daemon=True)
    sensor_thread.start()
    socket_thread.start()

    # Wait for socket to bind AND accept connections before exercising it
    sock_path = isolated_runtime / "shatrox-motor-control.sock"
    deadline = time.time() + 2.0
    while time.time() < deadline:
        if sock_path.exists():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                    probe.settimeout(0.2)
                    probe.connect(str(sock_path))
                break
            except OSError:
                pass
        real_sleep(0.01)
    assert sock_path.exists(), "motor socket did not appear"

    try:
        # 1. Start explore mode via real system_tools socket client
        res_explore = system_tools.motor_explore()
        assert res_explore.startswith("Exploring."), f"Unexpected explore response: {res_explore}"

        # Wait for exploring state
        real_sleep(0.03)
        assert mc.explore_mode is True

        # 2. Inject left obstacle (<20cm) and let 2-hit confirmation + avoidance run
        sensor_state["left"] = 10.0
        avoid_deadline = time.time() + 2.0
        while time.time() < avoid_deadline and not any(a == "turning_right" for a, _ in motion_history):
            real_sleep(0.01)

        # Clear obstacle so explore resume settles cleanly
        sensor_state["left"] = 120.0
        real_sleep(0.6)

        # 3. Stop via system_tools over socket
        system_tools.motor_stop()
        real_sleep(0.03)

        actions_seen = [a for a, _ in motion_history]
        obstacles_seen = [o for _, o in motion_history]

        assert "exploring" in actions_seen
        assert "left" in obstacles_seen
        assert "moving_backward" in actions_seen
        assert "turning_right" in actions_seen
        assert "stopped" in actions_seen
        assert actions_seen[-1] == "stopped"

        # Verify on-disk motion.json reflects final stopped/none state
        final_motion = robot_ipc.read_motion_state(str(isolated_runtime / "motion.json"))
        assert final_motion["action"] == "stopped"
        assert final_motion["obstacle"] == "none"

        # 4. Query distance over socket
        dist_msg = system_tools.get_distance()
        assert "120" in dist_msg or "clear" in dist_msg.lower() or "cm" in dist_msg.lower()
    finally:
        mc.running = False
        sensor_thread.join(timeout=1.5)
        socket_thread.join(timeout=1.5)
