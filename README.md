# Clearbox（明盒）

> **看得见的 Agent。** 把"黑盒 Agent"拆成看得见、可拖拽的能力积木，积木可以来自任何框架。

[English](README.en.md) · [产品方案](docs/product/vision.md) · [MVP 方案](docs/product/mvp-plan.md) · [路线图](ROADMAP.md)

> [!IMPORTANT]
> 项目处于**设计阶段**，还没有可运行的版本。当前目标是教学版 MVP（v0.1）。欢迎 Star 关注，或参与讨论。

## 为什么做 Clearbox

对初学者来说，构建 Agent 有四个"看不见"：

- **概念**：Chain、Tool、Memory、RAG、ReAct……它们之间是什么关系？
- **框架**：LangChain、LlamaIndex、CrewAI、AutoGen……该学哪个？换一个就要重学？
- **过程**：框架到底给大模型发了什么？为什么调用这个工具？为什么死循环？
- **成本**：一次对话花了多少 Token，慢在哪一步？

Clearbox 的回答是：**让复杂性按需可见**，而不是把它藏起来。

## 核心特性（规划中）

- **能力优先，框架即插件**：拖的是"记忆""检索""推理"这样的能力，可在兼容的实现之间切换，参数差异和索引重建会提前说明。
- **Prompt 透视**：把实际发给模型的 Prompt 按来源分段着色，一眼看清哪段是你写的、哪段是检索来的、哪段是框架偷偷加的。
- **五层透明**：结构、数据、过程、代码、成本，全部可见。
- **课程驱动**：8 节带引导的"解剖课"，从最简聊天到多步推理 Agent。
- **零成本入门**：默认使用课程自带的录制回放，不需要 API Key；也支持 Ollama 本地模型和通过能力检查的 OpenAI 兼容接口。
- **独立导出**：将具备完整模板与资源的画布导出为可独立运行的 Python 项目，核对请求、工具和最终结果。

## 计划中的使用方式

```bash
pip install clearbox-agent
clearbox up      # 在浏览器中打开 http://127.0.0.1:端口
```

## 文档

| 文档 | 内容 |
|---|---|
| [docs/product/vision.md](docs/product/vision.md) | 总体产品方案与长期愿景 |
| [docs/product/mvp-plan.md](docs/product/mvp-plan.md) | 教学版 MVP 范围、架构、里程碑 |
| [docs/acceptance/acceptance-criteria.md](docs/acceptance/acceptance-criteria.md) | MVP 验收标准 |
| [docs/adr/](docs/adr/) | 架构决策记录 |
| [验收样本](docs/acceptance/fixtures.md) | 固定实验、失败对照与过程比对 |
| [GLOSSARY.md](GLOSSARY.md) | 术语表 |

## 参与贡献

我们特别欢迎**课程**和**框架插件**方面的贡献，详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

- 代码：[Apache-2.0](LICENSE)
- 课程内容（`lessons/`）：[CC BY-SA 4.0](lessons/LICENSE)
