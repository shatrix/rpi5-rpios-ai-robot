"""Mocked E2E tests: real HTTP stub llama-server + real Unix socket + real robot_ipc."""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import MagicMock

import filler_audio
import pytest
import robot_ipc


class StubLlamaState:
    def __init__(self):
        self.mode = "text"
        self.delay = 0.0
        self.requests = []


@pytest.fixture
def stub_llama_server():
    state = StubLlamaState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            if self.path == "/health":
                body = json.dumps({"status": "ok"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            state.requests.append(payload)

            if state.delay > 0:
                time.sleep(state.delay)

            if state.mode == "error":
                self.send_response(500)
                self.end_headers()
                return

            if state.mode == "tool_volume":
                resp = {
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
            elif state.mode == "vision":
                resp = {
                    "choices": [
                        {"message": {"role": "assistant", "content": "A desk with a mug."}}
                    ]
                }
            else:
                resp = {
                    "choices": [
                        {"message": {"role": "assistant", "content": "Cairo is the capital of Egypt."}}
                    ]
                }

            body = json.dumps(resp).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", state
    finally:
        server.shutdown()
        server.server_close()


def _build_e2e_bot(chatbot_module, isolated_runtime, tmp_path, monkeypatch, server_url):
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)

    bot = chatbot_module.AIChatBot()
    bot.llm_backend = "llamacpp"
    bot.llamacpp_url = server_url
    bot.llamacpp_model = "qwen3.5"
    bot.llamacpp_timeout = 10
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.WAKE_LISTENING)

    # Wire real FillerAudioPlayer with fast delays and fake aplay
    cache_dir = tmp_path / "fillers"
    cache_dir.mkdir(exist_ok=True)
    player = filler_audio.FillerAudioPlayer(
        enabled=True,
        phrases=["Hmm..."],
        initial_delay=0.05,
        repeat_min=0.2,
        repeat_max=0.2,
        max_count=2,
        cache_dir=str(cache_dir),
        audio_device="plughw:0,0",
        tts_lock=bot.tts_lock,
        on_play_start=bot._on_filler_play_start,
        on_play_end=bot._on_filler_play_end,
    )
    with open(player.wav_path_for("Hmm..."), "wb") as f:
        f.write(b"RIFF" + b"\x00" * 100)
    bot.filler_player = player
    return bot


def test_chatbot_e2e_text_filler_tool_vision_error_and_socket(
    chatbot_module, isolated_runtime, tmp_path, monkeypatch, stub_llama_server
):
    server_url, stub = stub_llama_server
    bot = _build_e2e_bot(chatbot_module, isolated_runtime, tmp_path, monkeypatch, server_url)
    state_file = str(isolated_runtime / "state.json")

    spoken = []
    filler_starts = []
    orig_filler_start = bot._on_filler_play_start

    def track_filler(phrase):
        filler_starts.append(phrase)
        orig_filler_start(phrase)

    bot.filler_player.on_play_start = track_filler

    def fake_speak_run(cmd, **kwargs):
        if cmd and cmd[0] == "speak":
            spoken.append(cmd[1])
            # Assert filler playback has stopped before TTS starts (no overlap)
            assert bot.filler_player._active_session is None
        m = MagicMock()
        m.returncode = 0
        return m

    class FastAplay:
        def poll(self):
            return 0

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(chatbot_module.subprocess, "run", fake_speak_run)
    monkeypatch.setattr(filler_audio.subprocess, "Popen", lambda *a, **kw: FastAplay())

    # 1. Slow text query -> triggers filler -> cancels cleanly -> speaks answer -> returns idle
    stub.mode = "text"
    stub.delay = 0.14
    bot.answer_question("What is the capital of Egypt?")
    assert len(filler_starts) >= 1
    assert spoken[-1] == "Cairo is the capital of Egypt."
    assert robot_ipc.read_display_state(state_file)["state"] == "wake_listening"

    # 2. Tool call ("set volume too fifty") -> executes set_volume(50)
    vol_calls = []
    monkeypatch.setattr(
        chatbot_module,
        "execute_tool",
        lambda name, args: (vol_calls.append((name, args)) or f"Volume set to {args.get('percent')}%"),
    )
    stub.mode = "tool_volume"
    stub.delay = 0.0
    bot.answer_question("set volume too fifty")
    assert vol_calls == [("set_volume", {"percent": 50})]
    assert "50 percent" in spoken[-1]

    # 3. Vision describe_image sends base64 image_url payload to stub llama-server
    img = tmp_path / "cam.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0test-frame\xff\xd9")
    stub.mode = "vision"
    bot.describe_image(str(img))
    last_req = stub.requests[-1]
    user_parts = last_req["messages"][0]["content"]
    assert any(p.get("type") == "image_url" for p in user_parts)
    assert spoken[-1] == "A desk with a mug."

    # 4. HTTP 500 error -> emits confused event and recovers to wake_listening
    stub.mode = "error"
    bot.answer_question("trigger error")
    st_err = robot_ipc.read_display_state(state_file)
    assert st_err["state"] == "wake_listening"
    assert st_err["event"] == "confused"
    assert st_err["event_ts"] > 0.0

    # 5. Real Unix socket STATUS and RESET commands
    srv_thread = threading.Thread(target=bot.start_socket_server, daemon=True)
    srv_thread.start()
    sock_path = isolated_runtime / "ai-chatbot.sock"
    deadline = time.time() + 2.0
    while time.time() < deadline:
        if sock_path.exists():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                    probe.settimeout(0.2)
                    probe.connect(str(sock_path))
                break
            except OSError:
                pass
        time.sleep(0.01)
    assert sock_path.exists(), "chatbot socket did not appear"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(chatbot_module.SOCKET_PATH)
            s.sendall(b"STATUS")
            status = json.loads(s.recv(4096).decode())
        assert status["state"] == "wake_listening"
        assert status["conversation_length"] > 0

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(chatbot_module.SOCKET_PATH)
            s.sendall(b"RESET")
            assert s.recv(1024).decode() == "OK"
        assert len(bot.conversation_history) == 0
    finally:
        bot.shutdown_event.set()
        if bot.socket_server:
            srv = bot.socket_server
            bot.socket_server = None
            srv.close()
