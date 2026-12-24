import { AlertCircle, ArrowRight, CheckCircle2, Play, Plus, RotateCcw, Save } from "lucide-react";
import { getMessages } from "../i18n/messages";
import { useStudioStore } from "../store/useStudioStore";

export function RunPanel() {
  const {
    locale,
    catalog,
    recordingId,
    branch,
    sessionId,
    sessionVersion,
    sessionMessages,
    question,
    isRunning,
    activeRun,
    runHistory,
    setBranch,
    setQuestion,
    setSessionId,
    newSession,
    runTurn,
    restoreDefaultsAndRerun,
    saveAgentAsCopy,
    inspectRun,
    setActiveTab,
  } = useStudioStore();
  const m = getMessages(locale);

  const rec = catalog?.recordings.find((r) => r.id === recordingId);
  const branches = rec?.branches || [];

  const statusLabel = (st: string) => {
    switch (st) {
      case "succeeded":
        return m.statusSucceeded;
      case "timed_out":
        return m.statusTimedOut;
      case "cancelled":
        return m.statusCancelled;
      case "limit_exceeded":
        return m.statusLimitExceeded;
      default:
        return m.statusFailed;
    }
  };

  const roleLabel = (role: string) => {
    if (role === "user") return m.roleUser;
    if (role === "assistant") return m.roleAssistant;
    if (role === "system") return m.roleSystem;
    return m.roleTool;
  };

  const answerText =
    activeRun?.outputs &&
    typeof activeRun.outputs.answer === "object" &&
    activeRun.outputs.answer !== null
      ? String((activeRun.outputs.answer as { content?: unknown }).content ?? "")
      : "";

  const quickInputs = [
    { label: "A1", text: "我叫小明。", branch: "A" },
    { label: "A2 / B1", text: "我叫什么？", branch: branch },
    { label: "甲 / 乙", text: "你好", branch: branch },
  ];

  return (
    <div className="flex flex-col divide-y divide-[var(--cb-border)]">
      <form
        className="flex flex-col gap-3 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          void runTurn();
        }}
      >
        <div className="grid grid-cols-2 gap-2.5">
          <div className="flex flex-col gap-1">
            <label htmlFor="cb-session-id" className="text-[12.5px] font-medium text-[var(--cb-text)]">
              {m.sessionLabel}
            </label>
            <div className="flex gap-1">
              <input
                id="cb-session-id"
                type="text"
                value={sessionId}
                onChange={(e) => void setSessionId(e.target.value)}
                className="min-w-0 flex-1 rounded-md border border-[var(--cb-border-strong)] bg-white px-2 py-1 font-[var(--cb-font-mono)] text-[12.5px]"
              />
              <button
                type="button"
                onClick={newSession}
                title={m.newSession}
                aria-label={m.newSession}
                className="shrink-0 rounded-md border border-[var(--cb-border)] bg-white px-2 py-1 text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="cb-branch-select" className="text-[12.5px] font-medium text-[var(--cb-text)]">
              {m.branchLabel}
            </label>
            <select
              id="cb-branch-select"
              value={branch ?? ""}
              onChange={(e) => setBranch(e.target.value || null)}
              className="rounded-md border border-[var(--cb-border-strong)] bg-white px-2 py-1 text-[12.5px]"
            >
              <option value="">{m.branchAll}</option>
              {branches.map((br) => (
                <option key={br.id} value={br.id}>
                  {br.id}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="cb-question-input" className="text-[12.5px] font-medium text-[var(--cb-text)]">
            {m.questionLabel}
          </label>
          <textarea
            id="cb-question-input"
            rows={2}
            value={question}
            placeholder={m.questionPlaceholder}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void runTurn();
              }
            }}
            className="w-full resize-y rounded-md border border-[var(--cb-border-strong)] bg-white px-2.5 py-2 text-[13.5px] text-[var(--cb-text)]"
          />
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[12px]">
            <span className="text-[var(--cb-text-muted)]">{m.quickFillHeading}:</span>
            {quickInputs.map((item) => (
              <button
                key={item.text}
                type="button"
                onClick={() => {
                  setQuestion(item.text);
                  if (item.label === "A1") setBranch("A");
                }}
                className="rounded border border-[var(--cb-border)] bg-[var(--cb-bg-canvas)] px-2 py-0.5 text-[12px] text-[var(--cb-text)] hover:border-[var(--cb-accent)]"
              >
                {item.text}
              </button>
            ))}
          </div>
        </div>

        <button
          type="submit"
          disabled={isRunning}
          className="cb-btn-transition inline-flex items-center justify-center gap-1.5 rounded-md bg-[var(--cb-accent)] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[var(--cb-accent-hover)] disabled:opacity-60"
        >
          <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
          <span>{isRunning ? m.running : m.sendTurn}</span>
        </button>
      </form>

      {activeRun && (
        <div className="p-4">
          <div className="flex items-center justify-between gap-2">
            <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">{m.resultHeading}</h4>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-medium ${
                activeRun.status === "succeeded"
                  ? "bg-[var(--cb-ok-soft)] text-[var(--cb-ok)]"
                  : "bg-[var(--cb-err-soft)] text-[var(--cb-err)]"
              }`}
            >
              {activeRun.status === "succeeded" ? (
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {statusLabel(activeRun.status)}
            </span>
          </div>

          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-[var(--cb-text-muted)] tabular-nums">
            <span>
              {m.sessionVersionLabel}: v{activeRun.initial_session_version} →{" "}
              {activeRun.final_session_version !== null ? `v${activeRun.final_session_version}` : `v${activeRun.initial_session_version}`}
            </span>
            <span>{m.outboundZero}</span>
          </div>

          {activeRun.status === "succeeded" ? (
            <div className="mt-3 rounded-lg border border-[var(--cb-ok-border)] bg-[var(--cb-ok-soft)] p-3">
              <div className="text-[12px] font-medium text-[var(--cb-ok)]">{m.answerLabel}</div>
              <div
                data-testid="run-answer-text"
                className="mt-1 text-[15px] font-semibold text-[var(--cb-text)]"
              >
                {answerText}
              </div>
            </div>
          ) : (
            activeRun.error && (
              <div
                role="alert"
                className="mt-3 rounded-lg border border-[var(--cb-err-border)] bg-[var(--cb-err-soft)] p-3 text-[12.5px]"
              >
                <div className="font-mono font-semibold text-[var(--cb-err)]">
                  {activeRun.error.error_type}
                </div>
                <p className="m-0 mt-1 text-[var(--cb-text)]">{activeRun.error.message}</p>
                {activeRun.error.first_diff && (
                  <dl className="m-0 mt-2 grid grid-cols-[auto_1fr] gap-x-2 gap-y-1 rounded bg-white/80 p-2 font-[var(--cb-font-mono)] text-[12px]">
                    <dt className="text-[var(--cb-text-muted)]">{m.firstDiffLabel}</dt>
                    <dd className="m-0 text-[var(--cb-text)]">{activeRun.error.first_diff.path}</dd>
                    <dt className="text-[var(--cb-text-muted)]">{m.expectedLabel}</dt>
                    <dd className="m-0 text-[var(--cb-ok)]">
                      {JSON.stringify(activeRun.error.first_diff.expected)}
                    </dd>
                    <dt className="text-[var(--cb-text-muted)]">{m.actualLabel}</dt>
                    <dd className="m-0 text-[var(--cb-err)]">
                      {JSON.stringify(activeRun.error.first_diff.actual)}
                    </dd>
                  </dl>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => void restoreDefaultsAndRerun()}
                    className="inline-flex items-center gap-1 rounded-md bg-[var(--cb-accent)] px-2.5 py-1.5 text-[12px] font-semibold text-white hover:bg-[var(--cb-accent-hover)]"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    {m.resetDefaultsAndRerun}
                  </button>
                  <button
                    type="button"
                    onClick={() => void saveAgentAsCopy()}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--cb-border-strong)] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[var(--cb-text)] hover:bg-[var(--cb-bg-subtle)]"
                  >
                    <Save className="h-3.5 w-3.5" aria-hidden="true" />
                    {m.saveCopyKeepEdits}
                  </button>
                </div>
              </div>
            )
          )}

          {(activeRun.captured_requests?.length || 0) > 0 && (
            <button
              type="button"
              onClick={() => setActiveTab("lens")}
              className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-[var(--cb-accent)] bg-[var(--cb-accent-soft)] px-3 py-1.5 text-[13px] font-medium text-[var(--cb-accent)] hover:bg-white"
            >
              <span>{m.tabLens}</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      )}

      <div className="p-4">
        <div className="flex items-baseline justify-between gap-2">
          <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">
            {m.sessionMessagesHeading}
          </h4>
          <span
            data-testid="session-version-badge"
            className="font-[var(--cb-font-mono)] text-[12px] text-[var(--cb-text-muted)] tabular-nums"
          >
            {sessionId} · v{sessionVersion}
          </span>
        </div>
        {sessionMessages.length === 0 ? (
          <p className="mt-2 text-[12.5px] text-[var(--cb-text-muted)]">{m.noSessionMessages}</p>
        ) : (
          <ol className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0">
            {sessionMessages.map((msg, idx) => (
              <li
                key={idx}
                className="rounded-md border border-[var(--cb-border)] bg-[var(--cb-bg-canvas)] px-2.5 py-1.5 text-[12.5px]"
              >
                <span className="font-semibold text-[var(--cb-text-muted)]">
                  {roleLabel(msg.role)}：
                </span>
                <span className="text-[var(--cb-text)]">{String(msg.content ?? "")}</span>
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="p-4">
        <h4 className="m-0 text-[13px] font-semibold text-[var(--cb-text)]">
          {m.runHistoryHeading}
        </h4>
        {runHistory.length === 0 ? (
          <p className="mt-2 text-[12.5px] text-[var(--cb-text-muted)]">{m.noRunsYet}</p>
        ) : (
          <ul className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0">
            {runHistory.slice(0, 12).map((run) => (
              <li key={run.run_id}>
                <button
                  type="button"
                  onClick={() => void inspectRun(run.run_id)}
                  className={`flex w-full items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-left text-[12.5px] ${
                    activeRun?.run_id === run.run_id
                      ? "border-[var(--cb-accent)] bg-[var(--cb-accent-soft)]"
                      : "border-[var(--cb-border)] bg-white hover:bg-[var(--cb-bg-canvas)]"
                  }`}
                >
                  <div className="min-w-0 flex-1 truncate">
                    <span className="font-[var(--cb-font-mono)] text-[11.5px] text-[var(--cb-text-muted)]">
                      {run.session_id} v{run.initial_session_version}
                    </span>{" "}
                    <span className="font-medium text-[var(--cb-text)]">
                      {String(run.inputs?.question ?? "")}
                    </span>
                  </div>
                  <span
                    className={`shrink-0 text-[11.5px] font-medium ${
                      run.status === "succeeded" ? "text-[var(--cb-ok)]" : "text-[var(--cb-err)]"
                    }`}
                  >
                    {statusLabel(run.status)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
