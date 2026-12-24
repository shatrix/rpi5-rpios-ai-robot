#!/usr/bin/env python3
"""Run physical-K1 acoustic barge-in trials for phone/second-mic calibration."""
import json
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

SOCK = "/run/ai-robot/ai-chatbot.sock"
METRICS = Path("/var/log/robot-voice-metrics.jsonl")
OUT_DIR = Path("/var/lib/ai-chatbot/voice-benchmark")
VOICE_MODEL = "/usr/share/piper-voices/default.onnx"
PROMPT_TEXT = "why is the sky blue"
TRIALS = 20
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
REPORT = OUT_DIR / f"phase1-1b-acoustic-session-{STAMP}.json"


def sock_cmd(cmd, timeout=2.0):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(SOCK)
        s.sendall(cmd.encode())
        return s.recv(4096).decode().strip()


def state():
    try:
        return json.loads(sock_cmd("STATUS")).get("state")
    except Exception:
        return None


def wait_state(predicate, timeout, poll=0.01):
    end = time.time() + timeout
    cur = None
    while time.time() < end:
        cur = state()
        if predicate(cur):
            return cur, time.time()
        time.sleep(poll)
    return cur, time.time()


def synth(text, path, td):
    if path.exists():
        path.unlink()
    subprocess.run(
        ["piper", "--model", VOICE_MODEL, "--output_file", str(path)],
        input=(text + "\n").encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )


def play(path):
    subprocess.run(["aplay", "-q", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    td = Path(tempfile.mkdtemp(prefix="acoustic-session-"))
    prompt_wav = td / "prompt.wav"
    cue_wav = td / "cue.wav"
    instr_wav = td / "instruction.wav"
    done_wav = td / "done.wav"
    synth(PROMPT_TEXT, prompt_wav, td)
    synth(
        "Acoustic test. I will say a question, then answer it. Press and hold the K1 button briefly while I am answering, then release. Do not speak. There will be twenty trials.",
        instr_wav,
        td,
    )
    synth("Test complete. Thank you.", done_wav, td)

    metrics_offset = METRICS.stat().st_size if METRICS.exists() else 0
    start_wall = time.time()
    report = {
        "gate": "1B_acoustic_k1_phone_session",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "metrics_offset_bytes": metrics_offset,
        "prompt_text": PROMPT_TEXT,
        "target_trials": TRIALS,
        "trials": [],
        "misses": [],
    }

    # Wait for wake listening before speaking instructions.
    st, _ = wait_state(lambda s: s in ("wake_listening", "idle"), 10.0)
    report["initial_state"] = st
    play(instr_wav)
    time.sleep(0.4)

    completed = 0
    attempts = 0
    max_attempts = TRIALS + 8
    while completed < TRIALS and attempts < max_attempts:
        attempts += 1
        idx = completed + 1
        st, _ = wait_state(lambda s: s in ("wake_listening", "idle"), 12.0)
        if st not in ("wake_listening", "idle"):
            report["misses"].append({"trial": idx, "attempt": attempts, "error": f"not ready state={st}"})
            continue
        # Spoken cue
        synth(f"Trial {idx}. Press K1 while I answer.", cue_wav, td)
        cue_t0 = time.time()
        play(cue_wav)
        time.sleep(0.45)

        rec = {
            "trial": idx,
            "attempt": attempts,
            "cue_start_wall": round(cue_t0, 4),
            "prompt_start_wall": None,
            "stop_recording_wall": None,
            "speaking_first_seen_wall": None,
            "interrupt_wall": None,
            "released_wake_wall": None,
            "states": [],
            "ok": False,
        }

        # Start recording and play the synthetic user prompt
        try:
            sock_cmd("START_RECORDING")
        except Exception as e:
            rec["error"] = f"start_recording: {e}"
            report["misses"].append(rec)
            continue
        st2, _ = wait_state(lambda s: s == "listening", 3.0)
        if st2 != "listening":
            rec["error"] = f"not listening after START_RECORDING: {st2}"
            report["misses"].append(rec)
            continue
        rec["prompt_start_wall"] = round(time.time(), 4)
        play(prompt_wav)
        time.sleep(0.3)
        rec["stop_recording_wall"] = round(time.time(), 4)
        sock_cmd("STOP_RECORDING")

        # Observe turn until physical K1 interrupts SPEAKING and we return to wake_listening
        t_end = time.time() + 22.0
        last_state = None
        saw_speaking = False
        interrupted = False
        missed = False
        while time.time() < t_end:
            now = time.time()
            st = state()
            if st != last_state:
                rec["states"].append({"t": round(now, 4), "state": st})
                last_state = st
            if st == "speaking":
                saw_speaking = True
                if rec["speaking_first_seen_wall"] is None:
                    rec["speaking_first_seen_wall"] = round(now, 4)
            elif st == "listening" and saw_speaking and not interrupted:
                interrupted = True
                rec["interrupt_wall"] = round(now, 4)
            if interrupted and st in ("wake_listening", "idle"):
                rec["released_wake_wall"] = round(now, 4)
                rec["ok"] = True
                break
            if saw_speaking and st in ("follow_up",):
                missed = True
                break
            if not saw_speaking and st in ("follow_up", "wake_listening", "idle") and rec["states"] and now - rec["stop_recording_wall"] > 2.0:
                missed = True
                break
            time.sleep(0.01)
        if rec["ok"]:
            completed += 1
            report["trials"].append(rec)
            print(f"TRIAL {idx}/20 ok interrupt={rec['interrupt_wall']} speaking_seen={rec['speaking_first_seen_wall']}", flush=True)
        else:
            rec["missed"] = True
            report["misses"].append(rec)
            print(f"MISS trial {idx}: saw_speaking={saw_speaking} interrupted={interrupted} imported={missed} states={[x['state'] for x in rec['states'][-8:]]}", flush=True)
            # Allow follow-up timeout / return to wake listening before retry
            wait_state(lambda s: s in ("wake_listening", "idle"), 12.0)
        time.sleep(0.4)

    end_wall = time.time()
    report["start_wall"] = round(start_wall, 4)
    report["end_wall"] = round(end_wall, 4)
    report["metrics_end_offset_bytes"] = METRICS.stat().st_size if METRICS.exists() else 0
    report["completed_trials"] = completed
    report["attempts"] = attempts
    report["overall_driver_ok"] = completed == TRIALS
    if completed == TRIALS:
        play(done_wav)
    REPORT.write_text(json.dumps(report, indent=2))
    Path("/tmp/phase1_1b_acoustic_session_latest.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"report": str(REPORT), "completed": completed, "attempts": attempts, "start_wall": round(start_wall, 4), "end_wall": round(end_wall, 4)}, indent=2))


if __name__ == "__main__":
    main()
