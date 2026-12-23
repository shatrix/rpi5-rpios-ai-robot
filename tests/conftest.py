"""Shared pytest fixtures, hardware stubs, and isolated IPC paths."""

import importlib.util
import os
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_DIR = REPO_ROOT / "python"

if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))


def _install_hardware_stubs():
    """Stub Pi-only hardware/ML modules when absent on x86_64 CI runners."""
    if "smbus" not in sys.modules:
        smbus_mod = types.ModuleType("smbus")

        class _FakeSMBus:
            def __init__(self, bus=1):
                self.bus = bus
                self.writes = []

            def write_byte_data(self, addr, reg, val):
                self.writes.append((addr, reg, val))

            def read_byte_data(self, addr, reg):
                return 0

        smbus_mod.SMBus = _FakeSMBus
        sys.modules["smbus"] = smbus_mod

    if "gpiod" not in sys.modules:
        gpiod_mod = types.ModuleType("gpiod")
        line_mod = types.ModuleType("gpiod.line")

        class _EnumVal:
            def __init__(self, name):
                self.name = name

        class Direction:
            INPUT = _EnumVal("INPUT")
            OUTPUT = _EnumVal("OUTPUT")

        class Bias:
            PULL_UP = _EnumVal("PULL_UP")
            PULL_DOWN = _EnumVal("PULL_DOWN")

        class Edge:
            BOTH = _EnumVal("BOTH")
            RISING = _EnumVal("RISING")
            FALLING = _EnumVal("FALLING")

        class Value:
            ACTIVE = _EnumVal("ACTIVE")
            INACTIVE = _EnumVal("INACTIVE")

        class EdgeEvent:
            class Type:
                RISING_EDGE = 1
                FALLING_EDGE = 2

        class LineSettings:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        line_mod.Direction = Direction
        line_mod.Bias = Bias
        line_mod.Edge = Edge
        line_mod.Value = Value

        gpiod_mod.line = line_mod
        gpiod_mod.EdgeEvent = EdgeEvent
        gpiod_mod.LineSettings = LineSettings
        gpiod_mod.request_lines = MagicMock()

        sys.modules["gpiod"] = gpiod_mod
        sys.modules["gpiod.line"] = line_mod

    if "vosk" not in sys.modules:
        vosk_mod = types.ModuleType("vosk")
        vosk_mod.Model = MagicMock()
        vosk_mod.KaldiRecognizer = MagicMock()
        vosk_mod.SetLogLevel = MagicMock()
        sys.modules["vosk"] = vosk_mod

    if "pyaudio" not in sys.modules:
        pyaudio_mod = types.ModuleType("pyaudio")
        pyaudio_mod.paInt16 = 8
        pyaudio_mod.PyAudio = MagicMock()
        sys.modules["pyaudio"] = pyaudio_mod

    if "numpy" not in sys.modules:
        np_mod = types.ModuleType("numpy")
        np_mod.int16 = "int16"
        np_mod.float32 = "float32"
        np_mod.frombuffer = MagicMock(return_value=[])
        sys.modules["numpy"] = np_mod

    if "scipy" not in sys.modules:
        scipy_mod = types.ModuleType("scipy")
        signal_mod = types.ModuleType("scipy.signal")
        signal_mod.decimate = MagicMock(side_effect=lambda arr, factor: arr[::factor])
        scipy_mod.signal = signal_mod
        sys.modules["scipy"] = scipy_mod
        sys.modules["scipy.signal"] = signal_mod


_install_hardware_stubs()


def load_script_module(module_name: str, file_path: Path):
    """Load a hyphenated Python script as an importable module."""
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def isolated_runtime(tmp_path, monkeypatch):
    """Redirect robot_ipc and module-level runtime paths into tmp_path."""
    import robot_ipc

    rt = tmp_path / "run-ai-robot"
    robot_ipc.ensure_runtime_dirs(str(rt))
    monkeypatch.setenv("SHATROX_RUNTIME_DIR", str(rt))
    monkeypatch.setattr(robot_ipc, "RUNTIME_DIR", str(rt))
    monkeypatch.setattr(robot_ipc, "CHATBOT_SOCKET", str(rt / "ai-chatbot.sock"))
    monkeypatch.setattr(robot_ipc, "MOTOR_SOCKET", str(rt / "shatrox-motor-control.sock"))
    monkeypatch.setattr(robot_ipc, "STATE_FILE", str(rt / "state.json"))
    monkeypatch.setattr(robot_ipc, "MOTION_FILE", str(rt / "motion.json"))
    monkeypatch.setattr(robot_ipc, "QA_DISPLAY_FILE", str(rt / "qa-display.txt"))
    monkeypatch.setattr(robot_ipc, "DISPLAY_LOG", str(rt / "display.log"))
    monkeypatch.setattr(robot_ipc, "PHOTO_TRIGGER_FILE", str(rt / "photo-trigger"))
    monkeypatch.setattr(robot_ipc, "LATEST_PHOTO_LINK", str(rt / "latest-photo.jpg"))
    monkeypatch.setattr(robot_ipc, "TOUCH_TRIGGER_FILE", str(rt / "touch-trigger"))
    monkeypatch.setattr(robot_ipc, "VOLUME_STATUS_FILE", str(rt / "volume-status"))
    monkeypatch.setattr(robot_ipc, "RECORDINGS_DIR", str(rt / "recordings"))
    monkeypatch.setattr(robot_ipc, "CAMERA_DIR", str(rt / "camera"))
    return rt


@pytest.fixture
def chatbot_module(isolated_runtime, tmp_path, monkeypatch):
    """Load ai-chatbot.py with all filesystem/socket globals isolated to tmp_path."""
    mod = load_script_module("ai_chatbot_mod", PYTHON_DIR / "ai-chatbot.py")
    monkeypatch.setattr(mod, "CONFIG_FILE", str(tmp_path / "missing-config.ini"))
    monkeypatch.setattr(mod, "SOCKET_PATH", str(isolated_runtime / "ai-chatbot.sock"))
    monkeypatch.setattr(mod, "LOG_FILE", str(tmp_path / "robot-ai.log"))
    monkeypatch.setattr(mod, "RECORDINGS_DIR", str(isolated_runtime / "recordings"))
    monkeypatch.setattr(mod, "CAMERA_DIR", str(isolated_runtime / "camera"))
    monkeypatch.setattr(mod, "VOSK_MODEL_PATH", str(tmp_path / "vosk"))
    monkeypatch.setattr(mod, "QA_DISPLAY_FILE", str(isolated_runtime / "qa-display.txt"))
    monkeypatch.setattr(mod, "DISPLAY_STATE_FILE", str(isolated_runtime / "state.json"))
    monkeypatch.setattr(mod, "DISPLAY_LOG", str(isolated_runtime / "display.log"))
    monkeypatch.setattr(mod, "LATEST_PHOTO_LINK", str(isolated_runtime / "latest-photo.jpg"))
    monkeypatch.setattr(mod, "PHOTO_TRIGGER_FILE", str(isolated_runtime / "photo-trigger"))
    monkeypatch.setattr(mod, "MOTION_STATE_FILE", str(isolated_runtime / "motion.json"))
    return mod


@pytest.fixture
def buttons_module(isolated_runtime, monkeypatch):
    """Load shatrox-buttons.py with isolated IPC paths and reset globals."""
    mod = load_script_module("shatrox_buttons_mod", PYTHON_DIR / "shatrox-buttons.py")
    monkeypatch.setattr(mod, "DISPLAY_LOG", str(isolated_runtime / "display.log"))
    monkeypatch.setattr(mod, "DISPLAY_STATE_FILE", str(isolated_runtime / "state.json"))
    monkeypatch.setattr(mod, "AI_CHATBOT_SOCKET", str(isolated_runtime / "ai-chatbot.sock"))
    mod.k1_is_recording = False
    mod.k1_recording_start_time = None
    mod.last_press_time.clear()
    return mod


@pytest.fixture
def motor_module(isolated_runtime, tmp_path, monkeypatch):
    """Load motor_controller.py with isolated socket, motion file, config, and log."""
    mod = load_script_module("motor_controller_mod", PYTHON_DIR / "motor_controller.py")
    monkeypatch.setattr(mod, "MOTOR_SOCKET", str(isolated_runtime / "shatrox-motor-control.sock"))
    monkeypatch.setattr(mod, "MOTION_STATE_FILE", str(isolated_runtime / "motion.json"))
    monkeypatch.setattr(mod, "MOTOR_CONFIG_FILE", str(tmp_path / "missing-motor.ini"))
    monkeypatch.setattr(mod, "LOG_FILE", str(tmp_path / "shatrox-motor.log"))
    return mod
