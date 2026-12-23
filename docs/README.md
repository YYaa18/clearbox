# 文档

| 目录 | 内容 | 维护者 |
|---|---|---|
| [product/](product/) | 产品方案：[愿景](product/vision.md)、[MVP 方案](product/mvp-plan.md) | 产品负责人 |
| [acceptance/](acceptance/) | [验收标准](acceptance/acceptance-criteria.md)与[验收报告](acceptance/reports/) | 验收方 |
| [adr/](adr/) | 架构决策记录 | 开发团队 |
| [design/](design/) | 交互与视觉设计稿 | 设计 / 前端 |
| [dev/](dev/) | 开发者文档：架构说明、插件开发、课程编写 | 开发团队 |
| [user/](user/) | 用户文档：安装、快速开始、功能说明 | 开发团队 |

术语表在仓库根目录：[GLOSSARY.md](../GLOSSARY.md)。

## 验收入口

按[标准](acceptance/acceptance-criteria.md)和[固定样本](acceptance/fixtures.md)准备证据，用[检查表脚本](../scripts/README.md)生成到期条目，在[报告索引](acceptance/reports/README.md)登记结果。历史任务见[编号对照](acceptance/migration.md)。

**变更规则**：`product/` 和 `acceptance/` 下的文档定义范围与验收口径，修改须经产品负责人同意，并在 PR 中说明对里程碑的影响。
