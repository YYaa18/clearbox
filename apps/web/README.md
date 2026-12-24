# apps/web：Clearbox 可视化画布工作台

基于 React 19、`@xyflow/react`、Zustand 与 Tailwind CSS v4 构建的本地优先可视化 Agent 实验台。

## 核心约束

- 画布状态即 `clearbox/v1` Agent IR（`ARCH-1`），无私有执行图或隐藏状态。
- 所有运行、校验、绑定解析与快照查询均通过同源 `/api/*` 与 `apps/server` 通信。
- 不依赖任何 Agent 框架（`ARCH-4`）。
- 全部界面文案走 `src/i18n/messages.ts`，中英双语同步维护（`DOD-03`）。

## 命令

```bash
# 安装依赖
pnpm --dir apps/web install

# 构建静态产物（供 clearbox up 托管于 http://127.0.0.1:8765/）
pnpm --dir apps/web build

# 运行前端单元测试
pnpm --dir apps/web test

# 本地开发热更新（代理 /api 到 127.0.0.1:8765）
pnpm --dir apps/web dev

# 生产依赖漏洞审计
pnpm --dir apps/web audit --prod
```
