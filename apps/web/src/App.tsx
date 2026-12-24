import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent, type KeyboardEvent } from "react";
import { CanvasStage } from "./components/CanvasStage";
import { ConfigPanel } from "./components/ConfigPanel";
import { IrPanel } from "./components/IrPanel";
import { LibrarySidebar } from "./components/LibrarySidebar";
import { PromptLensPanel } from "./components/PromptLensPanel";
import { RunPanel } from "./components/RunPanel";
import { TopBar } from "./components/TopBar";
import { getMessages } from "./i18n/messages";
import { useStudioStore } from "./store/useStudioStore";
import type { InspectorTab } from "./types/ir";
import { serializeIRToYaml } from "./utils/irHelpers";

const TAB_ORDER: InspectorTab[] = ["config", "run", "lens", "ir"];

export function App() {
  const {
    locale,
    ir,
    activeTab,
    banner,
    init,
    setActiveTab,
    setBanner,
    importYaml,
  } = useStudioStore();
  const m = getMessages(locale);

  const importDialogRef = useRef<HTMLDialogElement>(null);
  const [importText, setImportText] = useState("");
  const [importError, setImportError] = useState("");
  const tabRefs = useRef<Record<InspectorTab, HTMLButtonElement | null>>({
    config: null,
    run: null,
    lens: null,
    ir: null,
  });

  useEffect(() => {
    void init();
  }, [init]);

  useEffect(() => {
    document.title = locale === "en" ? "Clearbox · Transparent Agent Lab" : "Clearbox · Agent 透明实验台";
  }, [locale]);

  const handleOpenImport = () => {
    setImportError("");
    setImportText(serializeIRToYaml(ir));
    importDialogRef.current?.showModal();
  };

  const handleExportYaml = () => {
    const yamlText = serializeIRToYaml(ir);
    const blob = new Blob([yamlText], { type: "text/yaml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safeName = (ir.metadata.name || "agent").replace(/[^\w\u4e00-\u9fa5-]+/g, "-");
    a.href = url;
    a.download = `${safeName}.clearbox.yaml`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleFileUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportText(await file.text());
    setImportError("");
  };

  const handleConfirmImport = async () => {
    const ok = await importYaml(importText);
    if (ok) {
      importDialogRef.current?.close();
      setImportError("");
    } else {
      setImportError(m.irValidateErrors);
    }
  };

  const handleTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, current: InspectorTab) => {
    const idx = TAB_ORDER.indexOf(current);
    let nextIdx = -1;
    if (event.key === "ArrowRight") nextIdx = (idx + 1) % TAB_ORDER.length;
    else if (event.key === "ArrowLeft") nextIdx = (idx - 1 + TAB_ORDER.length) % TAB_ORDER.length;
    else if (event.key === "Home") nextIdx = 0;
    else if (event.key === "End") nextIdx = TAB_ORDER.length - 1;
    if (nextIdx >= 0) {
      event.preventDefault();
      const targetTab = TAB_ORDER[nextIdx];
      setActiveTab(targetTab);
      tabRefs.current[targetTab]?.focus();
    }
  };

  const tabLabel = (tab: InspectorTab) => {
    if (tab === "config") return m.tabConfig;
    if (tab === "run") return m.tabRun;
    if (tab === "lens") return m.tabLens;
    return m.tabIr;
  };

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-[var(--cb-bg-canvas)]">
      <a href="#cb-canvas-main" className="cb-skip-link">
        {m.skipToCanvas}
      </a>

      <TopBar onOpenImport={handleOpenImport} onExportYaml={handleExportYaml} />

      {banner && (
        <div
          role={banner.kind === "error" ? "alert" : "status"}
          data-testid="studio-banner"
          className={`flex shrink-0 items-center justify-between gap-3 border-b px-4 py-2 text-[13px] ${
            banner.kind === "error"
              ? "border-[var(--cb-err-border)] bg-[var(--cb-err-soft)] text-[var(--cb-err)]"
              : banner.kind === "warning"
                ? "border-[var(--cb-warn-border)] bg-[var(--cb-warn-soft)] text-[var(--cb-warn)]"
                : banner.kind === "success"
                  ? "border-[var(--cb-ok-border)] bg-[var(--cb-ok-soft)] text-[var(--cb-ok)]"
                  : "border-[var(--cb-border)] bg-[var(--cb-accent-soft)] text-[var(--cb-accent)]"
          }`}
        >
          <div className="flex min-w-0 items-center gap-2">
            {banner.kind === "error" || banner.kind === "warning" ? (
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            ) : banner.kind === "success" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            ) : (
              <Info className="h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            <span className="font-semibold">{banner.title}</span>
            {banner.detail && <span className="truncate opacity-90">{banner.detail}</span>}
          </div>
          <button
            type="button"
            onClick={() => setBanner(null)}
            aria-label={m.dismiss}
            className="shrink-0 rounded p-0.5 hover:bg-black/5"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="flex min-h-0 flex-1 overflow-hidden">
        <LibrarySidebar />

        <CanvasStage />

        <aside
          aria-label="Inspector"
          className="flex w-[332px] shrink-0 flex-col border-l border-[var(--cb-border)] bg-[var(--cb-bg-surface)] xl:w-[372px]"
        >
          <div
            role="tablist"
            aria-label="Inspector panels"
            className="flex shrink-0 border-b border-[var(--cb-border)] px-2"
          >
            {TAB_ORDER.map((tab) => {
              const selected = activeTab === tab;
              return (
                <button
                  key={tab}
                  ref={(el) => {
                    tabRefs.current[tab] = el;
                  }}
                  type="button"
                  role="tab"
                  id={`cb-tab-${tab}`}
                  aria-selected={selected}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setActiveTab(tab)}
                  onKeyDown={(e) => handleTabKeyDown(e, tab)}
                  className={`cb-tab flex-1 whitespace-nowrap px-2 py-2.5 text-[13px] font-medium ${
                    selected
                      ? "text-[var(--cb-accent)]"
                      : "text-[var(--cb-text-muted)] hover:text-[var(--cb-text)]"
                  }`}
                >
                  {tabLabel(tab)}
                </button>
              );
            })}
          </div>

          <div
            role="tabpanel"
            aria-labelledby={`cb-tab-${activeTab}`}
            className="min-h-0 flex-1 overflow-y-auto"
          >
            {activeTab === "config" && <ConfigPanel />}
            {activeTab === "run" && <RunPanel />}
            {activeTab === "lens" && <PromptLensPanel />}
            {activeTab === "ir" && (
              <IrPanel onOpenImport={handleOpenImport} onExportYaml={handleExportYaml} />
            )}
          </div>
        </aside>
      </div>

      <dialog
        ref={importDialogRef}
        aria-labelledby="cb-import-title"
        className="cb-dialog w-[min(640px,92vw)] rounded-xl border border-[var(--cb-border)] bg-white p-0 shadow-xl"
      >
        <div className="flex items-center justify-between border-b border-[var(--cb-border)] px-5 py-3.5">
          <h1 id="cb-import-title" className="m-0 text-[16px] font-semibold text-[var(--cb-text)]">
            {m.irImportTitle}
          </h1>
          <button
            type="button"
            onClick={() => importDialogRef.current?.close()}
            aria-label={m.irImportCancel}
            className="rounded p-1 text-[var(--cb-text-muted)] hover:bg-[var(--cb-bg-subtle)]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="flex flex-col gap-3 p-5">
          <p className="m-0 text-[13px] text-[var(--cb-text-muted)]">{m.irImportHint}</p>
          <input
            type="file"
            accept=".yaml,.yml,text/yaml"
            onChange={(e) => void handleFileUpload(e)}
            className="text-[13px] text-[var(--cb-text)]"
          />
          <label htmlFor="cb-import-textarea" className="sr-only">
            {m.irImportTitle}
          </label>
          <textarea
            id="cb-import-textarea"
            rows={12}
            value={importText}
            placeholder={m.irImportPlaceholder}
            onChange={(e) => {
              setImportText(e.target.value);
              setImportError("");
            }}
            className="w-full rounded-lg border border-[var(--cb-border-strong)] bg-[#0f172a] p-3 font-[var(--cb-font-mono)] text-[12px] text-[#e2e8f0]"
          />
          {importError && (
            <p role="alert" className="m-0 text-[13px] font-medium text-[var(--cb-err)]">
              {importError}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => importDialogRef.current?.close()}
              className="rounded-md border border-[var(--cb-border-strong)] bg-white px-4 py-1.5 text-[13px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
            >
              {m.irImportCancel}
            </button>
            <button
              type="button"
              onClick={() => void handleConfirmImport()}
              className="rounded-md bg-[var(--cb-accent)] px-4 py-1.5 text-[13px] font-semibold text-white hover:bg-[var(--cb-accent-hover)]"
            >
              {m.irImportConfirm}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
export default App;
