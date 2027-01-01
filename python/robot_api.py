#!/usr/bin/env python3
"""Shatrox Robot remote control, pairing, diagnostics, and camera HTTP API.

This service exposes a token-authenticated HTTPS JSON API on the local network
for the Shatrox Android companion app. It wraps the existing local Unix
sockets, runtime IPC JSON files, read-only Pulse diagnostics collectors, and
camera capture paths without introducing external cloud dependencies.

Security model:
- HTTPS only (TLS certificate generated once on the Pi, pinned by the app).
- Unauthenticated endpoints are limited to ``GET /api/v1/health``,
  ``POST /api/v1/pair/request`` (rate-limited screen/speech trigger), and
  ``POST /api/v1/pair`` (one-time 6-digit code exchange).
- Every other endpoint requires ``Authorization: Bearer <token>`` where the
  token is either a hashed per-device token issued through pairing or the
  bootstrap token in ``[api] token_file``.
- Access logs never include tokens, pairing codes, query strings, or request
  bodies. Bodies are bounded and validated; no shell/arbitrary file access is
  exposed.
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import fcntl
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import select
import shutil
import signal
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import camera_lease
import robot_ipc

try:
    import camera_hub
except ImportError:
    camera_hub = None
import system_diagnostics
import system_tools

API_VERSION = 1
SERVICE_NAME = "shatrox-api"
SERVICE_VERSION = "1.1.0"
DEFAULT_CONFIG_FILE = "/etc/ai-chatbot/config.ini"
DEFAULT_TOKEN_FILE = "/etc/ai-chatbot/api.token"
DEFAULT_CERT_FILE = "/etc/ai-chatbot/api-tls/cert.pem"
DEFAULT_KEY_FILE = "/etc/ai-chatbot/api-tls/key.pem"
DEFAULT_SERVER_ID_FILE = "/etc/ai-chatbot/api-tls/server_id"
DEFAULT_TOKEN_STORE_FILE = "/etc/ai-chatbot/api_tokens.json"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8081
DEFAULT_ROBOT_NAME = "Shatrox"
DEFAULT_PAIRING_TTL = 120
DEFAULT_PAIRING_MAX_ATTEMPTS = 5
DEFAULT_PAIRING_RATE_LIMIT = 6
DEFAULT_PAIRING_RATE_WINDOW = 60.0
MAX_BODY_BYTES = 16384
MAX_SOCKET_RESPONSE_BYTES = 65536
MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_ASSISTANT_CHARS = 500
MAX_PAIRING_ATTEMPTS = 20
MAX_CONCURRENT_CONNECTIONS = 32
MAX_SSE_CLIENTS = 8
TLS_HANDSHAKE_TIMEOUT = 10.0
BODY_READ_TIMEOUT = 10.0
STREAM_AUTH_RECHECK_SECONDS = 2.0
STREAM_WRITE_TIMEOUT = 2.0
DIAGNOSTIC_CHECKS = ("vitals", "storage", "network", "ip", "devices", "system_info")
MOTION_ACTIONS = ("move_forward", "move_backward", "turn_left", "turn_right")
OBSTACLE_BEHAVIORS = ("stop_only", "backup", "backup_and_turn")
ALLOWED_PHOTO_SUFFIXES = (".jpg", ".jpeg")
POWER_ACTIONS = ("shutdown", "reboot")
PAIRING_PROMPT_START = (
    "Pairing mode. Scan the QR code on my screen or enter the six digit code in the app."
)
PAIRING_PROMPT_SUCCESS = "Your phone is now paired."
PAIRING_PROMPT_TIMEOUT = "Pairing timed out."
PAIRING_PROMPT_FAILED = "Pairing failed."
STREAM_PROFILES = {
    "low": {"width": 320, "height": 240, "fps": 5, "quality": 45},
    "medium": {"width": 480, "height": 360, "fps": 8, "quality": 55},
    "high": {"width": 640, "height": 480, "fps": 10, "quality": 65},
}
POWER_PHRASES = {
    "shutdown": "Shutting down in 3 seconds.",
    "reboot": "Rebooting in 3 seconds.",
}


class ApiError(Exception):
    """Structured API error mapped to a JSON HTTP response."""

    def __init__(self, status, code, message, headers=None):
        super().__init__(message)
        self.status = int(status)
        self.code = str(code)
        self.message = str(message)
        self.headers = dict(headers or {})


def _as_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return bool(default)
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _safe_int(value, default, minimum=None, maximum=None):
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        parsed = default
    if minimum is not None and parsed < minimum:
        parsed = minimum
    if maximum is not None and parsed > maximum:
        parsed = maximum
    return parsed


def _atomic_write_bytes(path, data, mode=0o600):
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, mode=0o755, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp-", dir=parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _atomic_write_json(path, payload, mode=0o600):
    data = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    _atomic_write_bytes(path, data, mode=mode)


def _primary_ipv4():
    """Return the Pi's primary private LAN IPv4 address for QR payloads."""
    try:
        result = system_diagnostics.collect_ip()
        ipv4 = result.get("ipv4")
        if ipv4:
            return str(ipv4)
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["ip", "-j", "-4", "addr", "show"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        if out.returncode == 0:
            for iface in json.loads(out.stdout or "[]"):
                name = str(iface.get("ifname") or "")
                if name in ("lo", "docker0", "lxcbr0") or name.startswith("tailscale"):
                    continue
                for info in iface.get("addr_info", []) or []:
                    local = info.get("local")
                    if local and not str(local).startswith("127."):
                        return str(local)
    except Exception:
        pass
    return "127.0.0.1"


def load_api_config(config_file=DEFAULT_CONFIG_FILE):
    """Read API, diagnostics, and informational config from config.ini."""
    parser = configparser.ConfigParser()
    try:
        parser.read(config_file)
    except Exception:
        parser = configparser.ConfigParser()

    api = parser["api"] if parser.has_section("api") else {}

    def get(section, key, default=""):
        if not parser.has_section(section) or not parser.has_option(section, key):
            return default
        return parser.get(section, key, fallback=default)

    diagnostics = {}
    if parser.has_section("diagnostics"):
        diagnostics = dict(parser.items("diagnostics"))

    backend = (get("llm", "backend", "llamacpp") or "llamacpp").strip().lower()
    if backend == "ollama":
        model = (
            get("llm", "text_model", "")
            or get("ollama", "text_model", "")
            or get("ollama", "network_text_model", "")
        )
    else:
        model = get("llamacpp", "model_name", "")

    stream_profile = (api.get("stream_profile", "medium") or "medium").strip().lower()
    if stream_profile not in STREAM_PROFILES:
        stream_profile = "medium"

    return {
        "enabled": _as_bool(api.get("enabled", "true"), True),
        "host": str(api.get("host", DEFAULT_HOST) or DEFAULT_HOST).strip(),
        "port": _safe_int(api.get("port", DEFAULT_PORT), DEFAULT_PORT, 1, 65535),
        "robot_name": str(api.get("robot_name", DEFAULT_ROBOT_NAME) or DEFAULT_ROBOT_NAME).strip()[:64],
        "token_file": str(api.get("token_file", DEFAULT_TOKEN_FILE) or DEFAULT_TOKEN_FILE).strip(),
        "tls_cert_file": str(api.get("tls_cert_file", DEFAULT_CERT_FILE) or DEFAULT_CERT_FILE).strip(),
        "tls_key_file": str(api.get("tls_key_file", DEFAULT_KEY_FILE) or DEFAULT_KEY_FILE).strip(),
        "server_id_file": str(api.get("server_id_file", DEFAULT_SERVER_ID_FILE) or DEFAULT_SERVER_ID_FILE).strip(),
        "token_store_file": str(
            api.get("token_store_file", DEFAULT_TOKEN_STORE_FILE) or DEFAULT_TOKEN_STORE_FILE
        ).strip(),
        "pairing_ttl_seconds": _safe_int(
            api.get("pairing_ttl_seconds", DEFAULT_PAIRING_TTL), DEFAULT_PAIRING_TTL, 30, 600
        ),
        "pairing_max_attempts": _safe_int(
            api.get("pairing_max_attempts", DEFAULT_PAIRING_MAX_ATTEMPTS),
            DEFAULT_PAIRING_MAX_ATTEMPTS,
            1,
            MAX_PAIRING_ATTEMPTS,
        ),
        "pairing_rate_limit": _safe_int(
            api.get("pairing_rate_limit", DEFAULT_PAIRING_RATE_LIMIT),
            DEFAULT_PAIRING_RATE_LIMIT,
            1,
            100,
        ),
        "pairing_rate_window_seconds": _safe_int(
            api.get("pairing_rate_window_seconds", 60), 60, 5, 3600
        ),
        "stream_profile": stream_profile,
        "diagnostics": diagnostics,
        "info": {
            "backend": backend,
            "model": model.strip(),
            "wake_word_enabled": _as_bool(get("wake_word", "enabled", "true"), True),
            "camera_enabled": _as_bool(get("camera", "enable", "true"), True),
            "camera_hub_enabled": _as_bool(get("camera", "hub_enabled", "false"), False),
            "camera_rotation_180": _as_bool(get("camera", "rotation_180", "false"), False),
            "features": {
                "diagnostics": _as_bool(get("diagnostics", "enabled", "true"), True),
                "web_search": _as_bool(get("web_search", "enabled", "true"), True),
                "repeat_command": _as_bool(get("repeat_command", "enabled", "true"), True),
                "assistant_text": True,
            },
        },
    }


class ApiContext:
    """Resolved runtime paths and configuration for one API server instance."""

    def __init__(self, config_file=DEFAULT_CONFIG_FILE, runtime_dir=None, token_file=None, config=None):
        loaded = load_api_config(config_file)
        if config:
            for key, value in config.items():
                if key == "diagnostics":
                    loaded["diagnostics"] = dict(value or {})
                else:
                    loaded[key] = value
        self.config_file = config_file
        self.enabled = bool(loaded.get("enabled", True))
        self.host = str(loaded.get("host", DEFAULT_HOST))
        self.port = int(loaded.get("port", DEFAULT_PORT))
        self.robot_name = str(loaded.get("robot_name", DEFAULT_ROBOT_NAME))[:64]
        self.token_file = token_file or str(loaded.get("token_file", DEFAULT_TOKEN_FILE))
        self.tls_cert_file = str(loaded.get("tls_cert_file", DEFAULT_CERT_FILE))
        self.tls_key_file = str(loaded.get("tls_key_file", DEFAULT_KEY_FILE))
        self.server_id_file = str(loaded.get("server_id_file", DEFAULT_SERVER_ID_FILE))
        self.token_store_file = str(loaded.get("token_store_file", DEFAULT_TOKEN_STORE_FILE))
        self.pairing_ttl = int(loaded.get("pairing_ttl_seconds", DEFAULT_PAIRING_TTL))
        self.pairing_max_attempts = int(loaded.get("pairing_max_attempts", DEFAULT_PAIRING_MAX_ATTEMPTS))
        self.pairing_rate_limit = int(loaded.get("pairing_rate_limit", DEFAULT_PAIRING_RATE_LIMIT))
        self.pairing_rate_window = float(
            loaded.get("pairing_rate_window_seconds", DEFAULT_PAIRING_RATE_WINDOW)
        )
        self.stream_default_profile = str(loaded.get("stream_profile", "medium"))
        self.diagnostics_cfg = dict(loaded.get("diagnostics") or {})
        self.info = dict(loaded.get("info") or {})
        runtime = runtime_dir or robot_ipc.RUNTIME_DIR
        self.runtime_dir = runtime
        self.chatbot_socket = os.path.join(runtime, "ai-chatbot.sock")
        self.motor_socket = os.path.join(runtime, "shatrox-motor-control.sock")
        self.state_file = os.path.join(runtime, "state.json")
        self.motion_file = os.path.join(runtime, "motion.json")
        self.volume_file = os.path.join(runtime, "volume-status")
        self.latest_photo = os.path.join(runtime, "latest-photo.jpg")
        self.camera_dir = os.path.join(runtime, "camera")
        self.pairing_file = os.path.join(runtime, "pairing.json")
        self.pairing_qr_file = os.path.join(runtime, "pairing-qr.png")
        self._token_cache = ""
        self._token_stamp = None
        self._token_lock = threading.Lock()
        self._cert_cache = None
        self._cert_stamp = None

    def bootstrap_token(self):
        """Return the current bootstrap API token, reloading if the file changed."""
        with self._token_lock:
            try:
                st = os.stat(self.token_file)
                stamp = (st.st_mtime_ns, st.st_size)
                if stamp != self._token_stamp:
                    self._token_cache = Path(self.token_file).read_text(encoding="utf-8").strip()
                    self._token_stamp = stamp
            except OSError:
                self._token_cache = ""
                self._token_stamp = None
            return self._token_cache

    def token(self):
        """Backward-compatible alias for the bootstrap token."""
        return self.bootstrap_token()

    def cert_fingerprint(self):
        try:
            st = os.stat(self.tls_cert_file)
            stamp = (st.st_mtime_ns, st.st_size)
            if self._cert_cache is None or stamp != self._cert_stamp:
                pem = Path(self.tls_cert_file).read_text(encoding="utf-8")
                der = ssl.PEM_cert_to_DER_cert(pem)
                self._cert_cache = hashlib.sha256(der).hexdigest()
                self._cert_stamp = stamp
            return self._cert_cache
        except Exception as exc:
            raise ApiError(503, "tls_not_configured", "TLS certificate is not configured") from exc

    def server_id(self):
        try:
            value = Path(self.server_id_file).read_text(encoding="utf-8").strip()
            if value:
                return value
        except OSError:
            pass
        return self.cert_fingerprint()[:16]

    @staticmethod
    def safety_code(fingerprint):
        fp = str(fingerprint or "").strip()[:16].upper()
        if len(fp) < 4:
            return fp
        return "-".join(fp[i : i + 4] for i in range(0, len(fp), 4))


def ensure_tls_material(ctx, force_cert=False):
    """Create the TLS certificate/key, server ID, and bootstrap token if missing."""
    cert_dir = os.path.dirname(ctx.tls_cert_file) or "."
    key_dir = os.path.dirname(ctx.tls_key_file) or "."
    os.makedirs(cert_dir, mode=0o700, exist_ok=True)
    os.makedirs(key_dir, mode=0o700, exist_ok=True)
    if force_cert or not (os.path.isfile(ctx.tls_cert_file) and os.path.isfile(ctx.tls_key_file)):
        tmp_key = f"{ctx.tls_key_file}.tmp"
        tmp_cert = f"{ctx.tls_cert_file}.tmp"
        try:
            subprocess.run(
                [
                    "openssl", "req", "-x509", "-newkey", "ec",
                    "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                    "-keyout", tmp_key, "-out", tmp_cert, "-days", "3650",
                    "-subj", "/CN=Shatrox Robot",
                    "-addext", "subjectAltName=DNS:shatrox.local,IP:127.0.0.1",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            os.chmod(tmp_key, 0o600)
            os.chmod(tmp_cert, 0o600)
            os.replace(tmp_key, ctx.tls_key_file)
            os.replace(tmp_cert, ctx.tls_cert_file)
        finally:
            for tmp in (tmp_key, tmp_cert):
                try:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                except OSError:
                    pass
    try:
        os.chmod(ctx.tls_key_file, 0o600)
        os.chmod(ctx.tls_cert_file, 0o600)
    except OSError:
        pass

    os.makedirs(os.path.dirname(ctx.server_id_file) or ".", mode=0o700, exist_ok=True)
    if not os.path.isfile(ctx.server_id_file):
        _atomic_write_bytes(ctx.server_id_file, (secrets.token_hex(8) + "\n").encode("ascii"), mode=0o600)

    os.makedirs(os.path.dirname(ctx.token_file) or ".", mode=0o700, exist_ok=True)
    if not ctx.bootstrap_token():
        _atomic_write_bytes(ctx.token_file, (secrets.token_urlsafe(32) + "\n").encode("ascii"), mode=0o600)
    try:
        os.chmod(ctx.token_file, 0o600)
    except OSError:
        pass

    os.makedirs(os.path.dirname(ctx.token_store_file) or ".", mode=0o700, exist_ok=True)
    if not os.path.isfile(ctx.token_store_file):
        _atomic_write_json(ctx.token_store_file, {"version": 1, "tokens": {}}, mode=0o600)
    try:
        os.chmod(ctx.token_store_file, 0o600)
    except OSError:
        pass
    return ctx


class PairingManager:
    """One-time pairing window, QR/overlay state, and per-device token store."""

    def __init__(self, ctx, announce=None, clock=None, mono_clock=None):
        self.ctx = ctx
        self._announce_callback = announce or (lambda text: True)
        self._clock = clock or time.time
        self._mono_clock = mono_clock or time.monotonic
        # Separate locks so unauthenticated pairing requests never stall paired
        # device auth/control (including emergency STOP).
        self._pairing_lock = threading.RLock()
        self._token_lock = threading.RLock()
        self._state = "idle"
        self._code = ""
        self._expires_at = 0.0
        self._expires_mono = 0.0
        self._attempts = 0
        self._phone_name = ""
        self._phone_id = ""
        self._request_times = []
        self._expiry_timer = None
        self._reset_timer = None
        self._session_gen = 0

    def announce(self, text):
        try:
            return bool(self._announce_callback(text))
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Token store (thread-safe + cross-process flock for --revoke-all)
    # ------------------------------------------------------------------
    @contextlib.contextmanager
    def _token_store_flock(self):
        lock_path = f"{self.ctx.token_store_file}.lock"
        parent = os.path.dirname(lock_path) or "."
        os.makedirs(parent, mode=0o700, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            os.chmod(lock_path, 0o600)
        except OSError:
            pass
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

    def _load_tokens(self):
        try:
            data = json.loads(Path(self.ctx.token_store_file).read_text(encoding="utf-8"))
            tokens = data.get("tokens")
            if isinstance(tokens, dict):
                return tokens
        except Exception:
            pass
        return {}

    def _save_tokens(self, tokens):
        _atomic_write_json(self.ctx.token_store_file, {"version": 1, "tokens": tokens}, mode=0o600)

    @staticmethod
    def _hash_token(token):
        return hashlib.sha256(str(token).encode("utf-8")).hexdigest()

    def token_count(self):
        with self._token_lock:
            with self._token_store_flock():
                return len(self._load_tokens())

    def verify_token(self, token, update_last_seen=True):
        if not token:
            return None
        bootstrap = self.ctx.bootstrap_token()
        if bootstrap and hmac.compare_digest(str(token), bootstrap):
            return {"type": "bootstrap", "device_name": "bootstrap", "device_id": "bootstrap"}
        digest = self._hash_token(token)
        with self._token_lock:
            with self._token_store_flock():
                tokens = self._load_tokens()
                record = tokens.get(digest)
                if not isinstance(record, dict):
                    return None
                record = dict(record)
                record["type"] = "device"
                record["token_hash"] = digest
                if update_last_seen:
                    now = self._clock()
                    last_seen = float(record.get("last_seen") or 0.0)
                    if now - last_seen > 30.0:
                        record["last_seen"] = round(now, 3)
                        tokens[digest] = dict(record)
                        tokens[digest].pop("type", None)
                        tokens[digest].pop("token_hash", None)
                        try:
                            self._save_tokens(tokens)
                        except Exception:
                            pass
                return record

    def revoke_token(self, token):
        if not token:
            return False
        digest = self._hash_token(token)
        with self._token_lock:
            with self._token_store_flock():
                tokens = self._load_tokens()
                if digest not in tokens:
                    return False
                tokens.pop(digest, None)
                self._save_tokens(tokens)
                return True

    def revoke_all_tokens(self):
        with self._token_lock:
            with self._token_store_flock():
                tokens = self._load_tokens()
                count = len(tokens)
                self._save_tokens({})
                return count

    def _store_token(self, token, device_name, device_id):
        digest = self._hash_token(token)
        with self._token_lock:
            with self._token_store_flock():
                tokens = self._load_tokens()
                now = round(self._clock(), 3)
                tokens[digest] = {
                    "device_name": device_name,
                    "device_id": device_id,
                    "created_at": now,
                    "last_seen": now,
                }
                self._save_tokens(tokens)

    # ------------------------------------------------------------------
    # Pairing window and overlay
    # ------------------------------------------------------------------
    def _cancel_timers_locked(self):
        for attr in ("_expiry_timer", "_reset_timer"):
            timer = getattr(self, attr)
            if timer is not None:
                try:
                    timer.cancel()
                except Exception:
                    pass
                setattr(self, attr, None)

    def _remove_qr_file(self):
        try:
            os.unlink(self.ctx.pairing_qr_file)
        except OSError:
            pass

    def _render_qr_temp(self, payload):
        import qrcode

        parent = os.path.dirname(self.ctx.pairing_qr_file) or "."
        os.makedirs(parent, mode=0o755, exist_ok=True)
        image = qrcode.make(payload)
        fd, tmp_path = tempfile.mkstemp(prefix=".pairing-qr-", suffix=".png", dir=parent)
        os.close(fd)
        try:
            image.save(tmp_path, format="PNG")
            os.chmod(tmp_path, 0o600)
            return tmp_path
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def _write_qr(self, payload):
        tmp_path = self._render_qr_temp(payload)
        try:
            os.replace(tmp_path, self.ctx.pairing_qr_file)
        finally:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass

    def _overlay_payload_locked(self):
        now_wall = self._clock()
        now_mono = self._mono_clock()
        remaining_s = max(0.0, self._expires_mono - now_mono) if self._state == "active" else 0.0
        remaining_ms = int(remaining_s * 1000)
        expires_wall = (now_wall + remaining_s) if self._state == "active" else 0.0
        fp = ""
        try:
            fp = self.ctx.cert_fingerprint()
        except ApiError:
            pass
        return {
            "version": 1,
            "state": self._state,
            "code": self._code if self._state == "active" else "",
            "qr_path": self.ctx.pairing_qr_file if self._state == "active" else "",
            "safety_code": self.ctx.safety_code(fp),
            "fingerprint": fp,
            "robot_name": self.ctx.robot_name,
            "server_id": fp[:16] if not fp else self._server_id_safe(),
            "phone_name": self._phone_name,
            "expires_at": round(expires_wall, 3) if self._state == "active" else 0.0,
            "remaining_ms": remaining_ms,
            "updated_at": round(now_wall, 3),
        }

    def _server_id_safe(self):
        try:
            return self.ctx.server_id()
        except Exception:
            return ""

    def _write_overlay_locked(self):
        try:
            _atomic_write_json(self.ctx.pairing_file, self._overlay_payload_locked(), mode=0o600)
        except Exception:
            pass

    def _schedule_reset_locked(self, delay=4.0):
        expected_gen = self._session_gen
        timer = threading.Timer(delay, self._on_reset, args=(expected_gen,))
        timer.daemon = True
        self._reset_timer = timer
        timer.start()

    def _on_reset(self, expected_gen=None):
        with self._pairing_lock:
            if expected_gen is not None and self._session_gen != expected_gen:
                return
            if self._state in ("success", "expired", "error"):
                self._session_gen += 1
                self._state = "idle"
                self._code = ""
                self._expires_at = 0.0
                self._expires_mono = 0.0
                self._attempts = 0
                self._phone_name = ""
                self._phone_id = ""
                self._remove_qr_file()
                self._write_overlay_locked()

    def _on_expire(self, code):
        announce = False
        with self._pairing_lock:
            if self._state == "active" and self._code == code:
                self._session_gen += 1
                self._state = "expired"
                self._code = ""
                self._expires_at = 0.0
                self._expires_mono = 0.0
                self._attempts = 0
                self._remove_qr_file()
                self._write_overlay_locked()
                self._cancel_timers_locked()
                self._schedule_reset_locked(4.0)
                announce = True
        if announce:
            self.announce(PAIRING_PROMPT_TIMEOUT)

    def _write_qr_safe(self, payload):
        try:
            self._write_qr(payload)
            return True
        except Exception:
            try:
                self._remove_qr_file()
            except Exception:
                pass
            return False

    def start_pairing_session(self, device_name="Phone"):
        """Start a pairing window without holding locks during IP/QR generation.

        Returns ``(public_response_dict, session_gen)`` so callers can cancel
        only their own session if follow-up announcement fails.
        """
        mono_now = self._mono_clock()
        with self._pairing_lock:
            self._request_times = [
                ts for ts in self._request_times
                if mono_now - ts <= self.ctx.pairing_rate_window
            ]
            if len(self._request_times) >= self.ctx.pairing_rate_limit:
                raise ApiError(
                    429, "pairing_rate_limited", "Too many pairing requests; wait a moment and try again."
                )
            if self._state == "active" and mono_now < self._expires_mono:
                raise ApiError(
                    409,
                    "pairing_already_active",
                    "Pairing is already active on the robot. Finish or wait for it to expire.",
                )
            if self._state == "starting":
                raise ApiError(
                    409,
                    "pairing_already_active",
                    "Pairing is already starting on the robot.",
                )
            fingerprint = self.ctx.cert_fingerprint()
            server_id = self.ctx.server_id()
            self._cancel_timers_locked()
            self._remove_qr_file()
            self._session_gen += 1
            session_gen = self._session_gen
            code = f"{secrets.randbelow(1000000):06d}"
            self._state = "starting"
            self._code = code
            self._attempts = 0
            self._phone_name = str(device_name or "Phone")[:64]
            self._phone_id = ""
            self._request_times.append(mono_now)

        # Perform IP lookup and QR PNG rendering outside locks so paired clients
        # and other threads are never stalled.
        tmp_qr = None
        try:
            params = {
                "v": "1",
                "host": _primary_ipv4(),
                "port": str(self.ctx.port),
                "fp": fingerprint,
                "code": code,
                "sid": server_id,
                "name": self.ctx.robot_name,
            }
            qr_payload = "shatrox://pair?" + urlencode(params, quote_via=quote)
            tmp_qr = self._render_qr_temp(qr_payload)
        except Exception:
            with self._pairing_lock:
                if self._session_gen == session_gen and self._state == "starting":
                    self._session_gen += 1
                    self._state = "idle"
                    self._code = ""
                    self._expires_at = 0.0
                    self._expires_mono = 0.0
                    self._remove_qr_file()
                    self._write_overlay_locked()
            raise ApiError(503, "qr_unavailable", "Pairing QR support is not available on the robot.")

        with self._pairing_lock:
            if self._session_gen != session_gen or self._state != "starting":
                try:
                    if tmp_qr and os.path.exists(tmp_qr):
                        os.unlink(tmp_qr)
                except OSError:
                    pass
                raise ApiError(409, "pairing_cancelled", "Pairing session was superseded.")
            try:
                os.replace(tmp_qr, self.ctx.pairing_qr_file)
                tmp_qr = None
            except OSError:
                self._session_gen += 1
                self._state = "idle"
                self._code = ""
                self._expires_at = 0.0
                self._expires_mono = 0.0
                self._remove_qr_file()
                self._write_overlay_locked()
                raise ApiError(503, "qr_unavailable", "Pairing QR support is not available on the robot.")
            now_mono = self._mono_clock()
            now_wall = self._clock()
            self._state = "active"
            self._expires_mono = now_mono + self.ctx.pairing_ttl
            self._expires_at = now_wall + self.ctx.pairing_ttl
            self._write_overlay_locked()
            timer = threading.Timer(self.ctx.pairing_ttl, self._on_expire, args=(code,))
            timer.daemon = True
            self._expiry_timer = timer
            timer.start()
            return (
                {
                    "ok": True,
                    "expires_in_seconds": self.ctx.pairing_ttl,
                    "robot_name": self.ctx.robot_name,
                    "server_id": server_id,
                    "safety_code": self.ctx.safety_code(fingerprint),
                    "fingerprint": fingerprint,
                },
                session_gen,
            )

    def start_pairing(self, device_name="Phone"):
        result, _ = self.start_pairing_session(device_name)
        return result

    def cancel_pairing(self, expected_gen=None):
        with self._pairing_lock:
            if expected_gen is not None and self._session_gen != expected_gen:
                return
            self._session_gen += 1
            self._cancel_timers_locked()
            self._state = "idle"
            self._code = ""
            self._expires_at = 0.0
            self._expires_mono = 0.0
            self._attempts = 0
            self._phone_name = ""
            self._phone_id = ""
            self._remove_qr_file()
            self._write_overlay_locked()

    def complete_pairing(self, code, device_name="Phone", device_id=""):
        mono_now = self._mono_clock()
        announce_failed = False
        announce_timeout = False
        announce_success = False
        error = None
        result = None
        token_to_store = None
        with self._pairing_lock:
            if self._state != "active":
                error = ApiError(409, "pairing_not_active", "Pairing is not active. Start pairing again from the app.")
            elif mono_now > self._expires_mono:
                self._session_gen += 1
                self._state = "expired"
                self._code = ""
                self._expires_at = 0.0
                self._expires_mono = 0.0
                self._attempts = 0
                self._remove_qr_file()
                self._write_overlay_locked()
                self._cancel_timers_locked()
                self._schedule_reset_locked(4.0)
                announce_timeout = True
                error = ApiError(410, "pairing_expired", "Pairing code expired. Start pairing again.")
            elif self._attempts >= self.ctx.pairing_max_attempts:
                error = ApiError(429, "pairing_locked", "Too many attempts. Start pairing again.")
            else:
                file_code = str(code or "").strip()
                if not re.fullmatch(r"\d{6}", file_code) or not hmac.compare_digest(
                    file_code.encode("utf-8"), self._code.encode("utf-8")
                ):
                    self._attempts += 1
                    if self._attempts >= self.ctx.pairing_max_attempts:
                        self._session_gen += 1
                        self._state = "error"
                        self._code = ""
                        self._expires_at = 0.0
                        self._expires_mono = 0.0
                        self._remove_qr_file()
                        self._write_overlay_locked()
                        self._cancel_timers_locked()
                        self._schedule_reset_locked(4.0)
                        announce_failed = True
                        error = ApiError(429, "pairing_failed", "Too many attempts. Pairing failed.")
                    else:
                        remaining = self.ctx.pairing_max_attempts - self._attempts
                        self._write_overlay_locked()
                        error = ApiError(
                            400,
                            "invalid_code",
                            f"Incorrect code. {remaining} attempt{'s' if remaining != 1 else ''} left.",
                        )
                else:
                    token = secrets.token_urlsafe(32)
                    clean_name = str(device_name or "Phone").strip()[:64] or "Phone"
                    clean_id = str(device_id or "").strip()[:64] or secrets.token_hex(8)
                    token_to_store = (token, clean_name, clean_id)
                    self._session_gen += 1
                    self._state = "success"
                    self._code = ""
                    self._expires_at = 0.0
                    self._expires_mono = 0.0
                    self._attempts = 0
                    self._phone_name = clean_name
                    self._phone_id = clean_id
                    self._remove_qr_file()
                    self._write_overlay_locked()
                    self._cancel_timers_locked()
                    self._schedule_reset_locked(4.0)
                    announce_success = True
                    result = {
                        "ok": True,
                        "token": token,
                        "server_id": self.ctx.server_id(),
                        "robot_name": self.ctx.robot_name,
                        "api_version": API_VERSION,
                        "device_id": clean_id,
                    }
        if token_to_store is not None:
            self._store_token(*token_to_store)
        if announce_success:
            self.announce(PAIRING_PROMPT_SUCCESS)
        if announce_failed:
            self.announce(PAIRING_PROMPT_FAILED)
        if announce_timeout:
            self.announce(PAIRING_PROMPT_TIMEOUT)
        if error is not None:
            raise error
        return result

    def shutdown(self):
        with self._pairing_lock:
            self._session_gen += 1
            self._cancel_timers_locked()
            if self._state != "idle":
                self._state = "idle"
                self._code = ""
                self._expires_at = 0.0
                self._expires_mono = 0.0
                self._attempts = 0
                self._phone_name = ""
                self._phone_id = ""
                self._remove_qr_file()
                self._write_overlay_locked()


def _unix_socket_request(socket_path, payload, timeout):
    """Send one plain request to a local Unix socket service and read the reply."""
    if not os.path.exists(socket_path):
        raise ApiError(503, "service_unavailable", "robot service is not running")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(float(timeout))
    try:
        sock.connect(socket_path)
        sock.sendall(payload.encode("utf-8"))
        try:
            sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        chunks = []
        total = 0
        while True:
            data = sock.recv(4096)
            if not data:
                break
            total += len(data)
            if total > MAX_SOCKET_RESPONSE_BYTES:
                raise ApiError(502, "bad_response", "robot service response was too large")
            chunks.append(data)
        return b"".join(chunks).decode("utf-8", "replace").strip()
    except ApiError:
        raise
    except socket.timeout as exc:
        raise ApiError(504, "timeout", "robot service did not respond in time") from exc
    except OSError as exc:
        raise ApiError(503, "service_unavailable", "robot service is not running") from exc
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _require_string(body, key, *, max_length=200, allow_empty=False):
    value = body.get(key)
    if not isinstance(value, str):
        raise ApiError(400, "invalid_request", f"'{key}' must be a string")
    cleaned = " ".join(value.replace("\r", " ").replace("\n", " ").replace("\t", " ").split()).strip()
    if not cleaned and not allow_empty:
        raise ApiError(400, "invalid_request", f"'{key}' must not be empty")
    if len(cleaned) > max_length:
        raise ApiError(400, "invalid_request", f"'{key}' is too long")
    return cleaned


def _optional_string(body, key, *, max_length=200, default=""):
    if key not in body or body.get(key) is None:
        return default
    return _require_string(body, key, max_length=max_length, allow_empty=True)


def _require_number(body, key, *, default=None, minimum, maximum):
    if key not in body:
        if default is not None:
            return float(default)
        raise ApiError(400, "invalid_request", f"'{key}' is required")
    value = body.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(400, "invalid_request", f"'{key}' must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "invalid_request", f"'{key}' must be a number") from exc
    if not math.isfinite(number):
        raise ApiError(400, "invalid_request", f"'{key}' must be finite")
    if number < minimum or number > maximum:
        raise ApiError(400, "invalid_request", f"'{key}' must be between {minimum} and {maximum}")
    return number


def _json_response(status, payload, headers=None):
    data = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    merged = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if headers:
        merged.update(headers)
    return int(status), merged, data


class CameraStreamSession:
    """Owns one ``rpicam-vid`` MJPEG stream process and its camera lease."""

    def __init__(self, ctx, profile, command=None):
        self.ctx = ctx
        self.profile = profile
        self.config = dict(STREAM_PROFILES[profile])
        self.lease = camera_lease.CameraStreamLease(timeout=2.0)
        self.command = list(command) if command else None
        self.proc = None
        self.parser = camera_lease.JpegStreamParser()
        self._opened = False

    def _build_command(self):
        if self.command:
            return list(self.command)
        binary = shutil.which("rpicam-vid") or shutil.which("libcamera-vid")
        if not binary:
            return None
        cfg = self.config
        rotation_180 = _as_bool(
            (getattr(self.ctx, "info", None) or {}).get("camera_rotation_180", False),
            False,
        )
        return [
            binary,
            "--codec", "mjpeg",
            "--width", str(cfg["width"]),
            "--height", str(cfg["height"]),
            "--framerate", str(cfg["fps"]),
            "--quality", str(cfg["quality"]),
            "--rotation", "180" if rotation_180 else "0",
            "--nopreview",
            "--timeout", "0",
            "--output", "-",
        ]

    def open(self):
        if self._opened:
            return self
        if not self.lease.acquire():
            raise ApiError(409, "camera_busy", "Camera is busy; try again shortly.")
        command = self._build_command()
        if not command:
            self.lease.release()
            raise ApiError(503, "camera_unavailable", "Camera streaming tool is not installed.")
        try:
            self.proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except OSError as exc:
            self.lease.release()
            raise ApiError(503, "camera_unavailable", "Could not start camera stream.") from exc
        self._opened = True
        return self

    def frames(self):
        if not self._opened or self.proc is None or self.proc.stdout is None:
            return
        fd = self.proc.stdout.fileno()
        last_frame = time.monotonic()
        try:
            while True:
                if camera_lease.capture_request_pending():
                    break
                try:
                    ready, _, _ = select.select([fd], [], [], 0.2)
                except (OSError, ValueError):
                    break
                if camera_lease.capture_request_pending():
                    break
                if not ready:
                    if self.proc.poll() is not None:
                        break
                    if time.monotonic() - last_frame > 12.0:
                        break
                    continue
                try:
                    chunk = os.read(fd, 8192)
                except OSError:
                    break
                if not chunk:
                    break
                for frame in self.parser.feed(chunk):
                    last_frame = time.monotonic()
                    yield frame
        finally:
            self.close()

    def close(self):
        proc = self.proc
        self.proc = None
        self._opened = False
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=1.0)
                    except Exception:
                        proc.kill()
                        proc.wait(timeout=1.0)
            except Exception:
                pass
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except Exception:
                pass
        self.lease.release()


def _default_power_runner(action, on_failure=None):
    phrase = POWER_PHRASES[action]
    command = ["shutdown", "-h", "now"] if action == "shutdown" else ["systemctl", "reboot"]

    def _worker():
        try:
            subprocess.run(["speak", phrase], timeout=12, check=False)
        except Exception:
            pass
        time.sleep(1.0)
        try:
            res = subprocess.run(command, timeout=15, check=False)
            if res.returncode != 0 and on_failure is not None:
                on_failure()
        except Exception:
            if on_failure is not None:
                on_failure()

    thread = threading.Thread(target=_worker, daemon=True, name="ShatroxPowerAction")
    thread.start()


class RobotApi:
    """Request router and business logic for the Shatrox remote API."""

    def __init__(
        self,
        ctx,
        socket_request=None,
        set_volume=None,
        get_diagnostics=None,
        pairing=None,
        camera_stream_factory=None,
        power_runner=None,
    ):
        self.ctx = ctx
        self.socket_request = socket_request or _unix_socket_request
        self.set_volume = set_volume or system_tools.set_volume
        self.get_diagnostics = get_diagnostics or system_diagnostics.get_system_status
        self.pairing = pairing or PairingManager(ctx, announce=self._announce)
        self.camera_stream_factory = camera_stream_factory or self._default_camera_stream_factory
        self.power_runner = power_runner or _default_power_runner
        self._power_lock = threading.Lock()
        self._power_pending = False
        self._live_cache_lock = threading.Lock()
        self._live_cache_ts = 0.0
        self._live_cache_motor = None
        self._live_cache_chatbot = None

    # ------------------------------------------------------------------
    # HTTP dispatch
    # ------------------------------------------------------------------
    def dispatch(self, method, path, query, body, authorization):
        path = (path or "/").rstrip("/") or "/"
        query = query or {}
        body = body or {}

        if path == "/api/v1/health":
            if method != "GET":
                raise ApiError(405, "method_not_allowed", "use GET")
            return _json_response(200, self._health())
        if not self.ctx.enabled:
            raise ApiError(503, "api_disabled", "Shatrox API is disabled in configuration")

        if path == "/api/v1/pair/request":
            if method != "POST":
                raise ApiError(405, "method_not_allowed", "use POST")
            return _json_response(200, self._pair_request(body))
        if path == "/api/v1/pair":
            if method != "POST":
                raise ApiError(405, "method_not_allowed", "use POST")
            return _json_response(200, self._pair_complete(body))

        identity = self.authenticate(authorization)

        if method == "GET":
            if path == "/api/v1/info":
                return _json_response(200, self._info())
            if path == "/api/v1/live":
                return _json_response(200, self._live())
            if path == "/api/v1/diagnostics":
                return _json_response(200, self._diagnostics(query))
            if path == "/api/v1/camera/latest":
                return self._camera_latest()
            raise ApiError(404, "not_found", "endpoint not found")

        if method == "POST":
            if path == "/api/v1/diagnostics/full":
                return _json_response(200, self._diagnostics(full=True))
            if path == "/api/v1/control/motion":
                return _json_response(200, self._control_motion(body))
            if path == "/api/v1/control/stop":
                return _json_response(200, self._control_stop())
            if path == "/api/v1/control/explore":
                return _json_response(200, self._control_explore(body))
            if path == "/api/v1/control/obstacle-behavior":
                return _json_response(200, self._control_obstacle_behavior(body))
            if path == "/api/v1/control/volume":
                return _json_response(200, self._control_volume(body))
            if path == "/api/v1/control/camera":
                return _json_response(200, self._control_camera())
            if path == "/api/v1/control/assistant":
                return _json_response(200, self._control_assistant(body))
            if path == "/api/v1/control/reset":
                return _json_response(200, self._control_reset())
            if path == "/api/v1/control/listen":
                return _json_response(200, self._control_listen(body))
            if path == "/api/v1/pair/self":
                token = str(authorization)[7:].strip() if authorization else ""
                return _json_response(200, self._pair_self(identity, token))
            if path == "/api/v1/system/power":
                return _json_response(202, self._control_power(body))
            raise ApiError(404, "not_found", "endpoint not found")

        raise ApiError(405, "method_not_allowed", "method not allowed")

    def authenticate(self, authorization):
        if not authorization or not str(authorization).startswith("Bearer "):
            raise ApiError(
                401,
                "unauthorized",
                "missing bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = str(authorization)[7:].strip()
        if not token:
            raise ApiError(
                401, "unauthorized", "device token", headers={"WWW-Authenticate": "Bearer"}
            )
        identity = self.pairing.verify_token(token)
        if identity is not None:
            return identity
        if not self.ctx.bootstrap_token() and self.pairing.token_count() == 0:
            raise ApiError(503, "api_token_missing", "API token is not configured")
        raise ApiError(
            401,
            "unauthorized",
            "invalid API token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # ------------------------------------------------------------------
    # Pairing endpoints
    # ------------------------------------------------------------------
    def _announce(self, text):
        try:
            response = self.socket_request(self.ctx.chatbot_socket, f"ANNOUNCE: {text}", 1.5)
            return response in ("OK", "QUEUED")
        except ApiError:
            return False

    def _pair_request(self, body):
        device_name = _optional_string(body, "device_name", max_length=64, default="Phone") or "Phone"
        status = self._chatbot_status()
        if not status.get("ok"):
            raise ApiError(
                503,
                "service_unavailable",
                status.get("message") or "Assistant service is unavailable",
            )
        state = (status.get("data") or {}).get("state")
        if state not in ("idle", "wake_listening"):
            raise ApiError(
                409,
                "robot_busy",
                "The robot is busy; try again when it is idle.",
            )
        result, session_gen = self.pairing.start_pairing_session(device_name)
        if not self._announce(PAIRING_PROMPT_START):
            self.pairing.cancel_pairing(expected_gen=session_gen)
            raise ApiError(503, "announce_failed", "Could not start pairing speech on the robot.")
        return result

    def _pair_complete(self, body):
        code = body.get("code")
        if not isinstance(code, str):
            raise ApiError(400, "invalid_code", "Enter the six digit pairing code.")
        device_name = _optional_string(body, "device_name", max_length=64, default="Phone") or "Phone"
        device_id = _optional_string(body, "device_id", max_length=64, default="")
        return self.pairing.complete_pairing(code, device_name=device_name, device_id=device_id)

    def _pair_self(self, identity, token):
        if identity.get("type") != "device":
            raise ApiError(400, "cannot_revoke_bootstrap", "The bootstrap API token cannot be revoked here.")
        removed = self.pairing.revoke_token(token)
        if not removed:
            raise ApiError(404, "not_paired", "This device is no longer paired.")
        return {"ok": True, "message": "This phone has been unpaired."}

    # ------------------------------------------------------------------
    # Read endpoints
    # ------------------------------------------------------------------
    def _health(self):
        return {
            "status": "ok",
            "service": SERVICE_NAME,
            "service_version": SERVICE_VERSION,
            "api_version": API_VERSION,
            "enabled": bool(self.ctx.enabled),
            "time": round(time.time(), 3),
        }

    def _info(self):
        info = dict(self.ctx.info)
        fingerprint = self.ctx.cert_fingerprint()
        info.update(
            {
                "service": SERVICE_NAME,
                "service_version": SERVICE_VERSION,
                "api_version": API_VERSION,
                "robot_name": self.ctx.robot_name,
                "server_id": self.ctx.server_id(),
                "certificate_fingerprint": fingerprint,
                "certificate_safety_code": self.ctx.safety_code(fingerprint),
                "capabilities": {
                    "pairing": True,
                    "power": True,
                    "camera_stream": bool((self.ctx.info or {}).get("camera_enabled", True)),
                    "camera_hub": bool(
                        camera_hub is not None
                        and (self.ctx.info or {}).get("camera_hub_enabled", False)
                        and camera_hub.hub_available(timeout=0.3)
                    ),
                    "camera_stream_profiles": sorted(STREAM_PROFILES.keys()),
                    "sse_events": True,
                    "hold_drive": True,
                    "twist_drive": True,
                },
            }
        )
        return info

    def _read_volume_percent(self):
        try:
            raw = Path(self.ctx.volume_file).read_text(encoding="utf-8").strip()
            value = int(raw.splitlines()[0].strip())
            return max(0, min(100, value))
        except Exception:
            return None

    def _camera_metadata(self):
        link = self.ctx.latest_photo
        try:
            if not os.path.exists(link):
                return {"available": False, "mtime": None, "size": None}
            real = os.path.realpath(link)
            if not self._photo_path_allowed(real):
                return {"available": False, "mtime": None, "size": None}
            st = os.stat(real)
            if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > MAX_PHOTO_BYTES:
                return {"available": False, "mtime": None, "size": None}
            return {"available": True, "mtime": round(st.st_mtime, 3), "size": int(st.st_size)}
        except OSError:
            return {"available": False, "mtime": None, "size": None}

    def _photo_path_allowed(self, real_path):
        suffix = os.path.splitext(real_path)[1].lower()
        if suffix not in ALLOWED_PHOTO_SUFFIXES:
            return False
        camera_dir = os.path.realpath(self.ctx.camera_dir)
        try:
            return os.path.commonpath([camera_dir, real_path]) == camera_dir
        except ValueError:
            return False

    def _motor_status(self):
        try:
            raw = self.socket_request(
                self.ctx.motor_socket, json.dumps({"action": "get_status"}), 1.2
            )
            parsed = json.loads(raw)
        except ApiError as exc:
            return {"ok": False, "error": exc.code, "message": exc.message}
        except Exception:
            return {"ok": False, "error": "bad_response", "message": "motor controller returned invalid data"}
        if not isinstance(parsed, dict) or parsed.get("status") != "ok":
            message = parsed.get("message") if isinstance(parsed, dict) else "invalid response"
            return {"ok": False, "error": "service_error", "message": str(message or "motor controller error")}
        return {"ok": True, "data": parsed}

    def _chatbot_status(self):
        try:
            raw = self.socket_request(self.ctx.chatbot_socket, "STATUS", 1.2)
            parsed = json.loads(raw)
        except ApiError as exc:
            return {"ok": False, "error": exc.code, "message": exc.message}
        except Exception:
            return {"ok": False, "error": "bad_response", "message": "assistant returned invalid data"}
        if not isinstance(parsed, dict):
            return {"ok": False, "error": "bad_response", "message": "assistant returned invalid data"}
        return {"ok": True, "data": parsed}

    def _live(self, cache_seconds=0.0):
        warnings = []
        state = robot_ipc.read_display_state(self.ctx.state_file)
        motion = robot_ipc.read_motion_state(self.ctx.motion_file)
        motor = None
        chatbot = None
        if cache_seconds > 0:
            now = time.monotonic()
            with self._live_cache_lock:
                if (
                    now - self._live_cache_ts < cache_seconds
                    and self._live_cache_motor is not None
                    and self._live_cache_chatbot is not None
                ):
                    motor = self._live_cache_motor
                    chatbot = self._live_cache_chatbot
        if motor is None or chatbot is None:
            with ThreadPoolExecutor(max_workers=2) as pool:
                motor_future = pool.submit(self._motor_status)
                chatbot_future = pool.submit(self._chatbot_status)
                motor = motor_future.result()
                chatbot = chatbot_future.result()
            if cache_seconds > 0:
                with self._live_cache_lock:
                    self._live_cache_motor = motor
                    self._live_cache_chatbot = chatbot
                    self._live_cache_ts = time.monotonic()
        if not motor.get("ok"):
            warnings.append("Motor controller is unavailable")
        if not chatbot.get("ok"):
            warnings.append("Assistant service is unavailable")
        motor_data = motor.get("data") if motor.get("ok") else {}
        if isinstance(motor_data, dict) and motor_data.get("obstacle_detected"):
            sides = []
            if motor_data.get("obstacle_left"):
                sides.append("left")
            if motor_data.get("obstacle_right"):
                sides.append("right")
            if sides:
                warnings.append("Obstacle detected on the " + " and ".join(sides))
        return {
            "time": round(time.time(), 3),
            "state": state,
            "motion": motion,
            "motor": motor,
            "chatbot": chatbot,
            "volume": {"percent": self._read_volume_percent()},
            "camera": self._camera_metadata(),
            "warnings": warnings,
        }

    def _parse_checks(self, query):
        raw = (query.get("checks") or [""])[0]
        if not raw.strip():
            return list(DIAGNOSTIC_CHECKS)
        requested = [item.strip().lower() for item in raw.split(",") if item.strip()]
        allowed = set(DIAGNOSTIC_CHECKS) | {"self_check"}
        unknown = [item for item in requested if item not in allowed]
        if unknown:
            raise ApiError(
                400,
                "invalid_checks",
                "checks must be a comma-separated subset of: " + ", ".join(DIAGNOSTIC_CHECKS),
            )
        return requested or list(DIAGNOSTIC_CHECKS)

    def _diagnostics(self, query=None, full=False):
        checks = list(DIAGNOSTIC_CHECKS) if full else self._parse_checks(query or {})
        try:
            result = self.get_diagnostics(
                checks=checks,
                config=self.ctx.diagnostics_cfg,
                full_test=bool(full),
            )
        except Exception as exc:
            raise ApiError(500, "diagnostics_failed", "diagnostic checks failed") from exc
        if not isinstance(result, dict):
            raise ApiError(500, "diagnostics_failed", "diagnostic checks returned invalid data")
        return result

    def _camera_latest(self):
        link = self.ctx.latest_photo
        if not os.path.exists(link):
            raise ApiError(404, "no_photo", "no camera photo is available")
        real = os.path.realpath(link)
        if not self._photo_path_allowed(real):
            raise ApiError(404, "no_photo", "no camera photo is available")
        try:
            st = os.stat(real)
            if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > MAX_PHOTO_BYTES:
                raise ApiError(404, "no_photo", "no camera photo is available")
            data = Path(real).read_bytes()
        except ApiError:
            raise
        except OSError as exc:
            raise ApiError(404, "no_photo", "no camera photo is available") from exc
        headers = {
            "Content-Type": "image/jpeg",
            "Content-Length": str(len(data)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }
        return 200, headers, data

    # ------------------------------------------------------------------
    # Camera stream
    # ------------------------------------------------------------------
    def _default_camera_stream_factory(self, profile):
        if (
            camera_hub is not None
            and (self.ctx.info or {}).get("camera_hub_enabled", False)
            and camera_hub.hub_available(timeout=0.4)
        ):
            return camera_hub.HubStreamSession(profile)
        return CameraStreamSession(self.ctx, profile)

    def open_camera_stream(self, profile):
        profile = str(profile or self.ctx.stream_default_profile).strip().lower()
        if profile not in STREAM_PROFILES:
            raise ApiError(400, "invalid_profile", "profile must be one of: low, medium, high")
        if not bool((self.ctx.info or {}).get("camera_enabled", True)):
            raise ApiError(503, "camera_disabled", "Camera is disabled in configuration")
        session = self.camera_stream_factory(profile)
        try:
            session.open()
        except ApiError:
            raise
        except Exception as exc:
            try:
                session.close()
            except Exception:
                pass
            raise ApiError(503, "camera_unavailable", "Could not start camera stream.") from exc
        return session

    # ------------------------------------------------------------------
    # Control endpoints
    # ------------------------------------------------------------------
    def _motor_call(self, command, timeout=2.0):
        raw = self.socket_request(self.ctx.motor_socket, json.dumps(command), timeout)
        try:
            parsed = json.loads(raw)
        except Exception as exc:
            raise ApiError(502, "bad_response", "motor controller returned invalid data") from exc
        if not isinstance(parsed, dict):
            raise ApiError(502, "bad_response", "motor controller returned invalid data")
        return parsed

    def _action_result(self, ok, message, result=None):
        payload = {"ok": bool(ok), "message": str(message)}
        if result is not None:
            payload["result"] = result
        return payload

    @staticmethod
    def _motor_message(action, response):
        if response.get("status") == "ok":
            if response.get("message"):
                return str(response.get("message"))
            return {
                "move_forward": "Moving forward.",
                "move_backward": "Moving backward.",
                "turn_left": "Turning left.",
                "turn_right": "Turning right.",
                "drive_twist": "Driving.",
                "explore_start": "Exploration started.",
                "explore_stop": "Exploration stopped.",
                "stop": "Motors stopped.",
            }.get(action, "Command accepted.")
        if response.get("status") == "blocked":
            return str(response.get("message") or "Blocked by obstacle.")
        return str(response.get("message") or "Motor command failed.")

    def _ensure_not_power_pending(self):
        with self._power_lock:
            if self._power_pending:
                raise ApiError(409, "power_pending", "A power operation is already in progress.")

    def _control_motion(self, body):
        action = _require_string(body, "action", max_length=32)
        if action == "stop":
            response = self._motor_call({"action": "stop"}, timeout=1.2)
            ok = response.get("status") == "ok"
            return self._action_result(ok, self._motor_message("stop", response), response)
        self._ensure_not_power_pending()
        if action == "drive_twist":
            linear = _require_number(body, "linear", default=0.0, minimum=-1.0, maximum=1.0)
            angular = _require_number(body, "angular", default=0.0, minimum=-1.0, maximum=1.0)
            ttl = _require_number(body, "ttl", default=0.55, minimum=0.2, maximum=1.0)
            command = {
                "action": "drive_twist",
                "linear": round(linear, 3),
                "angular": round(angular, 3),
                "ttl": round(ttl, 2),
            }
            response = self._motor_call(command, timeout=1.2)
            ok = response.get("status") == "ok"
            return self._action_result(ok, self._motor_message("drive_twist", response), response)
        if action not in MOTION_ACTIONS:
            raise ApiError(
                400,
                "invalid_action",
                "action must be one of: " + ", ".join(list(MOTION_ACTIONS) + ["drive_twist"]),
            )
        if body.get("hold") is True:
            speed = _require_number(body, "speed", default=80.0, minimum=0, maximum=100)
            ttl = _require_number(body, "ttl", default=0.55, minimum=0.2, maximum=1.0)
            command = {
                "action": "hold_drive",
                "direction": action,
                "speed": int(round(speed)),
                "ttl": round(ttl, 2),
            }
            response = self._motor_call(command, timeout=1.2)
            ok = response.get("status") == "ok"
            return self._action_result(ok, self._motor_message(action, response), response)
        command = {"action": action}
        if "speed" in body:
            speed = _require_number(body, "speed", minimum=0, maximum=100)
            command["speed"] = int(round(speed))
        if action in ("move_forward", "move_backward"):
            duration = _require_number(body, "duration", default=1.0, minimum=0.1, maximum=10.0)
            command["duration"] = round(duration, 2)
        else:
            angle = _require_number(body, "angle", default=90.0, minimum=5.0, maximum=720.0)
            command["angle"] = round(angle, 1)
        response = self._motor_call(command)
        ok = response.get("status") == "ok"
        return self._action_result(ok, self._motor_message(action, response), response)

    def _control_stop(self):
        result = {}
        errors = []
        try:
            result["chatbot"] = self.socket_request(self.ctx.chatbot_socket, "STOP_MOTION", 2.0)
        except ApiError as exc:
            result["chatbot_error"] = {"error": exc.code, "message": exc.message}
            errors.append(exc.message)
        try:
            motor = self._motor_call({"action": "stop"}, timeout=1.5)
            result["motor"] = motor
            motor_ok = motor.get("status") == "ok"
        except ApiError as exc:
            result["motor_error"] = {"error": exc.code, "message": exc.message}
            errors.append(exc.message)
            motor_ok = False
        chatbot_ok = result.get("chatbot") == "OK"
        ok = motor_ok or chatbot_ok
        if ok:
            message = "Emergency stop sent."
        else:
            message = "Stop failed: " + ("; ".join(errors) if errors else "robot services unavailable")
        return self._action_result(ok, message, result)

    def _control_explore(self, body):
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise ApiError(400, "invalid_request", "'enabled' must be true or false")
        if enabled:
            self._ensure_not_power_pending()
        action = "explore_start" if enabled else "explore_stop"
        response = self._motor_call({"action": action})
        ok = response.get("status") == "ok"
        return self._action_result(ok, self._motor_message(action, response), response)

    def _control_obstacle_behavior(self, body):
        behavior = _require_string(body, "behavior", max_length=32)
        if behavior not in OBSTACLE_BEHAVIORS:
            raise ApiError(
                400,
                "invalid_behavior",
                "behavior must be one of: " + ", ".join(OBSTACLE_BEHAVIORS),
            )
        response = self._motor_call({"action": "set_obstacle_behavior", "behavior": behavior})
        ok = response.get("status") == "ok"
        message = f"Obstacle behavior set to {behavior}." if ok else "Failed to set obstacle behavior."
        return self._action_result(ok, message, response)

    def _control_volume(self, body):
        percent = _require_number(body, "percent", minimum=0, maximum=100)
        value = int(round(percent))
        try:
            message = str(self.set_volume(value))
        except Exception as exc:
            raise ApiError(500, "volume_failed", "could not set volume") from exc
        ok = message.lower().startswith("volume set")
        return self._action_result(ok, message, {"percent": value})

    def _control_camera(self):
        response = self.socket_request(self.ctx.chatbot_socket, "CAMERA_CAPTURE", 30.0)
        ok = response in ("OK", "QUEUED") or response.startswith("OK")
        message = "Camera capture completed." if ok else (response or "Camera capture failed.")
        return self._action_result(ok, message, response)

    def _control_assistant(self, body):
        text = _require_string(body, "text", max_length=MAX_ASSISTANT_CHARS)
        response = self.socket_request(self.ctx.chatbot_socket, f"TEXT_QUERY: {text}", 2.5)
        ok = response.startswith("QUEUED") or response == "OK"
        if ok:
            message = "Command accepted."
        else:
            message = response or "The robot is busy."
        return self._action_result(ok, message, response)

    def _control_reset(self):
        response = self.socket_request(self.ctx.chatbot_socket, "RESET", 2.0)
        ok = response == "OK"
        return self._action_result(ok, "Conversation reset." if ok else (response or "Reset failed."), response)

    def _control_listen(self, body):
        action = _require_string(body, "action", max_length=16)
        if action not in ("start", "stop"):
            raise ApiError(400, "invalid_action", "action must be 'start' or 'stop'")
        command = "START_RECORDING" if action == "start" else "STOP_RECORDING"
        response = self.socket_request(self.ctx.chatbot_socket, command, 2.0)
        if action == "start":
            if response == "STOPPED":
                return self._action_result(True, "Emergency stop: the robot was moving.", response)
            ok = response == "OK"
            message = "Listening started." if ok else (response or "Could not start listening.")
        else:
            ok = response in ("OK", "")
            message = "Listening stopped." if ok else (response or "Could not stop listening.")
        return self._action_result(ok, message, response)

    def _control_power(self, body):
        action = _require_string(body, "action", max_length=16)
        if action not in POWER_ACTIONS:
            raise ApiError(400, "invalid_action", "action must be 'shutdown' or 'reboot'")
        confirm = body.get("confirm")
        if not isinstance(confirm, str) or confirm.strip() != action.upper():
            raise ApiError(
                400,
                "confirmation_required",
                f"Confirmation must be '{action.upper()}'.",
            )
        with self._power_lock:
            if self._power_pending:
                raise ApiError(409, "power_pending", "A power operation is already in progress.")
            self._power_pending = True
        try:
            prep = {}
            chatbot_ok = False
            try:
                prep["chatbot"] = self.socket_request(self.ctx.chatbot_socket, "POWER_PREP", 2.0)
                chatbot_ok = prep["chatbot"] == "OK"
            except ApiError as exc:
                prep["chatbot_error"] = {"error": exc.code, "message": exc.message}
            motor_ok = False
            try:
                motor = self._motor_call({"action": "stop"}, timeout=1.5)
                prep["motor"] = motor
                motor_ok = motor.get("status") == "ok"
            except ApiError as exc:
                prep["motor_error"] = {"error": exc.code, "message": exc.message}
            if not (chatbot_ok or motor_ok):
                raise ApiError(
                    503,
                    "power_prep_failed",
                    "Could not stop the robot before the power action.",
                )
            def _reset_power_pending():
                with self._power_lock:
                    self._power_pending = False

            try:
                if self.power_runner is _default_power_runner:
                    self.power_runner(action, on_failure=_reset_power_pending)
                else:
                    self.power_runner(action)
            except Exception as exc:
                raise ApiError(500, "power_failed", "Could not schedule the power action.") from exc
        except Exception:
            with self._power_lock:
                self._power_pending = False
            raise
        return {
            "ok": True,
            "action": action,
            "message": POWER_PHRASES[action],
            "scheduled_in_seconds": 3,
            "prep": prep,
        }


class RobotRequestHandler(BaseHTTPRequestHandler):
    server_version = "ShatroxAPI/" + SERVICE_VERSION
    protocol_version = "HTTP/1.1"
    timeout = 15

    def log_message(self, fmt, *args):  # noqa: A003 - silence default stderr access logs
        return

    def _read_body(self):
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ApiError(501, "unsupported_transfer_encoding", "Transfer-Encoding is not supported")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return {}
        try:
            length = int(raw_length)
        except ValueError as exc:
            self.close_connection = True
            raise ApiError(400, "invalid_content_length", "invalid Content-Length") from exc
        if length < 0:
            self.close_connection = True
            raise ApiError(400, "invalid_content_length", "invalid Content-Length")
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            raise ApiError(413, "payload_too_large", "request body is too large")
        if length == 0:
            return {}
        deadline = time.monotonic() + BODY_READ_TIMEOUT
        chunks = []
        remaining = length
        while remaining > 0:
            if time.monotonic() > deadline:
                self.close_connection = True
                raise ApiError(408, "request_timeout", "timed out reading request body")
            try:
                chunk = self.rfile.read(remaining)
            except (socket.timeout, TimeoutError) as exc:
                self.close_connection = True
                raise ApiError(408, "request_timeout", "timed out reading request body") from exc
            if not chunk:
                self.close_connection = True
                raise ApiError(400, "incomplete_body", "request body was truncated")
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ApiError(400, "invalid_json", "request body must be valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ApiError(400, "invalid_json", "request body must be a JSON object")
        return parsed

    def _send_response(self, status, headers, data):
        self.send_response(int(status))
        for key, value in headers.items():
            self.send_header(key, value)
        if self.close_connection and "Connection" not in headers:
            self.send_header("Connection", "close")
        if "Content-Length" not in headers:
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD" and data:
            self.wfile.write(data)

    def _dispatch(self, method):
        started = time.monotonic()
        parts = urlsplit(self.path)
        path = (parts.path or "/").rstrip("/") or "/"
        query = parse_qs(parts.query)
        authorization = self.headers.get("Authorization")
        status = 500
        try:
            if method == "GET" and path == "/api/v1/events":
                self._serve_events()
                status = 200
            elif method == "GET" and path == "/api/v1/camera/stream":
                self._serve_camera_stream(query)
                status = 200
            else:
                body = self._read_body() if method == "POST" else {}
                status, headers, data = self.server.api.dispatch(
                    method, path, query, body, authorization
                )
                self._send_response(status, headers, data)
        except ApiError as exc:
            status, headers, data = _json_response(
                exc.status,
                {"ok": False, "error": exc.code, "message": exc.message},
                headers=exc.headers,
            )
            self._send_response(status, headers, data)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # pragma: no cover - defensive
            print(f"API internal error on {method} {path}: {exc}", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            status, headers, data = _json_response(
                500, {"ok": False, "error": "internal_error", "message": "internal API error"}
            )
            try:
                self._send_response(status, headers, data)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elapsed_ms = (time.monotonic() - started) * 1000.0
        print(f"{method} {path} -> {int(status)} ({elapsed_ms:.1f} ms)", flush=True)

    def _serve_events(self):
        api = self.server.api
        if not api.ctx.enabled:
            raise ApiError(503, "api_disabled", "Shatrox API is disabled in configuration")
        auth_header = self.headers.get("Authorization")
        api.authenticate(auth_header)
        bearer_token = str(auth_header)[7:].strip()
        sse_sem = getattr(self.server, "_sse_sem", None)
        if sse_sem is not None and not sse_sem.acquire(blocking=False):
            raise ApiError(503, "too_many_connections", "Too many active event streams.")
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            last_comparable = None
            last_heartbeat = 0.0
            last_auth_check = time.monotonic()
            while True:
                now = time.monotonic()
                if now - last_auth_check >= STREAM_AUTH_RECHECK_SECONDS:
                    if not api.ctx.enabled or api.pairing.verify_token(bearer_token, update_last_seen=False) is None:
                        return
                    last_auth_check = now
                payload = api._live(cache_seconds=4.0)
                comparable_payload = {k: v for k, v in payload.items() if k != "time"}
                comparable = json.dumps(comparable_payload, ensure_ascii=True, separators=(",", ":"))
                if comparable != last_comparable or now - last_heartbeat >= 1.5:
                    data = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
                    self.wfile.write(f"event: snapshot\ndata: {data}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last_comparable = comparable
                    last_heartbeat = now
                time.sleep(0.75)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        finally:
            if sse_sem is not None:
                sse_sem.release()

    def _serve_camera_stream(self, query):
        api = self.server.api
        if not api.ctx.enabled:
            raise ApiError(503, "api_disabled", "Shatrox API is disabled in configuration")
        auth_header = self.headers.get("Authorization")
        api.authenticate(auth_header)
        bearer_token = str(auth_header)[7:].strip()
        profile = (query.get("profile") or [api.ctx.stream_default_profile])[0]
        session = api.open_camera_stream(profile)
        self.close_connection = True
        try:
            try:
                self.connection.settimeout(STREAM_WRITE_TIMEOUT)
            except OSError:
                pass
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=shatroxframe")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            last_auth_check = time.monotonic()
            for frame in session.frames():
                now = time.monotonic()
                if now - last_auth_check >= STREAM_AUTH_RECHECK_SECONDS:
                    if not api.ctx.enabled or api.pairing.verify_token(bearer_token, update_last_seen=False) is None:
                        break
                    last_auth_check = now
                header = (
                    f"--shatroxframe\r\n"
                    f"Content-Type: image/jpeg\r\n"
                    f"Content-Length: {len(frame)}\r\n\r\n"
                ).encode("ascii")
                self.wfile.write(header)
                self.wfile.write(frame)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            session.close()

    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self):  # noqa: N802
        self._dispatch("PUT")

    def do_DELETE(self):  # noqa: N802
        self._dispatch("DELETE")


class RobotApiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, bind_and_activate=True):
        self._conn_sem = threading.BoundedSemaphore(MAX_CONCURRENT_CONNECTIONS)
        self._sse_sem = threading.BoundedSemaphore(MAX_SSE_CLIENTS)
        super().__init__(server_address, RequestHandlerClass, bind_and_activate=bind_and_activate)

    def process_request(self, request, client_address):
        if not self._conn_sem.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._conn_sem.release()
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            if isinstance(request, ssl.SSLSocket):
                try:
                    request.settimeout(TLS_HANDSHAKE_TIMEOUT)
                    request.do_handshake()
                except (ssl.SSLError, OSError, TimeoutError):
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, client_address)
        finally:
            self._conn_sem.release()

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError, ssl.SSLError)):
            return
        super().handle_error(request, client_address)


class MdnsAdvertiser:
    """Advertises the robot API over mDNS/DNS-SD using the optional zeroconf package."""

    SERVICE_TYPE = "_shatrox._tcp.local."

    def __init__(self, ctx, poll_interval=5.0):
        self.ctx = ctx
        self._poll_interval = max(0.05, float(poll_interval))
        self._zeroconf = None
        self._info = None
        self._current_ip = None
        self._started = False
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._watch_thread = None

    def service_name(self):
        safe = re.sub(r"[^A-Za-z0-9-]+", "-", self.ctx.robot_name or DEFAULT_ROBOT_NAME).strip("-")
        safe = safe or "Shatrox"
        return f"{safe}-{self.ctx.server_id()[:6]}"

    def properties(self):
        return {
            "api": str(API_VERSION),
            "id": self.ctx.server_id(),
            "name": self.ctx.robot_name,
            "fp": self.ctx.cert_fingerprint(),
            "tls": "1",
            "path": "/api/v1",
        }

    def _build_service_info(self, ServiceInfo, ip_str):
        addresses = []
        try:
            addresses.append(socket.inet_aton(ip_str))
        except OSError:
            pass
        if not addresses:
            addresses.append(socket.inet_aton("127.0.0.1"))
        instance = f"{self.service_name()}.{self.SERVICE_TYPE}"
        return ServiceInfo(
            self.SERVICE_TYPE,
            instance,
            addresses=addresses,
            port=self.ctx.port,
            properties=self.properties(),
            server=f"shatrox-{self.ctx.server_id()[:8]}.local.",
        )

    def _rebind_ip(self, ServiceInfo, Zeroconf, new_ip):
        """Re-create Zeroconf instance and re-register when the primary IPv4 changes."""
        new_info = self._build_service_info(ServiceInfo, new_ip)
        try:
            new_zc = Zeroconf()
            new_zc.register_service(new_info)
        except Exception:
            try:
                new_zc.close()
            except Exception:
                pass
            return False

        old_zc = None
        old_info = None
        with self._lock:
            if not self._started:
                try:
                    new_zc.unregister_service(new_info)
                    new_zc.close()
                except Exception:
                    pass
                return False
            old_zc = self._zeroconf
            old_info = self._info
            self._zeroconf = new_zc
            self._info = new_info
            self._current_ip = new_ip

        if old_zc is not None:
            try:
                if old_info is not None:
                    old_zc.unregister_service(old_info)
            except Exception:
                pass
            try:
                old_zc.close()
            except Exception:
                pass
        print(f"mDNS advertisement updated for {new_ip}:{self.ctx.port}", flush=True)
        return True

    def _watch_ip_changes(self, ServiceInfo, Zeroconf):
        while not self._stop_event.wait(self._poll_interval):
            if not self._started:
                return
            primary = _primary_ipv4()
            if not primary or primary.startswith("127."):
                continue
            with self._lock:
                current = self._current_ip
            if primary != current:
                self._rebind_ip(ServiceInfo, Zeroconf, primary)

    def start(self):
        with self._lock:
            if self._started:
                return True
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError:
            print("WARNING: zeroconf is not installed; mDNS discovery advertisement disabled", flush=True)
            return False
        self._stop_event.clear()
        primary = _primary_ipv4()
        info = self._build_service_info(ServiceInfo, primary)
        zeroconf = Zeroconf()
        try:
            zeroconf.register_service(info)
        except Exception:
            try:
                zeroconf.close()
            except Exception:
                pass
            raise
        with self._lock:
            self._zeroconf = zeroconf
            self._info = info
            self._current_ip = primary
            self._started = True
        self._watch_thread = threading.Thread(
            target=self._watch_ip_changes,
            args=(ServiceInfo, Zeroconf),
            daemon=True,
            name="MdnsIpWatch",
        )
        self._watch_thread.start()
        return True

    def stop(self):
        self._stop_event.set()
        with self._lock:
            if not self._started:
                return
            self._started = False
            zc = self._zeroconf
            info = self._info
            self._zeroconf = None
            self._info = None
            self._current_ip = None
        try:
            if zc is not None and info is not None:
                zc.unregister_service(info)
        except Exception:
            pass
        try:
            if zc is not None:
                zc.close()
        except Exception:
            pass


def create_server(
    ctx=None,
    config_file=DEFAULT_CONFIG_FILE,
    runtime_dir=None,
    token_file=None,
    host=None,
    port=None,
    api=None,
    tls=True,
):
    ctx = ctx or ApiContext(
        config_file=config_file, runtime_dir=runtime_dir, token_file=token_file
    )
    if host:
        ctx.host = str(host)
    if port:
        ctx.port = int(port)
    server = RobotApiServer((ctx.host, ctx.port), RobotRequestHandler)
    if tls:
        if not (os.path.isfile(ctx.tls_cert_file) and os.path.isfile(ctx.tls_key_file)):
            server.server_close()
            raise RuntimeError("TLS certificate/key missing; run with --init or setup step 08")
        ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
        ssl_context.load_cert_chain(ctx.tls_cert_file, ctx.tls_key_file)
        server.socket = ssl_context.wrap_socket(
            server.socket, server_side=True, do_handshake_on_connect=False
        )
    server.api = api or RobotApi(ctx)
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shatrox Robot remote HTTPS API")
    parser.add_argument("--config", default=DEFAULT_CONFIG_FILE)
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument(
        "--init",
        action="store_true",
        help="generate missing TLS certificate/key, server ID, bootstrap token, token store, and exit",
    )
    parser.add_argument(
        "--revoke-all",
        action="store_true",
        help="revoke all paired phone tokens and exit (admin recovery)",
    )
    parser.add_argument("--check", action="store_true", help="validate config/TLS/token and exit")
    args = parser.parse_args(argv)

    ctx = ApiContext(config_file=args.config)
    if args.host:
        ctx.host = args.host
    if args.port:
        ctx.port = args.port

    if args.init:
        ensure_tls_material(ctx)
        print(
            json.dumps(
                {
                    "ok": True,
                    "service": SERVICE_NAME,
                    "server_id": ctx.server_id(),
                    "fingerprint": ctx.cert_fingerprint(),
                    "tls_cert_file": ctx.tls_cert_file,
                    "token_file": ctx.token_file,
                    "token_store_file": ctx.token_store_file,
                },
                sort_keys=True,
            )
        )
        return 0

    if args.revoke_all:
        pairing = PairingManager(ctx)
        count = pairing.revoke_all_tokens()
        print(json.dumps({"ok": True, "revoked": count}, sort_keys=True))
        return 0

    if args.check:
        fingerprint = ctx.cert_fingerprint()
        if not ctx.bootstrap_token():
            print(f"ERROR: API token file is missing or empty: {ctx.token_file}", file=sys.stderr)
            return 2
        print(
            json.dumps(
                {
                    "ok": True,
                    "service": SERVICE_NAME,
                    "enabled": ctx.enabled,
                    "host": ctx.host,
                    "port": ctx.port,
                    "robot_name": ctx.robot_name,
                    "server_id": ctx.server_id(),
                    "certificate_fingerprint": fingerprint,
                    "token_file": ctx.token_file,
                    "token_configured": True,
                },
                sort_keys=True,
            )
        )
        return 0

    try:
        ensure_tls_material(ctx)
        server = create_server(ctx)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    advertiser = MdnsAdvertiser(ctx)
    try:
        advertiser.start()
    except Exception as exc:
        print(f"WARNING: mDNS advertisement failed: {exc}", flush=True)
    print(
        f"Shatrox API listening on https://{ctx.host}:{ctx.port} "
        f"(enabled={ctx.enabled}, robot={ctx.robot_name}, id={ctx.server_id()})",
        flush=True,
    )
    def _handle_stop_signal(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True, name="ApiSignalShutdown").start()

    try:
        signal.signal(signal.SIGTERM, _handle_stop_signal)
        signal.signal(signal.SIGINT, _handle_stop_signal)
    except ValueError:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        advertiser.stop()
        ctx_pairing = getattr(getattr(server, "api", None), "pairing", None)
        if ctx_pairing is not None:
            ctx_pairing.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
