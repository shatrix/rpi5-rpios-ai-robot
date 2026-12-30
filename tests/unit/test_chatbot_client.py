"""Unit tests for AIChatBot LLM/VLM client, payload encoding, and display state."""

import base64
import json
import threading
import time
from unittest.mock import MagicMock

import pytest
import robot_ipc
import system_tools


def _make_bot(chatbot_module, monkeypatch, backend="llamacpp"):
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    bot = chatbot_module.AIChatBot()
    bot.llm_backend = backend
    bot.llamacpp_url = "http://127.0.0.1:8080"
    bot.llamacpp_model = "qwen3.5"
    bot.llamacpp_timeout = 10
    return bot


def test_encode_messages_openai_text_and_image_file_path(chatbot_module, tmp_path, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    img = tmp_path / "frame.jpg"
    raw = b"\xff\xd8\xff\xe0fake-jpeg-bytes\xff\xd9"
    img.write_bytes(raw)

    encoded = bot._encode_messages_openai(
        [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "Describe this", "images": [str(img)]},
        ]
    )

    assert encoded[0] == {"role": "system", "content": "Be brief."}
    assert encoded[1]["role"] == "user"
    parts = encoded[1]["content"]
    expected_b64 = base64.b64encode(raw).decode("ascii")
    assert {"type": "text", "text": "Describe this"} in parts
    assert {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{expected_b64}"}} in parts


def test_llamacpp_chat_parses_text_and_json_string_tool_calls(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)

    # 1. Text response
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": "Cairo."}}]
    }
    bot._http_session = MagicMock()
    bot._http_session.post.return_value = fake_resp

    out = bot._llamacpp_chat([{"role": "user", "content": "Capital of Egypt?"}])
    assert out["message"]["content"] == "Cairo."

    # 2. Tool call response with JSON string arguments
    fake_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "set_volume",
                                "arguments": '{"percent": 50}',
                            },
                        }
                    ],
                }
            }
        ]
    }
    out_tool = bot._llamacpp_chat(
        [{"role": "user", "content": "set volume too fifty"}],
        tools=[{"type": "function", "function": {"name": "set_volume"}}],
    )
    tc = out_tool["message"]["tool_calls"][0]
    assert tc.function.name == "set_volume"
    assert tc.function.arguments == {"percent": 50}


def test_llamacpp_chat_handles_dict_arguments_and_http_error(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "motor_stop", "arguments": {"reason": "test"}}}
                    ],
                }
            }
        ]
    }
    bot._http_session = MagicMock()
    bot._http_session.post.return_value = fake_resp

    out = bot._llamacpp_chat([{"role": "user", "content": "stop"}])
    assert out["message"]["tool_calls"][0].function.arguments == {"reason": "test"}

    # HTTP error propagates cleanly
    fake_resp.raise_for_status.side_effect = RuntimeError("HTTP 500")
    with pytest.raises(RuntimeError, match="HTTP 500"):
        bot._llamacpp_chat([{"role": "user", "content": "hi"}])


def test_ollama_chat_dispatches_by_backend(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch, backend="llamacpp")
    llama_mock = MagicMock(return_value={"message": {"content": "from-llama"}})
    ollama_mock = MagicMock(return_value={"message": {"content": "from-ollama"}})
    monkeypatch.setattr(bot, "_llamacpp_chat", llama_mock)
    monkeypatch.setattr(bot, "_call_ollama", ollama_mock)

    res1 = bot.ollama_chat([{"role": "user", "content": "hi"}])
    assert res1["message"]["content"] == "from-llama"
    assert llama_mock.call_count == 1
    assert ollama_mock.call_count == 0

    monkeypatch.setattr(chatbot_module, "OLLAMA_AVAILABLE", True)
    bot.llm_backend = "ollama"
    bot.ollama_client = MagicMock()
    res2 = bot.ollama_chat([{"role": "user", "content": "hi"}])
    assert res2["message"]["content"] == "from-ollama"
    assert ollama_mock.call_count == 1


def test_display_state_and_confused_event_via_robot_ipc(chatbot_module, isolated_runtime, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    state_file = str(isolated_runtime / "state.json")

    bot.update_display("answering", "\U0001f914 Thinking...")
    st = robot_ipc.read_display_state(state_file)
    assert st["state"] == "answering"
    assert st["text"] == "Thinking..."
    assert st["owner"] == "chatbot"

    bot.trigger_display_event("confused")
    bot._return_to_idle_state()
    st_after = robot_ipc.read_display_state(state_file)
    assert st_after["event"] == "confused"
    assert st_after["event_ts"] > 0.0


def test_nav_vision_config_defaults_and_clamps(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    assert bot.get_nav_vision_resolution() == ("224", "168")
    assert bot.get_nav_capture_timeout_ms() == 50
    assert bot.get_nav_jpeg_quality() == 75
    assert bot.get_nav_immediate_capture() is True

    bot.config["camera"]["nav_capture_timeout_ms"] = "99999"
    bot.config["camera"]["nav_jpeg_quality"] = "0"
    bot.config["camera"]["nav_immediate_capture"] = "false"
    assert bot.get_nav_capture_timeout_ms() == 2000
    assert bot.get_nav_jpeg_quality() == 10
    assert bot.get_nav_immediate_capture() is False


def test_stop_recording_handoff_uses_captured_audio_file(chatbot_module, tmp_path, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    old_file = tmp_path / "old-recording.wav"
    new_file = tmp_path / "newer-recording.wav"
    bot.current_audio_file = str(old_file)
    bot.audio_buffer = [b"dummy-audio"]
    bot.is_recording = True
    bot.recording_source = "k1_button"
    bot.wake_word_enabled = True
    bot.state = chatbot_module.State.LISTENING

    seen = {}
    done = threading.Event()

    def fake_save(self, audio_data=None, audio_file=None):
        seen["save_args"] = (list(audio_data or []), audio_file)
        with open(audio_file, "wb") as f:
            f.write(b"RIFF" + b"\x00" * 1500)

    def fake_transcribe(self, audio_file=None):
        seen["transcribe_arg"] = audio_file
        # Simulate a newer recording taking over the shared attribute while worker runs
        self.current_audio_file = str(new_file)
        done.set()

    monkeypatch.setattr(chatbot_module.AIChatBot, "save_audio_buffer_to_wav", fake_save)
    monkeypatch.setattr(chatbot_module.AIChatBot, "transcribe_audio", fake_transcribe)

    bot.stop_recording()

    assert done.wait(2.0), "post-recording worker did not run"
    assert seen["save_args"] == ([b"dummy-audio"], str(old_file))
    assert seen["transcribe_arg"] == str(old_file)


def test_k1_start_recording_emergency_stops_when_motion_active(
    chatbot_module, isolated_runtime, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    motion_file = str(isolated_runtime / "motion.json")
    stopped = []
    monkeypatch.setattr(system_tools, "motor_stop", lambda: (stopped.append(True) or "Motors stopped"))
    spoken_notifications = []
    monkeypatch.setattr(bot, "speak_notification", lambda text: spoken_notifications.append(text))

    # Moving via motion.json: K1 press must stop instead of recording
    robot_ipc.update_motion_state("exploring", "none", force=True, motion_file=motion_file)
    assert bot.handle_command("START_RECORDING") == "STOPPED"
    assert stopped == [True]
    assert bot.is_recording is False
    assert bot.explore_active is False
    assert robot_ipc.read_motion_state(motion_file)["action"] == "stopped"
    # Wait briefly for async emergency-stop TTS notification
    deadline = time.monotonic() + 1.0
    while not spoken_notifications and time.monotonic() < deadline:
        time.sleep(0.01)
    assert spoken_notifications == ["Stopped."]

    # Immediate K1 bounce during post-stop lockout must not start recording
    assert bot.handle_command("START_RECORDING") == "STOPPED"
    assert bot.is_recording is False

    # Once post-stop lockout expires, K1 starts normal recording
    bot._k1_stop_lockout_until = 0.0
    bot.handle_command("START_RECORDING")
    assert bot.is_recording is True


def test_answer_question_absolute_volume_direct_asr_tolerant(
    chatbot_module, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.wake_word_enabled = False
    bot._llamacpp_chat = MagicMock(side_effect=AssertionError("LLM should not be called"))
    calls = []
    monkeypatch.setattr(
        chatbot_module,
        "set_volume",
        lambda pct: (calls.append(pct) or f"Volume set to {pct}%"),
    )
    spoken = []
    fake_proc = MagicMock()
    fake_proc.returncode = 0

    def fake_run(cmd, **kwargs):
        if cmd and cmd[0] == "speak":
            spoken.append(cmd[1])
        return fake_proc

    monkeypatch.setattr(chatbot_module.subprocess, "run", fake_run)
    bot.answer_question("sit volume to forty percent")
    assert calls == [40]
    assert spoken == ["Volume is set to 40 percent."]
    assert bot.conversation_history[-1] == {
        "role": "assistant",
        "content": "Volume is set to 40 percent.",
    }


def test_stop_motion_socket_command_stops_and_cancels(
    chatbot_module, isolated_runtime, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.explore_active = True
    stopped = []
    monkeypatch.setattr(system_tools, "motor_stop", lambda: (stopped.append(True) or "Motors stopped"))
    monkeypatch.setattr(bot, "speak_notification", lambda text: None)

    assert bot.handle_command("STOP_MOTION") == "OK"
    assert stopped == [True]
    assert bot.explore_active is False


def test_process_stop_controls_voice_phrase_triggers_emergency_stop(
    chatbot_module, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.explore_active = True
    bot.voice_stop_enabled = True
    bot.clap_stop_enabled = False
    stopped = []
    monkeypatch.setattr(system_tools, "motor_stop", lambda: (stopped.append(True) or "Motors stopped"))
    monkeypatch.setattr(bot, "speak_notification", lambda text: None)

    class FakeRecognizer:
        def __init__(self, *args, **kwargs):
            pass

        def AcceptWaveform(self, data):
            return False

        def PartialResult(self):
            return json.dumps({"partial": "stop"})

        def Result(self):
            return json.dumps({"text": "stop"})

    class FakeAudio:
        def tobytes(self):
            return b"\x00\x00" * 1280

    monkeypatch.setattr(chatbot_module, "KaldiRecognizer", FakeRecognizer)

    # Single partial frame is ignored; 2nd consecutive matching partial triggers stop
    assert bot.process_stop_controls(FakeAudio()) is False
    assert bot.process_stop_controls(FakeAudio()) is True
    bot._stop_control_thread.join(timeout=2.0)
    assert stopped == [True]
    assert bot.explore_active is False


def test_process_stop_controls_clap_triggers_emergency_stop(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.explore_active = True
    bot.voice_stop_enabled = False
    bot.clap_stop_enabled = True
    bot.clap_detector = MagicMock()
    bot.clap_detector.process.return_value = True
    stopped = []
    monkeypatch.setattr(system_tools, "motor_stop", lambda: (stopped.append(True) or "Motors stopped"))
    monkeypatch.setattr(bot, "speak_notification", lambda text: None)

    class FakeAudio:
        def tobytes(self):
            return b"\x00\x00" * 1280

    assert bot.process_stop_controls(FakeAudio()) is True
    bot._stop_control_thread.join(timeout=2.0)
    assert stopped == [True]
    assert bot.explore_active is False


def test_handle_command_explore_matches_voice_path(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    result_text = "Exploring. Say stop or double-clap."
    monkeypatch.setattr(system_tools, "motor_explore", lambda: result_text)
    spoken = []
    monkeypatch.setattr(bot, "speak_answer", lambda text: spoken.append(text))

    assert bot.handle_command("EXPLORE") == result_text
    assert bot.explore_active is True
    assert spoken == [result_text]
    assert bot.conversation_history[-1] == {"role": "assistant", "content": result_text}


def test_handle_command_text_query_queues_worker_and_hides_text_in_logs(
    chatbot_module, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    done = threading.Event()
    seen = {}

    def fake_answer(text):
        seen["text"] = text
        seen["state"] = bot.state.value
        done.set()

    monkeypatch.setattr(bot, "answer_question", fake_answer)
    logs = []
    monkeypatch.setattr(bot, "log", lambda msg, level="INFO": logs.append(str(msg)))

    assert bot.handle_command("TEXT_QUERY:   what   time is it?  ") == "QUEUED"
    assert done.wait(2.0)
    assert seen["text"] == "what time is it?"
    assert seen["state"] == "transcribing"
    assert any("TEXT_QUERY accepted" in line for line in logs)
    assert not any("what time is it" in line for line in logs)
    assert not any("what   time" in line for line in logs)


def test_handle_command_text_query_guards_state_and_bounds(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.SPEAKING)
    assert bot.handle_command("TEXT_QUERY: hello") == "BUSY: speaking"

    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    assert bot.handle_command("TEXT_QUERY:    ") == "EMPTY"
    assert bot.handle_command("TEXT_QUERY: " + "x" * 501) == "TOO_LONG"


def test_handle_command_text_query_worker_error_recovers_to_idle(
    chatbot_module, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    recovered = threading.Event()

    def failing_answer(text):
        raise RuntimeError("boom")

    monkeypatch.setattr(bot, "answer_question", failing_answer)
    monkeypatch.setattr(bot, "trigger_display_event", lambda event: None)
    monkeypatch.setattr(bot, "_return_to_idle_state", lambda: recovered.set())

    assert bot.handle_command("TEXT_QUERY: hello") == "QUEUED"
    assert recovered.wait(2.0)


def test_handle_command_announce_queues_speech_in_order(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    calls = []
    done = threading.Event()

    def fake_speak(text, allow_follow_up=True):
        calls.append((text, allow_follow_up))
        if len(calls) == 2:
            done.set()

    monkeypatch.setattr(bot, "speak_answer", fake_speak)
    logs = []
    monkeypatch.setattr(bot, "log", lambda msg, level="INFO": logs.append(str(msg)))

    assert bot.handle_command("ANNOUNCE: Pairing mode. Scan the QR code.") == "QUEUED"
    assert bot.handle_command("ANNOUNCE: Your phone is now paired.") == "QUEUED"
    assert done.wait(2.0)
    assert calls == [
        ("Pairing mode. Scan the QR code.", False),
        ("Your phone is now paired.", False),
    ]
    assert not any("Scan the QR code" in line for line in logs)
    assert bot.handle_command("ANNOUNCE:   ") == "EMPTY"


def test_handle_command_power_prep_stops_quietly(chatbot_module, monkeypatch):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    bot.explore_active = True
    stopped = []
    notifications = []
    monkeypatch.setattr(system_tools, "motor_stop", lambda: (stopped.append(True) or "Motors stopped"))
    monkeypatch.setattr(bot, "speak_notification", lambda text: notifications.append(text))

    assert bot.handle_command("POWER_PREP") == "OK"
    assert stopped == [True]
    assert notifications == []
    assert bot.explore_active is False
    assert bot.state == chatbot_module.State.WAKE_LISTENING
    assert robot_ipc.read_motion_state()["action"] == "stopped"


def test_stop_controls_respects_tts_cooldown_and_reset_cancels_turn(
    chatbot_module, monkeypatch
):
    bot = _make_bot(chatbot_module, monkeypatch)
    bot.explore_active = True
    bot.voice_stop_enabled = True
    bot.clap_stop_enabled = True
    bot.tts_cooldown_until = time.time() + 5.0
    bot.clap_detector = MagicMock()
    bot.clap_detector.process.return_value = True

    class FakeAudio:
        def tobytes(self):
            return b"\x00\x00" * 1280

    # Must ignore audio while TTS cooldown is active so robot doesn't self-stop
    assert bot.process_stop_controls(FakeAudio()) is False
    assert bot.explore_active is True

    # RESET cancels active turn and CAMERA_CAPTURE queues asynchronously
    tid = bot._begin_turn("active")
    cancel_ev = bot._get_turn_cancel_event(tid)
    assert bot.handle_command("RESET") == "OK"
    assert cancel_ev.is_set() is True

    captured = threading.Event()
    monkeypatch.setattr(bot, "capture_camera", lambda: captured.set())
    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    assert bot.handle_command("CAMERA_CAPTURE") == "QUEUED"
    assert captured.wait(2.0)

    # cleanup() is idempotent when called twice
    bot.cleanup()
    bot.cleanup()
