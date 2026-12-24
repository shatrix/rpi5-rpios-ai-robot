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
LOG = Path("/var/log/robot-ai.log")
VOICE = "/usr/share/piper-voices/default.onnx"
IMMEDIATE_TRIALS = 20
PREROLL_TRIALS = 10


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


class LogReader:
    def __init__(self):
        self.offset = LOG.stat().st_size if LOG.exists() else 0

    def read(self):
        if not LOG.exists():
            return ""
        with open(LOG, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self.offset)
            text = f.read()
            self.offset = f.tell()
        return text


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
            time.sleep(0.04)


tmp = Path(tempfile.mkdtemp(prefix="phase1-1f-gate-"))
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


def play(name):
    subprocess.run(["aplay", "-q", str(tmp / f"{name}.wav")], check=False)


def end_followup(log_reader, event_reader):
    st = wait_state("follow_up", 6.0)
    if st != "follow_up":
        return False
    time.sleep(0.35)
    play("exit")
    ok = event_reader.wait_next(lambda e: e.get("event") == "follow_up_exit", 8.0)
    wait_state(("wake_listening", "idle"), 6.0)
    # "Okay." TTS sets the production 1.5 s wake-word cooldown; let it expire
    # before the next trial's wake phrase so we test the robot, not the harness.
    time.sleep(1.8)
    return bool(ok)


immediate_results = []
for trial in range(1, IMMEDIATE_TRIALS + 1):
    rec = {"trial": trial, "ok": False}
    try:
        wait_state(("wake_listening", "idle"), 6.0)
        time.sleep(1.8)
        log_reader = LogReader()
        event_reader = EventReader()
        play("wake")
        st = wait_state("listening", 4.0)
        rec["wake_state"] = st
        if st != "listening":
            rec["error"] = "wake_not_listening"
            immediate_results.append(rec)
            continue
        # speak immediately after wake chime/listening starts
        play("q")
        tr = event_reader.wait_next(lambda e: e.get("event") == "transcription_completed", 10.0)
        # parse transcribed text from log
        time.sleep(0.1)
        log_text = log_reader.read()
        transcribed = ""
        for line in log_text.splitlines():
            if "Transcribed:" in line:
                transcribed = line.split("Transcribed:", 1)[1].strip()
        rec["transcript"] = transcribed
        rec["transcription_event"] = bool(tr)
        rec["first_word_ok"] = "what" in transcribed.lower() or "time" in transcribed.lower()
        if tr:
            end_followup(log_reader, event_reader)
        rec["ok"] = rec["transcription_event"] and rec["first_word_ok"]
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    immediate_results.append(rec)
    if trial % 5 == 0 or trial == 1:
        print(f"1F immediate {trial}/{IMMEDIATE_TRIALS} ok={sum(1 for r in immediate_results if r.get('ok'))} last={rec.get('transcript')!r}", flush=True)

preroll_results = []
for trial in range(1, PREROLL_TRIALS + 1):
    rec = {"trial": trial, "ok": False}
    try:
        wait_state(("wake_listening", "idle"), 6.0)
        time.sleep(1.8)
        log_reader = LogReader()
        event_reader = EventReader()
        proc = subprocess.Popen(["aplay", "-q", str(tmp / "q.wav")])
        time.sleep(0.22)
        sockcmd("START_RECORDING")
        proc.wait()
        time.sleep(0.15)
        sockcmd("STOP_RECORDING")
        tr = event_reader.wait_next(lambda e: e.get("event") == "transcription_completed", 10.0)
        time.sleep(0.1)
        log_text = log_reader.read()
        transcribed = ""
        for line in log_text.splitlines():
            if "Transcribed:" in line:
                transcribed = line.split("Transcribed:", 1)[1].strip()
        rec["transcript"] = transcribed
        rec["transcription_event"] = bool(tr)
        rec["first_word_ok"] = "what" in transcribed.lower() or "time" in transcribed.lower()
        if tr:
            end_followup(log_reader, event_reader)
        rec["ok"] = rec["transcription_event"] and rec["first_word_ok"]
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    preroll_results.append(rec)
    if trial % 2 == 0 or trial == 1:
        print(f"1F preroll {trial}/{PREROLL_TRIALS} ok={sum(1 for r in preroll_results if r.get('ok'))} last={rec.get('transcript')!r}", flush=True)

immediate_ok = sum(1 for r in immediate_results if r.get("ok"))
preroll_ok = sum(1 for r in preroll_results if r.get("ok"))
summary = {
    "immediate_trials": IMMEDIATE_TRIALS,
    "immediate_success": f"{immediate_ok}/{IMMEDIATE_TRIALS}",
    "preroll_trials": PREROLL_TRIALS,
    "preroll_success": f"{preroll_ok}/{PREROLL_TRIALS}",
}
report = {
    "gate": "1F_audio_hygiene_immediate_and_preroll",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "noise_condition": "quiet_desk",
    "summary": summary,
    "immediate_trials": immediate_results,
    "preroll_trials": preroll_results,
}
out = Path("/var/lib/ai-chatbot/voice-benchmark") / f"phase1-1f-hygiene-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("GATE_1F_SUMMARY", json.dumps(summary, sort_keys=True), flush=True)
print("REPORT", out, flush=True)
