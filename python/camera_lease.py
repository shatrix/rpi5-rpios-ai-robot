#!/usr/bin/env python3
"""Cross-process camera arbitration and MJPEG frame helpers.

The Raspberry Pi camera is a single-owner device: ``rpicam-still`` captures
used by the assistant/vision navigation/diagnostics and the ``rpicam-vid``
MJPEG teleop stream must never open the camera at the same time.

Arbitration uses three files under ``robot_ipc.RUNTIME_DIR``:
- ``camera.capture.lock`` serializes still-capture callers.
- ``camera.device.lock`` is an exclusive ``flock`` held while the camera is
  in use (by a still capture or by the stream process).
- ``camera.capture.request`` is a marker written by a waiting capture caller
  so the stream can yield the camera, then resume after the capture clears it.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import time

import robot_ipc

CAPTURE_LOCK_NAME = "camera.capture.lock"
DEVICE_LOCK_NAME = "camera.device.lock"
CAPTURE_REQUEST_NAME = "camera.capture.request"
MAX_CAPTURE_REQUEST_AGE = 30.0


def _path(name):
    return os.path.join(robot_ipc.RUNTIME_DIR, name)


def _acquire_flock(fd, timeout=0.0, poll=0.05, cancel_event=None):
    deadline = time.monotonic() + max(0.0, float(timeout))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return False
            if cancel_event is not None:
                if cancel_event.wait(poll):
                    return False
            else:
                time.sleep(poll)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EACCES):
                if time.monotonic() >= deadline:
                    return False
                if cancel_event is not None:
                    if cancel_event.wait(poll):
                        return False
                else:
                    time.sleep(poll)
                continue
            raise


def _release_flock(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


def _write_capture_request(locked=False):
    path = _path(CAPTURE_REQUEST_NAME)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        suffix = " locked" if locked else ""
        os.write(fd, f"{os.getpid()} {time.time():.3f}{suffix}\n".encode("ascii"))
    finally:
        os.close(fd)
    try:
        os.utime(path, None)
    except OSError:
        pass


def _remove_capture_request():
    try:
        os.unlink(_path(CAPTURE_REQUEST_NAME))
    except OSError:
        pass


def _remove_stale_capture_request(snapshot):
    """Remove a stale request only if it is unchanged and no capture owns the lock.

    Returns True when the file was removed. A fresh request from a newly started
    capture serializes on camera.capture.lock and is never deleted by the stream.
    """
    path = _path(CAPTURE_REQUEST_NAME)
    lock_path = _path(CAPTURE_LOCK_NAME)
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            return False
        try:
            expected_stat, expected_raw = snapshot
            st = os.stat(path)
            stat_key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
            with open(path, "rb") as handle:
                raw = handle.read(128)
            if stat_key != expected_stat or raw != expected_raw:
                return False
            os.unlink(path)
            return True
        except OSError:
            return False
        finally:
            _release_flock(lock_fd)
    finally:
        try:
            os.close(lock_fd)
        except OSError:
            pass


def _capture_lock_is_unheld():
    """Return True if camera.capture.lock is not currently held by any process."""
    lock_path = _path(CAPTURE_LOCK_NAME)
    if not os.path.exists(lock_path):
        return True
    try:
        fd = os.open(lock_path, os.O_RDWR)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            return False
        _release_flock(fd)
        return True
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def capture_request_pending(max_age=MAX_CAPTURE_REQUEST_AGE):
    """Return True while a still-capture caller is waiting/using the camera."""
    path = _path(CAPTURE_REQUEST_NAME)
    try:
        st = os.stat(path)
    except OSError:
        return False
    try:
        with open(path, "rb") as handle:
            raw = handle.read(128)
    except OSError:
        return False
    snapshot = ((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size), raw)
    age = time.time() - st.st_mtime
    if age > max_age:
        # Failed removal means a concurrent capture may have replaced/claimed it.
        return not _remove_stale_capture_request(snapshot)
    parts = raw.decode("ascii", errors="ignore").strip().split()
    if parts:
        try:
            pid = int(parts[0])
        except ValueError:
            pid = 0
        if pid > 0 and pid != os.getpid():
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return not _remove_stale_capture_request(snapshot)
            except OSError:
                pass
        if "locked" in parts[2:] and _capture_lock_is_unheld():
            return not _remove_stale_capture_request(snapshot)
    return True


@contextlib.contextmanager
def camera_capture_slot(timeout=8.0, wait_for_stream=6.0, poll=0.05, cancel_event=None):
    """Reserve exclusive camera access for a still capture.

    Yields True when the camera was reserved (caller must release through the
    context manager) or False when the lease could not be obtained in time or
    was cancelled via ``cancel_event``.
    """
    if cancel_event is not None and cancel_event.is_set():
        yield False
        return
    try:
        os.makedirs(robot_ipc.RUNTIME_DIR, exist_ok=True)
        capture_fd = os.open(_path(CAPTURE_LOCK_NAME), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        # Degrade to an unarbitrated capture on hosts without the runtime dir.
        yield True
        return
    device_fd = None
    acquired = False
    request_written = False
    try:
        if not _acquire_flock(capture_fd, timeout=timeout, poll=poll, cancel_event=cancel_event):
            yield False
            return
        _write_capture_request(locked=True)
        request_written = True
        device_fd = os.open(_path(DEVICE_LOCK_NAME), os.O_CREAT | os.O_RDWR, 0o600)
        deadline = time.monotonic() + max(0.0, float(wait_for_stream))
        while True:
            if cancel_event is not None and cancel_event.is_set():
                break
            if _acquire_flock(device_fd, timeout=0.0, poll=poll, cancel_event=cancel_event):
                acquired = True
                break
            if time.monotonic() >= deadline:
                break
            if cancel_event is not None:
                if cancel_event.wait(poll):
                    break
            else:
                time.sleep(poll)
        if not acquired:
            yield False
            return
        yield True
    finally:
        if device_fd is not None:
            if acquired:
                _release_flock(device_fd)
            try:
                os.close(device_fd)
            except OSError:
                pass
        if request_written:
            _remove_capture_request()
        _release_flock(capture_fd)
        try:
            os.close(capture_fd)
        except OSError:
            pass


class CameraStreamLease:
    """Exclusive camera device lease used by the MJPEG stream owner."""

    def __init__(self, timeout=2.0, poll=0.05):
        self.timeout = float(timeout)
        self.poll = float(poll)
        self._fd = None

    @property
    def active(self):
        return self._fd is not None

    def acquire(self):
        if self._fd is not None:
            return True
        os.makedirs(robot_ipc.RUNTIME_DIR, exist_ok=True)
        fd = os.open(_path(DEVICE_LOCK_NAME), os.O_CREAT | os.O_RDWR, 0o600)
        deadline = time.monotonic() + self.timeout
        try:
            while True:
                if capture_request_pending():
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(self.poll)
                    continue
                if _acquire_flock(fd, timeout=0.0, poll=self.poll):
                    if capture_request_pending():
                        _release_flock(fd)
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(self.poll)
                        continue
                    self._fd = fd
                    return True
                if time.monotonic() >= deadline:
                    break
                time.sleep(self.poll)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        try:
            os.close(fd)
        except OSError:
            pass
        return False

    def release(self):
        if self._fd is not None:
            _release_flock(self._fd)
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def yield_if_capture_waiting(self):
        """Release the lease when a still capture is waiting; return True if yielded."""
        if self._fd is not None and capture_request_pending():
            self.release()
            return True
        return False


class JpegStreamParser:
    """Extract complete JPEG frames (SOI..EOI) from a byte stream.

    Works for both raw concatenated JPEG frames (``rpicam-vid --codec mjpeg -o -``)
    and multipart-wrapped streams. Corrupt/oversized data is dropped safely.
    """

    def __init__(self, max_buffer=4 * 1024 * 1024):
        self.max_buffer = int(max_buffer)
        self._buf = bytearray()
        self.dropped_bytes = 0

    def feed(self, chunk):
        if not chunk:
            return []
        self._buf.extend(chunk)
        if len(self._buf) > self.max_buffer * 2:
            self.dropped_bytes += len(self._buf) - self.max_buffer
            del self._buf[: len(self._buf) - self.max_buffer]
        frames = []
        while True:
            start = self._buf.find(b"\xff\xd8")
            if start < 0:
                if self._buf and self._buf[-1] == 0xFF:
                    self._buf[:] = self._buf[-1:]
                else:
                    self._buf.clear()
                break
            if start > 0:
                self.dropped_bytes += start
                del self._buf[:start]
            end = self._buf.find(b"\xff\xd9", 2)
            if end < 0:
                if len(self._buf) > self.max_buffer:
                    self.dropped_bytes += len(self._buf)
                    self._buf.clear()
                break
            frame = bytes(self._buf[: end + 2])
            del self._buf[: end + 2]
            frames.append(frame)
        return frames
