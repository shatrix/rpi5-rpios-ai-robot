import json
import math
import os
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

SOCK = "/run/ai-robot/ai-chatbot.sock"
METRICS = Path("/var/log/robot-voice-metrics.jsonl")
VOICE = "/usr/share/piper-voices/default.onnx"
ACCEPT_TRIALS = 20
TIMEOUT_TRIALS = 10


def sockcmd(cmd):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2.0)
        s.connect(SOCK)
        s.sendall(cmd.encode())
        return s.recv(4096).decode()


def state():
    try:
        return json.loads(sockcmd("STATUS")).get("state")
    except Exception:
        return None


def wait_state(targets, timeout):
    if isinstance(targets, str):
        targets = (targets,)
    end = time.time() + timeout
    while time.time() < end:
        st = state()
        if st in targets:
            return st
        time.sleep(0.02)
    return state()


def pct(values, p):
    if not values:
        return None
    vals = sorted(values)
    rank = max(1, min(len(vals), int(math.ceil(p / 100.0 * len(vals)))))
    return round(vals[rank - 1], 2)


tmp = Path(tempfile.mkdtemp(prefix="phase1-1a-gate-"))
for name, text in {
    "wake": "Hey Jarvis.",
    "q": "what time is it",
    "exit": "thats all",
}.items():
    subprocess.run(
        ["piper", "--model", VOICE, "--output_file", str(tmp / f"{name}.wav")],
        input=(text + "\n").encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )


class EventReader:
    def __init__(self):
        self.offset = METRICS.stat().st_size if METRICS.exists() else 0
        self.events = []
        self.cursor = 0

    def poll(self):
        if not METRICS.exists():
            return
        with open(METRICS, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self.offset)
            text = f.read()
            self.offset = f.tell()
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                self.events.append(json.loads(line))
            except Exception:
                pass

    def wait_next(self, pred, timeout):
        end = time.time() + timeout
        while True:
            self.poll()
            while self.cursor < len(self.events):
                ev = self.events[self.cursor]
                self.cursor += 1
                if pred(ev):
                    return ev
            if time.time() >= end:
                return None
            time.sleep(0.05)


def play(name):
    subprocess.run(["aplay", "-q", str(tmp / f"{name}.wav")], check=False)
    time.sleep(0.15)


def run_wake_and_question(reader):
    wait_state(("wake_listening", "idle"), 5.0)
    play("wake")
    st = wait_state(("wake_detected", "listening"), 4.0)
    if st not in ("wake_detected", "listening"):
        time.sleep(0.4)
        play("wake")
        st = wait_state(("wake_detected", "listening"), 4.0)
    if st not in ("wake_detected", "listening"):
        return False
    time.sleep(1.2)
    play("q")
    return True


accept_results = []
for trial in range(1, ACCEPT_TRIALS + 1):
    reader = EventReader()
    rec = {"trial": trial, "ok": False}
    try:
        if not run_wake_and_question(reader):
            rec["error"] = "wake_not_detected"
            accept_results.append(rec)
            continue
        fu1 = reader.wait_next(lambda e: e.get("event") == "follow_up_started", 12.0)
        if not fu1:
            rec["error"] = "first_follow_up_missing"
            accept_results.append(rec)
            continue
        time.sleep(0.4)
        play("q")
        fu2 = reader.wait_next(lambda e: e.get("event") == "follow_up_started", 12.0)
        if not fu2:
            rec["error"] = "second_follow_up_missing"
            accept_results.append(rec)
            continue
        time.sleep(0.4)
        play("exit")
        exit_ev = reader.wait_next(lambda e: e.get("event") == "follow_up_exit", 8.0)
        final = wait_state(("wake_listening", "idle"), 6.0)
        categories = [e.get("category") for e in reader.events if e.get("event") == "route_selected"]
        rec.update({
            "ok": bool(exit_ev) and final in ("wake_listening", "idle") and categories.count("TIME_COMMAND") >= 2,
            "categories": categories,
            "follow_up_1": bool(fu1),
            "follow_up_2": bool(fu2),
            "exit": bool(exit_ev),
            "final_state": final,
        })
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    accept_results.append(rec)
    if trial % 2 == 0 or trial == 1:
        print(f"1A accept {trial}/{ACCEPT_TRIALS} ok={sum(1 for r in accept_results if r.get('ok'))}", flush=True)

timeout_results = []
for trial in range(1, TIMEOUT_TRIALS + 1):
    reader = EventReader()
    rec = {"trial": trial, "ok": False}
    try:
        if not run_wake_and_question(reader):
            rec["error"] = "wake_not_detected"
            timeout_results.append(rec)
            continue
        fu = reader.wait_next(lambda e: e.get("event") == "follow_up_started", 12.0)
        if not fu:
            rec["error"] = "follow_up_missing"
            timeout_results.append(rec)
            continue
        t_ev = reader.wait_next(lambda e: e.get("event") == "follow_up_timeout", 8.0)
        final = wait_state(("wake_listening", "idle"), 5.0)
        turn_id = fu.get("turn_id")
        tail_transcriptions = [
            e for e in reader.events
            if e.get("event") == "transcription_started" and e.get("turn_id") == turn_id
        ]
        if t_ev:
            dur_ms = round(t_ev.get("mono_ms", 0.0) - fu.get("mono_ms", 0.0), 2)
            slang = t_ev.get("silence_ms")
        else:
            dur_ms = None
            slang = None
        rec.update({
            "ok": bool(t_ev) and dur_ms is not None and 4700.0 <= dur_ms <= 5300.0 and not tail_transcriptions,
            "timeout_ms": dur_ms,
            "silence_ms": slang,
            "tail_transcription_started": len(tail_transcriptions),
            "final_state": final,
        })
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    timeout_results.append(rec)
    if trial % 2 == 0 or trial == 1:
        print(f"1A timeout {trial}/{TIMEOUT_TRIALS} ok={sum(1 for r in timeout_results if r.get('ok'))} dur={rec.get('timeout_ms')}", flush=True)

accept_ok = sum(1 for r in accept_results if r.get("ok"))
timeout_ok = sum(1 for r in timeout_results if r.get("ok"))
timeout_vals = [r["timeout_ms"] for r in timeout_results if r.get("timeout_ms") is not None]
tail_bad = sum(1 for r in timeout_results if r.get("tail_transcription_started", 0) > 0)
summary = {
    "accept_trials": ACCEPT_TRIALS,
    "accept_success": f"{accept_ok}/{ACCEPT_TRIALS}",
    "timeout_trials": TIMEOUT_TRIALS,
    "timeout_success": f"{timeout_ok}/{TIMEOUT_TRIALS}",
    "timeout_ms_p50": pct(timeout_vals, 50),
    "timeout_ms_p95": pct(timeout_vals, 95),
    "timeout_ms_min": min(timeout_vals) if timeout_vals else None,
    "timeout_ms_max": max(timeout_vals) if timeout_vals else None,
    "tail_false_transcription_trials": tail_bad,
    "exit_success": f"{sum(1 for r in accept_results if r.get('exit'))}/{ACCEPT_TRIALS}",
}
report = {
    "gate": "1A_follow_up_gate",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "noise_condition": "quiet_desk",
    "summary": summary,
    "accept_trials": accept_results,
    "timeout_trials": timeout_results,
}
out = Path("/var/lib/ai-chatbot/voice-benchmark") / f"phase1-1a-followup-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("GATE_1A_SUMMARY", json.dumps(summary, sort_keys=True), flush=True)
print("REPORT", out, flush=True)
