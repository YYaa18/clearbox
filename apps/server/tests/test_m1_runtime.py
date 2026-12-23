"""End-to-end M1 acceptance tests covering M1-01, M1-05~M1-10, ARCH-1/3/5, NFR-08/10."""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from clearbox_canonical_types import (
    CLEARBOX_OUTBOUND_CALLED,
    GEN_AI_OPERATION_NAME,
    GEN_AI_REQUEST_MODEL,
    validate_gen_ai_event,
)
from clearbox_server.app import create_app
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import FakeClock, OrchestratorEngine
from clearbox_server.exporter import export_minimal_python
from clearbox_server.gateway import ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import dump_agent_ir, load_agent_ir, load_agent_ir_file

ROOT = Path(__file__).resolve().parents[3]
F01_IR = ROOT / "fixtures" / "f01" / "agent.clearbox.yaml"
F01_REC = ROOT / "fixtures" / "f01" / "recording.json"
F01_EXP = ROOT / "fixtures" / "f01" / "expected.json"
F02_DIR = ROOT / "fixtures" / "f02"


@pytest.fixture
def isolated_workers() -> WorkerManager:
    wm = WorkerManager()
    wm.ensure_started("native")
    try:
        yield wm
    finally:
        wm.shutdown_all()


def _compact_msgs(msgs: list[dict[str, object]]) -> list[dict[str, object]]:
    return [{"role": m["role"], "content": m["content"]} for m in msgs]


@pytest.mark.e2e
@pytest.mark.worker
def test_m1_01_cli_f01_a1_a2_b1(tmp_path: Path) -> None:
    expected = json.loads(F01_EXP.read_text(encoding="utf-8"))["cases"]
    db_path = tmp_path / "m1_01.sqlite"

    # A1
    p_a1 = subprocess.run(
        [
            sys.executable,
            "-m",
            "clearbox_server.cli",
            "run",
            str(F01_IR),
            "--input",
            expected["A1"]["question"],
            "--recording",
            str(F01_REC),
            "--branch",
            "A",
            "--session",
            "A",
            "--db",
            str(db_path),
            "--include-trace",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    a1 = json.loads(p_a1.stdout)
    assert a1["status"] == "succeeded"
    assert a1["model_mode"] == "replay"
    assert a1["outbound_attempts"] == 0
    assert a1["outputs"]["answer"]["content"] == expected["A1"]["expected_answer"]
    assert (
        a1["captured_requests"][0]["request"]["messages"]
        == expected["A1"]["expected_request_messages"]
    )
    assert a1["final_session_version"] == 1
    assert (
        _compact_msgs(a1["state_after"]["data"]["messages"])
        == expected["A1"]["expected_final_messages"]
    )

    # A2
    p_a2 = subprocess.run(
        [
            sys.executable,
            "-m",
            "clearbox_server.cli",
            "run",
            str(F01_IR),
            "--input",
            expected["A2"]["question"],
            "--recording",
            str(F01_REC),
            "--branch",
            "A",
            "--session",
            "A",
            "--db",
            str(db_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    a2 = json.loads(p_a2.stdout)
    assert a2["status"] == "succeeded"
    assert a2["outputs"]["answer"]["content"] == expected["A2"]["expected_answer"]
    assert (
        a2["captured_requests"][0]["request"]["messages"]
        == expected["A2"]["expected_request_messages"]
    )
    assert a2["final_session_version"] == 2
    assert (
        _compact_msgs(a2["state_after"]["data"]["messages"])
        == expected["A2"]["expected_final_messages"]
    )

    # B1 (new isolated session)
    p_b1 = subprocess.run(
        [
            sys.executable,
            "-m",
            "clearbox_server.cli",
            "run",
            str(F01_IR),
            "--input",
            expected["B1"]["question"],
            "--recording",
            str(F01_REC),
            "--branch",
            "B",
            "--session",
            "B",
            "--db",
            str(db_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    b1 = json.loads(p_b1.stdout)
    assert b1["status"] == "succeeded"
    assert b1["outputs"]["answer"]["content"] == expected["B1"]["expected_answer"]
    assert (
        b1["captured_requests"][0]["request"]["messages"]
        == expected["B1"]["expected_request_messages"]
    )
    assert b1["final_session_version"] == 1

    # Verify trace show & validate subcommands
    p_trace = subprocess.run(
        [
            sys.executable,
            "-m",
            "clearbox_server.cli",
            "trace",
            "show",
            a1["run_id"],
            "--db",
            str(db_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(p_trace.stdout)["run"]["status"] == "succeeded"
    p_val = subprocess.run(
        [sys.executable, "-m", "clearbox_server.cli", "validate", str(F01_IR)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(p_val.stdout)["valid"] is True


@pytest.mark.worker
def test_m1_05_and_arch3_trace_events_and_otel_fields(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    ir = load_agent_ir_file(F01_IR)
    plan = compile_agent_ir(ir)
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "trace.sqlite")
    engine = OrchestratorEngine(db=db, workers=isolated_workers)

    try:
        # Success trace
        res = engine.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="T1",
        )
        assert res.status == "succeeded"
        events = res.trace_events
        seqs = [e["seq"] for e in events]
        assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))

        # Every started event has exactly one matching finished event with non-negative duration
        starts = {e["execution_id"]: e for e in events if e["event_type"].endswith(".started")}
        finishes = [e for e in events if e["event_type"].endswith(".finished")]
        assert len(starts) == len(finishes)
        finish_ids = {e["execution_id"] for e in finishes}
        assert set(starts.keys()) == finish_ids
        for fin in finishes:
            assert fin["duration_ms"] >= 0.0

        # OTel GenAI chat finished event validates strictly under ARCH-3
        llm_fin = [e for e in events if e["event_type"] == "gen_ai.chat.finished"]
        assert len(llm_fin) == 1
        assert llm_fin[0]["payload"][GEN_AI_OPERATION_NAME] == "chat"
        assert llm_fin[0]["payload"][GEN_AI_REQUEST_MODEL] == "lesson-chat-v1"
        assert llm_fin[0]["payload"][CLEARBOX_OUTBOUND_CALLED] is False
        assert validate_gen_ai_event(llm_fin[0]["payload"]) == []

        # Error trace (NFR-10: gateway_error, timeout, invalid_response)
        for fault in ("gateway_error", "timeout", "invalid_response"):
            bad = engine.run(
                plan=plan,
                inputs={"question": "我叫小明。"},
                gateway=ModelGateway(
                    mode="replay", recording=rec, branch="A", fault_injection=fault
                ),
                session_id="T_err",
            )
            assert bad.status == "failed"
            assert bad.error is not None
            assert bad.error["node_id"] == "brain"
            assert bad.final_session_version is None
            assert bad.state_after["version"] == 0
    finally:
        db.close()


@pytest.mark.worker
def test_m1_06_step_limit_fake_clock_timeout_and_cancel(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "limits.sqlite")

    try:
        # 1. Step limit = 2 (memory, prompt run; brain NEVER starts)
        step_ir = load_agent_ir_file(F02_DIR / "step_limit_2.clearbox.yaml")
        step_plan = compile_agent_ir(step_ir)
        engine = OrchestratorEngine(db=db, workers=isolated_workers)
        res_limit = engine.run(
            plan=step_plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="L1",
        )
        assert res_limit.status == "limit_exceeded"
        assert res_limit.dispatched_nodes == ["memory", "prompt"]
        assert "brain" not in res_limit.dispatched_nodes
        assert res_limit.state_after["version"] == 0

        # 2. Fake clock timeout exactly at 100 ms
        ir_dict = dump_agent_ir(load_agent_ir_file(F01_IR))
        ir_dict["spec"]["limits"]["timeout_ms"] = 100
        to_plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(ir_dict, allow_unicode=True)))
        clock = FakeClock(0.0)
        engine_clock = OrchestratorEngine(db=db, workers=isolated_workers, clock=clock)
        res_to = engine_clock.run(
            plan=to_plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="L2",
            after_node_hook=lambda nid: clock.advance(100.0) if nid == "memory" else None,
        )
        assert res_to.status == "timed_out"
        assert res_to.dispatched_nodes == ["memory"]
        assert res_to.state_after["version"] == 0

        # 3. Manual cancellation before commit discards late result
        cancel_ev = threading.Event()
        res_cancel = engine.run(
            plan=compile_agent_ir(load_agent_ir_file(F01_IR)),
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="L3",
            before_commit_hook=cancel_ev.set,
            cancel_event=cancel_ev,
        )
        assert res_cancel.status == "cancelled"
        assert res_cancel.state_after["version"] == 0
    finally:
        db.close()


@pytest.mark.worker
def test_m1_07_failure_isolation_conflict_and_retry(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    ir = load_agent_ir_file(F01_IR)
    plan = compile_agent_ir(ir)
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "state.sqlite")
    engine = OrchestratorEngine(db=db, workers=isolated_workers)

    try:
        # Prepare A1 (version 1, 2 messages)
        a1 = engine.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="A",
        )
        assert a1.status == "succeeded"
        assert a1.final_session_version == 1

        # Failure run leaves session intact
        fail_run = engine.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(
                mode="replay", recording=rec, branch="A", fault_injection="gateway_error"
            ),
            session_id="A",
        )
        assert fail_run.status == "failed"
        snap_after_fail = db.get_session("default", "A")
        assert snap_after_fail.version == 1
        assert len(snap_after_fail.data["messages"]) == 2

        # Manual retry succeeds, links retry_of_run_id, increments attempt, no duplicate append
        retry_run = engine.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="A",
            retry_of_run_id=fail_run.run_id,
        )
        assert retry_run.status == "succeeded"
        assert retry_run.attempt == 2
        assert retry_run.retry_of_run_id == fail_run.run_id
        assert retry_run.final_session_version == 2
        assert len(retry_run.state_after["data"]["messages"]) == 4

        # Concurrent conflict test on fresh session C (version 1 -> two concurrent C2 runs)
        c1 = engine.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="C",
        )
        assert c1.final_session_version == 1
        base_snapshot = db.get_session("default", "C")
        barrier = threading.Barrier(2)

        def _worker_call() -> dict[str, object]:
            wm = WorkerManager()
            wm.ensure_started("native")
            eng = OrchestratorEngine(db=db, workers=wm)
            try:
                res = eng.run(
                    plan=plan,
                    inputs={"question": "我叫什么？"},
                    gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
                    session_id="C",
                    override_initial_snapshot=base_snapshot,
                    before_commit_hook=lambda: barrier.wait(timeout=5),
                )
                return res.to_dict()
            finally:
                wm.shutdown_all()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker_call)
            f2 = pool.submit(_worker_call)
            r1, r2 = f1.result(), f2.result()

        statuses = sorted([r1["status"], r2["status"]])
        assert statuses == ["failed", "succeeded"]
        failed_one = r1 if r1["status"] == "failed" else r2
        assert failed_one["error"]["error_type"] == "session_version_conflict"  # type: ignore[index]
        final_c = db.get_session("default", "C")
        assert final_c.version == 2
        assert len(final_c.data["messages"]) == 4
    finally:
        db.close()


@pytest.mark.worker
def test_m1_08_replay_match_and_miss_rules(tmp_path: Path, isolated_workers: WorkerManager) -> None:
    base_dict = dump_agent_ir(load_agent_ir_file(F01_IR))
    base_plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "replay.sqlite")
    engine = OrchestratorEngine(db=db, workers=isolated_workers)

    try:
        # 1. Only layout changed -> SAME plan hash & hits recording
        moved = json.loads(json.dumps(base_dict))
        moved["layout"]["nodes"]["brain"] = {"x": 800, "y": 400}
        moved_plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(moved, allow_unicode=True)))
        assert moved_plan.plan_hash == base_plan.plan_hash
        ok_res = engine.run(
            plan=moved_plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="R1",
        )
        assert ok_res.status == "succeeded"
        assert ok_res.outbound_attempts == 0

        # 2. temperature changed 0 -> 0.5 -> MISS naming $.temperature
        temp_mod = json.loads(json.dumps(base_dict))
        temp_mod["spec"]["nodes"][2]["config"]["temperature"] = 0.5
        temp_plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(temp_mod, allow_unicode=True)))
        temp_res = engine.run(
            plan=temp_plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="R2",
        )
        assert temp_res.status == "failed"
        assert temp_res.error["error_type"] == "replay_miss"  # type: ignore[index]
        assert "temperature" in temp_res.error["first_diff"]["path"]  # type: ignore[index]
        assert temp_res.outbound_attempts == 0

        # 3. Model version changed -> MISS naming $.model
        model_mod = json.loads(json.dumps(base_dict))
        model_mod["spec"]["resources"]["models/lesson-chat"]["profile"] = "lesson-chat-v2"
        model_plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(model_mod, allow_unicode=True)))
        model_res = engine.run(
            plan=model_plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="R3",
        )
        assert model_res.status == "failed"
        assert model_res.error["error_type"] == "replay_miss"  # type: ignore[index]
        assert "model" in model_res.error["first_diff"]["path"]  # type: ignore[index]

        # 4. Message order changed -> MISS directly via gateway
        gw = ModelGateway(mode="replay", recording=rec, branch="A")
        with pytest.raises(Exception, match="messages"):
            gw.chat(
                {
                    "logical_node": "brain",
                    "request": {
                        "model": "lesson-chat-v1",
                        "temperature": 0,
                        "messages": [
                            {"role": "user", "content": "我叫小明。"},
                            {"role": "system", "content": "只根据对话回答。"},
                        ],
                        "tools": [],
                    },
                }
            )
        assert gw.outbound_attempts == 0
    finally:
        db.close()


@pytest.mark.worker
def test_m1_09_worker_isolation_crash_and_restart() -> None:
    app = create_app(db_path=":memory:")
    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["status"] == "ok"
        w_before = health["workers"][0]
        assert w_before["alive"] is True
        assert w_before["pid_isolated"] is True
        assert w_before["venv_isolated"] is True
        assert w_before["pid"] != os.getpid()
        old_pid = w_before["pid"]

        # Kill native Worker process mid-lifecycle
        app.state.workers.get("native").kill()

        # Run fails honestly with worker_crashed — wait: engine auto-starts if dead,
        # so simulate crash DURING execution using after_node_hook!
        rec = RecordingBook.from_file(F01_REC)
        plan = compile_agent_ir(load_agent_ir_file(F01_IR))
        # Ensure fresh PID before crash injection
        app.state.workers.restart("native")
        crash_res = app.state.engine.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="W1",
            after_node_hook=lambda nid: (
                app.state.workers.get("native").kill() if nid == "prompt" else None
            ),
        )
        assert crash_res.status == "failed"
        assert crash_res.error is not None
        assert crash_res.error["error_type"] == "worker_crashed"

        # Service remains alive and responsive!
        h2 = client.get("/health").json()
        assert h2["status"] == "ok"

        # Restart worker -> gets new PID and succeeds on new run!
        restarted = client.post("/workers/native/restart").json()["worker"]
        assert restarted["alive"] is True
        assert restarted["pid"] != old_pid
        run_ok = client.post(
            "/runs",
            json={
                "agent_path": str(F01_IR),
                "recording_path": str(F01_REC),
                "question": "我叫小明。",
                "session_id": "W2",
                "branch": "A",
            },
        ).json()
        assert run_ok["status"] == "succeeded"
        assert run_ok["outputs"]["answer"]["content"] == "记住了。"


@pytest.mark.worker
def test_nfr_08_synthetic_secret_never_leaks_in_db_or_trace(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    secret = "cb_test_" + "secret_" + "Z9x8C7v6B5n4"
    db_path = tmp_path / "sec.sqlite"
    db = LocalDatabase(db_path, secret_literals=(secret,))
    engine = OrchestratorEngine(db=db, workers=isolated_workers, secret_literals=(secret,))
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    rec = RecordingBook.from_file(F01_REC)

    try:
        res_ok = engine.run(
            plan=plan,
            inputs={"question": f"泄露测试 {secret}"},
            gateway=ModelGateway(
                mode="replay", recording=rec, branch="A", secret_literals=(secret,)
            ),
            session_id="S1",
        )
        # Replay miss happens because question differs — still must redact!
        assert res_ok.status == "failed"
        assert secret not in json.dumps(res_ok.to_dict(), ensure_ascii=False)
        assert secret not in json.dumps(res_ok.trace_events, ensure_ascii=False)
    finally:
        db.close()

    raw_bytes = db_path.read_bytes()
    assert secret.encode("utf-8") not in raw_bytes


@pytest.mark.e2e
def test_m1_10_export_minimal_python_smoke(tmp_path: Path) -> None:
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    out_dir = export_minimal_python(
        plan=plan,
        recording_path=F01_REC,
        output_dir=tmp_path / "export_out",
    )
    assert (out_dir / "main.py").exists()
    assert (out_dir / "plan.json").exists()
    assert (out_dir / "recording.json").exists()
    assert (out_dir / "requirements.txt").exists()
    main_src = (out_dir / "main.py").read_text(encoding="utf-8")
    assert "import clearbox" not in main_src
    assert "from clearbox" not in main_src
    proc = subprocess.run(
        [
            sys.executable,
            str(out_dir / "main.py"),
            "--questions",
            "我叫小明。",
            "我叫什么？",
            "--branch",
            "A",
        ],
        capture_output=True,
        text=True,
        cwd=str(out_dir),
        check=True,
    )
    turns = json.loads(proc.stdout)
    assert turns[0]["outputs"]["answer"]["content"] == "记住了。"
    assert turns[1]["outputs"]["answer"]["content"] == "小明。"
    assert turns[0]["outbound_attempts"] == 0


@pytest.mark.e2e
@pytest.mark.worker
def test_cli_in_process_subcommands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from clearbox_server.cli import main as cli_main

    # validate valid & invalid
    assert cli_main(["validate", str(F01_IR)]) == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True
    assert cli_main(["validate", str(F02_DIR / "missing_version.clearbox.yaml")]) == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False

    # worker info
    assert cli_main(["worker", "info"]) == 0
    winfo = json.loads(capsys.readouterr().out)
    assert winfo["pid_isolated"] is True
    assert winfo["venv_isolated"] is True

    # plugin test executes inside isolated native plugin venv (ARCH-5)
    assert cli_main(["plugin", "test"]) == 0
    ptest_out = json.loads(capsys.readouterr().out)
    assert ptest_out["passed"] is True
    assert len(ptest_out["nodes"]) == 4

    # run invalid IR exits 2
    assert (
        cli_main(
            [
                "run",
                str(F02_DIR / "missing_version.clearbox.yaml"),
                "--input",
                "hi",
                "--db",
                str(tmp_path / "cli.sqlite"),
            ]
        )
        == 2
    )
    capsys.readouterr()

    # run valid IR + trace show + export
    db_path = tmp_path / "cli.sqlite"
    assert (
        cli_main(
            [
                "run",
                str(F01_IR),
                "--input",
                "我叫小明。",
                "--recording",
                str(F01_REC),
                "--branch",
                "A",
                "--session",
                "CLI1",
                "--db",
                str(db_path),
                "--include-trace",
            ]
        )
        == 0
    )
    run_out = json.loads(capsys.readouterr().out)
    assert run_out["status"] == "succeeded"
    assert cli_main(["trace", "show", run_out["run_id"], "--db", str(db_path)]) == 0
    capsys.readouterr()
    assert cli_main(["trace", "show", "run-missing", "--db", str(db_path)]) == 1
    capsys.readouterr()

    assert (
        cli_main(
            [
                "export",
                str(F01_IR),
                "--recording",
                str(F01_REC),
                "--out",
                str(tmp_path / "cli_export"),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["exported"] is True
    assert (
        cli_main(
            [
                "export",
                str(F02_DIR / "missing_version.clearbox.yaml"),
                "--recording",
                str(F01_REC),
                "--out",
                str(tmp_path / "cli_export_bad"),
            ]
        )
        == 2
    )
    capsys.readouterr()
