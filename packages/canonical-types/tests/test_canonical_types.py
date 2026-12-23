"""Unit tests for canonical types, converters, OTel validation, and redaction (M1-03 / ARCH-3)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from clearbox_canonical_types import (
    CANONICAL_TYPE_NAMES,
    CLEARBOX_MODEL_MODE,
    CLEARBOX_OUTBOUND_CALLED,
    CLEARBOX_USAGE_STATUS,
    ERROR_TYPE,
    GEN_AI_OPERATION_NAME,
    GEN_AI_PROVIDER_NAME,
    GEN_AI_REQUEST_MODEL,
    GEN_AI_REQUEST_TEMPERATURE,
    GEN_AI_USAGE_INPUT_TOKENS,
    GEN_AI_USAGE_OUTPUT_TOKENS,
    PORT_COLORS,
    PORT_ICONS,
    CanonicalConverter,
    Document,
    DocumentList,
    Embedding,
    IdentityConverter,
    LossyConversionError,
    Message,
    MessageList,
    ResourceRef,
    State,
    ToolCall,
    ToolResult,
    assert_canonical_roundtrip,
    deserialize_canonical,
    diff_canonical_values,
    is_type_compatible,
    redact_text,
    redact_value,
    serialize_canonical,
    validate_gen_ai_event,
)


class _BrokenLossyConverter(CanonicalConverter):
    canonical_type = "Message"

    def to_native(self, value: dict[str, object]) -> dict[str, object]:
        return {"role": value["role"], "content": str(value["content"]).strip()}

    def from_native(self, value: dict[str, object]) -> dict[str, object]:
        return value


def test_all_canonical_types_have_port_metadata_and_roundtrip() -> None:
    samples = {
        "Text": "小明\n年假为 10 天。\n小明🧭 ",
        "JSON": {"中文": [1, True, None, 2.5], "empty": [], "nested": {"k": "v"}},
        "Message": Message(
            role="assistant",
            content="正在调用。",
            tool_calls=[ToolCall(id="call-1", name="multiply", arguments={"a": 7, "b": 6})],
            metadata={"source": {"doc": "D2"}},
        ),
        "MessageList": MessageList(
            items=[
                Message(role="system", content="只根据对话回答。"),
                Message(role="tool", content="42", tool_call_id="call-1", name="multiply"),
            ]
        ),
        "Document": Document(
            id="D2",
            content="年假为 10 天。",
            source="handbook.md",
            section="假期",
            page=1,
            score=0.8,
            score_metric="cosine",
            score_direction="higher_is_better",
            metadata={"tags": ["hr", "假期"]},
        ),
        "DocumentList": DocumentList(items=[]),
        "ToolCall": ToolCall(id="call-1", name="multiply", arguments={"a": 7, "b": 6}),
        "ToolResult": ToolResult(tool_call_id="call-1", name="multiply", content={"res": 42}),
        "Embedding": Embedding(vector=[0.8, 0.6], model="lesson-vec-v1", dimensions=2),
        "ResourceRef": ResourceRef(
            name="models/lesson-chat", kind="chat", profile="lesson-chat-v1"
        ),
        "State": State(scope="session", version=1, values={"messages": []}),
    }
    assert set(samples.keys()) == set(CANONICAL_TYPE_NAMES)
    for tname in CANONICAL_TYPE_NAMES:
        assert tname in PORT_COLORS
        assert tname in PORT_ICONS
        conv = IdentityConverter(tname)
        rt = assert_canonical_roundtrip(conv, samples[tname])
        obj = deserialize_canonical(tname, rt)
        assert serialize_canonical(tname, obj) == rt

    assert is_type_compatible("Message", "Message")
    assert not is_type_compatible("Message", "Text")


def test_lossy_and_invalid_canonical_values_rejected() -> None:
    # Trailing space stripped by broken converter must be caught!
    with pytest.raises(LossyConversionError):
        assert_canonical_roundtrip(
            _BrokenLossyConverter(),
            Message(role="user", content="小明🧭 "),
        )

    # Non-finite float rejected
    with pytest.raises(ValidationError):
        Embedding(vector=[float("nan"), 1.0], model="m", dimensions=2)
    with pytest.raises(ValidationError):
        Embedding(vector=[1.0], model="m", dimensions=2)
    with pytest.raises(ValidationError):
        Document(id="d", content="x", score=float("inf"))
    # role='tool' without tool_call_id rejected
    with pytest.raises(ValidationError):
        Message(role="tool", content="42")
    # non-str dict key rejected
    with pytest.raises(ValueError):
        serialize_canonical("JSON", {1: "bad"})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        serialize_canonical("UnknownType", "x")
    with pytest.raises(ValueError):
        deserialize_canonical("UnknownType", "x")
    with pytest.raises(TypeError):
        serialize_canonical("Text", 123)
    with pytest.raises(TypeError):
        deserialize_canonical("Text", 123)
    with pytest.raises(TypeError):
        serialize_canonical("MessageList", "nope")
    with pytest.raises(TypeError):
        deserialize_canonical("MessageList", "nope")
    with pytest.raises(TypeError):
        serialize_canonical("DocumentList", "nope")
    with pytest.raises(TypeError):
        deserialize_canonical("DocumentList", "nope")


def test_diff_distinguishes_bool_int_missing_and_order() -> None:
    assert diff_canonical_values({"a": 1}, {"a": True})
    assert diff_canonical_values({"a": 1}, {})
    assert diff_canonical_values({}, {"a": 1})
    assert diff_canonical_values([1, 2], [2, 1])
    assert diff_canonical_values([1], [1, 2])
    assert diff_canonical_values("a ", "a")


def test_otel_genai_validation_arch3() -> None:
    good = {
        GEN_AI_OPERATION_NAME: "chat",
        GEN_AI_PROVIDER_NAME: "clearbox.replay",
        GEN_AI_REQUEST_MODEL: "lesson-chat-v1",
        GEN_AI_REQUEST_TEMPERATURE: 0.0,
        GEN_AI_USAGE_INPUT_TOKENS: 24,
        GEN_AI_USAGE_OUTPUT_TOKENS: 5,
        CLEARBOX_USAGE_STATUS: "known",
        CLEARBOX_MODEL_MODE: "replay",
        CLEARBOX_OUTBOUND_CALLED: False,
    }
    assert validate_gen_ai_event(good) == []

    # Unknown usage must NOT fabricate 0
    bad_unknown = {
        **good,
        CLEARBOX_USAGE_STATUS: "unknown",
        GEN_AI_USAGE_INPUT_TOKENS: 0,
        CLEARBOX_OUTBOUND_CALLED: True,
    }
    errs = validate_gen_ai_event(bad_unknown, is_error=True)
    assert any("unknown" in e for e in errs)
    assert any("outbound_called" in e for e in errs)
    assert any(ERROR_TYPE in e for e in errs)


def test_redaction_strips_sensitive_keys_and_synthetic_secrets() -> None:
    secret = "cb_test_" + "secret_" + "AbCdEf123456"
    raw = {
        "api_key": secret,
        "safe_ref": "env:OPENAI_API_KEY",
        "api_key_ref": "secret:my_provider",
        "nested": {"msg": f"leaked {secret} in error"},
        "items": ["ok", f"Bearer {secret}"],
    }
    redacted = redact_value(raw, extra_literals=(secret,))
    assert secret not in str(redacted)
    assert redacted["api_key"] == "[REDACTED:api_key]"
    assert redacted["api_key_ref"] == "secret:my_provider"
    assert secret not in redact_text(f"err={secret}", extra_literals=(secret,))
