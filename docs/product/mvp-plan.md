# Clearbox 教学版 MVP 方案（开源）

> 本文是 [总体方案 vision.md](vision.md) 的落地收敛版。
> 节奏：**先教学（v0.x）→ 再生产（v1.x）**，开源，一次只吃一口。

---

## 1. MVP 目标

### 1.1 一句话目标
**让一个只会一点 Python 的初学者，在 30 分钟内亲手拼出一个"会查资料、会用工具、有记忆"的 Agent，并能讲清楚它每一步在做什么。**

### 1.2 目标用户（只服务这三类）
- 刚接触大模型应用的**初级开发者**
- 计算机相关专业**学生**
- 想把 Agent 讲明白的**讲师 / 布道者**（他们会帮你传播）

### 1.3 成功标准（可度量）

| 指标 | MVP 目标 |
|---|---|
| 从安装到跑通第一个 Agent | ≤ 5 分钟 |
| 完成"从零到工具 Agent"课程路径 | ≤ 30 分钟 |
| 课后小测（能说出 RAG / ReAct / Memory 的作用） | 正确率 ≥ 80% |
| 不填 API Key 也能完成的课程比例 | 100%（录制回放模式） |
| GitHub Star（开源 3 个月） | 参考值 2k+，主要看社区贡献的课程和插件数 |

---

## 2. 范围：做什么 / 不做什么

**原则：凡是"帮助理解"的都做深，凡是"帮助上线"的都推后。**

| 模块 | ✅ MVP 做 | ⏳ 推迟到生产版 |
|---|---|---|
| 画布 | 拖拽、连线、类型着色、积木展开、自动布局 | 多人协作、评论 |
| 模式 | **积木模式 + 工程模式** | 专家模式（自定义代码节点、编辑 IR） |
| 框架插件 | LangChain、LlamaIndex、原生实现 共 3 个 | LangGraph、CrewAI、AutoGen 等 |
| 透明 | 追踪时间线、**Prompt 拼装透视**、X 光数据流、成本显示、ReAct 推理卡片 | 断点改状态、时间回溯 |
| 代码 | 实时代码视图、导出可运行 Python 项目 | 双向同步（改代码回写画布） |
| 学习 | **课程系统（核心）**、8 个解剖课、"为什么"解释 | AI 教练自然语言建图、框架对比实验台 |
| 模型 | 录制回放、Ollama 本地模型、OpenAI 兼容接口 | 多模型路由、负载均衡 |
| 工具 | 内置 5 个安全工具 + MCP 只读接入 | 工具权限体系、人工审批 |
| 部署 | **本地单机运行** | 云托管、API 发布、MCP / A2A 发布、多租户 |
| 插件 | 插件 SDK 文档 + 从 Git / pip 安装 | 插件市场、签名审核 |
| 账号 | 无（本地应用） | 登录、团队、权限、SSO |

---

## 3. 教学版的三个关键设计

### 3.1 课程（Lesson）是一等公民

MVP 的核心不是"画布"，而是**带引导的画布**。课程本身也是开源内容，社区可以贡献。

```yaml
# lessons/03-rag-basics/lesson.yaml
id: rag-basics
title: 第 3 课：让 Agent 学会查资料（RAG）
level: beginner
duration: 8min
prerequisites: [ chat-basics, memory-basics ]
learning_goals:
  - 理解为什么大模型需要外部知识
  - 理解"切分 → 向量化 → 检索"三步
starter: canvas.clearbox.yaml          # 课程起始画布（Agent IR）
replay: recordings/                  # 录制好的模型响应，无 Key 也能跑
steps:
  - say: "先问它一个公司内部问题，看看它怎么回答。"
    action: { type: run, input: "我们公司的年假有几天？" }
    observe: { panel: prompt_lens }  # 自动打开 Prompt 透视
    explain: "注意：Prompt 里没有任何公司资料，所以它只能瞎编。"
  - say: "从左侧拖一个「知识库」积木，连到「大脑」上。"
    expect: { node_added: knowledge.*, connected_to: brain }   # 自动检测是否完成
    hint: "知识库在左侧 📚 分类里"
  - say: "再问一次，然后看 Prompt 透视里多了什么？"
    action: { type: run }
    quiz:
      question: "绿色那一段是从哪里来的？"
      options: [ "模型自己想的", "知识库检索出来的", "用户输入的" ]
      answer: 1
  - say: "双击「知识库」积木，看看它内部到底做了什么。"
    expect: { block_expanded: knowledge }
    explain: "一个积木展开成 6 步：加载、切分、向量化、存储、检索、重排。"
```

课程引擎只需要实现几种原语：`say`（讲解）、`action`（自动操作）、`expect`（检测用户操作）、`observe`（打开某个面板并高亮）、`quiz`（小测）、`hint`（提示）。

### 3.2 零成本入门：三种模型模式

初学者最大的门槛之一是"没有 API Key / 怕花钱"。

| 模式 | 说明 | 适用 |
|---|---|---|
| **录制回放** | 课程自带录制好的模型响应，按 Prompt 指纹匹配回放；Prompt 透视、追踪都照常可看 | 默认模式，零门槛 |
| **本地模型** | 对接 Ollama（如 Qwen、Llama 小模型） | 想自由实验、不想花钱 |
| **自带 Key** | 任何 OpenAI 兼容接口（OpenAI、DeepSeek、通义、Kimi 等） | 想要更好的效果 |

回放模式下如果用户改了配置导致 Prompt 不匹配，提示："你改了参数，录制结果已不适用，可以切换到本地模型或填写 Key 继续实验"——**这一刻本身就是教学点**：让用户知道"参数变了，发给模型的内容就变了"。

### 3.3 积木 ⇄ 节点：用"展开"来教学

| 积木（积木模式） | 双击展开后的节点（工程模式） |
|---|---|
| 🧠 大脑 | 模型 + 系统提示 + 输出解析 |
| 📚 知识库 | 加载 → 切分 → 向量化 → 存储 → 检索 → 重排 |
| 💾 记忆 | 对话缓冲 / 滑动窗口 / 摘要记忆（三选一） |
| 🔧 工具箱 | 若干工具节点 + 工具说明生成 |
| 🧭 思考方式 | 直接回答 / ReAct 循环 / 先规划后执行 |
| 🛡️ 护栏 | 输入检查 + 输出检查 |

---

## 4. 首批插件与节点清单

**框架选择**：LangChain（集成最多、知名度最高）+ LlamaIndex（检索最强、与 LangChain 形成对比）+ 原生实现（纯 Python 几十行，让用户看到"框架其实没那么神秘"）。

> [!TIP]
> "原生实现"插件是教学上的秘密武器：同一个 ReAct 循环，用户可以对比 LangChain 版和 40 行纯 Python 版，一下子就明白框架帮自己做了什么。

| 能力原语 | 节点 | LangChain | LlamaIndex | 原生 |
|---|---|:-:|:-:|:-:|
| 模型 | 对话模型、向量模型 | ✅ | ✅ | ✅ |
| 提示 | 提示模板 | ✅ | — | ✅ |
| 记忆 | 对话缓冲、滑动窗口、摘要记忆 | ✅ | ✅ | ✅ |
| 知识 | 文件加载（txt / md / pdf）、切分、内存向量库、检索 | ✅ | ✅ | ✅（简化版） |
| 工具 | 计算器、时间、网页读取、本地文件读取、模拟天气 | ✅ | — | ✅ |
| 工具 | MCP 工具接入（只读） | ✅ | — | — |
| 推理 | 直接回答、ReAct、Plan-and-Execute | ✅ | ✅（ReAct） | ✅ |
| 流程 | 条件路由、循环（带最大次数） | — | — | ✅（平台内置） |
| 护栏 | 关键词过滤、长度限制 | — | — | ✅ |
| 观测 | 自动，无需节点 | ✅ | ✅ | ✅ |

总计约 **30 个节点**，刚好够覆盖 8 节课，不贪多。

---

## 5. 简化版技术架构（本地优先）

```mermaid
graph TB
    subgraph Browser["浏览器"]
        UI["React + React Flow 画布<br/>课程引擎 / Prompt 透视 / 追踪面板"]
    end
    subgraph Local["本地进程 clearbox up"]
        Server["FastAPI 服务<br/>图编译 + 编排引擎 + 课程服务"]
        DB["SQLite<br/>项目 / 运行记录 / 追踪"]
        subgraph Workers["框架 Worker 子进程（各自 uv 虚拟环境）"]
            W1["LangChain"]
            W2["LlamaIndex"]
            W3["原生"]
        end
        Model["模型网关<br/>回放 / Ollama / OpenAI 兼容"]
    end
    UI -- "HTTP + WebSocket" --> Server
    Server --> DB
    Server -- "JSON-RPC over stdio" --> W1
    Server --> W2
    Server --> W3
    W1 --> Model
    W2 --> Model
    W3 --> Model
```

| 决策 | MVP 选择 | 生产版再换成 |
|---|---|---|
| 安装方式 | `pip install clearbox-agent && clearbox up` 或 `docker run` | Helm / 云托管 |
| 存储 | SQLite | Postgres + ClickHouse |
| Worker 通信 | 子进程 + JSON-RPC over stdio（简单可靠） | gRPC + 容器 |
| 向量库 | 内存向量库 / Chroma 本地 | Qdrant / pgvector |
| 追踪 | 自定义事件，字段对齐 OpenTelemetry GenAI 规范 | 真正的 OTel 导出 |
| 前端 | React + React Flow + Zustand + Monaco + Tailwind | 不变 |

### 5.1 为生产预留的三条"硬约束"

MVP 可以简化，但这三件事**从第一天起就按生产标准做**，否则以后转生产要推倒重来：

1. **Agent IR 格式稳定且带版本号**（`apiVersion: clearbox/v1`），画布只是 IR 的编辑器。
2. **插件五项契约不打折**：节点定义、执行器、类型转换器、追踪映射、代码生成模板。
3. **追踪事件字段对齐 OpenTelemetry GenAI 规范**，以后换存储、接 Langfuse 只是加个导出器。

---

## 6. 开源策略

### 6.1 许可证：Apache-2.0
- 对个人、高校、企业都友好，便于传播和二次开发。
- 含专利授权条款，企业法务更容易放行。
- 课程内容可以单独用 **CC BY-SA 4.0**，鼓励改编后再分享。

> [!NOTE]
> 将来如果要做商业化，建议走"开源核心 + 云托管服务"，而不是改许可证。核心仓库保持 Apache-2.0，社区信任才能长期维持。

### 6.2 仓库结构（Monorepo）

以仓库实际目录为准，每个目录的 `README.md` 说明其职责与边界。

```
clearbox/
├── AGENTS.md                # AI 编码助手的项目约定
├── GLOSSARY.md              # 术语表（规范用语）
├── README.md / README.en.md
├── ROADMAP.md · CONTRIBUTING.md · SECURITY.md · CODE_OF_CONDUCT.md · LICENSE
├── .github/                 # Issue / PR 模板
├── docs/
│   ├── product/             # 产品方案：愿景、MVP 范围
│   ├── acceptance/          # 验收标准与验收报告
│   ├── adr/                 # 架构决策记录
│   ├── design/              # 交互与视觉设计稿
│   ├── dev/                 # 开发者文档：架构、插件开发、课程编写
│   └── user/                # 用户文档
├── apps/
│   ├── web/                 # 前端：画布、课程引擎、透明面板
│   └── server/              # 后端：编译、编排、课程服务、模型网关
├── packages/
│   ├── spec/                # Agent IR 的 JSON Schema（单一事实来源）
│   ├── plugin-sdk-py/       # Python 插件 SDK（@clearbox.node 装饰器、契约测试）
│   └── canonical-types/     # 规范数据类型 + 转换器测试套件
├── plugins/
│   ├── native/
│   ├── langchain/
│   └── llamaindex/
├── lessons/                 # 课程内容（CC BY-SA 4.0）
├── examples/                # 示例 Agent IR
└── scripts/                 # 仓库级脚本
```

### 6.3 社区飞轮

```mermaid
flowchart LR
    A["学习者用课程入门"] --> B["讲师用它上课 / 录视频"]
    B --> C["更多学习者"]
    C --> D["进阶用户贡献课程"]
    C --> E["开发者贡献框架插件"]
    D --> A
    E --> F["支持的框架更多"]
    F --> C
```

为了让飞轮转起来，MVP 就要准备好：
- **贡献课程**比贡献代码更容易：只写 YAML + 录制回放，有模板和校验命令 `clearbox lesson validate`。
- **贡献插件**有脚手架：`clearbox plugin new crewai`，附契约测试 `clearbox plugin test`。
- `good first issue` 标签：比如"给某个节点补充新手解释"——零代码也能贡献。
- 文档、课程**中英双语**，中文社区先行（这是相对 Langflow / Flowise 的差异化机会）。

---

## 7. 12 周里程碑

| 周 | 里程碑 | 交付物 | 验收 |
|---|---|---|---|
| 1–2 | **地基** | Agent IR Schema、规范类型、插件 SDK 雏形、原生插件 3 个节点 | 命令行能运行一个 YAML 定义的聊天 Agent |
| 3–4 | **画布** | 拖拽 / 连线 / 类型着色 / 配置表单自动生成 / 运行 | 画布上拖出聊天 + 记忆 Agent 并运行 |
| 5–6 | **透明** | 追踪时间线、Prompt 拼装透视、X 光数据流、成本显示 | 能看清每一段 Prompt 来自哪里 |
| 7–8 | **多框架** | LangChain + LlamaIndex 插件、Worker 进程隔离、实现切换器 | 同一检索节点切换框架后结果可对比 |
| 9–10 | **课程** | 课程引擎、录制回放、8 节解剖课、积木模式与展开 | 无 Key 完成全部课程 |
| 11 | **代码透明** | 代码视图、导出可运行项目 | 导出的项目 `python main.py` 可直接运行 |
| 12 | **发布** | 文档站、演示视频、安装包、贡献指南 | 发布 v0.1，在 GitHub、掘金、V2EX、知乎、Hacker News 发帖 |

**团队建议**：2 名全栈 + 1 名前端（画布交互）+ 0.5 名课程设计者。一个人做也可以，周期大约翻倍，建议砍掉 LlamaIndex 插件和 X 光动画。

### 8 节解剖课（第 9–10 周）
1. 最简聊天：大模型到底是什么
2. 加上记忆：为什么它会"忘事"
3. RAG：让它学会查资料
4. 工具调用：让它学会动手
5. ReAct：思考 → 行动 → 观察
6. 先规划后执行：复杂任务怎么拆
7. 护栏：怎么防止它乱说
8. 毕业项目：综合 Agent + 导出代码

---

## 8. 从教学到生产的演进路线

```mermaid
flowchart LR
    V01["v0.1 教学 MVP<br/>本地单机<br/>3 个插件 8 节课"] --> V03["v0.3 深度教学<br/>断点 / 时间回溯<br/>框架对比实验台<br/>LangGraph / CrewAI 插件"]
    V03 --> V05["v0.5 过渡<br/>专家模式<br/>自定义代码节点<br/>评估与测试集"]
    V05 --> V10["v1.0 生产<br/>发布为 API / MCP / A2A<br/>Postgres / 容器化 Worker<br/>权限 / 审批 / 密钥管理"]
    V10 --> V2["v1.x+<br/>云托管 / 团队协作<br/>生产监控 / 插件市场"]
```

**v0.5 是关键的过渡点**：评估与测试集既是教学功能（"你的改动让效果变好还是变差？"），也是上生产前必需的功能，能把学习者自然带向生产使用。

---

## 9. 风险与应对（MVP 阶段）

| 风险 | 应对 |
|---|---|
| 范围蔓延，想加生产功能 | 第 2 节的"推迟"清单写进 `ROADMAP.md`，PR 不符合 MVP 范围就打上 `post-mvp` 标签 |
| 录制回放与真实模型行为不一致 | 回放时明确标注"录制结果"；每节课至少有一步引导用户切换到真实模型体验差异 |
| LangChain / LlamaIndex 版本变化快 | 插件锁定版本 + CI 每周跑契约测试，失败自动提 Issue |
| 课程质量参差 | 官方 8 节课精心打磨作为样板；社区课程需通过 `validate` 和人工审核 |
| 同类开源项目抢先 | 差异化聚焦"教学 + 透明 + 中文"，不和 Dify / Langflow 拼功能数量 |

---

## 10. 决策记录

| 事项 | 结论 |
|---|---|
| 节奏 | 教学版 MVP 优先，再转生产 |
| 开源 | 是，代码 Apache-2.0，课程 CC BY-SA 4.0 |
| 前端形态 | ✅ 纯 Web，本地启动后浏览器打开 |
| 首批框架 | ✅ LangChain + LlamaIndex + 原生实现 |
| 开发方式 | 交由外部开发团队实现，按 [验收标准](../acceptance/acceptance-criteria.md) 分里程碑验收 |
| 项目名称 | ✅ Clearbox（明盒）；PyPI 包名 `clearbox-agent`，命令行 `clearbox`，IR 版本前缀 `clearbox/v1` |
