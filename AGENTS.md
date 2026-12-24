# AGENTS.md

Clearbox（明盒）是一个开源、可视化、透明、跨框架的 Agent 构建平台。当前阶段：**教学版 MVP（v0.1）**，由开发团队实现、验收方按验收标准分里程碑验收。

## 事实来源

动手前先读和任务相关的文档。文档和代码不一致时，以文档为准，并在 PR 或 Issue 里指出来。

- **范围**、里程碑、技术选型 → [docs/product/mvp-plan.md](docs/product/mvp-plan.md)
- **验收**用例、架构硬约束、完成定义 → [docs/acceptance/acceptance-criteria.md](docs/acceptance/acceptance-criteria.md)。每个任务都要对应到用例编号（如 `M3-08`）
- 长期**愿景**、Agent IR 与插件契约设计 → [docs/product/vision.md](docs/product/vision.md)
- **术语** → [GLOSSARY.md](GLOSSARY.md)。代码命名、注释、UI 文案都使用其中的规范术语
- 已定的**架构决策** → [docs/adr/](docs/adr/)。推翻或新增决策前先读
- 某个目录负责什么、能依赖什么 → 该目录的 `README.md`

## 架构硬约束

违反任意一条，里程碑直接判为不通过。验收方法见验收标准第 3 节。

1. **ARCH-1**：画布状态就是 Agent IR。画布只是编辑器，IR 之外不存在隐藏状态。
2. **ARCH-2**：每个插件都实现五项契约：节点定义、执行器、类型转换器、追踪映射、代码生成模板。
3. **ARCH-3**：追踪事件的字段名遵循 OpenTelemetry GenAI 语义规范。
4. **ARCH-4**：框架代码（LangChain、LlamaIndex 等）只在 `plugins/<framework>/` 里 import；`apps/` 和 `packages/` 只依赖规范类型和插件 SDK。
5. **ARCH-5**：每个框架 Worker 运行在独立进程和独立虚拟环境里。

## 范围纪律

- 只实现 MVP 方案第 2 节"做"这一列的内容。属于"推迟"列的需求，开 Issue 并打上 `post-mvp` 标签。
- 遇到难以回退的取舍（架构形态、带锁定的技术选型、模块边界），按 [docs/adr/README.md](docs/adr/README.md) 新增一份 ADR，和代码放在同一个 PR 里。
- Agent IR Schema 的不兼容变更需要：升级 `apiVersion`、提供迁移脚本、新增 ADR。

## 约定

- **提交**：使用 Conventional Commits，scope 用目录名，例如 `feat(plugins/langchain): add RecursiveCharacterSplitter`。
- **PR**：填写 PR 模板，列出关联的验收用例编号。
- **Tag**：里程碑验收用 `v0.1.0-mN`（N = 1…6）。验收只针对 Tag。
- **语言**：文档以中文为主；UI 文案统一走 i18n，中英两种语言在同一个 PR 里提交。
- **节点**：每个新节点都带新手描述、每个参数的解释和默认值。
- **密钥**：只通过本地密钥存储读取。追踪、日志、导出代码里只写引用名。
- **原生插件**（`plugins/native`）是教材，可读性优先于性能和功能完整度。

## 命令

```bash
# 安装工作区依赖与独立原生插件虚拟环境（ARCH-5）
uv sync --all-packages --python 3.12
(cd plugins/native && uv sync --python 3.12)

# 构建并启动 M2 可视化画布工作台（http://127.0.0.1:8765/）
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web build
uv run --no-sync clearbox up --host 127.0.0.1 --port 8765 --db .clearbox/demo-m2.sqlite
pnpm --dir apps/web test
pnpm --dir apps/web audit --prod

# 启动与运行 CLI（M1 回放模式，无需 Key / 无需外网）
uv run --no-sync clearbox validate fixtures/f01/agent.clearbox.yaml
uv run --no-sync clearbox run fixtures/f01/agent.clearbox.yaml \
  --input "我叫小明。" --recording fixtures/f01/recording.json --branch A --session A
uv run --no-sync clearbox worker info
uv run --no-sync clearbox export fixtures/f01/agent.clearbox.yaml \
  --recording fixtures/f01/recording.json --out .clearbox/export-f01

# 单元、契约与端到端测试 + 分模块行覆盖率门槛（DOD-02 >= 80%）
uv run --no-sync pytest \
  --cov=packages/spec/src/clearbox_spec \
  --cov=packages/canonical-types/src/clearbox_canonical_types \
  --cov=packages/plugin-sdk-py/src/clearbox_plugin_sdk \
  --cov=apps/server/src/clearbox_server \
  --cov-report=term-missing --cov-report=json:coverage.json
uv run --no-sync python scripts/check_coverage.py coverage.json --threshold 80

# 原生插件五项契约测试（独立虚拟环境执行，ARCH-2 / ARCH-5）
uv run --no-sync clearbox plugin test
(cd plugins/native && uv run --no-sync pytest)

# 独立导出对照（M1-10）、Worker IPC 基准（NFR-05）
uv run --no-sync python scripts/verify_m1_export.py
uv run --no-sync python scripts/bench_worker_ipc.py

# 重置本地运行测试数据（不要整体删除 .clearbox，避免误删独立验收证据 .clearbox/independent/）
rm -f .clearbox/clearbox.sqlite .clearbox/demo-m1.sqlite coverage.json
rm -rf .clearbox/export-f01
# 完全重建虚拟环境（含独立原生插件 venv）
rm -rf .venv plugins/native/.venv && uv sync --frozen --all-packages --python 3.12 && (cd plugins/native && uv sync --frozen --python 3.12)

# Lint、格式、类型检查、ARCH-4 隔离扫描、密钥扫描、依赖审计、文档清单校验
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync python scripts/check_arch4.py
uv run --no-sync python scripts/check_secrets.py
uv run --no-sync python scripts/check_deps.py
python3 scripts/acceptance_checklist.py
```
