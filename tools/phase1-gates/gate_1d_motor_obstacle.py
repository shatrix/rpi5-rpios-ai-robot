#!/usr/bin/env python3
"""Phase 1 Gate 1D: clean explore sanity + real obstacle avoidance regression."""
import json
import socket
import time
from datetime import datetime, timezone
from pathlib import Path

SOCKET = "/run/ai-robot/shatrox-motor-control.sock"
MOTION = Path("/run/ai-robot/motion.json")
OUT_DIR = Path("/var/lib/ai-chatbot/voice-benchmark")
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
REPORT = OUT_DIR / f"phase1-1d-obstacle-{STAMP}.json"


def send(cmd, timeout=2.0):
    payload = json.dumps(cmd).encode()
    t0 = time.perf_counter()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(SOCKET)
        s.sendall(payload)
        raw = s.recv(4096)
    ms = (time.perf_counter() - t0) * 1000.0
    try:
        resp = json.loads(raw.decode())
    except Exception:
        resp = {"raw": raw.decode(errors="replace")}
    return resp, ms


def motion():
    try:
        return json.loads(MOTION.read_text())
    except Exception:
        return {}


def status():
    return send({"action": "get_status"})[0]


def wait_action(targets, timeout):
    if isinstance(targets, str):
        targets = {targets}
    end = time.perf_counter() + timeout
    last = motion()
    while time.perf_counter() < end:
        last = motion()
        if last.get("action") in targets:
            return last, True
        time.sleep(0.01)
    return last, last.get("action") in targets


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "gate": "1D_obstacle_explore_regression",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "preflight": status(),
        "explore_trial": {},
        "obstacle_trial": {},
    }
    try:
        pre = report["preflight"]
        if pre.get("obstacle_detected") or min(pre.get("distance_left_cm", 0), pre.get("distance_right_cm", 0)) < 55:
            raise RuntimeError(f"Not enough clear space: {pre}")

        # Explore start -> status shows explore_mode/moving -> stop
        wait_action("stopped", 1.0)
        t0 = time.perf_counter()
        r_start, ack_start = send({"action": "explore_start"})
        m_explore, ok = wait_action({"exploring", "moving_forward"}, 1.0)
        time.sleep(0.45)
        mid_motion = motion()
        mid_status = status()
        t_stop = time.perf_counter()
        r_stop, ack_stop = send({"action": "explore_stop"})
        m_stopped, ok_stop = wait_action("stopped", 1.0)
        time.sleep(0.25)
        after_motion = motion()
        after_status = status()
        report["explore_trial"] = {
            "start_response": r_start,
            "start_ack_ms": round(ack_start, 2),
            "start_ok": r_start.get("status") == "ok" and ok,
            "motion_during": mid_motion,
            "status_during": mid_status,
            "stop_response": r_stop,
            "stop_ack_ms": round(ack_stop, 2),
            "stop_ok": r_stop.get("status") == "ok" and ok_stop and after_motion.get("action") == "stopped",
            "motion_after": after_motion,
            "status_after": after_status,
            "explore_cleared": after_status.get("explore_mode") is False and after_status.get("is_moving_forward") is False,
        }
        report["explore_trial"]["ok"] = bool(
            report["explore_trial"]["start_ok"]
            and mid_motion.get("action") == "exploring"
            and mid_status.get("explore_mode") is True
            and report["explore_trial"]["stop_ok"]
            and report["explore_trial"]["explore_cleared"]
        )

        # Approach obstacle in two short pulses; the second pulse should trigger avoidance
        # if the front wall/obstacle is within range. Stop is always issued in finally.
        wait_action("stopped", 1.0)
        st1 = status()
        r_p1, ack_p1 = send({"action": "move_forward", "speed": 50, "duration": 1.2})
        wait_action("stopped", 2.0)
        st2 = status()
        time.sleep(0.1)

        seq = []
        last_pair = None
        avoidance_seen = False
        avoidance_started = None
        t_cmd = time.perf_counter()
        r_p2, ack_p2 = send({"action": "move_forward", "speed": 50, "duration": 2.5})
        deadline = time.perf_counter() + 5.5
        stable_stopped_since = None
        while time.perf_counter() < deadline:
            m = motion()
            pair = (m.get("action"), m.get("obstacle"))
            if pair != last_pair:
                seq.append({"t": round(time.perf_counter() - t_cmd, 3), "action": pair[0], "obstacle": pair[1]})
                last_pair = pair
            if m.get("obstacle") not in (None, "none") or m.get("action") in ("moving_backward", "turning_left", "turning_right"):
                if not avoidance_seen:
                    avoidance_seen = True
                    avoidance_started = time.perf_counter()
            if avoidance_seen and m.get("action") == "stopped":
                if stable_stopped_since is None:
                    stable_stopped_since = time.perf_counter()
                elif time.perf_counter() - stable_stopped_since >= 0.25:
                    break
            else:
                stable_stopped_since = None
            time.sleep(0.01)

        final_motion = motion()
        final_status = status()
        report["obstacle_trial"] = {
            "pre_pulse_status": st1,
            "pulse1_response": r_p1,
            "pulse1_ack_ms": round(ack_p1, 2),
            "after_pulse1_status": st2,
            "pulse2_response": r_p2,
            "pulse2_ack_ms": round(ack_p2, 2),
            "motion_sequence": seq,
            "avoidance_seen": avoidance_seen,
            "avoidance_duration_s": round(time.perf_counter() - avoidance_started, 2) if avoidance_started else None,
            "final_motion": final_motion,
            "final_status": final_status,
            "ok": bool(
                r_p1.get("status") == "ok"
                and r_p2.get("status") in ("ok", "blocked")
                and st2.get("distance_cm", 999) < st1.get("distance_cm", 0)
                and final_motion.get("action") == "stopped"
                and final_status.get("status") == "ok"
                and final_status.get("avoidance_in_progress") is False
                and (avoidance_seen or final_status.get("obstacle_detected") is False)
            ),
        }
        # Strict obstacle-avoidance pass requires actual avoidance sequence.
        report["obstacle_trial"]["avoidance_regression_ok"] = bool(
            avoidance_seen
            and final_motion.get("action") == "stopped"
            and final_status.get("avoidance_in_progress") is False
        )
    finally:
        try:
            send({"action": "stop"})
        except Exception:
            pass

    report["overall_pass"] = bool(report["explore_trial"].get("ok") and report["obstacle_trial"].get("avoidance_regression_ok") and report["obstacle_trial"].get("ok"))
    REPORT.write_text(json.dumps(report, indent=2))
    Path("/tmp/phase1_1d_obstacle_latest.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
