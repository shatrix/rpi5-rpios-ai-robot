"""Tests for Phase 0 voice telemetry and baseline corpus invariants."""

import hashlib
import json
from pathlib import Path

import voice_metrics


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def test_voice_metrics_disabled_writes_nothing(tmp_path):
    events = tmp_path / "events.jsonl"
    metrics = voice_metrics.VoiceMetrics(enabled=False, events_file=str(events))
    turn_id = metrics.new_turn_id("test")
    assert turn_id
    assert metrics.event("anything", turn_id=turn_id, foo=1) is False
    assert not events.exists()


def test_voice_metrics_writes_jsonl_and_redacts_text(tmp_path):
    events = tmp_path / "metrics" / "events.jsonl"
    metrics = voice_metrics.VoiceMetrics(
        enabled=True,
        events_file=str(events),
        include_text=False,
        log_resources=False,
        service="ai-chatbot",
    )
    turn_id = metrics.new_turn_id("wake_word")
    assert metrics.event(
        "transcription_completed",
        turn_id=turn_id,
        latency_ms=12.5,
        text="private words",
        question="private question",
        answer="private answer",
        token="secret-token",
        tool="set_volume",
    ) is True

    rows = _read_jsonl(events)
    assert len(rows) == 1
    row = rows[0]
    assert row["schema"] == voice_metrics.SCHEMA_VERSION
    assert row["event"] == "transcription_completed"
    assert row["turn_id"] == turn_id
    assert row["service"] == "ai-chatbot"
    assert row["latency_ms"] == 12.5
    assert row["tool"] == "set_volume"
    assert "ts" in row and "mono_ms" in row
    for forbidden in ("text", "question", "answer", "token"):
        assert forbidden not in row


def test_voice_metrics_can_include_text_when_opted_in(tmp_path):
    events = tmp_path / "events.jsonl"
    metrics = voice_metrics.VoiceMetrics(
        enabled=True,
        events_file=str(events),
        include_text=True,
        log_resources=False,
    )
    metrics.event("transcription_completed", text="hello world", token="secret", latency_ms=1.0)
    row = _read_jsonl(events)[0]
    assert row["text"] == "hello world"
    assert "token" not in row


def test_voice_metrics_event_survives_unwritable_path(tmp_path):
    # Target is a directory so opening it for append fails; must not raise.
    bad_path = tmp_path / "directory-not-file"
    bad_path.mkdir()
    metrics = voice_metrics.VoiceMetrics(enabled=True, events_file=str(bad_path), log_resources=False)
    assert metrics.event("test_event", value=1) is False
    assert metrics._write_error_count == 1


def test_summarize_events_computes_counts_percentiles_and_outcomes(tmp_path):
    events = tmp_path / "events.jsonl"
    rows = [
        {"event": "llm_request_completed", "turn_id": "t1", "latency_ms": 10.0, "mono_ms": 123456.0},
        {"event": "llm_request_completed", "turn_id": "t1", "latency_ms": 20.0, "mono_ms": 123466.0},
        {"event": "llm_request_completed", "turn_id": "t2", "latency_ms": 30.0, "mono_ms": 123476.0},
        {"event": "turn_ended", "turn_id": "t1", "outcome": "spoken", "turn_duration_ms": 100.0},
        {"event": "turn_ended", "turn_id": "t2", "outcome": "no_speech", "turn_duration_ms": 50.0},
    ]
    events.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot-json\n", encoding="utf-8")
    summary = voice_metrics.summarize_events(str(events))
    assert summary["exists"] is True
    assert summary["total_events"] == 5
    assert summary["malformed_lines"] == 1
    assert summary["turns"] == 2
    assert summary["event_counts"]["llm_request_completed"] == 3
    assert summary["turn_outcomes"] == {"no_speech": 1, "spoken": 1}
    dur = summary["durations_ms"]["llm_request_completed"]["latency_ms"]
    assert dur == {"count": 3, "p50": 20.0, "p95": 30.0, "max": 30.0}
    assert "mono_ms" not in summary["durations_ms"]["llm_request_completed"]


def test_resolve_model_context_hash_cache(tmp_path):
    model = tmp_path / "model.bin"
    model.write_bytes(b"model-bytes")
    cache = tmp_path / "cache.json"
    expected = hashlib.sha256(b"model-bytes").hexdigest()

    first = voice_metrics.resolve_model_context(str(model), cache_path=str(cache), compute_hash=True)
    assert first["model_sha256"] == expected
    assert first["model_hash_cached"] is False
    assert first["model_size_bytes"] == len(b"model-bytes")

    second = voice_metrics.resolve_model_context(str(model), cache_path=str(cache), compute_hash=True)
    assert second["model_sha256"] == expected
    assert second["model_hash_cached"] is True

    # Without hash computation, no hash is reported.
    third = voice_metrics.resolve_model_context(str(model), cache_path=str(cache), compute_hash=False)
    assert "model_sha256" not in third


def test_startup_context_emits_service_and_model_events(tmp_path):
    events = tmp_path / "events.jsonl"
    config = tmp_path / "config.ini"
    config.write_text("[telemetry]\nenabled = true\n", encoding="utf-8")
    script = tmp_path / "service.py"
    script.write_text("print('x')\n", encoding="utf-8")
    model = tmp_path / "model.gguf"
    model.write_bytes(b"gguf")
    cache = tmp_path / "cache.json"

    metrics = voice_metrics.VoiceMetrics(
        enabled=True,
        events_file=str(events),
        log_resources=False,
        service="ai-chatbot",
    )
    metrics.log_startup_context(
        config_path=str(config),
        script_path=str(script),
        model_path=str(model),
        cache_path=str(cache),
        extra={"llm_backend": "llamacpp"},
        async_model_hash=False,
    )
    rows = _read_jsonl(events)
    by_event = {row["event"]: row for row in rows}
    assert "service_started" in by_event
    started = by_event["service_started"]
    assert started["config_sha256"] == hashlib.sha256(config.read_bytes()).hexdigest()
    assert started["service_sha256"] == hashlib.sha256(script.read_bytes()).hexdigest()
    assert started["llm_backend"] == "llamacpp"
    assert "system" in started

    assert "model_context" in by_event
    model_ctx = by_event["model_context"]
    assert model_ctx["model_sha256"] == hashlib.sha256(b"gguf").hexdigest()


def test_chatbot_turn_metrics_lifecycle(chatbot_module, tmp_path, monkeypatch):
    events = tmp_path / "voice-events.jsonl"
    config = tmp_path / "config.ini"
    config.write_text(
        "[telemetry]\n"
        "enabled = true\n"
        f"events_file = {events}\n"
        "include_text = false\n"
        "log_resources = false\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(chatbot_module, "CONFIG_FILE", str(config))
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)

    bot = chatbot_module.AIChatBot()
    assert bot.metrics.enabled is True
    turn_id = bot._begin_turn("k1_button")
    bot._metric_event("test_marker", value=42)
    bot._end_turn("spoken")
    bot._end_turn("ignored")  # second call must be a no-op

    rows = _read_jsonl(events)
    turn_rows = [r for r in rows if r["event"] in ("turn_started", "test_marker", "turn_ended")]
    assert [r["event"] for r in turn_rows] == ["turn_started", "test_marker", "turn_ended"]
    assert all(r["turn_id"] == turn_id for r in turn_rows)
    assert turn_rows[0]["source"] == "k1_button"
    assert turn_rows[1]["value"] == 42
    assert turn_rows[2]["outcome"] == "spoken"
    assert turn_rows[2]["turn_duration_ms"] >= 0


def test_chatbot_answer_question_emits_turn_events_without_transcript(
    chatbot_module, tmp_path, monkeypatch
):
    from unittest.mock import MagicMock

    events = tmp_path / "voice-events.jsonl"
    config = tmp_path / "config.ini"
    config.write_text(
        "[telemetry]\n"
        "enabled = true\n"
        f"events_file = {events}\n"
        "include_text = false\n"
        "log_resources = false\n"
        "[behavior]\n"
        "chat_history_timeout = 300\n"
        "max_history_messages = 10\n"
        "[llm]\n"
        "temperature = 0.7\n"
        "max_tokens = 60\n"
        "num_ctx = 2048\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(chatbot_module, "CONFIG_FILE", str(config))
    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    monkeypatch.setattr(
        chatbot_module.AIChatBot,
        "_llamacpp_chat",
        lambda self, messages, tools=None, **kwargs: {"message": {"content": "Hello there."}},
    )
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    monkeypatch.setattr(chatbot_module.subprocess, "run", lambda *a, **kw: fake_proc)

    bot = chatbot_module.AIChatBot()
    bot.answer_question("what is the capital of egypt")

    raw = events.read_text(encoding="utf-8")
    rows = _read_jsonl(events)
    events_by_name = [r["event"] for r in rows]
    for required in (
        "turn_started",
        "routing_started",
        "route_selected",
        "llm_request_started",
        "llm_request_completed",
        "answer_generated",
        "tts_started",
        "tts_completed",
        "turn_ended",
    ):
        assert required in events_by_name, required
    turn_ids = {r.get("turn_id") for r in rows if r.get("event") == "turn_ended"}
    assert len(turn_ids) == 1
    assert None not in turn_ids
    ended = [r for r in rows if r.get("event") == "turn_ended"][0]
    assert ended["outcome"] == "spoken"
    assert ended["turn_duration_ms"] >= 0
    # Transcripts/content must not leak into telemetry when include_text=false.
    assert "what is the capital of egypt" not in raw
    assert "Hello there." not in raw


def test_voice_bench_corpus_categories_match_current_router():
    import system_tools

    corpus_path = Path(__file__).resolve().parents[2] / "scripts-helpers" / "voice-bench-corpus.json"
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    assert len(corpus["asr_fixtures"]) >= 25
    for fixture in corpus["asr_fixtures"]:
        assert system_tools.detect_command_category(fixture["text"]) == fixture["expected_category"], fixture["id"]
