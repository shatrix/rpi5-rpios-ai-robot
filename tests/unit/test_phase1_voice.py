"""Phase 1 tests: follow-up, cancellation, streaming TTS/LLM, async actions."""

import json
import os
import stat
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import robot_ipc
import tts_stream


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _make_fake_audio_tools(tmp_path):
    piper = tmp_path / "fake_piper.py"
    _write_executable(
        piper,
        "#!/usr/bin/env python3\n"
        "import sys, time, wave\n"
        "args = sys.argv[1:]\n"
        "out = args[args.index('--output_file') + 1]\n"
        "text = sys.stdin.read().strip()\n"
        "if not text:\n"
        "    sys.exit(2)\n"
        "delay = float(__import__('os').environ.get('FAKE_PIPER_DELAY', '0'))\n"
        "if delay: time.sleep(delay)\n"
        "with wave.open(out, 'wb') as wf:\n"
        "    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)\n"
        "    wf.writeframes(b'\\x00\\x00' * 160)\n",
    )
    aplay = tmp_path / "fake_aplay.py"
    _write_executable(
        aplay,
        "#!/usr/bin/env python3\n"
        "import os, sys, time\n"
        "delay = float(os.environ.get('FAKE_APLAY_DELAY', '0.02'))\n"
        "time.sleep(delay)\n"
        "sys.exit(0)\n",
    )
    return str(piper), str(aplay)


def test_sentence_chunker_streams_sentences_and_flushes_remainder():
    chunker = tts_stream.SentenceChunker(min_clause_chars=24, max_chunk_chars=80)
    chunks = []
    for token in ["Hello", " there", ". ", "How", " are", " you", "?"]:
        chunks.extend(chunker.feed(token))
    chunks.extend(chunker.flush())
    assert chunks == ["Hello there.", "How are you?"]

    chunker2 = tts_stream.SentenceChunker(min_clause_chars=10, max_chunk_chars=40)
    out = chunker2.feed("Okay, moving forward for two seconds.") + chunker2.flush()
    assert out == ["Okay, moving forward for two seconds."] or len(out) >= 1
    assert "".join(out).replace(" ", "") == "Okay,movingforwardfortwoseconds."

    chunker3 = tts_stream.SentenceChunker(min_clause_chars=100, max_chunk_chars=100)
    assert chunker3.feed("unfinished thought") == []
    assert chunker3.flush() == ["unfinished thought"]


def test_tts_streamer_plays_queued_sentences_in_order(tmp_path):
    piper, aplay = _make_fake_audio_tools(tmp_path)
    streamer = tts_stream.TTSStreamer(
        piper_bin=piper,
        voice_model=str(tmp_path / "voice.onnx"),
        audio_device="default",
        output_dir=str(tmp_path),
        aplay_bin=aplay,
    )
    assert streamer.enqueue("First sentence.")
    assert streamer.enqueue("Second sentence.")
    streamer.finish()
    assert streamer.wait(timeout=5.0) is True
    assert streamer.spoken_sentences() == ["First sentence.", "Second sentence."]
    assert streamer.spoken_text() == "First sentence. Second sentence."
    assert streamer.errors == []
    assert streamer.first_audio_latency_ms >= 0


def test_tts_streamer_cancel_stops_active_playback_and_drops_pending(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_APLAY_DELAY", "5")
    piper, aplay = _make_fake_audio_tools(tmp_path)
    streamer = tts_stream.TTSStreamer(
        piper_bin=piper,
        voice_model=str(tmp_path / "voice.onnx"),
        audio_device="default",
        output_dir=str(tmp_path),
        aplay_bin=aplay,
    )
    streamer.enqueue("Long sentence one.")
    streamer.enqueue("Long sentence two.")
    streamer.finish()
    # Wait until aplay has started the first sentence
    deadline = time.time() + 3.0
    while time.time() < deadline and streamer._first_audio_ms is None:
        time.sleep(0.02)
    assert streamer._first_audio_ms is not None
    t0 = time.monotonic()
    streamer.cancel()
    assert streamer.wait(timeout=2.0) is True
    assert (time.monotonic() - t0) < 1.5
    assert streamer.was_cancelled is True
    # The in-flight sentence was killed before completion; no completed sentences recorded
    assert streamer.spoken_sentences() == []


def test_split_sentences_helper_handles_empty_and_long_text():
    assert tts_stream.split_sentences("") == []
    chunks = tts_stream.split_sentences("One. Two! Three?", min_clause_chars=100)
    assert chunks == ["One.", "Two!", "Three?"]


def _write_phase1_config(tmp_path, extra=""):
    config = tmp_path / "config.ini"
    config.write_text(
        "[telemetry]\nenabled = false\n"
        "[conversation]\n"
        "follow_up_enabled = true\n"
        "follow_up_timeout = 0.25\n"
        "post_tts_listen_delay = 0.03\n"
        "pre_roll_seconds = 0.3\n"
        "wake_chime_mode = off\n"
        "exit_phrases = that's all | thank you | stop listening\n"
        "[streaming]\n"
        "llm_stream = false\n"
        "tts_streaming = false\n"
        "[behavior]\n"
        "chat_history_timeout = 300\n"
        "max_history_messages = 10\n"
        "[llm]\n"
        "temperature = 0.7\n"
        "max_tokens = 60\n"
        "num_ctx = 2048\n"
        "[wake_word]\n"
        "enabled = true\n"
        "model_path = /nonexistent/wake.onnx\n"
        "threshold = 0.5\n"
        "feedback_sound = /nonexistent/wake.wav\n"
        "wake_command_timeout = 0.5\n"
        "refractory_seconds = 2.0\n"
        "vad_trigger_level = 2\n"
        "silence_threshold = 1.5\n"
        "max_recording_time = 10\n"
        "audio_auto_gain = 0\n"
        "audio_noise_suppression = 0\n"
        "[fillers]\nenabled = false\n"
        + extra,
        encoding="utf-8",
    )
    return config


def _make_phase1_bot(chatbot_module, tmp_path, monkeypatch, extra=""):
    config = _write_phase1_config(tmp_path, extra)
    monkeypatch.setattr(chatbot_module, "CONFIG_FILE", str(config))
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    monkeypatch.setattr(chatbot_module.subprocess, "run", lambda *a, **kw: fake_proc)
    bot = chatbot_module.AIChatBot()
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    return bot


def test_follow_up_window_opens_after_reply_and_cleans_up(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    monkeypatch.setattr(chatbot_module, "SILERO_VAD_AVAILABLE", False)
    bot.speak_answer("Hello there.")
    deadline = time.time() + 1.0
    while time.time() < deadline:
        if bot.state == chatbot_module.State.FOLLOW_UP and bot.is_recording:
            break
        time.sleep(0.01)
    assert bot.state == chatbot_module.State.FOLLOW_UP
    assert bot.is_recording is True
    assert bot.recording_source == "follow_up"
    assert bot._turn_is_current(bot.current_turn_id)
    # Simulate follow-up timeout cleanup
    bot._cleanup_recording("No follow-up speech detected")
    assert bot.is_recording is False
    assert bot.state == chatbot_module.State.WAKE_LISTENING
    assert bot._turn_active is False


def test_follow_up_disabled_keeps_wake_listening(chatbot_module, tmp_path, monkeypatch):
    config = _write_phase1_config(tmp_path).read_text(encoding="utf-8")
    config = config.replace("follow_up_enabled = true", "follow_up_enabled = false")
    cfg_path = tmp_path / "config-off.ini"
    cfg_path.write_text(config, encoding="utf-8")
    monkeypatch.setattr(chatbot_module, "CONFIG_FILE", str(cfg_path))
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    monkeypatch.setattr(chatbot_module.subprocess, "run", lambda *a, **kw: fake_proc)
    bot = chatbot_module.AIChatBot()
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.WAKE_LISTENING)
    bot.speak_answer("Hello.")
    time.sleep(0.08)
    assert bot.state == chatbot_module.State.WAKE_LISTENING
    assert bot.is_recording is False
    assert bot._follow_up_timer is None


def test_follow_up_skipped_when_motion_active(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    monkeypatch.setattr(bot, "is_motion_active", lambda: True)
    assert bot._schedule_follow_up() is False


def test_exit_phrase_matching_and_naturalized_responses(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    assert bot._is_exit_phrase("that's all") is True
    assert bot._is_exit_phrase("That's all!") is True
    assert bot._is_exit_phrase("thank you") is True
    assert bot._is_exit_phrase("thanks for the help") is False
    assert bot._naturalize_response("The current time is 02:30 PM") == "It's 02:30 PM."
    assert bot._naturalize_response("Volume set to 50%") == "Volume is set to 50 percent."
    assert bot._naturalize_response("Motors stopped") == "Stopped."
    assert bot._naturalize_response("Okay, moving forward.") == "Okay, moving forward."


def test_k1_interrupts_active_speaking_cancels_turn_and_starts_recording(
    chatbot_module, tmp_path, monkeypatch
):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    old_turn = bot._begin_turn("wake_word")
    old_cancel = bot._turn_cancel_event
    fake_streamer = MagicMock()
    fake_streamer.cancel = MagicMock()
    bot._tts_streamer = fake_streamer
    bot.state = chatbot_module.State.SPEAKING
    monkeypatch.setattr(bot, "is_motion_active", lambda: False)
    started = []
    real_start = bot.start_recording

    def track_start():
        started.append(True)
        real_start()

    monkeypatch.setattr(bot, "start_recording", track_start)
    bot.handle_command("START_RECORDING")
    assert old_cancel.is_set() is True
    assert fake_streamer.cancel.called
    assert bot.current_turn_id != old_turn
    assert started == [True]
    assert bot.state == chatbot_module.State.LISTENING
    assert bot.is_recording is True
    assert bot.recording_source == "k1_button"
    # cleanup
    bot._cleanup_recording("test done")
    bot._cancel_follow_up_timer()


def test_k1_prepends_ring_buffer_pre_roll(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    bot.ring_buffer.extend([b"a", b"b", b"c", b"d", b"e", b"f"])
    bot.start_recording()
    assert bot.audio_buffer == [b"c", b"d", b"e", b"f"]
    assert bot.recording_source == "k1_button"
    bot._cleanup_recording("test done")


def test_recording_watchdog_recovers_stuck_recording_fully(
    chatbot_module, tmp_path, monkeypatch
):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    bot.wake_word_running = True
    bot._begin_turn("wake_word")
    bot.state = chatbot_module.State.LISTENING
    bot.is_recording = True
    bot.recording_source = "wake_word"
    bot.recording_start_time = time.time() - 30
    bot.recording_duration = 10.0
    bot.audio_buffer = [b"stuck-audio"]
    bot.silero_vad = object()
    bot.wake_detected_time = time.time() - 30
    bot.speech_started = False
    bot.last_speech_time = None
    bot.current_audio_file = str(tmp_path / "stuck.wav")
    bot.update_qa_display(listening=True)

    events = []
    monkeypatch.setattr(bot, "_metric_event", lambda event, **kw: events.append((event, kw)))
    sleeps = {"n": 0}

    def fake_sleep(_):
        sleeps["n"] += 1
        if sleeps["n"] >= 2:
            bot.wake_word_running = False

    monkeypatch.setattr(chatbot_module.time, "sleep", fake_sleep)
    bot.recording_watchdog()

    assert bot.state == chatbot_module.State.WAKE_LISTENING
    assert bot.is_recording is False
    assert bot.recording_source is None
    assert bot.recording_start_time is None
    assert bot.audio_buffer == []
    assert bot.silero_vad is None
    assert bot.wake_detected_time is None
    assert bot.speech_started is False
    assert bot.last_speech_time is None
    assert bot.current_audio_file is None
    assert bot._turn_active is False
    assert any(
        event == "recording_watchdog_recovery" and kw.get("was_recording") is True
        for event, kw in events
    )
    assert any(event == "recording_discarded" for event, _ in events)
    log_text = Path(chatbot_module.LOG_FILE).read_text(encoding="utf-8")
    assert "WATCHDOG: Recording stuck" in log_text
    assert "State: listening -> wake_listening" in log_text
    assert "LISTENING" not in Path(chatbot_module.QA_DISPLAY_FILE).read_text(encoding="utf-8")


def test_recording_watchdog_recovers_stale_listening_without_active_recording(
    chatbot_module, tmp_path, monkeypatch
):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    bot.wake_word_running = True
    bot._begin_turn("wake_word")
    bot.state = chatbot_module.State.LISTENING
    bot.is_recording = False
    bot.update_qa_display(listening=True)

    events = []
    monkeypatch.setattr(bot, "_metric_event", lambda event, **kw: events.append((event, kw)))
    clock = {"t": 1000.0}
    sleeps = {"n": 0}

    def fake_time():
        return clock["t"]

    def fake_sleep(_):
        clock["t"] += 3.0
        sleeps["n"] += 1
        if sleeps["n"] >= 4:
            bot.wake_word_running = False

    monkeypatch.setattr(chatbot_module.time, "time", fake_time)
    monkeypatch.setattr(chatbot_module.time, "sleep", fake_sleep)
    bot.recording_watchdog()

    assert bot.state == chatbot_module.State.WAKE_LISTENING
    assert bot._turn_active is False
    assert any(
        event == "recording_watchdog_recovery"
        and kw.get("was_recording") is False
        and kw.get("state") == "listening"
        for event, kw in events
    )
    assert "LISTENING" not in Path(chatbot_module.QA_DISPLAY_FILE).read_text(encoding="utf-8")


def test_k1_start_recording_recovers_stale_listening_state(
    chatbot_module, tmp_path, monkeypatch
):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    bot.state = chatbot_module.State.LISTENING
    bot.is_recording = False
    bot.wake_word_enabled = True

    bot.handle_command("START_RECORDING")

    assert bot.state == chatbot_module.State.LISTENING
    assert bot.is_recording is True
    assert bot.recording_source == "k1_button"
    bot._cleanup_recording("test done")


def test_llamacpp_streaming_sse_and_cancellation(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)

    class FakeResponse:
        def __init__(self, lines, error=False):
            self.lines = lines
            self.error = error
            self.closed = False

        def raise_for_status(self):
            if self.error:
                raise RuntimeError("HTTP error")

        def iter_lines(self, decode_unicode=True):
            for line in self.lines:
                yield line

        def close(self):
            self.closed = True

    resp = FakeResponse([
        'data: {"choices":[{"delta":{"content":"Hello"}}]}',
        "",
        'data: {"choices":[{"delta":{"content":" world."}}]}',
        "data: [DONE]",
    ])
    fake_session = MagicMock()
    fake_session.post.return_value = resp
    bot._http_session = fake_session
    deltas = []
    result = bot._llamacpp_chat_stream(
        [{"role": "user", "content": "hi"}],
        on_text_delta=deltas.append,
    )
    assert deltas == ["Hello", " world."]
    assert result["message"]["content"] == "Hello world."
    assert resp.closed is True
    posted = fake_session.post.call_args
    assert posted.kwargs["json"]["stream"] is True
    assert posted.kwargs["stream"] is True

    # Cancellation before stream begins iterating raises TurnCancelled
    cancel = threading.Event()
    cancel.set()
    resp2 = FakeResponse(['data: {"choices":[{"delta":{"content":"x"}}]}'])
    fake_session.post.return_value = resp2
    with pytest.raises(chatbot_module.TurnCancelled):
        bot._llamacpp_chat_stream(
            [{"role": "user", "content": "hi"}],
            cancel_event=cancel,
            on_text_delta=lambda s: None,
        )
    assert resp2.closed is True


def test_ollama_chat_streaming_dispatch_calls_callback(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    seen = {}

    def fake_stream(messages, temperature=None, num_predict=None, cancel_event=None, on_text_delta=None):
        seen["messages"] = messages
        on_text_delta("Hi ")
        on_text_delta("there.")
        return {"message": {"content": "Hi there."}, "timings": {"predicted_ms": 10}}

    monkeypatch.setattr(bot, "_llamacpp_chat_stream", fake_stream)
    deltas = []
    out = bot.ollama_chat(
        [{"role": "user", "content": "hi"}],
        model_type="text",
        num_predict=20,
        stream_callback=deltas.append,
        cancel_event=threading.Event(),
    )
    assert deltas == ["Hi ", "there."]
    assert out["message"]["content"] == "Hi there."
    assert seen["messages"][0]["role"] == "user"


class _FakeStreamer:
    def __init__(self):
        self.enqueued = []
        self.cancelled = False
        self.spoken = []
        self.errors = []
        self.first_audio_latency_ms = 42.0
        self.was_cancelled = False

    def enqueue(self, text):
        self.enqueued.append(text)
        return True

    def finish(self):
        self.spoken = list(self.enqueued)

    def cancel(self):
        self.cancelled = True
        self.was_cancelled = True

    def wait(self, timeout=None):
        return True

    def spoken_text(self):
        return " ".join(self.spoken).strip()

    def spoken_sentences(self):
        return list(self.spoken)


def test_answer_question_streaming_feeds_tts_and_history(chatbot_module, tmp_path, monkeypatch):
    bot = _make_phase1_bot(
        chatbot_module, tmp_path, monkeypatch,
        extra="",
    )
    bot.streaming_llm_enabled = True
    bot.tts_streaming_enabled = True
    bot.streaming_clause_split = True
    bot.streaming_max_chars = 160
    fake_streamer = _FakeStreamer()
    monkeypatch.setattr(bot, "_create_tts_streamer", lambda turn_id, cancel_event: fake_streamer)

    def fake_chat_stream(messages, temperature=None, num_predict=None, cancel_event=None, on_text_delta=None):
        on_text_delta("Hello there. ")
        on_text_delta("How can I help?")
        return {"message": {"content": "Hello there. How can I help?"}, "timings": {}}

    monkeypatch.setattr(bot, "_llamacpp_chat_stream", fake_chat_stream)
    bot.answer_question("Hello?")
    assert fake_streamer.enqueued == ["Hello there.", "How can I help?"]
    assert fake_streamer.spoken_text() == "Hello there. How can I help?"
    assert bot.conversation_history[-1]["role"] == "assistant"
    assert "Hello there." in bot.conversation_history[-1]["content"]
    assert bot.state == chatbot_module.State.WAKE_LISTENING
    bot._cancel_follow_up_timer()


def test_config_template_and_qml_include_phase1_contracts():
    import configparser
    repo = Path(__file__).resolve().parents[2]
    cfg = configparser.ConfigParser()
    cfg.read(repo / "config" / "ai-chatbot.ini")
    assert cfg.has_section("conversation")
    assert cfg.getboolean("conversation", "follow_up_enabled") is True
    assert cfg.getfloat("conversation", "follow_up_timeout") == 5.0
    assert cfg.has_section("streaming")
    assert cfg.getboolean("streaming", "llm_stream") is True
    assert cfg.getboolean("streaming", "tts_streaming") is True
    prompt = cfg.get("llm", "system_prompt")
    assert "Jarvis" in prompt and "spoken" in prompt.lower()
    qml = (repo / "qml" / "shatrox-display.qml").read_text(encoding="utf-8")
    assert 'rawState === "follow_up"' in qml
    step08 = (repo / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/tts_stream.py" in step08


def test_motor_controller_async_ack_and_long_turn_no_timeout(motor_module, monkeypatch):
    class FakePCA:
        def __init__(self, addr, debug=False):
            self.duties = {}
            self.levels = {}

        def setPWMFreq(self, freq):
            pass

        def setDutycycle(self, channel, duty):
            self.duties[channel] = duty

        def setLevel(self, channel, level):
            self.levels[channel] = level

    monkeypatch.setattr(motor_module, "WavesharePCA9685", FakePCA)
    monkeypatch.setattr(motor_module, "MOTOR_LIBS_AVAILABLE", True)
    monkeypatch.setattr(motor_module, "GPIOD_AVAILABLE", True)
    mc = motor_module.MotorController()
    try:
        t0 = time.monotonic()
        response = mc.handle_command(json.dumps({
            "action": "turn_left", "speed": 50, "angle": 360,
        }))
        elapsed = time.monotonic() - t0
        assert elapsed < 0.25, f"long turn blocked socket for {elapsed:.2f}s"
        assert response["status"] == "ok"
        assert response.get("async") is True
        assert mc._motion_action == "turning_left"

        # A newer command supersedes the pending timed stop, and stop invalidates it
        t0 = time.monotonic()
        response2 = mc.handle_command(json.dumps({
            "action": "move_forward", "speed": 60, "duration": 0.2,
        }))
        assert time.monotonic() - t0 < 0.25
        assert response2["status"] == "ok"
        assert mc._motion_action == "moving_forward"
        stop_resp = mc.handle_command(json.dumps({"action": "stop"}))
        assert stop_resp["status"] == "ok"
        assert mc._motion_action == "stopped"
    finally:
        mc.stop()


def test_sentence_chunker_does_not_split_decimals_or_abbreviations():
    chunker = tts_stream.SentenceChunker(min_clause_chars=24, max_chunk_chars=160)
    out = []
    for tok in ["Pi is 3.", "14159", " today. ", "Dr.", " Smith is here."]:
        out.extend(chunker.feed(tok))
    out.extend(chunker.flush())
    assert out == ["Pi is 3.14159 today.", "Dr. Smith is here."]


def test_wake_word_handler_no_deadlock_from_stale_listening_and_turn_id_isolation(
    chatbot_module, tmp_path, monkeypatch
):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    bot.wake_word_enabled = True
    bot.set_state(chatbot_module.State.LISTENING)
    bot.is_recording = False
    bot.last_wake_word_time = 0.0

    # C5: calling wake_word_detected_handler from stale LISTENING must not deadlock
    done = threading.Event()

    def _run_wake():
        bot.wake_word_detected_handler(detected_model="hey_jarvis", score=0.9)
        done.set()

    t = threading.Thread(target=_run_wake, daemon=True)
    t.start()
    assert done.wait(2.0), "wake_word_detected_handler deadlocked on recording_lock"
    assert bot.is_recording is True
    assert bot.state == chatbot_module.State.LISTENING

    # C6: stale transcribe_audio from Turn 1 must not clobber Turn 2's active recording
    turn1 = bot.current_turn_id
    bot._cancel_current_turn("k1_interrupt")
    bot.is_recording = False
    bot.start_recording()
    turn2 = bot.current_turn_id
    assert turn2 != turn1 and turn2 is not None

    bot.transcribe_audio(audio_file=str(tmp_path / "nonexistent.wav"), turn_id=turn1)
    assert bot.is_recording is True
    assert bot.state == chatbot_module.State.LISTENING
    assert bot.current_turn_id == turn2

    # #6: stale _return_to_idle_state(turn_id=turn1) must not clobber Turn 2
    bot._return_to_idle_state(turn_id=turn1)
    assert bot.state == chatbot_module.State.LISTENING
    assert bot.current_turn_id == turn2

    # Refcounted wake_word_paused stays paused across _cancel_current_turn until holders release
    bot._pause_wake_word()
    bot._pause_wake_word()
    assert bot.wake_word_paused is True
    bot._cancel_current_turn("k1_interrupt")
    assert bot.wake_word_paused is True
    bot._resume_wake_word()
    assert bot.wake_word_paused is True
    bot._resume_wake_word()
    assert bot.wake_word_paused is False

    # metrics=None still generates valid non-None turn_id
    bot.metrics = None
    tid = bot._begin_turn("no_metrics")
    assert tid is not None and bot._turn_is_current(tid) is True


def test_streaming_turn_cancelled_preserves_spoken_history(
    chatbot_module, tmp_path, monkeypatch
):
    piper, aplay = _make_fake_audio_tools(tmp_path)
    voice = tmp_path / "voice.onnx"
    voice.write_bytes(b"fake")
    bot = _make_phase1_bot(
        chatbot_module,
        tmp_path,
        monkeypatch,
        extra=(
            f"piper_bin = {piper}\n"
            f"voice_model = {voice}\n"
        ),
    )
    orig_create = bot._create_tts_streamer

    def _create_with_fake_aplay(turn_id, cancel_event):
        streamer = tts_stream.TTSStreamer(
            piper_bin=piper,
            voice_model=str(voice),
            audio_device="default",
            output_dir=str(tmp_path),
            aplay_bin=aplay,
            cancel_event=cancel_event,
        )
        with bot._tts_streamer_lock:
            bot._tts_streamer = streamer
        return streamer

    assert orig_create is not None
    monkeypatch.setattr(bot, "_create_tts_streamer", _create_with_fake_aplay)
    bot.wake_word_enabled = False
    turn_id = bot._begin_turn("stream_cancel")
    cancel_event = bot._get_turn_cancel_event(turn_id)

    def fake_ollama_chat(messages, model_type="text", num_predict=None,
                         stream_callback=None, cancel_event=None, **kwargs):
        stream_callback("First spoken sentence. ")
        time.sleep(0.25)
        cancel_event.set()
        raise chatbot_module.TurnCancelled()

    monkeypatch.setattr(bot, "ollama_chat", fake_ollama_chat)
    bot._answer_question_streaming(
        [{"role": "user", "content": "hi"}], 60, turn_id, cancel_event, time.monotonic()
    )
    assert any(
        m.get("role") == "assistant" and "First spoken sentence." in m.get("content", "")
        for m in bot.conversation_history
    )


def test_find_input_device_prefers_usb_capture_device(chatbot_module):
    class FakeAudio:
        def __init__(self, devices):
            self._devices = devices

        def get_device_count(self):
            return len(self._devices)

        def get_device_info_by_index(self, idx):
            return self._devices[idx]

    audio = FakeAudio([
        {"name": "vc4-hdmi-0", "maxInputChannels": 0},
        {"name": "default", "maxInputChannels": 1},
        {"name": "USB Audio Device: - (hw:1,0)", "maxInputChannels": 1},
    ])
    idx, info = chatbot_module.AIChatBot._find_input_device(audio)
    assert idx == 2
    assert "USB" in info["name"]

    empty_audio = FakeAudio([{"name": "vc4-hdmi-0", "maxInputChannels": 0}])
    assert chatbot_module.AIChatBot._find_input_device(empty_audio) == (None, None)


def test_wake_word_loop_recovers_after_usb_stream_closed(chatbot_module, monkeypatch, tmp_path):
    model_file = tmp_path / "hey_jarvis_v0.1.onnx"
    model_file.write_bytes(b"fake-onnx")
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    bot.config["wake_word"]["model_path"] = str(model_file)
    bot.config["wake_word"]["threshold"] = "0.5"
    bot._audio_reopen_min_backoff = 0.01
    bot._audio_reopen_max_backoff = 0.02

    events = []
    mixer_restored = []
    predictions_seen = []

    class FakeWakeModel:
        def __init__(self, **kwargs):
            self.models = {"hey_jarvis_v0.1": object()}

        def predict(self, audio_16k):
            predictions_seen.append(len(audio_16k))
            if len(predictions_seen) >= 2:
                bot.wake_word_running = False
            return {"hey_jarvis_v0.1": 0.01}

    frame_bytes = b"\x00\x00" * 3840

    class FakeStream:
        def __init__(self, gen):
            self.gen = gen
            self.reads = 0
            self.closed = False

        def read(self, n, exception_on_overflow=False):
            self.reads += 1
            if self.gen == 1 and self.reads == 1:
                return frame_bytes
            if self.gen == 1 and self.reads == 2:
                # Simulate mid-recording USB unplug
                bot.is_recording = True
                bot.recording_source = "wake_word"
                raise OSError("[Errno -9988] Stream closed")
            return frame_bytes

        def stop_stream(self):
            events.append(("stop_stream", self.gen))

        def close(self):
            self.closed = True
            events.append(("close_stream", self.gen))

    pyaudio_gen = [0]

    class FakePyAudioInstance:
        def __init__(self):
            pyaudio_gen[0] += 1
            self.gen = pyaudio_gen[0]
            events.append(("init_pyaudio", self.gen))

        def get_device_count(self):
            # Generation 2 simulates USB dongle still unplugged during retry
            return 0 if self.gen == 2 else 1

        def get_device_info_by_index(self, idx):
            return {"name": "USB Audio Device: - (hw:0,0)", "maxInputChannels": 1}

        def open(self, **kwargs):
            events.append(("open_stream", self.gen))
            return FakeStream(self.gen)

        def terminate(self):
            events.append(("terminate_pyaudio", self.gen))

    fake_pyaudio_mod = type("FakePyAudioMod", (), {"PyAudio": FakePyAudioInstance, "paInt16": 8})
    monkeypatch.setattr(chatbot_module, "WAKE_WORD_AVAILABLE", True)
    monkeypatch.setattr(chatbot_module, "WakeWordModel", FakeWakeModel, raising=False)
    monkeypatch.setattr(chatbot_module, "pyaudio", fake_pyaudio_mod, raising=False)
    if not hasattr(chatbot_module, "np"):
        fake_np = type("FakeNp", (), {
            "int16": "int16",
            "frombuffer": staticmethod(lambda b, dtype=None: [0] * (len(b) // 2)),
        })
        monkeypatch.setattr(chatbot_module, "np", fake_np, raising=False)
    monkeypatch.setattr(
        bot,
        "_restore_usb_mic_mixer",
        lambda name="": mixer_restored.append(name),
    )
    bot.tts_cooldown_until = 0.0

    bot.wake_word_loop()

    # Gen 1 opened -> failed on Stream closed -> terminated; Gen 2 found 0 devices -> terminated;
    # Gen 3 recovered -> restored mixer -> ran predict -> exited cleanly.
    assert ("init_pyaudio", 1) in events
    assert ("terminate_pyaudio", 1) in events
    assert ("init_pyaudio", 2) in events
    assert ("terminate_pyaudio", 2) in events
    assert ("init_pyaudio", 3) in events
    assert ("open_stream", 3) in events
    assert ("terminate_pyaudio", 3) in events
    assert mixer_restored == ["USB Audio Device: - (hw:0,0)"]
    assert bot.is_recording is False
    assert len(predictions_seen) >= 2


def test_open_wake_audio_stream_negotiates_16k_and_falls_back_to_48k(chatbot_module, monkeypatch, tmp_path):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)

    def _run_case(device_name, allowed_rate):
        attempted = []

        class FakeAudio:
            def get_device_count(self):
                return 1

            def get_device_info_by_index(self, idx):
                return {"name": device_name, "maxInputChannels": 1, "defaultSampleRate": 48000.0}

            def open(self, **kwargs):
                attempted.append((kwargs["rate"], kwargs["frames_per_buffer"]))
                if kwargs["rate"] != allowed_rate:
                    raise OSError("[Errno -9997] Invalid sample rate")
                return object()

            def terminate(self):
                pass

        fake_mod = type("FakePyAudioMod", (), {"PyAudio": FakeAudio, "paInt16": 8})
        monkeypatch.setattr(chatbot_module, "pyaudio", fake_mod, raising=False)
        audio, stream, dev_idx, info = bot._open_wake_audio_stream()
        return attempted, dev_idx, info

    # Poly Calisto 3200: native 16 kHz mono capture only
    att_16k, idx_16k, info_16k = _run_case("Plantronics Calisto 3200: USB Audio (hw:0,0)", 16000)
    assert idx_16k == 0 and "Calisto" in info_16k["name"]
    assert att_16k == [(16000, 1280)]
    assert bot._capture_rate == 16000
    assert bot._capture_decimation == 1
    assert bot._capture_frames_per_buffer == 1280

    # Verify save_audio_buffer_to_wav writes 16 kHz directly without calling decimate
    decimate_called = []

    class _FakeArr(list):
        def tobytes(self):
            return b"\x00\x00" * len(self)

    monkeypatch.setattr(
        bot,
        "_decimate_to_int16",
        lambda arr, factor=3: (decimate_called.append(factor), _FakeArr(arr[::factor]))[1],
    )
    if not hasattr(chatbot_module, "np"):
        fake_np = type("FakeNp", (), {
            "int16": "int16",
            "frombuffer": staticmethod(lambda b, dtype=None: _FakeArr([0] * (len(b) // 2))),
        })
        monkeypatch.setattr(chatbot_module, "np", fake_np, raising=False)
    wav_16k = tmp_path / "calisto_16k.wav"
    bot.save_audio_buffer_to_wav([b"\x01\x00" * 1280], str(wav_16k))
    assert decimate_called == []
    import wave as _wave
    with _wave.open(str(wav_16k), "rb") as wf:
        assert wf.getframerate() == 16000
        assert wf.getnframes() == 1280

    # Legacy 48 kHz USB dongle: rejects 16 kHz, falls back cleanly to 48 kHz / factor 3
    att_48k, idx_48k, _ = _run_case("USB Audio Device: - (hw:0,0)", 48000)
    assert idx_48k == 0
    assert att_48k == [(16000, 1280), (48000, 3840)]
    assert bot._capture_rate == 48000
    assert bot._capture_decimation == 3
    assert bot._capture_frames_per_buffer == 3840

    wav_48k = tmp_path / "legacy_48k.wav"
    bot.save_audio_buffer_to_wav([b"\x01\x00" * 3840], str(wav_48k))
    assert decimate_called == [3]


def test_restore_usb_mic_mixer_calls_mic_and_headset(chatbot_module, monkeypatch, tmp_path):
    bot = _make_phase1_bot(chatbot_module, tmp_path, monkeypatch)
    seen = []
    monkeypatch.setattr(
        chatbot_module.subprocess,
        "run",
        lambda cmd, **kwargs: seen.append(cmd),
    )
    bot._restore_usb_mic_mixer("Plantronics Calisto 3200: USB Audio (hw:2,0)")
    assert seen == [
        ["amixer", "-c", "2", "sset", "Mic", "30", "cap"],
        ["amixer", "-c", "2", "sset", "Headset", "cap"],
    ]
