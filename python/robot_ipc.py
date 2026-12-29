#!/usr/bin/env python3
"""
Shared atomic runtime IPC helper for Shatrox AI Robot services.

Centralizes all runtime paths under /run/ai-robot (overridable via
SHATROX_RUNTIME_DIR), enforces a unified JSON schema for state.json and
motion.json, serializes cross-process updates with fcntl.flock, writes
atomically via mkstemp + os.replace, and arbitrates active speech ownership.
"""

import fcntl
import json
import os
import re
import sys
import tempfile
import time

RUNTIME_DIR = os.environ.get("SHATROX_RUNTIME_DIR", "/run/ai-robot")

CHATBOT_SOCKET = os.path.join(RUNTIME_DIR, "ai-chatbot.sock")
MOTOR_SOCKET = os.path.join(RUNTIME_DIR, "shatrox-motor-control.sock")
CAMERA_HUB_SOCKET = os.path.join(RUNTIME_DIR, "camera-hub.sock")
WORLD_STATE_FILE = os.path.join(RUNTIME_DIR, "world_state.json")
STATE_FILE = os.path.join(RUNTIME_DIR, "state.json")
MOTION_FILE = os.path.join(RUNTIME_DIR, "motion.json")
QA_DISPLAY_FILE = os.path.join(RUNTIME_DIR, "qa-display.txt")
DISPLAY_LOG = os.path.join(RUNTIME_DIR, "display.log")
PHOTO_TRIGGER_FILE = os.path.join(RUNTIME_DIR, "photo-trigger")
LATEST_PHOTO_LINK = os.path.join(RUNTIME_DIR, "latest-photo.jpg")
PAIRING_FILE = os.path.join(RUNTIME_DIR, "pairing.json")
PAIRING_QR_FILE = os.path.join(RUNTIME_DIR, "pairing-qr.png")
TOUCH_TRIGGER_FILE = os.path.join(RUNTIME_DIR, "touch-trigger")
VOLUME_STATUS_FILE = os.path.join(RUNTIME_DIR, "volume-status")
RECORDINGS_DIR = os.path.join(RUNTIME_DIR, "recordings")
CAMERA_DIR = os.path.join(RUNTIME_DIR, "camera")

SCHEMA_VERSION = 1
ACTIVE_SPEECH_STATES = frozenset({"speaking", "happy_speaking", "shutdown"})
OWNER_STALE_SECONDS = 35.0


def clean_display_text(text):
    """Strip leading non-ASCII symbol prefixes for crisp embedded TFT rendering."""
    if not text:
        return ""
    return re.sub(r'^[^\x20-\x7E]+\s*', '', str(text)).strip()


def ensure_runtime_dirs(runtime_dir=None):
    """Create runtime IPC directories with safe permissions."""
    base = runtime_dir or RUNTIME_DIR
    os.makedirs(base, mode=0o755, exist_ok=True)
    os.makedirs(os.path.join(base, "recordings"), mode=0o750, exist_ok=True)
    os.makedirs(os.path.join(base, "camera"), mode=0o755, exist_ok=True)
    return base


def _default_state():
    return {
        "version": SCHEMA_VERSION,
        "state": "wake_listening",
        "text": "",
        "question": "",
        "answer": "",
        "event": "",
        "event_ts": 0.0,
        "owner": "chatbot",
        "ts": 0.0,
    }


def _default_motion():
    return {
        "version": SCHEMA_VERSION,
        "action": "stopped",
        "obstacle": "none",
        "explore": False,
        "ts": 0.0,
    }


def _read_json_unlocked(path, default_factory):
    base = default_factory()
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            base.update(loaded)
    except Exception:
        pass
    return base


def _atomic_write_json_unlocked(path, payload, mode=0o644):
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, mode=0o755, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
            f.flush()
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def write_json_atomic(path, payload, mode=0o644):
    """Cross-process flocked atomic JSON write for runtime IPC files."""
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, mode=0o755, exist_ok=True)
    lock_path = f"{path}.lock"
    with open(lock_path, "a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        try:
            _atomic_write_json_unlocked(path, payload, mode=mode)
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def read_display_state(state_file=None):
    """Read current state.json with unified defaults."""
    return _read_json_unlocked(state_file or STATE_FILE, _default_state)


def update_display_state(
    state=None,
    text=None,
    question=None,
    answer=None,
    event=None,
    owner="chatbot",
    respect_active_owners=None,
    state_file=None,
):
    """Atomically update display state.json under an exclusive cross-process lock.

    If `respect_active_owners` is provided and an active speech state owned by one
    of those owners is currently fresh, returns None without modifying the file.
    Otherwise writes the merged unified schema and returns the written timestamp.
    """
    target = state_file or STATE_FILE
    parent = os.path.dirname(target) or "."
    os.makedirs(parent, mode=0o755, exist_ok=True)
    lock_path = f"{target}.lock"

    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            current = _read_json_unlocked(target, _default_state)
            now = time.time()

            if respect_active_owners:
                cur_state = current.get("state", "")
                cur_owner = current.get("owner", "")
                cur_ts = float(current.get("ts") or 0.0)
                is_fresh = (now - cur_ts) < OWNER_STALE_SECONDS
                if cur_state in ACTIVE_SPEECH_STATES and cur_owner in respect_active_owners and is_fresh:
                    return None

            payload = dict(current)
            payload["version"] = SCHEMA_VERSION
            if state is not None:
                payload["state"] = str(state)
            if text is not None:
                payload["text"] = clean_display_text(text)
            if question is not None:
                payload["question"] = clean_display_text(question)
            if answer is not None:
                payload["answer"] = clean_display_text(answer)
            if event is not None:
                payload["event"] = str(event)
                payload["event_ts"] = now
            payload["owner"] = str(owner)
            payload["ts"] = now

            _atomic_write_json_unlocked(target, payload, mode=0o644)
            return now
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def restore_idle_if_owner(owner_ts, owner=None, idle_state="wake_listening", state_file=None):
    """Return state.json to idle only if no newer update has superseded `owner_ts`."""
    if owner_ts is None:
        return False
    target = state_file or STATE_FILE
    parent = os.path.dirname(target) or "."
    os.makedirs(parent, mode=0o755, exist_ok=True)
    lock_path = f"{target}.lock"

    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            current = _read_json_unlocked(target, _default_state)
            if current.get("ts") != owner_ts:
                return False
            if owner is not None and current.get("owner") != owner:
                return False

            now = time.time()
            payload = dict(current)
            payload["version"] = SCHEMA_VERSION
            payload["state"] = str(idle_state)
            payload["text"] = ""
            payload["question"] = ""
            payload["answer"] = ""
            payload["owner"] = str(owner or current.get("owner", "chatbot"))
            payload["ts"] = now
            _atomic_write_json_unlocked(target, payload, mode=0o644)
            return True
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def read_motion_state(motion_file=None):
    """Read current motion.json with unified defaults."""
    return _read_json_unlocked(motion_file or MOTION_FILE, _default_motion)


def update_motion_state(action=None, obstacle=None, force=False, motion_file=None, explore=None):
    """Atomically update motion.json under an exclusive cross-process lock."""
    target = motion_file or MOTION_FILE
    parent = os.path.dirname(target) or "."
    os.makedirs(parent, mode=0o755, exist_ok=True)
    lock_path = f"{target}.lock"

    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            current = _read_json_unlocked(target, _default_motion)
            new_action = current["action"] if action is None else str(action)
            new_obstacle = current["obstacle"] if obstacle is None else str(obstacle)
            new_explore = bool(current.get("explore", False)) if explore is None else bool(explore)
            if (
                not force
                and new_action == current["action"]
                and new_obstacle == current["obstacle"]
                and new_explore == bool(current.get("explore", False))
            ):
                return False

            payload = {
                "version": SCHEMA_VERSION,
                "action": new_action,
                "obstacle": new_obstacle,
                "explore": new_explore,
                "ts": time.time(),
            }
            _atomic_write_json_unlocked(target, payload, mode=0o644)
            return True
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _cli(argv):
    if len(argv) < 2:
        print("Usage: robot_ipc.py <speak-start TEXT | speak-end OWNER_TS>", file=sys.stderr)
        return 2

    cmd = argv[1]
    if cmd == "speak-start":
        text = argv[2] if len(argv) >= 3 else ""
        ts = update_display_state(
            state="speaking",
            text=text,
            question="",
            answer=text,
            owner="speak",
            respect_active_owners=("chatbot", "buttons"),
        )
        if ts is not None:
            print(repr(ts))
        return 0

    if cmd == "speak-end":
        if len(argv) < 3 or not argv[2]:
            return 0
        try:
            owner_ts = float(argv[2])
        except ValueError:
            return 0
        restore_idle_if_owner(owner_ts, owner="speak", idle_state="wake_listening")
        return 0

    print(f"Unknown command: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv))
