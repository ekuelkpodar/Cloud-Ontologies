// Shared pieces of the twin, simulation and governance views.
import { useState, type ReactNode } from "react";
import type { ProblemBody } from "../api/client";
import { createBaselineScenario, listScenarios } from "../api/endpoints";
import type { Candidate, Job, PlanResult, Reason } from "../api/opsTypes";
import { text } from "../lib/download";
import { ms, num, pct, podSeconds, secs } from "../lib/format";
import { isTerminal, type JobState } from "../lib/useJob";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";
import { Note } from "./Async";
import { DataTable } from "./DataTable";
import { ClaimButton } from "./Inspector";
import { ProblemBanner } from "./ProblemBanner";

/** Marks a number or panel as simulation output. Wording comes from the API's own data_label where there is one. */
export function Synthetic({ label = "synthetic simulation" }: { label?: string }) {
  return <span className="synthetic">{label}</span>;
}

export function EvidenceList({ ids }: { ids: string[] }) {
  if (ids.length === 0) return <span className="muted">no claim attached</span>;
  return (
    <span className="row-actions">
      {ids.map((id) => (
        <ClaimButton key={id} id={id} label={`Claim ${id.slice(0, 8)}…`} />
      ))}
    </span>
  );
}

const STATUS_TEXT: Record<string, string> = {
  queued: "queued: waiting for a worker", running: "running", succeeded: "succeeded", failed: "failed", canceled: "canceled", timed_out: "timed out",
};

/** The job's real state as last reported by the server. No progress bar: the API reports no percentage. */
export function JobBanner<R>({ state, what }: { state: JobState<R>; what: string }) {
  const job = state.job;
  return (
    <>
      <div className="job" role="status" aria-live="polite">
        {job ? (
          <>
            <span>
              {what}: <strong data-testid="job-status">{STATUS_TEXT[job.status] ?? job.status}</strong>
            </span>
            {!isTerminal(job.status) ? (
              <>
                {job.progress ? (
                  <span data-testid="job-progress">
                    <progress value={job.progress.done} max={job.progress.total} aria-label={`${what} progress`} /> {job.progress.done} of {job.progress.total} {job.progress.unit} finished
                  </span>
                ) : null}
                <span className="muted">checked {state.watchedSeconds} s after this page started watching; polling every second</span>
                <button type="button" className="btn small" onClick={state.cancel}>Cancel job</button>
              </>
            ) : (
              <span className="muted">job <code>{job.experiment_id}</code></span>
            )}
          </>
        ) : state.problem ? <span>{what}: state unknown</span> : <span>{what}: reading job state…</span>}
      </div>
      {state.problem ? <ProblemBanner problem={state.problem} context="Could not read the job" /> : null}
      {job && job.status !== "succeeded" && isTerminal(job.status) ? <Note kind="warn">The job ended as “{job.status}” and produced no result.{job.error ? ` Reported error: ${text(job.error)}` : ""}</Note> : null}
    </>
  );
}

export function succeeded<R>(job: Job<R> | undefined): R | null {
  return job && job.status === "succeeded" && job.result ? job.result : null;
}

/** Scenario chooser shared by the twin studio and the lab. */
export function ScenarioPicker({ value, onChange, reloadKey = 0 }: { value: string | null; onChange: (id: string) => void; reloadKey?: number }) {
  const { token } = useSession();
  const [tick, setTick] = useState(0);
  const list = useAsync(() => listScenarios(), [token, reloadKey, tick]);
  const [name, setName] = useState("baseline");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody>();
  const create = async () => {
    setBusy(true);
    setProblem(undefined);
    try {
      const sc = await createBaselineScenario(name.trim());
      setTick((n) => n + 1);
      onChange(sc.scenario_id);
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  };
  const items = list.data?.items ?? [];
  return (
    <div className="panel">
      <h2>Scenario</h2>
      <div className="inline-form">
        <div>
          <label htmlFor="scenario-pick">Open a scenario</label>
          <select id="scenario-pick" value={value ?? ""} onChange={(e) => e.target.value && onChange(e.target.value)} disabled={items.length === 0}>
            <option value="">{list.loading && !list.data ? "Loading scenarios…" : items.length ? "Choose a scenario…" : "No scenario exists yet"}</option>
            {items.map((s) => (
              <option key={s.scenario_id} value={s.scenario_id}>
                {s.name} · {s.scenario_id.slice(0, 11)}…{s.parent_id ? " (fork)" : ""}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="scenario-new">New baseline scenario name</label>
          <input id="scenario-new" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </div>
        <button type="button" className="btn" disabled={busy || name.trim() === ""} onClick={create}>
          Create baseline from a new snapshot
        </button>
      </div>
      <p className="muted">A baseline scenario is an immutable copy of what the graph knows at the server's “now”. Creating one writes a snapshot bookmark and a scenario record; it never writes observed state.</p>
      {list.error ? <ProblemBanner problem={list.error} onRetry={list.reload} context="Could not list scenarios" /> : null}
      {problem ? <ProblemBanner problem={problem} context="Could not create the scenario" /> : null}
    </div>
  );
}

export function Reasons({ reasons }: { reasons: Reason[] }) {
  if (reasons.length === 0) return <span className="muted">passes every hard gate</span>;
  return (
    <ul className="plain">
      {reasons.map((r, i) => (
        <li key={i}>
          <strong>{r.gate}:</strong> {r.detail}
          {r.arithmetic ? (
            <details>
              <summary>Show the arithmetic</summary>
              <ul className="arith">
                {r.arithmetic.map((line) => <li key={line}>{line}</li>)}
              </ul>
            </details>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** The decision of a plan comparison in plain words, built only from fields of the result. */
export function PlanVerdict({ result }: { result: PlanResult }) {
  const base = result.no_action_baseline;
  const rec = result.recommendation;
  let lines: ReactNode;
  if (result.decision === "recommend" && rec && rec.first_step) {
    lines = (
      <>
        <strong>Not with {result.current_replicas} replicas</strong>
        {base && base.reasons[0] ? `: ${base.reasons[0].detail}.` : "."} The change that passes every hard gate at the lowest weighted cost is <strong>{rec.target_replicas} replicas</strong> ({rec.why}). Only the first step <strong>{rec.first_step.from}→{rec.first_step.to}</strong> can be proposed{rec.steps_required ? `; ${rec.steps_required} governed steps are needed in total` : ""}.
      </>
    );
  } else if (result.decision === "no-action") {
    lines = (
      <>
        <strong>Yes, with the current {result.current_replicas} replicas</strong>: keeping them passes every hard gate in the simulated scenarios, so no action is recommended.
      </>
    );
  } else if (result.decision === "infeasible") {
    lines = (
      <>
        <strong>Not with {result.current_replicas} replicas, and no candidate passes every hard gate</strong>
        {base && base.reasons[0] ? `: ${base.reasons[0].detail}.` : "."} Nothing can be proposed; see the rejected candidates and the infeasibility report.
      </>
    );
  } else {
    lines = <>The comparison ended with decision “{result.decision}”.</>;
  }
  return (
    <p className={`verdict verdict-${result.decision}`} data-testid="verdict">
      {lines} <Synthetic label={result.data_label} />
    </p>
  );
}

function metric(c: { metrics?: Candidate["metrics"] }, pick: (m: NonNullable<Candidate["metrics"]>) => string): string {
  return c.metrics ? pick(c.metrics) : "not simulated";
}

export function PlanTable({ result, currency }: { result: PlanResult; currency: string }) {
  return (
    <DataTable<Candidate> caption="Plan candidates" hideCaption rows={result.candidates} rowKey={(c) => c.candidate} empty="No candidate was evaluated."
      columns={[
        { header: "Candidate", primary: true, cell: (c) => <>{c.candidate}{c.rank ? ` (rank ${c.rank})` : ""}{c.note ? <div className="muted">{c.note}</div> : null}</> },
        { header: "Result", cell: (c) => <strong>{c.status === "feasible" ? "feasible" : c.status === "rejected" ? "rejected" : c.status}</strong> },
        { header: "Reasons", cell: (c) => <Reasons reasons={c.reasons} /> },
        { header: "Worst P95", cell: (c) => metric(c, (m) => ms(m.worst_p95_ms)) },
        { header: "Worst failed requests", cell: (c) => metric(c, (m) => pct(m.worst_failed_request_fraction)) },
        { header: "Worst confirmation queue age", cell: (c) => metric(c, (m) => secs(m.worst_confirmation_queue_age_s)) },
        { header: "Capacity", cell: (c) => metric(c, (m) => podSeconds(m.capacity_seconds)) },
        { header: "Modelled cost", cell: (c) => metric(c, (m) => `${num(m.modeled_cost, 3)} ${currency} (not billed)`) },
        { header: "Weighted cost", cell: (c) => (c.cost !== undefined ? num(c.cost, 3) : "—") },
        { header: "Pareto", cell: (c) => (c.pareto_efficient === undefined ? "not evaluated" : c.pareto_efficient ? "Pareto-efficient" : "dominated") },
        { header: "Can be proposed", cell: (c) => (c.is_no_op ? "no (no change)" : !c.executable_as_proposal ? "no (simulation only)" : c.status !== "feasible" ? "no (rejected by a hard gate)" : "yes (first bounded step only)" ) },
      ]} />
  );
}
