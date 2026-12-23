"""Native conversation buffer memory node (teaching reference)."""

from __future__ import annotations

from typing import Any

from clearbox_canonical_types import MessageList
from clearbox_plugin_sdk import NodeContext, node


@node(
    id="native/buffer",
    capability="memory.buffer",
    outputs={
        "history": (
            "MessageList",
            "按原始顺序输出的对话历史消息列表。",
            "Conversation history messages emitted in their original order.",
        )
    },
    title_zh="对话缓冲记忆",
    title_en="Conversation Buffer Memory",
    beginner_desc_zh="读取当前会话里保存的历史消息，并原样传给提示模板，让模型“记得”前面说过的话。",
    beginner_desc_en="Reads historical messages from the current session state and passes them to the prompt template so the model remembers earlier turns.",
    input_docs={
        "history": (
            "从会话状态读取的历史消息列表；新会话默认为空列表。",
            "Historical messages read from session state; defaults to an empty list for a new session.",
        )
    },
)
def execute(
    history: MessageList | None = None,
    ctx: NodeContext | None = None,
) -> dict[str, Any]:
    """Return a shallow copy of conversation history without mutating shared state."""
    if history is None:
        return {"history": []}
    if isinstance(history, MessageList):
        items = [m.model_dump(mode="json") for m in history.items]
    else:
        items = [dict(m) for m in history]
    return {"history": items}
