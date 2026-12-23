# Clearbox 路线图

当前为设计阶段。[MVP 计划第 2 节](docs/product/mvp-plan.md#2-范围做什么--不做什么)是范围依据。按[验收标准](docs/acceptance/acceptance-criteria.md)验 Tag，在[报告索引](docs/acceptance/reports/README.md)查看结论。阶段顺序与时间估算见[开发计划](docs/product/mvp-plan.md#7-六个里程碑和先后关系)。

| 阶段 | 首次交付的能力 | 验收重点 |
|---|---|---|
| M1 可复现的运行 | Agent IR、原生 Worker、模型网关、录制、执行计划和最小代码样例 | M1-01～M1-10 |
| M2 第一节课 | 基础画布、提示来源、编辑恢复、第一课 | M2-01～M2-13、EDU-01 |
| M3 学会解释 Agent | 前五课、RAG、工具、ReAct、完整 Prompt 透视与追踪 | M3-01～M3-15、EDU-02 |
| M4 独立运行 | 原生导出、代码视图、过程对照、规划和护栏 | M4-11～M4-16 |
| M5 跨框架验证 | 三插件、资源迁移、混合导出、只读 MCP、真实模型 | M5-11～M5-22 |
| M6 课程与发布 | 八课双语、独立导出、干净安装、真人验证 | M6-01～M6-13、EDU-03、REL |

各阶段同时验收到期的架构与非功能要求。旧任务见[编号对照](docs/acceptance/migration.md)。

## 后续方向

- v0.3 深度教学。断点、时间回溯、框架对比实验台与更多框架。
- v0.5 过渡。专家模式、自定义代码节点、评估与测试集。
- v1.0 生产。API、MCP 或 A2A 发布，Postgres、容器化 Worker、权限与审批。
- v1.x+ 托管与协作。账号、团队、生产监控、插件市场。

以上事项以及多人编辑、AI 教练、写入型 MCP 均不进入 v0.1，后续需求用 `post-mvp` 标记。
