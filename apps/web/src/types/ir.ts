export type Locale = "zh" | "en";

export interface LocalizedText {
  zh: string;
  en: string;
}

export interface PortSpec {
  type: string;
  required?: boolean;
  description: LocalizedText;
}

export interface ParamXClearbox {
  label: LocalizedText;
  description: LocalizedText;
  impact: LocalizedText;
  required_reason?: LocalizedText;
}

export interface SchemaProperty {
  type?: string;
  default?: unknown;
  description?: string;
  minimum?: number;
  maximum?: number;
  enum?: string[];
  minLength?: number;
  "x-clearbox"?: ParamXClearbox;
}

export interface ConfigSchema {
  type: "object";
  properties: Record<string, SchemaProperty>;
  required?: string[];
  additionalProperties?: boolean;
}

export interface CatalogNode {
  node: string;
  plugin_id: string;
  plugin_version: string;
  capability: string;
  display: {
    title: LocalizedText;
    beginner_desc: LocalizedText;
  };
  inputs: Record<string, PortSpec>;
  outputs: Record<string, PortSpec>;
  config_schema: ConfigSchema;
}

export interface RecordingLogicalNode {
  logical_node: string;
  capability: string;
  impl: string | null;
}

export interface RecordingEntrySummary {
  id: string;
  logical_node: string;
  turn: number;
  call_index: number;
  sample_input: string;
  system_prompt: string;
  temperature: number;
  model: string | null;
}

export interface RecordingBranch {
  id: string;
  entries: RecordingEntrySummary[];
}

export interface RecordingSummary {
  id: string;
  version: string;
  title: LocalizedText;
  description: string;
  logical_nodes: RecordingLogicalNode[];
  branches: RecordingBranch[];
}

export interface PresetItem {
  id: string;
  title: LocalizedText;
  recording_id: string;
  yaml: string;
}

export interface CatalogResponse {
  nodes: CatalogNode[];
  port_colors: Record<string, string>;
  port_icons: Record<string, string>;
  recordings: RecordingSummary[];
  presets: PresetItem[];
}

export interface IRStateSpec {
  type: string;
  scope: "run" | "session";
  initial: unknown;
  update: "replace" | "append";
}

export interface IRNodeSpec {
  id: string;
  capability: string;
  impl: string;
  config: Record<string, unknown>;
  read?: Record<string, string>;
  role?: string;
}

export interface IREdgeSpec {
  from: string;
  to: string;
  condition?: string;
  order?: number;
}

export interface IRCommitSpec {
  to: string;
  from: string[];
}

export interface IRResourceSpec {
  kind: string;
  profile?: string;
  version?: string;
  digest?: string;
  api_key_ref?: string;
  [key: string]: unknown;
}

export interface AgentIR {
  apiVersion: "clearbox/v1";
  kind: "Agent";
  metadata: {
    name: string;
    [key: string]: unknown;
  };
  spec: {
    inputs: Record<string, string>;
    outputs: Record<string, string>;
    state: Record<string, IRStateSpec>;
    limits: {
      max_steps: number;
      timeout_ms: number;
    };
    nodes: IRNodeSpec[];
    edges: IREdgeSpec[];
    commit: IRCommitSpec[];
    resources: Record<string, IRResourceSpec>;
  };
  layout: {
    nodes: Record<string, { x: number; y: number }>;
    blocks: Record<string, unknown>[];
  };
}

export interface ValidationIssue {
  code: string;
  field_path: string;
  message: string;
  suggestion: string;
  node_id?: string;
  edge_index?: number;
}

export interface ProvenanceSpan {
  pointer: string;
  start: number;
  end: number;
  source_kind: "system_prompt" | "history_message" | "user_input" | string;
  node_id: string;
  execution_id: string;
  origin_node_id?: string;
  origin_execution_id?: string;
  origin_field?: string;
  origin_port?: string;
  origin_state_key?: string;
  session_version?: number;
  history_index?: number;
  origin_role?: string;
}

export interface CapturedRequest {
  request_id: string;
  logical_node: string;
  node_id: string;
  binding_source?: string;
  execution_id?: string | null;
  turn: number;
  call_index: number;
  model_mode: string;
  outbound_called: boolean;
  request: {
    model: string;
    temperature: number;
    max_tokens?: number;
    tools?: unknown[];
    messages: Array<{ role: string; content: string; [key: string]: unknown }>;
    [key: string]: unknown;
  };
  provenance: ProvenanceSpan[];
}

export interface TraceEvent {
  run_id: string;
  seq: number;
  execution_id: string;
  parent_execution_id: string | null;
  event_type: string;
  status: string | null;
  node_id: string | null;
  timestamp: string;
  duration_ms: number | null;
  payload: Record<string, unknown>;
}

export interface RunError {
  error_type: string;
  message: string;
  suggestion?: string;
  node_id?: string;
  first_diff?: {
    path: string;
    expected: unknown;
    actual: unknown;
    reason?: string;
  };
}

export interface RunRecord {
  run_id: string;
  status: string;
  plan_hash: string;
  session_id: string;
  project_id?: string;
  initial_session_version: number;
  final_session_version: number | null;
  attempt: number;
  retry_of_run_id?: string | null;
  model_mode: string;
  outbound_attempts?: number;
  outputs: Record<string, unknown> | null;
  error: RunError | null;
  dispatched_nodes?: string[];
  steps_used?: number;
  duration_ms: number | null;
  inputs?: Record<string, unknown>;
  captured_requests?: CapturedRequest[];
  state_before?: { version: number; data: Record<string, unknown> };
  state_after?: { version: number; data: Record<string, unknown> };
  trace_events?: TraceEvent[];
  binding_map?: Record<string, { logical_node: string; binding_source: string }>;
  ir_snapshot?: AgentIR | null;
  recording_id?: string;
  branch?: string | null;
  started_at?: string;
}

export interface SavedAgentSummary {
  agent_id: string;
  name: string;
  recording_id: string | null;
  updated_at: string;
}

export interface AmbiguousBinding {
  node_id: string;
  capability: string;
  candidates: string[];
  reason?: string;
  message?: string;
}

export type InspectorTab = "config" | "run" | "lens" | "ir";
