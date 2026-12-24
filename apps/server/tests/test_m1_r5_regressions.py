"""Regression tests for M1 r5 blockers: concurrent pending-final recovery & multi-process safety."""

from __future__ import annotations

import contextlib
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.gateway import ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import load_agent_ir_file

ROOT = Path(__file__).resolve().parents[3]
F01_IR = ROOT / "fixtures" / "f01" / "agent.clearbox.yaml"
F01_REC = ROOT / "fixtures" / "f01" / "recording.json"


@pytest.mark.parametrize("unlock_before_c_finishes", [False, True])
def test_r5_deterministic_concurrent_spool_and_flush_preserves_both_finals(
    tmp_path: Path, unlock_before_c_finishes: bool
) -> None:
    """Reproduce r4 lost-update race deterministically via sync events (M1-05, M1-06, NFR-10).

    Interleaving:
      1. SQLite write lock is held by an external connection.
      2. Client A spools deferred terminal record for run 'a'.
      3. Client C enters flush_pending_finals(), reads [a], and pauses inside _apply_terminal_record.
      4. Client B spools deferred terminal record for run 'b' while C holds the stale snapshot.
      5. Optionally release SQLite lock so C's apply of 'a' returns True (unlink path in r4);
         otherwise keep lock held so C's apply of 'a' returns False (overwrite path in r4).
      6. Let C complete flush_pending_finals().
      7. Release lock, close all clients, reopen twice: both 'a' and 'b' MUST be 'cancelled'
         with exactly 1 run.finished event and untouched session version 0.
    """
    db_path = tmp_path / f"race_{int(unlock_before_c_finishes)}.sqlite"
    c_read_a = threading.Event()
    b_spooled = threading.Event()
    paused_once = threading.Event()

    class PausedReaderDB(LocalDatabase):
        def _apply_terminal_record(self, rec: dict[str, Any]) -> bool:
            if rec.get("run_id") == "a" and not paused_once.is_set():
                paused_once.set()
                c_read_a.set()
                assert b_spooled.wait(timeout=3.0), "Timed out waiting for client B to spool 'b'"
            return super()._apply_terminal_record(rec)

    db_a = LocalDatabase(db_path)
    db_b = LocalDatabase(db_path)
    db_c = PausedReaderDB(db_path)
    lock_conn = sqlite3.connect(str(db_path), isolation_level=None)
    lock_released = False

    def _release_lock() -> None:
        nonlocal lock_released
        if not lock_released:
            lock_released = True
            lock_conn.execute("ROLLBACK")

    try:
        for run_id, client in (("a", db_a), ("b", db_b)):
            client.create_run(
                run_id=run_id,
                project_id="test",
                session_id=run_id,
                plan_hash="fixture",
                model_mode="replay",
                initial_session_version=0,
                inputs={},
            )
            client.mark_run_running(run_id)

        lock_conn.execute("BEGIN IMMEDIATE")
        persisted_a = db_a.finish_run_with_event(
            run_id="a",
            status="cancelled",
            error={"error_type": "cancelled"},
            duration_ms=11.0,
            finished_event={"execution_id": "exec-a", "payload": {"error.type": "cancelled"}},
        )
        assert not persisted_a

        with ThreadPoolExecutor(max_workers=1) as pool:
            flush_future = pool.submit(db_c.get_session, "test", "a")
            assert c_read_a.wait(timeout=3.0), "Client C did not enter _apply_terminal_record('a')"

            persisted_b = db_b.finish_run_with_event(
                run_id="b",
                status="cancelled",
                error={"error_type": "cancelled"},
                duration_ms=12.0,
                finished_event={"execution_id": "exec-b", "payload": {"error.type": "cancelled"}},
            )
            assert not persisted_b

            if unlock_before_c_finishes:
                _release_lock()
            b_spooled.set()
            flush_future.result(timeout=5.0)
    finally:
        _release_lock()
        lock_conn.close()
        db_a.close()
        db_b.close()
        db_c.close()

    for reopen_idx in (1, 2):
        fresh = LocalDatabase(db_path)
        try:
            for run_id in ("a", "b"):
                stored = fresh.get_run(run_id)
                assert stored is not None, f"reopen {reopen_idx}: run {run_id} missing"
                assert stored["status"] == "cancelled", (
                    f"reopen {reopen_idx}: run {run_id} lost terminal status: {stored['status']}"
                )
                events = fresh.get_trace_events(run_id)
                fin_events = [e for e in events if e["event_type"] == "run.finished"]
                assert len(fin_events) == 1, (
                    f"reopen {reopen_idx}: run {run_id} expected 1 run.finished, got {len(fin_events)}"
                )
                assert fin_events[0]["status"] == "cancelled"
                snap = fresh.get_session("test", run_id)
                assert snap.version == 0
                assert snap.data == {}
        finally:
            fresh.close()


@pytest.mark.worker
def test_r5_dual_engine_concurrent_cancel_with_interleaved_reader(tmp_path: Path) -> None:
    """Two real OrchestratorEngine runs + two isolated Workers + third reader during spool."""
    db_path = tmp_path / "dual_engine.sqlite"
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    lock_conn = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None)
    both_at_commit = threading.Barrier(
        2, action=lambda: lock_conn.execute("BEGIN IMMEDIATE"), timeout=10.0
    )
    a_done = threading.Event()
    c_read_a = threading.Event()
    b_spooled = threading.Event()
    reader_done = threading.Event()
    paused_once = threading.Event()
    run_id_a_holder: list[str] = []

    class PausedReaderDB(LocalDatabase):
        def _apply_terminal_record(self, rec: dict[str, Any]) -> bool:
            if (
                run_id_a_holder
                and rec.get("run_id") == run_id_a_holder[0]
                and not paused_once.is_set()
            ):
                paused_once.set()
                c_read_a.set()
                assert b_spooled.wait(timeout=5.0)
            return super()._apply_terminal_record(rec)

    class SignallingWriterDB(LocalDatabase):
        def finish_run_with_event(self, **kwargs: Any) -> bool:
            ok = super().finish_run_with_event(**kwargs)
            b_spooled.set()
            assert reader_done.wait(timeout=5.0)
            return ok

    clients = [LocalDatabase(db_path), SignallingWriterDB(db_path), PausedReaderDB(db_path)]
    workers = [WorkerManager(), WorkerManager()]
    lock_released = False
    try:
        for wm in workers:
            wm.ensure_started("native")

        def _exec_run(idx: int) -> dict[str, Any]:
            cancel_ev = threading.Event()

            def _before_commit() -> None:
                both_at_commit.wait()
                if idx == 1:
                    assert a_done.wait(timeout=5.0)
                    assert c_read_a.wait(timeout=5.0)
                cancel_ev.set()

            eng = OrchestratorEngine(db=clients[idx], workers=workers[idx])
            res = eng.run(
                plan=plan,
                session_id=f"s{idx}",
                inputs={"question": "我叫小明。"},
                gateway=ModelGateway(
                    mode="replay",
                    recording=RecordingBook.from_file(F01_REC),
                    branch="A",
                ),
                cancel_event=cancel_ev,
                before_commit_hook=_before_commit,
            )
            if idx == 0:
                run_id_a_holder.append(res.run_id)
                a_done.set()
            return {
                "run_id": res.run_id,
                "status": res.status,
                "ends": sum(e["event_type"] == "run.finished" for e in res.trace_events),
                "session_id": f"s{idx}",
            }

        with ThreadPoolExecutor(max_workers=3) as pool:
            f0 = pool.submit(_exec_run, 0)
            f1 = pool.submit(_exec_run, 1)
            assert a_done.wait(timeout=10.0)
            f_reader = pool.submit(clients[2].get_session, "default", "s0")
            assert c_read_a.wait(timeout=5.0)
            f_reader.result(timeout=10.0)
            reader_done.set()
            rows = [f0.result(timeout=10.0), f1.result(timeout=10.0)]
    finally:
        reader_done.set()
        if not lock_released:
            lock_released = True
            with contextlib.suppress(sqlite3.OperationalError):
                lock_conn.execute("ROLLBACK")
        lock_conn.close()
        for client in clients:
            client.close()
        for wm in workers:
            wm.shutdown_all()

    for row in rows:
        assert row["status"] == "cancelled"
        assert row["ends"] == 1

    for reopen_idx in (1, 2):
        fresh = LocalDatabase(db_path)
        try:
            for row in rows:
                stored = fresh.get_run(row["run_id"])
                assert stored is not None, f"reopen {reopen_idx}: missing {row['run_id']}"
                assert stored["status"] == "cancelled", (
                    f"reopen {reopen_idx}: {row['run_id']} stuck as {stored['status']}"
                )
                fin = [
                    e
                    for e in fresh.get_trace_events(row["run_id"])
                    if e["event_type"] == "run.finished"
                ]
                assert len(fin) == 1 and fin[0]["status"] == "cancelled"
                snap = fresh.get_session("default", row["session_id"])
                assert snap.version == 0
                assert snap.data == {}
        finally:
            fresh.close()


def test_r5_multiprocess_concurrent_pending_finals_and_recovery(tmp_path: Path) -> None:
    """Four child processes spool pending finals concurrently while a fifth flushes."""
    db_path = tmp_path / "mp.sqlite"
    bootstrap = LocalDatabase(db_path)
    run_specs = [
        ("mp-0", "cancelled"),
        ("mp-1", "timed_out"),
        ("mp-2", "cancelled"),
        ("mp-3", "failed"),
    ]
    for run_id, _ in run_specs:
        bootstrap.create_run(
            run_id=run_id,
            project_id="mp",
            session_id=run_id,
            plan_hash="fixture",
            model_mode="replay",
            initial_session_version=0,
            inputs={},
        )
        bootstrap.mark_run_running(run_id)
    bootstrap.close()

    writer_code = (
        "import sys; from clearbox_server.state import LocalDatabase; "
        "db = LocalDatabase(sys.argv[1]); "
        "ok = db.finish_run_with_event("
        "run_id=sys.argv[2], status=sys.argv[3], "
        "error={'error_type': sys.argv[3]}, duration_ms=10.0, "
        "finished_event={'execution_id': 'exec-' + sys.argv[2], 'payload': {'error.type': sys.argv[3]}}); "
        "db.close(); "
        "assert not ok, f'expected deferred spool for {sys.argv[2]}'"
    )
    reader_code = (
        "import sys, time; from clearbox_server.state import LocalDatabase; "
        "db = LocalDatabase(sys.argv[1]); "
        "[db.flush_pending_finals() or time.sleep(0.005) for _ in range(40)]; "
        "db.close()"
    )

    lock_conn = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        lock_conn.execute("BEGIN IMMEDIATE")
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", writer_code, str(db_path), run_id, status],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for run_id, status in run_specs
        ]
        reader = subprocess.Popen(
            [sys.executable, "-c", reader_code, str(db_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for proc in [*procs, reader]:
            _, stderr = proc.communicate(timeout=15.0)
            assert proc.returncode == 0, f"subprocess failed: {stderr}"
    finally:
        lock_conn.execute("ROLLBACK")
        lock_conn.close()

    for reopen_idx in (1, 2):
        fresh = LocalDatabase(db_path)
        try:
            for run_id, expected_status in run_specs:
                stored = fresh.get_run(run_id)
                assert stored is not None and stored["status"] == expected_status, (
                    f"reopen {reopen_idx}: {run_id} expected {expected_status}, got {stored}"
                )
                fin = [
                    e for e in fresh.get_trace_events(run_id) if e["event_type"] == "run.finished"
                ]
                assert len(fin) == 1 and fin[0]["status"] == expected_status
                assert fresh.get_session("mp", run_id).version == 0
        finally:
            fresh.close()


def test_r5_repeated_flush_idempotency_and_special_run_id(tmp_path: Path) -> None:
    """Repeated flushes never duplicate run.finished or overwrite terminal/succeeded runs."""
    db_path = tmp_path / "idem.sqlite"
    db = LocalDatabase(db_path)
    lock_conn = sqlite3.connect(str(db_path), isolation_level=None)
    special_id = "run:weird/id"
    try:
        for run_id in ("ok-run", "to-run", special_id):
            db.create_run(
                run_id=run_id,
                project_id="idem",
                session_id=run_id,
                plan_hash="fixture",
                model_mode="replay",
                initial_session_version=0,
                inputs={},
            )
            db.mark_run_running(run_id)

        db.atomic_commit_run(
            run_id="ok-run",
            project_id="idem",
            session_id="ok-run",
            expected_version=0,
            new_state={"messages": []},
            outputs={"answer": {"role": "assistant", "content": "done"}},
        )
        db.append_trace_event(
            run_id="ok-run",
            seq=1,
            execution_id="exec-ok",
            parent_execution_id=None,
            event_type="run.finished",
            status="succeeded",
            payload={},
        )

        lock_conn.execute("BEGIN IMMEDIATE")
        assert not db.finish_run_with_event(
            run_id="to-run",
            status="timed_out",
            error={"error_type": "timed_out"},
            duration_ms=100.0,
            finished_event={"execution_id": "exec-to", "payload": {"error.type": "timed_out"}},
        )
        # Attempt conflicting status on already-succeeded run and special run ID
        assert not db.finish_run_with_event(
            run_id="ok-run",
            status="cancelled",
            error={"error_type": "cancelled"},
            duration_ms=1.0,
            finished_event={"execution_id": "exec-ok-dup", "payload": {"error.type": "cancelled"}},
        )
        assert not db.finish_run_with_event(
            run_id=special_id,
            status="cancelled",
            error={"error_type": "cancelled"},
            duration_ms=5.0,
            finished_event={"execution_id": "exec-sp", "payload": {"error.type": "cancelled"}},
        )
        lock_conn.execute("ROLLBACK")

        assert db.flush_pending_finals() >= 1
        assert db.flush_pending_finals() == 0

        # Conflicting late call after unlock must NOT overwrite 'timed_out' or add another event
        assert db.finish_run_with_event(
            run_id="to-run",
            status="failed",
            error={"error_type": "failed"},
            duration_ms=200.0,
            finished_event={"execution_id": "exec-to-2", "payload": {"error.type": "failed"}},
        )
        assert db.flush_pending_finals() == 0

        ok_run = db.get_run("ok-run")
        assert ok_run is not None and ok_run["status"] == "succeeded"
        assert sum(e["event_type"] == "run.finished" for e in db.get_trace_events("ok-run")) == 1

        to_run = db.get_run("to-run")
        assert to_run is not None and to_run["status"] == "timed_out"
        assert sum(e["event_type"] == "run.finished" for e in db.get_trace_events("to-run")) == 1

        sp_run = db.get_run(special_id)
        assert sp_run is not None and sp_run["status"] == "cancelled"
        assert sum(e["event_type"] == "run.finished" for e in db.get_trace_events(special_id)) == 1
        assert db.get_session("idem", special_id).version == 0
    finally:
        if lock_conn.in_transaction:
            lock_conn.execute("ROLLBACK")
        lock_conn.close()
        db.close()


@pytest.mark.parametrize("gap_ms", [5, 10, 15, 80])
def test_r5_staggered_gap_concurrent_spool_control(tmp_path: Path, gap_ms: int) -> None:
    """Staggered multi-connection spool + reader control (5/10/15/80 ms gaps)."""
    db_path = tmp_path / f"gap_{gap_ms}.sqlite"
    db_a = LocalDatabase(db_path)
    db_b = LocalDatabase(db_path)
    lock_conn = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        for run_id, client in (("a", db_a), ("b", db_b)):
            client.create_run(
                run_id=run_id,
                project_id="gap",
                session_id=run_id,
                plan_hash="fixture",
                model_mode="replay",
                initial_session_version=0,
                inputs={},
            )
            client.mark_run_running(run_id)

        lock_conn.execute("BEGIN IMMEDIATE")
        assert not db_a.finish_run_with_event(
            run_id="a",
            status="cancelled",
            error={"error_type": "cancelled"},
            duration_ms=10.0,
            finished_event={"execution_id": "exec-a", "payload": {"error.type": "cancelled"}},
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(
                db_b.finish_run_with_event,
                run_id="b",
                status="cancelled",
                error={"error_type": "cancelled"},
                duration_ms=10.0,
                finished_event={"execution_id": "exec-b", "payload": {"error.type": "cancelled"}},
            )
            time.sleep(gap_ms / 1000.0)
            db_a.get_session("gap", "a")
            assert not fut.result(timeout=5.0)
    finally:
        lock_conn.execute("ROLLBACK")
        lock_conn.close()
        db_a.close()
        db_b.close()

    for reopen_idx in (1, 2):
        fresh = LocalDatabase(db_path)
        try:
            for run_id in ("a", "b"):
                stored = fresh.get_run(run_id)
                assert stored is not None and stored["status"] == "cancelled", (
                    f"gap={gap_ms}ms reopen {reopen_idx}: {run_id}={stored}"
                )
                fin = [
                    e for e in fresh.get_trace_events(run_id) if e["event_type"] == "run.finished"
                ]
                assert len(fin) == 1 and fin[0]["status"] == "cancelled"
                assert fresh.get_session("gap", run_id).version == 0
        finally:
            fresh.close()
