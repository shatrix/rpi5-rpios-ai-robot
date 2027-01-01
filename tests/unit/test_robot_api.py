"""Unit, HTTPS, pairing, streaming, and power tests for the companion API."""

import hashlib
import http.client
import json
import os
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest
import robot_api
import robot_ipc


class FakeUnixServer:
    """Tiny threaded Unix-socket server mimicking robot service handlers."""

    def __init__(self, path, responder):
        self.path = str(path)
        self.responder = responder
        self.requests = []
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(self.path)
        self._sock.listen(5)
        self._sock.settimeout(0.05)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(1.0)
                chunks = []
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    chunks.append(chunk)
                payload = b"".join(chunks).decode("utf-8")
                self.requests.append(payload)
                response = self.responder(payload)
                if not isinstance(response, (str, bytes)):
                    response = json.dumps(response)
                if isinstance(response, str):
                    response = response.encode("utf-8")
                conn.sendall(response)
            except OSError:
                pass
            finally:
                conn.close()

    def close(self):
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)
        try:
            os.unlink(self.path)
        except OSError:
            pass


class FakeStreamSession:
    def __init__(self, profile, frames=None, open_error=None):
        self.profile = profile
        self.frames_list = frames if frames is not None else [
            b"\xff\xd8frame-one\xff\xd9",
            b"\xff\xd8frame-two\xff\xd9",
        ]
        self.open_error = open_error
        self.opened = False
        self.closed = False

    def open(self):
        if self.open_error is not None:
            raise self.open_error
        self.opened = True
        return self

    def frames(self):
        for frame in self.frames_list:
            yield frame

    def close(self):
        self.closed = True


@pytest.fixture
def api_env(tmp_path):
    runtime = tmp_path / "run"
    robot_ipc.ensure_runtime_dirs(str(runtime))
    (runtime / "state.json").write_text(
        json.dumps({
            "version": 1,
            "state": "wake_listening",
            "text": "",
            "question": "",
            "answer": "",
            "event": "",
            "event_ts": 0.0,
            "owner": "chatbot",
            "ts": 123.0,
        }),
        encoding="utf-8",
    )
    (runtime / "motion.json").write_text(
        json.dumps({"version": 1, "action": "stopped", "obstacle": "none", "ts": 123.0}),
        encoding="utf-8",
    )
    (runtime / "volume-status").write_text("42\n", encoding="utf-8")
    camera_dir = runtime / "camera"
    photo = camera_dir / "capture_test.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9")
    (runtime / "latest-photo.jpg").symlink_to(photo)

    token_file = tmp_path / "api.token"
    token_file.write_text("test-token-123\n", encoding="utf-8")
    token_store = tmp_path / "api_tokens.json"
    cert_file = tmp_path / "tls" / "cert.pem"
    key_file = tmp_path / "tls" / "key.pem"
    server_id_file = tmp_path / "tls" / "server_id"
    config_file = tmp_path / "config.ini"
    config_file.write_text(
        f"""
[llm]
backend = llamacpp
[wake_word]
enabled = true
[camera]
enable = true
[diagnostics]
enabled = true
[web_search]
enabled = true
[repeat_command]
enabled = true
[api]
enabled = true
host = 127.0.0.1
port = 0
robot_name = Shatrox Test
token_file = {token_file}
tls_cert_file = {cert_file}
tls_key_file = {key_file}
server_id_file = {server_id_file}
token_store_file = {token_store}
pairing_ttl_seconds = 30
pairing_max_attempts = 3
pairing_rate_limit = 20
pairing_rate_window_seconds = 60
stream_profile = medium
""",
        encoding="utf-8",
    )

    state = {
        "volume_calls": [],
        "diagnostics_calls": [],
        "motor_override": None,
        "motor_fail_stop": False,
        "chatbot_state": "wake_listening",
        "chatbot_fail_power_prep": False,
        "announcements": [],
        "power_actions": [],
    }

    def chatbot_responder(payload):
        if payload == "STATUS":
            return json.dumps({
                "state": state["chatbot_state"],
                "conversation_length": 2,
                "wake_word_enabled": True,
            })
        if payload.startswith("ANNOUNCE:"):
            state["announcements"].append(payload[len("ANNOUNCE:"):].strip())
            return "QUEUED"
        if payload == "POWER_PREP":
            return "FAILED" if state["chatbot_fail_power_prep"] else "OK"
        if payload == "STOP_MOTION":
            return "OK"
        if payload == "TEXT_QUERY: what time is it":
            return "QUEUED"
        if payload.startswith("TEXT_QUERY: busy"):
            return "BUSY: speaking"
        if payload == "CAMERA_CAPTURE":
            return "OK"
        if payload == "RESET":
            return "OK"
        if payload in ("START_RECORDING", "STOP_RECORDING"):
            return "OK"
        return "OK"

    def motor_responder(payload):
        if state["motor_override"] is not None:
            return state["motor_override"]
        try:
            command = json.loads(payload)
        except Exception:
            return {"status": "error", "message": "Invalid JSON"}
        action = command.get("action")
        if action == "stop" and state["motor_fail_stop"]:
            return {"status": "error", "message": "motor error"}
        if action == "get_status":
            return {
                "status": "ok",
                "distance_cm": 88.5,
                "distance_left_cm": 88.5,
                "distance_right_cm": 120.0,
                "obstacle_detected": False,
                "obstacle_left": False,
                "obstacle_right": False,
                "obstacle_behavior": "backup_and_turn",
                "is_moving_forward": False,
                "avoidance_in_progress": False,
                "explore_mode": False,
            }
        return {"status": "ok", "action": action, "async": True}

    chatbot = FakeUnixServer(runtime / "ai-chatbot.sock", chatbot_responder)
    motor = FakeUnixServer(runtime / "shatrox-motor-control.sock", motor_responder)

    def fake_set_volume(percent):
        state["volume_calls"].append(percent)
        return f"Volume set to {percent}%"

    def fake_diagnostics(checks=None, config=None, full_test=False):
        state["diagnostics_calls"].append(
            {"checks": list(checks or []), "config": dict(config or {}), "full_test": bool(full_test)}
        )
        return {
            "ok": True,
            "intents": list(checks or []),
            "full_test": bool(full_test),
            "warnings": [],
            "warnings_count": 0,
            "spoken_text": "All checked.",
            "latency_ms": 1.5,
            "data": {"vitals": {"temp_c": 45.0}},
        }

    def fake_power(action):
        state["power_actions"].append(action)

    ctx = robot_api.ApiContext(
        config_file=str(config_file), runtime_dir=str(runtime), token_file=str(token_file)
    )
    robot_api.ensure_tls_material(ctx)
    ctx.host = "127.0.0.1"
    ctx.port = 0
    api = robot_api.RobotApi(
        ctx,
        set_volume=fake_set_volume,
        get_diagnostics=fake_diagnostics,
        power_runner=fake_power,
    )
    server = robot_api.create_server(ctx=ctx, api=api)
    ctx.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    ssl_ctx = ssl._create_unverified_context()
    base = f"https://127.0.0.1:{ctx.port}"

    def request(method, path, token="test-token-123", body=None, raw_body=None, headers=None):
        req_headers = dict(headers or {})
        if token is not None:
            req_headers["Authorization"] = f"Bearer {token}"
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        elif raw_body is not None:
            data = raw_body
            req_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(base + path, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5, context=ssl_ctx) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                parsed = json.loads(raw.decode("utf-8")) if "application/json" in ctype else raw
                return resp.status, dict(resp.headers), parsed
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            ctype = exc.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "application/json" in ctype else raw
            return exc.code, dict(exc.headers), parsed

    env = SimpleNamespace(
        base=base,
        runtime=runtime,
        token_file=token_file,
        token_store=token_store,
        cert_file=cert_file,
        server_id_file=server_id_file,
        config_file=config_file,
        chatbot=chatbot,
        motor=motor,
        ctx=ctx,
        api=api,
        server=server,
        state=state,
        request=request,
        tmp_path=tmp_path,
        ssl_ctx=ssl_ctx,
    )
    try:
        yield env
    finally:
        api.pairing.shutdown()
        server.shutdown()
        server.server_close()
        chatbot.close()
        motor.close()


def test_tls_material_created_idempotently(api_env):
    cert_bytes = api_env.cert_file.read_bytes()
    server_id = api_env.ctx.server_id()
    fingerprint = api_env.ctx.cert_fingerprint()
    assert len(fingerprint) == 64
    assert server_id
    assert os.stat(api_env.cert_file).st_mode & 0o777 == 0o600
    key_file = api_env.ctx.tls_key_file
    assert os.stat(key_file).st_mode & 0o777 == 0o600
    assert api_env.token_file.read_text(encoding="utf-8").strip() == "test-token-123"

    robot_api.ensure_tls_material(api_env.ctx)
    assert api_env.cert_file.read_bytes() == cert_bytes
    assert api_env.ctx.server_id() == server_id
    assert api_env.ctx.cert_fingerprint() == fingerprint
    assert os.stat(api_env.token_store).st_mode & 0o777 == 0o600


def test_health_is_public_https_and_auth_is_required(api_env):
    status, _, body = api_env.request("GET", "/api/v1/health", token=None)
    assert status == 200
    assert body["status"] == "ok"
    assert body["service"] == "shatrox-api"
    assert body["api_version"] == 1
    assert "test-token-123" not in json.dumps(body)

    status, headers, body = api_env.request("GET", "/api/v1/live", token=None)
    assert status == 401
    assert body["error"] == "unauthorized"
    assert headers.get("WWW-Authenticate") == "Bearer"

    status, _, body = api_env.request("GET", "/api/v1/live", token="wrong-token")
    assert status == 401
    assert body["error"] == "unauthorized"

    # A plain HTTP request cannot talk to the TLS-only server.
    with pytest.raises(Exception):
        urllib.request.urlopen(f"http://127.0.0.1:{api_env.ctx.port}/api/v1/health", timeout=2)


def test_missing_token_configuration_rejects_requests(api_env):
    api_env.token_file.unlink()
    api_env.token_store.write_text('{"version":1,"tokens":{}}', encoding="utf-8")
    status, _, body = api_env.request("GET", "/api/v1/live", token="whatever")
    assert status == 503
    assert body["error"] == "api_token_missing"


def test_disabled_api_returns_503_but_health_reports_disabled(api_env):
    api_env.ctx.enabled = False
    status, _, body = api_env.request("GET", "/api/v1/health", token=None)
    assert status == 200
    assert body["enabled"] is False
    status, _, body = api_env.request("GET", "/api/v1/live")
    assert status == 503
    assert body["error"] == "api_disabled"


def test_info_returns_identity_fingerprint_and_capabilities(api_env):
    status, _, body = api_env.request("GET", "/api/v1/info")
    assert status == 200
    assert body["service"] == "shatrox-api"
    assert body["robot_name"] == "Shatrox Test"
    assert body["backend"] == "llamacpp"
    assert body["certificate_fingerprint"] == api_env.ctx.cert_fingerprint()
    assert len(body["certificate_safety_code"]) == 19
    assert body["certificate_safety_code"].count("-") == 3
    assert body["certificate_safety_code"].replace("-", "") == api_env.ctx.cert_fingerprint()[:16].upper()
    assert body["server_id"] == api_env.ctx.server_id()
    assert body["capabilities"]["pairing"] is True
    assert body["capabilities"]["power"] is True
    assert body["capabilities"]["camera_stream"] is True
    assert set(body["capabilities"]["camera_stream_profiles"]) == {"low", "medium", "high"}
    assert body["features"]["assistant_text"] is True


def test_live_aggregates_state_motion_motor_chatbot_volume_and_camera(api_env):
    status, _, body = api_env.request("GET", "/api/v1/live")
    assert status == 200
    assert body["state"]["state"] == "wake_listening"
    assert body["motion"]["action"] == "stopped"
    assert body["motor"]["ok"] is True
    assert body["motor"]["data"]["distance_left_cm"] == 88.5
    assert body["chatbot"]["ok"] is True
    assert body["chatbot"]["data"]["conversation_length"] == 2
    assert body["volume"]["percent"] == 42
    assert body["camera"]["available"] is True
    assert body["camera"]["size"] == len(b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9")
    assert body["warnings"] == []


def test_live_reports_unavailable_services_without_failing(api_env):
    api_env.motor.close()
    status, _, body = api_env.request("GET", "/api/v1/live")
    assert status == 200
    assert body["motor"]["ok"] is False
    assert body["motor"]["error"] == "service_unavailable"
    assert any("Motor controller" in warning for warning in body["warnings"])


def test_live_warns_on_obstacle(api_env):
    api_env.state["motor_override"] = {
        "status": "ok",
        "distance_left_cm": 10.0,
        "distance_right_cm": 15.0,
        "obstacle_detected": True,
        "obstacle_left": True,
        "obstacle_right": True,
    }
    status, _, body = api_env.request("GET", "/api/v1/live")
    assert status == 200
    assert any("left and right" in warning for warning in body["warnings"])


def test_pairing_flow_issues_hashed_revocable_token(api_env):
    status, _, body = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
    )
    assert status == 200
    assert body["ok"] is True
    assert body["expires_in_seconds"] == 30
    assert body["robot_name"] == "Shatrox Test"
    assert body["safety_code"] == api_env.ctx.safety_code(api_env.ctx.cert_fingerprint())
    assert len(body["safety_code"]) == 19
    assert "code" not in body
    assert api_env.state["announcements"] == [robot_api.PAIRING_PROMPT_START]

    overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert overlay["state"] == "active"
    assert len(overlay["code"]) == 6 and overlay["code"].isdigit()
    assert overlay["robot_name"] == "Shatrox Test"
    assert overlay["safety_code"] == api_env.ctx.safety_code(api_env.ctx.cert_fingerprint())
    qr_file = api_env.runtime / "pairing-qr.png"
    assert qr_file.exists()
    assert qr_file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert os.stat(qr_file).st_mode & 0o777 == 0o600

    status, _, body = api_env.request(
        "POST",
        "/api/v1/pair",
        token=None,
        body={"code": overlay["code"], "device_name": "Test Phone", "device_id": "phone-1"},
    )
    assert status == 200
    token = body["token"]
    assert body["ok"] is True
    assert body["robot_name"] == "Shatrox Test"
    assert body["server_id"] == api_env.ctx.server_id()
    assert api_env.state["announcements"][-1] == robot_api.PAIRING_PROMPT_SUCCESS

    overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert overlay["state"] == "success"
    assert overlay["phone_name"] == "Test Phone"
    assert overlay["code"] == ""
    assert not (api_env.runtime / "pairing-qr.png").exists()

    stored = json.loads(api_env.token_store.read_text(encoding="utf-8"))
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert digest in stored["tokens"]
    assert token not in api_env.token_store.read_text(encoding="utf-8")
    assert stored["tokens"][digest]["device_name"] == "Test Phone"

    status, _, body = api_env.request("GET", "/api/v1/live", token=token)
    assert status == 200
    assert body["state"]["state"] == "wake_listening"

    # A paired phone revokes only its own token.
    status, _, body = api_env.request("POST", "/api/v1/pair/self", token=token, body={})
    assert status == 200
    assert body["ok"] is True
    status, _, body = api_env.request("GET", "/api/v1/live", token=token)
    assert status == 401
    status, _, _ = api_env.request("GET", "/api/v1/live", token="test-token-123")
    assert status == 200
    status, _, body = api_env.request("POST", "/api/v1/pair/self", token="test-token-123", body={})
    assert status == 400
    assert body["error"] == "cannot_revoke_bootstrap"


def test_pairing_rejects_busy_robot_bad_codes_limit_and_expiry(api_env):
    api_env.state["chatbot_state"] = "speaking"
    status, _, body = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
    )
    assert status == 409
    assert body["error"] == "robot_busy"
    assert not (api_env.runtime / "pairing.json").exists() or json.loads(
        (api_env.runtime / "pairing.json").read_text(encoding="utf-8")
    )["state"] == "idle"

    api_env.state["chatbot_state"] = "wake_listening"
    status, _, _ = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
    )
    assert status == 200
    overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert overlay["state"] == "active"

    wrong_code = "000000" if overlay["code"] != "000000" else "111111"
    status, _, body = api_env.request(
        "POST", "/api/v1/pair", token=None, body={"code": wrong_code}
    )
    assert status == 400
    assert body["error"] == "invalid_code"
    assert "2 attempts left" in body["message"]

    status, _, _ = api_env.request("POST", "/api/v1/pair", token=None, body={"code": "abcdef"})
    assert status == 400
    status, _, body = api_env.request("POST", "/api/v1/pair", token=None, body={"code": wrong_code})
    assert status == 429
    assert body["error"] == "pairing_failed"
    # Three wrong attempts lock and clear the pairing window.
    locked_overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert locked_overlay["state"] == "error"
    assert locked_overlay["code"] == ""
    assert api_env.state["announcements"][-1] == robot_api.PAIRING_PROMPT_FAILED
    status, _, body = api_env.request(
        "POST", "/api/v1/pair", token=None, body={"code": overlay["code"]}
    )
    assert status in (409, 429)

    # Expired window returns 410 and speaks the timeout line.
    api_env.state["announcements"].clear()
    status, _, _ = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
    )
    assert status == 200
    overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    api_env.api.pairing._expires_mono = api_env.api.pairing._mono_clock() - 1.0
    status, _, body = api_env.request(
        "POST", "/api/v1/pair", token=None, body={"code": overlay["code"]}
    )
    assert status == 410
    assert body["error"] == "pairing_expired"
    assert robot_api.PAIRING_PROMPT_TIMEOUT in api_env.state["announcements"]


def test_pairing_rate_limit(api_env):
    api_env.ctx.pairing_rate_limit = 2
    for _ in range(2):
        status, _, _ = api_env.request(
            "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
        )
        assert status == 200
        api_env.api.pairing.cancel_pairing()
    status, _, body = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
    )
    assert status == 429
    assert body["error"] == "pairing_rate_limited"


def test_pairing_rejects_overlapping_request_and_shutdown_clears_overlay(api_env):
    status, _, _ = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Phone A"}
    )
    assert status == 200
    first_overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert first_overlay["state"] == "active"

    # Second overlapping pairing request must be rejected with 409 without overwriting code
    status, _, body = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Phone B"}
    )
    assert status == 409
    assert body["error"] == "pairing_already_active"
    still_overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert still_overlay["code"] == first_overlay["code"]

    # Server shutdown clears active pairing overlay so QML face is not left stuck
    api_env.api.pairing.shutdown()
    cleared = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert cleared["state"] == "idle"
    assert cleared["code"] == ""


def test_stalled_tls_client_does_not_block_health_or_emergency_stop(api_env):
    stalled = socket.create_connection(("127.0.0.1", api_env.ctx.port), timeout=2)
    try:
        # Send nothing so TLS handshake remains incomplete on this connection.
        t0 = time.monotonic()
        status, _, body = api_env.request("GET", "/api/v1/health", token=None)
        assert status == 200 and body["status"] == "ok"
        status, _, stop_body = api_env.request("POST", "/api/v1/control/stop", body={})
        assert status == 200 and stop_body["ok"] is True
        assert time.monotonic() - t0 < 2.0
    finally:
        stalled.close()


def test_revoked_token_terminates_active_sse_and_mjpeg_streams(api_env, monkeypatch):
    monkeypatch.setattr(robot_api, "STREAM_AUTH_RECHECK_SECONDS", 0.05)

    # Pair a real device token
    status, _, _ = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Stream Phone"}
    )
    assert status == 200
    code = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))["code"]
    status, _, paired = api_env.request(
        "POST", "/api/v1/pair", token=None, body={"code": code, "device_name": "Stream Phone"}
    )
    assert status == 200
    dev_token = paired["token"]
    lock_file = api_env.tmp_path / "api_tokens.json.lock"
    assert lock_file.exists()
    assert os.stat(lock_file).st_mode & 0o777 == 0o600

    # Open an SSE stream with the paired token, read first event, then revoke all tokens
    conn = http.client.HTTPSConnection(
        "127.0.0.1", api_env.ctx.port, context=api_env.ssl_ctx, timeout=4
    )
    try:
        conn.request("GET", "/api/v1/events", headers={"Authorization": f"Bearer {dev_token}"})
        resp = conn.getresponse()
        assert resp.status == 200
        # Read until first data line
        for _ in range(10):
            line = resp.fp.readline().decode("utf-8").strip()
            if line.startswith("data: "):
                break
        api_env.api.pairing.revoke_all_tokens()
        # Stream should close promptly after auth recheck
        deadline = time.monotonic() + 3.0
        closed = False
        while time.monotonic() < deadline:
            chunk = resp.fp.readline()
            if not chunk:
                closed = True
                break
        assert closed is True
    finally:
        conn.close()


def test_transfer_encoding_rejected_and_power_pending_blocks_motion(api_env):
    sock = socket.create_connection(("127.0.0.1", api_env.ctx.port), timeout=3)
    try:
        wrapped = api_env.ssl_ctx.wrap_socket(sock, server_hostname="127.0.0.1")
        raw_req = (
            "POST /api/v1/control/motion HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            "Authorization: Bearer test-token-123\r\n"
            "Transfer-Encoding: chunked\r\n\r\n"
            "0\r\n\r\n"
        ).encode("ascii")
        wrapped.sendall(raw_req)
        wrapped.settimeout(2.0)
        chunks = []
        while True:
            try:
                chunk = wrapped.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            chunks.append(chunk)
        response = b"".join(chunks).decode("utf-8", "replace")
        assert "501" in response.splitlines()[0]
        assert "unsupported_transfer_encoding" in response
    finally:
        sock.close()

    # Power pending blocks new motion/explore commands
    status, _, _ = api_env.request(
        "POST", "/api/v1/system/power", body={"action": "shutdown", "confirm": "SHUTDOWN"}
    )
    assert status == 202
    status, _, body = api_env.request(
        "POST", "/api/v1/control/motion", body={"action": "move_forward", "duration": 1.0}
    )
    assert status == 409 and body["error"] == "power_pending"
    status, _, body = api_env.request(
        "POST", "/api/v1/control/explore", body={"enabled": True}
    )
    assert status == 409 and body["error"] == "power_pending"


def test_pairing_announce_failure_cancels_window(api_env):
    api_env.state["chatbot_state"] = "wake_listening"
    original = api_env.chatbot.responder

    def failing_announce(payload):
        if payload.startswith("ANNOUNCE:"):
            return "FAILED"
        return original(payload)

    api_env.chatbot.responder = failing_announce
    status, _, body = api_env.request(
        "POST", "/api/v1/pair/request", token=None, body={"device_name": "Test Phone"}
    )
    assert status == 503
    assert body["error"] == "announce_failed"
    overlay = json.loads((api_env.runtime / "pairing.json").read_text(encoding="utf-8"))
    assert overlay["state"] == "idle"


def test_events_sse_streams_snapshot_and_requires_auth(api_env):
    conn = http.client.HTTPSConnection(
        "127.0.0.1", api_env.ctx.port, context=api_env.ssl_ctx, timeout=5
    )
    conn.request("GET", "/api/v1/events", headers={"Authorization": "Bearer test-token-123"})
    resp = conn.getresponse()
    assert resp.status == 200
    assert "text/event-stream" in resp.getheader("Content-Type", "")
    event = None
    data = None
    for _ in range(30):
        line = resp.fp.readline().decode("utf-8").strip()
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            data = json.loads(line[6:])
            break
    assert event == "snapshot"
    assert data["state"]["state"] == "wake_listening"
    conn.close()

    status, _, body = api_env.request("GET", "/api/v1/events", token=None)
    assert status == 401
    assert body["error"] == "unauthorized"


def test_camera_stream_multipart_and_errors(api_env):
    session = FakeStreamSession("low")
    api_env.api.camera_stream_factory = lambda profile: session
    conn = http.client.HTTPSConnection(
        "127.0.0.1", api_env.ctx.port, context=api_env.ssl_ctx, timeout=5
    )
    conn.request(
        "GET",
        "/api/v1/camera/stream?profile=low",
        headers={"Authorization": "Bearer test-token-123"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    assert "multipart/x-mixed-replace" in resp.getheader("Content-Type", "")
    body = resp.read()
    assert b"--shatroxframe\r\n" in body
    assert b"\xff\xd8frame-one\xff\xd9" in body
    assert b"\xff\xd8frame-two\xff\xd9" in body
    assert session.opened is True
    assert session.closed is True
    conn.close()

    status, _, body = api_env.request("GET", "/api/v1/camera/stream?profile=bogus")
    assert status == 400
    assert body["error"] == "invalid_profile"

    busy = FakeStreamSession("low", open_error=robot_api.ApiError(409, "camera_busy", "busy"))
    api_env.api.camera_stream_factory = lambda profile: busy
    status, _, body = api_env.request("GET", "/api/v1/camera/stream?profile=low")
    assert status == 409
    assert body["error"] == "camera_busy"


def test_motion_command_forwards_validated_payload(api_env):
    status, _, body = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "move_forward", "speed": 70, "duration": 2.5},
    )
    assert status == 200
    assert body["ok"] is True
    assert body["message"] == "Moving forward."
    sent = json.loads(api_env.motor.requests[-1])
    assert sent == {"action": "move_forward", "speed": 70, "duration": 2.5}

    status, _, _ = api_env.request(
        "POST", "/api/v1/control/motion", body={"action": "turn_left", "speed": 80}
    )
    assert status == 200
    sent = json.loads(api_env.motor.requests[-1])
    assert sent == {"action": "turn_left", "speed": 80, "angle": 90.0}


def test_motion_validation_rejects_bad_requests(api_env):
    cases = [
        {"action": "fly"},
        {"action": "move_forward", "speed": True},
        {"action": "move_forward", "speed": 120},
        {"action": "move_forward", "duration": 99},
        {"action": "turn_right", "angle": 1},
        {"speed": 50},
        {},
    ]
    before = len(api_env.motor.requests)
    for payload in cases:
        status, _, body = api_env.request("POST", "/api/v1/control/motion", body=payload)
        assert status == 400, payload
        assert body["ok"] is False
        assert body["error"] in ("invalid_request", "invalid_action")
    assert len(api_env.motor.requests) == before


def test_blocked_motion_returns_ok_false(api_env):
    api_env.state["motor_override"] = {"status": "blocked", "action": "move_forward"}
    status, _, body = api_env.request(
        "POST", "/api/v1/control/motion", body={"action": "move_forward", "duration": 1}
    )
    assert status == 200
    assert body["ok"] is False
    assert "obstacle" in body["message"].lower()


def test_info_advertises_twist_drive_and_control_motion_forwards_twist(api_env):
    status, _, info = api_env.request("GET", "/api/v1/info")
    assert status == 200
    assert info["capabilities"]["twist_drive"] is True

    status, _, body = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "drive_twist", "linear": 0.72, "angular": -0.35, "ttl": 0.55},
    )
    assert status == 200
    assert body["ok"] is True
    forwarded = json.loads(api_env.motor.requests[-1])
    assert forwarded == {
        "action": "drive_twist",
        "linear": 0.72,
        "angular": -0.35,
        "ttl": 0.55,
    }

    # Out-of-range linear or angular rejected with HTTP 400
    status, _, _ = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "drive_twist", "linear": 1.5, "angular": 0.0},
    )
    assert status == 400
    status, _, _ = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "drive_twist", "linear": 0.0, "angular": -1.2},
    )
    assert status == 400


def test_stop_sends_stop_motion_and_motor_stop(api_env):
    status, _, body = api_env.request("POST", "/api/v1/control/stop", body={})
    assert status == 200
    assert body["ok"] is True
    assert body["result"]["chatbot"] == "OK"
    assert body["result"]["motor"]["status"] == "ok"
    assert "STOP_MOTION" in api_env.chatbot.requests
    assert any(json.loads(item).get("action") == "stop" for item in api_env.motor.requests)


def test_explore_volume_and_obstacle_behavior(api_env):
    status, _, body = api_env.request(
        "POST", "/api/v1/control/explore", body={"enabled": True}
    )
    assert status == 200 and body["ok"] is True
    assert json.loads(api_env.motor.requests[-1]) == {"action": "explore_start"}

    api_env.state["motor_override"] = {"status": "blocked", "message": "obstacle ahead"}
    status, _, body = api_env.request(
        "POST", "/api/v1/control/explore", body={"enabled": True}
    )
    assert status == 200 and body["ok"] is False
    assert "obstacle ahead" in body["message"]

    api_env.state["motor_override"] = None
    status, _, _ = api_env.request(
        "POST", "/api/v1/control/explore", body={"enabled": False}
    )
    assert status == 200
    assert json.loads(api_env.motor.requests[-1]) == {"action": "explore_stop"}

    status, _, _ = api_env.request(
        "POST", "/api/v1/control/obstacle-behavior", body={"behavior": "backup"}
    )
    assert status == 200
    assert json.loads(api_env.motor.requests[-1]) == {
        "action": "set_obstacle_behavior",
        "behavior": "backup",
    }
    status, _, body = api_env.request(
        "POST", "/api/v1/control/obstacle-behavior", body={"behavior": "spin"}
    )
    assert status == 400
    assert body["error"] == "invalid_behavior"

    status, _, body = api_env.request("POST", "/api/v1/control/volume", body={"percent": 42.6})
    assert status == 200 and body["ok"] is True
    assert body["message"] == "Volume set to 43%"
    assert api_env.state["volume_calls"] == [43]
    status, _, _ = api_env.request("POST", "/api/v1/control/volume", body={"percent": 101})
    assert status == 400


def test_assistant_camera_reset_listen_commands(api_env):
    status, _, body = api_env.request(
        "POST", "/api/v1/control/assistant", body={"text": "what time is it"}
    )
    assert status == 200 and body["ok"] is True
    assert "TEXT_QUERY: what time is it" in api_env.chatbot.requests

    status, _, body = api_env.request(
        "POST", "/api/v1/control/assistant", body={"text": "busy please"}
    )
    assert status == 200 and body["ok"] is False
    assert body["message"] == "BUSY: speaking"
    status, _, _ = api_env.request(
        "POST", "/api/v1/control/assistant", body={"text": " "}
    )
    assert status == 400

    status, _, body = api_env.request("GET", "/api/v1/camera/latest")
    assert status == 200 and body == b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9"

    status, _, body = api_env.request("POST", "/api/v1/control/camera", body={})
    assert status == 200 and body["ok"] is True
    assert "CAMERA_CAPTURE" in api_env.chatbot.requests

    status, _, body = api_env.request("POST", "/api/v1/control/reset", body={})
    assert status == 200 and body["ok"] is True
    assert "RESET" in api_env.chatbot.requests

    status, _, body = api_env.request("POST", "/api/v1/control/listen", body={"action": "start"})
    assert status == 200 and body["ok"] is True
    status, _, _ = api_env.request("POST", "/api/v1/control/listen", body={"action": "pause"})
    assert status == 400

    # Symlinks escaping the camera directory are never served.
    outside = api_env.tmp_path / "outside.jpg"
    outside.write_bytes(b"\xff\xd8secret\xff\xd9")
    link = api_env.runtime / "latest-photo.jpg"
    link.unlink()
    link.symlink_to(outside)
    status, _, body = api_env.request("GET", "/api/v1/camera/latest")
    assert status == 404
    assert body["error"] == "no_photo"


def test_power_shutdown_reboot_confirmation_and_prep(api_env):
    status, _, body = api_env.request(
        "POST",
        "/api/v1/system/power",
        body={"action": "shutdown", "confirm": "shutdown"},
    )
    assert status == 400
    assert body["error"] == "confirmation_required"
    assert api_env.state["power_actions"] == []

    status, _, body = api_env.request(
        "POST",
        "/api/v1/system/power",
        body={"action": "shutdown", "confirm": "SHUTDOWN"},
    )
    assert status == 202
    assert body["ok"] is True
    assert body["message"] == "Shutting down in 3 seconds."
    assert api_env.state["power_actions"] == ["shutdown"]
    assert "POWER_PREP" in api_env.chatbot.requests
    assert any(json.loads(item).get("action") == "stop" for item in api_env.motor.requests)

    status, _, body = api_env.request(
        "POST",
        "/api/v1/system/power",
        body={"action": "reboot", "confirm": "REBOOT"},
    )
    assert status == 409
    assert body["error"] == "power_pending"


def test_power_reboot_and_prep_failure(api_env):
    status, _, body = api_env.request(
        "POST",
        "/api/v1/system/power",
        body={"action": "reboot", "confirm": "REBOOT"},
    )
    assert status == 202
    assert body["message"] == "Rebooting in 3 seconds."
    assert api_env.state["power_actions"] == ["reboot"]


def test_power_prep_failure_blocks_and_allows_retry(api_env):
    api_env.state["chatbot_fail_power_prep"] = True
    api_env.state["motor_fail_stop"] = True
    status, _, body = api_env.request(
        "POST",
        "/api/v1/system/power",
        body={"action": "shutdown", "confirm": "SHUTDOWN"},
    )
    assert status == 503
    assert body["error"] == "power_prep_failed"
    assert api_env.state["power_actions"] == []
    assert api_env.api._power_pending is False

    api_env.state["chatbot_fail_power_prep"] = False
    api_env.state["motor_fail_stop"] = False
    status, _, _ = api_env.request(
        "POST",
        "/api/v1/system/power",
        body={"action": "shutdown", "confirm": "SHUTDOWN"},
    )
    assert status == 202


def test_diagnostics_uses_pulse_collectors_and_validates_checks(api_env):
    status, _, body = api_env.request("GET", "/api/v1/diagnostics?checks=vitals,storage")
    assert status == 200
    assert body["data"]["vitals"]["temp_c"] == 45.0
    call = api_env.state["diagnostics_calls"][-1]
    assert call["checks"] == ["vitals", "storage"]
    assert call["full_test"] is False

    status, _, _ = api_env.request("GET", "/api/v1/diagnostics")
    assert status == 200
    assert api_env.state["diagnostics_calls"][-1]["checks"] == list(robot_api.DIAGNOSTIC_CHECKS)

    status, _, body = api_env.request("GET", "/api/v1/diagnostics?checks=vitals,bogus")
    assert status == 400
    assert body["error"] == "invalid_checks"

    status, _, body = api_env.request("POST", "/api/v1/diagnostics/full", body={})
    assert status == 200
    assert body["full_test"] is True
    call = api_env.state["diagnostics_calls"][-1]
    assert call["full_test"] is True


def test_http_error_handling_unknown_paths_and_bad_json(api_env):
    status, _, body = api_env.request("GET", "/api/v1/nope")
    assert status == 404
    assert body["error"] == "not_found"

    status, _, body = api_env.request("PUT", "/api/v1/live", body={})
    assert status == 405
    assert body["error"] == "method_not_allowed"

    status, _, body = api_env.request(
        "POST", "/api/v1/control/motion", raw_body=b"{not json"
    )
    assert status == 400
    assert body["error"] == "invalid_json"

    status, _, body = api_env.request(
        "POST", "/api/v1/control/motion", raw_body=b"[1,2,3]"
    )
    assert status == 400
    assert body["error"] == "invalid_json"

    sock = socket.create_connection(("127.0.0.1", api_env.ctx.port), timeout=3)
    try:
        wrapped = api_env.ssl_ctx.wrap_socket(sock, server_hostname="127.0.0.1")
        request = (
            "POST /api/v1/control/motion HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            "Authorization: Bearer test-token-123\r\n"
            f"Content-Length: {robot_api.MAX_BODY_BYTES + 1}\r\n"
            "Connection: close\r\n\r\n"
        ).encode("ascii")
        wrapped.sendall(request)
        wrapped.settimeout(2.0)
        chunks = []
        while True:
            try:
                chunk = wrapped.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            chunks.append(chunk)
        response = b"".join(chunks).decode("utf-8", "replace")
        assert "413" in response.splitlines()[0]
        assert "payload_too_large" in response
    finally:
        sock.close()


def test_load_api_config_defaults_and_overrides(tmp_path):
    missing = tmp_path / "missing.ini"
    loaded = robot_api.load_api_config(str(missing))
    assert loaded["enabled"] is True
    assert loaded["host"] == "0.0.0.0"
    assert loaded["port"] == 8081
    assert loaded["token_file"] == "/etc/ai-chatbot/api.token"
    assert loaded["tls_cert_file"].endswith("api-tls/cert.pem")
    assert loaded["pairing_ttl_seconds"] == 120
    assert loaded["stream_profile"] == "medium"
    assert loaded["info"]["camera_rotation_180"] is False

    cfg = tmp_path / "custom.ini"
    cfg.write_text(
        """
[api]
enabled = false
host = 127.0.0.1
port = 99999
token_file = /tmp/custom.token
pairing_ttl_seconds = 999
pairing_max_attempts = 99
stream_profile = fast
[llm]
backend = ollama
[ollama]
text_model = demo-model
[camera]
rotation_180 = true
""",
        encoding="utf-8",
    )
    loaded = robot_api.load_api_config(str(cfg))
    assert loaded["enabled"] is False
    assert loaded["host"] == "127.0.0.1"
    assert loaded["port"] == 65535
    assert loaded["token_file"] == "/tmp/custom.token"
    assert loaded["pairing_ttl_seconds"] == 600
    assert loaded["pairing_max_attempts"] == 20
    assert loaded["stream_profile"] == "medium"
    assert loaded["info"]["backend"] == "ollama"
    assert loaded["info"]["model"] == "demo-model"
    assert loaded["info"]["camera_rotation_180"] is True


def test_mdns_advertiser_properties_and_lifecycle(api_env, monkeypatch):
    advertiser = robot_api.MdnsAdvertiser(api_env.ctx)
    assert advertiser.service_name().startswith("Shatrox-Test-")
    props = advertiser.properties()
    assert props["api"] == "1"
    assert props["id"] == api_env.ctx.server_id()
    assert props["fp"] == api_env.ctx.cert_fingerprint()
    assert props["tls"] == "1"

    calls = {}

    class FakeServiceInfo:
        def __init__(self, type_, name, **kwargs):
            self.type_ = type_
            self.name = name
            self.kwargs = kwargs

    class FakeZeroconf:
        def register_service(self, info):
            calls["registered"] = info

        def unregister_service(self, info):
            calls["unregistered"] = info

        def close(self):
            calls["closed"] = True

    fake_module = SimpleNamespace(ServiceInfo=FakeServiceInfo, Zeroconf=FakeZeroconf)
    monkeypatch.setitem(sys.modules, "zeroconf", fake_module)
    assert advertiser.start() is True
    assert calls["registered"].type_ == "_shatrox._tcp.local."
    assert calls["registered"].kwargs["port"] == api_env.ctx.port
    assert calls["registered"].kwargs["properties"]["fp"] == api_env.ctx.cert_fingerprint()
    advertiser.stop()
    assert calls["closed"] is True


def test_mdns_advertiser_rebinds_when_primary_ip_changes(api_env, monkeypatch):
    current_ip = ["192.0.2.10"]
    monkeypatch.setattr(robot_api, "_primary_ipv4", lambda: current_ip[0])

    instances = []

    class FakeServiceInfo:
        def __init__(self, type_, name, **kwargs):
            self.type_ = type_
            self.name = name
            self.kwargs = kwargs

    class FakeZeroconf:
        def __init__(self):
            self.registered = []
            self.unregistered = []
            self.closed = False
            instances.append(self)

        def register_service(self, info):
            self.registered.append(info)

        def unregister_service(self, info):
            self.unregistered.append(info)

        def close(self):
            self.closed = True

    fake_module = SimpleNamespace(ServiceInfo=FakeServiceInfo, Zeroconf=FakeZeroconf)
    monkeypatch.setitem(sys.modules, "zeroconf", fake_module)

    advertiser = robot_api.MdnsAdvertiser(api_env.ctx, poll_interval=0.05)
    assert advertiser.start() is True
    try:
        assert len(instances) == 1
        assert instances[0].registered[0].kwargs["addresses"] == [socket.inet_aton("192.0.2.10")]

        # Simulate roaming from home Wi-Fi to phone hotspot
        current_ip[0] = "192.0.2.55"
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and len(instances) < 2:
            time.sleep(0.02)
        assert len(instances) == 2
        assert instances[0].closed is True
        assert instances[1].registered[0].kwargs["addresses"] == [socket.inet_aton("192.0.2.55")]
    finally:
        advertiser.stop()
    assert instances[-1].closed is True


def test_control_motion_hold_drive_forwards_deadman_ttl(api_env):
    status, _, info = api_env.request("GET", "/api/v1/info")
    assert status == 200
    assert info["capabilities"]["hold_drive"] is True

    status, _, body = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "move_forward", "speed": 75, "hold": True, "ttl": 0.55},
    )
    assert status == 200
    assert body["ok"] is True
    last_cmd = json.loads(api_env.motor.requests[-1])
    assert last_cmd == {
        "action": "hold_drive",
        "direction": "move_forward",
        "speed": 75,
        "ttl": 0.55,
    }

    # Silent hold release stop hits motor controller directly without chatbot TTS
    chatbot_before = len(api_env.chatbot.requests)
    status, _, body = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "stop", "hold": True},
    )
    assert status == 200
    assert body["ok"] is True
    assert json.loads(api_env.motor.requests[-1]) == {"action": "stop"}
    assert len(api_env.chatbot.requests) == chatbot_before

    # Out-of-range TTL is rejected
    status, _, body = api_env.request(
        "POST",
        "/api/v1/control/motion",
        body={"action": "move_forward", "speed": 75, "hold": True, "ttl": 5.0},
    )
    assert status == 400
