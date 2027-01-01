"""Unit and Unix-socket integration tests for python/camera_hub.py (Phase A2)."""

import configparser
import os
import socket
import ssl
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

import camera_hub
import robot_api
import robot_ipc
import system_diagnostics
import system_tools


class FakeCameraBackend:
    """Deterministic in-memory dual-stream backend (no Pi hardware or numpy required)."""

    pixel_order = "RGB"

    def __init__(self, main_size=(640, 480), lores_size=(320, 240), frame_interval=0.01):
        self.main_size = main_size
        self.lores_size = lores_size
        self.frame_interval = frame_interval
        self.started = False
        self.start_count = 0
        self.stop_count = 0
        self.frames_emitted = 0

    def start(self):
        self.started = True
        self.start_count += 1

    def capture_pair(self):
        if not self.started:
            raise RuntimeError("not started")
        time.sleep(self.frame_interval)
        self.frames_emitted += 1
        main = Image.new("RGB", self.main_size, color=(240, 120, 10))
        lores = Image.new("RGB", self.lores_size, color=(240, 120, 10))
        return main, lores

    def stop(self):
        if self.started:
            self.started = False
            self.stop_count += 1


def _wait_for_socket(sock_path, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if camera_hub.hub_available(timeout=0.3, socket_path=sock_path):
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def running_hub(isolated_runtime):
    sock_path = str(isolated_runtime / "camera-hub.sock")
    backend = FakeCameraBackend(frame_interval=0.008)
    hub = camera_hub.CameraHub(
        socket_path=sock_path,
        backend=backend,
        fps=30.0,
        idle_timeout_s=1.0,
        cold_warmup_frames=2,
    )
    hub.start()
    assert _wait_for_socket(sock_path), "camera hub socket did not start"
    try:
        yield hub, backend, sock_path
    finally:
        hub.shutdown()


def test_hub_cold_and_warm_snapshots_and_lores_rgb(running_hub, tmp_path):
    hub, backend, sock_path = running_hub

    # Initially sleeping (0% idle overhead)
    st0 = camera_hub.hub_status(socket_path=sock_path)
    assert st0["ok"] is True
    assert st0["camera_active"] is False
    assert st0["rotation_180"] is False
    assert backend.start_count == 0

    # Cold snapshot wakes camera, waits for warmup, returns valid JPEG
    out_file = tmp_path / "snap.jpg"
    ok, meta = camera_hub.hub_capture_to_file(
        str(out_file),
        width=336,
        height=252,
        quality=80,
        timeout=4.0,
        socket_path=sock_path,
    )
    assert ok is True, meta
    assert meta["width"] == 336 and meta["height"] == 252
    assert meta["warm"] is False
    data = out_file.read_bytes()
    assert data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")
    assert backend.start_count == 1

    # Second snapshot while warm is fast and reports warm=True
    t0 = time.monotonic()
    jpg2, meta2 = camera_hub.hub_capture_bytes(
        width=224,
        height=168,
        quality=75,
        timeout=4.0,
        socket_path=sock_path,
    )
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert jpg2 is not None and jpg2.startswith(b"\xff\xd8") and jpg2.endswith(b"\xff\xd9")
    assert meta2["warm"] is True
    assert elapsed_ms < 500.0

    # Lores RGB24 frame converts BGR -> RGB cleanly (R=240, G=120, B=10)
    rgb_bytes, lmeta = camera_hub.hub_capture_lores_rgb(timeout=3.0, socket_path=sock_path)
    assert rgb_bytes is not None
    assert lmeta["width"] == 320 and lmeta["height"] == 240 and lmeta["format"] == "rgb24"
    assert len(rgb_bytes) == 320 * 240 * 3
    assert (rgb_bytes[0], rgb_bytes[1], rgb_bytes[2]) == (240, 120, 10)


def test_hub_concurrent_stream_and_snapshot_zero_restarts(running_hub, tmp_path):
    hub, backend, sock_path = running_hub

    session = camera_hub.HubStreamSession(profile="low", socket_path=sock_path, timeout=3.0)
    session.open()
    try:
        frame_gen = session.frames()
        f1 = next(frame_gen)
        assert f1.startswith(b"\xff\xd8") and f1.endswith(b"\xff\xd9")
        # Consume a second frame so the camera is past cold_warmup_frames=2
        f_warm = next(frame_gen)
        assert f_warm.startswith(b"\xff\xd8") and f_warm.endswith(b"\xff\xd9")

        st = camera_hub.hub_status(socket_path=sock_path)
        assert st["clients"] == 1
        assert st["camera_active"] is True

        # Capture a full still snapshot while MJPEG stream is actively open
        out_file = tmp_path / "concurrent.jpg"
        ok, meta = camera_hub.hub_capture_to_file(
            str(out_file),
            width=336,
            height=252,
            quality=85,
            socket_path=sock_path,
        )
        assert ok is True, meta
        assert meta["warm"] is True

        # Stream keeps yielding frames without restarting the camera backend
        f2 = next(frame_gen)
        assert f2.startswith(b"\xff\xd8") and f2.endswith(b"\xff\xd9")
        assert backend.start_count == 1
        assert backend.stop_count == 0
    finally:
        session.close()


def test_hub_idle_auto_sleep_and_rewake(running_hub):
    hub, backend, sock_path = running_hub

    jpg, _ = camera_hub.hub_capture_bytes(width=320, height=240, socket_path=sock_path)
    assert jpg is not None
    assert backend.start_count == 1

    # Wait past idle_timeout_s (1.0s) for automatic sleep
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        st = camera_hub.hub_status(socket_path=sock_path)
        if st and not st["camera_active"]:
            break
        time.sleep(0.05)
    assert camera_hub.hub_status(socket_path=sock_path)["camera_active"] is False
    assert backend.stop_count == 1

    # Next request wakes camera cleanly
    jpg2, meta2 = camera_hub.hub_capture_bytes(width=320, height=240, socket_path=sock_path)
    assert jpg2 is not None and meta2["warm"] is False
    assert backend.start_count == 2


def test_hub_config_fallback_and_robot_api_selection(isolated_runtime, running_hub, tmp_path):
    hub, _, sock_path = running_hub
    assert sock_path == str(isolated_runtime / "camera-hub.sock")

    # Config parsing & rollback flag
    cfg_on = tmp_path / "on.ini"
    cfg_on.write_text("[camera]\nhub_enabled = true\nhub_idle_timeout = 20\nhub_fps = 12\n", encoding="utf-8")
    assert camera_hub.is_hub_enabled(str(cfg_on)) is True
    loaded = camera_hub.load_camera_hub_config(str(cfg_on))
    assert loaded == {
        "hub_enabled": True,
        "hub_idle_timeout": 20.0,
        "hub_fps": 12.0,
        "rotation_180": False,
    }
    assert camera_hub.Picamera2Backend().rotation_180 is False

    cfg_legacy = tmp_path / "legacy.ini"
    cfg_legacy.write_text(
        "[camera]\nhub_enabled = true\nrotation_180 = true\n", encoding="utf-8"
    )
    legacy_loaded = camera_hub.load_camera_hub_config(str(cfg_legacy))
    assert legacy_loaded["rotation_180"] is True

    cfg_off = tmp_path / "off.ini"
    cfg_off.write_text("[camera]\nhub_enabled = false\n", encoding="utf-8")
    assert camera_hub.is_hub_enabled(str(cfg_off)) is False

    # Missing socket fails cleanly
    missing_bytes, meta = camera_hub.hub_capture_bytes(
        socket_path=str(tmp_path / "missing.sock"),
    )
    assert missing_bytes is None and meta["error"] == "hub_unavailable"

    # robot_api picks HubStreamSession when camera_hub_enabled=True and hub is up
    ctx_on = robot_api.ApiContext(
        config_file=str(cfg_on),
        runtime_dir=str(isolated_runtime),
        config={
            "enabled": True,
            "token_file": str(tmp_path / "api.token"),
            "tls_cert_file": str(tmp_path / "cert.pem"),
            "tls_key_file": str(tmp_path / "key.pem"),
            "server_id_file": str(tmp_path / "server_id"),
            "token_store_file": str(tmp_path / "tokens.json"),
            "info": {"camera_enabled": True, "camera_hub_enabled": True},
        },
    )
    svc_on = robot_api.RobotApi(ctx_on)
    session_on = svc_on._default_camera_stream_factory("medium")
    assert isinstance(session_on, camera_hub.HubStreamSession)

    # Rollback: camera_hub_enabled=False falls back to legacy CameraStreamSession
    ctx_off = robot_api.ApiContext(
        config_file=str(cfg_off),
        runtime_dir=str(isolated_runtime),
        config={
            "enabled": True,
            "token_file": str(tmp_path / "api.token"),
            "tls_cert_file": str(tmp_path / "cert.pem"),
            "tls_key_file": str(tmp_path / "key.pem"),
            "server_id_file": str(tmp_path / "server_id"),
            "token_store_file": str(tmp_path / "tokens.json"),
            "info": {"camera_enabled": True, "camera_hub_enabled": False},
        },
    )
    svc_off = robot_api.RobotApi(ctx_off)
    session_off = svc_off._default_camera_stream_factory("medium")
    assert isinstance(session_off, robot_api.CameraStreamSession)
    assert robot_ipc.RUNTIME_DIR == str(isolated_runtime)


def test_picamera2_backend_transform_follows_rotation_flag(monkeypatch):
    import sys
    import types

    transforms = []

    class FakeTransform:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            transforms.append(kwargs)

    class FakePicam2:
        def create_video_configuration(self, **kwargs):
            self.kwargs = kwargs
            return {}

        def configure(self, config):
            pass

        def start(self):
            pass

        def stop(self):
            pass

        def close(self):
            pass

    fake_libcamera = types.ModuleType("libcamera")
    fake_libcamera.Transform = FakeTransform
    fake_picamera2 = types.ModuleType("picamera2")
    fake_picamera2.Picamera2 = FakePicam2
    monkeypatch.setitem(sys.modules, "libcamera", fake_libcamera)
    monkeypatch.setitem(sys.modules, "picamera2", fake_picamera2)

    backend_default = camera_hub.Picamera2Backend(rotation_180=False)
    backend_default.start()
    backend_default.stop()
    assert transforms[-1] == {}

    backend_legacy = camera_hub.Picamera2Backend(rotation_180=True)
    backend_legacy.start()
    backend_legacy.stop()
    assert transforms[-1] == {"hflip": 1, "vflip": 1}


def test_hub_stream_profile_fps_pacing(isolated_runtime):
    """At 10 fps source, low (~5), medium (~8), and high (~10) must hit target rates."""
    sock_path = str(isolated_runtime / "camera-hub-fps.sock")
    # 10 fps source (~100 ms per frame), matching Pi 5 hub_fps=10
    backend = FakeCameraBackend(frame_interval=0.10)
    hub = camera_hub.CameraHub(
        socket_path=sock_path,
        backend=backend,
        fps=10.0,
        idle_timeout_s=2.0,
        cold_warmup_frames=1,
    )
    hub.start()
    assert _wait_for_socket(sock_path)
    try:
        # Warm camera once so startup latency is excluded from FPS measurement
        jpg, _ = camera_hub.hub_capture_bytes(width=320, height=240, socket_path=sock_path)
        assert jpg is not None

        def measure_profile(profile_name, duration_s=1.0):
            sess = camera_hub.HubStreamSession(profile=profile_name, socket_path=sock_path, timeout=3.0)
            sess.open()
            count = 0
            try:
                gen = sess.frames()
                # Discard first frame so window starts cleanly on a delivered tick
                first = next(gen)
                assert first.startswith(b"\xff\xd8")
                t0 = time.monotonic()
                for frame in gen:
                    assert frame.startswith(b"\xff\xd8") and frame.endswith(b"\xff\xd9")
                    count += 1
                    if time.monotonic() - t0 >= duration_s:
                        break
                elapsed = max(0.001, time.monotonic() - t0)
                return count / elapsed
            finally:
                sess.close()

        fps_low = measure_profile("low", duration_s=0.95)
        fps_med = measure_profile("medium", duration_s=0.95)
        fps_high = measure_profile("high", duration_s=0.95)

        assert 3.8 <= fps_low <= 6.2, f"low profile fps={fps_low:.2f}"
        assert 6.8 <= fps_med <= 9.2, f"medium profile fps={fps_med:.2f} (must not drop to 5 fps)"
        assert 8.5 <= fps_high <= 11.5, f"high profile fps={fps_high:.2f}"
        assert fps_low < fps_med < fps_high
    finally:
        hub.shutdown()


def test_hub_main_exits_cleanly_when_disabled(tmp_path):
    cfg_off = tmp_path / "disabled.ini"
    cfg_off.write_text("[camera]\nhub_enabled = false\n", encoding="utf-8")
    sock_path = tmp_path / "never-created.sock"
    rc = camera_hub.main(["--config", str(cfg_off), "--socket", str(sock_path)])
    assert rc == 0
    assert not sock_path.exists()


def test_hub_capture_mid_wait_cancellation(tmp_path):
    """A stalled hub socket must abort promptly when cancel_event is set."""
    sock_path = str(tmp_path / "stalled.sock")
    stop_srv = threading.Event()
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    srv.listen(4)
    srv.settimeout(0.1)

    def stall_server():
        conns = []
        try:
            while not stop_srv.is_set():
                try:
                    c, _ = srv.accept()
                    conns.append(c)
                except socket.timeout:
                    continue
                except OSError:
                    break
        finally:
            for c in conns:
                try:
                    c.close()
                except OSError:
                    pass
            srv.close()

    t = threading.Thread(target=stall_server, daemon=True)
    t.start()
    try:
        cancel_ev = threading.Event()
        threading.Timer(0.08, cancel_ev.set).start()
        t0 = time.monotonic()
        data, meta = camera_hub.hub_capture_bytes(
            timeout=5.0,
            socket_path=sock_path,
            cancel_event=cancel_ev,
        )
        elapsed = time.monotonic() - t0
        assert data is None and meta["error"] == "cancelled"
        assert elapsed < 0.6, f"cancel took too long: {elapsed:.2f}s"

        out_path = tmp_path / "cancelled.jpg"
        cancel_ev2 = threading.Event()
        threading.Timer(0.08, cancel_ev2.set).start()
        t1 = time.monotonic()
        ok, meta2 = camera_hub.hub_capture_to_file(
            str(out_path),
            timeout=5.0,
            socket_path=sock_path,
            cancel_event=cancel_ev2,
        )
        elapsed2 = time.monotonic() - t1
        assert ok is False and meta2["error"] == "cancelled"
        assert not out_path.exists()
        assert elapsed2 < 0.6
    finally:
        stop_srv.set()
        t.join(timeout=2.0)
        if os.path.exists(sock_path):
            os.unlink(sock_path)


def test_system_tools_vision_frame_hub_cancel_and_fallback(isolated_runtime, running_hub, monkeypatch, tmp_path):
    _, _, sock_path = running_hub
    monkeypatch.setattr(system_tools, "_CAMERA_DIR", str(tmp_path))

    cfg = configparser.ConfigParser()
    cfg["camera"] = {"hub_enabled": "true"}
    chatbot = SimpleNamespace(
        config=cfg,
        get_nav_vision_resolution=lambda: ("224", "168"),
        get_nav_capture_timeout_ms=lambda: 50,
        get_nav_jpeg_quality=lambda: 75,
        get_nav_immediate_capture=lambda: True,
        log=lambda *a, **k: None,
    )

    still_calls = []
    monkeypatch.setattr(
        system_tools,
        "_run_still_capture",
        lambda args, image_path, cb, ce: (still_calls.append(image_path), Path(image_path).write_bytes(b"\xff\xd8ok\xff\xd9"), image_path)[2],
    )

    # 1. Hub path succeeds with zero rpicam-still calls
    path = system_tools._capture_vision_frame("rpicam-still", "nav_hub", chatbot)
    assert path is not None and Path(path).exists()
    assert Path(path).read_bytes().startswith(b"\xff\xd8")
    assert still_calls == []

    # 2. Mid-capture cancel must return None and NOT fall back to rpicam-still
    cancel_ev = threading.Event()
    def fake_hub_to_file(output_path, **kwargs):
        cancel_ev.set()
        Path(output_path).write_bytes(b"\xff\xd8late\xff\xd9")
        return True, {"ok": True}

    monkeypatch.setattr(camera_hub, "hub_capture_to_file", fake_hub_to_file)
    res_cancel = system_tools._capture_vision_frame("rpicam-still", "nav_cancel", chatbot, cancel_event=cancel_ev)
    assert res_cancel is None
    assert still_calls == []
    assert not list(tmp_path.glob("nav_cancel_*.jpg"))

    # 3. Hub unavailable falls back to _run_still_capture
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_to_file",
        lambda *a, **k: (False, {"ok": False, "error": "hub_unavailable"}),
    )
    path_fb = system_tools._capture_vision_frame("rpicam-still", "nav_fb", chatbot)
    assert path_fb is not None and len(still_calls) == 1


def test_chatbot_capture_camera_hub_and_fallback(chatbot_module, isolated_runtime, running_hub, monkeypatch, tmp_path):
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    monkeypatch.setattr(chatbot_module, "CAMERA_DIR", str(tmp_path))

    bot = chatbot_module.AIChatBot()
    bot.config["camera"]["enable"] = "true"
    bot.config["camera"]["hub_enabled"] = "true"
    bot.config["camera"]["vision_resolution"] = "336x252"

    seen_images = []
    monkeypatch.setattr(bot, "cancel_vision_navigation", lambda wait=True: None)
    monkeypatch.setattr(bot, "update_display", lambda *a, **k: None)
    monkeypatch.setattr(bot, "update_qa_display", lambda *a, **k: None)
    monkeypatch.setattr(bot, "speak_answer", lambda *a, **k: None)
    monkeypatch.setattr(bot, "speak_notification", lambda *a, **k: None)
    monkeypatch.setattr(bot, "_return_to_idle_state", lambda *a, **k: None)
    monkeypatch.setattr(
        bot,
        "ollama_chat",
        lambda messages, **kwargs: (
            seen_images.extend(messages[-1].get("images", [])),
            {"message": {"content": "I see a warm orange surface."}},
        )[1],
    )

    subproc_calls = []
    real_run = chatbot_module.subprocess.run

    def fake_subproc_run(cmd, *a, **k):
        subproc_calls.append(cmd)
        if cmd[:2] == ["which", "rpicam-still"]:
            return SimpleNamespace(returncode=0, stdout="/usr/bin/rpicam-still\n", stderr="")
        if cmd and cmd[0] == "rpicam-still":
            out_idx = cmd.index("-o") + 1
            Path(cmd[out_idx]).write_bytes(b"\xff\xd8" + b"f" * 3000 + b"\xff\xd9")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(chatbot_module.subprocess, "run", fake_subproc_run)

    # 1. Hub enabled & running -> captures via hub with zero rpicam-still calls
    bot.capture_camera()
    assert len(seen_images) == 1 and Path(seen_images[0]).exists()
    assert subproc_calls == []

    # 2. Hub failure -> falls back cleanly to rpicam-still
    monkeypatch.setattr(
        chatbot_module.camera_hub,
        "hub_capture_to_file",
        lambda *a, **k: (False, {"ok": False, "error": "hub_unavailable"}),
    )
    bot.capture_camera()
    assert len(seen_images) == 2 and Path(seen_images[1]).exists()
    fallback_cmds = [cmd for cmd in subproc_calls if cmd and cmd[0] == "rpicam-still"]
    assert len(fallback_cmds) == 1
    assert fallback_cmds[0][fallback_cmds[0].index("--rotation") + 1] == "0"


def test_system_diagnostics_camera_capture_hub_and_invalid_fallback(monkeypatch):
    valid_jpeg = b"\xff\xd8" + b"a" * 3000 + b"\xff\xd9"
    fallback_jpeg = b"\xff\xd8" + b"b" * 3200 + b"\xff\xd9"
    fallback_calls = []
    fallback_commands = []

    def fake_rpicam(commands, timeout=8.0):
        args = commands[0]
        out = args[args.index("-o") + 1]
        Path(out).write_bytes(fallback_jpeg)
        fallback_calls.append(out)
        fallback_commands.append(list(args))
        return {"ok": True, "missing": False, "timeout": False, "stdout": "", "stderr": ""}

    monkeypatch.setattr(system_diagnostics, "_run_first_available", fake_rpicam)
    monkeypatch.setattr(camera_hub, "is_hub_enabled", lambda *a, **k: True)

    # 1. Valid hub JPEG returns camera_hub without running rpicam-still
    monkeypatch.setattr(camera_hub, "hub_capture_bytes", lambda **k: (valid_jpeg, {"ok": True}))
    res_hub = system_diagnostics._camera_capture_test()
    assert res_hub["ok"] is True and res_hub["source"] == "camera_hub"
    assert fallback_calls == []

    # 2. Undersized/invalid hub JPEG falls back to rpicam-still cleanly
    monkeypatch.setattr(camera_hub, "hub_capture_bytes", lambda **k: (b"\xff\xd8tiny\xff\xd9", {"ok": True}))
    res_fb = system_diagnostics._camera_capture_test()
    assert res_fb["ok"] is True and res_fb["source"] == "rpicam_fallback"
    assert len(fallback_calls) == 1
    assert fallback_commands[-1][fallback_commands[-1].index("--rotation") + 1] == "0"

    # 3. Hub disabled skips hub completely
    monkeypatch.setattr(camera_hub, "is_hub_enabled", lambda *a, **k: False)
    res_off = system_diagnostics._camera_capture_test()
    assert res_off["ok"] is True and res_off["source"] == "rpicam_fallback"
    assert len(fallback_calls) == 2
    assert fallback_commands[-1][fallback_commands[-1].index("--rotation") + 1] == "0"

    # 4. Legacy Head V1 rollback restores the 180-deg fallback flip
    monkeypatch.setattr(camera_hub, "is_camera_rotation_180_enabled", lambda *a, **k: True)
    res_legacy = system_diagnostics._camera_capture_test()
    assert res_legacy["ok"] is True and res_legacy["source"] == "rpicam_fallback"
    assert fallback_commands[-1][fallback_commands[-1].index("--rotation") + 1] == "180"


def test_robot_api_camera_stream_fallback_rotation_uses_config(monkeypatch):
    monkeypatch.setattr(robot_api.shutil, "which", lambda name: f"/usr/bin/{name}")
    ctx_default = SimpleNamespace(info={"camera_rotation_180": False})
    cmd_default = robot_api.CameraStreamSession(ctx_default, "medium")._build_command()
    assert cmd_default[cmd_default.index("--rotation") + 1] == "0"

    ctx_legacy = SimpleNamespace(info={"camera_rotation_180": True})
    cmd_legacy = robot_api.CameraStreamSession(ctx_legacy, "medium")._build_command()
    assert cmd_legacy[cmd_legacy.index("--rotation") + 1] == "180"


def test_robot_api_camera_stream_via_hub_auth_revocation_and_cleanup(isolated_runtime, running_hub, tmp_path):
    hub, _, sock_path = running_hub
    token_file = tmp_path / "api.token"
    token_file.write_text("bootstrap-tok\n", encoding="utf-8")
    token_store = tmp_path / "tokens.json"
    cert_file = tmp_path / "tls" / "cert.pem"
    key_file = tmp_path / "tls" / "key.pem"
    server_id_file = tmp_path / "tls" / "server_id"
    cfg_file = tmp_path / "cfg.ini"
    cfg_file.write_text("[camera]\nhub_enabled = true\n", encoding="utf-8")

    ctx = robot_api.ApiContext(
        config_file=str(cfg_file),
        runtime_dir=str(isolated_runtime),
        config={
            "enabled": True,
            "host": "127.0.0.1",
            "port": 0,
            "token_file": str(token_file),
            "tls_cert_file": str(cert_file),
            "tls_key_file": str(key_file),
            "server_id_file": str(server_id_file),
            "token_store_file": str(token_store),
            "info": {"camera_enabled": True, "camera_hub_enabled": True},
        },
    )
    robot_api.ensure_tls_material(ctx)
    api = robot_api.RobotApi(ctx)
    device_token = "paired-device-token-xyz"
    api.pairing._store_token(device_token, "Pixel Test", "dev-1")
    server = robot_api.create_server(ctx=ctx, api=api)
    port = server.server_address[1]
    srv_thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    srv_thread.start()
    try:
        ssl_ctx = ssl._create_unverified_context()

        def read_first_mjpeg_frame(resp):
            buf = bytearray()
            while True:
                chunk = resp.read(2048)
                if not chunk:
                    return None
                buf.extend(chunk)
                soi = buf.find(b"\xff\xd8")
                if soi >= 0:
                    eoi = buf.find(b"\xff\xd9", soi + 2)
                    if eoi >= 0:
                        return bytes(buf[soi:eoi + 2])

        # 1. Connect to /api/v1/camera/stream?profile=medium via HubStreamSession, then disconnect
        req1 = urllib.request.Request(
            f"https://127.0.0.1:{port}/api/v1/camera/stream?profile=medium",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        with urllib.request.urlopen(req1, context=ssl_ctx, timeout=5) as resp1:
            frame1 = read_first_mjpeg_frame(resp1)
            assert frame1 is not None and frame1.startswith(b"\xff\xd8")
            assert camera_hub.hub_status(socket_path=sock_path)["clients"] == 1

        # Wait for hub disconnect cleanup
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if camera_hub.hub_status(socket_path=sock_path)["clients"] == 0:
                break
            time.sleep(0.05)
        assert camera_hub.hub_status(socket_path=sock_path)["clients"] == 0

        # 2. Mid-stream token revocation must close the stream and release hub client
        req2 = urllib.request.Request(
            f"https://127.0.0.1:{port}/api/v1/camera/stream?profile=low",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        stream_ended = threading.Event()
        with urllib.request.urlopen(req2, context=ssl_ctx, timeout=5) as resp2:
            frame2 = read_first_mjpeg_frame(resp2)
            assert frame2 is not None
            api.pairing.revoke_all_tokens()

            def drain():
                try:
                    while resp2.read(4096):
                        pass
                except Exception:
                    pass
                stream_ended.set()

            dt = threading.Thread(target=drain, daemon=True)
            dt.start()
            assert stream_ended.wait(timeout=3.0), "Stream did not close after token revocation"

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if camera_hub.hub_status(socket_path=sock_path)["clients"] == 0:
                break
            time.sleep(0.05)
        assert camera_hub.hub_status(socket_path=sock_path)["clients"] == 0

        # 3. When hub shuts down, factory falls back cleanly to legacy CameraStreamSession
        hub.shutdown()
        assert isinstance(api._default_camera_stream_factory("medium"), robot_api.CameraStreamSession)
    finally:
        server.shutdown()
        server.server_close()
        srv_thread.join(timeout=2.0)
