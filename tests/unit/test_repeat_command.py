"""Tests for the deterministic repeat-after-me echo command."""

import json
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import repeat_command
import system_tools


REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_PATH = REPO_ROOT / "scripts-helpers" / "voice-bench-corpus.json"


def _load_corpus():
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _rows(path):
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_parser_matches_positive_fixture_corpus_and_latency_gate():
    fixtures = _load_corpus()["repeat_command_fixtures"]
    assert len(fixtures) >= 40
    latencies = []
    for fixture in fixtures:
        t0 = time.perf_counter()
        req = repeat_command.parse_repeat_command(fixture["text"])
        latencies.append((time.perf_counter() - t0) * 1000.0)
        assert req is not None, fixture["id"]
        assert req.payload == fixture["expected_payload"], fixture["id"]
        assert req.trigger == fixture["expected_trigger"], fixture["id"]
        assert req.too_long is False, fixture["id"]
    ordered = sorted(latencies)
    p95 = ordered[max(0, int(len(ordered) * 0.95) - 1)]
    assert p95 < 5.0, f"repeat parser p95 {p95:.2f} ms exceeds 5 ms"


def test_parser_rejects_negative_fixture_corpus():
    negatives = _load_corpus()["repeat_command_negative_fixtures"]
    assert len(negatives) >= 20
    for fixture in negatives:
        assert repeat_command.parse_repeat_command(fixture["text"]) is None, fixture["id"]


def test_parser_payload_cleaning_bounds_and_preservation():
    req = repeat_command.parse_repeat_command("REPEAT AFTER ME:  Hello,   World! ")
    assert req.payload == "Hello, World!"
    assert req.trigger == "repeat_after_me"

    req = repeat_command.parse_repeat_command("repeat after me please: open the door")
    assert req.payload == "open the door"

    req = repeat_command.parse_repeat_command("repeat after me 'keep quotes inside'")
    assert req.payload == "keep quotes inside"

    req = repeat_command.parse_repeat_command("repeat after me I\u2019m here \u2014 now")
    assert req.payload == "I'm here - now"

    req = repeat_command.parse_repeat_command("repeat after me -5 degrees")
    assert req.payload == "-5 degrees"

    req = repeat_command.parse_repeat_command(
        "repeat after me " + "x" * 30, config={"max_chars": 20}
    )
    assert req.too_long is True
    assert req.payload == "x" * 30

    req = repeat_command.parse_repeat_command("repeat after me", config={"max_chars": 1})
    assert req.payload == "" and req.too_long is False

    cfg = repeat_command.resolve_config({"enabled": "false", "max_chars": "0"})
    assert cfg["enabled"] is False and cfg["max_chars"] == 1
    cfg = repeat_command.resolve_config({"enabled": "yes", "max_chars": "99999"})
    assert cfg["enabled"] is True and cfg["max_chars"] == 2000
    assert repeat_command.resolve_config(None) == {"enabled": True, "max_chars": 400}


def test_router_precedence_feature_flag_and_payload_command_words():
    assert (
        system_tools.detect_command_category(
            "repeat after me hello", repeat_command_enabled=True, repeat_command_config={}
        )
        == "REPEAT_COMMAND"
    )
    assert system_tools.detect_command_category("repeat after me hello") is None
    # Payload words that are normally commands never escape the echo category.
    for text in (
        "repeat after me stop moving",
        "repeat after me take a picture",
        "repeat after me what time is it",
        "repeat after me set volume to forty percent",
        "repeat after me search the web for news",
        "repeat after me check your vitals",
    ):
        assert (
            system_tools.detect_command_category(
                text, repeat_command_enabled=True, repeat_command_config={}
            )
            == "REPEAT_COMMAND"
        ), text
    # Normal commands are unchanged when the payload is not a repeat trigger.
    assert system_tools.detect_command_category("stop moving") == "MOTOR_STOP"
    assert system_tools.detect_command_category("what time is it") == "TIME_COMMAND"
    assert system_tools.detect_command_category("take a picture") == "CAMERA_COMMAND"
    assert system_tools.detect_command_category("what is your uptime") == "SYSTEM_DIAGNOSTICS"
    assert (
        system_tools.detect_command_category(
            "don't repeat after me hello",
            repeat_command_enabled=True,
            repeat_command_config={},
        )
        is None
    )
    # max_chars does not change routing; handler reports too_long.
    assert (
        system_tools.detect_command_category(
            "repeat after me " + "a" * 100,
            repeat_command_enabled=True,
            repeat_command_config={"max_chars": 10},
        )
        == "REPEAT_COMMAND"
    )


def _make_repeat_bot(
    chatbot_module,
    tmp_path,
    monkeypatch,
    enabled=True,
    max_chars=400,
    events_file=None,
):
    config = tmp_path / "config.ini"
    events_section = ""
    if events_file is not None:
        events_section = (
            "[telemetry]\n"
            "enabled = true\n"
            f"events_file = {events_file}\n"
            "include_text = false\n"
            "log_resources = false\n"
        )
    config.write_text(
        events_section
        + "[repeat_command]\n"
        + f"enabled = {'true' if enabled else 'false'}\n"
        + f"max_chars = {max_chars}\n"
        + "[web_search]\n"
        + "enabled = false\n"
        + "[diagnostics]\n"
        + "enabled = false\n"
        + "[behavior]\n"
        + "chat_history_timeout = 300\n"
        + "max_history_messages = 10\n"
        + "[conversation]\n"
        + "follow_up_enabled = false\n"
        + "[streaming]\n"
        + "llm_stream = false\n"
        + "tts_streaming = false\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(chatbot_module, "CONFIG_FILE", str(config))
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    spoken = []
    fake_proc = MagicMock()
    fake_proc.returncode = 0

    def fake_run(cmd, **kwargs):
        if cmd and cmd[0] == "speak":
            spoken.append(cmd[1])
        return fake_proc

    monkeypatch.setattr(chatbot_module.subprocess, "run", fake_run)
    bot = chatbot_module.AIChatBot()
    bot.wake_word_enabled = False
    bot.set_state(chatbot_module.State.IDLE)
    return bot, spoken


def test_bot_repeat_after_me_is_direct_fast_and_private(
    chatbot_module, tmp_path, monkeypatch
):
    events = tmp_path / "events.jsonl"
    bot, spoken = _make_repeat_bot(
        chatbot_module, tmp_path, monkeypatch, enabled=True, events_file=events
    )
    monkeypatch.setattr(
        bot,
        "_llamacpp_chat",
        MagicMock(side_effect=AssertionError("LLM must not be called")),
    )
    monkeypatch.setattr(
        bot,
        "_llamacpp_chat_stream",
        MagicMock(side_effect=AssertionError("LLM stream must not be called")),
    )
    monkeypatch.setattr(
        chatbot_module,
        "execute_tool",
        MagicMock(side_effect=AssertionError("tool must not be called")),
    )
    bot.answer_question("Hey Jarvis, repeat after me Hello, World!")

    assert spoken == ["Hello, World!"]
    assert bot.conversation_history[-1] == {
        "role": "assistant",
        "content": "Hello, World!",
    }
    rows = _rows(events)
    names = [row["event"] for row in rows]
    assert "route_selected" in names
    assert "repeat_command_completed" in names
    assert "direct_command_completed" in names
    assert "llm_request_started" not in names
    assert "llm_first_delta" not in names
    route = next(row for row in rows if row["event"] == "route_selected")
    assert route["category"] == "REPEAT_COMMAND" and route["route"] == "command"
    completed = next(row for row in rows if row["event"] == "repeat_command_completed")
    assert completed["trigger"] == "repeat_after_me"
    assert completed["payload_chars"] == len("Hello, World!")
    assert completed["empty"] is False and completed["too_long"] is False
    assert completed["result_chars"] == len("Hello, World!")
    assert completed["latency_ms"] >= 0
    direct = next(row for row in rows if row["event"] == "direct_command_completed")
    assert direct["category"] == "REPEAT_COMMAND"
    raw_events = events.read_text(encoding="utf-8")
    assert "Hello, World!" not in raw_events
    assert "repeat after me" not in raw_events
    log_text = Path(chatbot_module.LOG_FILE).read_text(encoding="utf-8")
    assert "Hello, World!" not in log_text
    assert "REPEAT command - executing directly" in log_text


def test_bot_repeat_payload_command_words_do_not_execute_actions(
    chatbot_module, tmp_path, monkeypatch
):
    bot, spoken = _make_repeat_bot(chatbot_module, tmp_path, monkeypatch, enabled=True)
    stop_calls = []
    monkeypatch.setattr(
        system_tools,
        "motor_stop",
        lambda: (stop_calls.append(True) or "Motors stopped"),
    )
    monkeypatch.setattr(
        chatbot_module,
        "execute_tool",
        MagicMock(side_effect=AssertionError("tool must not be called")),
    )
    bot.answer_question("repeat after me stop moving")
    assert spoken == ["stop moving"]
    assert stop_calls == []

    bot.answer_question("repeat after me take a picture")
    assert spoken[-1] == "take a picture"


def test_bot_repeat_empty_too_long_and_disabled_paths(
    chatbot_module, tmp_path, monkeypatch
):
    events = tmp_path / "events-empty.jsonl"
    bot, spoken = _make_repeat_bot(
        chatbot_module, tmp_path, monkeypatch, enabled=True, max_chars=20, events_file=events
    )
    monkeypatch.setattr(
        bot,
        "_llamacpp_chat",
        MagicMock(side_effect=AssertionError("LLM must not be called")),
    )
    bot.answer_question("repeat after me")
    assert spoken[-1] == "What would you like me to repeat?"
    row = [r for r in _rows(events) if r["event"] == "repeat_command_completed"][-1]
    assert row["empty"] is True and row["too_long"] is False and row["payload_chars"] == 0

    bot.answer_question("repeat after me " + "a" * 40)
    assert spoken[-1] == "That's too long for me to repeat."
    row = [r for r in _rows(events) if r["event"] == "repeat_command_completed"][-1]
    assert row["empty"] is False and row["too_long"] is True and row["payload_chars"] == 40

    bot.answer_question("repeat after me please")
    assert spoken[-1] == "What would you like me to repeat?"

    # Rollback: disabled feature falls back to existing chat path.
    events_off = tmp_path / "events-off.jsonl"
    bot_off, spoken_off = _make_repeat_bot(
        chatbot_module,
        tmp_path,
        monkeypatch,
        enabled=False,
        events_file=events_off,
    )
    llm_calls = []
    monkeypatch.setattr(
        bot_off,
        "_llamacpp_chat",
        lambda *a, **kw: (llm_calls.append(1) or {"message": {"content": "Chat fallback."}}),
    )
    bot_off.answer_question("repeat after me hello")
    assert llm_calls == [1]
    assert spoken_off[-1] == "Chat fallback."
    rows = _rows(events_off)
    assert "repeat_command_completed" not in [row["event"] for row in rows]
    route = next(row for row in rows if row["event"] == "route_selected")
    assert route["category"] == "CHAT"
