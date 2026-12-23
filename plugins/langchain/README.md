# plugins/langchain：LangChain 插件

**职责**：把 LangChain 的模型接入、提示模板、记忆、文档加载与切分、检索、工具、Agent 构造器封装为 Clearbox 节点。

**规则**
- LangChain 只允许在本目录内 import（ARCH-4）
- 独立的 `pyproject.toml`，锁定依赖版本，运行在独立 Worker 中（ARCH-5）
- 实现完整的五项插件契约，并通过契约测试（ARCH-2）
- 框架自动注入到 Prompt 中的内容（如工具说明）要在追踪中单独标注，供 Prompt 透视展示（验收用例 M3-03、M5-13）

**节点清单**：见 [MVP 方案第 4 节](../../docs/product/mvp-plan.md#4-首批插件与节点清单)

**里程碑**：M5 真实框架、环境隔离、资源迁移与混合导出 · M6 发行复验
