# 规范类型说明（`packages/canonical-types`）

规范类型是引擎、插件 SDK 与独立 Worker 之间跨进程传输的统一数据结构，避免框架私有对象泄漏到核心层（`ARCH-4` / `ARCH-5`）。

## 已交付类型

| 类型 | 用途 | 关键约束 |
|---|---|---|
| `Text` | 字符串 | UTF-8 原文保留，不做 trim 或换行归一化 |
| `JSON` | 任意 JSON 值 | 禁止 `NaN`/`Infinity` 与非字符串字典键 |
| `Message` | 对话消息 | `role`、`content`、`tool_calls`、`tool_call_id`、`name`、`metadata`；`role=tool` 必填 `tool_call_id` |
| `MessageList` | 有序消息列表 | 严格保序 |
| `Document` | 文档片段 | `id`、`content`、来源/段落/页码、得分与度量方向、`metadata` |
| `DocumentList` | 有序文档列表 | 严格保序 |
| `ToolCall` | 工具调用请求 | 必填 `id`、`name`、`arguments`、`metadata` |
| `ToolResult` | 工具执行结果 | 必填 `tool_call_id`、`name`、`content`、`is_error` |
| `Embedding` | 向量 | `vector`、`model`、`dimensions` 一致且有限浮点 |
| `ResourceRef` | 可移植资源引用 | 仅含名称、版本、profile、摘要，不含进程内句柄 |
| `State` | 状态快照 | `scope`（`run`/`session`）、`version`、`values` |

每种类型在 `PORT_COLORS` / `PORT_ICONS` 中均有固定端口视觉标识。

## 转换器与往返保证

每个插件须实现 `CanonicalConverter`（`to_native` / `from_native`）。SDK 契约测试通过 `assert_canonical_roundtrip` 在中文、Unicode 表情、尾空格、空列表、嵌套元数据与 `tool_call_id` 样本上执行 `规范 → 原生 → 规范` 严格字段比对，任何隐式裁剪或字段丢失都会触发 `LossyConversionError`。
