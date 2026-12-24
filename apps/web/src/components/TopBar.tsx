import { ChevronDown, Download, FileCode2, FolderOpen, Globe, Play, Save, Trash2, Upload } from "lucide-react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";

interface TopBarProps {
  onOpenImport: () => void;
  onExportYaml: () => void;
}

export function TopBar({ onOpenImport, onExportYaml }: TopBarProps) {
  const {
    locale,
    ir,
    catalog,
    recordingId,
    isRunning,
    setLocale,
    setAgentName,
    setRecordingId,
    loadPreset,
    saveAgent,
    saveAgentAsCopy,
    clearCanvas,
    runTurn,
  } = useStudioStore();
  const m = getMessages(locale);

  return (
    <header className="flex h-[52px] shrink-0 items-center justify-between gap-3 border-b border-[var(--cb-border)] bg-[var(--cb-bg-surface)] px-4">
      <div className="flex min-w-0 items-center gap-3">
        <a
          href="/"
          className="flex shrink-0 items-center gap-2 text-[15px] font-semibold tracking-tight text-[var(--cb-text)] no-underline"
        >
          <span
            aria-hidden="true"
            className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-[var(--cb-accent)] text-[12px] font-bold text-white"
          >
            C
          </span>
          <span>{m.appName}</span>
        </a>

        <span className="h-5 w-px bg-[var(--cb-border)]" aria-hidden="true" />

        <label className="sr-only" htmlFor="cb-agent-name">
          {m.agentNameLabel}
        </label>
        <input
          id="cb-agent-name"
          type="text"
          value={ir.metadata.name}
          onChange={(e) => setAgentName(e.target.value)}
          className="w-36 rounded-md border border-transparent bg-transparent px-2 py-1 text-[13px] font-medium text-[var(--cb-text)] hover:border-[var(--cb-border)] focus:border-[var(--cb-accent)] focus:bg-white sm:w-44"
        />

        <span
          className="hidden items-center gap-1.5 rounded-full border border-[var(--cb-ok-border)] bg-[var(--cb-ok-soft)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--cb-ok)] lg:inline-flex"
        >
          <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[var(--cb-ok)]" />
          {m.replayOfflineBadge}
        </span>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <div className="relative hidden shrink-0 xl:block">
          <label className="sr-only" htmlFor="cb-recording-select">
            {m.recordingLabel}
          </label>
          <select
            id="cb-recording-select"
            value={recordingId}
            onChange={(e) => setRecordingId(e.target.value)}
            style={{ appearance: "none", WebkitAppearance: "none", MozAppearance: "none", backgroundImage: "none" }}
            className="h-8 appearance-none whitespace-nowrap rounded-md border border-[var(--cb-border)] bg-white pl-2.5 pr-7 text-[13px] font-medium leading-none text-[var(--cb-text)] hover:border-[var(--cb-border-strong)]"
          >
            {(catalog?.recordings || []).map((rec) => (
              <option key={rec.id} value={rec.id}>
                {rec.title[locale]}
              </option>
            ))}
          </select>
          <ChevronDown
            className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--cb-text-muted)]"
            aria-hidden="true"
          />
        </div>

        <button
          type="button"
          onClick={() => void loadPreset("f01")}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-[var(--cb-border)] bg-white px-2.5 text-[13px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
        >
          <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="hidden md:inline">{m.loadF01}</span>
        </button>

        <button
          type="button"
          onClick={() => void saveAgent()}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-[var(--cb-border)] bg-white px-2.5 text-[13px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
        >
          <Save className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="hidden lg:inline">{m.save}</span>
        </button>

        <button
          type="button"
          onClick={() => void saveAgentAsCopy()}
          title={m.saveCopy}
          aria-label={m.saveCopy}
          className="cb-btn-transition hidden h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-[var(--cb-border)] bg-white px-2.5 text-[13px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)] xl:inline-flex"
        >
          <FileCode2 className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{m.saveCopy}</span>
        </button>

        <button
          type="button"
          onClick={onExportYaml}
          title={m.exportYaml}
          aria-label={m.exportYaml}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1 rounded-md border border-[var(--cb-border)] bg-white px-2 text-[13px] text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={onOpenImport}
          title={m.importYaml}
          aria-label={m.importYaml}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1 rounded-md border border-[var(--cb-border)] bg-white px-2 text-[13px] text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
        >
          <Upload className="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={clearCanvas}
          title={m.clearCanvas}
          aria-label={m.clearCanvas}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1 rounded-md border border-[var(--cb-border)] bg-white px-2 text-[13px] text-[var(--cb-err)] hover:bg-[var(--cb-err-soft)]"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={() => setLocale(locale === "zh" ? "en" : "zh")}
          aria-label={locale === "zh" ? "Switch language to English" : "切换界面语言为中文"}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-[var(--cb-border)] bg-white px-2.5 text-[13px] font-medium text-[var(--cb-text-muted)] hover:bg-[var(--cb-bg-subtle)] hover:text-[var(--cb-text)]"
        >
          <Globe className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{m.switchLang}</span>
        </button>

        <button
          type="button"
          onClick={() => void runTurn()}
          disabled={isRunning}
          className="cb-btn-transition inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md bg-[var(--cb-accent)] px-3.5 text-[13px] font-semibold text-white hover:bg-[var(--cb-accent-hover)] disabled:opacity-60"
        >
          <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
          <span>{isRunning ? m.running : m.run}</span>
        </button>
      </div>
    </header>
  );
}
