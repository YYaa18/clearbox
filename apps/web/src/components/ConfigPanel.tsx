import { RotateCcw, Save, Trash2 } from "lucide-react";
import type { CSSProperties } from "react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";
import { portTypeGlyph, validateNodeConfig } from "../utils/irHelpers";

export function ConfigPanel() {
  const {
    locale,
    ir,
    catalog,
    selectedNodeId,
    nodeBindings,
    resolvedBindings,
    ambiguousBindings,
    updateNodeConfig,
    resetNodeDefaults,
    deleteNode,
    setNodeBinding,
    saveAgentAsCopy,
  } = useStudioStore();
  const m = getMessages(locale);

  const selectedNode = ir.spec.nodes.find((n) => n.id === selectedNodeId);
  if (!selectedNode) {
    return (
      <div className="p-5 text-[13.5px] text-[var(--cb-text-muted)]">
        <p className="m-0">{m.noNodeSelected}</p>
        {ir.spec.nodes.length > 0 && (
          <p className="mt-3 text-[12.5px]">{m.edgeCommitSynced}: {ir.spec.commit.length > 0 ? ir.spec.commit.map((c) => `${c.to} ← [${c.from.join(", ")}]`).join("; ") : "—"}</p>
        )}
      </div>
    );
  }

  const meta = catalog?.nodes.find((n) => n.node === selectedNode.impl);
  const schemaProps = meta?.config_schema.properties || {};
  const requiredSet = new Set(meta?.config_schema.required || []);
  const errors = validateNodeConfig(selectedNode, meta);
  const portColors = catalog?.port_colors || {};

  const recSummary = catalog?.recordings.find((r) => r.id === useStudioStore.getState().recordingId);
  const ambigForNode = ambiguousBindings.find((a) => a.node_id === selectedNode.id);
  const resolvedForNode = resolvedBindings[selectedNode.id];
  const candidateLogical =
    recSummary?.logical_nodes
      .filter((ln) => ln.capability === selectedNode.capability)
      .map((ln) => ln.logical_node) || [];

  return (
    <div className="flex flex-col divide-y divide-[var(--cb-border)]">
      <div className="p-4">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="m-0 text-[15px] font-semibold text-[var(--cb-text)]">
              {meta?.display.title[locale] || selectedNode.impl}
            </h3>
            <p className="mt-1 text-[13px] text-[var(--cb-text-muted)]">
              {meta?.display.beginner_desc[locale]}
            </p>
          </div>
          <button
            type="button"
            onClick={() => deleteNode(selectedNode.id)}
            aria-label={`${m.deleteNode} ${selectedNode.id}`}
            className="cb-btn-transition shrink-0 rounded-md border border-[var(--cb-border)] p-1.5 text-[var(--cb-err)] hover:bg-[var(--cb-err-soft)]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <dl className="m-0 mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12.5px]">
          <dt className="text-[var(--cb-text-muted)]">{m.nodeIdLabel}</dt>
          <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">{selectedNode.id}</dd>
          <dt className="text-[var(--cb-text-muted)]">{m.capabilityLabel}</dt>
          <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">
            {selectedNode.capability}
          </dd>
          <dt className="text-[var(--cb-text-muted)]">{m.implLabel}</dt>
          <dd className="m-0 font-[var(--cb-font-mono)] text-[var(--cb-text)]">{selectedNode.impl}</dd>
        </dl>
      </div>

      {selectedNode.capability === "model.chat" && (
        <div className="p-4">
          <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">{m.bindingHeading}</h4>
          {ambigForNode ? (
            <div className="mt-2 rounded-md border border-[var(--cb-warn-border)] bg-[var(--cb-warn-soft)] p-2.5 text-[12.5px] text-[var(--cb-warn)]">
              <p className="m-0 font-medium">{m.bindingAmbiguous}</p>
              <label htmlFor="cb-binding-select" className="sr-only">
                {m.bindingHeading}
              </label>
              <select
                id="cb-binding-select"
                value={nodeBindings[selectedNode.id] || ""}
                onChange={(e) => void setNodeBinding(selectedNode.id, e.target.value)}
                className="mt-2 w-full rounded-md border border-[var(--cb-warn-border)] bg-white px-2.5 py-1.5 text-[13px] text-[var(--cb-text)]"
              >
                <option value="">{m.bindingSelectPlaceholder}</option>
                {ambigForNode.candidates.map((cand) => (
                  <option key={cand} value={cand}>
                    {cand}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div className="mt-2 flex flex-col gap-1.5">
              <p className="m-0 text-[12.5px] text-[var(--cb-text-muted)]">
                {resolvedForNode?.binding_source === "unique_capability"
                  ? m.bindingAutoUnique
                  : m.bindingExact}
                {resolvedForNode ? `：${resolvedForNode.logical_node}` : ""}
              </p>
              {candidateLogical.length > 0 && (
                <select
                  aria-label={m.bindingHeading}
                  value={nodeBindings[selectedNode.id] || resolvedForNode?.logical_node || ""}
                  onChange={(e) => void setNodeBinding(selectedNode.id, e.target.value)}
                  className="w-full rounded-md border border-[var(--cb-border)] bg-white px-2.5 py-1.5 text-[13px] text-[var(--cb-text)]"
                >
                  {candidateLogical.map((cand) => (
                    <option key={cand} value={cand}>
                      {cand}
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}
        </div>
      )}

      <div className="p-4">
        <div className="flex items-center justify-between gap-2">
          <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">{m.configHeading}</h4>
        </div>

        {Object.keys(schemaProps).length === 0 ? (
          <p className="mt-2 text-[13px] text-[var(--cb-text-muted)]">
            {m.noConfigParams}
            {selectedNode.read?.history ? ` ${m.nodeReadStateHint}。` : ""}
          </p>
        ) : (
          <form className="mt-3 flex flex-col gap-4" onSubmit={(e) => e.preventDefault()}>
            {Object.entries(schemaProps).map(([key, prop]) => {
              const xcb = prop["x-clearbox"];
              const label = xcb?.label[locale] || key;
              const desc = xcb?.description[locale] || prop.description || "";
              const impact = xcb?.impact[locale] || "";
              const isRequired = requiredSet.has(key);
              const rawVal = selectedNode.config[key];
              const fieldErr = errors[key];
              const inputId = `cfg-${selectedNode.id}-${key}`;
              const hintId = `${inputId}-hint`;
              const errId = `${inputId}-err`;

              const errText =
                fieldErr?.code === "required"
                  ? m.configRequiredMissing(label)
                  : fieldErr?.code === "range"
                    ? m.configOutOfRange(label, fieldErr.min, fieldErr.max)
                    : fieldErr?.code === "integer"
                      ? m.configIntegerInvalid(label)
                      : "";

              return (
                <div key={key} className="flex flex-col gap-1">
                  <div className="flex items-baseline justify-between gap-2">
                    <label htmlFor={inputId} className="text-[13px] font-medium text-[var(--cb-text)]">
                      {label}{" "}
                      {isRequired ? (
                        <span className="text-[var(--cb-err)]" title={xcb?.required_reason?.[locale]}>
                          *
                        </span>
                      ) : null}
                    </label>
                    <span className="font-[var(--cb-font-mono)] text-[11.5px] text-[var(--cb-text-muted)]">
                      {prop.default !== undefined ? `${m.defaultPrefix}${JSON.stringify(prop.default)}` : isRequired ? m.requiredLabel : m.optionalUnset}
                    </span>
                  </div>

                  <span id={hintId} className="text-[12.5px] text-[var(--cb-text-muted)]">
                    {desc}
                  </span>

                  {prop.enum ? (
                    <select
                      id={inputId}
                      value={String(rawVal ?? prop.default ?? "")}
                      onChange={(e) => updateNodeConfig(selectedNode.id, key, e.target.value)}
                      aria-describedby={errText ? `${hintId} ${errId}` : hintId}
                      aria-invalid={Boolean(errText)}
                      className="rounded-md border border-[var(--cb-border-strong)] bg-white px-2.5 py-1.5 text-[13px] text-[var(--cb-text)]"
                    >
                      {prop.enum.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : prop.type === "number" ? (
                    <div className="flex items-center gap-3">
                      <input
                        type="range"
                        className="cb-slider flex-1"
                        aria-label={`${label} slider`}
                        min={prop.minimum ?? 0}
                        max={prop.maximum ?? 2}
                        step={0.1}
                        value={
                          typeof rawVal === "number"
                            ? Math.min(prop.maximum ?? 2, Math.max(prop.minimum ?? 0, rawVal))
                            : Number(prop.default ?? 0)
                        }
                        style={
                          {
                            "--attr-min": String(prop.minimum ?? 0),
                            "--attr-max": String(prop.maximum ?? 2),
                            "--control-value": String(
                              typeof rawVal === "number"
                                ? Math.min(prop.maximum ?? 2, Math.max(prop.minimum ?? 0, rawVal))
                                : Number(prop.default ?? 0)
                            ),
                          } as CSSProperties
                        }
                        onChange={(e) =>
                          updateNodeConfig(selectedNode.id, key, Number(e.target.value))
                        }
                      />
                      <input
                        id={inputId}
                        type="number"
                        step={0.1}
                        value={rawVal === undefined || rawVal === null ? "" : String(rawVal)}
                        onChange={(e) => {
                          const v = e.target.value;
                          updateNodeConfig(selectedNode.id, key, v === "" ? undefined : Number(v));
                        }}
                        aria-describedby={errText ? `${hintId} ${errId}` : hintId}
                        aria-invalid={Boolean(errText)}
                        className={`w-20 rounded-md border bg-white px-2 py-1 text-right font-[var(--cb-font-mono)] text-[13px] tabular-nums ${
                          errText ? "border-[var(--cb-err)]" : "border-[var(--cb-border-strong)]"
                        }`}
                      />
                    </div>
                  ) : prop.type === "integer" ? (
                    <div className="flex items-center gap-2">
                      <input
                        id={inputId}
                        type="number"
                        step={1}
                        placeholder={m.optionalUnset}
                        value={rawVal === undefined || rawVal === null ? "" : String(rawVal)}
                        onChange={(e) => {
                          const v = e.target.value;
                          updateNodeConfig(selectedNode.id, key, v === "" ? undefined : Number(v));
                        }}
                        aria-describedby={errText ? `${hintId} ${errId}` : hintId}
                        aria-invalid={Boolean(errText)}
                        className={`flex-1 rounded-md border bg-white px-2.5 py-1.5 font-[var(--cb-font-mono)] text-[13px] tabular-nums ${
                          errText ? "border-[var(--cb-err)]" : "border-[var(--cb-border-strong)]"
                        }`}
                      />
                      {rawVal !== undefined && (
                        <button
                          type="button"
                          onClick={() => updateNodeConfig(selectedNode.id, key, undefined)}
                          className="rounded-md border border-[var(--cb-border)] px-2 py-1.5 text-[12px] text-[var(--cb-text-muted)] hover:bg-[var(--cb-bg-subtle)]"
                        >
                          Clear
                        </button>
                      )}
                    </div>
                  ) : key === "system" ? (
                    <textarea
                      id={inputId}
                      rows={3}
                      value={String(rawVal ?? "")}
                      onChange={(e) => updateNodeConfig(selectedNode.id, key, e.target.value)}
                      aria-describedby={errText ? `${hintId} ${errId}` : hintId}
                      aria-invalid={Boolean(errText)}
                      className="w-full resize-y rounded-md border border-[var(--cb-border-strong)] bg-white px-2.5 py-2 text-[13px] text-[var(--cb-text)]"
                    />
                  ) : (
                    <input
                      id={inputId}
                      type="text"
                      value={String(rawVal ?? "")}
                      onChange={(e) => updateNodeConfig(selectedNode.id, key, e.target.value)}
                      aria-describedby={errText ? `${hintId} ${errId}` : hintId}
                      aria-invalid={Boolean(errText)}
                      className={`w-full rounded-md border bg-white px-2.5 py-1.5 font-[var(--cb-font-mono)] text-[13px] text-[var(--cb-text)] ${
                        errText ? "border-[var(--cb-err)]" : "border-[var(--cb-border-strong)]"
                      }`}
                    />
                  )}

                  {errText && (
                    <p id={errId} role="alert" className="m-0 text-[12.5px] font-medium text-[var(--cb-err)]">
                      {errText}
                    </p>
                  )}

                  {impact && (
                    <details className="mt-0.5 text-[12.5px] text-[var(--cb-text-muted)]">
                      <summary className="cursor-pointer font-medium text-[var(--cb-accent)]">
                        {m.whyToggle}
                      </summary>
                      <p className="m-0 mt-1 rounded-md bg-[var(--cb-bg-canvas)] p-2 leading-relaxed text-[var(--cb-text)]">
                        {impact}
                        {xcb?.required_reason?.[locale] ? ` ${xcb.required_reason[locale]}` : ""}
                      </p>
                    </details>
                  )}
                </div>
              );
            })}

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                onClick={() => resetNodeDefaults(selectedNode.id)}
                className="cb-btn-transition inline-flex items-center gap-1.5 rounded-md border border-[var(--cb-border)] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                {m.resetDefaults}
              </button>
              <button
                type="button"
                onClick={() => void saveAgentAsCopy()}
                className="cb-btn-transition inline-flex items-center gap-1.5 rounded-md border border-[var(--cb-border)] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
              >
                <Save className="h-3.5 w-3.5" aria-hidden="true" />
                {m.saveCopy}
              </button>
            </div>
          </form>
        )}
      </div>

      <div className="p-4">
        <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">{m.inputsHeading}</h4>
        <ul className="m-0 mt-2 flex list-none flex-col gap-2 p-0 text-[12.5px]">
          {Object.entries(meta?.inputs || {}).map(([pname, pspec]) => (
            <li key={pname} className="flex flex-col gap-0.5">
              <div className="flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-flex h-4 min-w-4 items-center justify-center rounded px-0.5 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                  style={{ backgroundColor: portColors[pspec.type] || "#64748b" }}
                >
                  {portTypeGlyph(pspec.type)}
                </span>
                <span className="font-medium text-[var(--cb-text)]">{pname}</span>
                <span className="font-[var(--cb-font-mono)] text-[11.5px] text-[var(--cb-text-muted)]">
                  {pspec.type}
                </span>
                <span className="text-[11.5px] text-[var(--cb-text-muted)]">
                  · {pspec.required ? m.portRequired : m.portOptional}
                </span>
              </div>
              <span className="text-[var(--cb-text-muted)]">{pspec.description[locale]}</span>
            </li>
          ))}
        </ul>

        <h4 className="m-0 mt-4 text-[13px] font-semibold text-[var(--cb-text)]">{m.outputsHeading}</h4>
        <ul className="m-0 mt-2 flex list-none flex-col gap-2 p-0 text-[12.5px]">
          {Object.entries(meta?.outputs || {}).map(([pname, pspec]) => (
            <li key={pname} className="flex flex-col gap-0.5">
              <div className="flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 font-[var(--cb-font-mono)] text-[10px] font-bold text-white"
                  style={{ backgroundColor: portColors[pspec.type] || "#64748b" }}
                >
                  {portTypeGlyph(pspec.type)}
                </span>
                <span className="font-medium text-[var(--cb-text)]">{pname}</span>
                <span className="font-[var(--cb-font-mono)] text-[11.5px] text-[var(--cb-text-muted)]">
                  {pspec.type}
                </span>
              </div>
              <span className="text-[var(--cb-text-muted)]">{pspec.description[locale]}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
