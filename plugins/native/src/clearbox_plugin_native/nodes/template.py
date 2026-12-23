"""Native prompt template node (teaching reference with exact provenance)."""

from __future__ import annotations

from typing import Annotated, Any

from clearbox_canonical_types import Message, MessageList
from clearbox_plugin_sdk import ConfigField, NodeContext, node


@node(
    id="native/template",
    capability="prompt.template",
    outputs={
        "messages": (
            "MessageList",
            "按系统提示、历史消息、本轮用户消息排序的完整消息列表。",
            "Full ordered message list (system, history, current user).",
        ),
        "current_user": (
            "Message",
            "仅包含本轮用户提问的消息对象，用于成功后提交会话记忆。",
            "Message object containing only the current user turn, used for atomic session commit.",
        ),
    },
    title_zh="提示模板",
    title_en="Prompt Template",
    beginner_desc_zh="把系统提示、历史消息和本轮用户问题按顺序组装成发给模型的完整消息列表，并记录每段文字的来源。",
    beginner_desc_en="Assembles the system prompt, history messages, and current user question in order into a model request while recording exact source provenance.",
    input_docs={
        "question": (
            "本轮用户输入的问题文本。",
            "The user question text for the current turn.",
        ),
        "history": (
            "可选的历史对话消息列表。",
            "Optional historical conversation messages.",
        ),
    },
)
def execute(
    question: str,
    history: MessageList | None = None,
    system: Annotated[
        str,
        ConfigField(
            description_zh="告诉模型应该遵守的系统指令。",
            description_en="System instruction guiding how the model should answer.",
            default="",
        ),
    ] = "",
    ctx: NodeContext | None = None,
) -> dict[str, Any]:
    """Assemble [system?, *history, current_user] and record side-channel provenance."""
    messages: list[dict[str, Any]] = []
    provenance: list[dict[str, Any]] = []
    exec_id = ctx.execution_id if ctx is not None else "exec-local"
    node_id = ctx.node_id if ctx is not None else "prompt"

    # 1. Optional system message
    if system:
        idx = len(messages)
        messages.append({"role": "system", "content": system})
        provenance.append(
            {
                "pointer": f"/messages/{idx}/content",
                "start": 0,
                "end": len(system),
                "source_kind": "system_prompt",
                "node_id": node_id,
                "execution_id": exec_id,
            }
        )

    # 2. Historical messages in exact original order
    history_items: list[Any]
    if history is None:
        history_items = []
    elif isinstance(history, MessageList):
        history_items = [m.model_dump(mode="json") for m in history.items]
    else:
        history_items = list(history)

    for raw_msg in history_items:
        msg = dict(raw_msg)
        idx = len(messages)
        messages.append(msg)
        content = msg.get("content", "")
        if isinstance(content, str):
            provenance.append(
                {
                    "pointer": f"/messages/{idx}/content",
                    "start": 0,
                    "end": len(content),
                    "source_kind": "history_message",
                    "node_id": node_id,
                    "execution_id": exec_id,
                }
            )

    # 3. Current user message (kept separate for clean atomic commit)
    current_user = Message(role="user", content=question).model_dump(mode="json")
    idx = len(messages)
    messages.append(dict(current_user))
    provenance.append(
        {
            "pointer": f"/messages/{idx}/content",
            "start": 0,
            "end": len(question),
            "source_kind": "user_input",
            "node_id": node_id,
            "execution_id": exec_id,
        }
    )

    if ctx is not None:
        ctx.emit_event(
            {
                "event_type": "provenance.recorded",
                "clearbox.node_id": node_id,
                "clearbox.execution_id": exec_id,
                "clearbox.source_map": provenance,
            }
        )

    return {"messages": messages, "current_user": current_user}
