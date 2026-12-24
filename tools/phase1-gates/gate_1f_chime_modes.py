import json
import os
import re
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

CONFIG = Path("/etc/ai-chatbot/config.ini")
SOCK = "/run/ai-robot/ai-chatbot.sock"
METRICS = Path("/var/log/robot-voice-metrics.jsonl")
VOICE = "/usr/share/piper-voices/default.onnx"
TRIALS = 10
MODES = ["blocking", "async", "off"]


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
        time.sleep(0.03)
    return state()


def set_chime_mode(mode):
    text = CONFIG.read_text(encoding="utf-8")
    pattern = re.compile(r"(?m)^(\s*wake_chime_mode\s*=\s*).*$")
    if pattern.search(text):
        text = pattern.sub(lambda m: m.group(1) + mode, text)
    else:
        text = re.sub(r"(?m)^(\[conversation\]\s*\n)", r"\1wake_chime_mode = " + mode + "\n", text)
    CONFIG.write_text(text, encoding="utf-8")


def metrics_from(offset):
    rows = []
    try:
        with open(METRICS, "r", encoding="utf-8", errors="replace") as f:
            f.seek(offset)
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        pass
    return rows


tmp = Path(tempfile.mkdtemp(prefix="phase1-chime-retest-"))
wake_wav = tmp / "wake.wav"
subprocess.run(
    ["piper", "--model", VOICE, "--output_file", str(wake_wav)],
    input=b"Hey Jarvis.\n", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
)

original_text = CONFIG.read_text(encoding="utf-8")
m = re.search(r"(?m)^\s*wake_chime_mode\s*=\s*(.*)$", original_text)
original_mode = m.group(1).strip() if m else "blocking"
results = {}
try:
    for mode in MODES:
        set_chime_mode(mode)
        subprocess.run(["systemctl", "restart", "ai-chatbot"], check=True)
        wait_state(("wake_listening", "idle"), 12.0)
        time.sleep(1.2)
        trials = []
        for trial in range(1, TRIALS + 1):
            rec = {"trial": trial, "ok": False}
            try:
                wait_state(("wake_listening", "idle"), 6.0)
                time.sleep(1.8)
                offset = METRICS.stat().st_size if METRICS.exists() else 0
                proc = subprocess.Popen(["aplay", "-q", str(wake_wav)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                st = wait_state(("wake_detected", "listening"), 5.0)
                proc.wait()
                time.sleep(0.15)
                rows = metrics_from(offset)
                wake_count = sum(1 for r in rows if r.get("event") == "wake_word_detected")
                rec.update({
                    "wake_state": st,
                    "detections": wake_count,
                    "extra_detection": wake_count > 1,
                    "ok": st in ("wake_detected", "listening") and wake_count == 1,
                })
                # Cancel any turn/transcription cleanly, then let "Stopped." TTS/cooldown settle
                try:
                    if st in ("wake_detected", "listening", "follow_up"):
                        sockcmd("STOP_RECORDING")
                except Exception:
                    pass
                try:
                    sockcmd("STOP_MOTION")
                except Exception:
                    pass
                final = wait_state(("wake_listening", "idle"), 6.0)
                rec["final_state"] = final
                if final not in ("wake_listening", "idle"):
                    rec["ok"] = False
                time.sleep(2.2)
            except Exception as exc:
                rec["error"] = f"{type(exc).__name__}: {exc}"
            trials.append(rec)
            if trial % 5 == 0 or trial == 1:
                print(f"chime retest {mode} {trial}/{TRIALS} ok={sum(1 for r in trials if r.get('ok'))} wake_state={rec.get('wake_state')} det={rec.get('detections')}", flush=True)
        results[mode] = {
            "trials": trials,
            "success": f"{sum(1 for r in trials if r.get('ok'))}/{TRIALS}",
            "extra_detection_trials": sum(1 for r in trials if r.get("extra_detection")),
        }
finally:
    set_chime_mode(original_mode)
    subprocess.run(["systemctl", "restart", "ai-chatbot"], check=False)
    wait_state(("wake_listening", "idle"), 12.0)

report = {
    "gate": "1F_chime_modes_retest",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "noise_condition": "quiet_desk",
    "restored_mode": original_mode,
    "modes": results,
}
out = Path("/var/lib/ai-chatbot/voice-benchmark") / f"phase1-1f-chime-retest-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("GATE_1F_CHIME_RETEST", json.dumps({k: {"success": v["success"], "extra": v["extra_detection_trials"]} for k, v in results.items()}, sort_keys=True), flush=True)
print("REPORT", out, flush=True)
