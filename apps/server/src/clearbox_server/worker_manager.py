"""Isolated Worker subprocess manager speaking JSON-RPC 2.0 over stdio (ARCH-5)."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from clearbox_server.gateway import GatewayError


class WorkerTimeoutError(TimeoutError):
    """Raised when a plugin Worker fails to respond within the remaining timeout."""

    def __init__(self, plugin_id: str, timeout_s: float) -> None:
        self.plugin_id = plugin_id
        self.timeout_s = timeout_s
        super().__init__(
            f"Worker {plugin_id!r} timed out waiting for RPC response after {timeout_s:.3f}s."
        )


class WorkerCrashedError(RuntimeError):
    """Raised when a plugin Worker exits unexpectedly or its stdio pipe closes."""

    def __init__(self, plugin_id: str, returncode: int | None, stderr_tail: str = "") -> None:
        self.plugin_id = plugin_id
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        msg = f"Worker {plugin_id!r} exited unexpectedly (code={returncode})."
        if stderr_tail:
            msg += f" stderr: {stderr_tail[-400:]}"
        super().__init__(msg)


@dataclass(frozen=True)
class WorkerInfo:
    plugin_id: str
    plugin_version: str
    pid: int
    python_executable: str
    sys_prefix: str
    base_prefix: str
    python_version: str
    lock_digest: str | None
    alive: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "plugin_version": self.plugin_version,
            "pid": self.pid,
            "python_executable": self.python_executable,
            "sys_prefix": self.sys_prefix,
            "base_prefix": self.base_prefix,
            "python_version": self.python_version,
            "lock_digest": self.lock_digest,
            "alive": self.alive,
            "server_pid": os.getpid(),
            "server_executable": sys.executable,
            "server_prefix": sys.prefix,
            "pid_isolated": self.pid != os.getpid(),
            "venv_isolated": os.path.realpath(self.sys_prefix) != os.path.realpath(sys.prefix),
        }


def resolve_native_plugin_dir() -> Path:
    """Locate plugins/native relative to repo root or CLEARBOX_NATIVE_PLUGIN_DIR."""
    env_dir = os.environ.get("CLEARBOX_NATIVE_PLUGIN_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    # apps/server/src/clearbox_server/worker_manager.py -> repo root is parents[4]
    repo_root = Path(__file__).resolve().parents[4]
    candidate = repo_root / "plugins" / "native"
    if candidate.exists():
        return candidate
    return Path.cwd() / "plugins" / "native"


def resolve_plugin_python(plugin_dir: Path, plugin_id: str) -> Path:
    """Resolve the isolated virtualenv Python interpreter for a plugin (ARCH-5)."""
    env_var = f"CLEARBOX_{plugin_id.upper()}_PYTHON"
    override = os.environ.get(env_var)
    if override:
        return Path(override)
    venv_py = plugin_dir / ".venv" / "bin" / "python"
    if venv_py.exists():
        return venv_py
    # Windows layout support
    win_py = plugin_dir / ".venv" / "Scripts" / "python.exe"
    if win_py.exists():
        return win_py
    raise FileNotFoundError(
        f"Isolated venv not found for plugin {plugin_id!r} at {venv_py}. "
        f"Run: (cd {plugin_dir} && uv sync) or set {env_var}."
    )


class PluginWorkerProcess:
    """Manages one isolated plugin Worker subprocess over stdio JSON-RPC."""

    def __init__(
        self,
        *,
        plugin_id: str,
        plugin_dir: Path,
        module: str,
        python_exe: Path | None = None,
    ) -> None:
        self.plugin_id = plugin_id
        self.plugin_dir = plugin_dir
        self.module = module
        self.python_exe = python_exe or resolve_plugin_python(plugin_dir, plugin_id)
        self._proc: subprocess.Popen[str] | None = None
        self._handshake: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._next_id = 1
        self._stderr_lines: list[str] = []
        self._stderr_thread: threading.Thread | None = None
        self._stdout_queue: queue.Queue[str | None] = queue.Queue()
        self._stdout_thread: threading.Thread | None = None

    def _drain_stdout(self, proc: subprocess.Popen[str], out_q: queue.Queue[str | None]) -> None:
        if proc.stdout is None:
            out_q.put(None)
            return
        try:
            for line in proc.stdout:
                out_q.put(line)
        finally:
            out_q.put(None)

    def _drain_stderr(self, proc: subprocess.Popen[str]) -> None:
        if proc.stderr is None:
            return
        for line in proc.stderr:
            self._stderr_lines.append(line.rstrip("\n"))
            if len(self._stderr_lines) > 50:
                self._stderr_lines.pop(0)

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> WorkerInfo:
        with self._lock:
            if self.is_alive():
                return self._build_info()
            self._stderr_lines.clear()
            self._stdout_queue = queue.Queue()
            env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
            env["PYTHONUNBUFFERED"] = "1"
            self._proc = subprocess.Popen(
                [str(self.python_exe), "-m", self.module],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                cwd=str(self.plugin_dir),
                env=env,
            )
            self._stderr_thread = threading.Thread(
                target=self._drain_stderr, args=(self._proc,), daemon=True
            )
            self._stderr_thread.start()
            self._stdout_thread = threading.Thread(
                target=self._drain_stdout,
                args=(self._proc, self._stdout_queue),
                daemon=True,
            )
            self._stdout_thread.start()
            self._handshake = self._call_locked("clearbox/handshake", {}, timeout_s=10.0)
            return self._build_info()

    def restart(self) -> WorkerInfo:
        self.stop()
        return self.start()

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            if proc is None:
                return
            if proc.poll() is None:
                try:
                    self._send_locked(
                        {
                            "jsonrpc": "2.0",
                            "id": f"stop-{self._next_id}",
                            "method": "clearbox/shutdown",
                        }
                    )
                    self._next_id += 1
                    proc.wait(timeout=2.0)
                except Exception:
                    proc.kill()
                    proc.wait(timeout=2.0)
            self._proc = None

    def kill(self) -> None:
        """Forcefully kill worker subprocess (used for M1-09 fault injection)."""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.kill()
                self._proc.wait(timeout=2.0)

    def info(self) -> WorkerInfo:
        with self._lock:
            if not self._handshake:
                raise RuntimeError(f"Worker {self.plugin_id!r} has not been started yet.")
            return self._build_info()

    def _build_info(self) -> WorkerInfo:
        return WorkerInfo(
            plugin_id=str(self._handshake.get("plugin_id", self.plugin_id)),
            plugin_version=str(self._handshake.get("plugin_version", "unknown")),
            pid=int(self._handshake["pid"]),
            python_executable=str(self._handshake["python_executable"]),
            sys_prefix=str(self._handshake["sys_prefix"]),
            base_prefix=str(self._handshake["base_prefix"]),
            python_version=str(self._handshake["python_version"]),
            lock_digest=self._handshake.get("lock_digest"),
            alive=self.is_alive(),
        )

    def _send_locked(self, msg: dict[str, Any]) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        try:
            self._proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
        except BrokenPipeError as exc:
            raise WorkerCrashedError(
                self.plugin_id, self._proc.poll(), "\n".join(self._stderr_lines)
            ) from exc

    def _call_locked(
        self,
        method: str,
        params: dict[str, Any],
        *,
        reverse_handler: Callable[[str, dict[str, Any]], Any] | None = None,
        timeout_s: float | None = None,
    ) -> Any:
        if self._proc is None or self._proc.poll() is not None:
            code = self._proc.poll() if self._proc is not None else None
            raise WorkerCrashedError(self.plugin_id, code, "\n".join(self._stderr_lines))
        assert self._proc.stdout is not None

        req_id = self._next_id
        self._next_id += 1
        deadline = (time.monotonic() + timeout_s) if timeout_s is not None else None
        self._send_locked({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})

        while True:
            wait_s: float | None = None
            if deadline is not None:
                wait_s = deadline - time.monotonic()
                if wait_s <= 0:
                    self._proc.kill()
                    self._proc.wait(timeout=1.0)
                    raise WorkerTimeoutError(self.plugin_id, timeout_s or 0.0)
            try:
                raw_line = self._stdout_queue.get(timeout=wait_s)
            except queue.Empty as exc:
                self._proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self._proc.wait(timeout=1.0)
                raise WorkerTimeoutError(self.plugin_id, timeout_s or 0.0) from exc

            if raw_line is None:
                rc = self._proc.poll()
                if rc is None:
                    try:
                        rc = self._proc.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        rc = None
                raise WorkerCrashedError(self.plugin_id, rc, "\n".join(self._stderr_lines))

            msg = json.loads(raw_line)
            # Reverse request from Worker -> Engine (gateway/chat or trace/emit)
            if "method" in msg and "id" in msg:
                rev_id = msg["id"]
                rev_method = str(msg["method"])
                rev_params = dict(msg.get("params") or {})
                try:
                    if reverse_handler is None:
                        raise RuntimeError(f"Reverse method {rev_method!r} not permitted here.")
                    rev_result = reverse_handler(rev_method, rev_params)
                    self._send_locked({"jsonrpc": "2.0", "id": rev_id, "result": rev_result})
                except GatewayError as exc:
                    self._send_locked(
                        {
                            "jsonrpc": "2.0",
                            "id": rev_id,
                            "error": {
                                "code": -32010,
                                "message": str(exc),
                                "data": exc.to_dict(),
                            },
                        }
                    )
                except Exception as exc:
                    self._send_locked(
                        {
                            "jsonrpc": "2.0",
                            "id": rev_id,
                            "error": {
                                "code": -32000,
                                "message": str(exc),
                                "data": {"error_type": type(exc).__name__},
                            },
                        }
                    )
                continue

            if msg.get("id") == req_id:
                if "error" in msg:
                    err = msg["error"]
                    raise RuntimeError(
                        f"Worker RPC {method} failed [{err.get('code')}]: {err.get('message')}"
                    )
                return msg.get("result")

    def noop(self, payload: str, *, timeout_s: float | None = None) -> tuple[str, float, float]:
        """Execute fixed noop echo for NFR-05 benchmark.

        Returns ``(payload, total_ms, worker_duration_ms)``.
        """
        with self._lock:
            t0 = time.perf_counter_ns()
            result = self._call_locked("clearbox/noop", {"payload": payload}, timeout_s=timeout_s)
            total_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
            worker_ms = float(result.get("worker_duration_ms", 0.0))
            return str(result.get("payload", "")), total_ms, worker_ms

    def execute_node(
        self,
        *,
        node_impl: str,
        node_id: str,
        execution_id: str,
        run_id: str,
        attempt: int,
        inputs: dict[str, Any],
        config: dict[str, Any],
        reverse_handler: Callable[[str, dict[str, Any]], Any],
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            return dict(
                self._call_locked(
                    "clearbox/execute",
                    {
                        "node": node_impl,
                        "node_id": node_id,
                        "execution_id": execution_id,
                        "run_id": run_id,
                        "attempt": attempt,
                        "inputs": inputs,
                        "config": config,
                    },
                    reverse_handler=reverse_handler,
                    timeout_s=timeout_s,
                )
            )


class WorkerManager:
    """Registry supervising plugin Workers by plugin id."""

    def __init__(self) -> None:
        self._workers: dict[str, PluginWorkerProcess] = {}

    def register_native(
        self, plugin_dir: Path | None = None, python_exe: Path | None = None
    ) -> PluginWorkerProcess:
        pdir = plugin_dir or resolve_native_plugin_dir()
        worker = PluginWorkerProcess(
            plugin_id="native",
            plugin_dir=pdir,
            module="clearbox_plugin_native.worker",
            python_exe=python_exe,
        )
        self._workers["native"] = worker
        return worker

    def get(self, plugin_id: str) -> PluginWorkerProcess:
        if plugin_id not in self._workers:
            if plugin_id == "native":
                self.register_native()
            else:
                raise KeyError(f"Plugin Worker {plugin_id!r} is not registered.")
        return self._workers[plugin_id]

    def ensure_started(self, plugin_id: str) -> WorkerInfo:
        worker = self.get(plugin_id)
        if not worker.is_alive():
            return worker.start()
        return worker.info()

    def list_workers(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for plugin_id, worker in sorted(self._workers.items()):
            try:
                out.append(worker.info().to_dict())
            except RuntimeError:
                out.append(
                    {
                        "plugin_id": plugin_id,
                        "alive": False,
                        "server_pid": os.getpid(),
                    }
                )
        return out

    def restart(self, plugin_id: str) -> WorkerInfo:
        return self.get(plugin_id).restart()

    def shutdown_all(self) -> None:
        for worker in self._workers.values():
            worker.stop()
