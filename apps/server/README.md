# apps/server：后端

**职责**：图编译（Agent IR → 执行计划）、编排引擎（路由、有界循环、预算、运行与会话状态）、Worker 生命周期管理、模型网关（回放 / Ollama / OpenAI 兼容）、课程服务、追踪存储、基于同一执行计划的代码导出、`clearbox` 命令行入口。

**边界**
- 不 import 任何 Agent 框架（ARCH-4），框架能力一律通过 Worker 调用
- 与 Worker 通过 JSON-RPC over stdio 通信，传递规范类型（ARCH-5）
- 默认只监听 `127.0.0.1`
- 密钥只从本地密钥存储读取，写入追踪前脱敏

**里程碑**：M1 ~ M6 全程

**技术栈**：见 [MVP 方案第 5 节](../../docs/product/mvp-plan.md#5-简化版技术架构本地优先)
