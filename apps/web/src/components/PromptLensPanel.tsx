import { Check, Code2, Copy, Crosshair, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";
import type { ProvenanceSpan } from "../types/ir";
import { stableStringify } from "../utils/irHelpers";

function sliceByCodePoints(text: string, start: number, end: number): string {
  const chars = Array.from(text);
  return chars.slice(start, end).join("");
}

export function PromptLensPanel() {
  const { locale, activeRun, ir, locateNode } = useStudioStore();
  const m = getMessages(locale);
  const [selectedSpan, setSelectedSpan] = useState<ProvenanceSpan | null>(null);
  const [showRaw, setShowRaw] = useState(false);
  const [copied, setCopied] = useState(false);

  const requests = activeRun?.captured_requests || [];
  if (!activeRun || requests.length === 0) {
    return (
      <div className="p-5 text-[13.5px] text-[var(--cb-text-muted)]">
        <h3 className="m-0 text-[15px] font-semibold text-[var(--cb-text)]">{m.lensHeading}</h3>
        <p className="mt-2">{m.lensNoRequest}</p>
      </div>
    );
  }

  const reqEntry = requests[requests.length - 1];
  const provenance = reqEntry.provenance || [];
  const messages = reqEntry.request.messages || [];

  const sourceLabel = (kind: string) => {
    if (kind === "system_prompt") return m.lensSourceSystem;
    if (kind === "history_message") return m.lensSourceHistory;
    if (kind === "user_input") return m.lensSourceUser;
    return kind;
  };

  const roleLabel = (role: string) => {
    if (role === "system") return m.roleSystem;
    if (role === "user") return m.roleUser;
    if (role === "assistant") return m.roleAssistant;
    return m.roleTool;
  };

  const spanBg = (kind: string) => {
    if (kind === "system_prompt") return "bg-[#eef2ff] border-[#c7d2fe] text-[#1e3a8a]";
    if (kind === "history_message") return "bg-[#ecfdf5] border-[#a7f3d0] text-[#065f46]";
    if (kind === "user_input") return "bg-[#f0f9ff] border-[#bae6fd] text-[#0c4a6e]";
    return "bg-[var(--cb-bg-subtle)] border-[var(--cb-border)] text-[var(--cb-text)]";
  };

  // Determine historical snapshot vs current canvas status (M2-10).
  const getNodeStatus = (nodeId: string | undefined) => {
    if (!nodeId || nodeId.startsWith("$")) return null;
    const snapNode = activeRun.ir_snapshot?.spec.nodes.find((n) => n.id === nodeId);
    const curNode = ir.spec.nodes.find((n) => n.id === nodeId);
    if (!curNode) {
      return { kind: "deleted" as const, label: m.lensSnapshotDeleted };
    }
    if (snapNode && stableStringify(snapNode.config) !== stableStringify(curNode.config)) {
      return { kind: "modified" as const, label: m.lensSnapshotModified };
    }
    const snapPos = activeRun.ir_snapshot?.layout.nodes[nodeId];
    const curPos = ir.layout.nodes[nodeId];
    if (snapPos && curPos && (snapPos.x !== curPos.x || snapPos.y !== curPos.y)) {
      return { kind: "moved" as const, label: m.lensSnapshotMoved };
    }
    return { kind: "match" as const, label: m.lensSnapshotMatch };
  };

  const handleCopy = async () => {
    await navigator.clipboard.writeText(JSON.stringify(reqEntry.request, null, 2));
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  const activeOriginNodeId = selectedSpan?.origin_node_id || selectedSpan?.node_id;
  const activeNodeStatus = getNodeStatus(activeOriginNodeId);
  const canLocate = Boolean(
    activeOriginNodeId &&
      !activeOriginNodeId.startsWith("$") &&
      ir.spec.nodes.some((n) => n.id === activeOriginNodeId)
  );

  return (
    <div className="flex flex-col divide-y divide-[var(--cb-border)]">
      <div className="p-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="m-0 text-[15px] font-semibold text-[var(--cb-text)]">{m.lensHeading}</h3>
            <div className="mt-1.5 inline-flex items-center gap-1.5 rounded-full border border-[var(--cb-ok-border)] bg-[var(--cb-ok-soft)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--cb-ok)]">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              {m.lensOfflineNote}
            </div>
          </div>
        </div>

        <dl className="m-0 mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12px] tabular-nums">
          <dt className="text-[var(--cb-text-muted)]">{m.lensLogicalNode}</dt>
          <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
            {reqEntry.node_id} → {reqEntry.logical_node}
          </dd>
          <dt className="text-[var(--cb-text-muted)]">{m.lensTurn}</dt>
          <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
            #{reqEntry.turn} · model={reqEntry.request.model} · temperature={reqEntry.request.temperature}
          </dd>
        </dl>
        <p className="m-0 mt-2 text-[12px] text-[var(--cb-text-muted)]">{m.lensHistoricalNotice}</p>
      </div>

      <div className="p-4">
        <p className="m-0 mb-2 text-[12.5px] text-[var(--cb-text-muted)]">{m.lensSpanHint}</p>
        <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
          {messages.map((msg, msgIdx) => {
            const pointer = `/messages/${msgIdx}/content`;
            const spans = provenance
              .filter((sp) => sp.pointer === pointer)
              .sort((a, b) => a.start - b.start);
            const content = typeof msg.content === "string" ? msg.content : JSON.stringify(msg.content);

            return (
              <li
                key={pointer}
                className="rounded-lg border border-[var(--cb-border)] bg-[var(--cb-bg-canvas)] p-2.5"
              >
                <div className="mb-1.5 flex items-center justify-between text-[12px]">
                  <span className="font-semibold text-[var(--cb-text)]">
                    [{msgIdx}] {roleLabel(msg.role)}
                  </span>
                  <span className="font-[var(--cb-font-mono)] text-[11px] text-[var(--cb-text-muted)]">
                    {pointer}
                  </span>
                </div>
                {spans.length === 0 ? (
                  <p className="m-0 whitespace-pre-wrap text-[13px] text-[var(--cb-text)]">
                    {content}
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-1">
                    {spans.map((sp, spIdx) => {
                      const sliceText = sliceByCodePoints(content, sp.start, sp.end);
                      const isSelected =
                        selectedSpan?.pointer === sp.pointer &&
                        selectedSpan?.start === sp.start &&
                        selectedSpan?.end === sp.end;
                      return (
                        <button
                          key={`${sp.pointer}-${spIdx}`}
                          type="button"
                          data-testid={`prov-span-${msgIdx}-${sp.source_kind}`}
                          onClick={() => setSelectedSpan(sp)}
                          className={`rounded border px-2 py-1 text-left text-[13px] transition-colors ${spanBg(sp.source_kind)} ${
                            isSelected ? "ring-2 ring-[var(--cb-accent)]" : "hover:brightness-95"
                          }`}
                        >
                          <span className="whitespace-pre-wrap font-medium">{sliceText}</span>
                          <span className="ml-1.5 font-[var(--cb-font-mono)] text-[10.5px] opacity-80">
                            {sourceLabel(sp.source_kind)}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </div>

      {selectedSpan && (
        <div className="p-4" data-testid="provenance-detail-card">
          <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">
            {m.lensProvenanceHeading}
          </h4>

          {activeNodeStatus && (
            <div
              className={`mt-2 rounded-md border px-2.5 py-1.5 text-[12.5px] font-medium ${
                activeNodeStatus.kind === "deleted"
                  ? "border-[var(--cb-err-border)] bg-[var(--cb-err-soft)] text-[var(--cb-err)]"
                  : activeNodeStatus.kind === "modified"
                    ? "border-[var(--cb-warn-border)] bg-[var(--cb-warn-soft)] text-[var(--cb-warn)]"
                    : "border-[var(--cb-ok-border)] bg-[var(--cb-ok-soft)] text-[var(--cb-ok)]"
              }`}
            >
              {activeNodeStatus.label}
            </div>
          )}

          <dl className="m-0 mt-2.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-[12.5px]">
            <dt className="text-[var(--cb-text-muted)]">{m.lensOriginNode}</dt>
            <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
              {activeOriginNodeId}
            </dd>
            <dt className="text-[var(--cb-text-muted)]">{m.lensOriginExec}</dt>
            <dd className="m-0 break-all font-[var(--cb-font-mono)] text-[11.5px] text-[var(--cb-text)]">
              {selectedSpan.origin_execution_id || selectedSpan.execution_id}
            </dd>
            {selectedSpan.origin_field && (
              <>
                <dt className="text-[var(--cb-text-muted)]">{m.lensOriginField}</dt>
                <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
                  {selectedSpan.origin_field}
                </dd>
              </>
            )}
            {selectedSpan.session_version !== undefined && (
              <>
                <dt className="text-[var(--cb-text-muted)]">{m.lensOriginSession}</dt>
                <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
                  state.{selectedSpan.origin_state_key || "messages"}[{selectedSpan.history_index}] (v{selectedSpan.session_version})
                </dd>
              </>
            )}
            {selectedSpan.origin_port && (
              <>
                <dt className="text-[var(--cb-text-muted)]">{m.lensOriginPort}</dt>
                <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
                  {selectedSpan.origin_port}
                </dd>
              </>
            )}
            <dt className="text-[var(--cb-text-muted)]">Span</dt>
            <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)] tabular-nums">
              {selectedSpan.pointer} [{selectedSpan.start}, {selectedSpan.end})
            </dd>
          </dl>

          {canLocate && activeOriginNodeId && (
            <button
              type="button"
              onClick={() => locateNode(activeOriginNodeId)}
              className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-[var(--cb-border-strong)] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:border-[var(--cb-accent)] hover:text-[var(--cb-accent)]"
            >
              <Crosshair className="h-3.5 w-3.5" aria-hidden="true" />
              {m.lensLocateNode}
            </button>
          )}
        </div>
      )}

      <div className="p-4">
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setShowRaw((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--cb-border)] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
          >
            <Code2 className="h-3.5 w-3.5" aria-hidden="true" />
            {showRaw ? m.lensHideRaw : m.lensShowRaw}
          </button>
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--cb-border)] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
          >
            {copied ? <Check className="h-3.5 w-3.5 text-[var(--cb-ok)]" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
            {copied ? m.lensCopied : m.lensCopyJson}
          </button>
        </div>

        {showRaw && (
          <pre
            data-testid="lens-raw-json"
            className="mt-3 max-h-72 overflow-auto rounded-lg border border-[var(--cb-border)] bg-[#0f172a] p-3 font-[var(--cb-font-mono)] text-[11.5px] leading-relaxed text-[#e2e8f0]"
          >
            {JSON.stringify(reqEntry.request, null, 2)}
          </pre>
        )}
      </div>
    </div>
  );
}
