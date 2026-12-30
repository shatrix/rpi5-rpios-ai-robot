"""Unit tests for Phase A3: System 1 fast vision (YOLO11n ONNX) and rolling world-state memory."""

import configparser
from pathlib import Path
import threading
from types import SimpleNamespace

import camera_hub
import fast_vision
import system_tools
import world_state


# ---------------------------------------------------------------------------
# Fast Vision math, COCO alias mapping, NMS, and visual servoing
# ---------------------------------------------------------------------------


def test_resolve_coco_label_aliases_plurals_and_open_vocab():
    assert fast_vision.resolve_coco_label("cup") == "cup"
    assert fast_vision.resolve_coco_label("my coffee mug") == "cup"
    assert fast_vision.resolve_coco_label("the phone") == "cell phone"
    assert fast_vision.resolve_coco_label("smartphone") == "cell phone"
    assert fast_vision.resolve_coco_label("bottles") == "bottle"
    assert fast_vision.resolve_coco_label("my water bottle") == "bottle"
    assert fast_vision.resolve_coco_label("remote control") == "remote"
    assert fast_vision.resolve_coco_label("sofa") == "couch"
    assert fast_vision.resolve_coco_label("person") == "person"
    assert fast_vision.resolve_coco_label("me") == "person"
    # Non-COCO items must return None so search escalates to System 2 VLM
    assert fast_vision.resolve_coco_label("keys") is None
    assert fast_vision.resolve_coco_label("my car keys") is None
    assert fast_vision.resolve_coco_label("soldering iron") is None
    assert fast_vision.resolve_coco_label("wallet") is None
    assert fast_vision.resolve_coco_label("") is None


def test_nms_detections_suppresses_same_class_and_keeps_other_class():
    dets = [
        fast_vision.Detection("person", 0, 0.90, 0.2, 0.2, 0.6, 0.8),
        fast_vision.Detection("person", 0, 0.70, 0.22, 0.21, 0.59, 0.79),  # high overlap
        fast_vision.Detection("cup", 41, 0.65, 0.22, 0.21, 0.59, 0.79),    # different class
        fast_vision.Detection("person", 0, 0.80, 0.7, 0.2, 0.95, 0.8),     # separate box
    ]
    kept = fast_vision.nms_detections(dets, iou_threshold=0.45)
    assert len(kept) == 3
    assert [(d.label, d.confidence) for d in kept] == [
        ("person", 0.90),
        ("person", 0.80),
        ("cup", 0.65),
    ]


def test_compute_approach_twist_polarity_scaling_and_arrival():
    # Centered distant person -> straight forward, zero turn
    center = fast_vision.Detection("person", 0, 0.9, 0.4, 0.2, 0.6, 0.5)
    lin, ang, arrived = fast_vision.compute_approach_twist(center, min_distance_cm=120.0)
    assert arrived is False
    assert lin > 0.3
    assert ang == 0.0

    # Target on right -> negative angular turns right (CW) toward target
    right = fast_vision.Detection("person", 0, 0.9, 0.65, 0.2, 0.85, 0.5)
    lin_r, ang_r, arr_r = fast_vision.compute_approach_twist(right, min_distance_cm=120.0)
    assert arr_r is False and ang_r < 0.0 and lin_r < lin

    # Target on left -> positive angular turns left (CCW) toward target
    left = fast_vision.Detection("person", 0, 0.9, 0.15, 0.2, 0.35, 0.5)
    lin_l, ang_l, arr_l = fast_vision.compute_approach_twist(left, min_distance_cm=120.0)
    assert arr_l is False and ang_l > 0.0 and abs(ang_l + ang_r) < 1e-6

    # Far off-center -> pure in-place pivot (linear = 0)
    far_right = fast_vision.Detection("person", 0, 0.9, 0.85, 0.2, 1.0, 0.5)
    lin_f, ang_f, _ = fast_vision.compute_approach_twist(far_right, min_distance_cm=120.0)
    assert lin_f == 0.0 and ang_f < 0.0

    # Ultrasonic stop triggers arrival
    lin_s, ang_s, arr_s = fast_vision.compute_approach_twist(center, min_distance_cm=30.0, stop_distance_cm=35.0)
    assert (lin_s, ang_s, arr_s) == (0.0, 0.0, True)

    # Tall box at far sonar distance (75 cm) must NOT trigger premature arrival
    close_box = fast_vision.Detection("person", 0, 0.9, 0.2, 0.05, 0.8, 0.91)
    lin_far, ang_far, arr_far = fast_vision.compute_approach_twist(
        close_box, min_distance_cm=75.0, stop_box_height=0.85
    )
    assert arr_far is False and lin_far > 0.0

    # Large bounding box triggers arrival when sonar is close (<=55 cm) or unavailable
    lin_b, ang_b, arr_b = fast_vision.compute_approach_twist(
        close_box, min_distance_cm=48.0, stop_box_height=0.85
    )
    assert (lin_b, ang_b, arr_b) == (0.0, 0.0, True)
    lin_n, ang_n, arr_n = fast_vision.compute_approach_twist(
        close_box, min_distance_cm=None, stop_box_height=0.85
    )
    assert (lin_n, ang_n, arr_n) == (0.0, 0.0, True)


# ---------------------------------------------------------------------------
# System 1 fast vision integration in system_tools (come-here & object search)
# ---------------------------------------------------------------------------


class _FakeDetector:
    def __init__(self, frames_sequence):
        self.model_path = "/fake/yolo11n_320.onnx"
        self.conf_threshold = 0.35
        self._seq = list(frames_sequence)
        self.calls = 0
        self.unloaded = False

    def is_available(self):
        return True

    def detect_rgb24(self, rgb_bytes, width, height, conf_threshold=None, target_classes=None):
        idx = min(self.calls, len(self._seq) - 1)
        self.calls += 1
        return list(self._seq[idx])

    def unload(self):
        self.unloaded = True


def _make_nav_chatbot(fast_enabled=True, world_enabled=True, hub_enabled=True):
    cfg = configparser.ConfigParser()
    cfg["camera"] = {"hub_enabled": str(hub_enabled).lower()}
    cfg["vision_nav"] = {
        "fast_tracker_enabled": str(fast_enabled).lower(),
        "model_path": "/fake/yolo11n_320.onnx",
        "confidence_threshold": "0.35",
        "target_fps": "20",
        "max_linear": "0.55",
        "max_angular": "0.65",
        "kp_angular": "0.75",
        "stop_distance_cm": "35",
        "stop_box_height": "0.92",
    }
    cfg["world_state"] = {
        "enabled": str(world_enabled).lower(),
        "max_entries": "20",
        "ttl_seconds": "600",
    }
    return SimpleNamespace(
        config=cfg,
        log=lambda *a, **k: None,
        speak_notification=lambda text: None,
    )


def test_fast_vision_come_here_servoing_arrival_and_world_state(isolated_runtime, monkeypatch):
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=True)
    seq = [
        [fast_vision.Detection("person", 0, 0.88, 0.65, 0.2, 0.85, 0.5)],   # right
        [fast_vision.Detection("person", 0, 0.91, 0.40, 0.15, 0.60, 0.65)],  # centered
        [fast_vision.Detection("person", 0, 0.94, 0.20, 0.02, 0.80, 0.95)],  # arrived (h=0.93 >= 0.92, sonar <=55cm)
    ]
    fake_det = _FakeDetector(seq)
    motor_cmds = []
    sensor_reads = [0]

    def fake_send_motor(cmd):
        motor_cmds.append(cmd)
        if cmd.get("action") == "get_sensors":
            sensor_reads[0] += 1
            return {"status": "ok", "left_cm": 48.0, "right_cm": 50.0}
        return {"status": "ok"}

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(system_tools, "_send_motor_command", fake_send_motor)

    result = system_tools.vision_come_here(bot)
    assert result == "I'm here!"
    assert fake_det.unloaded is True
    twists = [c for c in motor_cmds if c.get("action") == "drive_twist"]
    assert len(twists) == 2
    assert twists[0]["angular"] < 0.0   # turned right (CW) toward person
    assert twists[1]["angular"] == 0.0 and twists[1]["linear"] > 0.0
    assert any(c.get("action") == "stop" for c in motor_cmds)

    # World state recorded the person observation
    ws = world_state.load_world_state()
    assert any(e["label"] == "person" for e in ws["entries"])


def test_fast_vision_come_here_uses_step_and_peek_to_acquire_person(isolated_runtime, monkeypatch):
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=True)
    # 2 empty initial peeks -> 1 step-and-peek turn -> spots person centered -> arrives via sonar
    seq = [
        [],
        [],
        [fast_vision.Detection("person", 0, 0.90, 0.40, 0.20, 0.60, 0.55)],
        [fast_vision.Detection("person", 0, 0.92, 0.35, 0.10, 0.65, 0.70)],
    ]
    fake_det = _FakeDetector(seq)
    motor_cmds = []
    step_turns = []

    def fake_run_motion(cmd, cancel_ev):
        step_turns.append(cmd)
        return {"status": "ok"}

    def fake_send_motor(cmd):
        motor_cmds.append(cmd)
        if cmd.get("action") == "get_sensors":
            # Close enough on the second detection frame to arrive via sonar
            dist = 30.0 if fake_det.calls >= 3 else 150.0
            return {"status": "ok", "left_cm": dist, "right_cm": dist}
        return {"status": "ok"}

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(system_tools, "_run_vision_motion", fake_run_motion)
    monkeypatch.setattr(system_tools, "_send_motor_command", fake_send_motor)

    result = system_tools.vision_come_here(bot)
    assert result == "I'm here!"
    # Used discrete 45-degree step-and-peek turn instead of blurry continuous spin
    assert len(step_turns) == 1
    assert step_turns[0]["action"] == "turn_right" and step_turns[0]["angle"] == 45
    assert any(c.get("action") == "drive_twist" and c["linear"] > 0 for c in motor_cmds)


def test_fast_vision_search_coco_vs_open_vocab_vlm_escalation(isolated_runtime, monkeypatch, tmp_path):
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=True)
    cup = fast_vision.Detection("cup", 41, 0.85, 0.10, 0.30, 0.25, 0.60)  # left
    fake_det = _FakeDetector([[cup], [cup]])
    monkeypatch.setattr(system_tools, "_CAMERA_DIR", str(tmp_path))
    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_to_file",
        lambda p, **k: (Path(p).write_bytes(b"\xff\xd8ok\xff\xd9"), (True, {"ok": True}))[1],
    )
    monkeypatch.setattr(system_tools, "_show_photo_overlay", lambda p, cb: None)
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(system_tools, "_send_motor_command", lambda cmd: {"status": "ok"})

    # 1. COCO item ("coffee mug" -> "cup") uses System 1 fast search with 0 VLM calls
    res = system_tools.vision_search_object("find my coffee mug", bot)
    assert "Found it!" in res and "to my left" in res
    assert fake_det.unloaded is True
    assert any(e["label"] == "coffee mug" and e["kind"] == "search" for e in world_state.load_world_state()["entries"])

    # 2. Open-vocabulary item ("car keys") escalates cleanly to System 2 VLM path
    vlm_called = []
    monkeypatch.setattr(system_tools, "_detect_camera_cmd", lambda: "rpicam-still")
    monkeypatch.setattr(
        system_tools,
        "_capture_nav_frame_with_retry",
        lambda cmd, pref, cb, ce: str(tmp_path / "vlm.jpg") if (tmp_path / "vlm.jpg").write_bytes(b"\xff\xd8x\xff\xd9") else None,
    )
    monkeypatch.setattr(
        system_tools,
        "_query_nav_vision_with_retry",
        lambda cb, p, prompt, cancel_event=None: (vlm_called.append(prompt), "YES_RIGHT")[1],
    )
    res_open = system_tools.vision_search_object("find my car keys", bot)
    assert "Found it!" in res_open and "to my right" in res_open
    assert len(vlm_called) == 1


def test_fast_vision_come_here_rollback_when_disabled(isolated_runtime, monkeypatch):
    bot = _make_nav_chatbot(fast_enabled=False, world_enabled=False)
    monkeypatch.setattr(system_tools, "_detect_camera_cmd", lambda: None)
    # With fast_tracker_enabled=false, must bypass fast tracker and hit legacy camera check
    assert system_tools.vision_come_here(bot) == "Camera not available."


# ---------------------------------------------------------------------------
# Rolling World-State Memory & Spatial Recall Prompt Injection
# ---------------------------------------------------------------------------


def test_world_state_ring_coalesce_ttl_and_recall_gating(isolated_runtime):
    t0 = 1000.0
    # Record object + coalesce within 5s
    assert world_state.record_entry("object", "cup", side="left", confidence=0.8, now=t0)
    assert world_state.record_entry("object", "cup", side="left", confidence=0.92, now=t0 + 2.0)
    st = world_state.load_world_state(now=t0 + 3.0)
    assert len(st["entries"]) == 1
    assert st["entries"][0]["confidence"] == 0.92

    # Record scene and obstacle
    world_state.record_scene("A desk with a laptop and a warm mug.", now=t0 + 10.0)
    world_state.record_obstacle("right", distance_cm=17.4, now=t0 + 12.0)

    # Spatial recall gating: positive vs normal chat (zero bloat on normal chat)
    assert world_state.is_spatial_recall_question("Did you see my cup?") is True
    assert world_state.is_spatial_recall_question("What is around you?") is True
    assert world_state.is_spatial_recall_question("What blocked you?") is True
    assert world_state.is_spatial_recall_question("Where is my mug?") is True
    assert world_state.is_spatial_recall_question("Tell me a joke") is False
    assert world_state.is_spatial_recall_question("What is the capital of Egypt?") is False
    assert world_state.is_spatial_recall_question("Did you see the game?") is False
    assert world_state.is_spatial_recall_question("Have you seen that movie?") is False
    assert world_state.is_spatial_recall_question("Did you see the news today?") is False

    # Compact prompt formatting bounded by MAX_PROMPT_CHARS
    ctx = world_state.format_prompt_context(now=t0 + 30.0)
    assert "cup (left)" in ctx
    assert "obstacle on right at 17 cm" in ctx
    assert "last camera view: A desk with a laptop" in ctx
    assert len(ctx) <= world_state.MAX_PROMPT_CHARS

    # TTL expiry prunes old entries cleanly
    assert world_state.format_prompt_context(ttl_seconds=60.0, now=t0 + 120.0) == ""

    # Ring bound respected
    for i in range(25):
        world_state.record_entry("object", f"item_{i}", side="center", max_entries=10, now=t0 + 200.0 + i * 6.0)
    bounded = world_state.load_world_state(now=t0 + 400.0)
    assert len(bounded["entries"]) == 10
    assert bounded["entries"][-1]["label"] == "item_24"


def test_chatbot_injects_world_state_only_on_spatial_recall_and_records_scene(
    chatbot_module, isolated_runtime, monkeypatch, tmp_path
):
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    bot = chatbot_module.AIChatBot()
    bot.config["world_state"] = {"enabled": "true", "max_entries": "20", "ttl_seconds": "600"}
    bot.streaming_llm_enabled = False
    bot.tts_streaming_enabled = False
    monkeypatch.setattr(bot, "update_display", lambda *a, **k: None)
    monkeypatch.setattr(bot, "update_qa_display", lambda *a, **k: None)
    monkeypatch.setattr(bot, "speak_answer", lambda *a, **k: None)
    monkeypatch.setattr(bot, "_return_to_idle_state", lambda *a, **k: None)

    # 1. describe_image records scene to world_state
    img = tmp_path / "snap.jpg"
    img.write_bytes(b"\xff\xd8fake\xff\xd9")
    monkeypatch.setattr(
        bot,
        "ollama_chat",
        lambda messages, **kw: {"message": {"content": "A wooden desk with a silver laptop."}},
    )
    bot.describe_image(str(img))
    st = world_state.load_world_state()
    assert st["last_scene"] is not None
    assert "wooden desk" in st["last_scene"]["summary"]

    # 2. Normal chat gets NO world_state injection; specific recall uses grounded prompt;
    # general recall / surroundings answer deterministically without LLM!
    captured_messages = []
    spoken_answers = []

    def fake_chat(messages, **kw):
        captured_messages.append(messages)
        return {"message": {"content": "Yes, I saw a silver laptop on a wooden desk."}}

    monkeypatch.setattr(bot, "ollama_chat", fake_chat)
    monkeypatch.setattr(bot, "speak_answer", lambda txt, **k: spoken_answers.append(txt))

    # Normal chat -> LLM called with NO room memory
    bot.answer_question("Tell me a fun fact about Mars")
    assert len(captured_messages) == 1
    assert "Recent robot room memory" not in str(captured_messages[0])

    # General recall ("what did you see earlier?") -> deterministic direct answer, 0 extra LLM calls
    bot.answer_question("What did you see earlier?")
    assert len(captured_messages) == 1
    assert "wooden desk" in spoken_answers[-1]

    # Specific recall ("did you see a laptop?") -> grounded physical-robot user prompt to LLM
    bot.answer_question("Did you see a laptop?")
    assert len(captured_messages) == 2
    user_msg = captured_messages[1][-1]["content"]
    assert "physical wheeled home robot" in user_msg
    assert "Never say you lack a physical body" in user_msg
    assert "wooden desk" in user_msg

    # Live surroundings ("what is around you?") -> deterministic live sensor + vision answer, 0 extra LLM calls
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: {"status": "ok", "distance_left_cm": 120.0, "distance_right_cm": 19.5},
    )
    bot.config["camera"]["hub_enabled"] = "false"
    bot.answer_question("What is around you?")
    assert len(captured_messages) == 2
    assert "20 centimeters" in spoken_answers[-1]
    assert "physical body" not in spoken_answers[-1].lower()


def test_fast_vision_cancel_stops_motors_and_unloads_detector(isolated_runtime, monkeypatch):
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=False)
    fake_det = _FakeDetector([[]])
    cancel_ev = threading.Event()
    motor_cmds = []

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)

    def grab_then_cancel(timeout=1.5, cancel_event=None):
        cancel_ev.set()
        return None, {"ok": False, "error": "cancelled"}

    monkeypatch.setattr(camera_hub, "hub_capture_lores_rgb", grab_then_cancel)
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: (motor_cmds.append(cmd), {"status": "ok"})[1],
    )

    assert system_tools.vision_come_here(bot, cancel_event=cancel_ev) == "Coming to you cancelled."
    assert fake_det.unloaded is True
    assert any(c.get("action") == "stop" for c in motor_cmds)

    cancel_ev2 = threading.Event()
    fake_det2 = _FakeDetector([[]])
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det2)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (cancel_ev2.set(), (None, {"ok": False, "error": "cancelled"}))[1],
    )
    assert system_tools.vision_search_object("find my bottle", bot, cancel_event=cancel_ev2) == "Search cancelled."
    assert fake_det2.unloaded is True


def test_world_state_is_enabled_config_helper(tmp_path):
    cfg_on = tmp_path / "on.ini"
    cfg_on.write_text("[world_state]\nenabled = true\n", encoding="utf-8")
    cfg_off = tmp_path / "off.ini"
    cfg_off.write_text("[world_state]\nenabled = false\n", encoding="utf-8")
    assert world_state.is_enabled(str(cfg_on)) is True
    assert world_state.is_enabled(str(cfg_off)) is False
    assert world_state.is_enabled(str(tmp_path / "missing.ini")) is False


def test_fast_vision_cancel_during_inference_prevents_motor_command(isolated_runtime, monkeypatch):
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=False)
    cancel_ev = threading.Event()
    motor_cmds = []

    class _CancelDuringInferDetector:
        model_path = "/fake/yolo11n_320.onnx"
        conf_threshold = 0.35
        unloaded = False

        def is_available(self):
            return True

        def detect_rgb24(self, *a, **k):
            # Simulate K1 / voice stop arriving mid-inference
            cancel_ev.set()
            return [fast_vision.Detection("person", 0, 0.95, 0.4, 0.2, 0.6, 0.5)]

        def unload(self):
            self.unloaded = True

    det = _CancelDuringInferDetector()
    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: det)
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: (motor_cmds.append(cmd), {"status": "ok"})[1],
    )

    res = system_tools.vision_come_here(bot, cancel_event=cancel_ev)
    assert res == "Coming to you cancelled."
    assert det.unloaded is True
    assert not any(c.get("action") == "drive_twist" for c in motor_cmds)


def test_fast_vision_distinguishes_obstacle_blocked_from_motor_unavailable(isolated_runtime, monkeypatch):
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=False)
    fake_det = _FakeDetector([[fast_vision.Detection("person", 0, 0.9, 0.4, 0.2, 0.6, 0.5)]])
    motor_cmds = []

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: (
            motor_cmds.append(cmd),
            {"status": "ok", "distance_left_cm": 80.0, "distance_right_cm": 80.0}
            if cmd.get("action") == "get_sensors"
            else {"status": "blocked", "message": "Obstacle detected ahead"},
        )[1],
    )

    res = system_tools.vision_come_here(bot)
    assert "obstacle" in res.lower()
    assert "unavailable" not in res.lower()
    assert fake_det.unloaded is True
    # Must NOT send a conflicting stop that cancels motor-controller avoidance
    assert not any(c.get("action") == "stop" for c in motor_cmds)


def test_read_min_ultrasonic_cm_handles_real_get_sensors_payload(monkeypatch):
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: {"status": "ok", "distance_left_cm": 72.4, "distance_right_cm": 41.2},
    )
    assert system_tools._read_min_ultrasonic_cm() == 41.2

    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: {"status": "ok", "left_cm": 28.0, "right_cm": 999.0},
    )
    assert system_tools._read_min_ultrasonic_cm() == 28.0


def test_world_state_concurrent_updates_preserve_all_writers(isolated_runtime):
    """Concurrent obstacle + object writers must not lose updates under flock."""
    errors = []

    def writer_a():
        try:
            for i in range(8):
                world_state.record_entry("object", f"obj_{i}", side="left", max_entries=30)
        except Exception as exc:
            errors.append(exc)

    def writer_b():
        try:
            for i in range(8):
                world_state.record_entry("search", f"item_{i}", side="right", max_entries=30)
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=writer_a)
    t2 = threading.Thread(target=writer_b)
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    assert errors == []
    st = world_state.load_world_state()
    labels = {e["label"] for e in st["entries"]}
    assert len(labels) == 16


def test_world_state_spatial_answers_surroundings_and_obstacle(isolated_runtime):
    t0 = 2000.0
    dets = [
        fast_vision.Detection("person", 0, 0.91, 0.4, 0.2, 0.6, 0.7),
        fast_vision.Detection("couch", 57, 0.75, 0.65, 0.4, 0.95, 0.8),
    ]
    ans = world_state.answer_surroundings(live_detections=dets, left_cm=120.0, right_cm=19.8, now=t0)
    assert "a person straight ahead" in ans
    assert "a couch to my right" in ans
    assert "20 centimeters" in ans

    world_state.record_obstacle("left", distance_cm=18.2, now=t0)
    obs_ans = world_state.answer_obstacle_recall(now=t0 + 25.0)
    assert "left side" in obs_ans and "18 centimeters" in obs_ans


def test_fast_vision_search_step_and_peek_smart_direction_and_heading_restore(isolated_runtime, monkeypatch):
    """When world_state saw cup on the left, step-and-peek turns left and restores heading on miss."""
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=True)
    world_state.record_entry("object", "cup", side="left", confidence=0.8)

    fake_det = _FakeDetector([[]])
    turns = []

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(
        system_tools,
        "_run_vision_motion",
        lambda cmd, ce: (turns.append(cmd), {"status": "stopped"})[1],
    )
    monkeypatch.setattr(system_tools, "_send_motor_command", lambda cmd: {"status": "ok"})

    res = system_tools.vision_search_object("find my coffee mug", bot)
    assert "couldn't find" in res.lower()
    assert fake_det.unloaded is True
    # 7 turns between 8 positions + 1 final turn = 8x 45 deg = 360 deg exact heading restore
    assert len(turns) == 8
    assert all(t["action"] == "turn_left" and t["angle"] == 45 for t in turns)


def test_fast_vision_come_here_restores_heading_on_miss(isolated_runtime, monkeypatch):
    """When come-here scans 8 headings without finding a person, it completes 360 deg back to start."""
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=False)
    fake_det = _FakeDetector([[]])
    turns = []

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(
        system_tools,
        "_run_vision_motion",
        lambda cmd, ce: (turns.append(cmd), {"status": "stopped"})[1],
    )
    monkeypatch.setattr(system_tools, "_send_motor_command", lambda cmd: {"status": "ok"})

    res = system_tools.vision_come_here(bot)
    assert "couldn't find you" in res.lower()
    assert fake_det.unloaded is True
    # 7 step turns + 1 final heading-restore turn = 8 x 45 deg = 360 deg
    assert len(turns) == 8
    assert all(t["action"] == "turn_right" and t["angle"] == 45 for t in turns)


def test_fast_vision_come_here_rejects_false_positive_furniture_via_vlm(isolated_runtime, monkeypatch):
    """Immediate frame-1 arrival on a couch backrest is rejected by VLM so the robot turns and finds the real person."""
    bot = _make_nav_chatbot(fast_enabled=True, world_enabled=False)
    couch_fp = fast_vision.Detection("person", 0, 0.72, 0.0, 0.02, 0.99, 0.98)
    real_person_far = fast_vision.Detection("person", 0, 0.90, 0.35, 0.25, 0.65, 0.75)
    real_person_close = fast_vision.Detection("person", 0, 0.94, 0.30, 0.02, 0.70, 0.95)
    # Frame 1: couch FP at heading 0 -> VLM says NO -> turns 45 deg -> sees real person and approaches -> arrives
    fake_det = _FakeDetector([
        [couch_fp],
        [real_person_far],
        [real_person_far],
        [real_person_far],
        [real_person_close],
    ])
    turns = []
    vlm_calls = []

    monkeypatch.setattr(camera_hub, "hub_available", lambda timeout=0.4: True)
    monkeypatch.setattr(
        camera_hub,
        "hub_capture_lores_rgb",
        lambda timeout=1.5, cancel_event=None: (b"\x00" * (320 * 240 * 3), {"width": 320, "height": 240}),
    )
    monkeypatch.setattr(fast_vision, "check_resource_budget", lambda: (True, "ok"))
    monkeypatch.setattr(system_tools, "_get_fast_detector", lambda settings: fake_det)
    monkeypatch.setattr(
        system_tools,
        "_verify_person_with_vlm",
        lambda cb, ce: (vlm_calls.append(True), False)[1],
    )
    monkeypatch.setattr(
        system_tools,
        "_run_vision_motion",
        lambda cmd, ce: (turns.append(cmd), {"status": "stopped"})[1],
    )
    monkeypatch.setattr(
        system_tools,
        "_send_motor_command",
        lambda cmd: (
            {"status": "ok", "distance_left_cm": 48.0, "distance_right_cm": 50.0}
            if cmd.get("action") == "get_sensors"
            else {"status": "ok"}
        ),
    )

    res = system_tools.vision_come_here(bot)
    assert res == "I'm here!"
    # VLM rejected the frame-1 couch FP once; after 3 approach frames on real_person_far, arrival needed no VLM
    assert len(vlm_calls) == 1
    assert len(turns) == 1
    assert turns[0]["angle"] == 45
    assert fake_det.unloaded is True
