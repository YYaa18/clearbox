# lessons：课程

本目录内容以 [CC BY-SA 4.0](LICENSE) 授权。

## 目录约定

```
lessons/
└── NN-<课程 id>/
    ├── lesson.yaml             # 课程定义：目标、前置课程、步骤
    ├── canvas.clearbox.yaml    # 起始画布（Agent IR）
    ├── recordings/             # 录制的模型响应，供回放模式使用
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

**里程碑**：M5
