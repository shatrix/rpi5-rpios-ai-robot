"""Tests for cross-process camera arbitration, MJPEG parsing, and stream sessions."""

import sys
import threading
import time

import camera_lease
import robot_api


def test_jpeg_stream_parser_extracts_frames_and_drops_noise():
    parser = camera_lease.JpegStreamParser(max_buffer=1024)
    frame1 = b"\xff\xd8" + b"A" * 20 + b"\xff\xd9"
    frame2 = b"\xff\xd8" + b"B" * 30 + b"\xff\xd9"
    data = b"junk" + frame1 + b"\r\n--boundary\r\n" + frame2 + b"tail"
    frames = []
    for idx in range(0, len(data), 7):
        frames.extend(parser.feed(data[idx : idx + 7]))
    assert frames == [frame1, frame2]
    assert parser.dropped_bytes > 0

    # Oversized partial frame is discarded instead of growing unbounded.
    parser = camera_lease.JpegStreamParser(max_buffer=64)
    assert parser.feed(b"\xff\xd8" + b"x" * 200) == []
    repaired = parser.feed(b"\xff\xd9\xff\xd8ok\xff\xd9")
    assert repaired == [b"\xff\xd8ok\xff\xd9"]


def test_capture_request_expires_when_stale(isolated_runtime):
    camera_lease._write_capture_request()
    assert camera_lease.capture_request_pending() is True
    camera_lease._remove_capture_request()
    assert camera_lease.capture_request_pending() is False

    camera_lease._write_capture_request()
    old = time.time() - camera_lease.MAX_CAPTURE_REQUEST_AGE - 5
    import os

    marker = camera_lease._path(camera_lease.CAPTURE_REQUEST_NAME)
    os.utime(marker, (old, old))
    assert camera_lease.capture_request_pending() is False
    assert not os.path.exists(marker)

    # Stale request left behind by a dead/crashed capture process clears immediately
    with open(marker, "w", encoding="ascii") as handle:
        handle.write(f"999999 {time.time():.3f} locked\n")
    assert camera_lease.capture_request_pending() is False
    assert not os.path.exists(marker)

    # Request marked 'locked' when capture.lock is unheld clears immediately
    camera_lease._write_capture_request(locked=True)
    assert camera_lease.capture_request_pending() is False
    assert not os.path.exists(marker)


def test_stream_lease_yields_to_capture_request(isolated_runtime):
    lease = camera_lease.CameraStreamLease(timeout=0.5)
    assert lease.acquire() is True
    result = {}

    def capture():
        with camera_lease.camera_capture_slot(timeout=2.0, wait_for_stream=2.0) as ok:
            result["ok"] = ok

    thread = threading.Thread(target=capture)
    thread.start()
    deadline = time.time() + 1.0
    while time.time() < deadline and not camera_lease.capture_request_pending():
        time.sleep(0.01)
    assert camera_lease.capture_request_pending()
    lease.release()
    thread.join(timeout=3.0)
    assert result.get("ok") is True
    assert camera_lease.capture_request_pending() is False
    assert lease.active is False


def test_capture_slot_blocks_stream_until_done(isolated_runtime):
    with camera_lease.camera_capture_slot(timeout=1.0, wait_for_stream=1.0) as ok:
        assert ok is True
        assert camera_lease.capture_request_pending() is True
        other = camera_lease.CameraStreamLease(timeout=0.1)
        assert other.acquire() is False
    assert camera_lease.capture_request_pending() is False
    other = camera_lease.CameraStreamLease(timeout=0.2)
    assert other.acquire() is True
    other.release()


def test_camera_stream_session_emits_frames_and_releases_lease(isolated_runtime, tmp_path):
    ctx = robot_api.ApiContext(runtime_dir=str(tmp_path / "unused"))
    script = (
        "import sys, time;"
        "d=b'\\xff\\xd8frame-one\\xff\\xd9\\xff\\xd8frame-two\\xff\\xd9';"
        "sys.stdout.buffer.write(d);"
        "sys.stdout.buffer.flush();"
        "time.sleep(5)"
    )
    session = robot_api.CameraStreamSession(
        ctx, "low", command=[sys.executable, "-c", script]
    )
    session.open()
    gen = session.frames()
    assert next(gen) == b"\xff\xd8frame-one\xff\xd9"
    assert next(gen) == b"\xff\xd8frame-two\xff\xd9"
    session.close()
    assert session.lease.active is False


def test_camera_stream_session_stops_when_capture_waits(isolated_runtime, tmp_path):
    ctx = robot_api.ApiContext(runtime_dir=str(tmp_path / "unused"))
    script = (
        "import sys, time;"
        "f=b'\\xff\\xd8x\\xff\\xd9';"
        "sys.stdout.buffer.write(f); sys.stdout.buffer.flush();"
        "\nwhile True:\n"
        "    time.sleep(0.05)\n"
        "    sys.stdout.buffer.write(f); sys.stdout.buffer.flush()"
    )
    session = robot_api.CameraStreamSession(
        ctx, "low", command=[sys.executable, "-c", script]
    )
    session.open()
    gen = session.frames()
    assert next(gen) == b"\xff\xd8x\xff\xd9"
    camera_lease._write_capture_request()
    try:
        try:
            next(gen)
            raise AssertionError("stream should stop when capture requests camera")
        except StopIteration:
            pass
        assert session.lease.active is False
        assert session.proc is None
    finally:
        camera_lease._remove_capture_request()
        session.close()


def test_camera_capture_slot_honors_cancel_event_when_blocked(isolated_runtime):
    lease = camera_lease.CameraStreamLease(timeout=0.5)
    assert lease.acquire() is True
    cancel = threading.Event()
    result = {}

    def _try_capture():
        with camera_lease.camera_capture_slot(
            timeout=5.0, wait_for_stream=5.0, cancel_event=cancel
        ) as ok:
            result["ok"] = ok

    try:
        t0 = time.monotonic()
        t = threading.Thread(target=_try_capture, daemon=True)
        t.start()
        time.sleep(0.05)
        cancel.set()
        t.join(timeout=1.5)
        assert not t.is_alive()
        assert result.get("ok") is False
        assert time.monotonic() - t0 < 1.0
    finally:
        lease.release()


def test_stale_capture_request_preserved_while_new_capture_holds_lock(isolated_runtime):
    import fcntl
    import os

    camera_lease._write_capture_request()
    marker = camera_lease._path(camera_lease.CAPTURE_REQUEST_NAME)
    old = time.time() - camera_lease.MAX_CAPTURE_REQUEST_AGE - 5
    os.utime(marker, (old, old))

    lock_path = camera_lease._path(camera_lease.CAPTURE_LOCK_NAME)
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Stream must keep yielding while a fresh capture owns the capture lock.
        assert camera_lease.capture_request_pending() is True
        assert os.path.exists(marker)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)
    # Once the lock is released, the unchanged stale file can be cleaned up safely.
    assert camera_lease.capture_request_pending() is False
    assert not os.path.exists(marker)
