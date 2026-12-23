"""@clearbox.node decorator: derive port definitions and config JSON Schema from type hints."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, get_args, get_origin, get_type_hints

from clearbox_canonical_types import (
    CANONICAL_TYPE_NAMES,
    Document,
    DocumentList,
    Embedding,
    Message,
    MessageList,
    ResourceRef,
    State,
    ToolCall,
    ToolResult,
)

TYPE_TO_CANONICAL: dict[Any, str] = {
    str: "Text",
    Message: "Message",
    MessageList: "MessageList",
    Document: "Document",
    DocumentList: "DocumentList",
    ToolCall: "ToolCall",
    ToolResult: "ToolResult",
    Embedding: "Embedding",
    State: "State",
    ResourceRef: "ResourceRef",
    dict: "JSON",
}


class InvalidNodeSignatureError(TypeError):
    """Raised when a @clearbox.node function signature cannot form a valid contract."""


@dataclass(frozen=True)
class ConfigField:
    """Metadata attached to a config parameter via typing.Annotated."""

    description_zh: str
    description_en: str
    default: Any = inspect.Parameter.empty
    required_reason_zh: str | None = None
    required_reason_en: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    enum: tuple[Any, ...] | None = None
    min_length: int | None = None

    def is_required(self) -> bool:
        return self.default is inspect.Parameter.empty

    def to_json_schema(self, py_type: Any) -> dict[str, Any]:
        schema: dict[str, Any] = {}
        origin = get_origin(py_type)
        if py_type is str:
            schema["type"] = "string"
        elif py_type is bool:
            schema["type"] = "boolean"
        elif py_type is int:
            schema["type"] = "integer"
        elif py_type is float:
            schema["type"] = "number"
        elif py_type is dict or origin is dict:
            schema["type"] = "object"
        elif py_type is list or origin is list:
            schema["type"] = "array"
        else:
            schema["type"] = "object"
        if self.minimum is not None:
            schema["minimum"] = self.minimum
        if self.maximum is not None:
            schema["maximum"] = self.maximum
        if self.min_length is not None:
            schema["minLength"] = self.min_length
        if self.enum is not None:
            schema["enum"] = list(self.enum)
        if not self.is_required():
            schema["default"] = self.default
        schema["description"] = self.description_zh
        schema["x-clearbox-description"] = {
            "zh": self.description_zh,
            "en": self.description_en,
        }
        if self.is_required() and self.required_reason_zh:
            schema["x-clearbox-required-reason"] = {
                "zh": self.required_reason_zh,
                "en": self.required_reason_en or self.required_reason_zh,
            }
        return schema


@dataclass(frozen=True)
class PortDefinition:
    name: str
    canonical_type: str
    required: bool = True
    description_zh: str = ""
    description_en: str = ""


@dataclass(frozen=True)
class NodeDefinition:
    node_id: str
    capability: str
    title_zh: str
    title_en: str
    beginner_desc_zh: str
    beginner_desc_en: str
    inputs: dict[str, PortDefinition]
    outputs: dict[str, PortDefinition]
    config_schema: dict[str, Any]
    config_fields: dict[str, ConfigField]
    fn: Callable[..., Any] = field(repr=False)


class NodeContext:
    """Controlled execution context passed to a node executor inside a Worker."""

    def __init__(
        self,
        *,
        node_id: str,
        execution_id: str,
        run_id: str,
        attempt: int = 1,
        gateway_chat: Callable[..., dict[str, Any]] | None = None,
        emit_trace: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.node_id = node_id
        self.execution_id = execution_id
        self.run_id = run_id
        self.attempt = attempt
        self._gateway_chat = gateway_chat
        self._emit_trace = emit_trace

    def call_model_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.0,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        provenance: list[dict[str, Any]] | None = None,
        logical_node: str | None = None,
        turn: int = 1,
        call_index: int = 0,
    ) -> dict[str, Any]:
        if self._gateway_chat is None:
            raise RuntimeError("Model gateway callback is unavailable in this NodeContext.")
        payload: dict[str, Any] = {
            "logical_node": logical_node or self.node_id,
            "node_id": self.node_id,
            "execution_id": self.execution_id,
            "turn": turn,
            "call_index": call_index,
            "request": {
                "model": model,
                "temperature": temperature,
                "messages": messages,
                "tools": tools if tools is not None else [],
            },
            "provenance": provenance or [],
        }
        if max_tokens is not None:
            payload["request"]["max_tokens"] = max_tokens
        return self._gateway_chat(payload)

    def emit_event(self, event: dict[str, Any]) -> None:
        if self._emit_trace is not None:
            self._emit_trace(event)


def _extract_canonical_type(annotation: Any, param_name: str) -> str:
    if isinstance(annotation, str) and annotation in CANONICAL_TYPE_NAMES:
        return annotation
    if annotation in TYPE_TO_CANONICAL:
        return TYPE_TO_CANONICAL[annotation]
    origin = get_origin(annotation)
    if origin is list:
        args = get_args(annotation)
        if args and args[0] is Message:
            return "MessageList"
        if args and args[0] is Document:
            return "DocumentList"
    if annotation is Any:
        return "JSON"
    raise InvalidNodeSignatureError(
        f"Parameter {param_name!r} has unsupported annotation {annotation!r}; "
        f"use a canonical type ({', '.join(CANONICAL_TYPE_NAMES)}) or ConfigField."
    )


def _unwrap_optional(annotation: Any) -> tuple[Any, bool]:
    origin = get_origin(annotation)
    if origin is type(None):
        return annotation, True
    args = get_args(annotation)
    if origin is not None and type(None) in args:
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0], True
    return annotation, False


def _is_context_annotation(annotation: Any) -> bool:
    return annotation is NodeContext


def node(
    *,
    id: str,
    capability: str,
    outputs: dict[str, tuple[str, str, str] | str],
    title_zh: str,
    title_en: str,
    beginner_desc_zh: str,
    beginner_desc_en: str,
    input_docs: dict[str, tuple[str, str]] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare a Clearbox node from a typed Python function.

    Args:
        id: Node implementation id, e.g. ``"native/template"``.
        capability: Capability primitive id, e.g. ``"prompt.template"``.
        outputs: Mapping of output port name -> canonical type or ``(type, desc_zh, desc_en)``.
        title_zh/title_en: Bilingual display titles (DOD-03).
        beginner_desc_zh/beginner_desc_en: Beginner-friendly descriptions (DOD-03).
        input_docs: Optional mapping of input port name -> ``(desc_zh, desc_en)``.
    """
    if not outputs:
        raise InvalidNodeSignatureError(f"Node {id!r} must declare at least one output port.")

    parsed_outputs: dict[str, PortDefinition] = {}
    for port_name, spec in outputs.items():
        if isinstance(spec, str):
            ctype, dzh, den = spec, "", ""
        else:
            ctype, dzh, den = spec
        if ctype not in CANONICAL_TYPE_NAMES:
            raise InvalidNodeSignatureError(
                f"Output port {port_name!r} of node {id!r} uses unknown canonical type {ctype!r}."
            )
        parsed_outputs[port_name] = PortDefinition(
            name=port_name,
            canonical_type=ctype,
            required=True,
            description_zh=dzh,
            description_en=den,
        )

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        if not callable(fn):
            raise InvalidNodeSignatureError("Decorated object must be callable.")
        sig = inspect.signature(fn)
        try:
            hints = get_type_hints(fn, include_extras=True)
        except Exception as exc:
            raise InvalidNodeSignatureError(
                f"Failed to resolve type hints for {fn.__name__!r}: {exc}"
            ) from exc

        if "return" not in hints:
            raise InvalidNodeSignatureError(
                f"Node function {fn.__name__!r} must declare a return type annotation."
            )

        inputs: dict[str, PortDefinition] = {}
        config_props: dict[str, dict[str, Any]] = {}
        config_required: list[str] = []
        config_fields: dict[str, ConfigField] = {}
        docs = input_docs or {}

        for param_name, param in sig.parameters.items():
            if param.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                raise InvalidNodeSignatureError(
                    f"Node function {fn.__name__!r} cannot use *{param_name} or **{param_name}."
                )
            if param_name not in hints:
                raise InvalidNodeSignatureError(
                    f"Parameter {param_name!r} of node {fn.__name__!r} is missing a type annotation."
                )
            ann = hints[param_name]
            if _is_context_annotation(ann) or param_name == "ctx":
                continue

            if get_origin(ann) is Annotated:
                base_type, *meta = get_args(ann)
                cfg = next((m for m in meta if isinstance(m, ConfigField)), None)
                if cfg is not None:
                    default_val = cfg.default
                    if (
                        default_val is inspect.Parameter.empty
                        and param.default is not inspect.Parameter.empty
                    ):
                        default_val = param.default
                    effective = ConfigField(
                        description_zh=cfg.description_zh,
                        description_en=cfg.description_en,
                        default=default_val,
                        required_reason_zh=cfg.required_reason_zh,
                        required_reason_en=cfg.required_reason_en,
                        minimum=cfg.minimum,
                        maximum=cfg.maximum,
                        enum=cfg.enum,
                        min_length=cfg.min_length,
                    )
                    config_fields[param_name] = effective
                    config_props[param_name] = effective.to_json_schema(base_type)
                    if effective.is_required():
                        config_required.append(param_name)
                    continue
                ann = base_type

            unwrapped, is_optional = _unwrap_optional(ann)
            canonical_type = _extract_canonical_type(unwrapped, param_name)
            has_default = param.default is not inspect.Parameter.empty
            dzh, den = docs.get(param_name, ("", ""))
            inputs[param_name] = PortDefinition(
                name=param_name,
                canonical_type=canonical_type,
                required=not (is_optional or has_default),
                description_zh=dzh,
                description_en=den,
            )

        config_schema: dict[str, Any] = {
            "type": "object",
            "properties": config_props,
            "additionalProperties": False,
        }
        if config_required:
            config_schema["required"] = config_required

        defn = NodeDefinition(
            node_id=id,
            capability=capability,
            title_zh=title_zh,
            title_en=title_en,
            beginner_desc_zh=beginner_desc_zh,
            beginner_desc_en=beginner_desc_en,
            inputs=inputs,
            outputs=parsed_outputs,
            config_schema=config_schema,
            config_fields=config_fields,
            fn=fn,
        )
        fn.__clearbox_node__ = defn  # type: ignore[attr-defined]
        return fn

    return decorator
