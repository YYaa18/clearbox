"""Native chat model node calling the Clearbox model gateway (teaching reference)."""

from __future__ import annotations

from typing import Annotated, Any

from clearbox_canonical_types import Message, MessageList
from clearbox_plugin_sdk import ConfigField, NodeContext, node


def _strip_empty_message_fields(msg: dict[str, Any]) -> dict[str, Any]:
    """Build clean wire message preserving role, content, and non-empty tool fields."""
    wire: dict[str, Any] = {"role": msg["role"], "content": msg.get("content", "")}
    if msg.get("tool_calls"):
        wire["tool_calls"] = msg["tool_calls"]
    if msg.get("tool_call_id"):
        wire["tool_call_id"] = msg["tool_call_id"]
    if msg.get("name"):
        wire["name"] = msg["name"]
    return wire


@node(
    id="native/chat",
    capability="model.chat",
    outputs={
        "reply": (
            "Message",
            "模型返回的助手回复消息。",
            "Assistant reply message returned by the model.",
        )
    },
    title_zh="对话模型",
    title_en="Chat Model",
    beginner_desc_zh="将组装好的消息列表发送给模型网关，并返回助手的回复消息。回放模式下不会调用真实模型或联网。",
    beginner_desc_en="Sends the assembled message list through the model gateway and returns the assistant reply. Replay mode makes zero outbound calls.",
    input_docs={
        "messages": (
            "即将发送给模型的完整有序消息列表。",
            "Complete ordered list of messages to send to the model.",
        )
    },
)
def execute(
    messages: MessageList,
    model: Annotated[
        str,
        ConfigField(
            description_zh="模型资源引用名或模型版本标识。",
            description_en="Model resource reference or version identifier.",
            required_reason_zh="必须明确指定使用哪个模型版本。",
            required_reason_en="A concrete model reference or version is required.",
            min_length=1,
        ),
    ],
    temperature: Annotated[
        float,
        ConfigField(
            description_zh="控制输出随机性的采样温度，0 表示最确定。",
            description_en="Sampling temperature controlling randomness; 0 is most deterministic.",
            default=0.0,
            minimum=0.0,
            maximum=2.0,
        ),
    ] = 0.0,
    max_tokens: Annotated[
        int | None,
        ConfigField(
            description_zh="模型单次生成的最大 Token 上限；不填时使用供应方默认值且不写入请求体。",
            description_en="Optional maximum tokens to generate; omitted from request when unset.",
            default=None,
            minimum=1,
        ),
    ] = None,
    ctx: NodeContext | None = None,
) -> dict[str, Any]:
    """Send normalized messages through the model gateway reverse RPC."""
    if ctx is None:
        raise RuntimeError("native/chat requires a NodeContext connected to the model gateway.")

    if isinstance(messages, MessageList):
        raw_list = [m.model_dump(mode="json") for m in messages.items]
    else:
        raw_list = [dict(m) for m in messages]

    wire_messages = [_strip_empty_message_fields(m) for m in raw_list]
    response = ctx.call_model_chat(
        model=model,
        messages=wire_messages,
        temperature=float(temperature),
        tools=[],
        max_tokens=int(max_tokens) if max_tokens is not None else None,
    )
    reply_raw = response.get("message")
    if not isinstance(reply_raw, dict):
        raise ValueError(f"Invalid gateway response: missing 'message' object (got {reply_raw!r})")
    reply = Message.model_validate(reply_raw).model_dump(mode="json")
    return {"reply": reply}
