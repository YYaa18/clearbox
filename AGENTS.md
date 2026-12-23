# AGENTS.md

Clearbox（明盒）是一个开源、可视化、透明、跨框架的 Agent 构建平台。当前阶段：**教学版 MVP（v0.1）**，由开发团队实现、验收方按验收标准分里程碑验收。

## 事实来源

动手前先读和任务相关的文档。文档和代码不一致时，以文档为准，并在 PR 或 Issue 里指出来。

- **范围**、里程碑、技术选型 → [docs/product/mvp-plan.md](docs/product/mvp-plan.md)
- **验收**用例、架构硬约束、完成定义 → [docs/acceptance/acceptance-criteria.md](docs/acceptance/acceptance-criteria.md)。每个任务都要对应到用例编号（如 `M3-08`）
- 长期**愿景**、Agent IR 与插件契约设计 → [docs/product/vision.md](docs/product/vision.md)
- **术语** → [GLOSSARY.md](GLOSSARY.md)。代码命名、注释、UI 文案都使用其中的规范术语
- 已定的**架构决策** → [docs/adr/](docs/adr/)。推翻或新增决策前先读
- 某个目录负责什么、能依赖什么 → 该目录的 `README.md`

## 架构硬约束

违反任意一条，里程碑直接判为不通过。验收方法见验收标准第 3 节。

1. **ARCH-1**：画布状态就是 Agent IR。画布只是编辑器，IR 之外不存在隐藏状态。
2. **ARCH-2**：每个插件都实现五项契约：节点定义、执行器、类型转换器、追踪映射、代码生成模板。
3. **ARCH-3**：追踪事件的字段名遵循 OpenTelemetry GenAI 语义规范。
4. **ARCH-4**：框架代码（LangChain、LlamaIndex 等）只在 `plugins/<framework>/` 里 import；`apps/` 和 `packages/` 只依赖规范类型和插件 SDK。
5. **ARCH-5**：每个框架 Worker 运行在独立进程和独立虚拟环境里。

## 范围纪律

- 只实现 MVP 方案第 2 节"做"这一列的内容。属于"推迟"列的需求，开 Issue 并打上 `post-mvp` 标签。
- 遇到难以回退的取舍（架构形态、带锁定的技术选型、模块边界），按 [docs/adr/README.md](docs/adr/README.md) 新增一份 ADR，和代码放在同一个 PR 里。
- Agent IR Schema 的不兼容变更需要：升级 `apiVersion`、提供迁移脚本、新增 ADR。

## 约定

- **提交**：使用 Conventional Commits，scope 用目录名，例如 `feat(plugins/langchain): add RecursiveCharacterSplitter`。
- **PR**：填写 PR 模板，列出关联的验收用例编号。
- **Tag**：里程碑验收用 `v0.1.0-mN`（N = 1…6）。验收只针对 Tag。
- **语言**：文档以中文为主；UI 文案统一走 i18n，中英两种语言在同一个 PR 里提交。
- **节点**：每个新节点都带新手描述、每个参数的解释和默认值。
- **密钥**：只通过本地密钥存储读取。追踪、日志、导出代码里只写引用名。
- **原生插件**（`plugins/native`）是教材，可读性优先于性能和功能完整度。

## 命令

M1 脚手架落地后，由开发团队在这里补充安装、启动、测试、契约测试、lint 的命令。
