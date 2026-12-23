# M1 Agent IR Schema 约束 ↔ 正反样例对照表（FIX-09 / DOD-02）

对应 Schema：[agent-ir-v1.schema.json](../../packages/spec/src/clearbox_spec/schemas/agent-ir-v1.schema.json)。

| Schema / 语义约束 | 正例 | 反例 | 预期错误码 / 字段路径 |
|---|---|---|---|
| `apiVersion` 必填且等于 `clearbox/v1` | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/missing_version.clearbox.yaml` | `IR_MISSING_VERSION` / `$.apiVersion` |
| 拒绝未知或未来 `apiVersion` | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/future_version.clearbox.yaml` | `IR_UNSUPPORTED_VERSION` / `$.apiVersion` |
| 节点 ID 唯一 | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/duplicate_node_id.clearbox.yaml` | `IR_DUPLICATE_NODE_ID` / `$.spec.nodes[3].id` |
| 连线引用节点必须存在 | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/unknown_node_ref.clearbox.yaml` | `IR_UNKNOWN_NODE_REF` / `$.spec.edges[2].from` |
| 连线引用端口必须存在 | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/unknown_port_ref.clearbox.yaml` | `IR_UNKNOWN_PORT_REF` / `$.spec.edges[3].from` |
| 相连端口规范类型一致 | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/type_mismatch.clearbox.yaml` | `IR_TYPE_MISMATCH` / `$.spec.edges[3]` |
| 标量端口禁止多源（edge+edge） | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/multi_source_port.clearbox.yaml` | `IR_MULTI_SOURCE_PORT` / `$.spec.edges[4].to` |
| 标量端口禁止多源（read+edge） | `fixtures/f01/agent.clearbox.yaml` | `test_fix03_read_and_edge_conflict_and_state_initial_type` | `IR_MULTI_SOURCE_PORT` / `$.spec.edges[4].to` |
| 同一状态键禁止重复 commit | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/duplicate_commit.clearbox.yaml` | `IR_DUPLICATE_COMMIT_TARGET` / `$.spec.commit[1].to` |
| `state.initial` 匹配 `state.type` | `fixtures/f01/agent.clearbox.yaml` | `test_fix03_read_and_edge_conflict_and_state_initial_type` | `IR_INVALID_STATE_INITIAL` / `$.spec.state.messages.initial` |
| `update=append` 仅允许列表类型 | `fixtures/f01/agent.clearbox.yaml` | `test_semantic_edge_cases_reserved_names_and_state_rules` | `IR_INVALID_STATE_UPDATE` |
| 保留名 `$input`/`$output` 冲突 | `fixtures/f01/agent.clearbox.yaml` | `test_semantic_edge_cases_reserved_names_and_state_rules` | `IR_RESERVED_NAME_CONFLICT` |
| 资源引用必须声明 | `fixtures/f01/agent.clearbox.yaml` | `test_semantic_edge_cases_reserved_names_and_state_rules` | `IR_UNKNOWN_RESOURCE` |
| 普通边禁止成环 | `fixtures/f01/agent.clearbox.yaml` | `fixtures/f02/self_cycle.clearbox.yaml` | `IR_CYCLE_DETECTED` / `$.spec.edges[4]` |
| 有界循环 `max_iterations` 正整数 | — | `fixtures/f02/loop_{missing,zero,negative,non_int}_limit.clearbox.yaml` | `IR_INVALID_LOOP_LIMIT` |
| 编译阶段校验 `impl` 存在性 | `fixtures/f01/agent.clearbox.yaml` | `test_fix03_read_and_edge_conflict_and_state_initial_type` | `IR_UNKNOWN_IMPL` / `$.spec.nodes[2].impl` |
| 编译阶段校验插件 `config_schema` | `fixtures/f01/agent.clearbox.yaml` | `test_fix03_read_and_edge_conflict_and_state_initial_type` | `IR_INVALID_CONFIG` / `$.spec.nodes[2].config.temperature` |
