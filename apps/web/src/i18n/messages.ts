import type { Locale } from "../types/ir";

export interface Messages {
  appName: string;
  skipToCanvas: string;
  replayOfflineBadge: string;
  agentNameLabel: string;
  recordingLabel: string;
  save: string;
  saveCopy: string;
  savedToast: string;
  savedCopyToast: string;
  run: string;
  running: string;
  clearCanvas: string;
  loadF01: string;
  exportYaml: string;
  importYaml: string;
  switchLang: string;
  libraryHeading: string;
  librarySub: string;
  addNodeBtn: string;
  boundaryInputs: string;
  boundaryOutputs: string;
  savedAgentsHeading: string;
  noSavedAgents: string;
  loadAgent: string;
  deleteAgent: string;
  emptyCanvasTitle: string;
  emptyCanvasBody: string;
  emptyCanvasHint: string;
  tabConfig: string;
  tabRun: string;
  tabLens: string;
  tabIr: string;
  noNodeSelected: string;
  nodeIdLabel: string;
  capabilityLabel: string;
  implLabel: string;
  deleteNode: string;
  inputsHeading: string;
  outputsHeading: string;
  configHeading: string;
  noConfigParams: string;
  whyToggle: string;
  defaultPrefix: string;
  requiredLabel: string;
  optionalUnset: string;
  resetDefaults: string;
  resetDefaultsAndRerun: string;
  saveCopyKeepEdits: string;
  bindingHeading: string;
  bindingAutoUnique: string;
  bindingExact: string;
  bindingAmbiguous: string;
  bindingSelectPlaceholder: string;
  configInvalidBlock: string;
  rangeHint: (min?: number, max?: number) => string;
  questionLabel: string;
  questionPlaceholder: string;
  quickFillHeading: string;
  sessionLabel: string;
  newSession: string;
  branchLabel: string;
  branchAll: string;
  sendTurn: string;
  resultHeading: string;
  statusSucceeded: string;
  statusFailed: string;
  statusTimedOut: string;
  statusCancelled: string;
  statusLimitExceeded: string;
  answerLabel: string;
  sessionVersionLabel: string;
  outboundZero: string;
  firstDiffLabel: string;
  expectedLabel: string;
  actualLabel: string;
  sessionMessagesHeading: string;
  noSessionMessages: string;
  runHistoryHeading: string;
  noRunsYet: string;
  inspectSnapshot: string;
  lensHeading: string;
  lensNoRequest: string;
  lensOfflineNote: string;
  lensLogicalNode: string;
  lensTurn: string;
  lensShowRaw: string;
  lensHideRaw: string;
  lensCopyJson: string;
  lensCopied: string;
  lensSpanHint: string;
  lensProvenanceHeading: string;
  lensSourceSystem: string;
  lensSourceHistory: string;
  lensSourceUser: string;
  lensOriginNode: string;
  lensOriginExec: string;
  lensOriginField: string;
  lensOriginSession: string;
  lensOriginPort: string;
  lensSnapshotMatch: string;
  lensSnapshotModified: string;
  lensSnapshotDeleted: string;
  lensSnapshotMoved: string;
  lensLocateNode: string;
  lensHistoricalNotice: string;
  irHeading: string;
  irSubtitle: string;
  irCopy: string;
  irDownload: string;
  irImportTitle: string;
  irImportHint: string;
  irImportPlaceholder: string;
  irImportConfirm: string;
  irImportCancel: string;
  irValidateOk: string;
  irValidateErrors: string;
  edgeBlockedTitle: string;
  dismiss: string;
  roleUser: string;
  roleAssistant: string;
  roleSystem: string;
  roleTool: string;
  edgeTypeMismatch: (srcType: string, dstType: string) => string;
  edgeDuplicateScalar: (existing: string, dst: string) => string;
  edgeInputToOutputOnly: string;
  edgeCommitSynced: string;
  nodeReadStateHint: string;
  presetLoaded: string;
  canvasCleared: string;
  sessionReset: string;
  configOutOfRange: (field: string, min?: number, max?: number) => string;
  configRequiredMissing: (field: string) => string;
  configIntegerInvalid: (field: string) => string;
  portRequired: string;
  portOptional: string;
  deleteEdgeHint: string;
  inputNodeTitle: string;
  outputNodeTitle: string;
  inputNodeDesc: string;
  outputNodeDesc: string;
}

const zh: Messages = {
  appName: "Clearbox 明盒",
  skipToCanvas: "跳到画布工作区",
  replayOfflineBadge: "回放模式 · 0 次外网请求",
  agentNameLabel: "Agent 名称",
  recordingLabel: "录制",
  save: "保存",
  saveCopy: "另存副本",
  savedToast: "已保存到本地数据库",
  savedCopyToast: "已另存为新副本，原编辑已保留",
  run: "运行",
  running: "运行中…",
  clearCanvas: "清空画布",
  loadF01: "载入 F01 样例",
  exportYaml: "导出 YAML",
  importYaml: "导入 YAML",
  switchLang: "EN",
  libraryHeading: "能力节点",
  librarySub: "拖拽到画布，或点击添加",
  addNodeBtn: "添加",
  boundaryInputs: "输入端口",
  boundaryOutputs: "输出端口",
  savedAgentsHeading: "已保存的 Agent",
  noSavedAgents: "暂无已保存记录",
  loadAgent: "载入",
  deleteAgent: "删除",
  emptyCanvasTitle: "从空白画布开始搭建",
  emptyCanvasBody:
    "从左侧添加「对话缓冲记忆」「提示模板」「对话模型」，依次连接端口后即可运行两轮“记住名字”实验。",
  emptyCanvasHint: "也可以点击顶部「载入 F01 样例」直接打开标准画布。",
  tabConfig: "参数",
  tabRun: "运行",
  tabLens: "请求透视",
  tabIr: "IR YAML",
  noNodeSelected: "在画布上点击任意节点，查看它的参数说明、默认值与录制绑定。",
  nodeIdLabel: "节点 ID",
  capabilityLabel: "能力原语",
  implLabel: "实现",
  deleteNode: "删除节点",
  inputsHeading: "输入端口",
  outputsHeading: "输出端口",
  configHeading: "参数配置（来自插件 Schema）",
  noConfigParams: "该节点没有可调参数。",
  whyToggle: "为什么这样设？",
  defaultPrefix: "默认值：",
  requiredLabel: "必填",
  optionalUnset: "未设置（留空不写入请求）",
  resetDefaults: "恢复默认值",
  resetDefaultsAndRerun: "恢复默认值并重跑",
  saveCopyKeepEdits: "另存副本保留编辑",
  bindingHeading: "录制节点绑定",
  bindingAutoUnique: "已按唯一同能力候选自动绑定",
  bindingExact: "已匹配同名 / 显式绑定",
  bindingAmbiguous: "存在多个候选，请先手动选择录制逻辑节点：",
  bindingSelectPlaceholder: "请选择逻辑节点",
  configInvalidBlock: "存在越界或无效参数，已阻止运行。请修正高亮字段。",
  rangeHint: (min, max) =>
    min !== undefined && max !== undefined ? `范围 ${min} ～ ${max}` : min !== undefined ? `≥ ${min}` : max !== undefined ? `≤ ${max}` : "",
  questionLabel: "本轮用户输入",
  questionPlaceholder: "例如：我叫小明。",
  quickFillHeading: "快捷实验输入",
  sessionLabel: "会话 ID",
  newSession: "新建会话",
  branchLabel: "录制分支",
  branchAll: "自动（按请求匹配）",
  sendTurn: "运行本轮",
  resultHeading: "本次运行结果",
  statusSucceeded: "成功",
  statusFailed: "失败",
  statusTimedOut: "超时",
  statusCancelled: "已取消",
  statusLimitExceeded: "触及上限",
  answerLabel: "模型回复",
  sessionVersionLabel: "会话版本",
  outboundZero: "回放模式 · 0 次外部出站",
  firstDiffLabel: "首个差异字段",
  expectedLabel: "录制期望",
  actualLabel: "本次实际",
  sessionMessagesHeading: "当前会话已提交历史",
  noSessionMessages: "新会话为空列表（version 0）。",
  runHistoryHeading: "历史运行快照",
  noRunsYet: "还没有运行记录。",
  inspectSnapshot: "查看该次请求",
  lensHeading: "Prompt 透视 · 真实业务请求",
  lensNoRequest: "运行一次 Agent 后，这里会展示模型网关收到的完整请求与每段文字来源。",
  lensOfflineNote: "回放模式 · 模型网关未发出任何外部网络请求",
  lensLogicalNode: "录制逻辑节点",
  lensTurn: "轮次",
  lensShowRaw: "查看原始 JSON",
  lensHideRaw: "收起原始 JSON",
  lensCopyJson: "复制 JSON",
  lensCopied: "已复制",
  lensSpanHint: "点击任意消息片段，回溯它的生成节点、配置或历史会话来源：",
  lensProvenanceHeading: "片段来源回溯",
  lensSourceSystem: "系统提示",
  lensSourceHistory: "历史消息",
  lensSourceUser: "本轮用户输入",
  lensOriginNode: "运行当时源节点",
  lensOriginExec: "执行 ID",
  lensOriginField: "来源字段",
  lensOriginSession: "会话快照",
  lensOriginPort: "来源端口",
  lensSnapshotMatch: "与当前画布一致",
  lensSnapshotModified: "节点配置自运行时已修改（当前展示历史快照）",
  lensSnapshotDeleted: "节点已从画布删除（当前展示历史快照）",
  lensSnapshotMoved: "节点位置自运行时已移动（内容一致）",
  lensLocateNode: "定位到画布节点",
  lensHistoricalNotice: "正在查看历史运行快照，内容不会因画布后续修改或删除而改变。",
  irHeading: "Agent IR（唯一事实来源）",
  irSubtitle: "画布状态与下列 clearbox/v1 YAML 实时同步，不存在隐藏状态。",
  irCopy: "复制 YAML",
  irDownload: "下载 .yaml",
  irImportTitle: "导入 Agent IR YAML",
  irImportHint: "粘贴或上传 clearbox/v1 YAML 文件。校验通过后将完整恢复节点 ID、位置、配置与连线。",
  irImportPlaceholder: "apiVersion: clearbox/v1\nkind: Agent\n...",
  irImportConfirm: "校验并导入",
  irImportCancel: "取消",
  irValidateOk: "IR 校验通过",
  irValidateErrors: "发现校验错误",
  edgeBlockedTitle: "连线已阻止（原 IR 未改变）",
  dismiss: "关闭",
  roleUser: "用户",
  roleAssistant: "助手",
  roleSystem: "系统",
  roleTool: "工具",
  edgeTypeMismatch: (srcType, dstType) =>
    `端口类型不兼容：不能将 ${srcType} 连接到 ${dstType}，原画布未修改。`,
  edgeDuplicateScalar: (existing, dst) =>
    `标量输入端口 ${dst} 已有连线（来自 ${existing}），不能重复接入。`,
  edgeInputToOutputOnly: "请从左侧输出端口拖到右侧输入端口。",
  edgeCommitSynced: "已同步更新会话提交规则 (commit.messages)",
  nodeReadStateHint: "从会话状态 messages 读取历史消息",
  presetLoaded: "已载入 F01「记住名字」样例",
  canvasCleared: "已清空画布",
  sessionReset: "已切换到新的空会话（version 0）",
  configOutOfRange: (field, min, max) =>
    `${field} 超出允许范围${min !== undefined && max !== undefined ? `（${min} ～ ${max}）` : ""}。`,
  configRequiredMissing: (field) => `${field} 为必填项，不能为空。`,
  configIntegerInvalid: (field) => `${field} 必须是整数（可留空）。`,
  portRequired: "必填",
  portOptional: "可选",
  deleteEdgeHint: "点击连线选中后按 Backspace 删除",
  inputNodeTitle: "用户输入 ($input)",
  outputNodeTitle: "最终输出 ($output)",
  inputNodeDesc: "本轮进入 Agent 的问题文本入口。",
  outputNodeDesc: "Agent 返回给用户的最终回复出口。",
};

const en: Messages = {
  appName: "Clearbox Studio",
  skipToCanvas: "Skip to canvas workspace",
  replayOfflineBadge: "Replay Mode · 0 outbound calls",
  agentNameLabel: "Agent name",
  recordingLabel: "Recording",
  save: "Save",
  saveCopy: "Save copy",
  savedToast: "Saved to local SQLite",
  savedCopyToast: "Saved as a new copy with current edits preserved",
  run: "Run",
  running: "Running…",
  clearCanvas: "Clear canvas",
  loadF01: "Load F01 sample",
  exportYaml: "Export YAML",
  importYaml: "Import YAML",
  switchLang: "中文",
  libraryHeading: "Capability nodes",
  librarySub: "Drag onto the canvas or click to add",
  addNodeBtn: "Add",
  boundaryInputs: "Inputs",
  boundaryOutputs: "Outputs",
  savedAgentsHeading: "Saved Agents",
  noSavedAgents: "No saved agents yet",
  loadAgent: "Load",
  deleteAgent: "Delete",
  emptyCanvasTitle: "Start from a blank canvas",
  emptyCanvasBody:
    "Add Conversation Buffer Memory, Prompt Template, and Chat Model from the left rail, wire the ports, then run two turns to test remembering a name.",
  emptyCanvasHint: "Or click Load F01 sample in the header to open the standard graph.",
  tabConfig: "Config",
  tabRun: "Run",
  tabLens: "Prompt Lens",
  tabIr: "IR YAML",
  noNodeSelected: "Select any node on the canvas to inspect its schema parameters, defaults, and recording binding.",
  nodeIdLabel: "Node ID",
  capabilityLabel: "Capability",
  implLabel: "Implementation",
  deleteNode: "Delete node",
  inputsHeading: "Input ports",
  outputsHeading: "Output ports",
  configHeading: "Parameters (generated from plugin Schema)",
  noConfigParams: "This node has no configurable parameters.",
  whyToggle: "Why this setting?",
  defaultPrefix: "Default: ",
  requiredLabel: "Required",
  optionalUnset: "Unset (omitted from request)",
  resetDefaults: "Reset defaults",
  resetDefaultsAndRerun: "Restore defaults & rerun",
  saveCopyKeepEdits: "Save copy keeping edits",
  bindingHeading: "Recording node binding",
  bindingAutoUnique: "Auto-bound to the unique matching capability candidate",
  bindingExact: "Matched exact ID / explicit binding",
  bindingAmbiguous: "Multiple recording candidates found. Choose one before running:",
  bindingSelectPlaceholder: "Select logical node",
  configInvalidBlock: "Out-of-range or invalid parameter values blocked this run. Fix highlighted fields.",
  rangeHint: (min, max) =>
    min !== undefined && max !== undefined ? `Range ${min} to ${max}` : min !== undefined ? `≥ ${min}` : max !== undefined ? `≤ ${max}` : "",
  questionLabel: "User input for this turn",
  questionPlaceholder: "e.g. 我叫小明。",
  quickFillHeading: "Quick fixture inputs",
  sessionLabel: "Session ID",
  newSession: "New session",
  branchLabel: "Recording branch",
  branchAll: "Auto (exact match)",
  sendTurn: "Run turn",
  resultHeading: "Run result",
  statusSucceeded: "Succeeded",
  statusFailed: "Failed",
  statusTimedOut: "Timed out",
  statusCancelled: "Cancelled",
  statusLimitExceeded: "Limit exceeded",
  answerLabel: "Model reply",
  sessionVersionLabel: "Session version",
  outboundZero: "Replay Mode · 0 external outbound calls",
  firstDiffLabel: "First differing field",
  expectedLabel: "Recorded expected",
  actualLabel: "Current actual",
  sessionMessagesHeading: "Committed session history",
  noSessionMessages: "Empty session (version 0).",
  runHistoryHeading: "Historical run snapshots",
  noRunsYet: "No runs recorded yet.",
  inspectSnapshot: "Inspect request",
  lensHeading: "Prompt Lens · Actual Business Request",
  lensNoRequest: "Run an Agent once to inspect the exact gateway payload and segment-level provenance.",
  lensOfflineNote: "Replay Mode · Zero outbound network requests were made",
  lensLogicalNode: "Recording logical node",
  lensTurn: "Turn",
  lensShowRaw: "Show raw JSON",
  lensHideRaw: "Hide raw JSON",
  lensCopyJson: "Copy JSON",
  lensCopied: "Copied",
  lensSpanHint: "Click any message segment to trace its source node, config field, or session history:",
  lensProvenanceHeading: "Provenance details",
  lensSourceSystem: "System prompt",
  lensSourceHistory: "History message",
  lensSourceUser: "Current user input",
  lensOriginNode: "Source node at run time",
  lensOriginExec: "Execution ID",
  lensOriginField: "Source field",
  lensOriginSession: "Session snapshot",
  lensOriginPort: "Source port",
  lensSnapshotMatch: "Matches current canvas",
  lensSnapshotModified: "Node config modified since run (showing snapshot)",
  lensSnapshotDeleted: "Node deleted from canvas (showing snapshot)",
  lensSnapshotMoved: "Node moved since run (config unchanged)",
  lensLocateNode: "Locate node on canvas",
  lensHistoricalNotice: "Inspecting an immutable run snapshot. Later moves or deletions never rewrite history.",
  irHeading: "Agent IR (Single Source of Truth)",
  irSubtitle: "Canvas state maps 1:1 to this clearbox/v1 YAML with zero hidden state.",
  irCopy: "Copy YAML",
  irDownload: "Download .yaml",
  irImportTitle: "Import Agent IR YAML",
  irImportHint: "Paste or upload a clearbox/v1 YAML file. Valid imports restore IDs, layout, configs, and edges.",
  irImportPlaceholder: "apiVersion: clearbox/v1\nkind: Agent\n...",
  irImportConfirm: "Validate & import",
  irImportCancel: "Cancel",
  irValidateOk: "IR is valid",
  irValidateErrors: "Validation errors found",
  edgeBlockedTitle: "Connection blocked (IR unchanged)",
  dismiss: "Dismiss",
  roleUser: "User",
  roleAssistant: "Assistant",
  roleSystem: "System",
  roleTool: "Tool",
  edgeTypeMismatch: (srcType, dstType) =>
    `Incompatible port types: cannot connect ${srcType} to ${dstType}. Original IR unchanged.`,
  edgeDuplicateScalar: (existing, dst) =>
    `Scalar input port ${dst} is already wired from ${existing}. Duplicate edges are blocked.`,
  edgeInputToOutputOnly: "Connect from an output port to an input port.",
  edgeCommitSynced: "Synced session commit rules (commit.messages)",
  nodeReadStateHint: "Reads historical messages from session state 'messages'",
  presetLoaded: "Loaded F01 Remember Name sample",
  canvasCleared: "Canvas cleared",
  sessionReset: "Switched to a fresh session (version 0)",
  configOutOfRange: (field, min, max) =>
    `${field} is out of range${min !== undefined && max !== undefined ? ` (${min} to ${max})` : ""}.`,
  configRequiredMissing: (field) => `${field} is required and cannot be empty.`,
  configIntegerInvalid: (field) => `${field} must be an integer (or leave blank).`,
  portRequired: "Required",
  portOptional: "Optional",
  deleteEdgeHint: "Select an edge and press Backspace to remove",
  inputNodeTitle: "User Input ($input)",
  outputNodeTitle: "Agent Output ($output)",
  inputNodeDesc: "Entry point for the current turn's user question.",
  outputNodeDesc: "Exit point returning the assistant reply message.",
};

export function getMessages(locale: Locale): Messages {
  return locale === "en" ? en : zh;
}
