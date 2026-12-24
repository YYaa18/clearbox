"""SQLite-backed session state store and trace store with optimistic locking & atomic commits."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from clearbox_canonical_types import redact_value


class CommitCancelledError(RuntimeError):
    """Raised when cancellation arrives before or while waiting for the commit write lock."""


class CommitTimedOutError(TimeoutError):
    """Raised when the run deadline expires before or while waiting for the commit write lock."""


class SessionVersionConflictError(RuntimeError):
    """Raised when committing a run whose expected session version no longer matches."""

    def __init__(self, session_id: str, expected_version: int, actual_version: int) -> None:
        self.session_id = session_id
        self.expected_version = expected_version
        self.actual_version = actual_version
        super().__init__(
            f"Session version conflict for {session_id!r}: "
            f"expected version {expected_version}, actual version {actual_version}."
        )


@dataclass(frozen=True)
class SessionSnapshot:
    project_id: str
    session_id: str
    version: int
    data: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "session_id": self.session_id,
            "version": self.version,
            "data": dict(self.data),
        }


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def _pending_spool_filename(run_id: str) -> str:
    """Return a collision-free, path-safe spool filename for one run_id."""
    if _SAFE_RUN_ID_RE.fullmatch(run_id) and not run_id.startswith("h-"):
        return f"{run_id}.json"
    digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()
    return f"h-{digest}.json"


class LocalDatabase:
    """Single SQLite database holding sessions, runs, and traces for local-first MVP."""

    def __init__(self, db_path: Path | str, *, secret_literals: tuple[str, ...] = ()) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._secret_literals = secret_literals
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._pending_dir: Path | None = (
            Path(f"{self.db_path}.pending-finals") if self.db_path != ":memory:" else None
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._init_schema()
        self.flush_pending_finals()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    project_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 0,
                    state_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, session_id)
                );

                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    plan_hash TEXT NOT NULL,
                    model_mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    initial_session_version INTEGER NOT NULL,
                    initial_state_json TEXT NOT NULL DEFAULT '{}',
                    final_session_version INTEGER,
                    attempt INTEGER NOT NULL DEFAULT 1,
                    retry_of_run_id TEXT,
                    inputs_json TEXT NOT NULL,
                    outputs_json TEXT,
                    error_json TEXT,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    duration_ms REAL
                );

                CREATE TABLE IF NOT EXISTS trace_events (
                    run_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    execution_id TEXT NOT NULL,
                    parent_execution_id TEXT,
                    event_type TEXT NOT NULL,
                    status TEXT,
                    node_id TEXT,
                    timestamp TEXT NOT NULL,
                    duration_ms REAL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, seq)
                );

                CREATE TABLE IF NOT EXISTS agents (
                    agent_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    recording_id TEXT,
                    yaml_text TEXT NOT NULL,
                    ir_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Lightweight migrations for existing DB files created before r2 / M2
            cols = {row["name"] for row in self._conn.execute("PRAGMA table_info(runs)").fetchall()}
            if "initial_state_json" not in cols:
                self._conn.execute(
                    "ALTER TABLE runs ADD COLUMN initial_state_json TEXT NOT NULL DEFAULT '{}'"
                )
            if "ir_snapshot_json" not in cols:
                self._conn.execute("ALTER TABLE runs ADD COLUMN ir_snapshot_json TEXT")
            if "plan_json" not in cols:
                self._conn.execute("ALTER TABLE runs ADD COLUMN plan_json TEXT")
            if "captured_requests_json" not in cols:
                self._conn.execute("ALTER TABLE runs ADD COLUMN captured_requests_json TEXT")
            if "binding_map_json" not in cols:
                self._conn.execute("ALTER TABLE runs ADD COLUMN binding_map_json TEXT")

    def _redact(self, obj: Any) -> Any:
        return redact_value(obj, extra_literals=self._secret_literals)

    # --- Session operations ---

    def _apply_terminal_record(self, rec: dict[str, Any]) -> bool:
        """Apply one terminal record + single run.finished event idempotently.

        Returns True if persisted or already terminal; False if SQLite is still locked.
        """
        run_id = str(rec["run_id"])
        status = str(rec["status"])
        error_json = (
            json.dumps(self._redact(rec["error"]), ensure_ascii=False)
            if rec.get("error") is not None
            else None
        )
        ended_at = str(rec.get("ended_at") or _utc_now_iso())
        duration_ms = max(0.0, float(rec.get("duration_ms", 0.0)))
        fin_event = rec.get("finished_event")

        self._conn.execute("PRAGMA busy_timeout=20")
        try:
            self._conn.execute("BEGIN IMMEDIATE")
            row = self._conn.execute(
                "SELECT status FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is not None and row["status"] in ("queued", "running"):
                self._conn.execute(
                    """
                    UPDATE runs
                    SET status = ?, error_json = ?, ended_at = ?, duration_ms = ?
                    WHERE run_id = ? AND status IN ('queued', 'running')
                    """,
                    (status, error_json, ended_at, duration_ms, run_id),
                )
            if isinstance(fin_event, dict):
                already = self._conn.execute(
                    "SELECT 1 FROM trace_events WHERE run_id = ? AND event_type = 'run.finished' LIMIT 1",
                    (run_id,),
                ).fetchone()
                if already is None:
                    max_seq_row = self._conn.execute(
                        "SELECT COALESCE(MAX(seq), 0) AS m FROM trace_events WHERE run_id = ?",
                        (run_id,),
                    ).fetchone()
                    next_seq = int(max_seq_row["m"]) + 1 if max_seq_row is not None else 1
                    safe_payload = self._redact(fin_event.get("payload") or {})
                    self._conn.execute(
                        """
                        INSERT INTO trace_events (
                            run_id, seq, execution_id, parent_execution_id, event_type,
                            status, node_id, timestamp, duration_ms, payload_json
                        ) VALUES (?, ?, ?, ?, 'run.finished', ?, ?, ?, ?, ?)
                        """,
                        (
                            run_id,
                            next_seq,
                            str(fin_event["execution_id"]),
                            fin_event.get("parent_execution_id"),
                            status,
                            fin_event.get("node_id"),
                            str(fin_event.get("timestamp") or ended_at),
                            duration_ms,
                            json.dumps(safe_payload, ensure_ascii=False),
                        ),
                    )
            self._conn.execute("COMMIT")
            return True
        except sqlite3.OperationalError as exc:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                return False
            raise
        except Exception:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise
        finally:
            self._conn.execute("PRAGMA busy_timeout=5000")

    def _spool_pending_final(self, rec: dict[str, Any]) -> None:
        """Atomically persist one immutable per-run spool file (multi-connection & multi-process safe)."""
        if self._pending_dir is None:
            return
        safe_rec = self._redact(rec)
        payload = json.dumps(safe_rec, ensure_ascii=False)
        target = self._pending_dir / _pending_spool_filename(str(rec["run_id"]))
        for attempt in range(2):
            self._pending_dir.mkdir(parents=True, exist_ok=True)
            tmp_path = (
                self._pending_dir
                / f".{target.name}.tmp-{os.getpid()}-{threading.get_ident()}-{uuid.uuid4().hex}"
            )
            try:
                with tmp_path.open("w", encoding="utf-8") as fh:
                    fh.write(payload)
                    fh.flush()
                    os.fsync(fh.fileno())
            except FileNotFoundError:
                tmp_path.unlink(missing_ok=True)
                if attempt == 0:
                    continue
                raise
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
            try:
                # Atomically publish without replacing an earlier terminal record for the same run.
                os.link(tmp_path, target)
            except FileExistsError:
                pass
            except OSError as exc:
                if exc.errno in (errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.EXDEV):
                    if not target.exists():
                        os.replace(tmp_path, target)
                else:
                    raise
            finally:
                tmp_path.unlink(missing_ok=True)
            if hasattr(os, "O_RDONLY"):
                with contextlib.suppress(OSError):
                    dir_fd = os.open(str(self._pending_dir), os.O_RDONLY)
                    try:
                        os.fsync(dir_fd)
                    finally:
                        os.close(dir_fd)
            return

    def flush_pending_finals(self) -> int:
        """Idempotently replay per-run deferred terminal records once SQLite write lock clears.

        Each run owns its own immutable file under ``<db>.pending-finals/``, so concurrent
        readers/flushers can never overwrite or unlink another run's pending final.
        """
        if self._pending_dir is None or not self._pending_dir.exists():
            return 0
        with self._lock:
            if not self._pending_dir.exists():
                return 0
            try:
                entries = sorted(self._pending_dir.glob("*.json"))
            except FileNotFoundError:
                return 0
            flushed = 0
            for entry in entries:
                try:
                    raw = entry.read_text(encoding="utf-8")
                except FileNotFoundError:
                    # Another connection or process already applied and removed this file.
                    continue
                rec = json.loads(raw)
                if self._apply_terminal_record(rec):
                    entry.unlink(missing_ok=True)
                    flushed += 1
                else:
                    # Write lock is still held; leave all pending files intact and return promptly.
                    break
            return flushed

    def finish_run_with_event(
        self,
        *,
        run_id: str,
        status: str,
        error: dict[str, Any] | None,
        duration_ms: float,
        finished_event: dict[str, Any],
        ended_at: str | None = None,
    ) -> bool:
        """Atomically persist non-success terminal status + single run.finished event.

        If the DB write lock is still held, spools to sidecar JSONL for idempotent recovery
        instead of blocking for busy_timeout or raising OperationalError.
        """
        rec = {
            "run_id": run_id,
            "status": status,
            "error": self._redact(error) if error is not None else None,
            "duration_ms": max(0.0, float(duration_ms)),
            "ended_at": ended_at or _utc_now_iso(),
            "finished_event": finished_event,
        }
        with self._lock:
            persisted = self._apply_terminal_record(rec)
            if not persisted:
                self._spool_pending_final(rec)
            return persisted

    def get_session(
        self,
        project_id: str,
        session_id: str,
        initial_defaults: dict[str, Any] | None = None,
    ) -> SessionSnapshot:
        self.flush_pending_finals()
        with self._lock:
            row = self._conn.execute(
                "SELECT version, state_json FROM sessions WHERE project_id = ? AND session_id = ?",
                (project_id, session_id),
            ).fetchone()
            if row is None:
                return SessionSnapshot(
                    project_id=project_id,
                    session_id=session_id,
                    version=0,
                    data=json.loads(json.dumps(initial_defaults or {})),
                )
            data = json.loads(row["state_json"])
            return SessionSnapshot(
                project_id=project_id,
                session_id=session_id,
                version=int(row["version"]),
                data=data,
            )

    def delete_session(self, project_id: str, session_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM sessions WHERE project_id = ? AND session_id = ?",
                (project_id, session_id),
            )

    def create_run(
        self,
        *,
        run_id: str,
        project_id: str,
        session_id: str,
        plan_hash: str,
        model_mode: str,
        initial_session_version: int,
        inputs: dict[str, Any],
        initial_state: dict[str, Any] | None = None,
        attempt: int = 1,
        retry_of_run_id: str | None = None,
        started_at: str | None = None,
        ir_snapshot: dict[str, Any] | None = None,
        plan_snapshot: dict[str, Any] | None = None,
        binding_map: dict[str, Any] | None = None,
    ) -> None:
        safe_inputs = self._redact(inputs)
        safe_init_state = self._redact(initial_state or {})
        safe_ir = (
            json.dumps(self._redact(ir_snapshot), ensure_ascii=False)
            if ir_snapshot is not None
            else None
        )
        safe_plan = (
            json.dumps(self._redact(plan_snapshot), ensure_ascii=False)
            if plan_snapshot is not None
            else None
        )
        safe_bindings = (
            json.dumps(self._redact(binding_map), ensure_ascii=False)
            if binding_map is not None
            else None
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO runs (
                    run_id, project_id, session_id, plan_hash, model_mode, status,
                    initial_session_version, initial_state_json, attempt, retry_of_run_id,
                    inputs_json, started_at, ir_snapshot_json, plan_json, binding_map_json
                ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    project_id,
                    session_id,
                    plan_hash,
                    model_mode,
                    initial_session_version,
                    json.dumps(safe_init_state, ensure_ascii=False),
                    attempt,
                    retry_of_run_id,
                    json.dumps(safe_inputs, ensure_ascii=False),
                    started_at or _utc_now_iso(),
                    safe_ir,
                    safe_plan,
                    safe_bindings,
                ),
            )

    def save_run_captured_requests(
        self, run_id: str, captured_requests: list[dict[str, Any]]
    ) -> None:
        """Persist sanitized captured model requests for immutable historical inspection (M2-10)."""
        safe_json = json.dumps(self._redact(captured_requests), ensure_ascii=False)
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout=20")
            try:
                self._conn.execute(
                    "UPDATE runs SET captured_requests_json = ? WHERE run_id = ?",
                    (safe_json, run_id),
                )
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                    raise
            finally:
                self._conn.execute("PRAGMA busy_timeout=5000")

    def mark_run_running(self, run_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE runs SET status = 'running' WHERE run_id = ? AND status = 'queued'",
                (run_id,),
            )

    def finish_run_without_commit(
        self,
        *,
        run_id: str,
        status: str,
        error: dict[str, Any] | None = None,
        duration_ms: float = 0.0,
        ended_at: str | None = None,
    ) -> None:
        safe_error = self._redact(error) if error is not None else None
        with self._lock:
            self._conn.execute(
                """
                UPDATE runs
                SET status = ?, error_json = ?, ended_at = ?, duration_ms = ?
                WHERE run_id = ? AND status IN ('queued', 'running')
                """,
                (
                    status,
                    json.dumps(safe_error, ensure_ascii=False) if safe_error is not None else None,
                    ended_at or _utc_now_iso(),
                    max(0.0, float(duration_ms)),
                    run_id,
                ),
            )

    def atomic_commit_run(
        self,
        *,
        run_id: str,
        project_id: str,
        session_id: str,
        expected_version: int,
        new_state: dict[str, Any],
        outputs: dict[str, Any],
        start_ms: float | None = None,
        now_ms_fn: Callable[[], float] | None = None,
        deadline_ms: float | None = None,
        cancel_event: threading.Event | None = None,
        duration_ms: float = 0.0,
        ended_at: str | None = None,
    ) -> int:
        """Atomically commit session state (optimistic version check) + succeeded run status.

        Bounded write-lock wait: respects ``deadline_ms`` and ``cancel_event`` both during
        SQLite ``BEGIN IMMEDIATE`` retries and immediately after acquiring the write lock.
        """
        safe_state = self._redact(new_state)
        safe_outputs = self._redact(outputs)
        state_json = json.dumps(safe_state, ensure_ascii=False)
        outputs_json = json.dumps(safe_outputs, ensure_ascii=False)

        clock_fn = now_ms_fn if now_ms_fn is not None else (lambda: time.monotonic() * 1000.0)

        def _check_commit_guards() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise CommitCancelledError("Run cancelled while waiting to commit session state.")
            if deadline_ms is not None and clock_fn() >= deadline_ms:
                raise CommitTimedOutError(
                    "Run exceeded timeout_ms while waiting for SQLite commit lock."
                )

        with self._lock:
            # Use short busy_timeout so our loop stays responsive to cancel/deadline.
            self._conn.execute("PRAGMA busy_timeout=10")
            try:
                while True:
                    _check_commit_guards()
                    try:
                        self._conn.execute("BEGIN IMMEDIATE")
                        break
                    except sqlite3.OperationalError as exc:
                        if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                            raise
                        _check_commit_guards()
                        sleep_s = 0.005
                        if deadline_ms is not None:
                            rem_s = (deadline_ms - clock_fn()) / 1000.0
                            if rem_s <= 0:
                                raise CommitTimedOutError(
                                    "Run exceeded timeout_ms while waiting for SQLite commit lock."
                                ) from exc
                            sleep_s = min(sleep_s, rem_s)
                        time.sleep(sleep_s)

                # Re-verify cancel & deadline AFTER acquiring the SQLite write lock!
                _check_commit_guards()

                row = self._conn.execute(
                    "SELECT version FROM sessions WHERE project_id = ? AND session_id = ?",
                    (project_id, session_id),
                ).fetchone()
                actual_version = int(row["version"]) if row is not None else 0
                if actual_version != expected_version:
                    self._conn.execute("ROLLBACK")
                    raise SessionVersionConflictError(session_id, expected_version, actual_version)

                next_version = expected_version + 1
                now = ended_at or _utc_now_iso()
                final_dur = (
                    max(0.0, clock_fn() - start_ms)
                    if start_ms is not None
                    else max(0.0, float(duration_ms))
                )
                if row is None:
                    self._conn.execute(
                        """
                        INSERT INTO sessions (project_id, session_id, version, state_json, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (project_id, session_id, next_version, state_json, now),
                    )
                else:
                    cursor = self._conn.execute(
                        """
                        UPDATE sessions
                        SET version = ?, state_json = ?, updated_at = ?
                        WHERE project_id = ? AND session_id = ? AND version = ?
                        """,
                        (next_version, state_json, now, project_id, session_id, expected_version),
                    )
                    if cursor.rowcount != 1:
                        self._conn.execute("ROLLBACK")
                        raise SessionVersionConflictError(
                            session_id, expected_version, actual_version
                        )

                self._conn.execute(
                    """
                    UPDATE runs
                    SET status = 'succeeded', final_session_version = ?,
                        outputs_json = ?, ended_at = ?, duration_ms = ?
                    WHERE run_id = ?
                    """,
                    (next_version, outputs_json, now, final_dur, run_id),
                )
                self._conn.execute("COMMIT")
                return next_version
            except (SessionVersionConflictError, CommitCancelledError, CommitTimedOutError):
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
            except Exception:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
            finally:
                self._conn.execute("PRAGMA busy_timeout=5000")

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        self.flush_pending_finals()
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                return None
            return {
                "run_id": row["run_id"],
                "project_id": row["project_id"],
                "session_id": row["session_id"],
                "plan_hash": row["plan_hash"],
                "model_mode": row["model_mode"],
                "status": row["status"],
                "initial_session_version": row["initial_session_version"],
                "initial_state": json.loads(row["initial_state_json"] or "{}"),
                "final_session_version": row["final_session_version"],
                "attempt": row["attempt"],
                "retry_of_run_id": row["retry_of_run_id"],
                "inputs": json.loads(row["inputs_json"]),
                "outputs": json.loads(row["outputs_json"]) if row["outputs_json"] else None,
                "error": json.loads(row["error_json"]) if row["error_json"] else None,
                "started_at": row["started_at"],
                "ended_at": row["ended_at"],
                "duration_ms": row["duration_ms"],
                "ir_snapshot": (
                    json.loads(row["ir_snapshot_json"]) if row["ir_snapshot_json"] else None
                ),
                "plan_snapshot": json.loads(row["plan_json"]) if row["plan_json"] else None,
                "captured_requests": (
                    json.loads(row["captured_requests_json"])
                    if row["captured_requests_json"]
                    else []
                ),
                "binding_map": (
                    json.loads(row["binding_map_json"]) if row["binding_map_json"] else {}
                ),
            }

    def list_runs(
        self, *, project_id: str = "default", session_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        self.flush_pending_finals()
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    """
                    SELECT run_id, project_id, session_id, plan_hash, model_mode, status,
                           initial_session_version, final_session_version, attempt,
                           inputs_json, outputs_json, error_json, started_at, ended_at, duration_ms
                    FROM runs
                    WHERE project_id = ? AND session_id = ?
                    ORDER BY started_at DESC
                    LIMIT ?
                    """,
                    (project_id, session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT run_id, project_id, session_id, plan_hash, model_mode, status,
                           initial_session_version, final_session_version, attempt,
                           inputs_json, outputs_json, error_json, started_at, ended_at, duration_ms
                    FROM runs
                    WHERE project_id = ?
                    ORDER BY started_at DESC
                    LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
            return [
                {
                    "run_id": r["run_id"],
                    "project_id": r["project_id"],
                    "session_id": r["session_id"],
                    "plan_hash": r["plan_hash"],
                    "model_mode": r["model_mode"],
                    "status": r["status"],
                    "initial_session_version": r["initial_session_version"],
                    "final_session_version": r["final_session_version"],
                    "attempt": r["attempt"],
                    "inputs": json.loads(r["inputs_json"]),
                    "outputs": json.loads(r["outputs_json"]) if r["outputs_json"] else None,
                    "error": json.loads(r["error_json"]) if r["error_json"] else None,
                    "started_at": r["started_at"],
                    "ended_at": r["ended_at"],
                    "duration_ms": r["duration_ms"],
                }
                for r in rows
            ]

    # --- Saved Agent IR operations (M2-05) ---

    def save_agent(
        self,
        *,
        agent_id: str,
        name: str,
        yaml_text: str,
        ir_dict: dict[str, Any],
        recording_id: str | None = None,
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        safe_ir = self._redact(ir_dict)
        ir_json = json.dumps(safe_ir, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO agents (agent_id, name, recording_id, yaml_text, ir_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    name = excluded.name,
                    recording_id = excluded.recording_id,
                    yaml_text = excluded.yaml_text,
                    ir_json = excluded.ir_json,
                    updated_at = excluded.updated_at
                """,
                (agent_id, name, recording_id, yaml_text, ir_json, now),
            )
        return {
            "agent_id": agent_id,
            "name": name,
            "recording_id": recording_id,
            "yaml": yaml_text,
            "ir": safe_ir,
            "updated_at": now,
        }

    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT agent_id, name, recording_id, updated_at FROM agents ORDER BY updated_at DESC"
            ).fetchall()
            return [
                {
                    "agent_id": r["agent_id"],
                    "name": r["name"],
                    "recording_id": r["recording_id"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM agents WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            if row is None:
                return None
            return {
                "agent_id": row["agent_id"],
                "name": row["name"],
                "recording_id": row["recording_id"],
                "yaml": row["yaml_text"],
                "ir": json.loads(row["ir_json"]),
                "updated_at": row["updated_at"],
            }

    def delete_agent(self, agent_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM agents WHERE agent_id = ?", (agent_id,))
            return cur.rowcount > 0

    # --- Trace operations ---

    def append_trace_event(
        self,
        *,
        run_id: str,
        seq: int,
        execution_id: str,
        parent_execution_id: str | None,
        event_type: str,
        payload: dict[str, Any],
        status: str | None = None,
        node_id: str | None = None,
        duration_ms: float | None = None,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        safe_payload = self._redact(payload)
        safe_duration = max(0.0, float(duration_ms)) if duration_ms is not None else None
        ts = timestamp or _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO trace_events (
                    run_id, seq, execution_id, parent_execution_id, event_type,
                    status, node_id, timestamp, duration_ms, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    seq,
                    execution_id,
                    parent_execution_id,
                    event_type,
                    status,
                    node_id,
                    ts,
                    safe_duration,
                    json.dumps(safe_payload, ensure_ascii=False),
                ),
            )
        return {
            "run_id": run_id,
            "seq": seq,
            "execution_id": execution_id,
            "parent_execution_id": parent_execution_id,
            "event_type": event_type,
            "status": status,
            "node_id": node_id,
            "timestamp": ts,
            "duration_ms": safe_duration,
            "payload": safe_payload,
        }

    def get_trace_events(self, run_id: str) -> list[dict[str, Any]]:
        self.flush_pending_finals()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM trace_events WHERE run_id = ? ORDER BY seq ASC",
                (run_id,),
            ).fetchall()
            return [
                {
                    "run_id": r["run_id"],
                    "seq": int(r["seq"]),
                    "execution_id": r["execution_id"],
                    "parent_execution_id": r["parent_execution_id"],
                    "event_type": r["event_type"],
                    "status": r["status"],
                    "node_id": r["node_id"],
                    "timestamp": r["timestamp"],
                    "duration_ms": r["duration_ms"],
                    "payload": json.loads(r["payload_json"]),
                }
                for r in rows
            ]
