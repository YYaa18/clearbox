# 路线图

节奏：**先教学（v0.x），再生产（v1.x）**。范围的权威定义见 [MVP 方案第 2 节](docs/product/mvp-plan.md#2-范围做什么--不做什么)，演进路线见[第 8 节](docs/product/mvp-plan.md#8-从教学到生产的演进路线)。

## 当前：v0.1 教学版 MVP

| 里程碑 | 内容 | 验收用例 |
|---|---|---|
| M1 地基 | Agent IR Schema、规范类型、插件 SDK、原生插件雏形 | M1-01 ~ M1-06 |
| M2 画布 | 拖拽、连线、类型着色、自动表单、运行 | M2-01 ~ M2-08 |
| M3 透明 | 追踪时间线、Prompt 透视、X 光模式、成本 | M3-01 ~ M3-08 |
| M4 多框架 | LangChain / LlamaIndex 插件、Worker 隔离、实现切换 | M4-01 ~ M4-06 |
| M5 课程 | 课程引擎、录制回放、8 节课、积木模式 | M5-01 ~ M5-10 |
| M6 代码与发布 | 代码视图、导出、安装包、文档 | M6-01 ~ M6-06 |

每个里程碑对应一个 GitHub Milestone，验收标准见 [acceptance-criteria.md](docs/acceptance/acceptance-criteria.md)。

## 之后

- **v0.3 深度教学**：断点与时间回溯、框架对比实验台、LangGraph / CrewAI 插件
- **v0.5 过渡**：专家模式、自定义代码节点、评估与测试集
- **v1.0 生产**：发布为 API / MCP / A2A，Postgres 与容器化 Worker，权限、审批、密钥管理
- **v1.x+**：云托管、团队协作、生产监控、插件市场

## 不在 v0.1 范围内

以下需求请开 Issue 并打上 `post-mvp` 标签，v0.1 期间不会合并：多人协作、专家模式、断点改状态与时间回溯、AI 教练、框架对比实验台、云部署与 API 发布、账号与权限、插件市场，以及 LangChain / LlamaIndex / 原生之外的框架插件。
