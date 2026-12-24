"""Model gateway implementing deterministic exact-request Replay Mode (ADR-0007)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from clearbox_canonical_types import (
    CLEARBOX_MODEL_MODE,
    CLEARBOX_NODE_ID,
    CLEARBOX_OUTBOUND_CALLED,
    CLEARBOX_REQUEST_ID,
    CLEARBOX_SCHEMA_VERSION,
    CLEARBOX_SEMCONV_VERSION,
    CLEARBOX_SOURCE_MAP,
    CLEARBOX_USAGE_STATUS,
    ERROR_TYPE,
    GEN_AI_OPERATION_NAME,
    GEN_AI_PROVIDER_NAME,
    GEN_AI_REQUEST_MAX_TOKENS,
    GEN_AI_REQUEST_MODEL,
    GEN_AI_REQUEST_TEMPERATURE,
    GEN_AI_REQUEST_TOP_P,
    GEN_AI_RESPONSE_FINISH_REASONS,
    GEN_AI_RESPONSE_ID,
    GEN_AI_RESPONSE_MODEL,
    GEN_AI_USAGE_INPUT_TOKENS,
    GEN_AI_USAGE_OUTPUT_TOKENS,
    SEMCONV_VERSION,
    TRACE_SCHEMA_VERSION,
    Message,
    diff_canonical_values,
    redact_text,
    redact_value,
)


class GatewayError(RuntimeError):
    """Structured model gateway error with honest category and remediation advice."""

    def __init__(
        self,
        message: str,
        *,
        error_type: str = "gateway_error",
        first_diff: dict[str, Any] | None = None,
        suggestion: str = "Check model mode, recording branch, or gateway configuration.",
    ) -> None:
        self.error_type = error_type
        self.first_diff = first_diff
        self.suggestion = suggestion
        super().__init__(redact_text(message))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "error_type": self.error_type,
            "message": str(self),
            "suggestion": self.suggestion,
        }
        if self.first_diff is not None:
            out["first_diff"] = self.first_diff
        return out


class ReplayMissError(GatewayError):
    """Raised when no recording entry matches the full normalized business request."""

    def __init__(
        self,
        message: str,
        *,
        first_diff: dict[str, Any],
        available_branches: list[str],
        error_type: str = "replay_miss",
    ) -> None:
        self.available_branches = available_branches
        super().__init__(
            message,
            error_type=error_type,
            first_diff=first_diff,
            suggestion=(
                "Restore the recorded parameter/message or switch to a matching recording branch "
                f"(available: {', '.join(available_branches) or 'none'}). Replay never calls the network."
            ),
        )


def normalize_business_request(request: dict[str, Any]) -> dict[str, Any]:
    """Normalize a model business request strictly (no string trimming or newline rewriting)."""
    normalized: dict[str, Any] = {}
    for key in sorted(request.keys()):
        val = request[key]
        if key == "temperature" and isinstance(val, int) and not isinstance(val, bool):
            val = float(val)
        normalized[key] = _normalize_value(val)
    return normalized


def _normalize_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _normalize_value(value[k]) for k in sorted(value.keys())}
    if isinstance(value, list):
        return [_normalize_value(item) for item in value]
    return value


@dataclass
class RecordingBook:
    """Loaded recording asset supporting branch filtering and exact request matching."""

    recording_id: str
    version: str
    entries: list[dict[str, Any]]
    bindings: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: Path) -> RecordingBook:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            recording_id=str(raw.get("id", path.stem)),
            version=str(raw.get("version", "1.0.0")),
            entries=list(raw.get("entries", [])),
            bindings=dict(raw.get("bindings", {})),
        )

    def available_branches(self) -> list[str]:
        return sorted({str(e.get("branch", "default")) for e in self.entries})

    def logical_nodes_by_capability(self, capability: str) -> list[str]:
        """Return candidate logical_node names matching ``capability`` in this recording."""
        candidates: set[str] = set()
        for ln, meta in self.bindings.items():
            if str(meta.get("capability", "")) == capability:
                candidates.add(str(ln))
        if not self.bindings and capability == "model.chat":
            for entry in self.entries:
                entry_ln = entry.get("logical_node")
                if isinstance(entry_ln, str) and entry_ln:
                    candidates.add(entry_ln)
        return sorted(candidates)

    def resolve_logical_node(
        self,
        *,
        node_id: str,
        capability: str = "model.chat",
        node_role: str | None = None,
        explicit_bindings: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """Resolve a canvas node ID to a recording logical_node without silent guessing.

        Order: explicit binding -> node.role -> exact node.id -> unique capability candidate.
        Returns ``(logical_node, binding_source)``.
        """
        known_nodes = {
            str(e.get("logical_node")) for e in self.entries if e.get("logical_node") is not None
        } | set(self.bindings.keys())

        if explicit_bindings and node_id in explicit_bindings:
            target = explicit_bindings[node_id]
            if target not in known_nodes:
                raise ReplayMissError(
                    f"Explicit binding for node {node_id!r} targets unknown logical_node {target!r} "
                    f"(available: {sorted(known_nodes)}).",
                    first_diff={
                        "path": "$.logical_node",
                        "expected": sorted(known_nodes),
                        "actual": target,
                        "reason": "unknown_logical_node",
                    },
                    available_branches=self.available_branches(),
                )
            return target, "explicit"

        if node_role and node_role in known_nodes:
            return node_role, "node_role"

        if node_id in known_nodes:
            return node_id, "node_id"

        candidates = self.logical_nodes_by_capability(capability)
        if len(candidates) == 1:
            return candidates[0], "unique_capability"
        if len(candidates) > 1:
            raise GatewayError(
                f"Recording binding is ambiguous for node {node_id!r} ({capability}): "
                f"multiple candidates {candidates}. Select a logical_node before running.",
                error_type="recording_binding_ambiguous",
                first_diff={
                    "path": "$.logical_node",
                    "expected": candidates,
                    "actual": node_id,
                    "reason": "binding_ambiguous",
                },
                suggestion="Select which recording logical_node this canvas node binds to.",
            )
        raise ReplayMissError(
            f"No recording logical_node matches node {node_id!r} ({capability}).",
            first_diff={
                "path": "$.logical_node",
                "expected": sorted(known_nodes),
                "actual": node_id,
                "reason": "missing_entry",
            },
            available_branches=self.available_branches(),
        )

    def match(
        self,
        *,
        logical_node: str,
        request: dict[str, Any],
        branch: str | None = None,
        turn: int | None = None,
        call_index: int | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Match full normalized business request strictly by node, branch, turn, and call_index.

        Never falls back to another branch or turn.
        """
        norm_req = normalize_business_request(request)
        if branch is not None:
            available = self.available_branches()
            if branch not in available:
                raise ReplayMissError(
                    f"Recording branch {branch!r} does not exist "
                    f"(available: {', '.join(available) or 'none'}).",
                    first_diff={
                        "path": "$.branch",
                        "expected": available,
                        "actual": branch,
                        "reason": "unknown_branch",
                    },
                    available_branches=available,
                )

        candidates = [
            e
            for e in self.entries
            if e.get("logical_node") == logical_node
            and (branch is None or e.get("branch") == branch)
        ]
        if not candidates:
            raise ReplayMissError(
                f"No recording entries match logical_node={logical_node!r}, branch={branch!r}.",
                first_diff={
                    "path": "$.logical_node",
                    "expected": logical_node,
                    "actual": "<none>",
                    "reason": "missing_entry",
                },
                available_branches=self.available_branches(),
            )

        def _filter_int_index(
            pool: list[dict[str, Any]], field_name: str, target: int
        ) -> list[dict[str, Any]]:
            # Strictly reject bool or non-int indices in recording entries (True == 1, False == 0 trap).
            for entry in pool:
                val = entry.get(field_name)
                if val is not None and (isinstance(val, bool) or not isinstance(val, int)):
                    raise ReplayMissError(
                        f"Invalid recording index type for {field_name!r}: expected int, got {val!r} ({type(val).__name__}).",
                        first_diff={
                            "path": f"$.{field_name}",
                            "expected": target,
                            "actual": val,
                            "reason": "invalid_index_type",
                        },
                        available_branches=self.available_branches(),
                        error_type="invalid_response",
                    )
            matched = [
                e for e in pool if type(e.get(field_name)) is int and e.get(field_name) == target
            ]
            if not matched:
                avail = sorted({str(e.get(field_name)) for e in pool})
                raise ReplayMissError(
                    f"Replay miss for node {logical_node!r}: no entry for {field_name}={target} "
                    f"(available {field_name}: {avail}).",
                    first_diff={
                        "path": f"$.{field_name}",
                        "expected": avail,
                        "actual": target,
                        "reason": f"{field_name}_mismatch",
                    },
                    available_branches=self.available_branches(),
                )
            return matched

        if turn is not None:
            if isinstance(turn, bool) or not isinstance(turn, int):
                raise ReplayMissError(
                    f"Invalid request index type for 'turn': expected int, got {turn!r}.",
                    first_diff={
                        "path": "$.turn",
                        "expected": "int",
                        "actual": turn,
                        "reason": "invalid_index_type",
                    },
                    available_branches=self.available_branches(),
                )
            candidates = _filter_int_index(candidates, "turn", turn)

        if call_index is not None:
            if isinstance(call_index, bool) or not isinstance(call_index, int):
                raise ReplayMissError(
                    f"Invalid request index type for 'call_index': expected int, got {call_index!r}.",
                    first_diff={
                        "path": "$.call_index",
                        "expected": "int",
                        "actual": call_index,
                        "reason": "invalid_index_type",
                    },
                    available_branches=self.available_branches(),
                )
            candidates = _filter_int_index(candidates, "call_index", call_index)

        matches: list[dict[str, Any]] = []
        best_diff: list[dict[str, Any]] | None = None
        best_entry_id: str | None = None
        for entry in candidates:
            expected_req = normalize_business_request(entry.get("request", {}))
            diffs = diff_canonical_values(expected_req, norm_req)
            if not diffs:
                matches.append(entry)
            elif best_diff is None or len(diffs) < len(best_diff):
                best_diff = diffs
                best_entry_id = str(entry.get("id", "?"))

        if len(matches) == 1:
            return matches[0], norm_req
        if len(matches) > 1:
            branches = sorted({str(e.get("branch", "default")) for e in matches})
            ids = sorted(str(e.get("id", "?")) for e in matches)
            raise ReplayMissError(
                f"Replay match is ambiguous for node {logical_node!r}: "
                f"{len(matches)} entries match (branches={branches}, ids={ids}). "
                "Specify --branch explicitly.",
                first_diff={
                    "path": "$.branch",
                    "expected": branches,
                    "actual": "<unspecified>",
                    "reason": "replay_ambiguous",
                },
                available_branches=self.available_branches(),
                error_type="replay_ambiguous",
            )

        assert best_diff is not None
        first = best_diff[0]
        raise ReplayMissError(
            f"Replay miss for node {logical_node!r} (closest entry {best_entry_id!r}): "
            f"first differing field {first['path']} "
            f"(expected={first['expected']!r}, actual={first['actual']!r}).",
            first_diff=first,
            available_branches=self.available_branches(),
        )


class ModelGateway:
    """Central gateway for all model calls (replay mode in M1; zero outbound network)."""

    def __init__(
        self,
        *,
        mode: str = "replay",
        recording: RecordingBook | None = None,
        branch: str | None = None,
        fault_injection: str | None = None,
        node_bindings: dict[str, str] | None = None,
        secret_literals: tuple[str, ...] = (),
    ) -> None:
        if mode != "replay":
            raise ValueError(f"M1 only supports model mode 'replay'; got {mode!r}.")
        self.mode = mode
        self.recording = recording
        self.branch = branch
        self.fault_injection = fault_injection
        self.node_bindings = dict(node_bindings or {})
        self.secret_literals = secret_literals
        self.outbound_attempts = 0
        self.captured_requests: list[dict[str, Any]] = []

    def chat(self, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """Handle a chat request and return ``(response, otel_trace_attrs)``."""
        request_id = f"req-{uuid.uuid4().hex[:12]}"
        node_id = str(payload.get("node_id") or payload.get("logical_node") or "brain")
        logical_node = str(payload.get("logical_node") or node_id)
        binding_source = str(payload.get("binding_source") or "node_id")
        raw_req = dict(payload.get("request") or {})
        provenance = list(payload.get("provenance") or [])
        norm_req = normalize_business_request(raw_req)

        # Retain sanitized business request independently of UI/trace rendering.
        self.captured_requests.append(
            redact_value(
                {
                    "request_id": request_id,
                    "logical_node": logical_node,
                    "node_id": node_id,
                    "binding_source": binding_source,
                    "execution_id": payload.get("execution_id"),
                    "turn": payload.get("turn", 1),
                    "call_index": payload.get("call_index", 0),
                    "request": norm_req,
                    "provenance": provenance,
                    "model_mode": self.mode,
                    "outbound_called": False,
                },
                extra_literals=self.secret_literals,
            )
        )

        base_attrs: dict[str, Any] = {
            CLEARBOX_SCHEMA_VERSION: TRACE_SCHEMA_VERSION,
            CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
            CLEARBOX_MODEL_MODE: self.mode,
            CLEARBOX_OUTBOUND_CALLED: False,
            CLEARBOX_NODE_ID: node_id,
            CLEARBOX_REQUEST_ID: request_id,
            GEN_AI_OPERATION_NAME: "chat",
            GEN_AI_PROVIDER_NAME: "clearbox.replay",
            GEN_AI_REQUEST_MODEL: str(norm_req.get("model", "")),
        }
        if "temperature" in norm_req:
            base_attrs[GEN_AI_REQUEST_TEMPERATURE] = float(norm_req["temperature"])
        if "max_tokens" in norm_req and norm_req["max_tokens"] is not None:
            base_attrs[GEN_AI_REQUEST_MAX_TOKENS] = int(norm_req["max_tokens"])
        if "top_p" in norm_req and norm_req["top_p"] is not None:
            base_attrs[GEN_AI_REQUEST_TOP_P] = float(norm_req["top_p"])
        if provenance:
            base_attrs[CLEARBOX_SOURCE_MAP] = redact_value(
                provenance, extra_literals=self.secret_literals
            )

        # Fault injection hooks (M1-05 / M1-07 / NFR-10)
        if self.fault_injection == "gateway_error":
            base_attrs[ERROR_TYPE] = "gateway_error"
            raise GatewayError(
                "Injected gateway error (simulated 502 upstream failure).",
                error_type="gateway_error",
                suggestion="Retry the run or inspect gateway status.",
            )
        if self.fault_injection == "timeout":
            base_attrs[ERROR_TYPE] = "timeout"
            raise GatewayError(
                "Injected gateway timeout.",
                error_type="timeout",
                suggestion="Increase timeout_ms or retry.",
            )
        if self.fault_injection == "invalid_response":
            base_attrs[ERROR_TYPE] = "invalid_response"
            raise GatewayError(
                "Injected invalid model response (malformed payload missing valid 'message').",
                error_type="invalid_response",
                suggestion="Inspect model provider response schema or recording entry.",
            )

        if self.recording is None:
            raise GatewayError(
                "Replay mode requires a recording manifest, but none was loaded.",
                error_type="missing_recording",
                suggestion="Provide --recording <path/to/recording.json>.",
            )

        req_turn = payload.get("turn")
        req_call_index = payload.get("call_index")
        try:
            entry, _ = self.recording.match(
                logical_node=logical_node,
                request=raw_req,
                branch=self.branch,
                turn=int(req_turn) if req_turn is not None else None,
                call_index=int(req_call_index) if req_call_index is not None else None,
            )
        except ReplayMissError:
            base_attrs[ERROR_TYPE] = "replay_miss"
            raise

        raw_resp = entry.get("response")
        if not isinstance(raw_resp, dict):
            raise GatewayError(
                f"Invalid recorded/model response: expected object, got {type(raw_resp).__name__}.",
                error_type="invalid_response",
                suggestion="Ensure recording entry 'response' is a JSON object.",
            )
        resp = dict(raw_resp)
        # Validate response payload strictly BEFORE declaring success (FIX-04 / r3 3.3).
        msg_obj = resp.get("message")
        if not isinstance(msg_obj, dict) or msg_obj.get("role") != "assistant":
            raise GatewayError(
                "Invalid recorded/model response: 'message' must be an object with role='assistant'.",
                error_type="invalid_response",
                suggestion="Ensure recording response.message has role='assistant' and valid content.",
            )
        try:
            validated_msg = Message.model_validate(msg_obj)
        except Exception as exc:
            raise GatewayError(
                f"Invalid recorded/model response message: {exc}",
                error_type="invalid_response",
                suggestion="Ensure response.message.content is a string or valid content block list.",
            ) from exc
        resp["message"] = validated_msg.model_dump(mode="json")

        finish_reasons = resp.get("finish_reasons")
        if finish_reasons is not None and (
            not isinstance(finish_reasons, list)
            or not all(isinstance(r, str) for r in finish_reasons)
        ):
            raise GatewayError(
                f"Invalid model response finish_reasons: expected list[str], got {finish_reasons!r}.",
                error_type="invalid_response",
                suggestion="Ensure finish_reasons is a list of strings (e.g. ['stop']).",
            )

        base_attrs[GEN_AI_RESPONSE_MODEL] = str(resp.get("model", norm_req.get("model", "")))
        if resp.get("id"):
            base_attrs[GEN_AI_RESPONSE_ID] = str(resp["id"])
        if finish_reasons is not None:
            base_attrs[GEN_AI_RESPONSE_FINISH_REASONS] = list(finish_reasons)

        usage = resp.get("usage")
        if usage is not None and not isinstance(usage, dict):
            raise GatewayError(
                "Invalid model response usage: expected mapping.",
                error_type="invalid_response",
                suggestion="Fix usage object or omit it when unknown.",
            )
        if isinstance(usage, dict) and ("input_tokens" in usage or "output_tokens" in usage):
            has_in = usage.get("input_tokens") is not None
            has_out = usage.get("output_tokens") is not None
            for uk in ("input_tokens", "output_tokens"):
                if uk in usage and usage[uk] is not None:
                    val = usage[uk]
                    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                        raise GatewayError(
                            f"Invalid usage field {uk}: expected non-negative int, got {val!r}.",
                            error_type="invalid_response",
                            suggestion="Ensure token counts are non-negative integers.",
                        )
            if has_in:
                base_attrs[GEN_AI_USAGE_INPUT_TOKENS] = int(usage["input_tokens"])
            if has_out:
                base_attrs[GEN_AI_USAGE_OUTPUT_TOKENS] = int(usage["output_tokens"])
            base_attrs[CLEARBOX_USAGE_STATUS] = "known" if (has_in and has_out) else "incomplete"
        else:
            # ARCH-3: never fake 0 when usage is unknown.
            base_attrs[CLEARBOX_USAGE_STATUS] = "unknown"

        return resp, redact_value(base_attrs, extra_literals=self.secret_literals)
