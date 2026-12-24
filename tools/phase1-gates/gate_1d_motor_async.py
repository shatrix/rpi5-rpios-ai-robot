#!/usr/bin/env python3
"""Phase 1 Gate 1D: live async motor socket + generation timer tests (floor-safe)."""
import json
import os
import socket
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

SOCKET = "/run/ai-robot/shatrox-motor-control.sock"
MOTION = Path("/run/ai-robot/motion.json")
OUT_DIR = Path("/var/lib/ai-chatbot/voice-benchmark")
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
REPORT = OUT_DIR / f"phase1-1d-async-{STAMP}.json"


def send(cmd, timeout=2.0):
    payload = json.dumps(cmd).encode()
    t0 = time.perf_counter()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(SOCKET)
        s.sendall(payload)
        raw = s.recv(4096)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    try:
        resp = json.loads(raw.decode())
    except Exception:
        resp = {"raw": raw.decode(errors="replace")}
    return resp, elapsed_ms


def motion():
    try:
        return json.loads(MOTION.read_text())
    except Exception:
        return {}


def wait_action(targets, timeout, start=None):
    if isinstance(targets, str):
        targets = {targets}
    t0 = start if start is not None else time.perf_counter()
    end = time.perf_counter() + timeout
    last = motion()
    while time.perf_counter() < end:
        last = motion()
        if last.get("action") in targets:
            return last, (time.perf_counter() - t0) * 1000.0
        time.sleep(0.01)
    return last, (time.perf_counter() - t0) * 1000.0


def wait_stopped(timeout, start=None):
    return wait_action("stopped", timeout, start=start)


def stop_now():
    try:
        resp, ms = send({"action": "stop"})
        return resp, ms
    except Exception as exc:
        return {"status": "error", "message": str(exc)}, None


def preflight():
    resp, ms = send({"action": "get_status"})
    m = motion()
    ok = (
        resp.get("status") == "ok"
        and m.get("action") == "stopped"
        and not resp.get("obstacle_detected")
        and resp.get("distance_left_cm", 0) > 30
        and resp.get("distance_right_cm", 0) > 30
    )
    return {"status_response": resp, "ack_ms": round(ms, 2), "motion": m, "ok": ok}


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "gate": "1D_live_async_motor_floor",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "host": socket.gethostname(),
        "preflight": preflight(),
        "single_trials": {},
        "overlap_trials": [],
        "stop_trials": [],
        "final": {},
    }
    if not report["preflight"]["ok"]:
        Path("/tmp/phase1_1d_async_latest.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
        raise SystemExit(2)

    try:
        # Single trial: 90 deg right? gate says turn_left 90 at speed 100
        t_cmd = time.perf_counter()
        resp, ack_ms = send({"action": "turn_left", "speed": 100, "angle": 90})
        m_mid = motion()
        m_end, stop_ms = wait_stopped(2.0, start=t_cmd)
        report["single_trials"]["turn_left_90_speed100"] = {
            "response": resp,
            "ack_ms": round(ack_ms, 2),
            "async_ok": resp.get("status") == "ok" and resp.get("async") is True and ack_ms < 100.0,
            "motion_immediate": m_mid,
            "motion_immediate_action_ok": m_mid.get("action") == "turning_left",
            "final_motion": m_end,
            "stop_elapsed_ms": round(stop_ms, 2),
            "duration_ok": 450.0 <= stop_ms <= 1100.0,
        }
        time.sleep(0.15)

        # Single trial: 360 deg at speed 50. Controller clamps effective speed to
        # MIN_MOTOR_THRESHOLD=60: expected 4*0.65*100/60 = 4.333 s (not 5.2 s).
        expected_360_ms = 4.0 * 0.65 * 100.0 / 60.0 * 1000.0
        t_cmd = time.perf_counter()
        resp, ack_ms = send({"action": "turn_left", "speed": 50, "angle": 360})
        m_mid = motion()
        m_end, stop_ms = wait_stopped(7.0, start=t_cmd)
        report["single_trials"]["turn_left_360_speed50"] = {
            "response": resp,
            "ack_ms": round(ack_ms, 2),
            "async_ok": resp.get("status") == "ok" and resp.get("async") is True and ack_ms < 100.0,
            "motion_immediate": m_mid,
            "motion_immediate_action_ok": m_mid.get("action") == "turning_left",
            "final_motion": m_end,
            "stop_elapsed_ms": round(stop_ms, 2),
            "expected_ms_effective_speed60": round(expected_360_ms, 1),
            "duration_ok": 3900.0 <= stop_ms <= 4900.0,
        }
        time.sleep(0.15)

        # 10 overlap trials: forward 0.5s then immediate turn_left 90; old timer must not stop new turn
        for i in range(1, 11):
            wait_stopped(1.0)
            t_fwd = time.perf_counter()
            r_fwd, ack_fwd = send({"action": "move_forward", "speed": 50, "duration": 0.5})
            r_turn, ack_turn = send({"action": "turn_left", "speed": 100, "angle": 90})
            t_turn = time.perf_counter()
            # Check motion state just after old forward timer deadline (~0.5s from forward send)
            target_check = t_fwd + 0.56
            now = time.perf_counter()
            if now < target_check:
                time.sleep(target_check - now)
            at_old_deadline = motion()
            m_end, stop_ms = wait_stopped(1.5, start=t_turn)
            rec = {
                "trial": i,
                "forward_response": r_fwd,
                "forward_ack_ms": round(ack_fwd, 2),
                "turn_response": r_turn,
                "turn_ack_ms": round(ack_turn, 2),
                "action_at_forward_deadline": at_old_deadline,
                "turn_still_active_after_old_timer": at_old_deadline.get("action") == "turning_left",
                "stop_elapsed_from_turn_ms": round(stop_ms, 2),
                "final_action": m_end.get("action"),
                "ack_and_async_ok": (
                    r_fwd.get("status") == "ok"
                    and r_fwd.get("async") is True
                    and ack_fwd < 100.0
                    and r_turn.get("status") == "ok"
                    and r_turn.get("async") is True
                    and ack_turn < 100.0
                ),
            }
            rec["ok"] = bool(
                rec["ack_and_async_ok"]
                and rec["turn_still_active_after_old_timer"]
                and rec["final_action"] == "stopped"
                and 450.0 <= stop_ms <= 1100.0
            )
            report["overlap_trials"].append(rec)
            time.sleep(0.08)

        # 10 stop-during-motion trials
        for i in range(1, 11):
            wait_stopped(1.0)
            r_turn, ack_turn = send({"action": "turn_left", "speed": 50, "angle": 360})
            time.sleep(0.20)
            mid = motion()
            t_stop = time.perf_counter()
            r_stop, ack_stop = send({"action": "stop"})
            m_stop = motion()
            # confirm no delayed timer resumes/stops anything; wait 0.4s and read again
            t_after = time.perf_counter()
            time.sleep(max(0.0, 0.40 - (time.perf_counter() - t_after)))
            after = motion()
            rec = {
                "trial": i,
                "start_response": r_turn,
                "start_ack_ms": round(ack_turn, 2),
                "motion_before_stop": mid,
                "stop_response": r_stop,
                "stop_ack_ms": round(ack_stop, 2),
                "motion_immediate_after_stop": m_stop,
                "motion_after_400ms": after,
                "still_moving_before_stop": mid.get("action") == "turning_left",
                "stopped_immediately": m_stop.get("action") == "stopped" and ack_stop < 100.0,
                "remains_stopped": after.get("action") == "stopped",
                "ack_and_async_ok": (
                    r_turn.get("status") == "ok"
                    and r_turn.get("async") is True
                    and ack_turn < 100.0
                    and r_stop.get("status") == "ok"
                ),
            }
            rec["ok"] = bool(
                rec["ack_and_async_ok"]
                and rec["still_moving_before_stop"]
                and rec["stopped_immediately"]
                and rec["remains_stopped"]
            )
            report["stop_trials"].append(rec)
            time.sleep(0.08)
    finally:
        stop_now()

    time.sleep(0.2)
    report["final"] = {
        "motion": motion(),
        "status": send({"action": "get_status"})[0],
        "overlap_ok_count": sum(1 for r in report["overlap_trials"] if r.get("ok")),
        "overlap_total": len(report["overlap_trials"]),
        "stop_ok_count": sum(1 for r in report["stop_trials"] if r.get("ok")),
        "stop_total": len(report["stop_trials"]),
    }
    overlap_acks = [r["turn_ack_ms"] for r in report["overlap_trials"]]
    stop_acks = [r["stop_ack_ms"] for r in report["stop_trials"]]
    s90 = report["single_trials"]["turn_left_90_speed100"]
    s360 = report["single_trials"]["turn_left_360_speed50"]
    passes = {
        "turn_90_ack_async_duration": all([s90["async_ok"], s90["motion_immediate_action_ok"], s90["duration_ok"]]),
        "turn_360_ack_async_no_timeout": all([s360["async_ok"], s360["motion_immediate_action_ok"], s360["duration_ok"]]),
        "overlap_20_20_cases": report["final"]["overlap_ok_count"] == 10 and report["final"]["stop_ok_count"] == 10,
        "final_stopped": report["final"]["motion"].get("action") == "stopped",
    }
    report["passes"] = passes
    report["overall_pass"] = all(passes.values())
    report["ack_summary"] = {
        "overlap_turn_ack_p50_ms": round(statistics.median(overlap_acks), 2) if overlap_acks else None,
        "overlap_turn_ack_max_ms": round(max(overlap_acks), 2) if overlap_acks else None,
        "stop_ack_p50_ms": round(statistics.median(stop_acks), 2) if stop_acks else None,
        "stop_ack_max_ms": round(max(stop_acks), 2) if stop_acks else None,
    }
    REPORT.write_text(json.dumps(report, indent=2))
    Path("/tmp/phase1_1d_async_latest.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"report": str(REPORT), "passes": passes, "overall_pass": report["overall_pass"], "final": report["final"], "ack_summary": report["ack_summary"], "s90": s90, "s360": s360}, indent=2))


if __name__ == "__main__":
    main()
