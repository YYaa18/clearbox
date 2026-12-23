# apps/web：前端

**职责**：画布（拖拽、连线、类型着色、积木展开）、由 JSON Schema 自动生成的配置表单、课程引擎界面、透明面板（追踪时间线、Prompt 透视、X 光模式、成本）、代码视图。

**边界**
- 只通过 HTTP / WebSocket 与 `apps/server` 通信
- 画布状态只用 Agent IR 表达（ARCH-1）
- 不依赖任何 Agent 框架
- 所有界面文案走 i18n，中英双语

**里程碑**：M2 画布 · M3 透明面板 · M5 课程界面 · M6 代码视图

**技术栈**：见 [MVP 方案第 5 节](../../docs/product/mvp-plan.md#5-简化版技术架构本地优先)
