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
| 有界循环 `max_iterations` 正整数 | `test_r3_3_7_extra_schema_constraints`（`max_iterations: 2`） | `fixtures/f02/loop_{missing,zero,negative,non_int}_limit.clearbox.yaml` | `IR_INVALID_LOOP_LIMIT` |
| 顶层必填 `kind: Agent` | `fixtures/f01/agent.clearbox.yaml` | `test_r3_3_7_extra_schema_constraints`（缺失 `kind`） | `IR_SCHEMA_ERROR` / `$` |
| 顶层禁止额外字段（`additionalProperties: false`） | `fixtures/f01/agent.clearbox.yaml` | `test_r3_3_7_extra_schema_constraints`（`unexpected: true`） | `IR_SCHEMA_ERROR` / `$` |
| 节点 ID 模式约束（`^[A-Za-z0-9_-]+$`） | `fixtures/f01/agent.clearbox.yaml` | `test_r3_3_7_extra_schema_constraints`（`"bad node!"`） | `IR_SCHEMA_ERROR` / `$.spec.nodes[0].id` |
| 编译阶段校验 `impl` 存在性 | `fixtures/f01/agent.clearbox.yaml` | `test_fix03_read_and_edge_conflict_and_state_initial_type` | `IR_UNKNOWN_IMPL` / `$.spec.nodes[2].impl` |
| 编译阶段校验 `capability` 存在性 | `fixtures/f01/agent.clearbox.yaml` | `test_r3_3_2_compile_rejects_replace_mismatch_unknown_cap_and_cap_impl_mismatch` | `IR_UNKNOWN_CAPABILITY` / `$.spec.nodes[0].capability` |
| 编译阶段校验 `capability` 与 `impl` 匹配 | `fixtures/f01/agent.clearbox.yaml` | `test_r3_3_2_compile_rejects_replace_mismatch_unknown_cap_and_cap_impl_mismatch` | `IR_CAPABILITY_IMPL_MISMATCH` / `$.spec.nodes[0].impl` |
| 编译阶段校验插件 `config_schema` | `fixtures/f01/agent.clearbox.yaml` | `test_fix03_read_and_edge_conflict_and_state_initial_type` | `IR_INVALID_CONFIG` / `$.spec.nodes[2].config.temperature` |
| `update=replace` 单源且类型精确匹配 | `test_r4_3_6_schema_replace_positive_and_bounds`（单源 `prompt.messages → messages`） | `test_r3_3_2_compile_rejects_replace_mismatch_unknown_cap_and_cap_impl_mismatch` | `IR_INVALID_COMMIT` / `IR_TYPE_MISMATCH` |
| `metadata.name` 必填非空（`minLength: 1`） | `fixtures/f01/agent.clearbox.yaml` | `test_r4_3_6_schema_replace_positive_and_bounds`（`name: ""`） | `IR_SCHEMA_ERROR` / `$.metadata.name` |
| `limits.max_steps` 正整数（`minimum: 1`） | `fixtures/f01/agent.clearbox.yaml` | `test_r4_3_6_schema_replace_positive_and_bounds`（`max_steps: 0`） | `IR_SCHEMA_ERROR` / `$.spec.limits.max_steps` |
| `limits.timeout_ms` 正整数（`minimum: 1`） | `fixtures/f01/agent.clearbox.yaml` | `test_r4_3_6_schema_replace_positive_and_bounds`（`timeout_ms: 0`） | `IR_SCHEMA_ERROR` / `$.spec.limits.timeout_ms` |
| 输入直连输出（`$input.x → $output.y`） | `test_r4_3_2_input_to_output_passthrough_validate_run_export` | `test_f02_all_invalid_variants`（类型不匹配） | `validate`/`run`/`export` 三端一致 |
