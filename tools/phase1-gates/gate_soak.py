import configparser
import csv
import json
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

SOCK = "/run/ai-robot/ai-chatbot.sock"
CONFIG = "/etc/ai-chatbot/config.ini"


def read_ini_value(section, key, default=None):
    cfg = configparser.ConfigParser()
    cfg.read(CONFIG)
    try:
        return cfg.get(section, key, fallback=default)
    except Exception:
        return default
METRICS = Path("/var/log/robot-voice-metrics.jsonl")
VOICE = "/usr/share/piper-voices/default.onnx"
OUT_DIR = Path("/var/lib/ai-chatbot/voice-benchmark")
DURATION = 3600.0
SAMPLE_INTERVAL = 10.0
ACTION_INTERVAL = 120.0
ACTION_START = 20.0
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
CSV_PATH = OUT_DIR / f"soak-{STAMP}.csv"
REPORT_PATH = OUT_DIR / f"phase1-soak-{STAMP}.json"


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
        time.sleep(0.05)
    return state()


def wait_leave_state(left, targets, timeout):
    end = time.time() + timeout
    while time.time() < end:
        st = state()
        if st in targets:
            return st
        if st not in (left,):
            # Allow transcribing/answering/speaking transition
            if st in targets:
                return st
        time.sleep(0.05)
    return state()


def read_text(path):
    try:
        return Path(path).read_text().strip()
    except Exception:
        return ""


def meminfo():
    vals = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            parts = line.split(":")
            if len(parts) >= 2:
                f = parts[1].split()
                if f and f[0].isdigit():
                    vals[parts[0]] = int(f[0])
    except Exception:
        pass
    return vals


def rss_mb(pid):
    if not pid:
        return None
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024.0, 1)
    except Exception:
        return None
    return None


def service_pid(name):
    try:
        out = subprocess.run(
            ["systemctl", "show", name, "-p", "MainPID", "--value"],
            capture_output=True, text=True, timeout=2,
        ).stdout.strip()
        return int(out) if out.isdigit() and int(out) > 0 else None
    except Exception:
        return None


def service_restarts(name):
    try:
        out = subprocess.run(
            ["systemctl", "show", name, "-p", "NRestarts", "--value"],
            capture_output=True, text=True, timeout=2,
        ).stdout.strip()
        return int(out) if out.isdigit() else 0
    except Exception:
        return 0


def sample_resources(elapsed, llama_pid, chatbot_pid):
    mi = meminfo()
    temp = read_text("/sys/class/thermal/thermal_zone0/temp")
    freq = read_text("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    throttled = ""
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=1).stdout
        m = re.search(r"throttled=(0x[0-9a-fA-F]+)", out)
        if m:
            throttled = m.group(1).lower()
    except Exception:
        pass
    try:
        load = os.getloadavg()
    except Exception:
        load = (0, 0, 0)
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_s": round(elapsed, 1),
        "temp_c": round(int(temp) / 1000.0, 1) if temp.isdigit() else None,
        "freq_mhz": round(int(freq) / 1000.0, 1) if freq.isdigit() else None,
        "throttled": throttled,
        "llama_rss_mb": rss_mb(llama_pid),
        "ai_chatbot_rss_mb": rss_mb(chatbot_pid),
        "mem_total_mb": int(mi.get("MemTotal", 0) / 1024) if mi else None,
        "mem_available_mb": int(mi.get("MemAvailable", 0) / 1024) if mi else None,
        "swap_total_mb": int(mi.get("SwapTotal", 0) / 1024) if mi else None,
        "swap_free_mb": int(mi.get("SwapFree", 0) / 1024) if mi else None,
        "load1": round(load[0], 2),
    }


tmp = Path(tempfile.mkdtemp(prefix="phase1-soak-"))
wavs = {
    "time": "what time is it",
    "chat": "what is the capital of egypt",
    "exit": "thats all",
}
for name, text in wavs.items():
    subprocess.run(
        ["piper", "--model", VOICE, "--output_file", str(tmp / f"{name}.wav")],
        input=(text + "\n").encode(),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )


def play(name):
    subprocess.run(["aplay", "-q", str(tmp / f"{name}.wav")], check=False)


def k1_start_and_ask(wav_name):
    wait_state(("wake_listening", "idle"), 8.0)
    sockcmd("START_RECORDING")
    st = wait_state("listening", 3.0)
    if st != "listening":
        raise RuntimeError(f"k1_start_failed state={st}")
    play(wav_name)
    time.sleep(0.25)
    sockcmd("STOP_RECORDING")


def recover():
    try:
        sockcmd("STOP_RECORDING")
    except Exception:
        pass
    try:
        sockcmd("STOP_MOTION")
    except Exception:
        pass
    wait_state(("wake_listening", "idle"), 6.0)
    time.sleep(1.8)


def action_followup():
    k1_start_and_ask("time")
    st = wait_state(("transcribing", "answering", "speaking"), 10.0)
    if st not in ("transcribing", "answering", "speaking", "follow_up"):
        raise RuntimeError(f"first_answer_missing state={st}")
    st = wait_state("follow_up", 15.0)
    if st != "follow_up":
        raise RuntimeError(f"first_followup_missing state={st}")
    time.sleep(0.4)
    play("time")
    time.sleep(0.25)
    st = wait_state(("transcribing", "answering", "speaking"), 10.0)
    if st not in ("transcribing", "answering", "speaking"):
        raise RuntimeError(f"followup_not_transcribed state={st}")
    st = wait_state("follow_up", 15.0)
    if st != "follow_up":
        raise RuntimeError(f"second_followup_missing state={st}")
    time.sleep(0.4)
    play("exit")
    wait_state(("wake_listening", "idle"), 12.0)
    time.sleep(0.6)
    return True


def action_direct(wav_name):
    k1_start_and_ask(wav_name)
    st = wait_state(("transcribing", "answering", "speaking"), 10.0)
    if st not in ("transcribing", "answering", "speaking", "follow_up"):
        raise RuntimeError(f"answer_missing state={st}")
    st = wait_state("follow_up", 15.0)
    if st != "follow_up":
        raise RuntimeError(f"followup_missing state={st}")
    time.sleep(0.4)
    play("exit")
    wait_state(("wake_listening", "idle"), 12.0)
    time.sleep(0.6)
    return True


def action_cancel():
    k1_start_and_ask("time")
    st = wait_state("speaking", 12.0)
    if st != "speaking":
        raise RuntimeError(f"not_speaking state={st}")
    t0 = time.monotonic()
    sockcmd("START_RECORDING")
    st = wait_state("listening", 2.0)
    if st != "listening":
        raise RuntimeError(f"cancel_listen_failed state={st}")
    time.sleep(0.25)
    sockcmd("STOP_RECORDING")
    wait_state(("wake_listening", "idle"), 10.0)
    time.sleep(1.0)
    return round((time.monotonic() - t0) * 1000.0, 2)


# Build interleaved action queue: 10 follow-up turns, 5 direct, 5 chat, 5 cancels = 25 actions
pools = {
    "followup": [("followup", None)] * 10,
    "direct": [("direct", "time")] * 5,
    "chat": [("direct", "chat")] * 5,
    "cancel": [("cancel", None)] * 5,
}
actions = []
while any(pools.values()):
    for key in ("followup", "direct", "chat", "cancel"):
        if pools[key]:
            actions.append(pools[key].pop())

OUT_DIR.mkdir(parents=True, exist_ok=True)
start_wall = time.time()
start_mono = time.monotonic()
llama_pid = service_pid("llama-server")
chatbot_pid = service_pid("ai-chatbot")
restarts_before = {
    "ai-chatbot": service_restarts("ai-chatbot"),
    "llama-server": service_restarts("llama-server"),
}
metrics_offset = METRICS.stat().st_size if METRICS.exists() else 0

samples = []
sample_stop = threading.Event()
sample_lock = threading.Lock()


def sample_loop():
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        writer = None
        while not sample_stop.is_set():
            elapsed = time.monotonic() - start_mono
            row = sample_resources(elapsed, llama_pid, chatbot_pid)
            with sample_lock:
                samples.append(row)
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=list(row.keys()))
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            if elapsed >= DURATION:
                break
            sample_stop.wait(SAMPLE_INTERVAL)


sampler = threading.Thread(target=sample_loop, daemon=True, name="SoakSampler")
sampler.start()

action_results = []
action_index = 0
try:
    while True:
        elapsed = time.monotonic() - start_mono
        if elapsed >= DURATION:
            break
        if action_index < len(actions):
            due = ACTION_START + action_index * ACTION_INTERVAL
            if elapsed >= due:
                kind, arg = actions[action_index]
                action_index += 1
                t0 = time.monotonic()
                rec = {"index": action_index, "kind": kind, "arg": arg, "elapsed_s": round(elapsed, 1)}
                try:
                    if kind == "followup":
                        result = action_followup()
                    elif kind == "direct":
                        result = action_direct(arg)
                    elif kind == "cancel":
                        result = action_cancel()
                    else:
                        result = False
                    rec["ok"] = bool(result)
                    rec["result"] = result
                except Exception as exc:
                    rec["ok"] = False
                    rec["error"] = f"{type(exc).__name__}: {exc}"
                    try:
                        recover()
                    except Exception:
                        pass
                rec["duration_ms"] = round((time.monotonic() - t0) * 1000.0, 1)
                action_results.append(rec)
                print(f"SOAK action {action_index}/{len(actions)} {kind} ok={rec['ok']} elapsed={elapsed:.0f}s dur={rec['duration_ms']}ms {rec.get('error','')}", flush=True)
        time.sleep(0.5)
finally:
    sample_stop.set()
    sampler.join(timeout=3.0)

end_wall = time.time()
restarts_after = {
    "ai-chatbot": service_restarts("ai-chatbot"),
    "llama-server": service_restarts("llama-server"),
}

# Wake-word detections during soak window
wake_events = []
if METRICS.exists():
    with open(METRICS, "r", encoding="utf-8", errors="replace") as f:
        f.seek(metrics_offset)
        for line in f:
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("event") == "wake_word_detected" and row.get("ts", 0) >= start_wall and row.get("ts", 0) <= end_wall:
                wake_events.append({
                    "ts": row.get("ts"),
                    "score": row.get("score"),
                    "model": row.get("model"),
                    "turn_id": row.get("turn_id"),
                })

# OOM / kernel messages during soak
oom_lines = []
try:
    out = subprocess.run(
        ["journalctl", "-k", "--since", datetime.fromtimestamp(start_wall).strftime("%Y-%m-%d %H:%M:%S"), "--no-pager"],
        capture_output=True, text=True, timeout=10,
    ).stdout
    oom_lines = [ln for ln in out.splitlines() if re.search(r"out of memory|oom-kill|oom_reaper", ln, re.I)]
except Exception:
    pass

with sample_lock:
    sample_snapshot = list(samples)


def numeric_series(key):
    return [r[key] for r in sample_snapshot if isinstance(r.get(key), (int, float))]


llama_rss = numeric_series("llama_rss_mb")
mem_avail = numeric_series("mem_available_mb")
swap_free = numeric_series("swap_free_mb")
chatbot_rss = numeric_series("ai_chatbot_rss_mb")
temps = numeric_series("temp_c")
throttle_bad = [r for r in sample_snapshot if r.get("throttled") not in ("0x0", "", None)]
rss_at_15 = None
for r in sample_snapshot:
    if r.get("elapsed_s", 0) >= 900:
        rss_at_15 = r.get("llama_rss_mb")
        break
if rss_at_15 is None and llama_rss:
    rss_at_15 = llama_rss[0]
rss_end = llama_rss[-1] if llama_rss else None
rss_growth_mb = round(rss_end - rss_at_15, 1) if rss_end is not None and rss_at_15 is not None else None
rss_growth_pct = round(rss_growth_mb / rss_at_15 * 100.0, 1) if rss_growth_mb is not None and rss_at_15 else None
swap_drop_mb = round(swap_free[0] - min(swap_free), 1) if swap_free else None
restart_deltas = {k: restarts_after[k] - restarts_before[k] for k in restarts_before}

WARM_WAKE_THRESHOLD = read_ini_value("wake_word", "threshold")
WARM_SWAPPINESS = read_text("/proc/sys/vm/swappiness")
threshold_rss = max(150.0, 0.10 * rss_at_15) if rss_at_15 else 150.0
summary = {
    "condition": "living_room_noisy_household (TV on, people talking/moving); wake_word_threshold=%s; vm.swappiness=%s" % (WARM_WAKE_THRESHOLD, WARM_SWAPPINESS),
    "wake_word_threshold": WARM_WAKE_THRESHOLD,
    "vm_swappiness": WARM_SWAPPINESS,
    "duration_s": round(end_wall - start_wall, 1),
    "samples": len(sample_snapshot),
    "actions_total": len(actions),
    "actions_run": len(action_results),
    "actions_ok": sum(1 for r in action_results if r.get("ok")),
    "actions_by_kind": {
        k: {"run": sum(1 for r in action_results if r["kind"] == k), "ok": sum(1 for r in action_results if r["kind"] == k and r.get("ok"))}
        for k in ("followup", "direct", "cancel")
    },
    "action_errors": [r for r in action_results if not r.get("ok")],
    "wake_word_detected_count": len(wake_events),
    "wake_events": wake_events,
    "service_restarts_before": restarts_before,
    "service_restarts_after": restarts_after,
    "service_restart_deltas": restart_deltas,
    "oom_lines": oom_lines,
    "temp_c_min": min(temps) if temps else None,
    "temp_c_max": max(temps) if temps else None,
    "throttle_nonzero_samples": len(throttle_bad),
    "llama_rss_start_mb": llama_rss[0] if llama_rss else None,
    "llama_rss_at_15min_mb": rss_at_15,
    "llama_rss_end_mb": rss_end,
    "llama_rss_max_mb": max(llama_rss) if llama_rss else None,
    "llama_rss_growth_after_15min_mb": rss_growth_mb,
    "llama_rss_growth_after_15min_pct": rss_growth_pct,
    "mem_available_start_mb": mem_avail[0] if mem_avail else None,
    "mem_available_min_mb": min(mem_avail) if mem_avail else None,
    "mem_available_end_mb": mem_avail[-1] if mem_avail else None,
    "swap_free_start_mb": swap_free[0] if swap_free else None,
    "swap_free_min_mb": min(swap_free) if swap_free else None,
    "swap_drop_mb": swap_drop_mb,
    "ai_chatbot_rss_max_mb": max(chatbot_rss) if chatbot_rss else None,
}
summary["passes"] = {
    "no_oom": len(oom_lines) == 0,
    "no_service_restart": all(delta == 0 for delta in restart_deltas.values()),
    "mem_available_ge_300mb": (min(mem_avail) if mem_avail else 0) >= 300,
    "swap_drop_le_50mb": (swap_drop_mb is not None and swap_drop_mb <= 50),
    "no_throttle_samples": len(throttle_bad) == 0,
    "rss_growth_within_limit": (rss_growth_mb is not None and rss_growth_mb <= threshold_rss),
}
summary["overall_pass"] = all(summary["passes"].values())
report = {
    "gate": "soak_60min_and_false_wake",
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "condition": "living_room_noisy_household (TV on, people talking/moving); wake_word_threshold=%s; vm.swappiness=%s" % (WARM_WAKE_THRESHOLD, WARM_SWAPPINESS),
    "wake_word_threshold": WARM_WAKE_THRESHOLD,
    "vm_swappiness": WARM_SWAPPINESS,
    "started_at": datetime.fromtimestamp(start_wall, timezone.utc).isoformat(),
    "ended_at": datetime.fromtimestamp(end_wall, timezone.utc).isoformat(),
    "csv_path": str(CSV_PATH),
    "summary": summary,
    "actions": action_results,
}
REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("SOAK_SUMMARY", json.dumps(summary, sort_keys=True), flush=True)
print("SOAK_REPORT", str(REPORT_PATH), flush=True)
print("SOAK_CSV", str(CSV_PATH), flush=True)
