#!/usr/bin/env python3
"""Gate 1F CPU microbenchmark: raw slice vs filtered decimation on 48k->16k chunks."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.signal import decimate


def bench(fn, chunk, iterations=500):
    for _ in range(20):
        fn(chunk)
    t0 = time.perf_counter()
    p0 = time.process_time()
    for _ in range(iterations):
        fn(chunk)
    wall = time.perf_counter() - t0
    cpu = time.process_time() - p0
    return {
        "iterations": iterations,
        "wall_ms_per_chunk": round(wall * 1000.0 / iterations, 3),
        "cpu_ms_per_chunk": round(cpu * 1000.0 / iterations, 3),
        "wall_pct_of_80ms_chunk": round((wall / iterations) / 0.080 * 100.0, 3),
        "cpu_pct_of_80ms_chunk": round((cpu / iterations) / 0.080 * 100.0, 3),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default="/var/lib/ai-chatbot/voice-benchmark")
    ap.add_argument("--output", default=None, help="Explicit report JSON path")
    ap.add_argument("--iterations", type=int, default=500)
    args = ap.parse_args()

    chunk = np.random.randint(-2000, 2000, 3840).astype(np.int16)
    result = {
        "slice": bench(lambda a: a[::3], chunk, args.iterations),
        "decimate_fir_iir": bench(lambda a: decimate(a, 3).astype(np.int16), chunk, args.iterations),
    }
    result["added_cpu_ms_per_chunk"] = round(
        result["decimate_fir_iir"]["cpu_ms_per_chunk"] - result["slice"]["cpu_ms_per_chunk"], 3
    )
    result["added_cpu_pct_of_80ms_chunk"] = round(
        result["decimate_fir_iir"]["cpu_pct_of_80ms_chunk"] - result["slice"]["cpu_pct_of_80ms_chunk"], 3
    )
    result["target_le_5pct"] = result["added_cpu_pct_of_80ms_chunk"] <= 5.0
    report = {
        "gate": "1F_decimation_cpu_microbenchmark",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "cpu_microbenchmark": result,
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.output) if args.output else Path(args.out_dir) / f"phase1-1f-decimation-cpu-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("GATE_1F_DECIMATION_CPU", json.dumps(result, sort_keys=True), flush=True)
    print("REPORT", out, flush=True)


if __name__ == "__main__":
    main()
