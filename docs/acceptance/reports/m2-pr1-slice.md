# Clearbox M2 首个垂直切片交付说明（PR · 非完整 M2 签收）

> [!IMPORTANT]
> 本 PR 交付 M2 首个端到端垂直切片：**`M2-01`、`M2-02`、`M2-04`、`M2-05`、`M2-10`、`M2-11`**，并保留全部 59 项 M1 回归通过。**本 PR 不代表整个 M2 完成**；在 `M2-03`、`06～09`、`12`、`13` 及 `EDU-01` 全部齐备前，不打 `v0.1.0-m2` 验收 Tag。

## 1. 启动、重置与访问地址

```bash
# 1) 构建前端画布工作台
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web build

# 2) 启动本地 Studio 服务（仅绑定 127.0.0.1，NFR-06）
uv run --no-sync clearbox up --host 127.0.0.1 --port 8765 --db .clearbox/demo-m2.sqlite

# 访问 URL：http://127.0.0.1:8765/
# API 文档：http://127.0.0.1:8765/docs

# 重置演示数据库（请勿整体删除 .clearbox，以免误删独立验收目录）
rm -f .clearbox/demo-m2.sqlite .clearbox/demo-m2.sqlite-wal .clearbox/demo-m2.sqlite-shm
```

> [!NOTE]
> 升级兼容提醒：如本机存在 r4 阶段遗留且含未恢复 `<db>.pending-finals.jsonl` 的旧测试库，请先备份并在 r4 版本解锁完成恢复后再切换至 r5/M2 运行。

## 2. 本 PR 已交付项与证据

| 编号 | 本 PR 交付内容 | 验证结果 |
|---|---|---|
| `M2-01` | 空白画布支持拖拽/点击添加记忆、提示、模型节点并连线；不同节点 ID 按“显式 → role → 同名 → 唯一同能力候选”绑定录制；多候选返回 `recording_binding_ambiguous` 由用户选择；真实无 Key 回放运行 A1/A2/B1 | ✅ `test_m2_01_*` + 浏览器实测（`记住了。` / `小明。` / `没有名字信息。`，版本 `1/2/1`） |
| `M2-02` | `Message → Text` 与标量端口重复接入（含 `read` 冲突）前后端双重阻止，显示两端类型或冲突原因，原 IR 不变 | ✅ `test_m2_02_*` + `irHelpers.test.ts` |
| `M2-04` | 参数表单完全由插件 `config_schema` 动态生成（滑块+数字联动、下拉、文本、可选 `max_tokens`）；越界值即时 `aria-invalid` 提示并阻止运行，后端同样返回 HTTP 422 | ✅ `test_m2_02_04_05_11_*` + `irHelpers.test.ts` + 浏览器实测 |
| `M2-05` | 移动节点写入 `layout.nodes`、保存到 SQLite 与本地草稿、刷新恢复、导出 `.yaml`、清空后校验导入，保留节点 ID、布局、配置、连线与提交规则 | ✅ `test_m2_02_04_05_11_*` + `irHelpers.test.ts` + 浏览器实测 |
| `M2-10` | SQLite 持久化每次运行不可变的 `ir_snapshot`、`plan` 与 `captured_requests`（含后端关联来源区间）；Prompt 透视点击系统提示/历史消息/用户输入可回溯源节点、执行 ID 与会话版本；删除或修改节点后仍准确显示历史快照状态 | ✅ `test_m2_01_and_m2_10_*` + 浏览器实测（删 `prompt` 后显示“节点已从画布删除（当前展示历史快照）”） |
| `M2-11` | 修改 `temperature=0.5` 返回明确 `replay_miss`（`$.temperature`、`0 → 0.5`、0 次外网请求），并提供“恢复默认值并重跑”与“另存副本保留编辑” | ✅ `test_m2_02_04_05_11_*` + 浏览器实测 |
| `NFR-02` | 本机清缓存加载可交互页面耗时 | 实测 `domInteractive - fetchStart` = **217 ms**（门槛 ≤ 2000 ms） |
| `NFR-03` | 20 次连续真实 HTTP + 独立 Worker 标准路径运行（0 失败） | 中位 **9.27 ms**、P95 **9.91 ms**、最大 **9.96 ms**（门槛 ≤ 3000 ms） |
| `NFR-06` | 默认仅监听 `127.0.0.1`；拒绝非回环 `Host` 与跨源变更 `Origin`（HTTP 403） | ✅ `test_nfr_06_loopback_host_and_origin_guard` |
| `ARCH-1`～`5` & M1 回归 | 全部 59 项 M1 测试 + 5 项 M2 API 测试通过；覆盖率均 ≥ 80%（`spec` 94.78%、`canonical-types` 96.42%、`plugin-sdk-py` 82.92%、`apps/server` 87.69%）；`plugins/native` 契约通过；独立导出 `equal: true` | ✅ 64/64 + 3/3 前端单测 + 0 漏洞 |
| `DOD-03` | 新增界面文案中英双语（`apps/web/src/i18n/messages.ts`），切换语言不重置画布和运行状态；`/api/catalog` 补充节点与参数中英文说明 | ✅ `test_m2_catalog_bilingual_metadata_dod_03` + 浏览器 EN/ZH 实测 |
| `NFR-11` | Python 3.11 / 3.12 兼容性（待 PR CI 双版本矩阵确认） | 本地 Py 3.12 通过，CI 验证双版本 |

## 3. 待后续 PR 完成（完整 M2 剩余项）

- `M2-03`：SDK 测试实现跨内部表示的转换器标记与检查视图
- `M2-06`：50 次连续编辑撤销 / 重做历史栈
- `M2-07`：从端口拖到空白处弹出兼容节点推荐菜单
- `M2-08`：20 节点分支图确定性自动布局
- `M2-09`：01 课《最简聊天》完整引导步骤（预测、操作检测、观察、小测与甲/乙分支）
- `M2-12`：浏览器重开恢复课程进度与课程版本升级检测
- `M2-13`：完整首批节点与参数“为什么”交互走查截图
- `NFR-12` / `NFR-13` / `NFR-14`：多浏览器矩阵（Edge / Firefox / Safari）与纯键盘端到端走查
- `EDU-01`：至少两名未参与开发的新手独立完成首课并定位真实请求，提交匿名观察与阻断整改
- **待人工补录**：真实桌面 3～5 分钟 M2 画布操作录屏（本次已附浏览器分步自动化截图验证）

## 4. 新增架构决策

- [ADR-0009：画布工作台直接编辑 Agent IR 与运行快照](../../adr/0009-canvas-ir-studio-and-binding.md)
