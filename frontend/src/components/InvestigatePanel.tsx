import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Schemas } from "../api/client";
import type { ApiError, ProductApi } from "../api/productApi";
import {
  InvestigationControls,
  RunDetails,
  SETTING_LABELS,
} from "./InvestigationControls";
import { ErrorNotice } from "./ErrorNotice";
import type { ViewerTarget } from "./SourceViewer";
import {
  evidenceBasisLabel,
  sourceKindLabel,
  unconfirmedSummary,
} from "./sourceKind";

type InvestigationRecord = Schemas["ProductInvestigation"];

interface Run {
  key: number;
  question: string;
  record: InvestigationRecord | null;
  error: ApiError | null;
  timedOut: boolean;
}

const OUTCOMES: Readonly<Record<string, string>> = {
  // The service's "supported": each finding carries verified citations. The
  // citations confirm the lines exist; they do not prove the statement.
  complete:
    "Supported: each finding has verified citations (they confirm the lines exist, not that they prove the statement)",
  partial: "Partial: some statements may be unsupported or evidence unread",
  none: "No supported findings",
  unknown: "Result not classified",
};

/** Reasons the service has documented. Anything else falls through to the
 * default branch: the service may add reasons without a Foundry release. */
const STOP_REASONS: Readonly<Record<string, string>> = {
  repeated_action: "The investigation repeated an action and was stopped.",
  invalid_model_output:
    "The model produced output the service could not accept.",
  stale_generation: "The repository was re-indexed during the run.",
  finished: "The investigation finished.",
  tool_call_budget: "It reached its limit on tool calls.",
  model_call_budget: "It reached its limit on model calls.",
  byte_budget: "It reached its limit on data read.",
  time_budget: "It ran out of time.",
  model_unavailable: "The model was unavailable.",
  foundry_unavailable: "Foundry could not read the repository's evidence.",
  context_exceeded: "The model's context limit was reached.",
  token_budget: "It reached the run's token budget.",
  cost_budget: "It reached the run's money budget.",
  cost_cap: "The investigation service's spending limit stopped it.",
  cost_unknown:
    "The investigation service could not establish the cost, so it stopped.",
  model_exhausted: "The model could not continue.",
  scope_mismatch:
    "It received evidence outside the requested repository or generation.",
  invalid_source: "It received source it could not verify.",
};

/** Longer than the longest run the service allows (300 s of wall time) plus
 * its worker allowance. After this the user can ask again; the run goes on. */
export const MAX_WAIT_MS = 330_000;

export function stopReasonLabel(
  reason: string | null | undefined,
  settings?: Readonly<Record<string, number | string | null>>,
): string {
  if (!reason) return "";
  if (reason === "context_exceeded") {
    // #557: say which setting to raise and what it was.
    const name = SETTING_LABELS.planning_context_tokens;
    const value = settings?.planning_context_tokens;
    return (
      `${STOP_REASONS.context_exceeded} Raise "${name}" under "Run settings and ` +
      `limits"` +
      (value != null ? ` (it was ${value}).` : " (the default applied).")
    );
  }
  return STOP_REASONS[reason] ?? `Stopped: ${reason}`;
}

export function InvestigatePanel({
  api,
  repoId,
  generationId,
  pollMs = 2000,
  maxWaitMs = MAX_WAIT_MS,
  onOpenSource,
  onStale,
}: {
  api: ProductApi;
  repoId: string;
  generationId: string;
  pollMs?: number;
  maxWaitMs?: number;
  onOpenSource: (target: ViewerTarget) => void;
  onStale: () => void;
}) {
  // null means loading or unavailable. Only the synthetic fixture needs no selection.
  const [choice, setChoice] = useState<Schemas["Selection"] | null | undefined>(null);
  const [question, setQuestion] = useState("");
  const [runs, setRuns] = useState<Run[]>([]);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<ApiError | null>(null);
  const mounted = useRef(true);
  const counter = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  function patch(key: number, change: Partial<Run>) {
    if (!mounted.current) return;
    setRuns((all) => all.map((r) => (r.key === key ? { ...r, ...change } : r)));
  }

  async function track(key: number, runId: string) {
    const deadline = Date.now() + maxWaitMs;
    while (mounted.current) {
      await new Promise((resolve) => setTimeout(resolve, pollMs));
      if (!mounted.current) return;
      const result = await api.getInvestigation(repoId, runId);
      if (!mounted.current) return;
      if (!result.ok) {
        patch(key, { error: result.error });
        if (result.error.code === "stale") onStale();
        return;
      }
      patch(key, { record: result.data, error: null });
      if (result.data.status !== "running") return;
      if (Date.now() > deadline) {
        patch(key, { timedOut: true });
        return;
      }
    }
  }

  function checkAgain(key: number, runId: string) {
    patch(key, { timedOut: false });
    void track(key, runId);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || starting || choice === null) return;
    setStarting(true);
    setStartError(null);
    const result = choice
      ? await api.startInvestigation(repoId, generationId, text, choice)
      : await api.startInvestigation(repoId, generationId, text);
    if (!mounted.current) return;
    setStarting(false);
    if (!result.ok) {
      setStartError(result.error);
      if (result.error.code === "stale") onStale();
      return;
    }
    const key = ++counter.current;
    setRuns((all) => [
      { key, question: text, record: result.data, error: null, timedOut: false },
      ...all,
    ]);
    void track(key, result.data.run_id);
  }

  return (
    <section aria-label="Investigate">
      <h2>Investigate</h2>
      <p className="hint">
        An investigation reads the repository step by step and reports what it
        found, what it could not establish, and why it stopped. Partial results
        and runs with no findings are normal outcomes.
      </p>
      <InvestigationControls api={api} repoId={repoId} onChoice={setChoice} />
      <form id="investigation-question" onSubmit={submit}>
        <label>
          Question{" "}
          <textarea
            value={question}
            maxLength={2000}
            rows={3}
            onChange={(e) => setQuestion(e.target.value)}
          />
        </label>{" "}
        <button type="submit" disabled={starting || choice === null || !question.trim()}>
          {starting ? "Starting…" : "Investigate"}
        </button>
      </form>
      {startError ? (
        <>
          <ErrorNotice error={startError} />
          <p className="hint">Ask is still available.</p>
        </>
      ) : null}
      {runs.map((run) => (
        <RunView
          key={run.key}
          api={api}
          repoId={repoId}
          run={run}
          sessionGenerationId={generationId}
          onOpenSource={onOpenSource}
          onCheckAgain={checkAgain}
        />
      ))}
    </section>
  );
}

function Excerpt({
  api,
  repoId,
  runId,
  citationId,
}: {
  api: ProductApi;
  repoId: string;
  runId: string;
  citationId: string;
}) {
  const [state, setState] = useState<
    | { status: "idle" }
    | { status: "loading" }
    | { status: "ok"; data: Schemas["InvestigationCitationText"] }
    | { status: "error"; error: ApiError }
  >({ status: "idle" });
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function load() {
    setState({ status: "loading" });
    const result = await api.getInvestigationCitation(repoId, runId, citationId);
    if (!mounted.current) return;
    setState(
      result.ok
        ? { status: "ok", data: result.data }
        : { status: "error", error: result.error },
    );
  }

  return (
    <>
      <button type="button" onClick={() => void load()} disabled={state.status === "loading"}>
        Show recorded excerpt
      </button>
      {state.status === "error" ? <ErrorNotice error={state.error} /> : null}
      {state.status === "ok" ? (
        <figure aria-label="Recorded excerpt">
          <figcaption className="meta">
            Recorded excerpt of <code>{state.data.path}</code> lines{" "}
            {state.data.start_line}–{state.data.end_line} from generation{" "}
            {state.data.generation_id}. This is the text the investigation
            stored; it is not read from the repository now and may differ from
            the current source.
            {state.data.evidence_mode === "fixture" ? " Synthetic fixture data." : ""}
            {state.data.source_kind
              ? ` Source type: ${sourceKindLabel(state.data.source_kind)}.`
              : ""}
          </figcaption>
          <pre>
            <code>{state.data.text}</code>
          </pre>
        </figure>
      ) : null}
    </>
  );
}

function RunView({
  api,
  repoId,
  run,
  sessionGenerationId,
  onOpenSource,
  onCheckAgain,
}: {
  api: ProductApi;
  repoId: string;
  run: Run;
  sessionGenerationId: string;
  onOpenSource: (target: ViewerTarget) => void;
  onCheckAgain: (key: number, runId: string) => void;
}) {
  const { record } = run;
  const findings = record?.findings ?? [];
  const unconfirmed = unconfirmedSummary(findings.map((f) => f.evidence_basis));
  return (
    <article className="answer" aria-label={`Investigation ${record?.run_id ?? run.key}`}>
      <h3>{run.question}</h3>
      {record?.execution && <RunDetails execution={record.execution} />}
      {run.error ? <ErrorNotice error={run.error} /> : null}
      {record && record.status === "running" && !run.error ? (
        run.timedOut ? (
          <p role="status">
            Still running after a long wait.{" "}
            <button type="button" onClick={() => onCheckAgain(run.key, record.run_id)}>
              Check again
            </button>
          </p>
        ) : (
          <p role="status">Running…</p>
        )
      ) : null}
      {record && record.status === "failed" ? (
        <p role="status">
          {record.failure_code === "llm_unavailable"
            ? "The investigation did not complete: the model gateway was unavailable."
            : `The investigation did not complete (${record.failure_code ?? "unknown"}).`}
        </p>
      ) : null}
      {record && record.status === "cancelled" ? (
        <p role="status">The investigation was cancelled. It has no answer.</p>
      ) : null}
      {record && record.status === "finished" ? (
        <>
          {record.evidence_mode === "fixture" ? (
            <p role="note" className="notice">
              Synthetic fixture data, not derived from this repository.
            </p>
          ) : null}
          <p>
            <strong>{OUTCOMES[record.outcome ?? "unknown"] ?? "Result not classified"}</strong>
            {record.stop_reason
              ? ` · ${stopReasonLabel(record.stop_reason, {
                  ...record.execution?.effective?.limits,
                  ...record.execution?.effective?.model_settings,
                })}`
              : ""}
          </p>
          {unconfirmed ? (
            <p role="note" className="notice">
              {unconfirmed}
            </p>
          ) : null}
          <p className="meta">
            Indexed generation {record.generation_id}
            {record.envelope?.commit_sha
              ? ` · commit ${record.envelope.commit_sha.slice(0, 12)}`
              : " · commit not recorded"}
          </p>
          <h4>Findings</h4>
          {record.findings && record.findings.length > 0 ? (
            <ul>
              {record.findings.map((finding, i) => (
                <li key={i}>
                  {finding.statement}
                  <p className="meta">
                    {evidenceBasisLabel(finding.evidence_basis, finding.evidence.length)}
                  </p>
                  <ul className="citations">
                    {finding.evidence.map((ev, j) => {
                      const older = ev.generation_id !== sessionGenerationId;
                      return (
                        <li key={j}>
                          <code>{ev.path}</code>{" "}
                          {ev.source_kind ? (
                            <>
                              <span className="meta source-kind">
                                {sourceKindLabel(ev.source_kind)}
                              </span>{" "}
                            </>
                          ) : null}
                          {older ? (
                            <span className="meta">
                              older generation: the source jump is disabled
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() =>
                                onOpenSource({
                                  repoId: ev.repo_id,
                                  path: ev.path,
                                  generationId: ev.generation_id,
                                  highlight: { start: ev.start_line, end: ev.end_line },
                                })
                              }
                            >
                              Show lines {ev.start_line}–{ev.end_line}
                            </button>
                          )}
                          {ev.citation_id && record ? (
                            <>
                              {" "}
                              <Excerpt
                                api={api}
                                repoId={repoId}
                                runId={record.run_id}
                                citationId={ev.citation_id}
                              />
                            </>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                </li>
              ))}
            </ul>
          ) : (
            <p>No findings were recorded.</p>
          )}
          <h4>Open gaps</h4>
          {record.open_gaps && record.open_gaps.length > 0 ? (
            <ul>
              {record.open_gaps.map((gap, i) => (
                <li key={i}>{gap}</li>
              ))}
            </ul>
          ) : (
            <p>None reported.</p>
          )}
          {record.limitations && record.limitations.length > 0 ? (
            <>
              <h4>Limitations</h4>
              <ul>
                {record.limitations.map((limitation, i) => (
                  <li key={i}>{limitation}</li>
                ))}
              </ul>
            </>
          ) : null}
          {record.rejected_citations && record.rejected_citations.length > 0 ? (
            <>
              <h4>Rejected citations</h4>
              <p className="meta">
                Verification refused these, so the statements are not supported.
              </p>
              <ul>
                {record.rejected_citations.map((item, i) => (
                  <li key={i}>
                    {item.statement} <span className="meta">({item.reason})</span>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </>
      ) : null}
    </article>
  );
}
