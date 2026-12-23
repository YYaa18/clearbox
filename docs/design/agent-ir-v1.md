# Agent IR v1 说明（`clearbox/v1`）

Agent IR 是画布、编排引擎和独立导出器的**单一事实来源**（`ARCH-1`）。机器可读 Schema 位于 [agent-ir-v1.schema.json](../../packages/spec/src/clearbox_spec/schemas/agent-ir-v1.schema.json)。

## 顶层结构

| 字段 | 必填 | 说明 |
|---|---|---|
| `apiVersion` | 是 | 固定为 `clearbox/v1`；不兼容变更必须升版本、附迁移脚本与 ADR |
| `kind` | 是 | 固定为 `Agent` |
| `metadata` | 是 | 名称、描述、版本、标签 |
| `spec` | 是 | `inputs`、`outputs`、`state`、`limits`、`nodes`、`edges`、`commit`、`resources` |
| `layout` | 否 | 节点坐标与积木折叠态；**不参与执行计划哈希与回放指纹** |

## 校验层次

1. **结构校验**（`validate_ir_structure`）：缺版本（`IR_MISSING_VERSION`）、未知/未来版本（`IR_UNSUPPORTED_VERSION`）、Draft 2020-12 JSON Schema 校验（`IR_SCHEMA_ERROR`）。
2. **语义校验**（`validate_ir_semantics`）：节点 ID 唯一性、保留名 `$input`/`$output` 冲突、未知节点/端口/状态/资源引用、规范类型匹配、标量端口多源冲突、重复提交目标、非列表状态 `append`、普通边环检测、`flow.loop` `max_iterations` 正整数约束、必填输入与可达输出检查。

每条诊断均包含 `code`、`field_path`、`message`、`suggestion`，以及可选的 `node_id` / `edge_index`。

## 往返与样本

- `fixtures/f01/agent.clearbox.yaml`：两轮聊天与原子提交正例。
- `fixtures/f02/*.clearbox.yaml`：全部 14 项非法结构/引用/类型/循环/步数变体与预期错误字典（`fixtures/f02/expected.json`）。
