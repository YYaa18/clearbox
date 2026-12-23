#!/usr/bin/env python3
"""NFR-09 dependency vulnerability scan for workspace and isolated plugin environments."""

from __future__ import annotations

import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def audit_python(label: str, python_exe: Path) -> tuple[bool, dict[str, object]]:
    timestamp = datetime.datetime.now(datetime.UTC).isoformat()
    if not python_exe.exists():
        return False, {
            "target": label,
            "error": f"Python not found: {python_exe}",
            "time": timestamp,
        }

    # Export installed packages from target env (works even if pip-audit isn't in isolated plugin venv)
    freeze = subprocess.run(
        ["uv", "pip", "freeze", "--python", str(python_exe)],
        capture_output=True,
        text=True,
        check=False,
    )
    if freeze.returncode != 0:
        return False, {
            "target": label,
            "error": f"uv pip freeze failed: {freeze.stderr.strip()}",
            "time": timestamp,
        }

    # Filter out editable local workspace packages
    reqs = [
        line
        for line in freeze.stdout.splitlines()
        if line.strip() and not line.startswith("-e ") and " @ file://" not in line
    ]
    req_file = ROOT / ".clearbox" / f"audit-{label}.txt"
    req_file.parent.mkdir(parents=True, exist_ok=True)
    req_file.write_text("\n".join(reqs) + "\n", encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            str(req_file),
            "-f",
            "json",
            "--disable-pip",
            "--no-deps",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        report = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        report = {"raw_stdout": proc.stdout.strip(), "raw_stderr": proc.stderr.strip()}

    expected_names = {
        line.split("==", 1)[0].strip().lower().replace("_", "-") for line in reqs if "==" in line
    }
    audited_items = report.get("dependencies", []) if isinstance(report, dict) else []
    audited_names = {
        str(item.get("name", "")).strip().lower().replace("_", "-")
        for item in audited_items
        if isinstance(item, dict)
    }
    missing = sorted(expected_names - audited_names)

    if proc.returncode != 0 or missing:
        return False, {
            "target": label,
            "time": timestamp,
            "exit_code": proc.returncode,
            "packages_expected": len(expected_names),
            "packages_audited": len(audited_names),
            "missing_packages": missing,
            "report": report,
            "stderr": proc.stderr.strip(),
        }
    return True, {
        "target": label,
        "time": timestamp,
        "packages_checked": len(reqs),
        "packages_audited": len(audited_names),
        "missing_packages": [],
        "packages": sorted(reqs),
        "report": report,
    }


def main() -> int:
    targets = [
        ("workspace", ROOT / ".venv" / "bin" / "python"),
        ("plugin-native", ROOT / "plugins" / "native" / ".venv" / "bin" / "python"),
    ]
    all_ok = True
    results = []
    for label, py_exe in targets:
        ok, info = audit_python(label, py_exe)
        results.append(info)
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] dependency audit ({label}): {info.get('packages_checked', 'N/A')} pkgs")
        if not ok:
            all_ok = False
            print(json.dumps(info, ensure_ascii=False, indent=2), file=sys.stderr)

    out_path = ROOT / ".clearbox" / "dep-audit.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
