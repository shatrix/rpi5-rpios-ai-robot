import json
import math
import os
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import piper  # noqa: F401
except Exception:
    pass

TRIALS = 20
SOCK = "/run/ai-robot/ai-chatbot.sock"
METRICS = Path("/var/log/robot-voice-metrics.jsonl")
VOICE = "/usr/share/piper-voices/default.onnx"


def sockcmd(cmd):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2.0)
        s.connect(SOCK)
        s.sendall(cmd.encode())
        return s.recv(4096).decode()


def status_state():
    try:
        return json.loads(sockcmd("STATUS")).get("state")
    except Exception:
        return None


def pct(values, p):
    if not values:
        return None
    vals = sorted(values)
    rank = max(1, min(len(vals), int(math.ceil(p / 100.0 * len(vals)))))
    return round(vals[rank - 1], 2)


def orphan_procs():
    out = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True).stdout
    bad = []
    for line in out.splitlines():
        if "piper" in line or "aplay" in line:
            if "grep" in line or "phase1_1b_gate" in line:
                continue
            bad.append(line.strip())
    return bad


def wait_state(targets, timeout):
    if isinstance(targets, str):
        targets = (targets,)
    end = time.time() + timeout
    while time.time() < end:
        st = status_state()
        if st in targets:
            return st
        time.sleep(0.02)
    return status_state()


tmp = Path(tempfile.mkdtemp(prefix="phase1-1b-gate-"))
for name, text in {
    "wake": "Hey Jarvis.",
    "q": "what is the date today",
}.items():
    subprocess.run(
        ["piper", "--model", VOICE, "--output_file", str(tmp / f"{name}.wav")],
        input=(text + "\n").encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )

results = []
for trial in range(1, TRIALS + 1):
    rec = {"trial": trial, "ok": False}
    try:
        if status_state() not in ("wake_listening", "idle"):
            wait_state(("wake_listening", "idle"), 6.0)
        subprocess.run(["aplay", "-q", str(tmp / "wake.wav")], check=False)
        st = wait_state(("wake_detected", "listening"), 4.0)
        if st not in ("wake_detected", "listening"):
            time.sleep(0.4)
            subprocess.run(["aplay", "-q", str(tmp / "wake.wav")], check=False)
            st = wait_state(("wake_detected", "listening"), 4.0)
        rec["wake_state"] = st
        if st not in ("wake_detected", "listening"):
            rec["error"] = "wake_not_detected"
            results.append(rec)
            continue
        time.sleep(1.2)
        subprocess.run(["aplay", "-q", str(tmp / "q.wav")], check=False)
        st = wait_state("speaking", 10.0)
        rec["speaking_state"] = st
        if st != "speaking":
            rec["error"] = "did_not_reach_speaking"
            results.append(rec)
            # recover
            try:
                sockcmd("RESET")
            except Exception:
                pass
            time.sleep(1.0)
            continue
        before_lines = METRICS.stat().st_size if METRICS.exists() else 0
        t0 = time.monotonic()
        resp = sockcmd("START_RECORDING")
        t1 = time.monotonic()
        st2 = wait_state(("listening",), 2.0)
        t2 = time.monotonic()
        # read new telemetry for cancel completion
        cancel_event = None
        sleeping = 0.05
        time.sleep(sleeping)
        with open(METRICS, "r", encoding="utf-8", errors="replace") as f:
            f.seek(before_lines)
            for line in f:
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("event") == "turn_cancel_completed":
                    cancel_event = row
        procs = orphan_procs()
        time.sleep(0.25)
        stop_resp = sockcmd("STOP_RECORDING")
        final = wait_state(("wake_listening", "idle"), 6.0)
        rec.update({
            "ok": resp == "OK" and st2 == "listening",
            "resp": resp,
            "command_ms": round((t1 - t0) * 1000.0, 2),
            "state_switch_ms": round((t2 - t0) * 1000.0, 2),
            "cancel_event_ms": cancel_event.get("latency_ms") if cancel_event else None,
            "state_after": st2,
            "orphans": procs,
            "stop_resp": stop_resp,
            "final_state": final,
        })
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    results.append(rec)
    if trial % 5 == 0:
        print(f"1B trial {trial}/{TRIALS} ok={sum(1 for r in results if r.get('ok'))} last={rec.get('command_ms')}/{rec.get('state_switch_ms')}/{rec.get('cancel_event_ms')}", flush=True)

oks = [r for r in results if r.get("ok")]
cmd = [r["command_ms"] for r in oks]
state = [r["state_switch_ms"] for r in oks]
cancel = [r["cancel_event_ms"] for r in oks if r.get("cancel_event_ms") is not None]
orphan_trials = [r["trial"] for r in oks if r.get("orphans")]
final_bad = [r["trial"] for r in oks if r.get("final_state") not in ("wake_listening", "idle")]
summary = {
    "trials": TRIALS,
    "success": f"{len(oks)}/{TRIALS}",
    "command_ms_p50": pct(cmd, 50), "command_ms_p95": pct(cmd, 95),
    "state_switch_ms_p50": pct(state, 50), "state_switch_ms_p95": pct(state, 95),
    "cancel_event_ms_p50": pct(cancel, 50), "cancel_event_ms_p95": pct(cancel, 95),
    "orphan_trials": orphan_trials,
    "final_state_bad_trials": final_bad,
}
report = {
    "gate": "1B_socket_k1_cancellation",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "noise_condition": "quiet_desk",
    "summary": summary,
    "trials": results,
}
out = Path("/var/lib/ai-chatbot/voice-benchmark") / f"phase1-1b-cancel-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("GATE_1B_SUMMARY", json.dumps(summary, sort_keys=True), flush=True)
print("REPORT", out, flush=True)
