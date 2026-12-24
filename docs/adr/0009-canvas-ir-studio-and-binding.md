# 画布工作台直接编辑 Agent IR，并持久化运行快照与录制绑定

状态：已接受

`apps/web` 采用 React + `@xyflow/react` + Zustand 构建本地优先可视化工作台，构建产物由 `clearbox up` 在 `127.0.0.1` 同源托管，并通过 `Host`/`Origin` 校验拒绝跨源状态变更（`NFR-06`）。画布状态就是 `clearbox/v1` Agent IR（`ARCH-1`），节点拖拽、连线与参数表单均直接读写 IR 对象，不维护私有执行图。

运行回放时，节点到录制 `logical_node` 的绑定按“显式指定 → 节点 `role` → 同名 ID → 唯一同能力候选”解析；出现多个候选时返回 `recording_binding_ambiguous` 由用户显式选择，绝不猜测。每次运行在 SQLite 持久化不可变的 `ir_snapshot`、`plan` 与 `captured_requests`（含经后端关联的来源区间），保证画布后续移动或删除节点后仍可准确回溯当时版本（`M2-10`）。

见[验收标准](../acceptance/acceptance-criteria.md) `ARCH-1`、`M2-01`、`M2-02`、`M2-04`、`M2-05`、`M2-10`、`M2-11`、`NFR-06`。
