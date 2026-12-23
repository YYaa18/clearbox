#!/usr/bin/env python3
"""DOD-02 per-package line coverage gate (never uses repo average)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_GROUPS: dict[str, str] = {
    "packages/spec": "packages/spec/src/clearbox_spec",
    "packages/canonical-types": "packages/canonical-types/src/clearbox_canonical_types",
    "packages/plugin-sdk-py": "packages/plugin-sdk-py/src/clearbox_plugin_sdk",
    "apps/server": "apps/server/src/clearbox_server",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Check per-package line coverage")
    parser.add_argument("coverage_json", type=Path, help="Path to pytest-cov JSON report")
    parser.add_argument("--threshold", type=float, default=80.0)
    args = parser.parse_args()

    data = json.loads(args.coverage_json.read_text(encoding="utf-8"))
    files: dict[str, dict[str, object]] = data.get("files", {})

    failed = False
    for name, prefix in DEFAULT_GROUPS.items():
        covered = 0
        statements = 0
        matched_files = 0
        for file_path, info in files.items():
            normalized = file_path.replace("\\", "/")
            if normalized.startswith(prefix) or f"/{prefix}" in normalized:
                summary = info.get("summary", {})
                if isinstance(summary, dict):
                    covered += int(summary.get("covered_lines", 0))
                    statements += int(summary.get("num_statements", 0))
                    matched_files += 1
        if matched_files == 0 or statements == 0:
            print(f"[FAIL] {name}: no coverage data found under {prefix}", file=sys.stderr)
            failed = True
            continue
        pct = (covered / statements) * 100.0
        status = "PASS" if pct >= args.threshold else "FAIL"
        if status == "FAIL":
            failed = True
        print(
            f"[{status}] {name}: {pct:.2f}% ({covered}/{statements} lines, {matched_files} files)"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
