"""Native teaching converters: lossless canonical <-> plain Python structures."""

from __future__ import annotations

from typing import Any

from clearbox_canonical_types import (
    CanonicalConverter,
    Document,
    DocumentList,
    LossyConversionError,
    Message,
    MessageList,
    ResourceRef,
    ToolCall,
    ToolResult,
    deserialize_canonical,
    serialize_canonical,
)


class PlainDictConverter(CanonicalConverter):
    """Converts canonical models to simple Python dicts/lists for readable teaching code."""

    def __init__(self, canonical_type: str) -> None:
        self.canonical_type = canonical_type

    def to_native(self, value: Any) -> Any:
        # Validate against canonical schema first, then return plain JSON-safe Python values.
        validated = serialize_canonical(self.canonical_type, value)
        if self.canonical_type == "MessageList":
            return [dict(item) for item in validated]
        if self.canonical_type == "DocumentList":
            return [dict(item) for item in validated]
        if self.canonical_type == "Message":
            return dict(validated)
        if self.canonical_type == "Document":
            return dict(validated)
        if self.canonical_type == "ToolCall":
            return dict(validated)
        if self.canonical_type == "ToolResult":
            return dict(validated)
        if self.canonical_type == "ResourceRef":
            return dict(validated)
        return validated

    def from_native(self, value: Any) -> Any:
        try:
            obj = deserialize_canonical(self.canonical_type, value)
            if isinstance(
                obj,
                (Message, MessageList, Document, DocumentList, ToolCall, ToolResult, ResourceRef),
            ):
                return serialize_canonical(self.canonical_type, obj)
            return serialize_canonical(self.canonical_type, obj)
        except Exception as exc:
            raise LossyConversionError(
                f"Cannot convert native value back to {self.canonical_type}: {exc}"
            ) from exc


CONVERTERS: dict[str, CanonicalConverter] = {
    "Text": PlainDictConverter("Text"),
    "JSON": PlainDictConverter("JSON"),
    "Message": PlainDictConverter("Message"),
    "MessageList": PlainDictConverter("MessageList"),
    "Document": PlainDictConverter("Document"),
    "DocumentList": PlainDictConverter("DocumentList"),
    "ToolCall": PlainDictConverter("ToolCall"),
    "ToolResult": PlainDictConverter("ToolResult"),
    "ResourceRef": PlainDictConverter("ResourceRef"),
}
