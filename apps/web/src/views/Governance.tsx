import { useEffect, useState } from "react";
import type { ProblemBody } from "../api/client";
import {
  getAuditIntegrity, getAuditTrail,
  cancelProposal, createProposal, executeProposal, getDecision, getGovernance, getProposal, injectSimulated, listExperiments, listProposals,
  putGovernance, resumeProposal, reviewProposal,
} from "../api/endpoints";
import type { Decision, Governance, Proposal, SimTarget } from "../api/opsTypes";
import { Async, Empty, Note } from "../components/Async";
import { StatusBadge } from "../components/Badges";
import { DataTable, KeyValues } from "../components/DataTable";
import { EvidenceList, Synthetic } from "../components/Ops";
import { ProblemBanner } from "../components/ProblemBanner";
import { text } from "../lib/download";
import { ms, newIdempotencyKey, pct, secs } from "../lib/format";
import { Link, navigate } from "../lib/router";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

/** Runs one governed action, shows the server's refusal (403/409/422 detail) if any, then refreshes. */
function useAction(onDone: () => void): { busy: boolean; problem: ProblemBody | undefined; message: string; act: (label: string, fn: () => Promise<unknown>) => void } {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody>();
  const [message, setMessage] = useState("");
  const act = (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setProblem(undefined);
    setMessage("");
    // a function may return its own outcome sentence (e.g. an execution the policy denied still answers 200)
    fn().then((out) => setMessage(typeof out === "string" ? out : `${label}: accepted by the server.`), (e) => setProblem(toProblem(e))).finally(() => {
      setBusy(false);
      onDone();
    });
  };
  return { busy, problem, message, act };
}

function ActionResult({ a, context }: { a: ReturnType<typeof useAction>; context: string }) {
  return (
    <>
      <p className="status" role="status" aria-live="polite">{a.busy ? "Sending…" : a.message}</p>
      {a.problem ? <ProblemBanner problem={a.problem} context={context} /> : null}
    </>
  );
}

function describeTarget(t: SimTarget | null): string {
  if (!t) return "—";
  return `${t.replicas} replicas, resource version ${t.resource_version}, fault ${t.fault ? text(t.fault) : "none"}`;
}

function ModePanel({ g, roles, kind, refresh }: { g: Governance; roles: string[]; kind: string; refresh: () => void }) {
  const [mode, setMode] = useState(g.settings.mode);
  useEffect(() => setMode(g.settings.mode), [g.settings.mode]);
  const a = useAction(refresh);
  const canOperate = roles.includes("operator") && kind === "human";
  return (
    <div className="panel">
      <h2>Mode</h2>
      <p>
        Current mode: <strong data-testid="mode">{g.settings.mode}</strong> — permits {g.settings.permits}. Kill switch: <strong data-testid="kill-switch">{g.settings.kill_switch ? "ON (all execution refused)" : "off"}</strong>.
        {g.settings.is_default ? " This is the default; nobody has changed it." : ` Last changed by ${g.settings.updated_by} at ${fmtTime(g.settings.updated_at)}.`}
      </p>
      <DataTable caption="Modes" hideCaption rows={g.modes} rowKey={(m) => m.mode} empty="No modes."
        columns={[
          { header: "Mode", primary: true, cell: (m) => (m.mode === g.settings.mode ? `${m.mode} (current)` : m.mode) },
          { header: "Permits", cell: (m) => m.permits },
        ]} />
      <div className="inline-form">
        <div>
          <label htmlFor="gov-mode">Change mode to</label>
          <select id="gov-mode" value={mode} onChange={(e) => setMode(e.target.value)}>
            {g.modes.map((m) => <option key={m.mode} value={m.mode}>{m.mode}</option>)}
          </select>
        </div>
        <button type="button" className="btn primary" disabled={a.busy || mode === g.settings.mode} onClick={() => a.act("Mode change", () => putGovernance({ mode }))}>Set mode</button>
        <button type="button" className="btn" disabled={a.busy} onClick={() => a.act("Kill switch change", () => putGovernance({ kill_switch: !g.settings.kill_switch }))}>
          {g.settings.kill_switch ? "Turn kill switch off" : "Turn kill switch on"}
        </button>
      </div>
      {!canOperate ? <p className="muted">Your demo identity is not a human operator. You can still try these controls; the server decides and its refusal is shown here.</p> : null}
      <ActionResult a={a} context="The server refused the change" />
    </div>
  );
}

function PolicyPanel({ g }: { g: Governance }) {
  const p = g.policy;
  return (
    <div className="panel">
      <h2>Policy and executor</h2>
      {p ? (
        <KeyValues rows={[
          ["Policy version", p.policy_version], ["Allowed operations", p.allowed_operations.join(", ")], ["Required approvals", String(p.required_approvals)],
          ["Proposal lifetime", `${p.proposal_ttl_seconds} s`], ["Cooldown between actions", `${p.cooldown_seconds} s`], ["Actions per hour", `at most ${p.max_actions_per_hour}`],
          ["Snapshot may be at most", `${p.max_snapshot_age_seconds} s old`], ["Metrics may be at most", `${p.max_metric_age_seconds} s old`],
          ["Lab profile enabled", p.lab_profile_enabled ? "yes" : "no"],
        ]} />
      ) : <Note kind="warn">No policy is configured for this tenant. Policy failures fail closed: nothing can be authorized.</Note>}
      <KeyValues rows={[
        ["Policy engine", g.policy_engine], ["Executor", `${g.executor} (isolated synthetic state only)`], ["Executor calls so far", String(g.executor_calls)],
        ["Production execution", g.production_execution],
      ]} />
    </div>
  );
}

function TargetsPanel({ g, refresh }: { g: Governance; refresh: () => void }) {
  const a = useAction(refresh);
  const [factor, setFactor] = useState("4");
  const f = Number(factor);
  const okFactor = factor.trim() !== "" && !Number.isNaN(f) && f > 0;
  return (
    <div className="env-synthetic">
      <h2>Synthetic environment <Synthetic label="isolated synthetic state — no cluster is contacted" /></h2>
      <p>These targets are synthetic copies that the simulated executor changes. They are not the observed Deployments, and fault injection here only alters this copy. Injection needs a human operator and the “simulated” mode.</p>
      {g.simulated_targets.length === 0 ? <Empty>No synthetic target exists yet. One is seeded from the proposal's snapshot the first time a proposal is executed in simulated mode.</Empty> : null}
      {g.simulated_targets.map((t) => (
        <div key={t.target_uid} className="panel" data-testid="sim-target">
          <h3>Target <code>{t.target_uid}</code></h3>
          <KeyValues rows={[
            ["Kind", t.kind], ["Replicas", String(t.replicas)], ["Resource version", String(t.resource_version)], ["Generation", String(t.generation)],
            ["Competing controllers", t.controllers.length ? t.controllers.join(", ") : "none"],
            ["Injected fault", <strong key="f" data-testid="target-fault">{t.fault ? Object.entries(t.fault).map(([k, v]) => `${k}: ${text(v)}`).join(", ") : "none"}</strong>],
            ["Last action", t.last_action_at ? `${fmtTime(t.last_action_at)} (${t.last_change_id ?? "—"})` : "none"],
            ["Seeded from snapshot", t.seeded_from],
          ]} />
          <div className="inline-form">
            <div>
              <label htmlFor={`factor-${t.target_uid}`}>Database slowdown factor</label>
              <input id={`factor-${t.target_uid}`} inputMode="decimal" value={factor} onChange={(e) => setFactor(e.target.value)} />
            </div>
            <button type="button" className="btn" disabled={a.busy || !okFactor} onClick={() => a.act("Fault injection", () => injectSimulated(t.target_uid, { fault: { kind: "database_slowdown", factor: f } }))}>Inject database slowdown (synthetic)</button>
            <button type="button" className="btn" disabled={a.busy} onClick={() => a.act("Fault removal", () => injectSimulated(t.target_uid, { fault: { kind: "none" } }))}>Clear fault (synthetic)</button>
            <button type="button" className="btn" disabled={a.busy} onClick={() => a.act("Synthetic redeploy", () => injectSimulated(t.target_uid, { redeploy: true }))}>Simulate a redeploy (synthetic)</button>
          </div>
        </div>
      ))}
      <ActionResult a={a} context="The server refused the injection" />
    </div>
  );
}

function CreateProposal({ onCreated, tick }: { onCreated: (id: string) => void; tick: number }) {
  const { token } = useSession();
  const runs = useAsync(async () => (await listExperiments()).items.filter((j) => j.kind === "run" && j.status === "succeeded"), [token, tick]);
  const initial = new URLSearchParams(window.location.search).get("experiment") ?? "";
  const [experiment, setExperiment] = useState(initial);
  const [to, setTo] = useState("");
  const [key, setKey] = useState(newIdempotencyKey);
  const a = useAction(() => undefined);
  const toN = Number(to);
  const chosen = runs.data?.find((j) => j.experiment_id === experiment);
  const valid = chosen !== undefined && to.trim() !== "" && Number.isInteger(toN) && toN >= 0;
  return (
    <div className="panel">
      <h2>New proposal</h2>
      <p className="muted">A proposal is a typed recommendation to set the replica count, backed by a succeeded simulation run. It is never dispatched automatically. In advise mode it is recorded and stops at “evaluated”.</p>
      <div className="inline-form">
        <div>
          <label htmlFor="prop-exp">Backing simulation run</label>
          <select id="prop-exp" value={experiment} onChange={(e) => setExperiment(e.target.value)} disabled={!runs.data || runs.data.length === 0}>
            <option value="">{runs.data ? (runs.data.length ? "Choose a succeeded run…" : "No succeeded run exists") : "Loading runs…"}</option>
            {(runs.data ?? []).map((j) => <option key={j.experiment_id} value={j.experiment_id}>{j.experiment_id} · scenario {j.scenario_id.slice(0, 11)}…</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="prop-to">Set replicas to</label>
          <input id="prop-to" inputMode="numeric" value={to} onChange={(e) => setTo(e.target.value)} />
        </div>
        <button type="button" className="btn primary" disabled={!valid || a.busy} onClick={() => a.act("Proposal", async () => {
          const p = await createProposal({ scenario_id: chosen!.scenario_id, experiment_id: chosen!.experiment_id, to: toN }, key);
          setKey(newIdempotencyKey());
          onCreated(p.proposal_id);
        })}>Create proposal</button>
      </div>
      {runs.data && runs.data.length === 0 ? <p className="muted">Start a single run in the <Link to="/simulation">simulation lab</Link> first.</p> : null}
      {runs.error ? <ProblemBanner problem={runs.error} context="Could not list runs" /> : null}
      <ActionResult a={a} context="The server refused the proposal" />
    </div>
  );
}

function DecisionView({ d }: { d: Decision }) {
  return (
    <div data-testid="decision">
      <h3>Decision timeline</h3>
      <DataTable caption="State transitions" hideCaption rows={d.timeline} rowKey={(t) => String(t.seq)} empty="No transition recorded."
        columns={[
          { header: "Transition", primary: true, cell: (t) => `${t.from_state ?? "(new)"} → ${t.to_state}` },
          { header: "Actor", cell: (t) => t.actor },
          { header: "At", cell: (t) => fmtTime(t.at) },
          { header: "Detail", cell: (t) => {
            const { graph_evidence, before, after, verification, reasons, ...rest } = t.detail as Record<string, unknown>;
            return (
              <>
                {Object.entries(rest).map(([k, v]) => <div key={k}>{k.replace(/_/g, " ")}: {text(v)}</div>)}
                {Array.isArray(reasons) ? reasons.map((r, i) => <div key={i}>{text((r as { detail?: unknown }).detail ?? r)}</div>) : null}
                {before ? <div>before: {describeTarget(before as SimTarget)}</div> : null}
                {after ? <div>after: {describeTarget(after as SimTarget)}</div> : null}
                {verification ? <div>verification: {text((verification as { status?: unknown }).status)}</div> : null}
                {Array.isArray(graph_evidence) ? <EvidenceList ids={graph_evidence as string[]} /> : null}
              </>
            );
          } },
        ]} />
      <h3>Policy decisions</h3>
      <DataTable caption="Policy decisions" hideCaption rows={d.policy_decisions} rowKey={(p) => String(p.seq)} empty="No policy evaluation recorded."
        columns={[
          { header: "Step", primary: true, cell: (p) => p.step },
          { header: "Decision", cell: (p) => <strong>{p.decision}</strong> },
          { header: "Reasons", cell: (p) => (p.reasons.length ? p.reasons.map((r) => `${r.code}: ${r.detail}`).join("; ") : "none") },
          { header: "Engine / policy", cell: (p) => `${p.engine} / ${p.policy_version}` },
          { header: "At", cell: (p) => fmtTime(p.at) },
        ]} />
      <h3>Approvals</h3>
      <DataTable caption="Approvals" hideCaption rows={d.approvals} rowKey={(x, i) => x.approver + i} empty="No review has been recorded."
        columns={[
          { header: "Reviewer", primary: true, cell: (x) => x.approver },
          { header: "Decision", cell: (x) => x.decision },
          { header: "Bound to digest", cell: (x) => <code>{x.digest}</code> },
          { header: "At", cell: (x) => fmtTime(x.at) },
        ]} />
      <h3>Executions <Synthetic label="simulated executor" /></h3>
      <DataTable caption="Executions" hideCaption rows={d.executions} rowKey={(x, i) => x.step + i} empty="Nothing has been executed."
        columns={[
          { header: "Step", primary: true, cell: (x) => x.step },
          { header: "Status", cell: (x) => x.status },
          { header: "Before", cell: (x) => describeTarget(x.before_state) },
          { header: "After", cell: (x) => describeTarget(x.after_state) },
          { header: "At", cell: (x) => fmtTime(x.at) },
        ]} />
      <h3>Verification</h3>
      {d.verification ? <Verification v={d.verification} /> : <Empty>No verification has run.</Empty>}
      <h3>Why denied</h3>
      {d.why_denied.length ? <ul className="plain">{d.why_denied.map((w, i) => <li key={i}>{typeof w === "object" && w !== null && "detail" in w ? text((w as { detail: unknown }).detail) : text(w)}</li>)}</ul> : <Empty>Nothing was denied.</Empty>}
      <h3>A fresh approval is required if</h3>
      <ul>{d.fresh_approval_required_if.map((x) => <li key={x}>{x}</li>)}</ul>
      <h3>How to reproduce</h3>
      <KeyValues rows={Object.entries(d.reproduce).map(([k, v]) => [k, <code key={k}>{v}</code>])} />
      <p className="muted">Stored digest valid: {d.digest_valid ? "yes" : "NO — the stored plan no longer matches its digest"}.</p>
    </div>
  );
}

function Verification({ v }: { v: Record<string, unknown> }) {
  const n = (k: string) => (typeof v[k] === "number" ? (v[k] as number) : null);
  return (
    <KeyValues rows={[
      ["Status", <strong key="s">{text(v.status)}</strong>],
      ["P95 after the change", `${ms(n("p95_ms"))} (limit ${ms(n("p95_limit_ms"))})`],
      ["P95 before the change", ms(n("baseline_p95_ms_before_change"))],
      ["Failed requests", pct(n("failed_request_fraction"))],
      ["Max confirmation queue age", secs(n("max_confirmation_queue_age_s"), 2)],
      ["Demand used", `${text(v.demand_rps)} requests/s (point at ${fmtTime(typeof v.demand_point_at === "string" ? v.demand_point_at : null)})`],
      ["Window", secs(n("window_seconds"), 0)], ["Replicas", text(v.replicas)], ["Injected fault", v.injected_fault ? text(v.injected_fault) : "none"],
      ["Data", text(v.data_label)],
    ]} />
  );
}

function ProposalDetail({ id, tick, refresh }: { id: string; tick: number; refresh: () => void }) {
  const { token } = useSession();
  const proposal = useAsync(() => getProposal(id), [token, id, tick]);
  const decision = useAsync(() => getDecision(id), [token, id, tick]);
  const a = useAction(refresh);
  const [execKey, setExecKey] = useState(newIdempotencyKey);
  useEffect(() => setExecKey(newIdempotencyKey()), [id]);
  return (
    <div className="panel" data-testid="proposal-detail">
      <h2>Proposal <code>{id}</code></h2>
      <Async state={proposal} label="proposal">
        {(p: Proposal) => (
          <>
            <p>
              State: <strong data-testid="proposal-state">{p.state}</strong>{p.terminal ? " (final)" : ""}. Created by {p.created_by} ({p.actor_kind}) at {fmtTime(p.created_at)}. Automatic dispatch: {p.automatic_dispatch ? "yes" : "never"}. Executor: {p.executor}.
            </p>
            {p.model_basis ? (
              <div data-testid="proposal-model-basis">
                <Note kind={p.model_basis.supports_change_outside_simulation ? "info" : "warn"}>
                  Prediction behind this proposal: twin model {p.model_basis.model_id ?? "none recorded"} ({p.model_basis.model_state}).{" "}
                  {p.model_basis.supports_change_outside_simulation
                    ? "The calibration gate allowed it at this load."
                    : `It is a simulation result and not evidence about a real system: ${p.model_basis.reasons.join("; ")}.`}
                </Note>
              </div>
            ) : null}
            {p.reasons.length ? (
              <ul className="plain" data-testid="proposal-reasons">
                {p.reasons.map((r) => <li key={r.code}><StatusBadge value={r.code} /> {r.detail}</li>)}
              </ul>
            ) : null}
            <h3>Plan</h3>
            <KeyValues rows={[
              ["Operation", `${p.plan.operation}: ${p.plan.from} → ${p.plan.to} replicas`],
              ["Bounds", `${p.plan.bounds.minimum}–${p.plan.bounds.maximum} replicas, at most ${p.plan.bounds.maximum_step} per step`],
              ["Target", <code key="t">{p.plan.target_uid}</code>], ["Expected resource version", p.plan.expected_version],
              ["Mode of the plan", p.plan.mode], ["Policy version", p.plan.policy_version],
              ["Issued / expires", `${fmtTime(p.plan.issued_at)} / ${fmtTime(p.plan.expires_at)}`],
              ["Verification", `P95 ≤ ${p.plan.verification.p95_limit_ms} ms over ${p.plan.verification.window_seconds} s`],
              ["Compensation if verification fails", `${p.plan.compensation.operation} back to ${p.plan.compensation.to} replicas`],
              ["Backing run", <Link key="x" to={`/simulation/${p.plan.scenario_id}`}>{p.plan.experiment_id}</Link>],
              ["Plan digest", <code key="d" data-testid="proposal-digest">{p.digest}</code>],
            ]} />

            <h3>Review</h3>
            <p className="muted">A review is bound to the digest above. Only a human with the approver role who did not author the proposal may review; other identities are refused by the server.</p>
            <div className="inline-form">
              <div>
                <label htmlFor="review-digest">Digest sent with the review</label>
                <input id="review-digest" readOnly value={p.digest} size={30} />
              </div>
              <button type="button" className="btn primary" disabled={a.busy || p.terminal} onClick={() => a.act("Approval", () => reviewProposal(id, "approve", p.digest))}>Approve</button>
              <button type="button" className="btn" disabled={a.busy || p.terminal} onClick={() => a.act("Rejection", () => reviewProposal(id, "reject", p.digest))}>Reject</button>
            </div>

            <h3>Execute <Synthetic label="simulated executor — synthetic state only" /></h3>
            <p className="muted">Only a human operator may execute, only an authorized proposal, and only in simulated mode. The idempotency key below is sent once; repeating it never dispatches again.</p>
            <div className="inline-form">
              <div>
                <label htmlFor="exec-key">Idempotency key</label>
                <input id="exec-key" readOnly value={execKey} size={30} />
              </div>
              <button type="button" className="btn primary" disabled={a.busy || p.terminal} onClick={() => a.act("Execution", async () => {
                const after = await executeProposal(id, execKey);
                setExecKey(newIdempotencyKey());
                return after.state === "succeeded" ? "Execution: carried out on the synthetic state and verified." : `Execution request answered; the proposal is now "${after.state}"${after.reasons.length ? `: ${after.reasons.map((r) => r.detail).join("; ")}` : ""}.`;
              })}>Execute (simulated)</button>
              <button type="button" className="btn" disabled={a.busy || p.terminal} onClick={() => a.act("Resume", () => resumeProposal(id))}>Resume</button>
              <button type="button" className="btn" disabled={a.busy || p.terminal} onClick={() => a.act("Cancel", () => cancelProposal(id))}>Cancel proposal</button>
            </div>
            {p.terminal ? <p className="muted">This proposal is final ({p.state}); review, execute, resume and cancel no longer apply.</p> : null}
            <ActionResult a={a} context="The server refused" />
          </>
        )}
      </Async>
      <Async state={decision} label="decision record">
        {(d) => <DecisionView d={d} />}
      </Async>
    </div>
  );
}

export function GovernanceView({ id }: { id?: string }) {
  const { token, me } = useSession();
  const [tick, setTick] = useState(0);
  const refresh = () => setTick((n) => n + 1);
  const gov = useAsync(() => getGovernance(), [token, tick]);
  const proposals = useAsync(() => listProposals(), [token, tick]);
  return (
    <section>
      <h1>Governance &amp; audit</h1>
      <p className="lede">What may be done, who decided, and what happened. Execution exists only against an isolated synthetic state; production execution is not available in this release.</p>
      <Async state={gov} label="governance settings">
        {(g) => (
          <>
            <div className="grid-2">
              <ModePanel g={g} roles={me.data?.roles ?? []} kind={me.data?.kind ?? ""} refresh={refresh} />
              <PolicyPanel g={g} />
            </div>
            <TargetsPanel g={g} refresh={refresh} />
          </>
        )}
      </Async>
      <CreateProposal tick={tick} onCreated={(pid) => { refresh(); navigate(`/governance/${pid}`); }} />
      <div className="panel">
        <h2>Proposals</h2>
        <Async state={proposals} label="proposals">
          {(l) => (
            <DataTable caption="Proposals" hideCaption rows={l.items} rowKey={(p) => p.proposal_id} empty="No proposal has been made for this tenant."
              columns={[
                { header: "Proposal", primary: true, cell: (p) => <Link to={`/governance/${p.proposal_id}`} aria-current={p.proposal_id === id ? "true" : undefined}>{p.proposal_id}</Link> },
                { header: "Change", cell: (p) => `${p.from} → ${p.to} replicas` },
                { header: "State", cell: (p) => <strong>{p.state}</strong> },
                { header: "Mode", cell: (p) => p.mode },
                { header: "Created", cell: (p) => `${fmtTime(p.created_at)} by ${p.created_by}` },
              ]} />
          )}
        </Async>
      </div>
      {id ? <ProposalDetail key={id} id={id} tick={tick} refresh={refresh} /> : <div className="panel"><Empty>Select a proposal to see its plan, digest, review form and decision timeline.</Empty></div>}
      <AuditPanel tick={tick} />
    </section>
  );
}

function AuditPanel({ tick }: { tick: number }) {
  const { token } = useSession();
  const trail = useAsync(() => getAuditTrail(), [token, tick]);
  const integrity = useAsync(() => getAuditIntegrity(), [token, tick]);
  return (
    <div className="panel" data-testid="audit-trail">
      <h2>Audit trail</h2>
      <Async state={integrity} label="audit integrity">
        {(c) => (
          <>
            <p>
              {c.rows === 0 ? "No governance request has been recorded for this tenant yet."
                : c.intact ? <><strong>Chain intact.</strong> {c.chained_rows} rows each carry the hash of the row before; recomputing them found no change, removal or insertion.</>
                  : <><strong>Chain broken</strong> at row {String(c.first_break?.row ?? "?")}: {String(c.first_break?.problem ?? "")}.</>}
              {c.rows_without_a_hash > 0 ? ` ${c.rows_without_a_hash} rows have no hash and are not covered.` : ""}
            </p>
            <p className="muted">{c.limits[1]}</p>
            {c.head ? <CheckpointCheck head={c.head as { row: number; hash: string }} /> : null}
          </>
        )}
      </Async>
      <Async state={trail} label="audit trail">
        {(t) => (
          <DataTable<(typeof t.items)[number]> caption="Latest governance requests: refusals and changes of mode or kill switch" rows={t.items} rowKey={(r) => String(r.id)} empty="Nothing recorded."
            columns={[
              { header: "When", primary: true, cell: (r) => fmtTime(r.at) },
              { header: "Who", cell: (r) => `${r.actor} (${r.actor_kind})` },
              { header: "Request", cell: (r) => r.action },
              { header: "Outcome", cell: (r) => (r.outcome === "refused" ? <strong>refused{r.code ? `: ${r.code}` : ""}</strong> : r.outcome) },
            ]} />
        )}
      </Async>
    </div>
  );
}

/** The newest row's hash, to be noted outside this service, and a check of a hash noted earlier. */
function CheckpointCheck({ head }: { head: { row: number; hash: string } }) {
  const [row, setRow] = useState("");
  const [hash, setHash] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const usable = /^[1-9][0-9]*$/.test(row.trim()) && /^[0-9a-fA-F]{64}$/.test(hash.trim());
  async function check() {
    setProblem(null);
    setAnswer(null);
    try {
      const out = await getAuditIntegrity({ row: Number(row.trim()), hash: hash.trim() });
      const c = out.checkpoint as { matches: boolean; problem: string | null } | null;
      setAnswer(c?.matches ? `Row ${row.trim()} still has that hash: the trail up to it is the one that was noted.` : `Not the same: ${c?.problem ?? "no answer"}.`);
    } catch (e) {
      setProblem(toProblem(e));
    }
  }
  return (
    <div data-testid="audit-checkpoint">
      <p>Newest row: <strong>{head.row}</strong>, hash <code>{head.hash}</code></p>
      <p className="muted">Note this pair somewhere this service cannot write. A rewrite of the whole trail keeps the chain consistent, and only a pair noted earlier shows it.</p>
      <label>Row noted earlier <input value={row} onChange={(e) => setRow(e.target.value)} inputMode="numeric" size={8} /></label>{" "}
      <label>Its hash <input value={hash} onChange={(e) => setHash(e.target.value)} size={40} spellCheck={false} /></label>{" "}
      <button type="button" className="btn" onClick={check} disabled={!usable}>Check against the trail</button>
      <p className="status" role="status" aria-live="polite">{answer ?? ""}</p>
      {problem ? <ProblemBanner problem={problem} context="The check was refused" /> : null}
    </div>
  );
}
