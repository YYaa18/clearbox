"""Orchestrator engine executing ExecutionPlan with strict state/budget/trace semantics (ADR-0006)."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from clearbox_canonical_types import (
    CLEARBOX_ATTEMPT,
    CLEARBOX_MODEL_MODE,
    CLEARBOX_NODE_ID,
    CLEARBOX_OUTBOUND_CALLED,
    CLEARBOX_SCHEMA_VERSION,
    CLEARBOX_SEMCONV_VERSION,
    ERROR_TYPE,
    GEN_AI_OPERATION_NAME,
    GEN_AI_PROVIDER_NAME,
    GEN_AI_REQUEST_MODEL,
    SEMCONV_VERSION,
    TRACE_SCHEMA_VERSION,
    redact_text,
    redact_value,
    serialize_canonical,
    validate_gen_ai_event,
)
from clearbox_server.compiler import ExecutionPlan, PlannedNode
from clearbox_server.gateway import GatewayError, ModelGateway
from clearbox_server.state import (
    CommitCancelledError,
    CommitTimedOutError,
    LocalDatabase,
    SessionSnapshot,
    SessionVersionConflictError,
)
from clearbox_server.worker_manager import WorkerCrashedError, WorkerManager, WorkerTimeoutError


class Clock(Protocol):
    def now_ms(self) -> float: ...


class MonotonicClock:
    def now_ms(self) -> float:
        return time.monotonic() * 1000.0


class FakeClock:
    """Deterministic clock for testing exact timeout boundaries (F02)."""

    def __init__(self, start_ms: float = 0.0) -> None:
        self._now = float(start_ms)

    def now_ms(self) -> float:
        return self._now

    def advance(self, delta_ms: float) -> None:
        self._now += float(delta_ms)


TERMINAL_STATES = frozenset({"succeeded", "failed", "cancelled", "limit_exceeded", "timed_out"})


@dataclass
class RunResult:
    run_id: str
    status: str
    plan_hash: str
    session_id: str
    initial_session_version: int
    final_session_version: int | None
    attempt: int
    retry_of_run_id: str | None
    model_mode: str
    outbound_attempts: int
    outputs: dict[str, Any] | None
    error: dict[str, Any] | None
    dispatched_nodes: list[str]
    steps_used: int
    duration_ms: float
    captured_requests: list[dict[str, Any]] = field(default_factory=list)
    state_before: dict[str, Any] = field(default_factory=dict)
    state_after: dict[str, Any] = field(default_factory=dict)
    trace_events: list[dict[str, Any]] = field(default_factory=list)
    binding_map: dict[str, dict[str, str]] = field(default_factory=dict)
    ir_snapshot: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "status": self.status,
            "plan_hash": self.plan_hash,
            "session_id": self.session_id,
            "initial_session_version": self.initial_session_version,
            "final_session_version": self.final_session_version,
            "attempt": self.attempt,
            "retry_of_run_id": self.retry_of_run_id,
            "model_mode": self.model_mode,
            "outbound_attempts": self.outbound_attempts,
            "outputs": self.outputs,
            "error": self.error,
            "dispatched_nodes": list(self.dispatched_nodes),
            "steps_used": self.steps_used,
            "duration_ms": self.duration_ms,
            "captured_requests": list(self.captured_requests),
            "state_before": dict(self.state_before),
            "state_after": dict(self.state_after),
        }


class OrchestratorEngine:
    """Executes compiled ExecutionPlans strictly via isolated plugin Workers."""

    def __init__(
        self,
        *,
        db: LocalDatabase,
        workers: WorkerManager,
        clock: Clock | None = None,
        secret_literals: tuple[str, ...] = (),
    ) -> None:
        self.db = db
        self.workers = workers
        self.clock: Clock = clock if clock is not None else MonotonicClock()
        self.secret_literals = secret_literals

    def run(
        self,
        *,
        plan: ExecutionPlan,
        inputs: dict[str, Any],
        gateway: ModelGateway,
        project_id: str = "default",
        session_id: str = "default",
        cancel_event: threading.Event | None = None,
        retry_of_run_id: str | None = None,
        before_commit_hook: Callable[[], None] | None = None,
        after_node_hook: Callable[[str], None] | None = None,
        override_initial_snapshot: SessionSnapshot | None = None,
        node_bindings: dict[str, str] | None = None,
        ir_snapshot: dict[str, Any] | None = None,
    ) -> RunResult:
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        root_exec_id = f"exec-{run_id}-root"
        seq = 0
        steps_used = 0
        max_steps = int(plan.limits.get("max_steps", 32))
        timeout_ms = float(plan.limits.get("timeout_ms", 30000))
        start_ms = self.clock.now_ms()

        attempt = 1
        retry_snapshot: SessionSnapshot | None = None
        effective_inputs = dict(inputs)
        initial_defaults = {
            k: v["initial"] for k, v in plan.state.items() if v.get("scope") == "session"
        }
        if retry_of_run_id:
            prev = self.db.get_run(retry_of_run_id)
            if prev is None:
                raise ValueError(f"retry_of_run_id {retry_of_run_id!r} not found.")
            # S2 (FATAL): Strictly refuse retrying against a different project, session, plan, or inputs!
            mismatch_reasons: list[str] = []
            if str(prev["project_id"]) != project_id:
                mismatch_reasons.append(
                    f"project_id mismatch (original={prev['project_id']!r}, requested={project_id!r})"
                )
            if str(prev["session_id"]) != session_id:
                mismatch_reasons.append(
                    f"session_id mismatch (original={prev['session_id']!r}, requested={session_id!r})"
                )
            if str(prev["plan_hash"]) != plan.plan_hash:
                mismatch_reasons.append(
                    f"plan_hash mismatch (original={prev['plan_hash']!r}, requested={plan.plan_hash!r})"
                )
            if effective_inputs and redact_value(
                effective_inputs, extra_literals=self.secret_literals
            ) != prev.get("inputs"):
                mismatch_reasons.append("inputs mismatch against original run")
            if mismatch_reasons:
                err_payload = redact_value(
                    {
                        "error_type": "retry_target_mismatch",
                        "message": "Refused retry: " + "; ".join(mismatch_reasons),
                        "suggestion": "Retry with the exact original project_id, session_id, plan, and inputs.",
                    },
                    extra_literals=self.secret_literals,
                )
                cur_snap = self.db.get_session(
                    project_id, session_id, initial_defaults=initial_defaults
                )
                return RunResult(
                    run_id=run_id,
                    status="failed",
                    plan_hash=plan.plan_hash,
                    session_id=session_id,
                    initial_session_version=cur_snap.version,
                    final_session_version=None,
                    attempt=int(prev["attempt"]) + 1,
                    retry_of_run_id=retry_of_run_id,
                    model_mode=gateway.mode,
                    outbound_attempts=0,
                    outputs=None,
                    error=err_payload,
                    dispatched_nodes=[],
                    steps_used=0,
                    duration_ms=max(0.0, self.clock.now_ms() - start_ms),
                    captured_requests=[],
                    state_before=redact_value(
                        cur_snap.to_dict(), extra_literals=self.secret_literals
                    ),
                    state_after=redact_value(
                        cur_snap.to_dict(), extra_literals=self.secret_literals
                    ),
                    trace_events=[],
                )
            attempt = int(prev["attempt"]) + 1
            retry_snapshot = SessionSnapshot(
                project_id=str(prev["project_id"]),
                session_id=str(prev["session_id"]),
                version=int(prev["initial_session_version"]),
                data=dict(prev.get("initial_state") or {}),
            )
            if not effective_inputs:
                effective_inputs = dict(prev.get("inputs") or {})

        snapshot = (
            override_initial_snapshot
            or retry_snapshot
            or self.db.get_session(project_id, session_id, initial_defaults=initial_defaults)
        )
        # Derive deterministic logical turn number for replay matching (FIX-02).
        logical_turn = snapshot.version + 1
        # Key provenance by emitting node_id so unconnected sibling nodes never mix (M2-10 prep).
        run_provenance_by_node: dict[str, list[dict[str, Any]]] = {}
        node_exec_ids: dict[str, str] = {}
        run_state: dict[str, Any] = {
            k: v["initial"] for k, v in plan.state.items() if v.get("scope") == "run"
        }
        node_outputs: dict[str, dict[str, Any]] = {}
        dispatched_nodes: list[str] = []
        last_gateway_error: GatewayError | None = None
        effective_node_bindings = dict(node_bindings or gateway.node_bindings)
        resolved_binding_map: dict[str, dict[str, str]] = {}

        # Resolve model.chat nodes to recording logical_node before dispatching (M2-01).
        if gateway.recording is not None:
            used_logical: dict[str, str] = {}
            for pnode in plan.nodes:
                if pnode.capability != "model.chat":
                    continue
                try:
                    logical_name, binding_source = gateway.recording.resolve_logical_node(
                        node_id=pnode.id,
                        capability=pnode.capability,
                        node_role=pnode.role,
                        explicit_bindings=effective_node_bindings,
                    )
                except GatewayError as exc:
                    cur_snap = snapshot
                    return RunResult(
                        run_id=run_id,
                        status="failed",
                        plan_hash=plan.plan_hash,
                        session_id=session_id,
                        initial_session_version=cur_snap.version,
                        final_session_version=None,
                        attempt=attempt,
                        retry_of_run_id=retry_of_run_id,
                        model_mode=gateway.mode,
                        outbound_attempts=0,
                        outputs=None,
                        error=redact_value(
                            {**exc.to_dict(), "node_id": pnode.id},
                            extra_literals=self.secret_literals,
                        ),
                        dispatched_nodes=[],
                        steps_used=0,
                        duration_ms=max(0.0, self.clock.now_ms() - start_ms),
                        captured_requests=[],
                        state_before=redact_value(
                            cur_snap.to_dict(), extra_literals=self.secret_literals
                        ),
                        state_after=redact_value(
                            cur_snap.to_dict(), extra_literals=self.secret_literals
                        ),
                        trace_events=[],
                        binding_map=resolved_binding_map,
                        ir_snapshot=redact_value(ir_snapshot, extra_literals=self.secret_literals)
                        if ir_snapshot is not None
                        else None,
                    )
                if logical_name in used_logical and pnode.id not in effective_node_bindings:
                    cur_snap = snapshot
                    err_payload = {
                        "error_type": "recording_binding_ambiguous",
                        "node_id": pnode.id,
                        "message": (
                            f"Both {used_logical[logical_name]!r} and {pnode.id!r} resolve to "
                            f"logical_node {logical_name!r}. Bind each node explicitly before running."
                        ),
                        "first_diff": {
                            "path": "$.logical_node",
                            "expected": gateway.recording.logical_nodes_by_capability(
                                pnode.capability
                            ),
                            "actual": pnode.id,
                            "reason": "binding_collision",
                        },
                        "suggestion": "Select distinct logical_node bindings for each model node.",
                    }
                    return RunResult(
                        run_id=run_id,
                        status="failed",
                        plan_hash=plan.plan_hash,
                        session_id=session_id,
                        initial_session_version=cur_snap.version,
                        final_session_version=None,
                        attempt=attempt,
                        retry_of_run_id=retry_of_run_id,
                        model_mode=gateway.mode,
                        outbound_attempts=0,
                        outputs=None,
                        error=redact_value(err_payload, extra_literals=self.secret_literals),
                        dispatched_nodes=[],
                        steps_used=0,
                        duration_ms=max(0.0, self.clock.now_ms() - start_ms),
                        captured_requests=[],
                        state_before=redact_value(
                            cur_snap.to_dict(), extra_literals=self.secret_literals
                        ),
                        state_after=redact_value(
                            cur_snap.to_dict(), extra_literals=self.secret_literals
                        ),
                        trace_events=[],
                        binding_map=resolved_binding_map,
                        ir_snapshot=redact_value(ir_snapshot, extra_literals=self.secret_literals)
                        if ir_snapshot is not None
                        else None,
                    )
                used_logical[logical_name] = pnode.id
                resolved_binding_map[pnode.id] = {
                    "logical_node": logical_name,
                    "binding_source": binding_source,
                }

        safe_ir_snapshot = (
            redact_value(ir_snapshot, extra_literals=self.secret_literals)
            if ir_snapshot is not None
            else None
        )
        self.db.create_run(
            run_id=run_id,
            project_id=project_id,
            session_id=session_id,
            plan_hash=plan.plan_hash,
            model_mode=gateway.mode,
            initial_session_version=snapshot.version,
            initial_state=snapshot.data,
            inputs=effective_inputs,
            attempt=attempt,
            retry_of_run_id=retry_of_run_id,
            ir_snapshot=safe_ir_snapshot,
            plan_snapshot=plan.to_dict(),
            binding_map=resolved_binding_map,
        )
        inputs = effective_inputs
        self.db.mark_run_running(run_id)

        def emit(
            *,
            execution_id: str,
            parent_execution_id: str | None,
            event_type: str,
            payload: dict[str, Any],
            status: str | None = None,
            node_id: str | None = None,
            duration_ms: float | None = None,
        ) -> None:
            nonlocal seq
            seq += 1
            self.db.append_trace_event(
                run_id=run_id,
                seq=seq,
                execution_id=execution_id,
                parent_execution_id=parent_execution_id,
                event_type=event_type,
                status=status,
                node_id=node_id,
                duration_ms=duration_ms,
                payload=redact_value(payload, extra_literals=self.secret_literals),
            )

        emit(
            execution_id=root_exec_id,
            parent_execution_id=None,
            event_type="run.started",
            status="running",
            payload={
                CLEARBOX_SCHEMA_VERSION: TRACE_SCHEMA_VERSION,
                CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
                CLEARBOX_ATTEMPT: attempt,
                "plan_hash": plan.plan_hash,
                "model_mode": gateway.mode,
                "session_id": session_id,
                "initial_session_version": snapshot.version,
                "retry_of_run_id": retry_of_run_id,
                "inputs": inputs,
            },
        )

        def finalize_non_success(status: str, error_dict: dict[str, Any]) -> RunResult:
            assert status in TERMINAL_STATES and status != "succeeded"
            safe_err = redact_value(error_dict, extra_literals=self.secret_literals)
            decision_dur = max(0.0, self.clock.now_ms() - start_ms)
            fin_payload = redact_value(
                {
                    CLEARBOX_SCHEMA_VERSION: TRACE_SCHEMA_VERSION,
                    ERROR_TYPE: safe_err.get("error_type", status),
                    "error": safe_err,
                    "steps_used": steps_used,
                    "decision_duration_ms": decision_dur,
                },
                extra_literals=self.secret_literals,
            )
            fin_event = {
                "execution_id": root_exec_id,
                "parent_execution_id": None,
                "node_id": None,
                "payload": fin_payload,
            }
            persisted = self.db.finish_run_with_event(
                run_id=run_id,
                status=status,
                error=safe_err,
                duration_ms=decision_dur,
                finished_event=fin_event,
            )
            if not persisted:
                safe_err = {**safe_err, "terminal_deferred": True}
            try:
                after_snap = self.db.get_session(
                    snapshot.project_id, snapshot.session_id, initial_defaults=initial_defaults
                )
            except Exception:
                after_snap = snapshot
            trace_events = self.db.get_trace_events(run_id)
            if not any(e["event_type"] == "run.finished" for e in trace_events):
                trace_events.append(
                    {
                        "run_id": run_id,
                        "seq": (max((e["seq"] for e in trace_events), default=0) + 1),
                        "execution_id": root_exec_id,
                        "parent_execution_id": None,
                        "event_type": "run.finished",
                        "status": status,
                        "node_id": None,
                        "timestamp": "",
                        "duration_ms": decision_dur,
                        "payload": fin_payload,
                    }
                )
            safe_captured = redact_value(
                list(gateway.captured_requests), extra_literals=self.secret_literals
            )
            self.db.save_run_captured_requests(run_id, safe_captured)
            return RunResult(
                run_id=run_id,
                status=status,
                plan_hash=plan.plan_hash,
                session_id=snapshot.session_id,
                initial_session_version=snapshot.version,
                final_session_version=None,
                attempt=attempt,
                retry_of_run_id=retry_of_run_id,
                model_mode=gateway.mode,
                outbound_attempts=gateway.outbound_attempts,
                outputs=None,
                error=safe_err,
                dispatched_nodes=dispatched_nodes,
                steps_used=steps_used,
                duration_ms=max(decision_dur, self.clock.now_ms() - start_ms),
                captured_requests=safe_captured,
                state_before=redact_value(snapshot.to_dict(), extra_literals=self.secret_literals),
                state_after=redact_value(after_snap.to_dict(), extra_literals=self.secret_literals),
                trace_events=trace_events,
                binding_map=resolved_binding_map,
                ir_snapshot=safe_ir_snapshot,
            )

        def _resolve_ref(ref: str) -> Any:
            owner, port = ref.split(".", 1)
            if owner == "$input":
                if port not in inputs:
                    raise KeyError(f"Input field {port!r} missing for reference {ref!r}.")
                return inputs[port]
            return node_outputs[owner][port]

        def _check_guards() -> tuple[str, dict[str, Any]] | None:
            if cancel_event is not None and cancel_event.is_set():
                return (
                    "cancelled",
                    {
                        "error_type": "cancelled",
                        "message": "Run was cancelled before next dispatch.",
                        "suggestion": "Start a new run or retry when ready.",
                    },
                )
            elapsed = self.clock.now_ms() - start_ms
            if elapsed >= timeout_ms:
                return (
                    "timed_out",
                    {
                        "error_type": "timed_out",
                        "message": f"Run exceeded timeout_ms={timeout_ms} (elapsed={elapsed:.1f}ms).",
                        "suggestion": "Increase spec.limits.timeout_ms or inspect slow nodes.",
                    },
                )
            if steps_used >= max_steps:
                return (
                    "limit_exceeded",
                    {
                        "error_type": "limit_exceeded",
                        "message": f"Run exceeded max_steps={max_steps} before next dispatch.",
                        "suggestion": "Increase spec.limits.max_steps or simplify the graph.",
                    },
                )
            return None

        resolved_models = plan.resolved_model_map()

        for node in plan.nodes:
            guard = _check_guards()
            if guard is not None:
                return finalize_non_success(guard[0], guard[1])

            steps_used += 1
            dispatched_nodes.append(node.id)
            node_exec_id = f"exec-{run_id}-{node.id}-{steps_used}"
            node_exec_ids[node.id] = node_exec_id
            node_start_ms = self.clock.now_ms()

            # Build node inputs strictly from ExecutionPlan bindings
            node_inputs: dict[str, Any] = {}
            for binding in node.input_bindings:
                if binding.source_kind == "input":
                    if binding.source_ref in inputs:
                        node_inputs[binding.port] = inputs[binding.source_ref]
                elif binding.source_kind == "state":
                    if binding.source_ref in snapshot.data:
                        node_inputs[binding.port] = snapshot.data[binding.source_ref]
                    elif binding.source_ref in run_state:
                        node_inputs[binding.port] = run_state[binding.source_ref]
                elif binding.source_kind == "node":
                    node_inputs[binding.port] = _resolve_ref(binding.source_ref)

            # Resolve resource references for model nodes
            effective_config = dict(node.config)
            if node.capability == "model.chat" and isinstance(effective_config.get("model"), str):
                m_ref = effective_config["model"]
                effective_config["model"] = resolved_models.get(m_ref, m_ref)

            plugin_id = node.impl.split("/", 1)[0]
            emit(
                execution_id=node_exec_id,
                parent_execution_id=root_exec_id,
                event_type="node.started",
                status="running",
                node_id=node.id,
                payload={
                    "clearbox.node_id": node.id,
                    "clearbox.capability": node.capability,
                    "clearbox.impl": node.impl,
                    "clearbox.attempt": attempt,
                    "inputs": node_inputs,
                    "config": effective_config,
                },
            )

            def make_reverse_handler(
                current_node: PlannedNode, current_node_exec_id: str
            ) -> Callable[[str, dict[str, Any]], Any]:
                def handle_reverse(method: str, params: dict[str, Any]) -> Any:
                    nonlocal steps_used, last_gateway_error
                    if method == "trace/emit":
                        if params.get("event_type") == "provenance.recorded":
                            enriched: list[dict[str, Any]] = []
                            history_idx = 0
                            hist_binding = next(
                                (b for b in current_node.input_bindings if b.port == "history"),
                                None,
                            )
                            q_binding = next(
                                (b for b in current_node.input_bindings if b.port == "question"),
                                None,
                            )
                            nmap = plan.node_map()
                            for raw_entry in list(params.get("clearbox.source_map") or []):
                                item = dict(raw_entry)
                                sk = item.get("source_kind")
                                if sk == "system_prompt":
                                    item["origin_node_id"] = current_node.id
                                    item["origin_execution_id"] = current_node_exec_id
                                    item["origin_field"] = "config.system"
                                elif sk == "history_message":
                                    if hist_binding is not None:
                                        if hist_binding.source_kind == "node":
                                            up_id = hist_binding.source_ref.split(".", 1)[0]
                                            item["origin_node_id"] = up_id
                                            item["origin_execution_id"] = node_exec_ids.get(up_id)
                                            up_node = nmap.get(up_id)
                                            if up_node is not None and up_node.read_bindings:
                                                st_key = next(
                                                    iter(up_node.read_bindings.values()), None
                                                )
                                                if st_key:
                                                    item["origin_state_key"] = st_key
                                                    st_list = snapshot.data.get(st_key)
                                                    if isinstance(
                                                        st_list, list
                                                    ) and history_idx < len(st_list):
                                                        orig_msg = st_list[history_idx]
                                                        if isinstance(orig_msg, dict):
                                                            item["origin_role"] = orig_msg.get(
                                                                "role"
                                                            )
                                        elif hist_binding.source_kind == "state":
                                            item["origin_node_id"] = "$state"
                                            item["origin_state_key"] = hist_binding.source_ref
                                    item["session_version"] = snapshot.version
                                    item["history_index"] = history_idx
                                    history_idx += 1
                                elif sk == "user_input" and q_binding is not None:
                                    if q_binding.source_kind == "input":
                                        item["origin_node_id"] = "$input"
                                        item["origin_port"] = q_binding.source_ref
                                    elif q_binding.source_kind == "node":
                                        item["origin_node_id"] = q_binding.source_ref.split(".", 1)[
                                            0
                                        ]
                                        item["origin_port"] = q_binding.source_ref.split(".", 1)[1]
                                    item["origin_execution_id"] = current_node_exec_id
                                enriched.append(item)
                            run_provenance_by_node.setdefault(current_node.id, []).extend(enriched)
                            params = {**params, "clearbox.source_map": enriched}
                        emit(
                            execution_id=f"exec-{run_id}-ev-{uuid.uuid4().hex[:6]}",
                            parent_execution_id=current_node_exec_id,
                            event_type=str(params.get("event_type", "worker.event")),
                            node_id=current_node.id,
                            payload=params,
                        )
                        return {"ok": True}
                    if method == "gateway/chat":
                        guard_inner = _check_guards()
                        if guard_inner is not None:
                            last_gateway_error = GatewayError(
                                guard_inner[1]["message"], error_type=guard_inner[0]
                            )
                            raise last_gateway_error
                        steps_used += 1
                        call_exec_id = f"exec-{run_id}-llm-{uuid.uuid4().hex[:8]}"
                        call_start_ms = self.clock.now_ms()
                        chat_params = dict(params)
                        chat_params["turn"] = logical_turn
                        resolved_info = resolved_binding_map.get(current_node.id)
                        if resolved_info is not None:
                            chat_params["logical_node"] = resolved_info["logical_node"]
                            chat_params["binding_source"] = resolved_info["binding_source"]
                        if not chat_params.get("provenance"):
                            upstream = plan.upstream_nodes(current_node.id)
                            linked_prov: list[dict[str, Any]] = []
                            for up_nid in upstream:
                                linked_prov.extend(run_provenance_by_node.get(up_nid, []))
                            if linked_prov:
                                chat_params["provenance"] = linked_prov
                        started_payload: dict[str, Any] = {
                            CLEARBOX_SCHEMA_VERSION: TRACE_SCHEMA_VERSION,
                            CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
                            CLEARBOX_NODE_ID: current_node.id,
                            CLEARBOX_MODEL_MODE: gateway.mode,
                            CLEARBOX_OUTBOUND_CALLED: False,
                            GEN_AI_OPERATION_NAME: "chat",
                            GEN_AI_PROVIDER_NAME: "clearbox.replay",
                            GEN_AI_REQUEST_MODEL: str(
                                (chat_params.get("request") or {}).get("model", "")
                            ),
                        }
                        emit(
                            execution_id=call_exec_id,
                            parent_execution_id=current_node_exec_id,
                            event_type="gen_ai.chat.started",
                            status="running",
                            node_id=current_node.id,
                            payload=started_payload,
                        )
                        try:
                            resp, otel_attrs = gateway.chat(chat_params)
                            schema_errs = validate_gen_ai_event(otel_attrs, is_error=False)
                            if schema_errs:
                                raise GatewayError(
                                    f"Trace event failed OTel GenAI validation: {schema_errs}",
                                    error_type="invalid_response",
                                )
                        except Exception as exc:
                            gw_exc = (
                                exc
                                if isinstance(exc, GatewayError)
                                else GatewayError(
                                    f"Invalid model response or gateway error: {exc}",
                                    error_type="invalid_response",
                                    suggestion="Inspect model provider response format or recording entry.",
                                )
                            )
                            last_gateway_error = gw_exc
                            call_dur = max(0.0, self.clock.now_ms() - call_start_ms)
                            emit(
                                execution_id=call_exec_id,
                                parent_execution_id=current_node_exec_id,
                                event_type="gen_ai.chat.finished",
                                status="failed",
                                node_id=current_node.id,
                                duration_ms=call_dur,
                                payload={
                                    "gen_ai.operation.name": "chat",
                                    "gen_ai.provider.name": "clearbox.replay",
                                    "gen_ai.request.model": str(
                                        (chat_params.get("request") or {}).get("model", "")
                                    ),
                                    "clearbox.model_mode": gateway.mode,
                                    "clearbox.outbound_called": False,
                                    ERROR_TYPE: gw_exc.error_type,
                                    "error": gw_exc.to_dict(),
                                },
                            )
                            raise gw_exc from exc
                        call_dur = max(0.0, self.clock.now_ms() - call_start_ms)
                        emit(
                            execution_id=call_exec_id,
                            parent_execution_id=current_node_exec_id,
                            event_type="gen_ai.chat.finished",
                            status="succeeded",
                            node_id=current_node.id,
                            duration_ms=call_dur,
                            payload=otel_attrs,
                        )
                        return resp
                    raise RuntimeError(f"Unsupported reverse RPC method: {method!r}")

                return handle_reverse

            remaining_s = max(0.05, (timeout_ms - (self.clock.now_ms() - start_ms)) / 1000.0)
            try:
                worker = self.workers.get(plugin_id)
                rpc_result = worker.execute_node(
                    node_impl=node.impl,
                    node_id=node.id,
                    execution_id=node_exec_id,
                    run_id=run_id,
                    attempt=attempt,
                    inputs=node_inputs,
                    config=effective_config,
                    reverse_handler=make_reverse_handler(node, node_exec_id),
                    timeout_s=remaining_s,
                )
            except WorkerTimeoutError as exc:
                node_dur = max(0.0, self.clock.now_ms() - node_start_ms)
                err_payload = {
                    "error_type": "timed_out",
                    "node_id": node.id,
                    "plugin_id": plugin_id,
                    "message": redact_text(str(exc), extra_literals=self.secret_literals),
                    "suggestion": "Restart the plugin worker or increase timeout_ms.",
                }
                emit(
                    execution_id=node_exec_id,
                    parent_execution_id=root_exec_id,
                    event_type="node.finished",
                    status="timed_out",
                    node_id=node.id,
                    duration_ms=node_dur,
                    payload={ERROR_TYPE: "timed_out", "error": err_payload},
                )
                return finalize_non_success("timed_out", err_payload)
            except WorkerCrashedError as exc:
                node_dur = max(0.0, self.clock.now_ms() - node_start_ms)
                err_payload = {
                    "error_type": "worker_crashed",
                    "node_id": node.id,
                    "plugin_id": plugin_id,
                    "message": redact_text(str(exc), extra_literals=self.secret_literals),
                    "suggestion": "Restart the plugin worker and retry the run.",
                }
                emit(
                    execution_id=node_exec_id,
                    parent_execution_id=root_exec_id,
                    event_type="node.finished",
                    status="failed",
                    node_id=node.id,
                    duration_ms=node_dur,
                    payload={ERROR_TYPE: "worker_crashed", "error": err_payload},
                )
                return finalize_non_success("failed", err_payload)
            except Exception as exc:
                node_dur = max(0.0, self.clock.now_ms() - node_start_ms)
                status = "failed"
                if last_gateway_error is not None:
                    err_type = last_gateway_error.error_type
                    err_payload = {
                        **last_gateway_error.to_dict(),
                        "node_id": node.id,
                    }
                    if err_type == "cancelled":
                        status = "cancelled"
                    elif err_type == "timed_out":
                        status = "timed_out"
                    elif err_type == "limit_exceeded":
                        status = "limit_exceeded"
                    last_gateway_error = None
                else:
                    err_type = type(exc).__name__
                    err_payload = {
                        "error_type": err_type,
                        "node_id": node.id,
                        "message": redact_text(str(exc), extra_literals=self.secret_literals),
                        "suggestion": "Inspect node inputs, configuration, and trace events.",
                    }
                emit(
                    execution_id=node_exec_id,
                    parent_execution_id=root_exec_id,
                    event_type="node.finished",
                    status=status,
                    node_id=node.id,
                    duration_ms=node_dur,
                    payload={ERROR_TYPE: err_type, "error": err_payload},
                )
                return finalize_non_success(status, err_payload)

            outputs_map = dict(rpc_result.get("outputs") or {})
            trace_attrs = dict(rpc_result.get("trace_attributes") or {})
            node_outputs[node.id] = outputs_map
            node_dur = max(0.0, self.clock.now_ms() - node_start_ms)
            emit(
                execution_id=node_exec_id,
                parent_execution_id=root_exec_id,
                event_type="node.finished",
                status="succeeded",
                node_id=node.id,
                duration_ms=node_dur,
                payload={**trace_attrs, "outputs": outputs_map},
            )
            if after_node_hook is not None:
                after_node_hook(node.id)

            # Check cancellation / timeout after node completion so late results never commit
            if cancel_event is not None and cancel_event.is_set():
                return finalize_non_success(
                    "cancelled",
                    {
                        "error_type": "cancelled",
                        "message": "Run was cancelled; completed node result will not commit.",
                        "suggestion": "Retry when ready.",
                    },
                )
            if (self.clock.now_ms() - start_ms) >= timeout_ms:
                return finalize_non_success(
                    "timed_out",
                    {
                        "error_type": "timed_out",
                        "message": f"Run exceeded timeout_ms={timeout_ms}; late result discarded.",
                        "suggestion": "Increase spec.limits.timeout_ms.",
                    },
                )

        # Build outputs & prepare in-memory session writes before atomic commit
        try:
            final_outputs: dict[str, Any] = {
                out_name: _resolve_ref(src_ref)
                for out_name, src_ref in plan.output_bindings.items()
            }
            new_session_state = {
                k: (list(v) if isinstance(v, list) else v) for k, v in snapshot.data.items()
            }
            for commit in plan.commits:
                if plan.state[commit.target_state]["scope"] != "session":
                    continue
                values_to_apply = [_resolve_ref(src_ref) for src_ref in commit.sources]
                if commit.update_mode == "append":
                    existing = list(new_session_state.get(commit.target_state, []))
                    for item in values_to_apply:
                        if isinstance(item, list):
                            existing.extend(item)
                        else:
                            existing.append(item)
                    new_session_state[commit.target_state] = existing
                else:
                    new_session_state[commit.target_state] = values_to_apply[-1]
        except Exception as exc:
            return finalize_non_success(
                "failed",
                {
                    "error_type": type(exc).__name__,
                    "message": redact_text(str(exc), extra_literals=self.secret_literals),
                    "suggestion": "Check output bindings, commit sources, and input fields.",
                },
            )

        # Re-validate committed session state types before atomic commit (FIX-03).
        for state_key, state_val in new_session_state.items():
            state_spec = plan.state.get(state_key)
            if state_spec is not None and state_spec.get("scope") == "session":
                try:
                    serialize_canonical(str(state_spec["type"]), state_val)
                except Exception as exc:
                    return finalize_non_success(
                        "failed",
                        {
                            "error_type": "invalid_state_commit",
                            "message": f"Final value for state {state_key!r} ({state_spec['type']}) is invalid: {exc}",
                            "suggestion": "Fix node output types or commit mappings.",
                        },
                    )

        if before_commit_hook is not None:
            before_commit_hook()

        # Final cancellation & deadline check right before atomic commit (FIX-01).
        if cancel_event is not None and cancel_event.is_set():
            return finalize_non_success(
                "cancelled",
                {
                    "error_type": "cancelled",
                    "message": "Run cancelled before session commit.",
                    "suggestion": "Retry when ready.",
                },
            )
        elapsed_before_commit = self.clock.now_ms() - start_ms
        if elapsed_before_commit >= timeout_ms:
            return finalize_non_success(
                "timed_out",
                {
                    "error_type": "timed_out",
                    "message": (
                        f"Run exceeded timeout_ms={timeout_ms} before session commit "
                        f"(elapsed={elapsed_before_commit:.1f}ms)."
                    ),
                    "suggestion": "Increase spec.limits.timeout_ms.",
                },
            )

        deadline_ms = start_ms + timeout_ms
        try:
            final_version = self.db.atomic_commit_run(
                run_id=run_id,
                project_id=snapshot.project_id,
                session_id=snapshot.session_id,
                expected_version=snapshot.version,
                new_state=new_session_state,
                outputs=final_outputs,
                start_ms=start_ms,
                now_ms_fn=self.clock.now_ms,
                deadline_ms=deadline_ms,
                cancel_event=cancel_event,
            )
        except CommitCancelledError as exc:
            return finalize_non_success(
                "cancelled",
                {
                    "error_type": "cancelled",
                    "message": str(exc),
                    "suggestion": "Retry when ready.",
                },
            )
        except CommitTimedOutError as exc:
            return finalize_non_success(
                "timed_out",
                {
                    "error_type": "timed_out",
                    "message": str(exc),
                    "suggestion": "Increase spec.limits.timeout_ms or reduce lock contention.",
                },
            )
        except SessionVersionConflictError as exc:
            return finalize_non_success(
                "failed",
                {
                    "error_type": "session_version_conflict",
                    "message": str(exc),
                    "expected_version": exc.expected_version,
                    "actual_version": exc.actual_version,
                    "suggestion": "Reload the latest session state and retry.",
                },
            )

        total_dur = max(0.0, self.clock.now_ms() - start_ms)
        safe_outputs = redact_value(final_outputs, extra_literals=self.secret_literals)
        emit(
            execution_id=root_exec_id,
            parent_execution_id=None,
            event_type="run.finished",
            status="succeeded",
            duration_ms=total_dur,
            payload={
                CLEARBOX_SCHEMA_VERSION: TRACE_SCHEMA_VERSION,
                "final_session_version": final_version,
                "outputs": safe_outputs,
                "steps_used": steps_used,
            },
        )
        after_snap = self.db.get_session(
            snapshot.project_id, snapshot.session_id, initial_defaults=initial_defaults
        )
        safe_captured = redact_value(
            list(gateway.captured_requests), extra_literals=self.secret_literals
        )
        self.db.save_run_captured_requests(run_id, safe_captured)
        return RunResult(
            run_id=run_id,
            status="succeeded",
            plan_hash=plan.plan_hash,
            session_id=snapshot.session_id,
            initial_session_version=snapshot.version,
            final_session_version=final_version,
            attempt=attempt,
            retry_of_run_id=retry_of_run_id,
            model_mode=gateway.mode,
            outbound_attempts=gateway.outbound_attempts,
            outputs=safe_outputs,
            error=None,
            dispatched_nodes=dispatched_nodes,
            steps_used=steps_used,
            duration_ms=total_dur,
            captured_requests=safe_captured,
            state_before=redact_value(snapshot.to_dict(), extra_literals=self.secret_literals),
            state_after=redact_value(after_snap.to_dict(), extra_literals=self.secret_literals),
            trace_events=self.db.get_trace_events(run_id),
            binding_map=resolved_binding_map,
            ir_snapshot=safe_ir_snapshot,
        )
