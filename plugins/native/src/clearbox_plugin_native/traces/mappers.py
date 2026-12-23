"""Trace mapping contract for native plugin nodes (ARCH-2 / ARCH-3)."""

from __future__ import annotations

from typing import Any

from clearbox_canonical_types import (
    CLEARBOX_CAPABILITY,
    CLEARBOX_IMPL,
    CLEARBOX_NODE_ID,
    CLEARBOX_SEMCONV_VERSION,
    GEN_AI_OPERATION_NAME,
    GEN_AI_REQUEST_MODEL,
    GEN_AI_REQUEST_TEMPERATURE,
    SEMCONV_VERSION,
)


def trace_buffer(
    *,
    node_id: str,
    execution_id: str,
    inputs: dict[str, Any],
    config: dict[str, Any],
    outputs: dict[str, Any],
) -> dict[str, Any]:
    history = outputs.get("history") or []
    return {
        CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
        CLEARBOX_NODE_ID: node_id,
        CLEARBOX_CAPABILITY: "memory.buffer",
        CLEARBOX_IMPL: "native/buffer",
        "clearbox.execution_id": execution_id,
        "clearbox.history_count": len(history),
    }


def trace_template(
    *,
    node_id: str,
    execution_id: str,
    inputs: dict[str, Any],
    config: dict[str, Any],
    outputs: dict[str, Any],
) -> dict[str, Any]:
    messages = outputs.get("messages") or []
    return {
        CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
        CLEARBOX_NODE_ID: node_id,
        CLEARBOX_CAPABILITY: "prompt.template",
        CLEARBOX_IMPL: "native/template",
        "clearbox.execution_id": execution_id,
        "clearbox.message_count": len(messages),
        "clearbox.has_system": bool(config.get("system")),
    }


def trace_chat(
    *,
    node_id: str,
    execution_id: str,
    inputs: dict[str, Any],
    config: dict[str, Any],
    outputs: dict[str, Any],
) -> dict[str, Any]:
    return {
        CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
        CLEARBOX_NODE_ID: node_id,
        CLEARBOX_CAPABILITY: "model.chat",
        CLEARBOX_IMPL: "native/chat",
        "clearbox.execution_id": execution_id,
        GEN_AI_OPERATION_NAME: "chat",
        GEN_AI_REQUEST_MODEL: str(config.get("model", "")),
        GEN_AI_REQUEST_TEMPERATURE: float(config.get("temperature", 0.0)),
    }


def trace_output_parser(
    *,
    node_id: str,
    execution_id: str,
    inputs: dict[str, Any],
    config: dict[str, Any],
    outputs: dict[str, Any],
) -> dict[str, Any]:
    return {
        CLEARBOX_SEMCONV_VERSION: SEMCONV_VERSION,
        CLEARBOX_NODE_ID: node_id,
        CLEARBOX_CAPABILITY: "prompt.output_parser",
        CLEARBOX_IMPL: "native/output_parser",
        "clearbox.execution_id": execution_id,
        "clearbox.parser_mode": str(config.get("mode", "text")),
    }
