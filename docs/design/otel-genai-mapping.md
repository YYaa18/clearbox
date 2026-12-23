# OpenTelemetry GenAI 语义规范映射（ARCH-3）

本文固定 Clearbox v0.1（M1 起）采用的 OpenTelemetry GenAI 语义规范版本、字段映射与规则，作为 `ARCH-3` 和 `M1-05` 的唯一参考。

## 固定规范版本

- 规范：`open-telemetry/semantic-conventions-genai`（Development 状态，参照 `gen_ai.*` 通用约定）
- 内部版本标识：`otel-genai-semconv/v1.37.0-dev`
- 自定义教学命名空间：`clearbox.*`

## 字段映射表

### 1. 模型调用事件（`gen_ai.operation.name = "chat"`）

| Clearbox 事件字段 | 类型 | 是否必填 | 说明 |
|---|---|---|---|
| `gen_ai.operation.name` | `string` | 必填 | 固定为 `"chat"`（后续向量调用为 `"embeddings"`，工具为 `"execute_tool"`） |
| `gen_ai.provider.name` | `string` | 必填 | 回放为 `"clearbox.replay"`，本地为 `"ollama"`，兼容接口为 `"openai_compatible"` |
| `gen_ai.request.model` | `string` | 必填 | 实际请求的模型版本标识，如 `"lesson-chat-v1"` |
| `gen_ai.request.temperature` | `number` | 可选 | 显式传入的采样温度 |
| `gen_ai.request.max_tokens` | `integer` | 可选 | 显式传入的最大输出 Token 数 |
| `gen_ai.request.top_p` | `number` | 可选 | 显式传入的核采样参数 |
| `gen_ai.response.model` | `string` | 可选 | 响应模型标识；回放时标明参考模型 |
| `gen_ai.response.id` | `string` | 可选 | 响应 ID |
| `gen_ai.response.finish_reasons` | `array[string]` | 可选 | 结束原因数组，如 `["stop"]`、`["tool_calls"]` |
| `gen_ai.usage.input_tokens` | `integer` | 可选 | 输入 Token 用量；**未知时必须省略，严禁假填 0** |
| `gen_ai.usage.output_tokens` | `integer` | 可选 | 输出 Token 用量；**未知时必须省略，严禁假填 0** |
| `error.type` | `string` | 失败必填 | 错误分类，如 `"gateway_error"`、`"replay_miss"`、`"timeout"`、`"cancelled"` |

### 2. Clearbox 教学扩展字段（`clearbox.*`）

| 字段 | 类型 | 说明 |
|---|---|---|
| `clearbox.schema_version` | `string` | 固定为 `"clearbox-trace/v1"` |
| `clearbox.semconv_version` | `string` | 固定为 `"otel-genai-semconv/v1.37.0-dev"` |
| `clearbox.model_mode` | `string` | `"replay"` / `"ollama"` / `"byok"` |
| `clearbox.outbound_called` | `boolean` | 是否真正发起外部模型出站；回放模式必须为 `false` |
| `clearbox.usage_status` | `string` | `"known"` / `"unknown"` / `"incomplete"` |
| `clearbox.node_id` | `string` | Agent IR 中的节点 ID |
| `clearbox.capability` | `string` | 能力原语，如 `"model.chat"` |
| `clearbox.impl` | `string` | 实现标识，如 `"native/chat"` |
| `clearbox.attempt` | `integer` | 尝试次数（从 1 开始） |
| `clearbox.request_id` | `string` | 网关业务请求唯一 ID |
| `clearbox.source_map` | `array` | Prompt 透视旁路来源映射（不发给模型） |

### 3. 节点与运行层级字段

每次运行具有唯一 `run_id`，每次节点/子调用执行具有唯一 `execution_id`，通过 `parent_execution_id` 构成树形调用关系，通过单调递增 `seq` 保证顺序，通过 `started_at`、`ended_at` 与 `duration_ms`（非负单调时钟耗时）记录时间。

每次执行严格包含一次开始事件与唯一一个终态事件：`succeeded`、`failed`、`cancelled`、`limit_exceeded`、`timed_out` 或 `skipped`。

## 脱敏规则

追踪事件、异常信息、日志、SQLite 存储与导出文件中均不得出现真实 API Key 或测试合成凭证，命中敏感键名或常见密钥前缀的值必须替换为 `[REDACTED:<key_ref>]`。
