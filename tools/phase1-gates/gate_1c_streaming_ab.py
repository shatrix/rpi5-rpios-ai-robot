import importlib.util
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/usr/local/bin")
spec = importlib.util.spec_from_file_location("ai_chatbot_gate", "/usr/local/bin/ai-chatbot.py")
mod = importlib.util.module_from_spec(spec)
sys.modules["ai_chatbot_gate"] = mod
spec.loader.exec_module(mod)

bot = mod.AIChatBot()
bot.follow_up_enabled = False
bot.wake_word_enabled = False
bot.set_state(mod.State.IDLE)
events_path = Path("/tmp/phase1_1c_events.jsonl")
if events_path.exists():
    events_path.unlink()
bot.metrics.events_file = str(events_path)

PROMPT = "Reply with exactly two short sentences. First say the capital of Egypt. Second say the capital of France."
TRIALS = 20


def parse_new_lines(path, offset):
    rows = []
    if not path.exists():
        return rows, offset
    with open(path, "r", encoding="utf-8") as f:
        f.seek(offset)
        text = f.read()
        new_offset = f.tell()
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows, new_offset


def pct(values, p):
    if not values:
        return None
    vals = sorted(values)
    rank = max(1, min(len(vals), int(__import__("math").ceil(p / 100.0 * len(vals)))))
    return round(vals[rank - 1], 2)


def run_mode(mode):
    bot.streaming_llm_enabled = (mode == "streaming")
    bot.tts_streaming_enabled = True
    # one warmup per mode, not counted
    bot.conversation_history = []
    bot.answer_question(PROMPT)
    results = []
    offset = events_path.stat().st_size if events_path.exists() else 0
    for i in range(TRIALS):
        bot.conversation_history = []
        t0 = time.monotonic()
        bot.answer_question(PROMPT)
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
        rows, offset = parse_new_lines(events_path, offset)
        first_audio = next((r for r in rows if r.get("event") == "tts_first_audio"), None)
        tts_completed = next((r for r in rows if r.get("event") == "tts_completed"), None)
        answer_gen = next((r for r in rows if r.get("event") == "answer_generated"), None)
        record = {
            "trial": i + 1,
            "mode": mode,
            "total_ms": elapsed_ms,
            "ttfa_mono_ms": round(first_audio["mono_ms"] - t0 * 1000.0, 2) if first_audio else None,
            "streamer_first_audio_ms": first_audio.get("latency_ms") if first_audio else None,
            "llm_answer_ms": answer_gen.get("latency_ms") if answer_gen else None,
            "llm_first_delta_ms": answer_gen.get("first_delta_ms") if answer_gen else None,
            "tts_errors": tts_completed.get("errors") if tts_completed else None,
            "tts_sentences": tts_completed.get("sentences_played") if tts_completed else None,
            "tts_text_chars": tts_completed.get("text_chars") if tts_completed else None,
        }
        results.append(record)
        if (i + 1) % 5 == 0:
            print(f"{mode} trial {i+1}/{TRIALS} ttfa={record['ttfa_mono_ms']} total={record['total_ms']}", flush=True)
    return results


baseline = run_mode("nonstream")
streaming = run_mode("streaming")

summary = {}
for name, rows in (("nonstream", baseline), ("streaming", streaming)):
    ttfas = [r["ttfa_mono_ms"] for r in rows if r["ttfa_mono_ms"] is not None]
    totals = [r["total_ms"] for r in rows if r["total_ms"] is not None]
    errors = [r["tts_errors"] for r in rows if r["tts_errors"]]
    summary[name] = {
        "count": len(rows),
        "ttfa_p50_ms": pct(ttfas, 50),
        "ttfa_p95_ms": pct(ttfas, 95),
        "ttfa_max_ms": max(ttfas) if ttfas else None,
        "total_p50_ms": pct(totals, 50),
        "total_p95_ms": pct(totals, 95),
        "tts_error_trials": len(errors),
        "sample_tts_errors": errors[:3],
    }

base_p95 = summary["nonstream"]["ttfa_p95_ms"]
stream_p95 = summary["streaming"]["ttfa_p95_ms"]
summary["improvement_p95_pct"] = round((base_p95 - stream_p95) / base_p95 * 100.0, 1) if base_p95 and stream_p95 else None
summary["improvement_p50_pct"] = round((summary["nonstream"]["ttfa_p50_ms"] - summary["streaming"]["ttfa_p50_ms"]) / summary["nonstream"]["ttfa_p50_ms"] * 100.0, 1) if summary["nonstream"]["ttfa_p50_ms"] and summary["streaming"]["ttfa_p50_ms"] else None
report = {
    "gate": "1C_streaming_ab",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "prompt": PROMPT,
    "trials_per_mode": TRIALS,
    "summary": summary,
    "nonstream": baseline,
    "streaming": streaming,
}
out = Path("/var/lib/ai-chatbot/voice-benchmark") / f"phase1-1c-ab-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("GATE_1C_SUMMARY", json.dumps(summary, sort_keys=True), flush=True)
print("REPORT", out, flush=True)
bot.cleanup()
