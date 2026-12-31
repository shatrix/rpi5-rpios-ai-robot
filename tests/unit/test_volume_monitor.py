"""Unit tests for qml/shatrox-volume-monitor ALSA parsing and USB HID key bridge."""

import importlib.machinery
import importlib.util
import struct
from pathlib import Path
from unittest.mock import MagicMock


REPO_ROOT = Path(__file__).resolve().parents[2]
MONITOR_PATH = REPO_ROOT / "qml" / "shatrox-volume-monitor"


def _load_volume_monitor():
    loader = importlib.machinery.SourceFileLoader("shatrox_volume_monitor", str(MONITOR_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_parse_amixer_volume_mono_stereo_and_muted():
    vm = _load_volume_monitor()
    calisto = (
        "Simple mixer control 'PCM',0\n"
        "  Mono: Playback 13 [65%] [-14.00dB] [on]\n"
    )
    assert vm.parse_amixer_volume(calisto) == 65

    legacy = (
        "  Front Left: Playback 24 [65%] [-13.00dB] [on]\n"
        "  Front Right: Playback 24 [65%] [-13.00dB] [on]\n"
    )
    assert vm.parse_amixer_volume(legacy) == 65

    muted = "  Mono: Playback 13 [65%] [-14.00dB] [off]\n"
    assert vm.parse_amixer_volume(muted) == 0
    assert vm.parse_amixer_volume("") is None


def test_find_consumer_control_event_devices_matches_calisto():
    vm = _load_volume_monitor()
    sample = (
        'N: Name="Plantronics Plantronics Calisto 3200"\n'
        'H: Handlers=event6 \n\n'
        'N: Name="Plantronics Plantronics Calisto 3200 Consumer Control"\n'
        'H: Handlers=kbd event8 \n\n'
        'N: Name="Generic Keyboard Consumer Control"\n'
        'H: Handlers=kbd event2 \n'
    )
    assert vm.find_consumer_control_event_devices(sample) == ["/dev/input/event8"]


def test_parse_input_event_and_apply_hid_volume_keys(monkeypatch):
    vm = _load_volume_monitor()
    raw_up = struct.pack(vm.INPUT_EVENT_FMT, 100, 200, vm.EV_KEY, vm.KEY_VOLUMEUP, 1)
    assert vm.parse_input_event(raw_up) == (vm.EV_KEY, vm.KEY_VOLUMEUP, 1)
    assert vm.parse_input_event(b"short") is None

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        m = MagicMock()
        m.returncode = 0
        m.stdout = "Mono: Playback 14 [70%] [-12.00dB] [on]\n"
        return m

    monkeypatch.setattr(vm.subprocess, "run", fake_run)
    assert vm.apply_hid_volume_key(vm.KEY_VOLUMEUP, "2", "PCM") == 70
    assert calls[-1] == ["amixer", "-c", "2", "set", "PCM", "5%+", "unmute"]

    assert vm.apply_hid_volume_key(vm.KEY_VOLUMEDOWN, "2", "PCM") == 70
    assert calls[-1] == ["amixer", "-c", "2", "set", "PCM", "5%-"]

    assert vm.apply_hid_volume_key(vm.KEY_MUTE, "2", "PCM") == 70
    assert calls[-1] == ["amixer", "-c", "2", "set", "PCM", "toggle"]


def test_drain_hid_fd_closes_on_eof_and_ignores_mute_repeat():
    vm = _load_volume_monitor()
    assert vm.should_handle_key_event(vm.EV_KEY, vm.KEY_VOLUMEUP, 1) is True
    assert vm.should_handle_key_event(vm.EV_KEY, vm.KEY_VOLUMEUP, 2) is True
    assert vm.should_handle_key_event(vm.EV_KEY, vm.KEY_VOLUMEDOWN, 2) is True
    assert vm.should_handle_key_event(vm.EV_KEY, vm.KEY_MUTE, 1) is True
    assert vm.should_handle_key_event(vm.EV_KEY, vm.KEY_MUTE, 2) is False
    assert vm.should_handle_key_event(vm.EV_KEY, vm.KEY_MUTE, 0) is False

    # Unplug returns b"" (EOF): drain_hid_fd must return False so caller closes fd
    ev_up = struct.pack(vm.INPUT_EVENT_FMT, 1, 2, vm.EV_KEY, vm.KEY_VOLUMEUP, 1)
    ev_mute_rep = struct.pack(vm.INPUT_EVENT_FMT, 1, 3, vm.EV_KEY, vm.KEY_MUTE, 2)
    chunks = iter([ev_up, ev_mute_rep, b""])
    seen_codes = []
    alive = vm.drain_hid_fd(99, seen_codes.append, read_fn=lambda _fd, _n: next(chunks))
    assert alive is False
    assert seen_codes == [vm.KEY_VOLUMEUP]

    # BlockingIOError means no more buffered events, fd remains healthy/open
    def _would_block(_fd, _n):
        raise BlockingIOError()

    assert vm.drain_hid_fd(99, seen_codes.append, read_fn=_would_block) is True
