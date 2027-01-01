#!/usr/bin/env python3
"""Persistent Picamera2 camera hub daemon and lightweight Unix-socket client.

Owns the single Raspberry Pi CSI-2 camera via ``picamera2`` with dual hardware
ISP streams:
- ``main`` (640x480 RGB888): MJPEG FPV streaming & VLM stills
- ``lores`` (320x240 RGB888): low-latency CV frames (Phase A3)

Key properties:
- Camera orientation follows ``[camera] rotation_180`` (default false/0 deg
  for Head V2.3; true restores the legacy Head V1 180-deg flip).
- Zero teardown/preemption between Android MJPEG FPV and still captures
  (assistant, vision navigation, Pulse full diagnostics).
- On-demand wake and idle auto-sleep (default 15 s) so idle CPU is ~0% and the
  camera device is released when no consumer is active.
- Rollback-safe: set ``[camera] hub_enabled = false`` in
  ``/etc/ai-chatbot/config.ini`` to fall back to ``camera_lease.py`` +
  ``rpicam-still``/``rpicam-vid``.
"""

from __future__ import annotations

import argparse
import configparser
import io
import json
import os
import signal
import socket
import struct
import sys
import tempfile
import threading
import time

import robot_ipc

DEFAULT_CONFIG_PATH = "/etc/ai-chatbot/config.ini"
DEFAULT_MAIN_SIZE = (640, 480)
DEFAULT_LORES_SIZE = (320, 240)
DEFAULT_SENSOR_SIZE = (2304, 1296)  # Full-FoV binned IMX708 mode (56 fps)
DEFAULT_FPS = 10.0
DEFAULT_IDLE_TIMEOUT_S = 15.0
COLD_WARMUP_FRAMES = 3
MAX_STREAM_CLIENTS = 6
STREAM_WRITE_TIMEOUT_S = 2.0

STREAM_PROFILES = {
    "low": {"width": 320, "height": 240, "fps": 5.0, "quality": 45},
    "medium": {"width": 480, "height": 360, "fps": 8.0, "quality": 55},
    "high": {"width": 640, "height": 480, "fps": 10.0, "quality": 65},
}


def get_hub_socket_path(socket_path=None):
    """Return the active camera hub Unix socket path."""
    if socket_path:
        return str(socket_path)
    return os.path.join(robot_ipc.RUNTIME_DIR, "camera-hub.sock")


def is_camera_rotation_180_enabled(config_path=DEFAULT_CONFIG_PATH, cfg=None):
    """Return True only when [camera] rotation_180 is explicitly enabled."""
    if cfg is None:
        cfg = configparser.ConfigParser()
        if not config_path or not os.path.exists(config_path):
            return False
        try:
            cfg.read(config_path)
        except Exception:
            return False
    try:
        if not cfg.has_section("camera"):
            return False
        return bool(cfg.getboolean("camera", "rotation_180", fallback=False))
    except Exception:
        return False


def load_camera_hub_config(config_path=DEFAULT_CONFIG_PATH):
    """Read [camera] hub settings with safe defaults and bounds."""
    cfg = configparser.ConfigParser()
    if config_path and os.path.exists(config_path):
        try:
            cfg.read(config_path)
        except Exception:
            pass
    enabled = cfg.getboolean("camera", "hub_enabled", fallback=False)
    idle_timeout = cfg.getfloat("camera", "hub_idle_timeout", fallback=DEFAULT_IDLE_TIMEOUT_S)
    fps = cfg.getfloat("camera", "hub_fps", fallback=DEFAULT_FPS)
    return {
        "hub_enabled": bool(enabled),
        "hub_idle_timeout": max(2.0, min(600.0, float(idle_timeout))),
        "hub_fps": max(2.0, min(30.0, float(fps))),
        "rotation_180": is_camera_rotation_180_enabled(cfg=cfg),
    }


def is_hub_enabled(config_path=DEFAULT_CONFIG_PATH, default=False):
    """Return True when [camera] hub_enabled is true in config_path."""
    if not config_path or not os.path.exists(config_path):
        return bool(default)
    cfg = configparser.ConfigParser()
    try:
        cfg.read(config_path)
        return cfg.getboolean("camera", "hub_enabled", fallback=bool(default))
    except Exception:
        return bool(default)


def _frame_dimensions(frame):
    """Return (width, height) for either a numpy HxWx3 array or a PIL Image."""
    if hasattr(frame, "shape"):
        return int(frame.shape[1]), int(frame.shape[0])
    if hasattr(frame, "size") and isinstance(frame.size, tuple) and len(frame.size) == 2:
        return int(frame.size[0]), int(frame.size[1])
    raise TypeError(f"Unsupported frame type: {type(frame).__name__}")


def _frame_to_rgb_bytes(frame, pixel_order="BGR"):
    """Return (width, height, rgb24_bytes) for either a numpy array or PIL Image."""
    if not hasattr(frame, "shape"):
        img = frame.convert("RGB") if getattr(frame, "mode", None) != "RGB" else frame
        w, h = img.size
        return int(w), int(h), img.tobytes()
    import numpy as np

    order = (pixel_order or "BGR").upper()
    rgb = np.ascontiguousarray(frame[:, :, ::-1] if order == "BGR" else frame)
    return int(rgb.shape[1]), int(rgb.shape[0]), rgb.tobytes()


def _encode_jpeg_array(arr, width=None, height=None, quality=80, pixel_order="BGR"):
    """Encode a HxWx3 numpy uint8 array or PIL Image to JPEG bytes, resizing if requested."""
    w, h = _frame_dimensions(arr)
    target_w = int(width) if width else w
    target_h = int(height) if height else h
    quality = max(10, min(100, int(quality)))
    order = (pixel_order or "BGR").upper()

    if hasattr(arr, "shape"):
        import numpy as np

        if target_w == w and target_h == h:
            try:
                import simplejpeg

                return simplejpeg.encode_jpeg(
                    np.ascontiguousarray(arr),
                    quality=quality,
                    colorspace=order,
                )
            except ImportError:
                pass
        from PIL import Image

        rgb = arr[:, :, ::-1] if order == "BGR" else arr
        img = Image.fromarray(np.ascontiguousarray(rgb), mode="RGB")
        if (target_w, target_h) != (w, h):
            resample = getattr(Image, "Resampling", Image).BILINEAR
            img = img.resize((target_w, target_h), resample)
        try:
            import simplejpeg

            return simplejpeg.encode_jpeg(
                np.ascontiguousarray(np.asarray(img, dtype=np.uint8)),
                quality=quality,
                colorspace="RGB",
            )
        except ImportError:
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality)
            return buf.getvalue()

    # PIL Image path (used in hardware-free tests when numpy is stubbed)
    from PIL import Image

    img = arr.convert("RGB") if getattr(arr, "mode", None) != "RGB" else arr
    if (target_w, target_h) != (w, h):
        resample = getattr(Image, "Resampling", Image).BILINEAR
        img = img.resize((target_w, target_h), resample)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


class Picamera2Backend:
    """Hardware Picamera2 backend owning IMX708 CSI-2 with dual RGB888 streams."""

    # On Raspberry Pi libcamera/Picamera2, format="RGB888" stores BGR in memory.
    pixel_order = "BGR"

    def __init__(
        self,
        main_size=DEFAULT_MAIN_SIZE,
        lores_size=DEFAULT_LORES_SIZE,
        fps=DEFAULT_FPS,
        rotation_180=False,
    ):
        self.main_size = tuple(main_size)
        self.lores_size = tuple(lores_size)
        self.fps = float(fps)
        self.rotation_180 = bool(rotation_180)
        self._picam2 = None

    def start(self):
        if self._picam2 is not None:
            return
        from libcamera import Transform
        from picamera2 import Picamera2

        picam2 = Picamera2()
        transform = Transform(hflip=1, vflip=1) if self.rotation_180 else Transform()
        base_kwargs = {
            "main": {"size": self.main_size, "format": "RGB888"},
            "lores": {"size": self.lores_size, "format": "RGB888"},
            "transform": transform,
            "buffer_count": 4,
            "controls": {"FrameRate": self.fps},
        }
        try:
            config = picam2.create_video_configuration(
                sensor={"output_size": DEFAULT_SENSOR_SIZE},
                **base_kwargs,
            )
            picam2.configure(config)
        except Exception:
            # Fallback if sensor doesn't expose 2304x1296 mode
            config = picam2.create_video_configuration(**base_kwargs)
            picam2.configure(config)
        picam2.start()
        self._picam2 = picam2

    def capture_pair(self):
        """Capture synchronized (main_arr, lores_arr) from one ISP request."""
        picam2 = self._picam2
        if picam2 is None:
            raise RuntimeError("Camera backend not started")
        req = picam2.capture_request()
        try:
            main_arr = req.make_array("main")
            lores_arr = req.make_array("lores")
            return main_arr, lores_arr
        finally:
            req.release()

    def stop(self):
        picam2 = self._picam2
        self._picam2 = None
        if picam2 is not None:
            try:
                picam2.stop()
            except Exception:
                pass
            try:
                picam2.close()
            except Exception:
                pass


class CameraHub:
    """Multi-consumer camera hub daemon with on-demand wake and idle sleep."""

    def __init__(
        self,
        socket_path=None,
        backend=None,
        fps=DEFAULT_FPS,
        idle_timeout_s=DEFAULT_IDLE_TIMEOUT_S,
        cold_warmup_frames=COLD_WARMUP_FRAMES,
        main_size=DEFAULT_MAIN_SIZE,
        lores_size=DEFAULT_LORES_SIZE,
        rotation_180=False,
    ):
        self.socket_path = get_hub_socket_path(socket_path)
        self.fps = max(2.0, min(30.0, float(fps)))
        self.idle_timeout_s = max(1.0, float(idle_timeout_s))
        self.cold_warmup_frames = max(1, int(cold_warmup_frames))
        self.main_size = tuple(main_size)
        self.lores_size = tuple(lores_size)
        self.rotation_180 = bool(rotation_180)
        self.backend = backend or Picamera2Backend(
            main_size=self.main_size,
            lores_size=self.lores_size,
            fps=self.fps,
            rotation_180=self.rotation_180,
        )
        self.pixel_order = getattr(self.backend, "pixel_order", "BGR")

        self.running = False
        self._state_lock = threading.Lock()
        self._frame_cond = threading.Condition(self._state_lock)
        self._wake_event = threading.Event()
        self._camera_active = False
        self._active_streams = 0
        self._last_activity = 0.0
        self._frame_seq = 0
        self._session_frames = 0
        self._last_frame_ts = 0.0
        self._main_frame = None
        self._lores_frame = None
        self._last_error = ""
        self._capture_thread = None
        self._server_thread = None
        self._server_sock = None

    def log(self, message, level="INFO"):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{ts}] [{level}] [camera-hub] {message}", flush=True)

    def _touch_activity(self):
        with self._state_lock:
            self._last_activity = time.monotonic()
        self._wake_event.set()

    def _stop_backend_safe(self):
        try:
            self.backend.stop()
        except Exception as exc:
            self.log(f"Backend stop warning: {exc}", "WARN")
        with self._state_lock:
            self._camera_active = False
            self._session_frames = 0
            self._main_frame = None
            self._lores_frame = None
            self._frame_cond.notify_all()

    def _capture_loop(self):
        while self.running:
            with self._state_lock:
                should_run = (
                    self._active_streams > 0
                    or (
                        self._last_activity > 0.0
                        and (time.monotonic() - self._last_activity) < self.idle_timeout_s
                    )
                )
            if not should_run:
                if self._camera_active:
                    self.log(f"Idle for {self.idle_timeout_s:.0f}s; sleeping camera")
                    self._stop_backend_safe()
                self._wake_event.wait(0.25)
                self._wake_event.clear()
                continue

            if not self._camera_active:
                try:
                    self.backend.start()
                    with self._state_lock:
                        self._camera_active = True
                        self._session_frames = 0
                        self._last_error = ""
                        self._last_activity = time.monotonic()
                    self.log(
                        f"Camera awake (main={self.main_size[0]}x{self.main_size[1]}, "
                        f"lores={self.lores_size[0]}x{self.lores_size[1]}, fps={self.fps:.0f}, "
                        f"rotation_180={getattr(self.backend, 'rotation_180', self.rotation_180)})"
                    )
                except Exception as exc:
                    with self._state_lock:
                        self._last_error = f"{type(exc).__name__}: {exc}"
                        self._frame_cond.notify_all()
                    self.log(f"Failed to start camera backend: {exc}", "ERROR")
                    time.sleep(0.5)
                    continue

            try:
                main_arr, lores_arr = self.backend.capture_pair()
                now = time.monotonic()
                with self._state_lock:
                    self._main_frame = main_arr
                    self._lores_frame = lores_arr
                    self._frame_seq += 1
                    self._session_frames += 1
                    self._last_frame_ts = now
                    self._last_error = ""
                    self._frame_cond.notify_all()
            except Exception as exc:
                self.log(f"Capture error: {exc}", "ERROR")
                with self._state_lock:
                    self._last_error = f"{type(exc).__name__}: {exc}"
                self._stop_backend_safe()
                time.sleep(0.3)

        if self._camera_active:
            self._stop_backend_safe()

    def wait_for_frame(self, timeout=5.0, min_seq=0, wait_for_warmup=True):
        """Wake camera if needed and return (main_arr, lores_arr, seq, age_ms, warm)."""
        self._touch_activity()
        deadline = time.monotonic() + max(0.2, float(timeout))
        with self._state_lock:
            was_warm = self._camera_active and self._session_frames >= self.cold_warmup_frames
            while self.running:
                ready_seq = self._frame_seq > min_seq and self._main_frame is not None
                warmed = (not wait_for_warmup) or (self._session_frames >= self.cold_warmup_frames)
                if ready_seq and warmed:
                    age_ms = max(0.0, (time.monotonic() - self._last_frame_ts) * 1000.0)
                    return (
                        self._main_frame,
                        self._lores_frame,
                        self._frame_seq,
                        age_ms,
                        was_warm,
                    )
                if self._last_error and not self._camera_active:
                    raise RuntimeError(self._last_error)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Timed out waiting for camera frame")
                self._frame_cond.wait(min(0.2, remaining))
        raise RuntimeError("Camera hub shutting down")

    def get_status(self):
        with self._state_lock:
            age_ms = (
                round(max(0.0, (time.monotonic() - self._last_frame_ts) * 1000.0), 1)
                if self._last_frame_ts > 0.0 and self._camera_active
                else None
            )
            return {
                "ok": True,
                "running": bool(self.running),
                "camera_active": bool(self._camera_active),
                "clients": int(self._active_streams),
                "fps": self.fps,
                "idle_timeout_s": self.idle_timeout_s,
                "frame_seq": int(self._frame_seq),
                "frame_age_ms": age_ms,
                "main_size": list(self.main_size),
                "lores_size": list(self.lores_size),
                "backend": type(self.backend).__name__,
                "rotation_180": bool(
                    getattr(self.backend, "rotation_180", self.rotation_180)
                ),
                "last_error": self._last_error,
            }

    def _select_source_array(self, main_arr, lores_arr, width, height):
        if lores_arr is not None:
            lw, lh = _frame_dimensions(lores_arr)
            if width <= lw and height <= lh:
                return lores_arr
        return main_arr

    def _handle_client(self, conn):
        stream_counted = False
        try:
            conn.settimeout(5.0)
            raw_line = _recv_line(conn, max_bytes=4096)
            if not raw_line:
                return
            req = json.loads(raw_line.decode("utf-8"))
            if not isinstance(req, dict):
                _send_json_line(conn, {"ok": False, "error": "invalid_request"})
                return
            action = str(req.get("action") or "").strip().lower()

            if action == "status":
                _send_json_line(conn, self.get_status())
                return

            if action == "snapshot":
                width = max(64, min(1920, int(req.get("width") or 336)))
                height = max(48, min(1080, int(req.get("height") or 252)))
                quality = max(10, min(100, int(req.get("quality") or 85)))
                timeout = max(0.5, min(12.0, float(req.get("timeout") or 5.0)))
                main_arr, lores_arr, seq, age_ms, warm = self.wait_for_frame(
                    timeout=timeout,
                    min_seq=0,
                    wait_for_warmup=True,
                )
                src = self._select_source_array(main_arr, lores_arr, width, height)
                jpeg = _encode_jpeg_array(
                    src,
                    width=width,
                    height=height,
                    quality=quality,
                    pixel_order=self.pixel_order,
                )
                _send_json_line(
                    conn,
                    {
                        "ok": True,
                        "bytes": len(jpeg),
                        "width": width,
                        "height": height,
                        "seq": seq,
                        "age_ms": round(age_ms, 1),
                        "warm": bool(warm),
                    },
                )
                conn.sendall(jpeg)
                return

            if action == "snapshot_lores":
                timeout = max(0.5, min(10.0, float(req.get("timeout") or 3.0)))
                main_arr, lores_arr, seq, age_ms, warm = self.wait_for_frame(
                    timeout=timeout,
                    min_seq=0,
                    wait_for_warmup=False,
                )
                arr = lores_arr if lores_arr is not None else main_arr
                lw, lh, payload = _frame_to_rgb_bytes(arr, pixel_order=self.pixel_order)
                _send_json_line(
                    conn,
                    {
                        "ok": True,
                        "bytes": len(payload),
                        "width": lw,
                        "height": lh,
                        "format": "rgb24",
                        "seq": seq,
                        "age_ms": round(age_ms, 1),
                        "warm": bool(warm),
                    },
                )
                conn.sendall(payload)
                return

            if action == "stream":
                profile_name = str(req.get("profile") or "medium").strip().lower()
                prof = dict(STREAM_PROFILES.get(profile_name, STREAM_PROFILES["medium"]))
                width = max(64, min(1280, int(req.get("width") or prof["width"])))
                height = max(48, min(960, int(req.get("height") or prof["height"])))
                fps = max(1.0, min(self.fps, float(req.get("fps") or prof["fps"])))
                quality = max(10, min(95, int(req.get("quality") or prof["quality"])))

                with self._state_lock:
                    if self._active_streams >= MAX_STREAM_CLIENTS:
                        _send_json_line(conn, {"ok": False, "error": "too_many_streams"})
                        return
                    self._active_streams += 1
                    stream_counted = True
                    self._last_activity = time.monotonic()
                self._wake_event.set()

                _send_json_line(
                    conn,
                    {
                        "ok": True,
                        "profile": profile_name,
                        "width": width,
                        "height": height,
                        "fps": fps,
                        "quality": quality,
                    },
                )
                conn.settimeout(STREAM_WRITE_TIMEOUT_S)
                pass_through = fps >= (self.fps * 0.99)
                tokens = 0.0
                last_seq = 0
                prev_ts = 0.0
                while self.running:
                    try:
                        main_arr, lores_arr, seq, _, _ = self.wait_for_frame(
                            timeout=3.0,
                            min_seq=last_seq,
                            wait_for_warmup=False,
                        )
                    except TimeoutError:
                        continue
                    now = time.monotonic()
                    if not pass_through and prev_ts > 0.0:
                        tokens = min(1.99, tokens + max(0.0, now - prev_ts) * fps)
                        prev_ts = now
                        if tokens < 1.0:
                            last_seq = seq
                            continue
                        tokens -= 1.0
                    else:
                        prev_ts = now
                    src = self._select_source_array(main_arr, lores_arr, width, height)
                    jpeg = _encode_jpeg_array(
                        src,
                        width=width,
                        height=height,
                        quality=quality,
                        pixel_order=self.pixel_order,
                    )
                    conn.sendall(struct.pack("!I", len(jpeg)) + jpeg)
                    last_seq = seq
                return

            _send_json_line(conn, {"ok": False, "error": f"unknown_action:{action}"})
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout):
            pass
        except Exception as exc:
            try:
                _send_json_line(conn, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            except Exception:
                pass
        finally:
            if stream_counted:
                with self._state_lock:
                    self._active_streams = max(0, self._active_streams - 1)
                    self._last_activity = time.monotonic()
            try:
                conn.close()
            except Exception:
                pass

    def _server_loop(self):
        sock_dir = os.path.dirname(self.socket_path) or "."
        os.makedirs(sock_dir, mode=0o755, exist_ok=True)
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.socket_path)
        os.chmod(self.socket_path, 0o660)
        srv.listen(16)
        srv.settimeout(0.5)
        self._server_sock = srv
        self.log(f"Listening on {self.socket_path}")
        try:
            while self.running:
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if not self.running:
                        break
                    time.sleep(0.1)
                    continue
                threading.Thread(
                    target=self._handle_client,
                    args=(conn,),
                    daemon=True,
                    name="CameraHubClient",
                ).start()
        finally:
            try:
                srv.close()
            except Exception:
                pass
            if os.path.exists(self.socket_path):
                try:
                    os.unlink(self.socket_path)
                except OSError:
                    pass
            self.log("Socket server stopped")

    def start(self):
        self.running = True
        self._capture_thread = threading.Thread(
            target=self._capture_loop,
            daemon=True,
            name="CameraHubCapture",
        )
        self._capture_thread.start()
        self._server_thread = threading.Thread(
            target=self._server_loop,
            daemon=True,
            name="CameraHubServer",
        )
        self._server_thread.start()

    def shutdown(self):
        self.running = False
        self._wake_event.set()
        with self._state_lock:
            self._frame_cond.notify_all()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except Exception:
                pass
        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=2.0)
        if self._capture_thread and self._capture_thread.is_alive():
            self._capture_thread.join(timeout=3.0)
        self._stop_backend_safe()


# ============================================================================
# Lightweight Client Helpers
# ============================================================================


class _CancelledError(Exception):
    """Internal sentinel raised when a client cancel_event fires during I/O."""


_CANCEL_POLL_S = 0.05


def _send_json_line(conn, payload):
    conn.sendall((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))


def _recv_chunk_cancellable(conn, size, cancel_event=None, deadline=None):
    if cancel_event is None:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                raise socket.timeout("timed out")
            conn.settimeout(remaining)
        return conn.recv(size)
    while True:
        if cancel_event.is_set():
            raise _CancelledError("cancelled")
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                raise socket.timeout("timed out")
            slice_s = min(_CANCEL_POLL_S, remaining)
        else:
            slice_s = _CANCEL_POLL_S
        conn.settimeout(max(0.005, slice_s))
        try:
            return conn.recv(size)
        except socket.timeout:
            if cancel_event.is_set():
                raise _CancelledError("cancelled")
            if deadline is not None and time.monotonic() >= deadline:
                raise


def _recv_line(conn, max_bytes=8192, cancel_event=None, deadline=None):
    buf = bytearray()
    while len(buf) < max_bytes:
        chunk = _recv_chunk_cancellable(conn, 1, cancel_event=cancel_event, deadline=deadline)
        if not chunk:
            break
        if chunk == b"\n":
            return bytes(buf)
        buf.extend(chunk)
    return bytes(buf)


def _recv_exact(conn, n_bytes, cancel_event=None, deadline=None):
    buf = bytearray()
    while len(buf) < n_bytes:
        chunk = _recv_chunk_cancellable(
            conn,
            min(65536, n_bytes - len(buf)),
            cancel_event=cancel_event,
            deadline=deadline,
        )
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def hub_status(timeout=1.0, socket_path=None):
    """Query camera hub status over Unix socket; returns dict or None if unreachable."""
    path = get_hub_socket_path(socket_path)
    if not os.path.exists(path):
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(float(timeout))
            sock.connect(path)
            _send_json_line(sock, {"action": "status"})
            line = _recv_line(sock)
            if not line:
                return None
            data = json.loads(line.decode("utf-8"))
            return data if isinstance(data, dict) else None
    except Exception:
        return None


def hub_available(timeout=0.5, socket_path=None):
    """Return True if the camera hub daemon is reachable and running."""
    st = hub_status(timeout=timeout, socket_path=socket_path)
    return bool(st and st.get("ok") and st.get("running"))


def hub_capture_bytes(
    width=336,
    height=252,
    quality=85,
    timeout=5.0,
    socket_path=None,
    cancel_event=None,
):
    """Grab one JPEG snapshot from the camera hub. Returns (bytes|None, meta_dict)."""
    if cancel_event is not None and cancel_event.is_set():
        return None, {"ok": False, "error": "cancelled"}
    path = get_hub_socket_path(socket_path)
    if not os.path.exists(path):
        return None, {"ok": False, "error": "hub_unavailable"}
    timeout_s = max(0.2, float(timeout))
    deadline = time.monotonic() + timeout_s
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(min(timeout_s, 1.0))
            sock.connect(path)
            if cancel_event is not None and cancel_event.is_set():
                return None, {"ok": False, "error": "cancelled"}
            _send_json_line(
                sock,
                {
                    "action": "snapshot",
                    "width": int(width),
                    "height": int(height),
                    "quality": int(quality),
                    "timeout": timeout_s,
                },
            )
            line = _recv_line(sock, cancel_event=cancel_event, deadline=deadline)
            if not line:
                return None, {"ok": False, "error": "empty_response"}
            meta = json.loads(line.decode("utf-8"))
            if not isinstance(meta, dict) or not meta.get("ok"):
                return None, meta if isinstance(meta, dict) else {"ok": False, "error": "bad_header"}
            size = int(meta.get("bytes") or 0)
            if size <= 0 or size > 4 * 1024 * 1024:
                return None, {"ok": False, "error": "invalid_size"}
            data = _recv_exact(sock, size, cancel_event=cancel_event, deadline=deadline)
            if cancel_event is not None and cancel_event.is_set():
                return None, {"ok": False, "error": "cancelled"}
            if not data or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
                return None, {"ok": False, "error": "invalid_jpeg"}
            return data, meta
    except _CancelledError:
        return None, {"ok": False, "error": "cancelled"}
    except Exception as exc:
        return None, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def hub_capture_to_file(
    output_path,
    width=336,
    height=252,
    quality=85,
    timeout=5.0,
    socket_path=None,
    cancel_event=None,
):
    """Grab one JPEG from the hub and write it atomically to output_path."""
    data, meta = hub_capture_bytes(
        width=width,
        height=height,
        quality=quality,
        timeout=timeout,
        socket_path=socket_path,
        cancel_event=cancel_event,
    )
    if not data:
        return False, meta
    if cancel_event is not None and cancel_event.is_set():
        return False, {"ok": False, "error": "cancelled"}
    parent = os.path.dirname(os.path.abspath(output_path)) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".camhub-", suffix=".jpg", dir=parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if cancel_event is not None and cancel_event.is_set():
            os.unlink(tmp_path)
            return False, {"ok": False, "error": "cancelled"}
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, output_path)
        return True, meta
    except Exception as exc:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        return False, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def hub_capture_lores_rgb(timeout=3.0, socket_path=None, cancel_event=None):
    """Grab one raw RGB24 lores frame (320x240) from the hub for real-time CV."""
    if cancel_event is not None and cancel_event.is_set():
        return None, {"ok": False, "error": "cancelled"}
    path = get_hub_socket_path(socket_path)
    if not os.path.exists(path):
        return None, {"ok": False, "error": "hub_unavailable"}
    timeout_s = max(0.2, float(timeout))
    deadline = time.monotonic() + timeout_s
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(min(timeout_s, 1.0))
            sock.connect(path)
            if cancel_event is not None and cancel_event.is_set():
                return None, {"ok": False, "error": "cancelled"}
            _send_json_line(sock, {"action": "snapshot_lores", "timeout": timeout_s})
            line = _recv_line(sock, cancel_event=cancel_event, deadline=deadline)
            if not line:
                return None, {"ok": False, "error": "empty_response"}
            meta = json.loads(line.decode("utf-8"))
            if not isinstance(meta, dict) or not meta.get("ok"):
                return None, meta if isinstance(meta, dict) else {"ok": False, "error": "bad_header"}
            size = int(meta.get("bytes") or 0)
            if size <= 0 or size > 4 * 1024 * 1024:
                return None, {"ok": False, "error": "invalid_size"}
            data = _recv_exact(sock, size, cancel_event=cancel_event, deadline=deadline)
            if cancel_event is not None and cancel_event.is_set():
                return None, {"ok": False, "error": "cancelled"}
            if not data or len(data) != size:
                return None, {"ok": False, "error": "truncated_frame"}
            return data, meta
    except _CancelledError:
        return None, {"ok": False, "error": "cancelled"}
    except Exception as exc:
        return None, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


class HubStreamSession:
    """Drop-in replacement for CameraStreamSession backed by shatrox-camera hub."""

    def __init__(self, profile="medium", socket_path=None, timeout=5.0):
        self.profile = str(profile or "medium").strip().lower()
        self.socket_path = get_hub_socket_path(socket_path)
        self.timeout = float(timeout)
        self._sock = None
        self._opened = False

    def open(self):
        if self._opened:
            return self
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect(self.socket_path)
            _send_json_line(sock, {"action": "stream", "profile": self.profile})
            line = _recv_line(sock)
            if not line:
                raise RuntimeError("Empty response from camera hub")
            meta = json.loads(line.decode("utf-8"))
            if not isinstance(meta, dict) or not meta.get("ok"):
                raise RuntimeError(str((meta or {}).get("error") or "Camera hub rejected stream"))
            sock.settimeout(6.0)
            self._sock = sock
            self._opened = True
            return self
        except Exception:
            try:
                sock.close()
            except Exception:
                pass
            raise

    def frames(self):
        if not self._opened or self._sock is None:
            return
        try:
            while self._opened and self._sock is not None:
                hdr = _recv_exact(self._sock, 4)
                if not hdr:
                    break
                frame_len = struct.unpack("!I", hdr)[0]
                if frame_len <= 0 or frame_len > 4 * 1024 * 1024:
                    break
                frame = _recv_exact(self._sock, frame_len)
                if not frame:
                    break
                yield frame
        except (OSError, socket.timeout):
            pass
        finally:
            self.close()

    def close(self):
        sock = self._sock
        self._sock = None
        self._opened = False
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shatrox persistent Picamera2 camera hub")
    parser.add_argument("--config", default=DEFAULT_CONFIG_PATH, help="Path to ai-chatbot.ini")
    parser.add_argument("--socket", default=None, help="Override Unix socket path")
    parser.add_argument("--status", action="store_true", help="Print hub status JSON and exit")
    args = parser.parse_args(argv)

    if args.status:
        st = hub_status(socket_path=args.socket)
        if not st:
            print(json.dumps({"ok": False, "error": "hub_unreachable"}))
            return 1
        print(json.dumps(st, indent=2))
        return 0

    cfg = load_camera_hub_config(args.config)
    if not cfg.get("hub_enabled", False):
        print(
            "[camera-hub] [camera] hub_enabled=false in config; exiting cleanly",
            flush=True,
        )
        return 0
    hub = CameraHub(
        socket_path=args.socket,
        fps=cfg["hub_fps"],
        idle_timeout_s=cfg["hub_idle_timeout"],
        rotation_180=cfg["rotation_180"],
    )

    stop_event = threading.Event()

    def _on_signal(_sig, _frame):
        stop_event.set()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    hub.start()
    try:
        while not stop_event.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        hub.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
