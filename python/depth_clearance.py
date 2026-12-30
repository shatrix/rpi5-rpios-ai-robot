#!/usr/bin/env python3
"""
Phase A3b: On-Demand Visual Clearance Worker for Explore Mode.

Runs Depth Anything V2 Small (uint8 ONNX, default 168x126 exact 4:3) via
already-installed onnxruntime ONLY while explore_mode is active. Reads frames
strictly from camera_hub (snapshot_lores RGB24; never opens CSI directly),
normalizes an 8-column horizon depth strip against the near-floor band, applies
EMA temporal smoothing + deadband + slew cap + 4-frame full-block confirmation,
and publishes TTL-guarded set_visual_hint commands to shatrox-motor-control.

Process isolation guarantees:
- Launched on demand when motion.json["explore"] becomes True and terminated
  when explore exits -> 0 MiB idle RAM (Linux reclaims 100% of ONNX arenas)
  and zero GIL contention with ai-chatbot audio/wake/stop-control.
- Runs at nice +10 with 3 ONNX threads (leaves 1 Cortex-A76 core free).
- Gated on <70 C SoC temp and >=400 MiB MemAvailable.
- One-step rollback: [visual_explore] enabled = false.
"""

import argparse
import configparser
import json
import math
import os
import signal
import socket
import sys
import threading
import time

import camera_hub
import fast_vision
import robot_ipc

DEFAULT_CONFIG_PATH = "/etc/ai-chatbot/config.ini"
DEFAULT_MODEL_PATH = "/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx"
DEFAULT_INPUT_WIDTH = 168
DEFAULT_INPUT_HEIGHT = 126
DEFAULT_NUM_THREADS = 3
DEFAULT_TARGET_FPS = 10.0
DEFAULT_EMA_ALPHA = 0.45
DEFAULT_CAUTION_RATIO = 0.85
DEFAULT_BLOCK_RATIO = 1.05
DEFAULT_BLOCK_CONFIRM_FRAMES = 4
DEFAULT_STEER_GAIN = 0.90
DEFAULT_DEADBAND = 0.12
DEFAULT_MAX_STEER_DELTA = 0.28
DEFAULT_HINT_TTL_S = 0.6
DEFAULT_STALL_MAD_THRESHOLD = 3.2
DEFAULT_STALL_SECONDS = 2.5
DEFAULT_STALL_COOLDOWN_S = 4.0
MIN_FLOOR_REF = 0.05
MAX_CONSECUTIVE_CAPTURE_FAILURES = 10
MAX_CONSECUTIVE_INFERENCE_FAILURES = 5


def _bounded_float(value, low, high, default):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(num):
        return float(default)
    return max(float(low), min(float(high), num))


def _bounded_int(value, low, high, default):
    try:
        num = int(value)
    except (TypeError, ValueError):
        return int(default)
    return max(int(low), min(int(high), num))


def _cfg_get(cfg, getter, key, fallback):
    try:
        return getter("visual_explore", key, fallback=fallback)
    except Exception:
        return fallback


def load_visual_explore_config(config_path=DEFAULT_CONFIG_PATH):
    """Load [visual_explore] config with safe defaults (enabled=False fallback)."""
    defaults = {
        "enabled": False,
        "model_path": DEFAULT_MODEL_PATH,
        "input_width": DEFAULT_INPUT_WIDTH,
        "input_height": DEFAULT_INPUT_HEIGHT,
        "num_threads": DEFAULT_NUM_THREADS,
        "target_fps": DEFAULT_TARGET_FPS,
        "ema_alpha": DEFAULT_EMA_ALPHA,
        "caution_ratio": DEFAULT_CAUTION_RATIO,
        "block_ratio": DEFAULT_BLOCK_RATIO,
        "block_confirm_frames": DEFAULT_BLOCK_CONFIRM_FRAMES,
        "steer_gain": DEFAULT_STEER_GAIN,
        "deadband": DEFAULT_DEADBAND,
        "max_steer_delta": DEFAULT_MAX_STEER_DELTA,
        "hint_ttl_s": DEFAULT_HINT_TTL_S,
        "stall_mad_threshold": DEFAULT_STALL_MAD_THRESHOLD,
        "stall_seconds": DEFAULT_STALL_SECONDS,
    }
    if not config_path or not os.path.exists(config_path):
        return defaults
    cfg = configparser.ConfigParser()
    try:
        cfg.read(config_path)
    except Exception:
        return defaults
    if not cfg.has_section("visual_explore"):
        return defaults
    defaults["enabled"] = bool(_cfg_get(cfg, cfg.getboolean, "enabled", False))
    model_path = str(_cfg_get(cfg, cfg.get, "model_path", DEFAULT_MODEL_PATH)).strip()
    defaults["model_path"] = model_path or DEFAULT_MODEL_PATH
    # Patch size 14 for Depth Anything V2 ViT; keep sensible bounds.
    w = _bounded_int(_cfg_get(cfg, cfg.get, "input_width", DEFAULT_INPUT_WIDTH), 0, 10000, DEFAULT_INPUT_WIDTH)
    h = _bounded_int(_cfg_get(cfg, cfg.get, "input_height", DEFAULT_INPUT_HEIGHT), 0, 10000, DEFAULT_INPUT_HEIGHT)
    defaults["input_width"] = max(112, min(280, (w // 14) * 14))
    defaults["input_height"] = max(112, min(280, (h // 14) * 14))
    defaults["num_threads"] = _bounded_int(
        _cfg_get(cfg, cfg.get, "num_threads", DEFAULT_NUM_THREADS), 1, 4, DEFAULT_NUM_THREADS
    )
    defaults["target_fps"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "target_fps", DEFAULT_TARGET_FPS), 2.0, 15.0, DEFAULT_TARGET_FPS
    )
    defaults["ema_alpha"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "ema_alpha", DEFAULT_EMA_ALPHA), 0.1, 1.0, DEFAULT_EMA_ALPHA
    )
    defaults["caution_ratio"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "caution_ratio", DEFAULT_CAUTION_RATIO), 0.4, 1.5, DEFAULT_CAUTION_RATIO
    )
    defaults["block_ratio"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "block_ratio", DEFAULT_BLOCK_RATIO), 0.7, 2.5, DEFAULT_BLOCK_RATIO
    )
    defaults["block_confirm_frames"] = _bounded_int(
        _cfg_get(cfg, cfg.get, "block_confirm_frames", DEFAULT_BLOCK_CONFIRM_FRAMES),
        1,
        10,
        DEFAULT_BLOCK_CONFIRM_FRAMES,
    )
    defaults["steer_gain"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "steer_gain", DEFAULT_STEER_GAIN), 0.2, 1.5, DEFAULT_STEER_GAIN
    )
    defaults["deadband"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "deadband", DEFAULT_DEADBAND), 0.0, 0.4, DEFAULT_DEADBAND
    )
    defaults["max_steer_delta"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "max_steer_delta", DEFAULT_MAX_STEER_DELTA),
        0.05,
        1.0,
        DEFAULT_MAX_STEER_DELTA,
    )
    defaults["hint_ttl_s"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "hint_ttl_s", DEFAULT_HINT_TTL_S), 0.2, 1.0, DEFAULT_HINT_TTL_S
    )
    defaults["stall_mad_threshold"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "stall_mad_threshold", DEFAULT_STALL_MAD_THRESHOLD),
        0.5,
        15.0,
        DEFAULT_STALL_MAD_THRESHOLD,
    )
    defaults["stall_seconds"] = _bounded_float(
        _cfg_get(cfg, cfg.get, "stall_seconds", DEFAULT_STALL_SECONDS),
        1.0,
        10.0,
        DEFAULT_STALL_SECONDS,
    )
    return defaults


def compute_frame_motion_mad(prev_thumb, rgb_bytes, width, height, stride=8):
    """
    Compute lightweight frame-to-frame luma MAD (0..255) on a strided grid.

    Used during explore_mode to detect physical wheel-spinning stalls (e.g.
    head wedged against a chair crossbar above the ultrasonic beams) with
    zero extra dependencies and sub-millisecond CPU cost.
    """
    w = int(width or 0)
    h = int(height or 0)
    step = max(1, int(stride))
    expected = w * h * 3
    if w <= 0 or h <= 0 or not rgb_bytes or len(rgb_bytes) < expected:
        return None, None
    mv = memoryview(rgb_bytes)
    row_stride = w * 3
    samples = bytearray()
    for y in range(0, h, step):
        row_off = y * row_stride
        for x in range(0, w, step):
            idx = row_off + x * 3
            # Fast integer luma approximation: (R + 2G + B) / 4
            samples.append((mv[idx] + (mv[idx + 1] << 1) + mv[idx + 2]) >> 2)
    thumb = bytes(samples)
    if prev_thumb is None or len(prev_thumb) != len(thumb) or not thumb:
        return None, thumb
    total = 0
    for a, b in zip(prev_thumb, thumb):
        diff = a - b
        total += diff if diff >= 0 else -diff
    return total / float(len(thumb)), thumb


def compute_clearance_hint(
    raw_cols,
    floor_ref,
    prev_smooth=None,
    prev_steer=0.0,
    block_streak=0,
    cfg=None,
):
    """
    Pure deterministic VFH-lite valley steering & block-confirmation math.

    Inputs:
      - raw_cols: 8 horizon inverse-depth values left->right (higher = closer)
      - floor_ref: 75th-percentile inverse-depth of near-floor reference band
    Returns:
      (hint_dict, new_smooth_cols, new_block_streak)
    """
    c = dict(load_visual_explore_config(None))
    if cfg:
        c.update(cfg)

    # Guard against degenerate/dark/empty/non-finite floor reference frames
    raw_vals = []
    try:
        raw_vals = [float(v) for v in (raw_cols or [])]
    except (TypeError, ValueError):
        raw_vals = []
    finite_raw = len(raw_vals) == 8 and all(math.isfinite(v) and v >= 0.0 for v in raw_vals)
    try:
        f_ref = float(floor_ref)
    except (TypeError, ValueError):
        f_ref = 0.0
    if not math.isfinite(f_ref) or f_ref < MIN_FLOOR_REF:
        f_ref = 0.0
    if not finite_raw or f_ref < MIN_FLOOR_REF or max(raw_vals) <= 1e-4:
        hint = {
            "steer": 0.0,
            "speed_scale": 0.7,
            "blocked": False,
            "left_ratio": 0.0,
            "center_ratio": 0.0,
            "right_ratio": 0.0,
            "degenerate": True,
        }
        return hint, prev_smooth, 0

    ratios = [max(0.0, min(3.0, v / f_ref)) for v in raw_vals]

    alpha = float(c["ema_alpha"])
    prev_vals = None
    if prev_smooth is not None and len(prev_smooth) == 8:
        try:
            candidate = [float(p) for p in prev_smooth]
            if all(math.isfinite(p) for p in candidate):
                prev_vals = candidate
        except (TypeError, ValueError):
            prev_vals = None
    if prev_vals is not None:
        smooth = [alpha * r + (1.0 - alpha) * p for r, p in zip(ratios, prev_vals)]
    else:
        smooth = list(ratios)

    left_r = sum(smooth[:3]) / 3.0
    center_cols = smooth[2:6]
    center_max = max(center_cols)
    center_min = min(center_cols)
    right_r = sum(smooth[5:]) / 3.0

    caution_r = float(c["caution_ratio"])
    block_r = float(c["block_ratio"])
    confirm_n = int(c["block_confirm_frames"])

    # Full-front block requires sustained closeness across center columns
    is_front_blocked = (center_min >= block_r) or (center_max >= block_r * 1.25 and (left_r + right_r) * 0.5 >= caution_r)
    new_streak = (block_streak + 1) if is_front_blocked else 0

    if new_streak >= confirm_n:
        # Turn toward the wider/farther (lower inverse-depth) valley
        turn_steer = 0.85 if left_r <= right_r else -0.85
        hint = {
            "steer": round(turn_steer, 3),
            "speed_scale": 0.25,
            "blocked": True,
            "left_ratio": round(left_r, 2),
            "center_ratio": round(center_max, 2),
            "right_ratio": round(right_r, 2),
            "degenerate": False,
        }
        return hint, smooth, new_streak

    # ROS CCW convention: positive steer turns LEFT, negative turns RIGHT.
    # Higher right_r (closer on right) -> positive steer (turn left away from right).
    raw_steer = float(c["steer_gain"]) * (right_r - left_r)
    if abs(raw_steer) < float(c["deadband"]):
        raw_steer = 0.0

    if center_max >= caution_r:
        span = max(0.15, block_r - caution_r)
        t = max(0.0, min(1.0, (center_max - caution_r) / span))
        speed_scale = 1.0 - 0.55 * t  # 1.0 down to 0.45
        target_steer = max(-0.85, min(0.85, raw_steer * 1.15))
    else:
        speed_scale = 1.0
        # Gentle valley centering even before entering caution zone
        target_steer = max(-0.55, min(0.55, raw_steer * 0.55))

    # Slew-rate cap prevents frame-to-frame left/right oscillation
    max_delta = float(c["max_steer_delta"])
    delta = target_steer - float(prev_steer)
    if delta > max_delta:
        clamped_steer = float(prev_steer) + max_delta
    elif delta < -max_delta:
        clamped_steer = float(prev_steer) - max_delta
    else:
        clamped_steer = target_steer

    clamped_steer = max(-1.0, min(1.0, clamped_steer))
    speed_scale = max(0.25, min(1.0, speed_scale))

    hint = {
        "steer": round(clamped_steer, 3),
        "speed_scale": round(speed_scale, 3),
        "blocked": False,
        "left_ratio": round(left_r, 2),
        "center_ratio": round(center_max, 2),
        "right_ratio": round(right_r, 2),
        "degenerate": False,
    }
    return hint, smooth, new_streak


def extract_depth_columns(dmap):
    """Extract (8 horizon column 80th-percentiles, floor_ref 75th-percentile) from a 2D depth map."""
    import numpy as np

    arr = np.squeeze(dmap)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D depth map, got shape {arr.shape}")
    h_d, w_d = arr.shape
    floor_band = arr[int(h_d * 0.80):int(h_d * 0.96), int(w_d * 0.20):int(w_d * 0.80)]
    floor_ref = float(np.percentile(floor_band, 75)) if floor_band.size else 0.0
    obs_band = arr[int(h_d * 0.30):int(h_d * 0.78), :]
    cols = []
    for idx in range(8):
        x0 = (idx * w_d) // 8
        x1 = max(x0 + 1, ((idx + 1) * w_d) // 8)
        cols.append(float(np.percentile(obs_band[:, x0:x1], 80)))
    return cols, floor_ref


class DepthClearanceEstimator:
    """On-demand Depth Anything V2 Small ONNX estimator using onnxruntime."""

    def __init__(
        self,
        model_path=DEFAULT_MODEL_PATH,
        input_width=DEFAULT_INPUT_WIDTH,
        input_height=DEFAULT_INPUT_HEIGHT,
        num_threads=DEFAULT_NUM_THREADS,
    ):
        self.model_path = str(model_path or DEFAULT_MODEL_PATH)
        self.input_width = int(input_width)
        self.input_height = int(input_height)
        self.num_threads = max(1, int(num_threads))
        self._session = None
        self._input_name = None
        self._mean = None
        self._std = None

    def load(self):
        if self._session is not None:
            return True
        if not os.path.isfile(self.model_path):
            return False
        import numpy as np
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = self.num_threads
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self._session = ort.InferenceSession(
            self.model_path,
            sess_options=so,
            providers=["CPUExecutionProvider"],
        )
        self._input_name = self._session.get_inputs()[0].name
        self._mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
        self._std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)
        return True

    def infer_columns(self, rgb_bytes, width, height):
        """Run one depth inference on raw RGB24 bytes -> (cols8, floor_ref)."""
        if self._session is None and not self.load():
            raise RuntimeError(f"Depth model unavailable: {self.model_path}")
        import numpy as np
        from PIL import Image

        img = Image.frombytes("RGB", (int(width), int(height)), rgb_bytes)
        resized = img.resize(
            (self.input_width, self.input_height),
            getattr(Image, "Resampling", Image).BILINEAR,
        )
        arr = np.transpose(np.asarray(resized, dtype=np.float32) * (1.0 / 255.0), (2, 0, 1))
        arr = (arr - self._mean) / self._std
        out = self._session.run(None, {self._input_name: np.ascontiguousarray(arr[None, ...])})[0]
        return extract_depth_columns(out)


def send_visual_hint(
    steer,
    speed_scale,
    blocked,
    ttl=DEFAULT_HINT_TTL_S,
    socket_path=None,
    stalled=False,
):
    """Send one TTL-guarded set_visual_hint JSON command to motor_controller."""
    sock_path = socket_path or robot_ipc.MOTOR_SOCKET
    if not os.path.exists(sock_path):
        return None
    payload = json.dumps({
        "action": "set_visual_hint",
        "steer": float(steer),
        "speed_scale": float(speed_scale),
        "blocked": bool(blocked),
        "stalled": bool(stalled),
        "ttl": float(ttl),
    }).encode("utf-8")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            sock.connect(sock_path)
            sock.sendall(payload)
            raw = sock.recv(1024)
            return json.loads(raw.decode("utf-8")) if raw else None
    except Exception:
        return None


def _log(msg, level="INFO"):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] [{level}] [depth-clearance] {msg}", flush=True)


def run_worker(config_path=DEFAULT_CONFIG_PATH, oneshot=False, motion_file=None, motor_socket=None):
    cfg = load_visual_explore_config(config_path)
    if not oneshot and not cfg["enabled"]:
        _log("[visual_explore] enabled=false; exiting cleanly")
        return 0
    if not os.path.isfile(cfg["model_path"]):
        _log(f"Depth model missing: {cfg['model_path']}; exiting", "WARN")
        return 0

    try:
        os.nice(10)
    except OSError:
        pass

    ok_res, reason = fast_vision.check_resource_budget()
    if not ok_res:
        _log(f"Resource budget prevented start: {reason}", "WARN")
        return 0

    estimator = DepthClearanceEstimator(
        model_path=cfg["model_path"],
        input_width=cfg["input_width"],
        input_height=cfg["input_height"],
        num_threads=cfg["num_threads"],
    )
    if not estimator.load():
        _log("Failed to load depth ONNX session", "WARN")
        return 1

    if oneshot:
        t0 = time.monotonic()
        rgb, meta = camera_hub.hub_capture_lores_rgb(timeout=5.0)
        if not rgb:
            print(json.dumps({"ok": False, "error": (meta or {}).get("error", "hub_failed")}))
            return 1
        cols, floor_ref = estimator.infer_columns(rgb, meta["width"], meta["height"])
        hint, smooth, _ = compute_clearance_hint(cols, floor_ref, cfg=cfg)
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        print(json.dumps({
            "ok": True,
            "latency_ms": ms,
            "input": [cfg["input_width"], cfg["input_height"]],
            "floor_ref": round(floor_ref, 3),
            "ratios8": [round(v, 2) for v in (smooth or [])],
            "hint": hint,
        }, indent=2))
        return 0

    stop_ev = threading.Event()

    def _on_sig(_sig, _frame):
        stop_ev.set()

    signal.signal(signal.SIGINT, _on_sig)
    signal.signal(signal.SIGTERM, _on_sig)

    _log(
        f"Started ({cfg['input_width']}x{cfg['input_height']}, threads={cfg['num_threads']}, "
        f"target_fps={cfg['target_fps']:.0f})"
    )

    frame_period = 1.0 / cfg["target_fps"]
    prev_smooth = None
    prev_steer = 0.0
    prev_thumb = None
    block_streak = 0
    stall_since = None
    stall_cooldown_until = 0.0
    max_abs_steer = 0.0
    nonzero_steer_frames = 0
    blocked_events = 0
    stall_events = 0
    prev_blocked_event = False
    prev_stalled_event = False
    max_center_ratio = 0.0
    last_budget_check = time.monotonic()
    frames = 0
    capture_failures = 0
    inference_failures = 0

    while not stop_ev.is_set():
        t0 = time.monotonic()
        motion = robot_ipc.read_motion_state(motion_file or robot_ipc.MOTION_FILE)
        if not motion.get("explore", False):
            _log(
                f"Explore mode ended after {frames} frames "
                f"(steer_frames={nonzero_steer_frames}, max_steer={max_abs_steer:.2f}, "
                f"max_center={max_center_ratio:.2f}, blocks={blocked_events}, stalls={stall_events}); exiting cleanly"
            )
            return 0

        if (t0 - last_budget_check) >= 3.0:
            last_budget_check = t0
            ok_res, reason = fast_vision.check_resource_budget()
            if not ok_res:
                _log(f"Resource budget guard triggered ({reason}); exiting cleanly", "WARN")
                return 0

        rgb, meta = camera_hub.hub_capture_lores_rgb(timeout=1.0, cancel_event=stop_ev)
        if stop_ev.is_set():
            break
        if not rgb:
            capture_failures += 1
            if capture_failures >= MAX_CONSECUTIVE_CAPTURE_FAILURES:
                _log(
                    f"Camera hub unavailable for {capture_failures} consecutive captures "
                    f"({(meta or {}).get('error', 'unknown')}); exiting",
                    "WARN",
                )
                return 1
            if stop_ev.wait(0.2):
                break
            continue
        capture_failures = 0

        try:
            cols, floor_ref = estimator.infer_columns(rgb, meta["width"], meta["height"])
        except Exception as exc:
            inference_failures += 1
            _log(f"Depth inference error ({inference_failures}/{MAX_CONSECUTIVE_INFERENCE_FAILURES}): {exc}", "WARN")
            if inference_failures >= MAX_CONSECUTIVE_INFERENCE_FAILURES:
                _log("Repeated depth inference failures; exiting", "WARN")
                return 1
            if stop_ev.wait(0.3):
                break
            continue
        inference_failures = 0

        if stop_ev.is_set():
            break

        hint, prev_smooth, block_streak = compute_clearance_hint(
            cols,
            floor_ref,
            prev_smooth=prev_smooth,
            prev_steer=prev_steer,
            block_streak=block_streak,
            cfg=cfg,
        )
        prev_steer = hint["steer"]
        frames += 1

        frame_mad, prev_thumb = compute_frame_motion_mad(
            prev_thumb, rgb, meta["width"], meta["height"]
        )
        stalled = False
        if hint["blocked"] or hint["degenerate"] or t0 < stall_cooldown_until:
            stall_since = None
        elif frame_mad is not None and frame_mad < cfg["stall_mad_threshold"]:
            if stall_since is None:
                stall_since = t0
            elif (t0 - stall_since) >= cfg["stall_seconds"]:
                stalled = True
                stall_since = None
                stall_cooldown_until = t0 + DEFAULT_STALL_COOLDOWN_S
                _log(
                    f"Visual stall detected (mad={frame_mad:.2f} < {cfg['stall_mad_threshold']:.1f} "
                    f"for {cfg['stall_seconds']:.1f}s); requesting backup+turn escape",
                    "WARN",
                )
        else:
            stall_since = None

        if abs(hint["steer"]) > 1e-3:
            nonzero_steer_frames += 1
            if abs(hint["steer"]) > max_abs_steer:
                max_abs_steer = abs(hint["steer"])
        if hint.get("center_ratio", 0.0) > max_center_ratio:
            max_center_ratio = float(hint.get("center_ratio", 0.0))
        if hint["blocked"] and not prev_blocked_event:
            blocked_events += 1
            _log(
                f"Visual block confirmed (center_ratio={hint.get('center_ratio', 0.0):.2f} >= "
                f"{cfg['block_ratio']:.2f}, steer={hint['steer']:+.2f}); requesting valley turn"
            )
        prev_blocked_event = bool(hint["blocked"])
        if stalled and not prev_stalled_event:
            stall_events += 1
        prev_stalled_event = bool(stalled)

        res = send_visual_hint(
            steer=hint["steer"],
            speed_scale=0.25 if stalled else hint["speed_scale"],
            blocked=hint["blocked"],
            ttl=cfg["hint_ttl_s"],
            socket_path=motor_socket,
            stalled=stalled,
        )
        if (
            isinstance(res, dict)
            and res.get("status") == "ignored"
            and res.get("reason") == "not_exploring"
        ):
            _log(
                f"Motor controller no longer exploring after {frames} frames "
                f"(steer_frames={nonzero_steer_frames}, max_steer={max_abs_steer:.2f}, "
                f"max_center={max_center_ratio:.2f}, blocks={blocked_events}, stalls={stall_events}); exiting"
            )
            return 0
        if (
            isinstance(res, dict)
            and res.get("status") == "ignored"
            and res.get("reason") == "avoidance"
        ):
            # Do not count stationary ultrasonic/valley/stall avoidance pauses as stalls
            stall_since = None
            prev_thumb = None
        if hint["blocked"] or stalled:
            # Reset streak/reference after emitting an escape turn so fresh frames re-evaluate
            block_streak = 0
            prev_smooth = None
            prev_steer = 0.0
            prev_thumb = None

        remaining = frame_period - (time.monotonic() - t0)
        if remaining > 0.005 and stop_ev.wait(remaining):
            break

    _log(
        f"Stopped cleanly after {frames} frames "
        f"(steer_frames={nonzero_steer_frames}, max_steer={max_abs_steer:.2f}, "
        f"max_center={max_center_ratio:.2f}, blocks={blocked_events}, stalls={stall_events})"
    )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shatrox on-demand visual clearance worker for explore_mode")
    parser.add_argument("--config", default=DEFAULT_CONFIG_PATH, help="Path to ai-chatbot.ini")
    parser.add_argument("--oneshot", action="store_true", help="Run one frame and print 8-column JSON")
    parser.add_argument(
        "--motion-file",
        default=None,
        help="Override motion.json path (default: /run/ai-robot/motion.json)",
    )
    parser.add_argument(
        "--motor-socket",
        default=None,
        help="Override motor controller Unix socket path",
    )
    args = parser.parse_args(argv)
    return run_worker(
        config_path=args.config,
        oneshot=args.oneshot,
        motion_file=args.motion_file,
        motor_socket=args.motor_socket,
    )


if __name__ == "__main__":
    sys.exit(main())
