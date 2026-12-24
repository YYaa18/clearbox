import { create } from "zustand";
import {
  deleteAgentApi,
  fetchAgentDetail,
  fetchAgents,
  fetchCatalog,
  fetchRunDetail,
  fetchRuns,
  fetchSession,
  resolveBindings,
  runStudioAgent,
  saveAgentApi,
  validateIR,
} from "../api/client";
import { getMessages } from "../i18n/messages";
import type {
  AgentIR,
  AmbiguousBinding,
  CatalogNode,
  CatalogResponse,
  InspectorTab,
  IRNodeSpec,
  Locale,
  RunRecord,
  SavedAgentSummary,
  ValidationIssue,
} from "../types/ir";
import {
  buildDefaultConfig,
  createEmptyIR,
  defaultNodeIdPrefix,
  getPortType,
  nextUniqueNodeId,
  parseYamlToIR,
  syncSessionCommits,
  validateNodeConfig,
} from "../utils/irHelpers";

const DRAFT_KEY = "clearbox.m2.studio.draft.v1";

export interface BannerNotice {
  kind: "error" | "info" | "success" | "warning";
  title: string;
  detail?: string;
}

interface PersistedDraft {
  ir: AgentIR;
  recordingId: string;
  branch: string | null;
  sessionId: string;
  nodeBindings: Record<string, string>;
  activeAgentId: string | null;
  locale: Locale;
}

function loadDraft(): PersistedDraft | null {
  try {
    const raw = window.localStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as PersistedDraft;
    if (!parsed?.ir?.spec || parsed.ir.apiVersion !== "clearbox/v1") return null;
    return parsed;
  } catch {
    return null;
  }
}

function persistDraft(draft: PersistedDraft): void {
  try {
    window.localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // ignore storage quota errors
  }
}

function makeSessionId(): string {
  return `sess-${Math.random().toString(36).slice(2, 8)}`;
}

interface StudioState {
  locale: Locale;
  catalog: CatalogResponse | null;
  catalogLoading: boolean;
  ir: AgentIR;
  activeAgentId: string | null;
  recordingId: string;
  branch: string | null;
  sessionId: string;
  sessionVersion: number;
  sessionMessages: Array<{ role: string; content: string; [key: string]: unknown }>;
  question: string;
  nodeBindings: Record<string, string>;
  ambiguousBindings: AmbiguousBinding[];
  resolvedBindings: Record<string, { logical_node: string; binding_source: string }>;
  selectedNodeId: string | null;
  activeTab: InspectorTab;
  isRunning: boolean;
  activeRun: RunRecord | null;
  runHistory: RunRecord[];
  savedAgents: SavedAgentSummary[];
  validationIssues: ValidationIssue[];
  banner: BannerNotice | null;
  highlightNodeId: string | null;

  init: () => Promise<void>;
  setLocale: (locale: Locale) => void;
  setActiveTab: (tab: InspectorTab) => void;
  selectNode: (nodeId: string | null) => void;
  locateNode: (nodeId: string) => void;
  setBanner: (banner: BannerNotice | null) => void;
  setAgentName: (name: string) => void;
  setRecordingId: (recordingId: string) => void;
  setBranch: (branch: string | null) => void;
  setQuestion: (q: string) => void;
  setSessionId: (sid: string) => Promise<void>;
  newSession: () => void;
  setNodeBinding: (nodeId: string, logicalNode: string) => Promise<void>;

  addNode: (implId: string, pos?: { x: number; y: number }) => string | null;
  moveNode: (nodeId: string, x: number, y: number) => void;
  deleteNode: (nodeId: string) => void;
  updateNodeConfig: (nodeId: string, key: string, value: unknown) => void;
  resetNodeDefaults: (nodeId: string) => void;
  connectEdge: (source: string, target: string) => boolean;
  deleteEdge: (from: string, to: string) => void;

  clearCanvas: () => void;
  loadPreset: (presetId: string) => Promise<void>;
  saveAgent: () => Promise<void>;
  saveAgentAsCopy: () => Promise<void>;
  loadSavedAgent: (agentId: string) => Promise<void>;
  deleteSavedAgent: (agentId: string) => Promise<void>;
  importYaml: (yamlText: string) => Promise<boolean>;

  refreshBindings: () => Promise<{ ambiguous: AmbiguousBinding[] }>;
  refreshSessionAndHistory: () => Promise<void>;
  runTurn: (overrideQuestion?: string) => Promise<void>;
  restoreDefaultsAndRerun: () => Promise<void>;
  inspectRun: (runId: string) => Promise<void>;
}

const initialDraft = typeof window !== "undefined" ? loadDraft() : null;

export const useStudioStore = create<StudioState>((set, get) => {
  const saveLocal = () => {
    const s = get();
    persistDraft({
      ir: s.ir,
      recordingId: s.recordingId,
      branch: s.branch,
      sessionId: s.sessionId,
      nodeBindings: s.nodeBindings,
      activeAgentId: s.activeAgentId,
      locale: s.locale,
    });
  };

  const getCatalogMap = (): Map<string, CatalogNode> => {
    const map = new Map<string, CatalogNode>();
    for (const n of get().catalog?.nodes || []) {
      map.set(n.node, n);
    }
    return map;
  };

  return {
    locale: initialDraft?.locale ?? "zh",
    catalog: null,
    catalogLoading: false,
    ir: initialDraft?.ir ?? createEmptyIR("记住名字"),
    activeAgentId: initialDraft?.activeAgentId ?? null,
    recordingId: initialDraft?.recordingId ?? "f01-remember-name",
    branch: initialDraft?.branch ?? "A",
    sessionId: initialDraft?.sessionId ?? "A",
    sessionVersion: 0,
    sessionMessages: [],
    question: "我叫小明。",
    nodeBindings: initialDraft?.nodeBindings ?? {},
    ambiguousBindings: [],
    resolvedBindings: {},
    selectedNodeId: null,
    activeTab: "config",
    isRunning: false,
    activeRun: null,
    runHistory: [],
    savedAgents: [],
    validationIssues: [],
    banner: null,
    highlightNodeId: null,

    init: async () => {
      document.documentElement.lang = get().locale === "en" ? "en" : "zh-CN";
      set({ catalogLoading: true });
      try {
        const [catalog, agentsRes] = await Promise.all([fetchCatalog(), fetchAgents()]);
        set({
          catalog,
          savedAgents: agentsRes.agents,
          catalogLoading: false,
        });
        await Promise.all([get().refreshSessionAndHistory(), get().refreshBindings()]);
      } catch (err) {
        set({
          catalogLoading: false,
          banner: {
            kind: "error",
            title: getMessages(get().locale).statusFailed,
            detail: err instanceof Error ? err.message : String(err),
          },
        });
      }
    },

    setLocale: (locale) => {
      document.documentElement.lang = locale === "en" ? "en" : "zh-CN";
      set({ locale });
      saveLocal();
    },

    setActiveTab: (activeTab) => set({ activeTab }),

    selectNode: (nodeId) => {
      set({ selectedNodeId: nodeId });
      if (nodeId && nodeId !== "$input" && nodeId !== "$output") {
        set({ activeTab: "config" });
      }
    },

    locateNode: (nodeId) => {
      const exists = get().ir.spec.nodes.some((n) => n.id === nodeId);
      if (!exists) return;
      set({ selectedNodeId: nodeId, highlightNodeId: nodeId });
      window.setTimeout(() => {
        if (get().highlightNodeId === nodeId) {
          set({ highlightNodeId: null });
        }
      }, 2200);
    },

    setBanner: (banner) => set({ banner }),

    setAgentName: (name) => {
      set((s) => ({
        ir: { ...s.ir, metadata: { ...s.ir.metadata, name } },
      }));
      saveLocal();
    },

    setRecordingId: (recordingId) => {
      set({ recordingId, nodeBindings: {} });
      saveLocal();
      void get().refreshBindings();
    },

    setBranch: (branch) => {
      set({ branch });
      saveLocal();
    },

    setQuestion: (question) => set({ question }),

    setSessionId: async (sessionId) => {
      const clean = sessionId.trim() || "default";
      set({ sessionId: clean });
      saveLocal();
      await get().refreshSessionAndHistory();
    },

    newSession: () => {
      const sid = makeSessionId();
      set({
        sessionId: sid,
        sessionVersion: 0,
        sessionMessages: [],
        banner: { kind: "info", title: getMessages(get().locale).sessionReset, detail: sid },
      });
      saveLocal();
    },

    setNodeBinding: async (nodeId, logicalNode) => {
      set((s) => ({
        nodeBindings: { ...s.nodeBindings, [nodeId]: logicalNode },
      }));
      saveLocal();
      await get().refreshBindings();
    },

    addNode: (implId, pos) => {
      const meta = getCatalogMap().get(implId);
      if (!meta) return null;
      const ir = get().ir;
      const existingIds = ir.spec.nodes.map((n) => n.id);
      const id = nextUniqueNodeId(defaultNodeIdPrefix(meta), existingIds);
      const config = buildDefaultConfig(meta);
      const read: Record<string, string> = {};
      const nextState = { ...ir.spec.state };
      if (meta.capability === "memory.buffer") {
        if (!nextState.messages) {
          nextState.messages = {
            type: "MessageList",
            scope: "session",
            initial: [],
            update: "append",
          };
        }
        read.history = "messages";
      }
      const nextResources = { ...ir.spec.resources };
      if (meta.capability === "model.chat" && typeof config.model === "string" && !nextResources[config.model]) {
        nextResources[config.model] = { kind: "chat", profile: "lesson-chat-v1" };
      }

      const defaultX = 240 + (ir.spec.nodes.length % 4) * 230;
      const defaultY = 120 + Math.floor(ir.spec.nodes.length / 4) * 180;
      const nodePos = pos
        ? { x: Math.round(pos.x), y: Math.round(pos.y) }
        : { x: defaultX, y: defaultY };

      const newNode: IRNodeSpec = {
        id,
        capability: meta.capability,
        impl: meta.node,
        config,
        ...(Object.keys(read).length > 0 ? { read } : {}),
      };

      const nextIR: AgentIR = {
        ...ir,
        spec: {
          ...ir.spec,
          state: nextState,
          nodes: [...ir.spec.nodes, newNode],
          resources: nextResources,
        },
        layout: {
          ...ir.layout,
          nodes: {
            ...ir.layout.nodes,
            [id]: nodePos,
          },
        },
      };
      set({ ir: nextIR, selectedNodeId: id, activeTab: "config" });
      saveLocal();
      void get().refreshBindings();
      return id;
    },

    moveNode: (nodeId, x, y) => {
      if (nodeId === "$input" || nodeId === "$output") return;
      set((s) => ({
        ir: {
          ...s.ir,
          layout: {
            ...s.ir.layout,
            nodes: {
              ...s.ir.layout.nodes,
              [nodeId]: { x: Math.round(x), y: Math.round(y) },
            },
          },
        },
      }));
      saveLocal();
    },

    deleteNode: (nodeId) => {
      set((s) => {
        const nextNodes = s.ir.spec.nodes.filter((n) => n.id !== nodeId);
        const nextEdges = s.ir.spec.edges.filter(
          (e) => !e.from.startsWith(`${nodeId}.`) && !e.to.startsWith(`${nodeId}.`)
        );
        const nextLayoutNodes = { ...s.ir.layout.nodes };
        delete nextLayoutNodes[nodeId];
        const nextBindings = { ...s.nodeBindings };
        delete nextBindings[nodeId];
        const baseIR: AgentIR = {
          ...s.ir,
          spec: {
            ...s.ir.spec,
            nodes: nextNodes,
            edges: nextEdges,
          },
          layout: {
            ...s.ir.layout,
            nodes: nextLayoutNodes,
          },
        };
        baseIR.spec.commit = syncSessionCommits(baseIR);
        return {
          ir: baseIR,
          nodeBindings: nextBindings,
          selectedNodeId: s.selectedNodeId === nodeId ? null : s.selectedNodeId,
        };
      });
      saveLocal();
      void get().refreshBindings();
    },

    updateNodeConfig: (nodeId, key, value) => {
      set((s) => ({
        ir: {
          ...s.ir,
          spec: {
            ...s.ir.spec,
            nodes: s.ir.spec.nodes.map((n) => {
              if (n.id !== nodeId) return n;
              const nextCfg = { ...n.config };
              if (value === undefined || value === "") {
                if (key === "system") {
                  nextCfg[key] = "";
                } else {
                  delete nextCfg[key];
                }
              } else {
                nextCfg[key] = value;
              }
              return { ...n, config: nextCfg };
            }),
          },
        },
      }));
      saveLocal();
    },

    resetNodeDefaults: (nodeId) => {
      const node = get().ir.spec.nodes.find((n) => n.id === nodeId);
      const meta = node ? getCatalogMap().get(node.impl) : undefined;
      if (!node || !meta) return;
      const defaults = buildDefaultConfig(meta);
      set((s) => ({
        ir: {
          ...s.ir,
          spec: {
            ...s.ir.spec,
            nodes: s.ir.spec.nodes.map((n) => {
              if (n.id !== nodeId) return n;
              const nextCfg = { ...defaults };
              if (meta.capability === "model.chat" && n.config.model) {
                nextCfg.model = n.config.model;
              }
              if (meta.capability === "prompt.template" && n.config.system !== undefined) {
                nextCfg.system = n.config.system;
              }
              return { ...n, config: nextCfg };
            }),
          },
        },
      }));
      saveLocal();
    },

    connectEdge: (source, target) => {
      const m = getMessages(get().locale);
      const ir = get().ir;
      const cmap = getCatalogMap();
      const srcType = getPortType(ir, cmap, source, "source");
      const dstType = getPortType(ir, cmap, target, "target");

      if (!srcType || !dstType) {
        set({
          banner: { kind: "error", title: m.edgeBlockedTitle, detail: m.edgeInputToOutputOnly },
        });
        return false;
      }

      if (srcType !== dstType) {
        set({
          banner: {
            kind: "error",
            title: m.edgeBlockedTitle,
            detail: m.edgeTypeMismatch(srcType, dstType),
          },
        });
        return false;
      }

      // Duplicate scalar input port check (including read-binding conflict)
      const existingEdge = ir.spec.edges.find((e) => e.to === target);
      if (existingEdge) {
        set({
          banner: {
            kind: "error",
            title: m.edgeBlockedTitle,
            detail: m.edgeDuplicateScalar(existingEdge.from, target),
          },
        });
        return false;
      }
      const [dstNodeId, dstPort] = target.split(".");
      const dstNode = ir.spec.nodes.find((n) => n.id === dstNodeId);
      if (dstNode?.read && dstNode.read[dstPort]) {
        set({
          banner: {
            kind: "error",
            title: m.edgeBlockedTitle,
            detail: m.edgeDuplicateScalar(`state.${dstNode.read[dstPort]}`, target),
          },
        });
        return false;
      }

      const nextIR: AgentIR = {
        ...ir,
        spec: {
          ...ir.spec,
          edges: [...ir.spec.edges, { from: source, to: target }],
        },
      };
      nextIR.spec.commit = syncSessionCommits(nextIR);
      set({ ir: nextIR, banner: null });
      saveLocal();
      return true;
    },

    deleteEdge: (from, to) => {
      set((s) => {
        const nextIR: AgentIR = {
          ...s.ir,
          spec: {
            ...s.ir.spec,
            edges: s.ir.spec.edges.filter((e) => !(e.from === from && e.to === to)),
          },
        };
        nextIR.spec.commit = syncSessionCommits(nextIR);
        return { ir: nextIR };
      });
      saveLocal();
    },

    clearCanvas: () => {
      const m = getMessages(get().locale);
      set({
        ir: createEmptyIR(get().locale === "en" ? "Untitled Agent" : "空白实验 Agent"),
        activeAgentId: null,
        selectedNodeId: null,
        nodeBindings: {},
        ambiguousBindings: [],
        resolvedBindings: {},
        validationIssues: [],
        banner: { kind: "info", title: m.canvasCleared },
      });
      saveLocal();
    },

    loadPreset: async (presetId) => {
      const preset = get().catalog?.presets.find((p) => p.id === presetId);
      if (!preset) return;
      try {
        const ir = parseYamlToIR(preset.yaml);
        set({
          ir,
          activeAgentId: null,
          recordingId: preset.recording_id,
          branch: "A",
          nodeBindings: {},
          selectedNodeId: null,
          validationIssues: [],
          banner: { kind: "success", title: getMessages(get().locale).presetLoaded },
        });
        saveLocal();
        await get().refreshBindings();
      } catch (err) {
        set({
          banner: {
            kind: "error",
            title: getMessages(get().locale).irValidateErrors,
            detail: err instanceof Error ? err.message : String(err),
          },
        });
      }
    },

    saveAgent: async () => {
      const s = get();
      const m = getMessages(s.locale);
      const saved = await saveAgentApi({
        agent_id: s.activeAgentId,
        name: s.ir.metadata.name || "Untitled",
        ir: s.ir,
        recording_id: s.recordingId,
      });
      const list = await fetchAgents();
      set({
        activeAgentId: saved.agent_id,
        savedAgents: list.agents,
        banner: { kind: "success", title: m.savedToast, detail: saved.name },
      });
      saveLocal();
    },

    saveAgentAsCopy: async () => {
      const s = get();
      const m = getMessages(s.locale);
      const suffix = s.locale === "en" ? " (copy)" : "（副本）";
      const copyName = `${s.ir.metadata.name || "Agent"}${suffix}`;
      const copyIR: AgentIR = {
        ...s.ir,
        metadata: { ...s.ir.metadata, name: copyName },
      };
      const saved = await saveAgentApi({
        agent_id: null,
        name: copyName,
        ir: copyIR,
        recording_id: s.recordingId,
      });
      const list = await fetchAgents();
      set({
        ir: copyIR,
        activeAgentId: saved.agent_id,
        savedAgents: list.agents,
        banner: { kind: "success", title: m.savedCopyToast, detail: copyName },
      });
      saveLocal();
    },

    loadSavedAgent: async (agentId) => {
      const detail = await fetchAgentDetail(agentId);
      set({
        ir: detail.ir,
        activeAgentId: detail.agent_id,
        recordingId: detail.recording_id || get().recordingId,
        selectedNodeId: null,
        nodeBindings: {},
        validationIssues: [],
        banner: { kind: "info", title: detail.name },
      });
      saveLocal();
      await get().refreshBindings();
    },

    deleteSavedAgent: async (agentId) => {
      await deleteAgentApi(agentId);
      const list = await fetchAgents();
      set((s) => ({
        savedAgents: list.agents,
        activeAgentId: s.activeAgentId === agentId ? null : s.activeAgentId,
      }));
    },

    importYaml: async (yamlText) => {
      const m = getMessages(get().locale);
      const res = await validateIR({ yaml: yamlText });
      if (!res.valid || !res.ir) {
        set({
          validationIssues: res.issues || [],
          banner: {
            kind: "error",
            title: m.irValidateErrors,
            detail: res.issues?.[0] ? `${res.issues[0].field_path}: ${res.issues[0].message}` : undefined,
          },
        });
        return false;
      }
      set({
        ir: res.ir,
        activeAgentId: null,
        selectedNodeId: null,
        nodeBindings: {},
        validationIssues: [],
        banner: { kind: "success", title: m.irValidateOk },
      });
      saveLocal();
      await get().refreshBindings();
      return true;
    },

    refreshBindings: async () => {
      const s = get();
      if (!s.recordingId) return { ambiguous: [] };
      try {
        const res = await resolveBindings({
          ir: s.ir,
          recording_id: s.recordingId,
          node_bindings: s.nodeBindings,
        });
        set({
          resolvedBindings: res.resolved,
          ambiguousBindings: res.ambiguous,
        });
        return { ambiguous: res.ambiguous };
      } catch {
        return { ambiguous: [] };
      }
    },

    refreshSessionAndHistory: async () => {
      const s = get();
      try {
        const [sess, hist] = await Promise.all([
          fetchSession("default", s.sessionId),
          fetchRuns("default", 40),
        ]);
        set({
          sessionVersion: sess.version,
          sessionMessages: Array.isArray(sess.data?.messages) ? sess.data.messages : [],
          runHistory: hist.runs,
        });
      } catch {
        // leave existing state intact if transient fetch error occurs
      }
    },

    runTurn: async (overrideQuestion) => {
      const s = get();
      const m = getMessages(s.locale);
      const cmap = getCatalogMap();

      // 1. Validate every node's schema config locally first (M2-04)
      for (const node of s.ir.spec.nodes) {
        const errs = validateNodeConfig(node, cmap.get(node.impl));
        if (Object.keys(errs).length > 0) {
          set({
            selectedNodeId: node.id,
            activeTab: "config",
            banner: {
              kind: "error",
              title: m.configInvalidBlock,
              detail: `${node.id}: ${Object.keys(errs).join(", ")}`,
            },
          });
          return;
        }
      }

      // 2. Check recording node bindings (M2-01 ambiguity guard)
      const bindingCheck = await get().refreshBindings();
      if (bindingCheck.ambiguous.length > 0) {
        set({
          selectedNodeId: bindingCheck.ambiguous[0].node_id,
          activeTab: "config",
          banner: {
            kind: "warning",
            title: m.bindingHeading,
            detail: m.bindingAmbiguous,
          },
        });
        return;
      }

      const q = overrideQuestion ?? s.question;
      if (overrideQuestion !== undefined) set({ question: q });

      set({ isRunning: true, banner: null });
      try {
        const record = await runStudioAgent({
          ir: get().ir,
          recording_id: s.recordingId,
          branch: s.branch,
          session_id: s.sessionId,
          question: q,
          node_bindings: s.nodeBindings,
        });
        set({
          activeRun: record,
          isRunning: false,
          activeTab: "run",
        });
        await get().refreshSessionAndHistory();
      } catch (err) {
        set({
          isRunning: false,
          activeTab: "run",
          banner: {
            kind: "error",
            title: m.statusFailed,
            detail: err instanceof Error ? err.message : String(err),
          },
        });
      }
    },

    restoreDefaultsAndRerun: async () => {
      const chatNodes = get().ir.spec.nodes.filter((n) => n.capability === "model.chat");
      for (const cn of chatNodes) {
        get().resetNodeDefaults(cn.id);
      }
      await get().runTurn();
    },

    inspectRun: async (runId) => {
      const detail = await fetchRunDetail(runId);
      set({ activeRun: detail, activeTab: "lens" });
    },
  };
});
