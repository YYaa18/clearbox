import type {
  AgentIR,
  AmbiguousBinding,
  CatalogResponse,
  RunRecord,
  SavedAgentSummary,
  ValidationIssue,
} from "../types/ir";

const JSON_HEADERS = { "Content-Type": "application/json" };

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: unknown; message?: string };
      if (data.message) detail = data.message;
      else if (typeof data.detail === "string") detail = data.detail;
      else if (data.detail) detail = JSON.stringify(data.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchCatalog(): Promise<CatalogResponse> {
  return handleJson<CatalogResponse>(await fetch("/api/catalog"));
}

export async function validateIR(payload: {
  ir?: AgentIR;
  yaml?: string;
}): Promise<{
  valid: boolean;
  issues: ValidationIssue[];
  ir?: AgentIR;
  yaml?: string;
  plan_hash?: string;
  execution_order?: string[];
}> {
  return handleJson(
    await fetch("/api/ir/validate", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    })
  );
}

export async function resolveBindings(payload: {
  ir: AgentIR;
  recording_id: string;
  node_bindings: Record<string, string>;
}): Promise<{
  resolved: Record<string, { logical_node: string; binding_source: string }>;
  ambiguous: AmbiguousBinding[];
}> {
  return handleJson(
    await fetch("/api/bindings/resolve", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    })
  );
}

export async function runStudioAgent(payload: {
  ir: AgentIR;
  recording_id: string;
  branch: string | null;
  project_id?: string;
  session_id: string;
  question: string;
  node_bindings: Record<string, string>;
  fault_injection?: string | null;
}): Promise<RunRecord & { valid?: boolean; issues?: ValidationIssue[] }> {
  const res = await fetch("/api/studio/run", {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({
      project_id: "default",
      ...payload,
    }),
  });
  if (res.status === 422) {
    const data = (await res.json()) as { issues?: ValidationIssue[] };
    const first = data.issues?.[0];
    throw new Error(
      first ? `${first.code} (${first.field_path}): ${first.message}` : "IR validation failed (422)"
    );
  }
  return handleJson<RunRecord>(res);
}

export async function fetchSession(
  projectId: string,
  sessionId: string
): Promise<{
  project_id: string;
  session_id: string;
  version: number;
  data: { messages?: Array<{ role: string; content: string; [key: string]: unknown }> };
}> {
  return handleJson(
    await fetch(`/api/sessions/${encodeURIComponent(projectId)}/${encodeURIComponent(sessionId)}`)
  );
}

export async function fetchRuns(projectId = "default", limit = 40): Promise<{ runs: RunRecord[] }> {
  return handleJson(
    await fetch(`/api/runs?project_id=${encodeURIComponent(projectId)}&limit=${limit}`)
  );
}

export async function fetchRunDetail(runId: string): Promise<RunRecord> {
  return handleJson(await fetch(`/api/runs/${encodeURIComponent(runId)}`));
}

export async function fetchAgents(): Promise<{ agents: SavedAgentSummary[] }> {
  return handleJson(await fetch("/api/agents"));
}

export async function fetchAgentDetail(
  agentId: string
): Promise<SavedAgentSummary & { yaml: string; ir: AgentIR }> {
  return handleJson(await fetch(`/api/agents/${encodeURIComponent(agentId)}`));
}

export async function saveAgentApi(payload: {
  agent_id?: string | null;
  name: string;
  ir: AgentIR;
  recording_id?: string | null;
}): Promise<SavedAgentSummary & { yaml: string; ir: AgentIR }> {
  return handleJson(
    await fetch("/api/agents", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    })
  );
}

export async function deleteAgentApi(agentId: string): Promise<{ deleted: boolean }> {
  return handleJson(
    await fetch(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: "DELETE",
    })
  );
}
