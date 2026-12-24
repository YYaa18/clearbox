# 架构决策记录（ADR）

记录"做了什么决定、为什么"，防止后来者把刻意的设计当成错误去"修复"。

## 什么时候写

以下三条**同时**满足才写：

1. **难以回退**：日后改主意的代价很大
2. **缺少上下文会令人意外**：后来者看到会问"为什么要这么做"
3. **存在真实取舍**：确实有别的选项，基于具体理由选了这一个

## 格式

- 文件名：`NNNN-slug.md`，编号取目录中最大编号加一
- 内容：标题 + 1~3 句话说明背景、决定和理由。可以只有一段
- 可选：`状态`（提议 / 已接受 / 已废弃 / 被 ADR-NNNN 取代）、`考虑过的选项`、`后果`。只在确实有价值时添加

推翻旧决策时，新增一份 ADR，并把旧 ADR 的状态改为"被 ADR-NNNN 取代"，不要删除旧文件。

## 已接受的决策

1. [能力与实现分离](0001-capability-implementation-separation.md)
2. [平台编排和 Worker 隔离](0002-own-orchestrator-isolated-workers.md)
3. [本地优先的 Web 形态](0003-local-first-web.md)
4. [代码与课程许可](0004-licensing.md)
5. [Monorepo](0005-monorepo.md)
6. [执行计划和状态提交](0006-execution-plan-and-state.md)
7. [请求来源与精确回放](0007-request-replay.md)
8. [独立项目导出](0008-portable-export.md)
9. [画布工作台直接编辑 Agent IR 与运行快照](0009-canvas-ir-studio-and-binding.md)
