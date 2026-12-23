#!/usr/bin/env python3
"""M1-10 verifier: export F01, run in a clean isolated Python process with ZERO Clearbox imports,
and compare requests, message order, state delta, and final answer against platform run."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from clearbox_canonical_types import diff_canonical_values
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.exporter import export_minimal_python
from clearbox_server.gateway import ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import load_agent_ir_file

ROOT = Path(__file__).resolve().parents[1]
F01_IR = ROOT / "fixtures" / "f01" / "agent.clearbox.yaml"
F01_REC = ROOT / "fixtures" / "f01" / "recording.json"


def verify_export(out_evidence: Path | None = None) -> dict[str, Any]:
    ir = load_agent_ir_file(F01_IR)
    plan = compile_agent_ir(ir)
    recording = RecordingBook.from_file(F01_REC)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        export_dir = tmp_path / "exported_f01"
        export_minimal_python(plan=plan, recording_path=F01_REC, output_dir=export_dir)

        # 1. Run F01 A1, A2 via Clearbox platform engine + isolated native Worker
        db = LocalDatabase(tmp_path / "platform.sqlite")
        workers = WorkerManager()
        platform_turns = []
        try:
            workers.ensure_started("native")
            engine = OrchestratorEngine(db=db, workers=workers)
            for q in ("我叫小明。", "我叫什么？"):
                gw = ModelGateway(mode="replay", recording=recording, branch="A")
                res = engine.run(
                    plan=plan,
                    inputs={"question": q},
                    gateway=gw,
                    session_id="A",
                )
                assert res.status == "succeeded", f"Platform run failed: {res.error}"
                platform_turns.append(
                    {
                        "request": res.captured_requests[0]["request"],
                        "messages_order": [
                            m["role"] for m in res.captured_requests[0]["request"]["messages"]
                        ],
                        "answer": res.outputs["answer"]["content"] if res.outputs else None,
                        "state_delta": res.state_after["data"]["messages"][
                            len(res.state_before["data"].get("messages", [])) :
                        ],
                    }
                )
        finally:
            workers.shutdown_all()
            db.close()

        # 2. Create a truly clean venv (NO Clearbox installed) and run exported main.py
        clean_venv = tmp_path / "clean_venv"
        subprocess.run(["uv", "venv", str(clean_venv)], check=True, capture_output=True)
        clean_python = clean_venv / "bin" / "python"
        if not clean_python.exists():
            clean_python = clean_venv / "Scripts" / "python.exe"

        # Verify clearbox packages are NOT importable in clean_venv
        check_imp = subprocess.run(
            [str(clean_python), "-c", "import clearbox_server"],
            capture_output=True,
            text=True,
            cwd=str(export_dir),
            env={"PATH": "", "HOME": str(tmp_path)},
        )
        assert check_imp.returncode != 0, "Clean venv unexpectedly imported clearbox_server!"

        # Execute exported main.py with cwd=export_dir and scrubbed PYTHONPATH
        run_proc = subprocess.run(
            [
                str(clean_python),
                str(export_dir / "main.py"),
                "--questions",
                "我叫小明。",
                "我叫什么？",
                "--branch",
                "A",
            ],
            capture_output=True,
            text=True,
            cwd=str(export_dir),
            env={"PATH": "", "HOME": str(tmp_path)},
            check=True,
        )
        exported_raw = json.loads(run_proc.stdout)
        exported_turns = [
            {
                "request": turn["requests"][0]["request"],
                "messages_order": [m["role"] for m in turn["requests"][0]["request"]["messages"]],
                "answer": turn["outputs"]["answer"]["content"],
                "state_delta": turn["state_delta"]["messages"],
            }
            for turn in exported_raw
        ]

        diffs = diff_canonical_values(platform_turns, exported_turns)
        report = {
            "fixture": "F01",
            "variant": "M1-10_standalone_export",
            "plan_hash": plan.plan_hash,
            "clean_venv_has_clearbox": False,
            "equal": len(diffs) == 0,
            "differences": diffs,
            "platform_turns": platform_turns,
            "exported_turns": exported_turns,
        }
        if out_evidence is not None:
            out_evidence.parent.mkdir(parents=True, exist_ok=True)
            out_evidence.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return report


def main() -> int:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    report = verify_export(out_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
