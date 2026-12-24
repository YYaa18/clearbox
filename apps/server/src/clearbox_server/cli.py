"""Clearbox CLI entrypoint (M1): validate, run, export, plugin test, worker info, trace show."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.exporter import export_minimal_python
from clearbox_server.gateway import ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import (
    WorkerManager,
    resolve_native_plugin_dir,
    resolve_plugin_python,
)
from clearbox_spec import IRValidationError, load_agent_ir_file


def _emit_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        ir = load_agent_ir_file(Path(args.agent))
        plan = compile_agent_ir(ir)
    except IRValidationError as exc:
        _emit_json(exc.result.to_dict())
        return 1
    _emit_json(
        {
            "valid": True,
            "api_version": ir.api_version,
            "agent_name": ir.metadata.get("name"),
            "plan_hash": plan.plan_hash,
            "execution_order": list(plan.execution_order),
        }
    )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    try:
        ir = load_agent_ir_file(Path(args.agent))
        plan = compile_agent_ir(ir)
    except IRValidationError as exc:
        _emit_json(exc.result.to_dict())
        return 2

    recording = RecordingBook.from_file(Path(args.recording)) if args.recording else None
    gateway = ModelGateway(
        mode=args.mode,
        recording=recording,
        branch=args.branch,
        fault_injection=args.fault,
    )
    db = LocalDatabase(args.db)
    workers = WorkerManager()
    try:
        workers.ensure_started("native")
        engine = OrchestratorEngine(db=db, workers=workers)
        result = engine.run(
            plan=plan,
            inputs={"question": args.input},
            gateway=gateway,
            project_id=args.project,
            session_id=args.session,
            retry_of_run_id=args.retry_of,
        )
        payload = result.to_dict()
        if args.include_trace:
            payload["trace_events"] = result.trace_events
        _emit_json(payload)
        return 0 if result.status == "succeeded" else 1
    finally:
        workers.shutdown_all()
        db.close()


def cmd_export(args: argparse.Namespace) -> int:
    try:
        ir = load_agent_ir_file(Path(args.agent))
        plan = compile_agent_ir(ir)
    except IRValidationError as exc:
        _emit_json(exc.result.to_dict())
        return 2
    out_dir = export_minimal_python(
        plan=plan,
        recording_path=Path(args.recording),
        output_dir=Path(args.out),
    )
    _emit_json({"exported": True, "output_dir": str(out_dir), "plan_hash": plan.plan_hash})
    return 0


def cmd_plugin_test(args: argparse.Namespace) -> int:
    plugin_dir = Path(args.plugin_dir).resolve() if args.plugin_dir else resolve_native_plugin_dir()
    plugin_id = plugin_dir.name
    plugin_py = resolve_plugin_python(plugin_dir, plugin_id)
    runner = (
        "import json, sys; from pathlib import Path; "
        "from clearbox_plugin_sdk import verify_plugin_contracts; "
        "pdir = Path(sys.argv[1]); "
        "samples_path = pdir / 'contract_samples.json'; "
        "samples = json.loads(samples_path.read_text(encoding='utf-8')) if samples_path.exists() else {}; "
        "report = verify_plugin_contracts("
        "pdir, sample_inputs=samples.get('inputs'), sample_configs=samples.get('configs')); "
        "print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2)); "
        "raise SystemExit(0 if report.passed else 1)"
    )
    proc = subprocess.run(
        [str(plugin_py), "-c", runner, str(plugin_dir)],
        capture_output=True,
        text=True,
        cwd=str(plugin_dir),
        check=False,
    )
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)
    return proc.returncode


def cmd_worker_info(_args: argparse.Namespace) -> int:
    workers = WorkerManager()
    try:
        info = workers.ensure_started("native")
        _emit_json(info.to_dict())
        return 0
    finally:
        workers.shutdown_all()


def cmd_up(args: argparse.Namespace) -> int:
    import uvicorn

    from clearbox_server.app import DEFAULT_WEB_DIST, create_app

    host = str(args.host)
    port = int(args.port)
    url = f"http://{host}:{port}/"
    has_ui = (DEFAULT_WEB_DIST / "index.html").exists()
    print(f"Clearbox Studio starting at {url} (db={args.db})", flush=True)
    if not has_ui:
        print(
            "Warning: apps/web/dist/index.html not found. "
            "Run 'pnpm --dir apps/web build' to enable the visual canvas UI.",
            file=sys.stderr,
            flush=True,
        )
    app = create_app(db_path=args.db)
    uvicorn.run(app, host=host, port=port, log_level=args.log_level)
    return 0


def cmd_trace_show(args: argparse.Namespace) -> int:
    db = LocalDatabase(args.db)
    try:
        run = db.get_run(args.run_id)
        if run is None:
            _emit_json({"error": f"Run {args.run_id!r} not found."})
            return 1
        events = db.get_trace_events(args.run_id)
        _emit_json({"run": run, "events": events})
        return 0
    finally:
        db.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clearbox", description="Clearbox Agent lab CLI (M1)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate Agent IR YAML and print plan summary")
    p_val.add_argument("agent", help="Path to Agent IR YAML file")
    p_val.set_defaults(func=cmd_validate)

    p_run = sub.add_parser("run", help="Run an Agent IR in replay mode via isolated Worker")
    p_run.add_argument("agent", help="Path to Agent IR YAML file")
    p_run.add_argument("--input", required=True, help="User question input text")
    p_run.add_argument("--recording", help="Path to recording.json for replay mode")
    p_run.add_argument("--branch", default=None, help="Optional recording branch")
    p_run.add_argument("--mode", default="replay", choices=["replay"])
    p_run.add_argument("--db", default=".clearbox/clearbox.sqlite", help="SQLite DB path")
    p_run.add_argument("--project", default="default")
    p_run.add_argument("--session", default="default")
    p_run.add_argument(
        "--fault", default=None, choices=["gateway_error", "timeout", "invalid_response"]
    )
    p_run.add_argument("--retry-of", default=None)
    p_run.add_argument("--include-trace", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_exp = sub.add_parser(
        "export", help="Export minimal standalone Python project from ExecutionPlan"
    )
    p_exp.add_argument("agent", help="Path to Agent IR YAML file")
    p_exp.add_argument("--recording", required=True, help="Path to recording.json")
    p_exp.add_argument("--out", required=True, help="Output directory")
    p_exp.set_defaults(func=cmd_export)

    p_plugin = sub.add_parser("plugin", help="Plugin utilities")
    plugin_sub = p_plugin.add_subparsers(dest="plugin_cmd", required=True)
    p_ptest = plugin_sub.add_parser("test", help="Run 5-contract checks on a plugin directory")
    p_ptest.add_argument("plugin_dir", nargs="?", default=None)
    p_ptest.set_defaults(func=cmd_plugin_test)

    p_worker = sub.add_parser("worker", help="Isolated Worker utilities")
    worker_sub = p_worker.add_subparsers(dest="worker_cmd", required=True)
    p_winfo = worker_sub.add_parser(
        "info", help="Start native Worker and show PID/venv isolation info"
    )
    p_winfo.set_defaults(func=cmd_worker_info)

    p_up = sub.add_parser("up", help="Start local Clearbox Studio server (127.0.0.1 only)")
    p_up.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_up.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p_up.add_argument("--db", default=".clearbox/clearbox.sqlite", help="SQLite DB path")
    p_up.add_argument("--log-level", default="info")
    p_up.set_defaults(func=cmd_up)

    p_trace = sub.add_parser("trace", help="Trace inspection utilities")
    trace_sub = p_trace.add_subparsers(dest="trace_cmd", required=True)
    p_tshow = trace_sub.add_parser("show", help="Show run record and trace events")
    p_tshow.add_argument("run_id")
    p_tshow.add_argument("--db", default=".clearbox/clearbox.sqlite")
    p_tshow.set_defaults(func=cmd_trace_show)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
