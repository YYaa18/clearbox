import { describe, expect, it } from "vitest";
import type { CatalogNode } from "../types/ir";
import {
  createEmptyIR,
  getPortType,
  parseYamlToIR,
  serializeIRToYaml,
  syncSessionCommits,
  validateNodeConfig,
} from "./irHelpers";

const mockChat: CatalogNode = {
  node: "native/chat",
  plugin_id: "native",
  plugin_version: "0.1.0",
  capability: "model.chat",
  display: {
    title: { zh: "对话模型", en: "Chat Model" },
    beginner_desc: { zh: "desc", en: "desc" },
  },
  inputs: {
    messages: { type: "MessageList", required: true, description: { zh: "", en: "" } },
  },
  outputs: {
    reply: { type: "Message", description: { zh: "", en: "" } },
  },
  config_schema: {
    type: "object",
    properties: {
      model: { type: "string" },
      temperature: { type: "number", default: 0, minimum: 0, maximum: 2 },
      max_tokens: { type: "integer", minimum: 1 },
    },
    required: ["model"],
  },
};

const mockPrompt: CatalogNode = {
  node: "native/template",
  plugin_id: "native",
  plugin_version: "0.1.0",
  capability: "prompt.template",
  display: {
    title: { zh: "提示模板", en: "Prompt Template" },
    beginner_desc: { zh: "desc", en: "desc" },
  },
  inputs: {
    question: { type: "Text", required: true, description: { zh: "", en: "" } },
    history: { type: "MessageList", required: false, description: { zh: "", en: "" } },
  },
  outputs: {
    messages: { type: "MessageList", description: { zh: "", en: "" } },
    current_user: { type: "Message", description: { zh: "", en: "" } },
  },
  config_schema: {
    type: "object",
    properties: { system: { type: "string", default: "" } },
  },
};

describe("irHelpers", () => {
  it("round-trips empty and populated IR through YAML preserving layout and IDs", () => {
    const ir = createEmptyIR("记住名字");
    ir.spec.nodes.push(
      { id: "prompt_1", capability: "prompt.template", impl: "native/template", config: { system: "只根据对话回答。" } },
      { id: "chat_1", capability: "model.chat", impl: "native/chat", config: { model: "models/lesson-chat", temperature: 0 } }
    );
    ir.spec.edges.push({ from: "prompt_1.messages", to: "chat_1.messages" });
    ir.spec.commit = syncSessionCommits(ir);
    ir.layout.nodes = { prompt_1: { x: 120, y: 40 }, chat_1: { x: 380, y: 80 } };

    const reloaded = parseYamlToIR(serializeIRToYaml(ir));
    expect(reloaded.spec.nodes.map((n) => n.id)).toEqual(["prompt_1", "chat_1"]);
    expect(reloaded.layout.nodes.chat_1).toEqual({ x: 380, y: 80 });
    expect(reloaded.spec.commit).toEqual([
      { to: "messages", from: ["prompt_1.current_user", "chat_1.reply"] },
    ]);
  });

  it("resolves canonical port types and catches Message -> Text mismatch", () => {
    const ir = createEmptyIR();
    ir.spec.nodes.push(
      { id: "prompt_1", capability: "prompt.template", impl: "native/template", config: {} },
      { id: "chat_1", capability: "model.chat", impl: "native/chat", config: { model: "m" } }
    );
    const cmap = new Map<string, CatalogNode>([
      ["native/template", mockPrompt],
      ["native/chat", mockChat],
    ]);
    expect(getPortType(ir, cmap, "chat_1.reply", "source")).toBe("Message");
    expect(getPortType(ir, cmap, "prompt_1.question", "target")).toBe("Text");
  });

  it("validates schema required fields, number range, and integer constraint", () => {
    expect(
      validateNodeConfig(
        { id: "c", capability: "model.chat", impl: "native/chat", config: { model: "m", temperature: 0 } },
        mockChat
      )
    ).toEqual({});

    const badRange = validateNodeConfig(
      { id: "c", capability: "model.chat", impl: "native/chat", config: { model: "", temperature: 2.5, max_tokens: 1.5 } },
      mockChat
    );
    expect(badRange.model?.code).toBe("required");
    expect(badRange.temperature?.code).toBe("range");
    expect(badRange.max_tokens?.code).toBe("integer");
  });
});
