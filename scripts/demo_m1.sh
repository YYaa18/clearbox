#!/usr/bin/env bash
# Reproducible M1 core flow demo script (for recording 3-5 min walkthrough video)
set -euo pipefail

echo "=== 1. Validate F01 Agent IR ==="
uv run --no-sync clearbox validate fixtures/f01/agent.clearbox.yaml

echo "=== 2. Check isolated native Worker PID & venv (ARCH-5) ==="
uv run --no-sync clearbox worker info

echo "=== 3. Reset clean demo DB and run F01 A1, A2, B1 (replay, 0 outbound) ==="
rm -f .clearbox/demo-m1.sqlite
uv run --no-sync clearbox run fixtures/f01/agent.clearbox.yaml \
  --input "我叫小明。" --recording fixtures/f01/recording.json --branch A --session A \
  --db .clearbox/demo-m1.sqlite
uv run --no-sync clearbox run fixtures/f01/agent.clearbox.yaml \
  --input "我叫什么？" --recording fixtures/f01/recording.json --branch A --session A \
  --db .clearbox/demo-m1.sqlite
uv run --no-sync clearbox run fixtures/f01/agent.clearbox.yaml \
  --input "我叫什么？" --recording fixtures/f01/recording.json --branch B --session B \
  --db .clearbox/demo-m1.sqlite

echo "=== 4. Verify native plugin 5 contracts inside isolated venv (ARCH-2) ==="
uv run --no-sync clearbox plugin test

echo "=== 5. Verify standalone Python export in clean venv (M1-10) ==="
uv run --no-sync python scripts/verify_m1_export.py

echo "=== 6. Run NFR-05 Worker IPC benchmark ==="
uv run --no-sync python scripts/bench_worker_ipc.py
