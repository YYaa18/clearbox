import yaml from "js-yaml";
import type { AgentIR, CatalogNode, IRCommitSpec, IRNodeSpec } from "../types/ir";

export function createEmptyIR(name = "我的实验 Agent"): AgentIR {
  return {
    apiVersion: "clearbox/v1",
    kind: "Agent",
    metadata: { name },
    spec: {
      inputs: { question: "Text" },
      outputs: { answer: "Message" },
      state: {
        messages: {
          type: "MessageList",
          scope: "session",
          initial: [],
          update: "append",
        },
      },
      limits: {
        max_steps: 32,
        timeout_ms: 30000,
      },
      nodes: [],
      edges: [],
      commit: [],
      resources: {},
    },
    layout: {
      nodes: {},
      blocks: [],
    },
  };
}

export function serializeIRToYaml(ir: AgentIR): string {
  return yaml.dump(ir, {
    lineWidth: -1,
    noRefs: true,
    sortKeys: false,
  });
}

export function parseYamlToIR(yamlText: string): AgentIR {
  const parsed = yaml.load(yamlText);
  if (!parsed || typeof parsed !== "object") {
    throw new Error("YAML did not parse to an object.");
  }
  const obj = parsed as Partial<AgentIR>;
  if (obj.apiVersion !== "clearbox/v1" || !obj.spec || !obj.metadata) {
    throw new Error("Missing required clearbox/v1 fields.");
  }
  return {
    apiVersion: "clearbox/v1",
    kind: "Agent",
    metadata: { ...obj.metadata, name: String(obj.metadata.name || "Untitled") },
    spec: {
      inputs: { ...(obj.spec.inputs || { question: "Text" }) },
      outputs: { ...(obj.spec.outputs || { answer: "Message" }) },
      state: { ...(obj.spec.state || {}) },
      limits: {
        max_steps: Number(obj.spec.limits?.max_steps ?? 32),
        timeout_ms: Number(obj.spec.limits?.timeout_ms ?? 30000),
      },
      nodes: Array.isArray(obj.spec.nodes) ? obj.spec.nodes.map((n) => ({ ...n, config: { ...(n.config || {}) }, read: { ...(n.read || {}) } })) : [],
      edges: Array.isArray(obj.spec.edges) ? obj.spec.edges.map((e) => ({ ...e })) : [],
      commit: Array.isArray(obj.spec.commit) ? obj.spec.commit.map((c) => ({ to: c.to, from: [...c.from] })) : [],
      resources: { ...(obj.spec.resources || {}) },
    },
    layout: {
      nodes: { ...(obj.layout?.nodes || {}) },
      blocks: Array.isArray(obj.layout?.blocks) ? [...obj.layout.blocks] : [],
    },
  };
}

export function nextUniqueNodeId(base: string, existingIds: string[]): string {
  const set = new Set(existingIds);
  if (!set.has(base)) return base;
  let i = 1;
  while (set.has(`${base}_${i}`)) i += 1;
  return `${base}_${i}`;
}

export function defaultNodeIdPrefix(catalogNode: CatalogNode): string {
  const slug = catalogNode.node.split("/")[1] || "node";
  if (slug === "buffer") return "memory";
  if (slug === "template") return "prompt";
  if (slug === "chat") return "chat";
  if (slug === "output_parser") return "parser";
  return slug;
}

export function buildDefaultConfig(catalogNode: CatalogNode): Record<string, unknown> {
  const cfg: Record<string, unknown> = {};
  const props = catalogNode.config_schema.properties || {};
  for (const [k, prop] of Object.entries(props)) {
    if (prop.default !== undefined) {
      cfg[k] = prop.default;
    }
  }
  if (catalogNode.capability === "model.chat" && !cfg.model) {
    cfg.model = "models/lesson-chat";
  }
  return cfg;
}

/** Auto-sync commit.messages strictly inside Agent IR (zero hidden state, ARCH-1). */
export function syncSessionCommits(ir: AgentIR): IRCommitSpec[] {
  const nodeMap = new Map(ir.spec.nodes.map((n) => [n.id, n]));
  const promptNodes = ir.spec.nodes.filter((n) => n.capability === "prompt.template");
  const chatNodes = ir.spec.nodes.filter((n) => n.capability === "model.chat");

  // Preserve custom non-messages commits
  const others = ir.spec.commit.filter((c) => c.to !== "messages");
  if (!ir.spec.state.messages || promptNodes.length === 0 || chatNodes.length === 0) {
    return others;
  }

  // Find a wired pair prompt.messages -> chat.messages
  for (const edge of ir.spec.edges) {
    const [srcId, srcPort] = edge.from.split(".");
    const [dstId, dstPort] = edge.to.split(".");
    const srcNode = nodeMap.get(srcId);
    const dstNode = nodeMap.get(dstId);
    if (
      srcNode?.capability === "prompt.template" &&
      srcPort === "messages" &&
      dstNode?.capability === "model.chat" &&
      dstPort === "messages"
    ) {
      return [
        ...others,
        {
          to: "messages",
          from: [`${srcNode.id}.current_user`, `${dstNode.id}.reply`],
        },
      ];
    }
  }
  return others;
}

export function getPortType(
  ir: AgentIR,
  catalogMap: Map<string, CatalogNode>,
  ref: string,
  direction: "source" | "target"
): string | null {
  const [owner, port] = ref.split(".");
  if (!owner || !port) return null;
  if (owner === "$input" && direction === "source") {
    return ir.spec.inputs[port] ?? null;
  }
  if (owner === "$output" && direction === "target") {
    return ir.spec.outputs[port] ?? null;
  }
  const node = ir.spec.nodes.find((n) => n.id === owner);
  if (!node) return null;
  const meta = catalogMap.get(node.impl);
  if (!meta) return null;
  return direction === "source"
    ? meta.outputs[port]?.type ?? null
    : meta.inputs[port]?.type ?? null;
}

export function validateNodeConfig(
  node: IRNodeSpec,
  catalogNode: CatalogNode | undefined
): Record<string, { code: "required" | "range" | "integer"; field: string; min?: number; max?: number }> {
  const errs: Record<string, { code: "required" | "range" | "integer"; field: string; min?: number; max?: number }> = {};
  if (!catalogNode) return errs;
  const props = catalogNode.config_schema.properties || {};
  const requiredSet = new Set(catalogNode.config_schema.required || []);
  for (const [key, prop] of Object.entries(props)) {
    const val = node.config[key];
    const isEmpty = val === undefined || val === null || val === "";
    if (isEmpty) {
      if (requiredSet.has(key)) {
        errs[key] = { code: "required", field: key };
      }
      continue;
    }
    if (prop.type === "number" || prop.type === "integer") {
      const num = typeof val === "number" ? val : Number(val);
      if (Number.isNaN(num) || (prop.type === "integer" && !Number.isInteger(num))) {
        errs[key] = { code: "integer", field: key, min: prop.minimum, max: prop.maximum };
        continue;
      }
      if (
        (prop.minimum !== undefined && num < prop.minimum) ||
        (prop.maximum !== undefined && num > prop.maximum)
      ) {
        errs[key] = { code: "range", field: key, min: prop.minimum, max: prop.maximum };
      }
    }
  }
  return errs;
}

export function portTypeGlyph(typeName: string): string {
  switch (typeName) {
    case "Text":
      return "T";
    case "Message":
      return "M";
    case "MessageList":
      return "M*";
    case "JSON":
      return "{}";
    default:
      return "•";
  }
}

export function stableStringify(val: unknown): string {
  if (val === null || typeof val !== "object") return JSON.stringify(val);
  if (Array.isArray(val)) return `[${val.map(stableStringify).join(",")}]`;
  const obj = val as Record<string, unknown>;
  const keys = Object.keys(obj).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${stableStringify(obj[k])}`).join(",")}}`;
}
