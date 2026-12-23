# lessons：课程

本目录内容以 [CC BY-SA 4.0](LICENSE) 授权。

## 目录约定

```
lessons/
└── NN-<课程 id>/
    ├── lesson.yaml             # 课程定义：目标、前置课程、步骤
    ├── canvas.clearbox.yaml    # 起始画布（Agent IR）
    ├── solution.clearbox.yaml   # 完成画布，供独立复跑与导出
    ├── locales/                 # 中英文案与实验数据引用
    ├── recordings/             # 清单、模型响应和不确定工具结果
    └── assets/                 # 课程用到的示例文档、图片
```

`lesson.yaml` 的格式见 [MVP 方案第 3.1 节](../docs/product/mvp-plan.md#31-课程lesson是一等公民)。提交前运行 `clearbox lesson validate` 校验。

## v0.1 官方课程

| 目录 | 课程 |
|---|---|
| `01-chat-basics` | 最简聊天：大模型到底是什么 |
| `02-memory-basics` | 加上记忆：为什么它会"忘事" |
| `03-rag-basics` | RAG：让它学会查资料 |
| `04-tool-calling` | 工具调用：让它学会动手 |
| `05-react` | ReAct：思考 → 行动 → 观察 |
| `06-plan-execute` | 先规划后执行：复杂任务怎么拆 |
| `07-guardrails` | 护栏：怎么防止它乱说 |
| `08-capstone` | 毕业项目：综合 Agent + 导出代码 |

**里程碑**：M2 第 1 课 · M3 第 2～5 课与校验命令 · M6 第 6～8 课、双语全量回归。每课提供预测、动手、观察、解释和独立任务。见[验收样本](../docs/acceptance/fixtures.md)。
