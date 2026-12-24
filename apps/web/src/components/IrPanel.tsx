import { Check, Copy, Download, Upload } from "lucide-react";
import { useState } from "react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";
import { serializeIRToYaml } from "../utils/irHelpers";

interface IrPanelProps {
  onOpenImport: () => void;
  onExportYaml: () => void;
}

export function IrPanel({ onOpenImport, onExportYaml }: IrPanelProps) {
  const { locale, ir, validationIssues } = useStudioStore();
  const m = getMessages(locale);
  const [copied, setCopied] = useState(false);

  const yamlText = serializeIRToYaml(ir);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(yamlText);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  return (
    <div className="flex h-full flex-col p-4">
      <div>
        <h3 className="m-0 text-[15px] font-semibold text-[var(--cb-text)]">{m.irHeading}</h3>
        <p className="m-0 mt-1 text-[12.5px] text-[var(--cb-text-muted)]">{m.irSubtitle}</p>
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded-md border border-[var(--cb-border)] bg-white px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-[var(--cb-ok)]" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
          {copied ? m.lensCopied : m.irCopy}
        </button>
        <button
          type="button"
          onClick={onExportYaml}
          className="inline-flex items-center gap-1 rounded-md border border-[var(--cb-border)] bg-white px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          {m.irDownload}
        </button>
        <button
          type="button"
          onClick={onOpenImport}
          className="inline-flex items-center gap-1 rounded-md border border-[var(--cb-accent)] bg-[var(--cb-accent-soft)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--cb-accent)] hover:bg-white"
        >
          <Upload className="h-3.5 w-3.5" aria-hidden="true" />
          {m.importYaml}
        </button>
      </div>

      {validationIssues.length > 0 && (
        <ul className="m-0 mt-3 list-none rounded-lg border border-[var(--cb-err-border)] bg-[var(--cb-err-soft)] p-3 text-[12.5px]">
          {validationIssues.map((issue, idx) => (
            <li key={idx} className="text-[var(--cb-err)]">
              <strong className="font-[var(--cb-font-mono)]">{issue.code}</strong> ({issue.field_path}):{" "}
              {issue.message}
            </li>
          ))}
        </ul>
      )}

      <pre
        data-testid="ir-yaml-preview"
        className="mt-3 min-h-0 flex-1 overflow-auto rounded-lg border border-[var(--cb-border)] bg-[#0f172a] p-3 font-[var(--cb-font-mono)] text-[12px] leading-relaxed text-[#e2e8f0]"
      >
        {yamlText}
      </pre>
    </div>
  );
}
