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
    ) -> None:
        self.available_branches = available_branches
        super().__init__(
            message,
            error_type="replay_miss",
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

    def match(
        self,
        *,
        logical_node: str,
        request: dict[str, Any],
        branch: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Match full normalized business request against recording entries."""
        norm_req = normalize_business_request(request)
        candidates = [
            e
            for e in self.entries
            if e.get("logical_node") == logical_node
            and (branch is None or e.get("branch") == branch)
        ]
        if not candidates:
            # Fall back to comparing against all entries for a helpful first-diff diagnostic
            candidates = list(self.entries)
        if not candidates:
            raise ReplayMissError(
                f"No recording entries available for logical node {logical_node!r}.",
                first_diff={"path": "$", "expected": "<entry>", "actual": "<empty>"},
                available_branches=self.available_branches(),
            )

        best_diff: list[dict[str, Any]] | None = None
        best_entry_id: str | None = None
        for entry in candidates:
            expected_req = normalize_business_request(entry.get("request", {}))
            diffs = diff_canonical_values(expected_req, norm_req)
            if not diffs:
                return entry, norm_req
            if best_diff is None or len(diffs) < len(best_diff):
                best_diff = diffs
                best_entry_id = str(entry.get("id", "?"))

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
        secret_literals: tuple[str, ...] = (),
    ) -> None:
        if mode != "replay":
            raise ValueError(f"M1 only supports model mode 'replay'; got {mode!r}.")
        self.mode = mode
        self.recording = recording
        self.branch = branch
        self.fault_injection = fault_injection
        self.secret_literals = secret_literals
        self.outbound_attempts = 0
        self.captured_requests: list[dict[str, Any]] = []

    def chat(self, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """Handle a chat request and return ``(response, otel_trace_attrs)``."""
        request_id = f"req-{uuid.uuid4().hex[:12]}"
        logical_node = str(payload.get("logical_node") or payload.get("node_id") or "brain")
        node_id = str(payload.get("node_id") or logical_node)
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
            # Return malformed payload lacking 'message' so callers must fail honestly.
            return {"bad_payload": True}, {**base_attrs, ERROR_TYPE: "invalid_response"}

        if self.recording is None:
            raise GatewayError(
                "Replay mode requires a recording manifest, but none was loaded.",
                error_type="missing_recording",
                suggestion="Provide --recording <path/to/recording.json>.",
            )

        try:
            entry, _ = self.recording.match(
                logical_node=logical_node,
                request=raw_req,
                branch=self.branch,
            )
        except ReplayMissError:
            base_attrs[ERROR_TYPE] = "replay_miss"
            raise

        resp = dict(entry.get("response") or {})
        base_attrs[GEN_AI_RESPONSE_MODEL] = str(resp.get("model", norm_req.get("model", "")))
        if resp.get("id"):
            base_attrs[GEN_AI_RESPONSE_ID] = str(resp["id"])
        if resp.get("finish_reasons"):
            base_attrs[GEN_AI_RESPONSE_FINISH_REASONS] = list(resp["finish_reasons"])

        usage = resp.get("usage")
        if isinstance(usage, dict) and ("input_tokens" in usage or "output_tokens" in usage):
            has_in = usage.get("input_tokens") is not None
            has_out = usage.get("output_tokens") is not None
            if has_in:
                base_attrs[GEN_AI_USAGE_INPUT_TOKENS] = int(usage["input_tokens"])
            if has_out:
                base_attrs[GEN_AI_USAGE_OUTPUT_TOKENS] = int(usage["output_tokens"])
            base_attrs[CLEARBOX_USAGE_STATUS] = "known" if (has_in and has_out) else "incomplete"
        else:
            # ARCH-3: never fake 0 when usage is unknown.
            base_attrs[CLEARBOX_USAGE_STATUS] = "unknown"

        return resp, redact_value(base_attrs, extra_literals=self.secret_literals)
