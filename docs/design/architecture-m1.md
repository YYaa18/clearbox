# M1 运行底座架构说明

本文描述 M1（`v0.1.0-m1`）已落地的可复现运行底座，严格遵循 [ADR-0001](../adr/0001-capability-implementation-separation.md) ~ [ADR-0008](../adr/0008-portable-export.md)。

```text
Agent IR YAML (packages/spec)
  → 结构校验 + 语义校验
  → 确定性执行计划 ExecutionPlan (apps/server/compiler.py，排除 layout)
  ├── 编排引擎 OrchestratorEngine (apps/server/engine.py)
  │     ├── RunState / SessionState 乐观锁原子提交 (apps/server/state.py, SQLite)
  │     ├── Trace 记录器 (OTel GenAI v1.37.0-dev + clearbox.* + 密钥脱敏)
  │     ├── 模型网关 ModelGateway (确定性回放匹配，零外网出站，首差异定位)
  │     └── 独立 Worker 管理器 (apps/server/worker_manager.py)
  │           └── JSON-RPC 2.0 over stdio ↔ plugins/native/.venv (独立进程与 venv)
  └── 最小独立 Python 导出器 (apps/server/exporter.py)
        └── 复用同一 ExecutionPlan + plugins/native Jinja2 模板 → 零 Clearbox 依赖项目
```

## 隔离与边界

- **ARCH-1**：`compute_plan_hash()` 仅对语义字段哈希，`layout` 变化不改变计划哈希与回放命中。
- **ARCH-2**：`plugins/native` 的 4 个节点（`native/buffer`、`native/template`、`native/chat`、`native/output_parser`）均具备节点定义、执行器、转换器、追踪映射、代码生成模板五项完整契约。
- **ARCH-3**：模型事件遵循 [OTel GenAI 映射](otel-genai-mapping.md)，未知用量严禁假填 0。
- **ARCH-4**：`scripts/check_arch4.py` 扫描静态/动态导入与 `pyproject.toml` 依赖声明，`apps/` 与 `packages/` 不导入任何 Agent 框架，也不直接导入 `plugins/native`。
- **ARCH-5**：`plugins/native` 不在根工作区成员内，拥有独立的 `pyproject.toml`、`uv.lock` 与 `.venv`；`clearbox plugin test` 也在该独立虚拟环境中执行。
- **M1-09 服务保活**：`apps/server/app.py` 提供仅监听本机的最小 HTTP 接口（`/health`、`/workers`、`/workers/{id}/restart`、`/runs`，不含任何 M2 前端页面）。Worker 异常退出时当前节点诚实失败（`worker_crashed`），服务保持响应，重启后获得新 PID 并恢复执行。

## 本地数据目录

运行与测试默认将数据写入 `.clearbox/`（已在 `.gitignore` 中忽略）：
- `.clearbox/clearbox.sqlite`：会话、运行与追踪数据库
- `.clearbox/evidence/`：验收自测证据输出（Export 对照、IPC 基准）
- `.clearbox/dep-audit.json`：`pip-audit` 依赖审计报告
