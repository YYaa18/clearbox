# packages/canonical-types：规范类型

**职责**：定义跨框架传递的规范类型（`Message`、`MessageList`、`Document`、`DocumentList`、`ToolCall`、`ToolResult`、`Embedding`、`State`、`Text`、`JSON`、`ResourceRef`），每种类型对应的端口颜色，以及转换器往返测试的基类。

**建议**：用 JSON Schema 定义类型，再生成 Python 与 TypeScript 两端代码，保证前后端一致。

**规则**
- 每个插件的转换器都必须通过本包提供的往返测试：规范 → 框架 → 规范，数据无损（验收用例 M1-03）

**里程碑**：M1 定义与原生往返 · M3 文档和向量 · M5 跨框架与资源迁移
