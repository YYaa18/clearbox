# 参与贡献

感谢你对 Clearbox 的关注！项目目前处于 v0.1 教学版 MVP 阶段。

## 贡献方式

| 方式 | 门槛 | 入口 |
|---|---|---|
| 改进节点的新手解释、修正文档 | 无需写代码 | 带 `good first issue` 标签的 Issue |
| 贡献一节课程 | 会写 YAML | 「课程提案」Issue 模板 → [lessons/README.md](lessons/README.md) |
| 贡献一个框架插件 | 熟悉某个 Agent 框架 | 「插件申请」Issue 模板 → [packages/plugin-sdk-py/README.md](packages/plugin-sdk-py/README.md) |
| 平台代码 | 熟悉 React 或 Python | 带 `help wanted` 标签的 Issue |

## 流程

1. **先开 Issue**：较大的改动先讨论，确认在 v0.1 范围内（见 [ROADMAP.md](ROADMAP.md)）。超出范围的需求会被标记为 `post-mvp`。
2. **Fork 并创建分支**：`feat/<简述>`、`fix/<简述>`、`docs/<简述>`、`lesson/<课程 id>`、`plugin/<框架名>`。
3. **提交信息**使用 [Conventional Commits](https://www.conventionalcommits.org/zh-hans/)，scope 用目录名：
   ```
   feat(plugins/langchain): add RecursiveCharacterSplitter
   docs(lessons/03-rag-basics): clarify chunk overlap
   ```
4. **提交 PR**：填写 PR 模板，确保 CI 通过。
5. **评审**：至少一位维护者批准后合并。

## 动手前请读

- [GLOSSARY.md](GLOSSARY.md)：统一术语，代码和文案中请使用规范用语
- [docs/adr/](docs/adr/)：已经定下的架构决策
- [验收标准第 3、4 节](docs/acceptance/acceptance-criteria.md)：架构硬约束和完成定义，PR 也按此评审

## 开发环境

需要 Python 3.11 或 3.12 以及 [uv](https://docs.astral.sh/uv/)：

```bash
uv sync --all-packages --python 3.12
(cd plugins/native && uv sync --python 3.12)
```

常用检查命令（与 CI 一致）：

```bash
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync python scripts/check_arch4.py
uv run --no-sync python scripts/check_secrets.py
uv run --no-sync pytest
(cd plugins/native && uv run --no-sync pytest)
uv run --no-sync clearbox plugin test
uv run --no-sync python scripts/verify_m1_export.py
python3 scripts/acceptance_checklist.py
```

完整命令见 [AGENTS.md](AGENTS.md#命令)。

## 许可

提交贡献即表示你同意：代码以 [Apache-2.0](LICENSE) 授权，`lessons/` 目录下的内容以 [CC BY-SA 4.0](lessons/LICENSE) 授权。

## 行为准则

参与本项目须遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
