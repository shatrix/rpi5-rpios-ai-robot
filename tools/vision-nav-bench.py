#!/usr/bin/env python3
"""Reproducible latency/answer benchmark for vision-navigation VLM prompts.

Runs on the Raspberry Pi (or any host with llama-server access). It can capture
fixed frames with rpicam-still at one or more resolutions and/or query existing
image files with the same one-token prompts used by vision navigation.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

try:
    import requests
except ImportError:  # pragma: no cover - Pi runtime has requests
    requests = None


DEFAULT_ENDPOINT = "http://127.0.0.1:8080/v1/chat/completions"
DEFAULT_MODEL = "qwen3.5"
PERSON_PROMPT = (
    "Is there a person in this image? Reply with exactly one token: "
    "YES_LEFT, YES_CENTER, YES_RIGHT, YES_CLOSE, or NO. "
    "Use YES_CLOSE if the person takes up most of the frame."
)
SEARCH_PROMPT = (
    "Is there a {object} visible in this image? "
    "Reply with exactly one token: YES_LEFT, YES_CENTER, YES_RIGHT, or NO."
)


def _capture(camera_cmd, width, height, output, timeout_ms, quality, immediate):
    args = [camera_cmd, "-o", output, "-t", str(timeout_ms)]
    if immediate:
        args.append("--immediate")
    args.extend([
        "--width", str(width),
        "--height", str(height),
        "-q", str(quality),
        "--thumb", "none",
        "--rotation", "180",
        "--nopreview",
    ])
    t0 = time.monotonic()
    proc = subprocess.run(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        timeout=10,
    )
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(
            f"capture failed ({proc.returncode}): {(proc.stderr or '').strip()[-200:]}"
        )
    return elapsed_ms, os.path.getsize(output)


def _query(endpoint, model, image_path, prompt, max_tokens, temperature):
    if requests is None:
        raise RuntimeError("requests is required")
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + b64},
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    }
    t0 = time.monotonic()
    resp = requests.post(endpoint, json=payload, timeout=60)
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    resp.raise_for_status()
    data = resp.json()
    answer = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage") or {}
    timings = data.get("timings") or {}
    keep = (
        "prompt_n",
        "predicted_n",
        "prompt_ms",
        "predicted_ms",
        "predicted_per_second",
    )
    return {
        "latency_ms": round(elapsed_ms, 1),
        "answer": (answer or "").strip(),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "timings": {k: round(v, 2) for k, v in timings.items() if k in keep and isinstance(v, (int, float))},
    }


def _summary(rows, key="latency_ms"):
    values = sorted(float(r[key]) for r in rows if r.get(key) is not None)
    if not values:
        return {}
    return {
        "count": len(values),
        "min_ms": round(values[0], 1),
        "p50_ms": round(statistics.median(values), 1),
        "p95_ms": round(values[max(0, int(len(values) * 0.95) - 1)], 1),
        "max_ms": round(values[-1], 1),
        "mean_ms": round(sum(values) / len(values), 1),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=os.environ.get("LLAMA_ENDPOINT", DEFAULT_ENDPOINT))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--task", choices=("all", "person", "search"), default="all")
    parser.add_argument("--object", default="phone", help="target object for search prompt")
    parser.add_argument("--max-tokens", type=int, default=8)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--image", action="append", default=[], help="existing image path (repeatable)")
    parser.add_argument("--capture-res", action="append", default=[], metavar="WxH",
                        help="capture a frame at WxH via rpicam-still (repeatable)")
    parser.add_argument("--capture-timeout-ms", type=int, default=350)
    parser.add_argument("--quality", type=int, default=75)
    parser.add_argument("--immediate", action="store_true",
                        help="pass --immediate to rpicam-still for fast capture")
    parser.add_argument("--json-out", help="optional path to write full JSON report")
    args = parser.parse_args(argv)

    tasks = ["person", "search"] if args.task == "all" else [args.task]
    temp_dir = tempfile.mkdtemp(prefix="vision-nav-bench-")
    runs = []
    capture_rows = []
    try:
        inputs = [("image", path, 0.0, None) for path in args.image]
        if args.capture_res:
            camera_cmd = shutil.which("rpicam-still") or shutil.which("libcamera-still")
            if not camera_cmd:
                parser.error("--capture-res requested but rpicam-still/libcamera-still not found")
            for res in args.capture_res:
                try:
                    width, height = (int(part) for part in res.lower().split("x", 1))
                except Exception:
                    parser.error(f"invalid --capture-res {res!r}; expected WxH")
                out = os.path.join(temp_dir, f"frame_{width}x{height}.jpg")
                capture_ms, size_bytes = _capture(
                    camera_cmd,
                    width,
                    height,
                    out,
                    args.capture_timeout_ms,
                    args.quality,
                    args.immediate,
                )
                capture_rows.append({
                    "source": res,
                    "capture_ms": round(capture_ms, 1),
                    "bytes": size_bytes,
                })
                inputs.append((f"capture {res}", out, capture_ms, size_bytes))

        if not inputs:
            parser.error("provide --image and/or --capture-res")

        for source, image_path, capture_ms, size_bytes in inputs:
            for task in tasks:
                prompt = (
                    PERSON_PROMPT
                    if task == "person"
                    else SEARCH_PROMPT.format(object=args.object)
                )
                for repeat in range(max(1, args.repeats)):
                    row = _query(
                        args.endpoint,
                        args.model,
                        image_path,
                        prompt,
                        args.max_tokens,
                        args.temperature,
                    )
                    row.update({
                        "source": source,
                        "image": os.path.basename(image_path),
                        "task": task,
                        "repeat": repeat + 1,
                        "capture_ms": round(capture_ms, 1) if capture_ms else None,
                        "bytes": size_bytes,
                    })
                    runs.append(row)
                    print(json.dumps(row, sort_keys=True), flush=True)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    report = {
        "endpoint": args.endpoint,
        "model": args.model,
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
        "captures": capture_rows,
        "runs": runs,
        "summary": {
            "capture_ms": _summary(capture_rows, "capture_ms") if capture_rows else {},
            "vlm_latency_ms": _summary(runs, "latency_ms"),
        },
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, sort_keys=True)
    print("SUMMARY " + json.dumps(report["summary"], sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
