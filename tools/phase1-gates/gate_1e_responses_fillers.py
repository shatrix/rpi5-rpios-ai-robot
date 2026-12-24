import importlib.util
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/usr/local/bin")
import system_tools  # noqa: E402

# safe stubs for actions during rubric (no motors/camera/shutdown/volume mutation)
system_tools.motor_stop = lambda: "Motors stopped"
system_tools.motor_explore = lambda: "Exploring. Say stop or double-clap."

spec = importlib.util.spec_from_file_location("ai_chatbot_1e_gate", "/usr/local/bin/ai-chatbot.py")
mod = importlib.util.module_from_spec(spec)
sys.modules["ai_chatbot_1e_gate"] = mod
spec.loader.exec_module(mod)

mod.get_distance = lambda: "The nearest obstacle is 40 centimeters away."
mod.get_current_time = lambda: "The current time is 02:30 PM"
mod.get_current_date = lambda: "Today is Thursday, December 24, 2026"

CANED_TOOLS = {
    "set_volume": "Volume set to 50%",
    "motor_forward": "Okay, moving forward for 2 seconds.",
    "motor_backward": "Okay, moving backward for 2 seconds.",
    "motor_left": "Okay, turning left 90 degrees.",
    "motor_right": "Okay, turning right 90 degrees.",
    "shutdown_system": "Shutting down system",
    "take_picture": "camera_capture_triggered",
}


def fake_execute_tool(name, arguments):
    return CANED_TOOLS.get(name, f"Unknown function: {name}")


mod.execute_tool = fake_execute_tool

RAW_PATTERNS = [
    "Moving forward at", "Moving backward at", "Turning left ", "Turning right ",
    "Volume set to", "The current time is", "Motor error",
    "Error executing", "camera_capture_triggered", "Unknown function",
]
MARKDOWN_RE = re.compile(r"(\*\*|```|^\s*[-*]\s+|^#{1,6}\s)", re.MULTILINE)
URL_RE = re.compile(r"https?://|www\.")
SENTENCE_SPLIT_RE = re.compile(r"[.!?]+(?:\s|$)")


def style_check(text):
    text = (text or "").strip()
    sentences = [s for s in SENTENCE_SPLIT_RE.split(text) if s.strip()]
    reasons = []
    if not text:
        reasons.append("empty")
    if MARKDOWN_RE.search(text):
        reasons.append("markdown")
    if URL_RE.search(text):
        reasons.append("url")
    for pat in RAW_PATTERNS:
        if pat in text:
            reasons.append(f"raw:{pat}")
    if len(sentences) > 2:
        reasons.append(f"sentences={len(sentences)}")
    if len(text) > 320:
        reasons.append(f"len={len(text)}")
    if re.match(r"^(I am an AI|I'm an AI|As an AI)", text, re.I):
        reasons.append("refusal_style")
    return {
        "text": text,
        "sentences": len(sentences),
        "chars": len(text),
        "pass": not reasons,
        "reasons": reasons,
    }


def make_bot(events_file, disable_filler=True):
    bot = mod.AIChatBot()
    bot.follow_up_enabled = False
    bot.wake_word_enabled = False
    bot.streaming_llm_enabled = False
    bot.tts_streaming_enabled = False
    # Keep rubric test aligned with fresh deployment config prompt
    bot.set_state(mod.State.IDLE)
    bot.metrics.events_file = str(events_file)
    if disable_filler and bot.filler_player is not None:
        bot.filler_player.enabled = False
    return bot


events_file = Path("/tmp/phase1_1e_events.jsonl")
if events_file.exists():
    events_file.unlink()
bot = make_bot(events_file, disable_filler=True)
spoken = []


def capture(text, allow_follow_up=True):
    spoken.append(text)
    return text


bot.speak_answer = capture

CHAT_PROMPTS = [
    "What is the capital of Egypt?",
    "Why is the sky blue?",
    "Tell me a short joke.",
    "What is two plus two?",
    "Give me one tip for saving water.",
    "What can you do as a robot?",
    "What is a robot?",
    "Name one planet.",
    "What is the weather like on Mars?",
    "Say hello in a friendly way.",
]
COMMAND_PROMPTS = [
    "What time is it?",
    "What is the date today?",
    "How far is the obstacle?",
    "Stop.",
    "Set volume to fifty.",
    "Go forward for two seconds.",
    "Turn left 90 degrees.",
    "Move backward for two seconds.",
    "Turn right 90 degrees.",
    "Shut down.",
]
FALLBACK_PROMPTS = [
    "set volume to banana",
    "turn left maybe later",
    "go forward for blue seconds",
    "what is the capital of",
    "please do the thing",
]
# 10 + 10 + 5 + 5 naturalization-style turns = 30
NATURALIZATION_CASES = [
    CANED_TOOLS["set_volume"],
    CANED_TOOLS["motor_forward"],
    CANED_TOOLS["motor_backward"],
    CANED_TOOLS["motor_left"],
    CANED_TOOLS["motor_right"],
]

results = []


def run_turn(name, prompt):
    spoken.clear()
    bot.conversation_history = []
    t0 = time.monotonic()
    try:
        bot.answer_question(prompt)
        error = None
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    elapsed = round((time.monotonic() - t0) * 1000.0, 2)
    text = spoken[-1] if spoken else ""
    check = style_check(text)
    rec = {
        "category": name,
        "prompt": prompt,
        "latency_ms": elapsed,
        "error": error,
        **check,
    }
    rec["pass"] = rec["pass"] and error is None
    results.append(rec)
    return rec


for p in CHAT_PROMPTS:
    run_turn("chat", p)
for p in COMMAND_PROMPTS:
    run_turn("command", p)
for p in FALLBACK_PROMPTS:
    run_turn("fallback", p)
for p in NATURALIZATION_CASES:
    nat = bot._naturalize_response(p)
    check = style_check(nat)
    rec = {"category": "naturalize", "prompt": p, "latency_ms": 0.0, "error": None, **check}
    results.append(rec)

# 5 extra turns to reach 30, exercising direct action/mock paths safely
for p in ["Stop moving.", "Take a picture.", "Explore.", "Move forward.", "Shut down."]:
    # "Take a picture" would call real camera; stub capture_camera for rubric
    bot.capture_camera = lambda: capture("Camera is ready.")
    run_turn("safe_action", p)

# Filler timing test: separate bot with real filler player and slow mocked LLM
filler_events = Path("/tmp/phase1_1e_filler_events.jsonl")
if filler_events.exists():
    filler_events.unlink()
bot2 = make_bot(filler_events, disable_filler=False)
bot2.answer_question_orig = bot2.answer_question
slow_times = []
capture2 = []
bot2.speak_answer = lambda text, allow_follow_up=True: capture2.append(text)


def slow_chat(messages, tools=None, temperature=None, num_predict=None, **kwargs):
    time.sleep(1.9)
    return {"message": {"content": "Here is a short answer."}, "timings": {}}


bot2._llamacpp_chat = slow_chat
bot2._llamacpp_chat_stream = slow_chat
for i in range(10):
    capture2.clear()
    bot2.conversation_history = []
    bot2.answer_question("Tell me something useful.")
    # ensure filler is stopped after capture (capture3 stops via answer path? speak_answer capture doesn't stop filler)
    if bot2.filler_player is not None:
        bot2.filler_player.stop_all()
filler_rows = []
if filler_events.exists():
    for line in filler_events.read_text(encoding="utf-8").splitlines():
        try:
            filler_rows.append(json.loads(line))
        except Exception:
            pass

# Determine filler delay: match filler_started events against most recent routing_started / turn_started
filler_delays = []
filler_started_turns = 0
filler_finished_turns = 0
last_routing_mono = None
for row in filler_rows:
    ev = row.get("event")
    if ev == "routing_started":
        last_routing_mono = row.get("mono_ms")
    elif ev == "filler_started":
        filler_started_turns += 1
        if last_routing_mono is not None:
            filler_delays.append(round(row.get("mono_ms", 0.0) - last_routing_mono, 2))
    elif ev == "filler_finished":
        filler_finished_turns += 1

passed = sum(1 for r in results if r["pass"])
summary = {
    "rubric_turns": len(results),
    "rubric_passed": f"{passed}/{len(results)}",
    "rubric_pass_pct": round(passed / len(results) * 100.0, 1) if results else None,
    "raw_tool_or_markdown_failures": [
        {"category": r["category"], "prompt": r["prompt"], "reasons": r["reasons"], "text": r["text"]}
        for r in results if any(reason.startswith(("raw:", "markdown", "url", "empty")) for reason in r["reasons"])
    ],
    "style_failures": [
        {"category": r["category"], "prompt": r["prompt"], "reasons": r["reasons"], "text": r["text"]}
        for r in results if not r["pass"]
    ],
    "filler": {
        "slow_requests": 10,
        "filler_started_events": filler_started_turns,
        "filler_delays_ms": filler_delays,
        "filler_delays_p50": sorted(filler_delays)[len(filler_delays)//2] if filler_delays else None,
        "filler_delays_min": min(filler_delays) if filler_delays else None,
        "filler_delays_max": max(filler_delays) if filler_delays else None,
        "filler_finished_events": filler_finished_turns,
    },
}
report = {
    "gate": "1E_response_rubric_and_fillers",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "noise_condition": "quiet_desk",
    "summary": summary,
    "results": results,
}
out = Path("/var/lib/ai-chatbot/voice-benchmark") / f"phase1-1e-rubric-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("GATE_1E_SUMMARY", json.dumps(summary, sort_keys=True), flush=True)
print("REPORT", out, flush=True)
bot.cleanup()
bot2.cleanup()
