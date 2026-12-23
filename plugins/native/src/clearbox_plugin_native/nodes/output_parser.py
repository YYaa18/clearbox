"""Native output parser node (teaching reference)."""

from __future__ import annotations

import json
from typing import Annotated, Any

from clearbox_canonical_types import Message
from clearbox_plugin_sdk import ConfigField, NodeContext, node


@node(
    id="native/output_parser",
    capability="prompt.output_parser",
    outputs={
        "text": (
            "Text",
            "提取后的纯文本内容。",
            "Extracted plain text content.",
        ),
        "data": (
            "JSON",
            "解析后的结构化 JSON 对象；文本模式下返回包装文本对象。",
            "Parsed structured JSON payload; in text mode wraps the extracted text.",
        ),
    },
    title_zh="输出解析",
    title_en="Output Parser",
    beginner_desc_zh="从模型回复消息中提取纯文本，并在指定 JSON 模式时严格解析结构化数据，解析失败会诚实报错。",
    beginner_desc_en="Extracts plain text from a model reply message and strictly parses JSON when requested, failing honestly on invalid JSON.",
    input_docs={
        "message": (
            "需要解析的模型回复消息。",
            "Model reply message to parse.",
        )
    },
)
def execute(
    message: Message,
    mode: Annotated[
        str,
        ConfigField(
            description_zh="解析模式：text 提取文本，json 严格按 JSON 解析。",
            description_en="Parsing mode: 'text' extracts plain text, 'json' parses strict JSON.",
            default="text",
            enum=("text", "json"),
        ),
    ] = "text",
    ctx: NodeContext | None = None,
) -> dict[str, Any]:
    """Extract text or strictly parse JSON from an assistant message."""
    msg = message.model_dump(mode="json") if isinstance(message, Message) else dict(message)
    content = msg.get("content", "")
    if isinstance(content, str):
        text = content
    else:
        text = "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )

    if mode == "json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"OutputParser failed to parse JSON: {exc}") from exc
        return {"text": text, "data": parsed}
    if mode == "text":
        return {"text": text, "data": {"text": text}}
    raise ValueError(f"Unsupported output parser mode: {mode!r}")
