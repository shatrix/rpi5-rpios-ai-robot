"""Unit tests for AIChatBot LLM/VLM client, payload encoding, and display state."""

import base64
import threading
from unittest.mock import MagicMock

import pytest
import robot_ipc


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
