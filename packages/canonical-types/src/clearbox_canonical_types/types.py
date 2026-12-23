"""Canonical data types shared across Clearbox engine, SDK, and plugin Workers."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CanonicalTypeName = Literal[
    "Text",
    "JSON",
    "Message",
    "MessageList",
    "Document",
    "DocumentList",
    "ToolCall",
    "ToolResult",
    "Embedding",
    "State",
    "ResourceRef",
]

CANONICAL_TYPE_NAMES: tuple[str, ...] = (
    "Text",
    "JSON",
    "Message",
    "MessageList",
    "Document",
    "DocumentList",
    "ToolCall",
    "ToolResult",
    "Embedding",
    "State",
    "ResourceRef",
)

PORT_COLORS: dict[str, str] = {
    "Text": "#0ea5e9",
    "JSON": "#64748b",
    "Message": "#8b5cf6",
    "MessageList": "#6d28d9",
    "Document": "#10b981",
    "DocumentList": "#059669",
    "ToolCall": "#f59e0b",
    "ToolResult": "#d97706",
    "Embedding": "#ec4899",
    "State": "#14b8a6",
    "ResourceRef": "#6366f1",
}

PORT_ICONS: dict[str, str] = {
    "Text": "type",
    "JSON": "braces",
    "Message": "message-square",
    "MessageList": "messages-square",
    "Document": "file-text",
    "DocumentList": "files",
    "ToolCall": "wrench",
    "ToolResult": "check-square",
    "Embedding": "binary",
    "State": "database",
    "ResourceRef": "package",
}


def _check_json_safe(value: Any, path: str = "$") -> None:
    """Reject non-lossless or non-JSON values (e.g., NaN, Infinity, objects)."""
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"{path}: non-finite float {value!r} cannot be serialized losslessly")
        return
    if isinstance(value, list):
        for idx, item in enumerate(value):
            _check_json_safe(item, f"{path}[{idx}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(
                    f"{path}: metadata/JSON dict keys must be str, got {type(key).__name__}"
                )
            _check_json_safe(item, f"{path}.{key}")
        return
    raise ValueError(f"{path}: unsupported non-JSON value of type {type(value).__name__}")


class _CanonicalModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False, frozen=False)


class ToolCall(_CanonicalModel):
    """Structured tool invocation requested by a model."""

    id: str = Field(..., min_length=1, description="Stable tool call correlation ID")
    name: str = Field(..., min_length=1, description="Tool name")
    arguments: dict[str, Any] = Field(
        default_factory=dict, description="JSON-serializable arguments"
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Optional metadata")

    @field_validator("arguments", "metadata")
    @classmethod
    def _validate_json_dict(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json_safe(value)
        return value


class ToolResult(_CanonicalModel):
    """Result produced by executing a tool call."""

    tool_call_id: str = Field(..., min_length=1, description="Matching ToolCall.id")
    name: str = Field(..., min_length=1, description="Tool name")
    content: Any = Field(..., description="JSON-serializable tool output or error payload")
    is_error: bool = Field(default=False, description="Whether execution ended in error")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Optional metadata")

    @field_validator("content", "metadata")
    @classmethod
    def _validate_json(cls, value: Any) -> Any:
        _check_json_safe(value)
        return value


class Message(_CanonicalModel):
    """Canonical conversation message."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[dict[str, Any]] = Field(default="")
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = Field(default=None)
    name: str | None = Field(default=None)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("content")
    @classmethod
    def _validate_content(cls, value: str | list[dict[str, Any]]) -> str | list[dict[str, Any]]:
        if isinstance(value, list):
            _check_json_safe(value)
        return value

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json_safe(value)
        return value

    @model_validator(mode="after")
    def _check_tool_role(self) -> Message:
        if self.role == "tool" and not self.tool_call_id:
            raise ValueError("role='tool' requires a non-empty tool_call_id")
        return self


class MessageList(_CanonicalModel):
    """Ordered list of canonical messages."""

    items: list[Message] = Field(default_factory=list)


class Document(_CanonicalModel):
    """Canonical document chunk with provenance and optional retrieval score."""

    id: str = Field(..., min_length=1)
    content: str
    source: str | None = Field(default=None)
    section: str | None = Field(default=None)
    page: int | None = Field(default=None, ge=1)
    score: float | None = Field(default=None)
    score_metric: str | None = Field(default=None)
    score_direction: Literal["higher_is_better", "lower_is_better"] | None = Field(default=None)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json_safe(value)
        return value

    @model_validator(mode="after")
    def _check_score(self) -> Document:
        if self.score is not None and (math.isnan(self.score) or math.isinf(self.score)):
            raise ValueError("Document.score must be finite")
        return self


class DocumentList(_CanonicalModel):
    """Ordered list of canonical documents."""

    items: list[Document] = Field(default_factory=list)


class Embedding(_CanonicalModel):
    """Vector embedding carrying model version and explicit dimensions."""

    vector: list[float]
    model: str = Field(..., min_length=1)
    dimensions: int = Field(..., ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("vector")
    @classmethod
    def _validate_vector(cls, value: list[float]) -> list[float]:
        for idx, item in enumerate(value):
            if math.isnan(item) or math.isinf(item):
                raise ValueError(f"vector[{idx}]: non-finite float {item!r} is forbidden")
        return value

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json_safe(value)
        return value

    @model_validator(mode="after")
    def _check_dimensions(self) -> Embedding:
        if len(self.vector) != self.dimensions:
            raise ValueError(
                f"Embedding dimensions mismatch: declared {self.dimensions}, got {len(self.vector)}"
            )
        return self


class ResourceRef(_CanonicalModel):
    """Portable cross-process resource reference (never holds in-memory handles)."""

    name: str = Field(..., min_length=1)
    kind: str = Field(..., min_length=1)
    version: str = Field(default="1")
    profile: str | None = Field(default=None)
    digest: str | None = Field(default=None)
    compatibility: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("compatibility", "metadata")
    @classmethod
    def _validate_json_dict(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json_safe(value)
        return value


class State(_CanonicalModel):
    """Snapshot of run or session state."""

    scope: Literal["run", "session"] = "session"
    version: int = Field(default=0, ge=0)
    values: dict[str, Any] = Field(default_factory=dict)

    @field_validator("values")
    @classmethod
    def _validate_values(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json_safe(value)
        return value


def is_type_compatible(source_type: str, target_type: str) -> bool:
    """Strict canonical port compatibility check (no silent lossy coercion)."""
    return source_type == target_type


def serialize_canonical(type_name: str, value: Any) -> Any:
    """Validate and convert a canonical value into strict JSON-compatible data."""
    if type_name == "Text":
        if not isinstance(value, str):
            raise TypeError(f"Expected str for Text, got {type(value).__name__}")
        return value
    if type_name == "JSON":
        _check_json_safe(value)
        return value
    if type_name == "Message":
        obj = value if isinstance(value, Message) else Message.model_validate(value)
        return obj.model_dump(mode="json")
    if type_name == "MessageList":
        if isinstance(value, MessageList):
            return [m.model_dump(mode="json") for m in value.items]
        if isinstance(value, list):
            return [
                (m if isinstance(m, Message) else Message.model_validate(m)).model_dump(mode="json")
                for m in value
            ]
        raise TypeError(f"Expected list or MessageList, got {type(value).__name__}")
    if type_name == "Document":
        obj_d = value if isinstance(value, Document) else Document.model_validate(value)
        return obj_d.model_dump(mode="json")
    if type_name == "DocumentList":
        if isinstance(value, DocumentList):
            return [d.model_dump(mode="json") for d in value.items]
        if isinstance(value, list):
            return [
                (d if isinstance(d, Document) else Document.model_validate(d)).model_dump(
                    mode="json"
                )
                for d in value
            ]
        raise TypeError(f"Expected list or DocumentList, got {type(value).__name__}")
    if type_name == "ToolCall":
        return (
            value if isinstance(value, ToolCall) else ToolCall.model_validate(value)
        ).model_dump(mode="json")
    if type_name == "ToolResult":
        return (
            value if isinstance(value, ToolResult) else ToolResult.model_validate(value)
        ).model_dump(mode="json")
    if type_name == "Embedding":
        return (
            value if isinstance(value, Embedding) else Embedding.model_validate(value)
        ).model_dump(mode="json")
    if type_name == "ResourceRef":
        return (
            value if isinstance(value, ResourceRef) else ResourceRef.model_validate(value)
        ).model_dump(mode="json")
    if type_name == "State":
        return (value if isinstance(value, State) else State.model_validate(value)).model_dump(
            mode="json"
        )
    raise ValueError(f"Unknown canonical type: {type_name!r}")


def deserialize_canonical(type_name: str, data: Any) -> Any:
    """Validate and construct a typed canonical object from JSON-compatible data."""
    if type_name == "Text":
        if not isinstance(data, str):
            raise TypeError(f"Expected str for Text, got {type(data).__name__}")
        return data
    if type_name == "JSON":
        _check_json_safe(data)
        return data
    if type_name == "Message":
        return Message.model_validate(data)
    if type_name == "MessageList":
        if isinstance(data, MessageList):
            return data
        if not isinstance(data, list):
            raise TypeError(f"Expected list for MessageList, got {type(data).__name__}")
        return MessageList(items=[Message.model_validate(item) for item in data])
    if type_name == "Document":
        return Document.model_validate(data)
    if type_name == "DocumentList":
        if isinstance(data, DocumentList):
            return data
        if not isinstance(data, list):
            raise TypeError(f"Expected list for DocumentList, got {type(data).__name__}")
        return DocumentList(items=[Document.model_validate(item) for item in data])
    if type_name == "ToolCall":
        return ToolCall.model_validate(data)
    if type_name == "ToolResult":
        return ToolResult.model_validate(data)
    if type_name == "Embedding":
        return Embedding.model_validate(data)
    if type_name == "ResourceRef":
        return ResourceRef.model_validate(data)
    if type_name == "State":
        return State.model_validate(data)
    raise ValueError(f"Unknown canonical type: {type_name!r}")
