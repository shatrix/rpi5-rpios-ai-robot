"""Unit tests for Phase A3b visual clearance estimator, hint math, and worker manager."""

import json
import sys

import pytest

import depth_clearance
import robot_ipc


def test_visual_explore_config_clamps_and_rollback(tmp_path):
    defaults = depth_clearance.load_visual_explore_config(None)
    assert defaults["enabled"] is False
    assert defaults["input_width"] == 168 and defaults["input_height"] == 126
    assert defaults["num_threads"] == 3 and defaults["target_fps"] == 10.0

    cfg_path = tmp_path / "visual.ini"
    cfg_path.write_text(
        "[visual_explore]\n"
        "enabled = true\n"
        "input_width = 196\n"
        "input_height = 140\n"
        "num_threads = 9\n"
        "target_fps = 99\n"
        "ema_alpha = 0.2\n"
        "hint_ttl_s = 3.0\n",
        encoding="utf-8",
    )
    cfg = depth_clearance.load_visual_explore_config(str(cfg_path))
    assert cfg["enabled"] is True
    assert cfg["input_width"] == 196 and cfg["input_height"] == 140
    assert cfg["num_threads"] == 4
    assert cfg["target_fps"] == 15.0
    assert cfg["hint_ttl_s"] == 1.0

    off_path = tmp_path / "off.ini"
    off_path.write_text("[visual_explore]\nenabled = false\n", encoding="utf-8")
    assert depth_clearance.load_visual_explore_config(str(off_path))["enabled"] is False

    malformed = tmp_path / "malformed.ini"
    malformed.write_text(
        "[visual_explore]\n"
        "enabled = true\n"
        "target_fps = nan\n"
        "ema_alpha = not-a-number\n"
        "num_threads = 0\n"
        "input_width = 113\n",
        encoding="utf-8",
    )
    bad = depth_clearance.load_visual_explore_config(str(malformed))
    assert bad["enabled"] is True
    assert bad["target_fps"] == 10.0 and bad["ema_alpha"] == 0.45
    assert bad["num_threads"] == 1
    assert bad["input_width"] == 112


def test_compute_clearance_hint_degenerate_ema_slew_and_block():
    # Degenerate / dark floor -> neutral slow hint, no block.
    hint, _, _ = depth_clearance.compute_clearance_hint([0.5] * 8, 0.0)
    assert hint["degenerate"] is True
    assert hint["blocked"] is False
    assert hint["steer"] == 0.0 and hint["speed_scale"] == 0.7

    # Non-finite depth values also fail safe to neutral.
    for bad_cols, bad_floor in (
        ([float("nan")] * 8, 1.0),
        ([float("inf")] * 8, 1.0),
        ([0.5] * 8, float("nan")),
        ([0.5] * 7, 1.0),
    ):
        bad_hint, _, streak = depth_clearance.compute_clearance_hint(bad_cols, bad_floor, block_streak=3)
        assert bad_hint["degenerate"] is True and bad_hint["blocked"] is False
        assert bad_hint["steer"] == 0.0 and bad_hint["speed_scale"] == 0.7
        assert streak == 0

    # Left-side clutter (higher inverse depth on the left) -> steer right (negative).
    raw = [1.5, 1.5, 1.2, 0.5, 0.5, 0.5, 0.3, 0.3]
    hint_l, smooth_l, streak = depth_clearance.compute_clearance_hint(raw, 1.0)
    assert hint_l["blocked"] is False and hint_l["steer"] < 0.0
    assert hint_l["speed_scale"] < 1.0
    assert len(smooth_l) == 8
    assert streak == 0

    # EMA smooths toward current ratios (alpha 0.45 by default).
    _, smooth_ema, _ = depth_clearance.compute_clearance_hint([1.0] * 8, 1.0, prev_smooth=[0.0] * 8)
    assert abs(smooth_ema[0] - 0.45) < 1e-6

    # Slew cap limits a one-frame steering jump.
    hint_slew, _, _ = depth_clearance.compute_clearance_hint(raw, 1.0, prev_steer=0.0)
    assert abs(hint_slew["steer"]) <= 0.28 + 1e-6

    # Four consecutive full-center blocks -> confirmed blocked turn toward wider valley.
    prev_smooth = None
    prev_steer = 0.0
    streak = 0
    blocked_hint = None
    for _ in range(4):
        blocked_hint, prev_smooth, streak = depth_clearance.compute_clearance_hint(
            [1.6] * 8, 1.0, prev_smooth=prev_smooth, prev_steer=prev_steer, block_streak=streak
        )
        prev_steer = blocked_hint["steer"]
    assert blocked_hint["blocked"] is True
    assert blocked_hint["speed_scale"] == 0.25
    assert abs(abs(blocked_hint["steer"]) - 0.85) < 1e-6


def test_extract_depth_columns_shapes():
    np = pytest.importorskip("numpy")
    if not hasattr(np, "full"):
        pytest.skip("real numpy unavailable")
    dmap = np.full((1, 126, 168), 1.0, dtype=np.float32)
    dmap[:, 40:80, 80:120] = 2.5
    cols, floor_ref = depth_clearance.extract_depth_columns(dmap)
    assert len(cols) == 8
    assert abs(floor_ref - 1.0) < 1e-6
    assert cols[4] > 1.0


def test_depth_clearance_oneshot_output(tmp_path, monkeypatch, capsys):
    model = tmp_path / "depth.onnx"
    model.write_bytes(b"fake-model")
    cfg_path = tmp_path / "visual.ini"
    cfg_path.write_text(
        f"[visual_explore]\nenabled = true\nmodel_path = {model}\ninput_width = 168\ninput_height = 126\n",
        encoding="utf-8",
    )

    class FakeEstimator:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def load(self):
            return True

        def infer_columns(self, rgb, width, height):
            return [0.5] * 8, 1.0

    monkeypatch.setattr(depth_clearance, "DepthClearanceEstimator", FakeEstimator)
    monkeypatch.setattr(depth_clearance.fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(
        depth_clearance.camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=5.0: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )

    rc = depth_clearance.run_worker(config_path=str(cfg_path), oneshot=True)
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["input"] == [168, 126]
    assert len(payload["ratios8"]) == 8
    assert payload["hint"]["blocked"] is False


def test_depth_clearance_disabled_worker_exits_cleanly(tmp_path):
    cfg_path = tmp_path / "visual.ini"
    cfg_path.write_text("[visual_explore]\nenabled = false\n", encoding="utf-8")
    assert depth_clearance.run_worker(config_path=str(cfg_path)) == 0


def test_depth_clearance_worker_missing_model_and_budget_fail_safe(tmp_path, monkeypatch):
    missing_model = tmp_path / "missing.onnx"
    cfg_path = tmp_path / "visual.ini"
    cfg_path.write_text(
        f"[visual_explore]\nenabled = true\nmodel_path = {missing_model}\n",
        encoding="utf-8",
    )
    assert depth_clearance.run_worker(config_path=str(cfg_path)) == 0

    cfg_path.write_text(
        "[visual_explore]\nenabled = true\n"
        f"model_path = {tmp_path / 'present.onnx'}\n",
        encoding="utf-8",
    )
    (tmp_path / "present.onnx").write_bytes(b"fake")
    monkeypatch.setattr(depth_clearance.os, "nice", lambda _n: None)
    monkeypatch.setattr(depth_clearance.fast_vision, "check_resource_budget", lambda: (False, "too hot"))

    class ShouldNotConstruct:
        def __init__(self, **kwargs):
            raise AssertionError("estimator must not load when thermal/RAM budget fails")

    monkeypatch.setattr(depth_clearance, "DepthClearanceEstimator", ShouldNotConstruct)
    assert depth_clearance.run_worker(config_path=str(cfg_path)) == 0


def test_depth_clearance_worker_loop_ignores_avoidance_reply_but_exits_when_not_exploring(tmp_path, monkeypatch):
    model = tmp_path / "depth.onnx"
    model.write_bytes(b"fake-model")
    cfg_path = tmp_path / "visual.ini"
    cfg_path.write_text(
        f"[visual_explore]\nenabled = true\nmodel_path = {model}\ntarget_fps = 15\n",
        encoding="utf-8",
    )

    class FakeEstimator:
        def __init__(self, **kwargs):
            pass

        def load(self):
            return True

        def infer_columns(self, rgb, width, height):
            return [0.5] * 8, 1.0

    camera_calls = []
    replies = iter([
        {"status": "ignored", "reason": "avoidance"},
        {"status": "ignored", "reason": "not_exploring"},
    ])
    sent = []

    def fake_send(**kwargs):
        sent.append(kwargs)
        return next(replies)

    monkeypatch.setattr(depth_clearance, "DepthClearanceEstimator", FakeEstimator)
    monkeypatch.setattr(depth_clearance.os, "nice", lambda _n: None)
    monkeypatch.setattr(depth_clearance.signal, "signal", lambda *_a, **_k: None)
    monkeypatch.setattr(depth_clearance.fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(
        depth_clearance.camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.0, cancel_event=None: camera_calls.append(timeout) or (
            b"\x00" * 16,
            {"width": 320, "height": 240},
        ),
    )
    monkeypatch.setattr(
        depth_clearance.robot_ipc,
        "read_motion_state",
        lambda _path=None: {"explore": True},
    )
    monkeypatch.setattr(depth_clearance, "send_visual_hint", fake_send)

    rc = depth_clearance.run_worker(config_path=str(cfg_path), oneshot=False)
    assert rc == 0
    assert len(sent) == 2, "avoidance-ignored hint must not terminate the worker"
    assert len(camera_calls) == 2


def test_depth_clearance_worker_exits_after_repeated_camera_failures(tmp_path, monkeypatch):
    model = tmp_path / "depth.onnx"
    model.write_bytes(b"fake-model")
    cfg_path = tmp_path / "visual.ini"
    cfg_path.write_text(
        f"[visual_explore]\nenabled = true\nmodel_path = {model}\n",
        encoding="utf-8",
    )

    class FakeEstimator:
        def __init__(self, **kwargs):
            pass

        def load(self):
            return True

    monkeypatch.setattr(depth_clearance, "DepthClearanceEstimator", FakeEstimator)
    monkeypatch.setattr(depth_clearance.os, "nice", lambda _n: None)
    monkeypatch.setattr(depth_clearance.signal, "signal", lambda *_a, **_k: None)
    monkeypatch.setattr(depth_clearance.fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(depth_clearance, "MAX_CONSECUTIVE_CAPTURE_FAILURES", 2)
    monkeypatch.setattr(
        depth_clearance.robot_ipc,
        "read_motion_state",
        lambda _path=None: {"explore": True},
    )
    calls = []
    monkeypatch.setattr(
        depth_clearance.camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.0, cancel_event=None: calls.append(1) or (None, {"error": "hub_unavailable"}),
    )
    assert depth_clearance.run_worker(config_path=str(cfg_path), oneshot=False) == 1
    assert len(calls) == 2


class _FakePopenProc:
    def __init__(self, pid=4321):
        self.pid = pid
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


def _make_chatbot_for_manager(chatbot_module, monkeypatch, tmp_path):
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    bot = chatbot_module.AIChatBot()
    model = tmp_path / "depth.onnx"
    model.write_bytes(b"fake")
    script = tmp_path / "depth_clearance.py"
    script.write_text("# fake", encoding="utf-8")
    bot.config["visual_explore"] = {
        "enabled": "true",
        "model_path": str(model),
    }
    monkeypatch.setattr(bot, "_resolve_depth_clearance_script", lambda: str(script))
    return bot


def test_explore_worker_manager_spawns_once_stops_and_cleans_up(chatbot_module, isolated_runtime, monkeypatch, tmp_path):
    bot = _make_chatbot_for_manager(chatbot_module, monkeypatch, tmp_path)
    procs = []

    def fake_popen(cmd, env=None, **kwargs):
        proc = _FakePopenProc(pid=100 + len(procs))
        procs.append((cmd, env, proc))
        return proc

    monkeypatch.setattr(chatbot_module.subprocess, "Popen", fake_popen)
    motion_file = chatbot_module.MOTION_STATE_FILE

    # Not exploring -> no spawn.
    bot._poll_explore_worker()
    assert procs == []

    # Explore active -> one worker spawned with the configured script/config.
    robot_ipc.update_motion_state("exploring", "none", force=True, motion_file=motion_file, explore=True)
    bot._poll_explore_worker()
    assert len(procs) == 1
    cmd, env, proc = procs[0]
    assert cmd[0] == sys.executable
    assert cmd[1].endswith("depth_clearance.py")
    assert cmd[2:] == ["--config", chatbot_module.CONFIG_FILE]
    assert env["PYTHONUNBUFFERED"] == "1"
    assert bot._explore_worker_proc is proc

    # Second tick while running does not duplicate.
    bot._poll_explore_worker()
    assert len(procs) == 1

    # Explore ends -> worker terminated and slot cleared.
    robot_ipc.update_motion_state("stopped", "none", force=True, motion_file=motion_file, explore=False)
    bot._poll_explore_worker()
    assert proc.terminated is True
    assert bot._explore_worker_proc is None

    # A crashed worker while exploring uses backoff before respawn.
    robot_ipc.update_motion_state("exploring", "none", force=True, motion_file=motion_file, explore=True)
    bot._poll_explore_worker()
    assert len(procs) == 2
    procs[1][2].returncode = 1
    bot._poll_explore_worker()
    assert bot._explore_worker_proc is None
    assert bot._explore_worker_backoff_until > 0
    bot._poll_explore_worker()
    assert len(procs) == 2

    # Cleanup terminates a live worker.
    bot._explore_worker_backoff_until = 0.0
    bot._poll_explore_worker()
    assert len(procs) == 3
    assert procs[2][2].terminated is False
    bot._stop_explore_worker("test")
    assert procs[2][2].terminated is True


def test_explore_worker_manager_skips_disabled_or_missing_model(chatbot_module, isolated_runtime, monkeypatch, tmp_path):
    bot = _make_chatbot_for_manager(chatbot_module, monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(chatbot_module.subprocess, "Popen", lambda *a, **k: calls.append(a) or _FakePopenProc())
    robot_ipc.update_motion_state("exploring", "none", force=True, motion_file=chatbot_module.MOTION_STATE_FILE, explore=True)

    bot.config["visual_explore"]["enabled"] = "false"
    bot._poll_explore_worker()
    assert calls == []

    bot.config["visual_explore"]["enabled"] = "true"
    bot.config["visual_explore"]["model_path"] = str(tmp_path / "missing.onnx")
    bot._poll_explore_worker()
    assert calls == []


def test_explore_worker_manager_terminates_on_disable_and_backs_off_spawn_error(
    chatbot_module, isolated_runtime, monkeypatch, tmp_path
):
    bot = _make_chatbot_for_manager(chatbot_module, monkeypatch, tmp_path)
    motion_file = chatbot_module.MOTION_STATE_FILE
    robot_ipc.update_motion_state("exploring", "none", force=True, motion_file=motion_file, explore=True)

    procs = []
    monkeypatch.setattr(
        chatbot_module.subprocess,
        "Popen",
        lambda *a, **k: procs.append(_FakePopenProc(pid=500 + len(procs))) or procs[-1],
    )
    bot._poll_explore_worker()
    assert len(procs) == 1
    bot.config["visual_explore"]["enabled"] = "false"
    bot._poll_explore_worker()
    assert procs[0].terminated is True
    assert bot._explore_worker_proc is None

    # Re-enable exploration, make spawn fail once, and verify exponential backoff.
    bot.config["visual_explore"]["enabled"] = "true"
    failures = []

    def fail_popen(*args, **kwargs):
        failures.append(args)
        raise OSError("spawn failed")

    monkeypatch.setattr(chatbot_module.subprocess, "Popen", fail_popen)
    bot._poll_explore_worker()
    assert len(failures) == 1
    assert bot._explore_worker_proc is None
    assert bot._explore_worker_backoff_until > 0
    assert bot._explore_worker_backoff_s == 10.0
    bot._poll_explore_worker()
    assert len(failures) == 1, "failed spawn must respect backoff"
    # Leaving explore resets backoff state.
    robot_ipc.update_motion_state("stopped", "none", force=True, motion_file=motion_file, explore=False)
    bot._poll_explore_worker()
    assert bot._explore_worker_backoff_until == 0.0
    assert bot._explore_worker_backoff_s == 5.0


def test_emergency_stop_and_power_prep_stop_explore_worker_immediately(
    chatbot_module, isolated_runtime, monkeypatch, tmp_path
):
    import system_tools

    bot = _make_chatbot_for_manager(chatbot_module, monkeypatch, tmp_path)
    motion_file = chatbot_module.MOTION_STATE_FILE
    events = []

    def fake_motor_stop():
        events.append("motor_stop")
        return "Motors stopped."

    monkeypatch.setattr(system_tools, "motor_stop", fake_motor_stop)
    monkeypatch.setattr(bot, "speak_notification", lambda *a, **k: None)

    for label, action in (
        ("emergency_stop", lambda: bot._emergency_stop("test")),
        ("power_prep", lambda: bot._power_prep()),
    ):
        events.clear()
        proc = _FakePopenProc(pid=600)
        orig_terminate = proc.terminate

        def tracked_terminate(orig=orig_terminate):
            events.append("worker_terminate")
            orig()

        proc.terminate = tracked_terminate
        monkeypatch.setattr(chatbot_module.subprocess, "Popen", lambda *a, p=proc, **k: p)
        robot_ipc.update_motion_state("exploring", "none", force=True, motion_file=motion_file, explore=True)
        bot._poll_explore_worker()
        assert bot._explore_worker_proc is proc

        action()

        assert proc.terminated is True, f"{label} should terminate explore worker immediately"
        assert bot._explore_worker_proc is None
        assert events == ["motor_stop", "worker_terminate"], f"{label} must stop motors before worker wait"
        assert robot_ipc.read_motion_state(motion_file).get("explore") is False


def test_frame_motion_mad_and_k1_post_stop_lockout(chatbot_module, isolated_runtime, monkeypatch, tmp_path):
    # Static frames -> MAD 0.0; changed frames -> high MAD
    frame_a = bytes([100, 120, 140]) * (64 * 48)
    frame_b = bytes([100, 120, 140]) * (64 * 48)
    frame_c = bytes([180, 190, 200]) * (64 * 48)
    mad0, thumb0 = depth_clearance.compute_frame_motion_mad(None, frame_a, 64, 48)
    assert mad0 is None and thumb0 is not None
    mad1, thumb1 = depth_clearance.compute_frame_motion_mad(thumb0, frame_b, 64, 48)
    assert mad1 == 0.0
    mad2, _ = depth_clearance.compute_frame_motion_mad(thumb1, frame_c, 64, 48)
    assert mad2 > 50.0
    assert depth_clearance.compute_frame_motion_mad(None, b"", 64, 48) == (None, None)

    # K1 START_RECORDING while moving triggers async_speak emergency stop + lockout
    bot = _make_chatbot_for_manager(chatbot_module, monkeypatch, tmp_path)
    calls = []
    started = []
    monkeypatch.setattr(bot, "is_motion_active", lambda: len(calls) == 0)
    monkeypatch.setattr(
        bot,
        "_emergency_stop",
        lambda reason="", async_speak=False: calls.append((reason, async_speak)),
    )
    monkeypatch.setattr(bot, "start_recording", lambda: started.append(True))

    assert bot.handle_command("START_RECORDING") == "STOPPED"
    assert calls == [("K1 while moving", True)]
    # Immediate follow-up START_RECORDING bounce within lockout must be ignored
    assert bot.handle_command("START_RECORDING") == "STOPPED"
    assert started == []
    # After lockout expires, K1 starts recording normally
    bot._k1_stop_lockout_until = 0.0
    bot.handle_command("START_RECORDING")
    assert started == [True]


def test_step08_migrates_visual_explore_floor_polish_and_preserves_custom(tmp_path):
    import configparser
    from pathlib import Path
    import subprocess
    import sys

    repo_root = Path(__file__).resolve().parents[2]
    script_text = (repo_root / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    start = script_text.index("import configparser, sys\ndefault_path, target_path")
    end = script_text.index("\nPYEOF\n", start)
    migration_code = script_text[start:end]

    # Prior defaults (1.15 / 0.75) migrate to floor-polished defaults (1.05 / 0.90)
    old_ini = tmp_path / "old.ini"
    old_ini.write_text("[visual_explore]\nblock_ratio = 1.15\nsteer_gain = 0.75\n", encoding="utf-8")
    subprocess.run(
        [sys.executable, "-c", migration_code, str(repo_root / "config" / "ai-chatbot.ini"), str(old_ini)],
        check=True,
    )
    migrated = configparser.ConfigParser()
    migrated.read(old_ini)
    assert migrated.get("visual_explore", "block_ratio") == "1.05"
    assert migrated.get("visual_explore", "steer_gain") == "0.90"

    # Custom user tuning must be preserved
    custom_ini = tmp_path / "custom.ini"
    custom_ini.write_text("[visual_explore]\nblock_ratio = 1.25\nsteer_gain = 0.60\n", encoding="utf-8")
    subprocess.run(
        [sys.executable, "-c", migration_code, str(repo_root / "config" / "ai-chatbot.ini"), str(custom_ini)],
        check=True,
    )
    preserved = configparser.ConfigParser()
    preserved.read(custom_ini)
    assert preserved.get("visual_explore", "block_ratio") == "1.25"
    assert preserved.get("visual_explore", "steer_gain") == "0.60"
