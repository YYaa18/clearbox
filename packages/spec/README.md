# packages/spec：Agent IR Schema

**职责**：Agent IR 的 JSON Schema，是 Agent 描述格式的单一事实来源。前端、后端、插件、课程都以它为准。

**规则**
- 带版本号：`apiVersion: clearbox/v1`
- 不兼容变更需要：升级 `apiVersion` + 迁移脚本 + ADR
- 每个 Schema 变更都附带合法与非法样例，用于测试（验收用例 M1-02）

**里程碑**：M1
