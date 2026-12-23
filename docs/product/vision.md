# Clearbox（明盒）：可视化、透明、跨框架的 Agent 构建平台设计方案

> 一句话定位：**看得见的 Agent。** Clearbox 与 Blackbox（黑盒）相对：把"黑盒 Agent"拆成看得见、摸得着、可拖拽的能力积木，并且这些积木可以来自任何框架。

---

## 1. 问题与机会

### 1.1 初学者构建 Agent 的四个"不透明"

| 不透明点 | 具体表现 |
|---|---|
| **概念不透明** | Chain、Agent、Tool、Memory、RAG、ReAct、Graph……术语多，不知道它们之间的关系 |
| **框架不透明** | LangChain、LlamaIndex、CrewAI、AutoGen、LangGraph 各说各话，不知道该选哪个，学了一个换一个就要重学 |
| **过程不透明** | Agent 跑起来以后，到底给大模型发了什么 Prompt？为什么调用了这个工具？为什么死循环？完全看不见 |
| **成本不透明** | 一次对话花了多少 Token、多少钱、慢在哪一步，都不知道 |

### 1.2 现有产品为什么不够

| 产品 | 优点 | 不足 |
|---|---|---|
| Dify / Coze | 上手快，应用化强 | 自有运行时，**封装成黑盒**；学到的东西没法迁移到代码 |
| Langflow / Flowise | 可视化 LangChain | **绑定单一框架**；节点就是类名，对初学者仍然晦涩 |
| n8n | 工作流强大 | Agent 只是其中一种节点，不讲 Agent 原理 |
| 直接写代码 | 最灵活 | 学习曲线陡，调试靠 print |

**机会点**：做一个**跨框架 + 白盒 + 会教学**的构建平台。别人追求"把复杂性藏起来"，我们追求**"让复杂性按需可见"**。

---

## 2. 核心设计理念

1. **能力优先，框架其次**：用户拖的是"记忆""检索""规划"这样的**能力**，框架只是能力的**实现方式**，可以随时切换。
2. **一切可见**：结构、数据、过程、代码、成本，五层透明。
3. **渐进披露**：新手只看到 5 个大积木，进阶后才展开成 50 个细粒度节点，专家可以直接改代码。
4. **可逃逸**：画布上的任何东西都能一键导出为真实的框架代码，**不锁定**用户。
5. **标准协议优先**：工具走 MCP，Agent 间通信走 A2A，可观测性走 OpenTelemetry GenAI 规范。

---

## 3. 核心创新：Agent 解剖学 + 统一中间表示（Agent IR）

这是整个方案的地基。要让"所有框架都能变成插件"，必须先有一个**与框架无关的公共语言**。

### 3.1 Agent 解剖图：10 类能力原语

不论哪个框架，一个 Agent 都可以拆成以下几类器官：

```mermaid
graph TD
    A["🧠 Agent"] --> M["模型 Model<br/>大脑：LLM / Embedding"]
    A --> P["提示 Prompt<br/>人设、指令、模板"]
    A --> ME["记忆 Memory<br/>短期对话 / 长期记忆"]
    A --> K["知识 Knowledge<br/>加载、切分、索引、检索"]
    A --> T["工具 Tool<br/>函数、API、MCP"]
    A --> R["推理 Reasoning<br/>ReAct / CoT / Plan-Execute / Reflection"]
    A --> C["流程 Control<br/>路由、循环、并行、人工审批"]
    A --> MA["协作 Multi-Agent<br/>主管、群聊、交接"]
    A --> G["护栏 Guardrail<br/>输入输出校验、权限"]
    A --> O["观测 Observe<br/>追踪、评估、成本"]
```

这 10 类就是组件库的一级分类，**也是新手的第一堂课**。

### 3.2 Agent IR（统一中间表示）

画布上画出来的东西，本质上是一份**与框架无关的 Agent Spec**（类似深度学习里的 ONNX）。框架插件负责把 Spec 中的节点"翻译"到自己的实现上。

```yaml
# agent.clearbox.yaml  —— 画布的真实存储格式，可读、可 diff、可 Git 管理
apiVersion: clearbox/v1
kind: Agent
metadata:
  name: 客服助手
spec:
  state:                          # 全局状态（借鉴 LangGraph 的 State 思想）
    messages: { type: MessageList }
    docs:     { type: DocumentList }
  nodes:
    - id: retriever
      capability: knowledge.retrieve        # 能力（稳定）
      impl: llamaindex/VectorIndexRetriever # 实现（可切换）
      config: { top_k: 4, index: "faq_index" }
    - id: brain
      capability: reasoning.react
      impl: langchain/create_agent
      config:
        model: { ref: "models/gpt-4o-mini" }
        tools: [ "mcp://weather/get_weather", "tools/order_lookup" ]
    - id: guard
      capability: guardrail.output
      impl: native/regex_pii_filter
  edges:
    - { from: input,     to: retriever, map: { query: "$.messages[-1].content" } }
    - { from: retriever, to: brain,     map: { context: "$.docs" } }
    - { from: brain,     to: guard }
    - { from: guard,     to: output }
```

**关键点**：`capability` 和 `impl` 分离。用户把检索节点的 `impl` 从 `llamaindex/...` 换成 `langchain/...`，其他一切不变——这就是"框架即插件"的落地方式。

### 3.3 统一数据类型（连线的"颜色"）

跨框架拼接最大的难题是数据格式不同（LangChain 的 `Document` ≠ LlamaIndex 的 `Node`）。解决方案：

- 平台定义一套**规范类型**：`Message`、`MessageList`、`Document`、`ToolCall`、`ToolResult`、`Embedding`、`State`、`Text`、`JSON`。
- 每种类型在画布上有**固定颜色**的端口，同色才能连，新手一眼就懂。
- 每个插件必须提供**双向转换器**（`to_canonical` / `from_canonical`）。
- 类型兼容但格式不同时，画布**自动插入一个半透明的"转换器"小节点**，点开能看到转换前后的数据——转换本身也是透明的。

---

## 4. 插件体系设计

### 4.1 三级插件粒度

```mermaid
graph LR
    F["框架插件<br/>如 LangChain Pack"] --> C1["能力包<br/>文档加载器 ×120"]
    F --> C2["能力包<br/>文本切分器 ×8"]
    F --> C3["能力包<br/>Agent 构造器"]
    C2 --> N1["节点<br/>RecursiveCharacterSplitter"]
    C2 --> N2["节点<br/>MarkdownHeaderSplitter"]
```

不同框架的"招牌能力"自然成为各自插件的亮点：

| 框架 | 插件主打的能力原语 |
|---|---|
| LangChain | 海量集成：文档加载器、切分器、工具、模型接入 |
| LangGraph | 有状态图执行、检查点、人工介入、时间回溯 |
| LlamaIndex | 索引构建、高级检索（混合、重排、子问题拆解） |
| CrewAI | 角色化多 Agent（角色、目标、任务分派） |
| AutoGen / AG2 | 群聊式多 Agent、代码执行 Agent |
| OpenAI Agents SDK / Google ADK | 轻量 Agent、Handoff 交接、Guardrail |
| DSPy | Prompt 自动优化（作为"优化器"节点） |
| Haystack / Semantic Kernel / Mastra / PydanticAI / smolagents | 社区逐步贡献 |
| MCP（协议插件） | 任意 MCP Server 一键变成工具节点 |
| A2A（协议插件） | 远程 Agent 一键变成协作节点 |

### 4.2 插件清单（Manifest）

```yaml
# plugin.yaml
id: langchain
name: LangChain
version: 1.2.0
runtime:
  language: python
  python: ">=3.11"
  dependencies: [ "langchain>=1.0", "langchain-community" ]
provides:
  - node: langchain/RecursiveCharacterSplitter
    capability: knowledge.split
    display:
      title: 递归字符切分
      icon: scissors
      beginner_desc: "把长文章切成小段，像切面包一样，每片之间留一点重叠，避免句子被切断。"
    inputs:  { docs:   { type: DocumentList } }
    outputs: { chunks: { type: DocumentList } }
    config_schema:                      # JSON Schema → 自动生成配置表单
      chunk_size:    { type: integer, default: 1000, ui: slider, min: 100, max: 4000,
                       explain: "每片最多多少字符。太大检索不准，太小丢失上下文。" }
      chunk_overlap: { type: integer, default: 200, ui: slider }
    codegen: templates/splitter.py.j2   # 导出代码模板
    trace_mapping: callbacks/splitter.py  # 框架回调 → 统一追踪事件
    converters: converters/document.py
```

一个插件必须实现 **5 个契约**：

1. **节点定义**：输入输出端口、配置 Schema
2. **执行器**：真正调用框架代码
3. **类型转换器**：框架类型 ↔ 规范类型
4. **追踪映射**：把框架的 callback / event 翻译成统一的 OpenTelemetry Span
5. **代码生成模板**：导出成该框架的原生代码

另外鼓励提供 **教学元数据**：新手描述、参数解释、常见坑、推荐默认值。

### 4.3 插件生命周期

```mermaid
sequenceDiagram
    participant Dev as 插件开发者
    participant Mkt as 插件市场
    participant Reg as 插件注册中心
    participant W as 框架 Worker
    participant UI as 画布
    Dev->>Mkt: clearbox plugin publish
    Mkt->>Mkt: 安全扫描与契约测试
    UI->>Reg: 用户点击"安装 LlamaIndex"
    Reg->>W: 创建独立虚拟环境并安装依赖
    W-->>Reg: 上报节点清单与健康状态
    Reg-->>UI: 组件库出现新节点
```

### 4.4 降低插件开发门槛：自动适配器

市面框架太多，不可能全靠手写。提供两种"半自动"方式：

- **装饰器适配**：任何 Python/TS 函数加一个 `@clearbox.node` 装饰器，根据类型注解自动生成端口和表单。
- **AI 适配器生成器**：给定框架的文档或类名，由内置 AI 生成插件草稿，开发者再审核。这能让长尾框架快速接入。

---

## 5. "透明"的五层设计（产品灵魂）

### 5.1 结构透明：画布即架构图
- 节点按能力原语着色，一眼看出"这个 Agent 有没有记忆、有没有护栏"。
- 画布右上角一个 **"体检"面板**：自动提示"你的 Agent 没有设置最大循环次数，可能死循环""工具没有描述，模型可能不会调用"。

### 5.2 数据透明：X 光模式
- 运行时开启 **X 光模式**，连线上会有光点流动，表示数据正在传递。
- 点击任何一条线，看到这一刻经过的真实数据（消息、文档、工具参数）。
- 每个节点角标显示：耗时、Token、费用。

### 5.3 过程透明：Prompt 拼装透视 + 单步调试

**Prompt 拼装透视**是最大的亮点——初学者最大的黑盒就是"框架到底给模型发了什么"。

```
┌─────────────── 实际发送给模型的 Prompt（共 2,341 tokens）───────────────┐
│ [紫色] 系统提示   ← 来自「Prompt 节点」                      312 tok │
│ [蓝色] 工具说明   ← 框架自动根据 3 个工具生成（你没写，但它加了）  604 tok │
│ [绿色] 检索资料   ← 来自「检索节点」第 1~4 条               1,020 tok │
│ [橙色] 历史对话   ← 来自「记忆节点」最近 6 轮                 380 tok │
│ [灰色] 用户问题   ← 输入                                     25 tok │
└──────────────────────────────────────────────────────────────────────┘
```

每一段可以点击跳回来源节点。用户第一次能看清楚"框架偷偷帮我加了什么"。

**单步调试器**：
- 断点：在任意节点前暂停，查看并**修改**状态后继续。
- 时间回溯：每一步都有快照（借鉴 LangGraph Checkpoint），可以回到第 3 步换个参数重新跑。
- 推理回放：ReAct 循环以"思考 → 行动 → 观察"卡片的形式逐轮展开。

### 5.4 代码透明：画布 ⇄ 代码 双向视图
- 选中任何节点或整个画布，右侧 **"代码"标签页**实时显示等价的框架代码。
- 同一张图可以切换查看 **LangChain 版 / LlamaIndex 版 / 纯 Python 版**——这是最好的框架对比教材。
- **一键导出**：生成完整可运行项目（含 `requirements.txt`、`.env.example`、README），用户可以彻底脱离平台。

### 5.5 成本透明：成本温度计
- 每次运行显示 Token 分布饼图（哪个环节最贵）。
- 运行前预估："按当前配置，每次对话约 ¥0.03"。
- 给出优化建议："检索资料占了 44% 的 Token，可以把 top_k 从 8 改为 4"。

---

## 6. 学习体系：让平台本身就是一门课

### 6.1 三种模式，渐进披露

| 模式 | 面向 | 看到什么 |
|---|---|---|
| **积木模式** | 零基础 | 5~8 个大积木：「大脑」「知识库」「工具箱」「记忆」「护栏」。拖进来就能用，框架自动选择最佳实现 |
| **工程模式** | 初级开发者 | 展开成细粒度节点，可以选择框架实现、调参、看追踪 |
| **专家模式** | 熟练开发者 | 可写自定义代码节点、编辑 Agent IR、开发插件 |

积木可以"**双击展开**"：「知识库」积木双击后展开为「加载 → 切分 → 向量化 → 存储 → 检索 → 重排」6 个节点。**展开这个动作本身就是在教学。**

### 6.2 解剖课模板库
每个模板都是一堂互动课，附带分步动画讲解：

1. **最简聊天机器人**：只有模型 + Prompt，理解 LLM 的本质
2. **加上记忆**：对比有记忆和没记忆的区别
3. **RAG 知识问答**：理解检索增强
4. **ReAct 工具 Agent**：理解"思考-行动-观察"循环
5. **Plan-and-Execute**：理解先规划后执行
6. **Reflection 自我反思**：理解自我纠错
7. **主管-员工多 Agent**：理解协作
8. **人工审批流**：理解 Human-in-the-loop

### 6.3 框架对比实验台
把同一个能力节点用 **2~3 个框架实现并排运行**，同一批测试问题，自动对比：答案质量、耗时、Token、代码行数。帮用户用数据回答"我该选哪个框架"。

### 6.4 AI 教练
- **自然语言建图**："帮我做一个能查天气并且记得我住哪的助手" → 自动生成画布，并逐个节点解释为什么这么搭。
- **报错翻译**：把框架的晦涩报错翻译成人话，并定位到具体节点。
- **"为什么"按钮**：每个节点、每个参数旁边都有，点击获得结合当前上下文的解释。

---

## 7. 界面设计

### 7.1 主界面布局

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Clearbox    │ 客服助手 ▾ │ [积木|工程|专家]  │ ▶ 运行  ⏸ 调试  🔍X光  ⬇导出 │
├────────────┬───────────────────────────────────────────┬─────────────────┤
│ 组件库      │                                           │ 检查器           │
│ 🔍 搜索     │     ┌──────┐    ┌──────┐    ┌──────┐      │ [配置|讲解|代码|  │
│            │     │ 输入  │───▶│ 检索  │───▶│ 大脑  │      │  数据]          │
│ 🧠 模型     │     └──────┘    └──────┘    └──┬───┘      │                 │
│ 📝 提示     │                   ▲  LlamaIndex │          │ 检索节点         │
│ 💾 记忆     │                   │             ▼          │ 实现: LlamaIndex▾│
│ 📚 知识     │               ┌──────┐     ┌──────┐       │ top_k: ━━●━━ 4  │
│ 🔧 工具     │               │ 知识库│     │ 护栏  │       │ ⓘ 取回几条资料…  │
│ 🧭 推理     │               └──────┘     └──┬───┘       │                 │
│ 🔀 流程     │                                ▼          │ 🩺 体检: 2 条建议 │
│ 👥 协作     │                            ┌──────┐       │                 │
│ 🛡️ 护栏     │                            │ 输出  │       │                 │
│ 📊 观测     │                            └──────┘       │                 │
│ 筛选框架 ▾  │                                           │                 │
├────────────┴───────────────────────────────────────────┴─────────────────┤
│ 运行面板: [对话测试] [追踪时间线] [Prompt 透视] [成本] [日志]               │
│ ▏输入→▏检索 120ms▏───大脑 1.8s (2 轮 ReAct)───▏护栏 5ms▏ 共 2,341 tok ¥0.004 │
└──────────────────────────────────────────────────────────────────────────┘
```

### 7.2 关键交互细节
- **拖拽即连接**：从端口拖出连线到空白处，弹出"兼容的节点推荐"，新手不会连错。
- **实现切换器**：节点标题下方的小标签（如 `LlamaIndex`）可以点击下拉切换框架，参数会尽量自动迁移。
- **分组/子图**：选中多个节点可以打包为一个"自定义积木"，并保存到个人组件库或分享到市场。
- **对比视图**：两个版本的画布可以左右并排做可视化 diff。

---

## 8. 技术架构

### 8.1 总体架构

```mermaid
graph TB
    subgraph FE["前端 Web"]
        Canvas["可视化画布<br/>React + React Flow"]
        Insp["检查器 / 表单<br/>JSON Schema 自动渲染"]
        Code["代码视图<br/>Monaco Editor"]
        Trace["追踪 / 调试面板"]
    end

    subgraph CP["控制平面"]
        API["API 网关"]
        Compiler["图编译器<br/>画布 → Agent IR → 执行计划"]
        Orchestrator["编排引擎<br/>状态机 / 检查点 / 断点"]
        Registry["插件注册中心"]
        Codegen["代码生成器"]
        Coach["AI 教练服务"]
    end

    subgraph RT["运行时平面"]
        W1["LangChain Worker<br/>独立虚拟环境"]
        W2["LlamaIndex Worker"]
        W3["CrewAI Worker"]
        W4["Native / 自定义代码 Worker<br/>沙箱"]
        MCP["MCP 客户端网关"]
    end

    subgraph DATA["数据层"]
        DB["元数据库 Postgres"]
        Vec["向量库 pgvector / Qdrant"]
        OT["追踪存储<br/>OpenTelemetry + ClickHouse"]
        Vault["密钥保险箱"]
    end

    Canvas --> API
    Insp --> API
    Trace --> API
    API --> Compiler --> Orchestrator
    Orchestrator -- "gRPC + 规范类型" --> W1
    Orchestrator --> W2
    Orchestrator --> W3
    Orchestrator --> W4
    Orchestrator --> MCP
    W1 -. "Span" .-> OT
    W2 -. "Span" .-> OT
    Registry --> W1
    Registry --> W2
    Orchestrator --> DB
    Codegen --> Registry
```

### 8.2 关键技术决策

| 问题 | 决策 | 理由 |
|---|---|---|
| **多框架依赖冲突** | 每个框架插件运行在**独立 Worker 进程**（uv 虚拟环境 / 容器），通过 gRPC 通信 | LangChain 与 CrewAI 等经常有依赖版本冲突，进程隔离彻底解决 |
| **谁来编排流程** | 平台自有轻量编排引擎负责控制流（路由、循环、并行、断点），框架只负责"单个节点内部的能力" | 跨框架拼接时必须有一个中立的总指挥；同时保证调试、断点、回溯能力统一 |
| **整段交给框架** | 支持"**托管子图**"：一组节点可整体交给 LangGraph / CrewAI 原生执行 | 保留框架原生特性和性能，避免抽象泄漏 |
| **可观测性** | 统一采用 OpenTelemetry GenAI 语义规范 | 行业标准，也能对接 Langfuse、LangSmith、Phoenix 等外部平台 |
| **工具生态** | 工具统一走 MCP | 一次接入，所有框架共用 |
| **前端画布** | React Flow（xyflow） | 成熟、性能好、生态丰富 |
| **存储格式** | Agent IR 用 YAML 文本存储 | 可读、可 Git 管理、可 diff、可被 AI 生成 |

### 8.3 一次运行的完整链路

```mermaid
sequenceDiagram
    participant U as 用户
    participant C as 画布
    participant O as 编排引擎
    participant L as LlamaIndex Worker
    participant G as LangChain Worker
    participant T as 追踪存储
    U->>C: 输入问题并点击运行
    C->>O: 提交 Agent IR 与输入
    O->>O: 编译为执行计划并创建检查点
    O->>L: 执行检索节点 输入为规范类型
    L->>L: 转为框架类型 调用框架 转回规范类型
    L-->>T: 上报 Span 含耗时和数据
    L-->>O: 返回 DocumentList
    O->>G: 执行 ReAct 节点
    G-->>T: 上报每轮思考 工具调用 完整 Prompt
    G-->>O: 返回消息
    O-->>C: 实时推送每一步事件 WebSocket
    C-->>U: X 光动画 追踪时间线 Prompt 透视
```

---

## 9. 发布与集成

画布做好的 Agent 可以一键发布为：

- **REST / 流式 API**（附 OpenAPI 文档）
- **MCP Server**（让 Claude、Cursor 等客户端直接调用你的 Agent）
- **A2A Agent**（被其他 Agent 调用）
- **网页聊天组件**（一段 `<script>` 嵌入任何网站）
- **飞书 / 钉钉 / 企业微信 / Slack 机器人**
- **独立代码项目**（彻底脱离平台）

---

## 10. 风险与应对

| 风险 | 应对 |
|---|---|
| 框架迭代快，插件频繁失效 | 插件版本锁定 + 契约测试自动化 + AI 辅助升级适配；用户项目锁定插件版本 |
| 抽象泄漏：统一抽象表达不了框架的特色功能 | 提供"原生节点"和"托管子图"逃逸口，不强求所有功能都统一 |
| 跨进程调用带来性能开销 | 同框架的相邻节点自动合并到同一 Worker 内执行；生产发布时可编译为单框架原生代码 |
| 用户代码 / 工具执行的安全问题 | 自定义代码在沙箱运行（gVisor / Firecracker / WASM）；工具权限声明 + 危险操作强制人工审批 |
| 平台变得和 Dify 一样复杂 | 坚持渐进披露，积木模式下界面元素严格控制数量 |
| 密钥泄露 | 统一密钥保险箱，画布与导出代码中只出现引用，不出现明文 |

---

## 11. 路线图

> [!IMPORTANT]
> 已确定节奏：**教学版 MVP 优先，然后再转生产；项目开源。** 详细的落地方案见 [mvp-plan.md](mvp-plan.md)，下面是原始的总体路线。

```mermaid
flowchart LR
    A["MVP 3 个月<br/>· 10 类能力原语<br/>· LangChain / LlamaIndex / 原生 3 个插件<br/>· 画布 + 追踪 + Prompt 透视<br/>· 代码导出<br/>· 5 个解剖课模板"] --> B["V0.5 6 个月<br/>· 插件 SDK 开放<br/>· LangGraph / CrewAI / AutoGen / OpenAI SDK<br/>· MCP 工具网关<br/>· 单步调试与时间回溯<br/>· 框架对比实验台"]
    B --> C["V1.0 12 个月<br/>· 插件市场<br/>· AI 教练<br/>· 评估与回归测试<br/>· 发布为 API / MCP / A2A<br/>· 团队协作与版本管理"]
    C --> D["长期<br/>· 社区课程体系<br/>· 企业私有化<br/>· Prompt 自动优化 DSPy<br/>· 生产监控"]
```

**MVP 的成功标准**：一个只懂一点 Python 的新人，30 分钟内能从零搭建一个 RAG + 工具调用 Agent，并且能**讲清楚**它每一步在做什么。

---

## 12. 商业模式（可选）

- **开源核心**（画布、编排引擎、插件 SDK、官方插件）：建立社区和插件生态。
- **云托管版**：免运维、托管 Worker、团队协作，按用量收费。
- **插件市场分成**：第三方高级插件、行业模板。
- **教育版**：面向高校与培训机构的课程包与教学管理后台。
- **企业版**：私有化部署、权限审计、SSO。

---

## 13. 总结：与竞品的本质区别

| 维度 | 竞品普遍做法 | Clearbox |
|---|---|---|
| 框架关系 | 绑定一个框架或自研黑盒 | **能力与实现分离，框架即插件** |
| 透明度 | 结果可见，过程是黑盒 | **结构、数据、过程、代码、成本五层透明** |
| 学习价值 | 学会用这个平台 | **学会 Agent 原理，能力可迁移到代码** |
| 锁定 | 难以迁出 | **随时导出原生代码** |
| 用户成长路径 | 单一界面 | **积木 → 工程 → 专家，三级成长** |
