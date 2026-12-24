import { Plus, Trash2 } from "lucide-react";
import type { DragEvent } from "react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";
import { portTypeGlyph } from "../utils/irHelpers";

export function LibrarySidebar() {
  const {
    locale,
    catalog,
    savedAgents,
    addNode,
    loadSavedAgent,
    deleteSavedAgent,
  } = useStudioStore();
  const m = getMessages(locale);

  const portColors = catalog?.port_colors || {};

  const handleDragStart = (event: DragEvent<HTMLDivElement>, implId: string) => {
    event.dataTransfer.setData("application/clearbox-node", implId);
    event.dataTransfer.effectAllowed = "move";
  };

  return (
    <aside
      aria-label={m.libraryHeading}
      className="hidden w-[224px] shrink-0 flex-col overflow-y-auto border-r border-[var(--cb-border)] bg-[var(--cb-bg-surface)] md:flex xl:w-[248px]"
    >
      <div className="border-b border-[var(--cb-border)] px-4 py-3">
        <h2 className="m-0 text-[14px] font-semibold text-[var(--cb-text)]">{m.libraryHeading}</h2>
        <p className="mt-0.5 text-[13px] text-[var(--cb-text-muted)]">{m.librarySub}</p>
      </div>

      <ul className="m-0 flex list-none flex-col divide-y divide-[var(--cb-border)] p-0">
        {(catalog?.nodes || []).map((node) => (
          <li key={node.node} className="p-3">
            <div
              draggable
              onDragStart={(e) => handleDragStart(e, node.node)}
              className="group cursor-grab rounded-lg border border-[var(--cb-border)] bg-[var(--cb-bg-surface)] p-2.5 hover:border-[var(--cb-accent)] active:cursor-grabbing"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[13px] font-semibold text-[var(--cb-text)]">
                    {node.display.title[locale]}
                  </div>
                  <div className="mt-0.5 font-[var(--cb-font-mono)] text-[11px] text-[var(--cb-text-muted)]">
                    {node.node}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => addNode(node.node)}
                  aria-label={`${m.addNodeBtn} ${node.display.title[locale]}`}
                  className="cb-btn-transition inline-flex shrink-0 items-center justify-center rounded-md border border-[var(--cb-border)] bg-[var(--cb-bg-subtle)] p-1 text-[var(--cb-text)] hover:border-[var(--cb-accent)] hover:bg-[var(--cb-accent-soft)] hover:text-[var(--cb-accent)]"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
              <p className="mt-2 line-clamp-2 text-[12.5px] leading-snug text-[var(--cb-text-muted)]">
                {node.display.beginner_desc[locale]}
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-1 text-[11px] text-[var(--cb-text-muted)]">
                {Object.entries(node.inputs).map(([pname, pspec]) => (
                  <span key={`in-${pname}`} className="inline-flex items-center gap-1">
                    <span
                      aria-hidden="true"
                      className="inline-flex h-4 min-w-4 items-center justify-center rounded px-0.5 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                      style={{ backgroundColor: portColors[pspec.type] || "#64748b" }}
                    >
                      {portTypeGlyph(pspec.type)}
                    </span>
                    <span>{pname}</span>
                  </span>
                ))}
                {Object.keys(node.inputs).length > 0 && Object.keys(node.outputs).length > 0 && (
                  <span aria-hidden="true" className="px-0.5 text-[var(--cb-border-strong)]">→</span>
                )}
                {Object.entries(node.outputs).map(([pname, pspec]) => (
                  <span key={`out-${pname}`} className="inline-flex items-center gap-1">
                    <span
                      aria-hidden="true"
                      className="inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                      style={{ backgroundColor: portColors[pspec.type] || "#64748b" }}
                    >
                      {portTypeGlyph(pspec.type)}
                    </span>
                    <span>{pname}</span>
                  </span>
                ))}
              </div>
            </div>
          </li>
        ))}
      </ul>

      <div className="mt-auto border-t border-[var(--cb-border)] px-4 py-3">
        <h2 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">
          {m.savedAgentsHeading}
        </h2>
        {savedAgents.length === 0 ? (
          <p className="mt-1 text-[12.5px] text-[var(--cb-text-muted)]">{m.noSavedAgents}</p>
        ) : (
          <ul className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0">
            {savedAgents.map((agent) => (
              <li
                key={agent.agent_id}
                className="flex items-center justify-between gap-2 rounded-md border border-[var(--cb-border)] bg-[var(--cb-bg-canvas)] px-2.5 py-1.5"
              >
                <button
                  type="button"
                  onClick={() => void loadSavedAgent(agent.agent_id)}
                  className="min-w-0 flex-1 truncate text-left text-[13px] font-medium text-[var(--cb-text)] hover:text-[var(--cb-accent)]"
                >
                  {agent.name}
                </button>
                <button
                  type="button"
                  onClick={() => void deleteSavedAgent(agent.agent_id)}
                  aria-label={`${m.deleteAgent} ${agent.name}`}
                  className="shrink-0 rounded p-0.5 text-[var(--cb-text-muted)] hover:text-[var(--cb-err)]"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </aside>
  );
}
