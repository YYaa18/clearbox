"""JSON-RPC 2.0 over stdio Worker runtime with reverse calls to the model gateway."""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TextIO

from clearbox_plugin_sdk.decorator import NodeContext, NodeDefinition
from clearbox_plugin_sdk.manifest import PluginManifest, import_symbol, load_plugin_manifest


class WorkerRuntime:
    """Runs inside an isolated plugin subprocess and speaks JSON-RPC 2.0 over stdio."""

    def __init__(
        self,
        plugin_dir: Path,
        *,
        in_stream: TextIO | None = None,
        out_stream: TextIO | None = None,
    ) -> None:
        self.plugin_dir = plugin_dir
        self.manifest: PluginManifest = load_plugin_manifest(plugin_dir, validate_contracts=True)
        self._in = in_stream if in_stream is not None else sys.stdin
        self._out = out_stream if out_stream is not None else sys.stdout
        self._next_reverse_id = 1
        self._executors: dict[str, Callable[..., Any]] = {}
        self._trace_mappers: dict[str, Callable[..., Any]] = {}
        self._converters: dict[str, dict[str, Any]] = {}
        for entry in self.manifest.provides:
            self._executors[entry.node] = import_symbol(entry.executor_ref)
            self._trace_mappers[entry.node] = import_symbol(entry.trace_mapping_ref)
            self._converters[entry.node] = import_symbol(entry.converters_ref)

    def _send(self, message: dict[str, Any]) -> None:
        line = json.dumps(message, ensure_ascii=False)
        self._out.write(line + "\n")
        self._out.flush()

    def _reverse_call(self, method: str, params: dict[str, Any]) -> Any:
        req_id = f"rev-{self._next_reverse_id}"
        self._next_reverse_id += 1
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        while True:
            raw_line = self._in.readline()
            if not raw_line:
                raise RuntimeError("Parent closed stdio stream during reverse RPC.")
            resp = json.loads(raw_line)
            if resp.get("id") == req_id:
                if "error" in resp:
                    err = resp["error"]
                    raise RuntimeError(
                        f"Reverse RPC {method} failed [{err.get('code')}]: {err.get('message')}"
                    )
                return resp.get("result")
            # Ignore unexpected interleaved notifications cleanly.

    def _handle_handshake(self) -> dict[str, Any]:
        nodes_info = []
        for entry in self.manifest.provides:
            nodes_info.append(
                {
                    "node": entry.node,
                    "capability": entry.capability,
                    "display": entry.display,
                    "inputs": entry.inputs,
                    "outputs": entry.outputs,
                    "config_schema": entry.config_schema,
                }
            )
        return {
            "plugin_id": self.manifest.id,
            "plugin_version": self.manifest.version,
            "lock_digest": self.manifest.lock_digest,
            "pid": os.getpid(),
            "python_executable": sys.executable,
            "sys_prefix": sys.prefix,
            "base_prefix": sys.base_prefix,
            "python_version": sys.version.split()[0],
            "nodes": nodes_info,
        }

    def _handle_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter_ns()
        node_impl = params["node"]
        if node_impl not in self._executors:
            raise KeyError(
                f"Unknown node implementation {node_impl!r} in plugin {self.manifest.id!r}"
            )

        inputs: dict[str, Any] = dict(params.get("inputs") or {})
        config: dict[str, Any] = dict(params.get("config") or {})
        node_id: str = params.get("node_id", node_impl)
        execution_id: str = params.get("execution_id", "exec-unknown")
        run_id: str = params.get("run_id", "run-unknown")
        attempt: int = int(params.get("attempt", 1))

        # Apply canonical -> native conversion at Worker boundary
        conv_map = self._converters[node_impl]
        entry = next(e for e in self.manifest.provides if e.node == node_impl)
        native_inputs: dict[str, Any] = {}
        for port_name, port_val in inputs.items():
            ctype = entry.inputs.get(port_name, {}).get("type")
            if ctype and ctype in conv_map:
                native_inputs[port_name] = conv_map[ctype].to_native(port_val)
            else:
                native_inputs[port_name] = port_val

        ctx = NodeContext(
            node_id=node_id,
            execution_id=execution_id,
            run_id=run_id,
            attempt=attempt,
            gateway_chat=lambda payload: self._reverse_call("gateway/chat", payload),
            emit_trace=lambda event: self._reverse_call("trace/emit", event),
        )

        fn = self._executors[node_impl]
        defn: NodeDefinition | None = getattr(fn, "__clearbox_node__", None)
        call_kwargs: dict[str, Any] = dict(native_inputs)
        call_kwargs.update(config)
        if defn is not None:
            import inspect

            sig = inspect.signature(fn)
            if "ctx" in sig.parameters:
                call_kwargs["ctx"] = ctx
        else:
            call_kwargs["ctx"] = ctx

        raw_outputs = fn(**call_kwargs)
        if not isinstance(raw_outputs, dict):
            raise TypeError(
                f"Node {node_impl!r} executor must return a dict, got {type(raw_outputs).__name__}"
            )

        # Apply native -> canonical conversion at Worker boundary
        canonical_outputs: dict[str, Any] = {}
        for port_name, port_val in raw_outputs.items():
            ctype = entry.outputs.get(port_name, {}).get("type")
            if ctype and ctype in conv_map:
                canonical_outputs[port_name] = conv_map[ctype].from_native(port_val)
            else:
                canonical_outputs[port_name] = port_val

        trace_attrs = self._trace_mappers[node_impl](
            node_id=node_id,
            execution_id=execution_id,
            inputs=inputs,
            config=config,
            outputs=canonical_outputs,
        )
        duration_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        return {
            "outputs": canonical_outputs,
            "trace_attributes": trace_attrs,
            "worker_duration_ms": duration_ms,
        }

    def serve_forever(self) -> None:
        """Main JSON-RPC stdio event loop."""
        for raw_line in self._in:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                self._send(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": f"Parse error: {exc}"},
                    }
                )
                continue

            req_id = req.get("id")
            method = req.get("method")
            params = req.get("params") or {}

            try:
                if method == "clearbox/handshake":
                    result: Any = self._handle_handshake()
                elif method == "clearbox/noop":
                    t0 = time.perf_counter_ns()
                    payload = params.get("payload", "")
                    duration_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
                    result = {"payload": payload, "worker_duration_ms": duration_ms}
                elif method == "clearbox/execute":
                    result = self._handle_execute(params)
                elif method == "clearbox/convert":
                    node_impl = params["node"]
                    ctype = params["canonical_type"]
                    conv = self._converters[node_impl][ctype]
                    native = conv.to_native(params["value"])
                    result = {"value": conv.from_native(native)}
                elif method == "clearbox/shutdown":
                    self._send({"jsonrpc": "2.0", "id": req_id, "result": {"ok": True}})
                    return
                else:
                    self._send(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "error": {"code": -32601, "message": f"Method not found: {method!r}"},
                        }
                    )
                    continue
                self._send({"jsonrpc": "2.0", "id": req_id, "result": result})
            except Exception as exc:
                self._send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {
                            "code": -32000,
                            "message": str(exc),
                            "data": {"error_type": type(exc).__name__},
                        },
                    }
                )


def serve_plugin(plugin_dir: Path) -> None:
    """Entrypoint helper invoked by a plugin's ``python -m <pkg>.worker``."""
    runtime = WorkerRuntime(plugin_dir)
    runtime.serve_forever()
