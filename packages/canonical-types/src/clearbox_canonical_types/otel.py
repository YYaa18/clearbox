"""OpenTelemetry GenAI semantic convention constants and validators (ARCH-3)."""

from __future__ import annotations

from typing import Any

SEMCONV_VERSION = "otel-genai-semconv/v1.37.0-dev"
TRACE_SCHEMA_VERSION = "clearbox-trace/v1"

# Standard OpenTelemetry GenAI attribute names
GEN_AI_OPERATION_NAME = "gen_ai.operation.name"
GEN_AI_PROVIDER_NAME = "gen_ai.provider.name"
GEN_AI_REQUEST_MODEL = "gen_ai.request.model"
GEN_AI_REQUEST_TEMPERATURE = "gen_ai.request.temperature"
GEN_AI_REQUEST_MAX_TOKENS = "gen_ai.request.max_tokens"
GEN_AI_REQUEST_TOP_P = "gen_ai.request.top_p"
GEN_AI_RESPONSE_MODEL = "gen_ai.response.model"
GEN_AI_RESPONSE_ID = "gen_ai.response.id"
GEN_AI_RESPONSE_FINISH_REASONS = "gen_ai.response.finish_reasons"
GEN_AI_USAGE_INPUT_TOKENS = "gen_ai.usage.input_tokens"
GEN_AI_USAGE_OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
ERROR_TYPE = "error.type"

# Clearbox teaching extension namespace
CLEARBOX_SCHEMA_VERSION = "clearbox.schema_version"
CLEARBOX_SEMCONV_VERSION = "clearbox.semconv_version"
CLEARBOX_MODEL_MODE = "clearbox.model_mode"
CLEARBOX_OUTBOUND_CALLED = "clearbox.outbound_called"
CLEARBOX_USAGE_STATUS = "clearbox.usage_status"
CLEARBOX_NODE_ID = "clearbox.node_id"
CLEARBOX_CAPABILITY = "clearbox.capability"
CLEARBOX_IMPL = "clearbox.impl"
CLEARBOX_ATTEMPT = "clearbox.attempt"
CLEARBOX_REQUEST_ID = "clearbox.request_id"
CLEARBOX_SOURCE_MAP = "clearbox.source_map"


def validate_gen_ai_event(attrs: dict[str, Any], *, is_error: bool = False) -> list[str]:
    """Validate an event attribute dict against Clearbox's pinned OTel GenAI mapping."""
    errors: list[str] = []
    for key in (GEN_AI_OPERATION_NAME, GEN_AI_PROVIDER_NAME, GEN_AI_REQUEST_MODEL):
        val = attrs.get(key)
        if not isinstance(val, str) or not val:
            errors.append(f"missing or non-string required attribute: {key}")

    if GEN_AI_REQUEST_TEMPERATURE in attrs:
        temp = attrs[GEN_AI_REQUEST_TEMPERATURE]
        if isinstance(temp, bool) or not isinstance(temp, (int, float)):
            errors.append(f"{GEN_AI_REQUEST_TEMPERATURE} must be number")

    if GEN_AI_REQUEST_MAX_TOKENS in attrs:
        mt = attrs[GEN_AI_REQUEST_MAX_TOKENS]
        if isinstance(mt, bool) or not isinstance(mt, int):
            errors.append(f"{GEN_AI_REQUEST_MAX_TOKENS} must be integer")

    if GEN_AI_RESPONSE_FINISH_REASONS in attrs:
        fr = attrs[GEN_AI_RESPONSE_FINISH_REASONS]
        if not isinstance(fr, list) or not all(isinstance(item, str) for item in fr):
            errors.append(f"{GEN_AI_RESPONSE_FINISH_REASONS} must be list[str]")

    usage_status = attrs.get(CLEARBOX_USAGE_STATUS)
    for token_key in (GEN_AI_USAGE_INPUT_TOKENS, GEN_AI_USAGE_OUTPUT_TOKENS):
        if token_key in attrs:
            tok = attrs[token_key]
            if isinstance(tok, bool) or not isinstance(tok, int) or tok < 0:
                errors.append(f"{token_key} must be non-negative integer")
            if usage_status == "unknown":
                errors.append(f"{token_key} must be omitted when {CLEARBOX_USAGE_STATUS}='unknown'")

    if is_error and (not isinstance(attrs.get(ERROR_TYPE), str) or not attrs.get(ERROR_TYPE)):
        errors.append(f"missing required error attribute: {ERROR_TYPE}")

    if (
        attrs.get(CLEARBOX_MODEL_MODE) == "replay"
        and attrs.get(CLEARBOX_OUTBOUND_CALLED) is not False
    ):
        errors.append(f"{CLEARBOX_OUTBOUND_CALLED} must be False in replay mode")

    return errors
