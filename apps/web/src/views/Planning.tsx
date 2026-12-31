import { useState } from "react";
import { keepResourcePlan, listKeptResourcePlans, listResources, planResources } from "../api/endpoints";
import type { ProblemBody } from "../api/client";
import type { KeptResourcePlan, ResourcePlan } from "../api/generated";
import { Async, Empty, Note } from "../components/Async";
import { DataTable, KeyValues } from "../components/DataTable";
import { ProblemBanner } from "../components/ProblemBanner";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { usePermission, useSession } from "../session";

// An illustration of the problem format. Every figure in it is made up; none comes from this tenant's records.
const EXAMPLE = {
  schema: "plan-problem/1", currency: "USD",
  variables: [
    { id: "api.replicas", type: "replicas", current: 6, min: 2, max: 14, step: 1, unit_cost: 0.1, max_step: 4 },
    { id: "db.tier", type: "db_capacity", current: "m", requires_approval: true,
      options: { m: { cost: 0.5, capacity: 300, connections: 200 }, l: { cost: 1.2, capacity: 600, connections: 500 } } },
  ],
  stages: [
    { id: "api", capacity: [{ variable: "api.replicas", coef: 50 }], service_time_s: 0.02, max_utilization: 0.8, unit: "api.replicas", survive_one_loss: true },
    { id: "db", capacity: [{ variable: "db.tier", attribute: "capacity" }], demand_share: 0.5, service_time_s: 0.01, max_utilization: 0.8 },
  ],
  demand: { rate: 300, scenarios: [{ name: "nominal", factor: 1.0 }, { name: "+20%", factor: 1.2 }] },
  constraints: [{ id: "db-connections", class: "coupling", op: "<=", bound: 0, reason: "each replica holds 40 connections",
    terms: [{ variable: "api.replicas", coef: 40 }, { variable: "db.tier", attribute: "connections", coef: -1 }] }],
};

interface Objectives { cost_per_hour: number; max_utilization: number; one_loss_utilization: number | null; churn: number }
interface Step { step: number; variable: string; from: string | number; to: string | number; requires_approval: boolean; still_broken_after: string[] }
interface Candidate { assignment: Record<string, string | number>; objectives: Objectives; steps?: Step[] }
const show = (v: string | number) => (typeof v === "number" ? String(Number(v.toFixed(3))) : v);
const assignment = (c: Candidate) => Object.entries(c.assignment).map(([k, v]) => `${k} = ${show(v)}`).join(", ");

export function PlanningView() {
  const { scopeKey, times } = useSession();
  const may = usePermission("scenarios.run");
  const mayReadFindings = usePermission("findings.read");
  const resources = useAsync(mayReadFindings ? () => listResources({}, times, 200, 0) : null, [scopeKey, mayReadFindings]);
  const [concern, setConcern] = useState("");
  const [text, setText] = useState(JSON.stringify(EXAMPLE, null, 1));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [out, setOut] = useState<{ scope: string; plan: ResourcePlan } | null>(null);
  const shown = out && out.scope === scopeKey ? out.plan : null;

  const [keptNote, setKeptNote] = useState<string | null>(null);
  const kept = useAsync(may ? () => listKeptResourcePlans() : null, [scopeKey, may]);

  async function run(keep = false) {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(text) as Record<string, unknown>;
      setParseError(null);
    } catch {
      setParseError("The problem is not valid JSON. Nothing was sent.");
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      setKeptNote(null);
      if (keep) {
        const record = await keepResourcePlan(parsed);
        setOut({ scope: scopeKey, plan: record.result as ResourcePlan });
        setKeptNote(record.repeated ? `This problem was already kept on ${fmtTime(record.recorded_at)}; that first answer is shown and nothing new was stored.`
          : "Kept with its problem. A kept plan is advice that was given, not a proposal.");
        kept.reload();
      } else {
        setOut({ scope: scopeKey, plan: await planResources(parsed, concern ? [concern] : undefined) });
      }
    } catch (e) {
      setOut(null);
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  if (may === false) {
    return (
      <section>
        <h1>Planning studio</h1>
        <Note kind="warn">This identity may not run plans (permission scenarios.run). Nothing was requested.</Note>
      </section>
    );
  }
  return (
    <section>
      <h1>Planning studio</h1>
      <p className="lede">Plan over several resources at once from a stated problem: variables, capacity stages, demand scenarios and hard constraints. The answer is advice. It creates no proposal, and a hard constraint is never relaxed to obtain one.</p>
      <div className="panel">
        <label htmlFor="plan-problem"><strong>Problem</strong> (plan-problem/1, JSON)</label>
        <Note kind="warn">The problem shown at first is an example of the format. Its figures are made up and are not this tenant's capacities, costs or demand; replace them with your own.</Note>
        <textarea id="plan-problem" value={text} onChange={(e) => setText(e.target.value)} rows={14} spellCheck={false} style={{ width: "100%", fontFamily: "monospace", fontSize: "0.85rem" }} />
        {mayReadFindings ? (
          <p>
            <label htmlFor="plan-concern">Resource this plan concerns (optional)</label>{" "}
            <select id="plan-concern" value={concern} onChange={(e) => setConcern(e.target.value)}>
              <option value="">none</option>
              {(resources.data?.items ?? []).map((r) => <option key={r.id} value={r.id}>{r.class}: {r.label}</option>)}
            </select>
            <span className="muted"> With a resource chosen, the answer also lists open findings and standing posture failures recorded about it. They do not change the plan, and they are not kept with it.</span>
          </p>
        ) : null}
        <button type="button" className="btn primary" disabled={busy || !text.trim()} onClick={() => run()}>{busy ? "Planning…" : "Plan"}</button>{" "}
        <button type="button" className="btn" disabled={busy || !text.trim()} onClick={() => run(true)}>Plan and keep the answer</button>{" "}
        <button type="button" className="btn" disabled={busy} onClick={() => setText(JSON.stringify(EXAMPLE, null, 1))}>Reset to the example</button>
        {parseError ? <Note kind="warn">{parseError}</Note> : null}
      </div>
      <p className="status" role="status" aria-live="polite">{shown ? (shown.status === "plan" ? "A plan was found." : "No plan: the planner abstained.") : ""}</p>
      {problem ? <ProblemBanner problem={problem} context="The problem was refused" /> : null}
      {keptNote ? <Note>{keptNote}</Note> : null}
      {shown ? <Result plan={shown} /> : (!problem ? <Empty>No plan has been computed yet.</Empty> : null)}
      <div className="panel" data-testid="kept-plans">
        <h2>Kept plans</h2>
        <Async state={kept} label="kept plans">
          {(d) => (
            <DataTable<KeptResourcePlan> caption="Plans and abstentions kept for this tenant, newest first" rows={d.items} rowKey={(r) => r.plan_id}
              empty="No plan has been kept for this tenant."
              columns={[
                { header: "Kept", primary: true, cell: (r) => fmtTime(r.recorded_at) },
                { header: "By", cell: (r) => r.recorded_by },
                { header: "Answer", cell: (r) => (r.status === "plan" ? "plan" : `no plan: ${(r.abstention_reason ?? "abstained").replace(/_/g, " ")}`) },
                { header: "Cost per hour", cell: (r) => (r.cost_per_hour == null ? "—" : r.cost_per_hour.toFixed(2)) },
                { header: "Variables", cell: (r) => r.variables },
              ]} />
          )}
        </Async>
        <p className="muted">A kept plan answers the problem as it was stated then. Its figures are the problem's, not measurements, and it is not a proposal.</p>
      </div>
    </section>
  );
}

function Result({ plan }: { plan: ResourcePlan }) {
  const solver = (plan.solver ?? {}) as { method?: string; exact?: boolean; candidates_evaluated?: number; space?: number };
  const rejected = Object.entries((plan.rejected_by_constraint ?? {}) as Record<string, number>);
  if (plan.status !== "plan" || !plan.recommended) {
    const why = (plan.abstention ?? {}) as { reason?: string; detail?: string; escalate?: string };
    return (
      <div className="panel" data-testid="plan-abstention">
        <h2>No plan: {String(why.reason ?? "abstained").replace(/_/g, " ")}</h2>
        <p>{why.detail}</p>
        <p><strong>What happens next:</strong> {why.escalate}</p>
        {rejected.length > 0 ? <p>Candidates ruled out, by constraint: {rejected.map(([k, n]) => `${k} (${n})`).join(", ")}.</p> : null}
        <Note>Abstaining is the answer when no assignment satisfies every hard constraint or the evidence does not support one. No constraint was relaxed.</Note>
      </div>
    );
  }
  const best = plan.recommended as unknown as Candidate;
  const cheapest = plan.cheapest_feasible as unknown as Candidate | undefined;
  return (
    <>
      {plan.context ? <PlanContext context={plan.context as unknown as Context} /> : null}
      <div className="panel" data-testid="plan-recommended">
        <h2>Recommended allocation</h2>
        <KeyValues rows={[
          ["Allocation", assignment(best)],
          ["Cost", `${best.objectives.cost_per_hour.toFixed(2)} per hour, in the problem's stated currency`],
          ["Highest utilization", `${best.objectives.max_utilization.toFixed(2)} (worst stage and scenario)`],
          ["After losing one unit", best.objectives.one_loss_utilization === null ? "not asked for" : best.objectives.one_loss_utilization.toFixed(2)],
          ["Cheapest allocation that satisfies every constraint", cheapest ? `${assignment(cheapest)} at ${cheapest.objectives.cost_per_hour.toFixed(2)} per hour` : "not reported"],
          ["Search", `${solver.method ?? "not reported"}; ${solver.candidates_evaluated ?? "?"} of ${solver.space ?? "?"} candidates; ${solver.exact ? "exact" : "not exact"}`],
        ]} />
        {rejected.length > 0 ? <p className="muted">Candidates ruled out, by constraint: {rejected.map(([k, n]) => `${k} (${n})`).join(", ")}.</p> : null}
      </div>
      <div className="panel" data-testid="plan-steps">
        <DataTable<Step> caption={`Steps from the current allocation (${(best.steps ?? []).length})`} rows={best.steps ?? []} rowKey={(s) => String(s.step)} empty="No change: the current allocation already satisfies every hard constraint."
          columns={[
            { header: "Step", primary: true, cell: (s) => String(s.step) },
            { header: "Change", cell: (s) => `${s.variable}: ${show(s.from)} → ${show(s.to)}` },
            { header: "Approval", cell: (s) => (s.requires_approval ? <strong>needs approval</strong> : "within bounds") },
            { header: "Still broken after this step", cell: (s) => (s.still_broken_after.length ? s.still_broken_after.join(", ") : "nothing") },
          ]} />
        <Note>These steps are a suggested order, not a schedule. Nothing here is a proposal: a change still goes through Governance, one bounded step at a time.</Note>
        <p className="muted">Latency in the planner is a queueing proxy from the stated service times, not a measurement and not the calibrated twin.</p>
      </div>
    </>
  );
}

interface Context { resources: string[]; review_suggested: boolean; note: string;
  open_structural_findings: { finding_id: string; detector: string; severity: string; what: string | null }[];
  standing_posture_failures: { rule_id: string; resource_id: string; severity: string; accepted_by_exception: boolean }[] }

function PlanContext({ context }: { context: Context }) {
  return (
    <div className="panel" data-testid="plan-context">
      <h2>Recorded about the resource this plan concerns</h2>
      {context.review_suggested ? <Note kind="warn">Something of high severity is recorded here. Look at it before acting on this plan. This is a prompt for a person; the plan was not changed.</Note> : null}
      {context.open_structural_findings.length === 0 ? <p>No open structural finding names it.</p> : (
        <ul>{context.open_structural_findings.map((f) => <li key={f.finding_id}>{f.detector.replace(/_/g, " ")} ({f.severity}){f.what ? `: ${f.what}` : ""}</li>)}</ul>
      )}
      {context.standing_posture_failures.length === 0 ? <p>No standing posture failure is recorded on it.</p> : (
        <ul>{context.standing_posture_failures.map((f) => <li key={f.rule_id + f.resource_id}>{f.rule_id} ({f.severity}){f.accepted_by_exception ? ", accepted by an exception" : ""}</li>)}</ul>
      )}
      <p className="muted">{context.note}</p>
    </div>
  );
}
