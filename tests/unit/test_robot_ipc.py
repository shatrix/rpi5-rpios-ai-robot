"""Unit tests for python/robot_ipc.py (schema, locking, arbitration, CLI)."""

import subprocess
import sys
import threading
import time
from pathlib import Path

import robot_ipc


def test_clean_display_text_strips_non_ascii_prefix():
    assert robot_ipc.clean_display_text("Thinking...") == "Thinking..."
    assert robot_ipc.clean_display_text("\U0001f4f7 Capturing...") == "Capturing..."
    assert robot_ipc.clean_display_text("") == ""
    assert robot_ipc.clean_display_text(None) == ""


def test_state_unified_schema_and_event_persistence(isolated_runtime):
    state_file = str(isolated_runtime / "state.json")

    ts1 = robot_ipc.update_display_state(
        state="speaking",
        text="Hello",
        question="Hi?",
        answer="Hello",
        owner="chatbot",
        state_file=state_file,
    )
    assert ts1 is not None
    data = robot_ipc.read_display_state(state_file)
    assert data["version"] == 1
    assert data["state"] == "speaking"
    assert data["question"] == "Hi?"
    assert data["answer"] == "Hello"
    assert data["owner"] == "chatbot"
    assert data["event"] == ""
    assert data["event_ts"] == 0.0

    # Emit transient event and immediately return to idle: event_ts must survive
    robot_ipc.update_display_state(event="confused", owner="chatbot", state_file=state_file)
    robot_ipc.update_display_state(state="wake_listening", text="", owner="chatbot", state_file=state_file)
    after = robot_ipc.read_display_state(state_file)
    assert after["state"] == "wake_listening"
    assert after["event"] == "confused"
    assert after["event_ts"] > 0.0


def test_active_speech_arbitration_blocks_lower_priority_writers(isolated_runtime):
    state_file = str(isolated_runtime / "state.json")

    ai_ts = robot_ipc.update_display_state(
        state="speaking",
        text="AI answer",
        answer="AI answer",
        owner="chatbot",
        state_file=state_file,
    )
    assert ai_ts is not None

    # Buttons and speak must not clobber active chatbot speech
    btn_ts = robot_ipc.update_display_state(
        state="speaking",
        text="Greeting",
        owner="buttons",
        respect_active_owners=("chatbot",),
        state_file=state_file,
    )
    assert btn_ts is None

    spk_ts = robot_ipc.update_display_state(
        state="speaking",
        text="CLI speak",
        owner="speak",
        respect_active_owners=("chatbot", "buttons"),
        state_file=state_file,
    )
    assert spk_ts is None
    assert robot_ipc.read_display_state(state_file)["answer"] == "AI answer"

    # Shutdown overrides unconditionally (respect_active_owners=None)
    shut_ts = robot_ipc.update_display_state(
        state="shutdown",
        text="Shutting down...",
        owner="buttons",
        respect_active_owners=None,
        state_file=state_file,
    )
    assert shut_ts is not None
    assert robot_ipc.read_display_state(state_file)["state"] == "shutdown"


def test_restore_idle_if_owner_checks_timestamp_and_owner(isolated_runtime):
    state_file = str(isolated_runtime / "state.json")

    ts1 = robot_ipc.update_display_state(state="speaking", text="First", owner="buttons", state_file=state_file)
    ts2 = robot_ipc.update_display_state(state="listening", text="Second", owner="chatbot", state_file=state_file)

    # Stale ts1 must not overwrite newer chatbot state
    assert robot_ipc.restore_idle_if_owner(ts1, owner="buttons", state_file=state_file) is False
    assert robot_ipc.read_display_state(state_file)["state"] == "listening"

    # Matching ts2 + owner restores idle cleanly
    assert robot_ipc.restore_idle_if_owner(ts2, owner="chatbot", state_file=state_file) is True
    assert robot_ipc.read_display_state(state_file)["state"] == "wake_listening"


def test_motion_state_dedup_and_force(isolated_runtime):
    motion_file = str(isolated_runtime / "motion.json")
    assert robot_ipc.update_motion_state("stopped", "none", force=True, motion_file=motion_file) is True
    assert robot_ipc.update_motion_state("stopped", "none", force=False, motion_file=motion_file) is False
    assert robot_ipc.update_motion_state("turning_left", "none", motion_file=motion_file) is True

    data = robot_ipc.read_motion_state(motion_file)
    assert data["version"] == 1
    assert data["action"] == "turning_left"
    assert data["obstacle"] == "none"
    assert data["explore"] is False

    # Explore flag is persisted independently and preserved when omitted.
    assert robot_ipc.update_motion_state("exploring", "none", motion_file=motion_file, explore=True) is True
    assert robot_ipc.read_motion_state(motion_file)["explore"] is True
    assert robot_ipc.update_motion_state("turning_left", "none", motion_file=motion_file) is True
    assert robot_ipc.read_motion_state(motion_file)["explore"] is True
    assert robot_ipc.update_motion_state("stopped", "none", force=True, motion_file=motion_file, explore=False) is True
    assert robot_ipc.read_motion_state(motion_file)["explore"] is False


def test_concurrent_state_writes_produce_valid_json(isolated_runtime):
    state_file = str(isolated_runtime / "state.json")
    errors = []

    def worker(idx):
        try:
            for i in range(25):
                robot_ipc.update_display_state(
                    state="answering",
                    text=f"w{idx}-{i}",
                    owner=f"w{idx}",
                    state_file=state_file,
                )
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    final = robot_ipc.read_display_state(state_file)
    assert final["version"] == 1
    assert final["state"] == "answering"
    # No stray .tmp files left behind
    leftover = [p for p in Path(isolated_runtime).glob(".tmp-*")]
    assert leftover == []


def test_cli_speak_start_and_end(isolated_runtime, monkeypatch):
    env = dict(**{"SHATROX_RUNTIME_DIR": str(isolated_runtime), "PATH": "/usr/bin:/bin"})
    script = str(Path(robot_ipc.__file__).resolve())

    res_start = subprocess.run(
        [sys.executable, script, "speak-start", "Boot complete"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    owner_ts = res_start.stdout.strip()
    assert owner_ts != ""

    st = robot_ipc.read_display_state(str(isolated_runtime / "state.json"))
    assert st["state"] == "speaking"
    assert st["owner"] == "speak"
    assert st["answer"] == "Boot complete"

    subprocess.run(
        [sys.executable, script, "speak-end", owner_ts],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    st_after = robot_ipc.read_display_state(str(isolated_runtime / "state.json"))
    assert st_after["state"] == "wake_listening"
