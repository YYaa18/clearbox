#!/usr/bin/env python3
"""NFR-05 benchmark: 100 fixed noop RPC calls with 1 KiB input/output on a warm Worker."""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

from clearbox_server.worker_manager import WorkerManager


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    idx = math.ceil(0.95 * len(ordered)) - 1
    return ordered[max(0, min(idx, len(ordered) - 1))]


def run_benchmark(iterations: int = 100) -> dict[str, object]:
    payload = "x" * 1024  # exactly 1 KiB UTF-8
    wm = WorkerManager()
    overheads_ms: list[float] = []
    totals_ms: list[float] = []
    worker_ms_list: list[float] = []
    failures = 0

    try:
        info = wm.ensure_started("native")
        worker = wm.get("native")
        # 1 warmup call
        worker.noop(payload)
        for _ in range(iterations):
            echoed, total_ms, w_ms = worker.noop(payload)
            if echoed != payload:
                failures += 1
            overhead = max(0.0, total_ms - w_ms)
            totals_ms.append(total_ms)
            worker_ms_list.append(w_ms)
            overheads_ms.append(overhead)

        result = {
            "metric": "NFR-05",
            "iterations": iterations,
            "failures": failures,
            "payload_bytes": len(payload.encode("utf-8")),
            "worker_python": info.python_executable,
            "worker_pid": info.pid,
            "pid_isolated": info.to_dict()["pid_isolated"],
            "venv_isolated": info.to_dict()["venv_isolated"],
            "median_overhead_ms": round(statistics.median(overheads_ms), 4),
            "p95_overhead_ms": round(p95(overheads_ms), 4),
            "max_overhead_ms": round(max(overheads_ms), 4),
            "median_total_ms": round(statistics.median(totals_ms), 4),
            "p95_total_ms": round(p95(totals_ms), 4),
            "threshold_p95_ms": 50.0,
            "passed": failures == 0 and p95(overheads_ms) <= 50.0,
            "raw_overheads_ms": [round(v, 4) for v in overheads_ms],
        }
        return result
    finally:
        wm.shutdown_all()


def main() -> int:
    report = run_benchmark(100)
    if len(sys.argv) > 1:
        out_path = Path(sys.argv[1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k: v for k, v in report.items() if k != "raw_overheads_ms"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
