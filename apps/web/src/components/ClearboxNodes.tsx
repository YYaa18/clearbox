import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Trash2 } from "lucide-react";
import { getMessages } from "../i18n/messages";
import type { CatalogNode, IRNodeSpec, Locale } from "../types/ir";
import { portTypeGlyph } from "../utils/irHelpers";

export interface ClearboxNodeData extends Record<string, unknown> {
  irNode: IRNodeSpec;
  catalogNode?: CatalogNode;
  portColors: Record<string, string>;
  locale: Locale;
  hasError: boolean;
  isHighlighted: boolean;
  bindingLabel?: string;
  onDelete: (nodeId: string) => void;
}

export function ClearboxAgentNode({ data, selected }: NodeProps) {
  const d = data as ClearboxNodeData;
  const { irNode, catalogNode, portColors, locale, hasError, isHighlighted, bindingLabel, onDelete } = d;
  const m = getMessages(locale);

  const title = catalogNode?.display.title[locale] || irNode.impl;
  const inputs = Object.entries(catalogNode?.inputs || {});
  const outputs = Object.entries(catalogNode?.outputs || {});

  const borderClass = hasError
    ? "border-[var(--cb-err)] ring-2 ring-[var(--cb-err-border)]"
    : isHighlighted
      ? "border-[var(--cb-warn)] ring-4 ring-[var(--cb-warn-border)]"
      : selected
        ? "border-[var(--cb-accent)] ring-2 ring-[var(--cb-accent-soft)]"
        : "border-[var(--cb-border-strong)]";

  return (
    <div
      className={`w-[196px] rounded-xl border bg-[var(--cb-bg-surface)] shadow-sm ${borderClass}`}
      data-testid={`canvas-node-${irNode.id}`}
    >
      <div className="flex items-center justify-between gap-2 border-b border-[var(--cb-border)] px-2.5 py-1.5">
        <div className="min-w-0">
          <div className="truncate text-[12.5px] font-semibold text-[var(--cb-text)]">{title}</div>
          <div className="font-[var(--cb-font-mono)] text-[11px] text-[var(--cb-text-muted)]">
            {irNode.id}
          </div>
        </div>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onDelete(irNode.id);
          }}
          aria-label={`${m.deleteNode} ${irNode.id}`}
          className="nodrag rounded p-1 text-[var(--cb-text-muted)] hover:bg-[var(--cb-err-soft)] hover:text-[var(--cb-err)]"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      <div className="flex flex-col gap-1 px-2.5 py-2 text-[11.5px]">
        {inputs.map(([pname, pspec]) => {
          const isReadState = Boolean(irNode.read?.[pname]);
          const color = portColors[pspec.type] || "#64748b";
          return (
            <div key={`in-${pname}`} className="relative flex items-center justify-between gap-2 py-0.5">
              {!isReadState && (
                <Handle
                  type="target"
                  position={Position.Left}
                  id={pname}
                  data-port-type={pspec.type}
                  style={{
                    left: -16,
                    width: 11,
                    height: 11,
                    background: color,
                    border: "2px solid #ffffff",
                  }}
                />
              )}
              <span className="flex items-center gap-1 text-[var(--cb-text)]">
                <span
                  aria-hidden="true"
                  className="inline-flex h-4 min-w-4 items-center justify-center rounded px-0.5 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                  style={{ backgroundColor: color }}
                >
                  {portTypeGlyph(pspec.type)}
                </span>
                <span className="font-medium">{pname}</span>
              </span>
              {isReadState ? (
                <span className="truncate font-[var(--cb-font-mono)] text-[10.5px] text-[var(--cb-ok)]">
                  state.{irNode.read?.[pname]}
                </span>
              ) : (
                <span className="text-[10.5px] text-[var(--cb-text-muted)]">{pspec.type}</span>
              )}
            </div>
          );
        })}

        {outputs.map(([pname, pspec]) => {
          const color = portColors[pspec.type] || "#64748b";
          return (
            <div key={`out-${pname}`} className="relative flex items-center justify-end gap-1.5 py-0.5">
              <span className="flex items-center gap-1 text-[var(--cb-text)]">
                <span className="text-[10.5px] text-[var(--cb-text-muted)]">{pspec.type}</span>
                <span className="font-medium">{pname}</span>
                <span
                  aria-hidden="true"
                  className="inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                  style={{ backgroundColor: color }}
                >
                  {portTypeGlyph(pspec.type)}
                </span>
              </span>
              <Handle
                type="source"
                position={Position.Right}
                id={pname}
                data-port-type={pspec.type}
                style={{
                  right: -16,
                  width: 11,
                  height: 11,
                  background: color,
                  border: "2px solid #ffffff",
                }}
              />
            </div>
          );
        })}

        {(irNode.capability === "prompt.template" && typeof irNode.config.system === "string") && (
          <div className="mt-0.5 truncate rounded bg-[var(--cb-bg-canvas)] px-2 py-0.5 text-[11px] text-[var(--cb-text-muted)]">
            {irNode.config.system || '""'}
          </div>
        )}
        {irNode.capability === "model.chat" && (
          <div className="mt-0.5 flex items-center justify-between gap-2 rounded bg-[var(--cb-bg-canvas)] px-2 py-0.5 font-[var(--cb-font-mono)] text-[10.5px] text-[var(--cb-text-muted)]">
            <span className="truncate">{String(irNode.config.model || "")}</span>
            <span className="tabular-nums shrink-0">t={String(irNode.config.temperature ?? 0)}</span>
          </div>
        )}
        {bindingLabel && (
          <div className="truncate font-[var(--cb-font-mono)] text-[10.5px] text-[var(--cb-accent)]">
            → {bindingLabel}
          </div>
        )}
      </div>
    </div>
  );
}

export interface BoundaryNodeData extends Record<string, unknown> {
  kind: "input" | "output";
  ports: Array<[string, string]>;
  portColors: Record<string, string>;
  locale: Locale;
}

export function BoundaryAgentNode({ data }: NodeProps) {
  const d = data as BoundaryNodeData;
  const m = getMessages(d.locale);
  const isInput = d.kind === "input";

  return (
    <div
      className="min-w-[164px] rounded-xl border border-dashed border-[var(--cb-border-strong)] bg-[var(--cb-bg-subtle)] px-3 py-2.5"
      data-testid={isInput ? "canvas-node-input" : "canvas-node-output"}
    >
      <div className="text-[12.5px] font-semibold text-[var(--cb-text)]">
        {isInput ? m.inputNodeTitle : m.outputNodeTitle}
      </div>
      <div className="mt-2 flex flex-col gap-1.5">
        {d.ports.map(([pname, ptype]) => {
          const color = d.portColors[ptype] || "#64748b";
          return (
            <div
              key={pname}
              className={`relative flex items-center gap-1.5 text-[12px] ${isInput ? "justify-end" : "justify-start"}`}
            >
              {!isInput && (
                <Handle
                  type="target"
                  position={Position.Left}
                  id={pname}
                  data-port-type={ptype}
                  style={{
                    left: -18,
                    width: 12,
                    height: 12,
                    background: color,
                    border: "2px solid #ffffff",
                  }}
                />
              )}
              <span
                aria-hidden="true"
                className="inline-flex h-4 min-w-4 items-center justify-center rounded px-0.5 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                style={{ backgroundColor: color }}
              >
                {portTypeGlyph(ptype)}
              </span>
              <span className="font-medium text-[var(--cb-text)]">{pname}</span>
              <span className="text-[11px] text-[var(--cb-text-muted)]">{ptype}</span>
              {isInput && (
                <Handle
                  type="source"
                  position={Position.Right}
                  id={pname}
                  data-port-type={ptype}
                  style={{
                    right: -18,
                    width: 12,
                    height: 12,
                    background: color,
                    border: "2px solid #ffffff",
                  }}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
