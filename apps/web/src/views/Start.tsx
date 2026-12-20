import { comparePlans, createBaselineScenario, getQuality, getQuestion, getScenario, postForecast } from "../api/endpoints";
import type { CandidateMetrics, Forecast, PlanResult, Scenario } from "../api/opsTypes";
import type { ProblemBody } from "../api/client";
import { LineChart } from "../components/Charts";
import { EvidenceList, JobBanner, PlanVerdict, succeeded, Synthetic } from "../components/Ops";
import { ProblemBanner } from "../components/ProblemBanner";
import { ms, pct, secs } from "../lib/format";
import { useJob, useStored } from "../lib/useJob";
import { useState } from "react";
import type { CacheAnswer, FreshnessAnswer, QuestionAnswer } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { StatusBadge } from "../components/Badges";
import { DataTable } from "../components/DataTable";
import { ClaimButton, ResourceButton } from "../components/Inspector";
import { Link } from "../lib/router";
import { fmtAge, fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";
import type { ReactNode } from "react";

function AnswerFrame<A>({ a, children }: { a: QuestionAnswer<A>; children: ReactNode }) {
  return (
    <>
      <p className="question">
        <strong>{a.question_id}</strong> {a.question}
      </p>
      {children}
      <p className="muted">
        Scope: valid {fmtTime(a.time_scope.valid_at)}, known {fmtTime(a.time_scope.known_at)}. Uncertainty: {a.uncertainty}
      </p>
      {a.limitations.length ? (
        <ul className="plain muted">
          {a.limitations.map((l) => (
            <li key={l}>Limitation: {l}</li>
          ))}
        </ul>
      ) : null}
      {a.evidence.length ? (
        <p>
          Evidence:{" "}
          {a.evidence.map((id) => (
            <ClaimButton key={id} id={id} />
          ))}
        </p>
      ) : (
        <p className="muted">No claim ids are attached to this answer.</p>
      )}
    </>
  );
}

function DemandChart({ f }: { f: Forecast }) {
  const obs = f.recent_observations;
  if (f.status !== "ok" || !obs || !f.vintage) return <Note kind="warn">No demand forecast is available: {f.reason ?? "the demand history is unknown"}.</Note>;
  const end = new Date(obs.ends_at).getTime();
  const clock = (x: number) => new Date(end + x * 1000).toISOString().slice(11, 16);
  const n = obs.values.length;
  return (
    <>
      <LineChart title="Booking demand: observed and projected" unit="requests/s" xLabel="time (UTC)" xFormat={clock} height={230}
        vLine={{ x: 0, label: "last observation" }}
        series={[
          { name: "observed", points: obs.values.map((y, i) => ({ x: -(n - 1 - i) * obs.step_s, y })) },
          { name: "projected", dashed: true, colour: 1, points: f.points.map((p) => ({ x: p.offset_s, y: p.point })) },
        ]}
        band={{ name: `${Math.round((f.interval?.nominal ?? 0) * 100)} % forecast interval`, colour: 1, points: f.points.map((p) => ({ x: p.offset_s, low: p.low, high: p.high })) }}
        caption={<>Observed: series origin “{f.vintage.origin}” (recorded fixture, not live). Projected: model {f.model} ({f.model_revision}, {f.label}); interval basis: {f.interval?.basis}. {f.note}</>} />
    </>
  );
}

function ObjectivesTable({ sc, result }: { sc: Scenario; result: PlanResult }) {
  const base = result.no_action_baseline?.metrics;
  const rec = result.recommendation ? result.candidates.find((c) => c.candidate === result.recommendation?.candidate)?.metrics : undefined;
  const rows: { name: string; objective: string; evidence: string[]; pick: (m: CandidateMetrics) => string }[] = [
    { name: "Accept-booking latency P95 (worst simulated scenario)", objective: `≤ ${sc.config.slo.accept_p95_ms} ms`, evidence: sc.graph_inputs["slo.accept_p95_ms"]?.evidence ?? [], pick: (m) => ms(m.worst_p95_ms) },
    { name: "Confirmation queue age (worst simulated scenario)", objective: `≤ ${sc.config.slo.confirmation_queue_age_s} s`, evidence: sc.graph_inputs["slo.confirmation_queue_age_s"]?.evidence ?? [], pick: (m) => secs(m.worst_confirmation_queue_age_s, 2) },
    { name: "Failed requests (worst simulated scenario)", objective: `time outside the objective ≤ ${pct(sc.config.slo.max_time_outside_fraction, 0)} of the run`, evidence: [], pick: (m) => pct(m.worst_failed_request_fraction) },
  ];
  return (
    <DataTable caption="Service objectives and simulated outcomes (synthetic simulation)" rows={rows} rowKey={(r) => r.name} empty=""
      columns={[
        { header: "Measure", primary: true, cell: (r) => r.name },
        { header: "Objective", cell: (r) => <>{r.objective} {r.evidence.length ? <EvidenceList ids={r.evidence} /> : null}</> },
        { header: `Keep ${result.current_replicas} replicas (no action)`, cell: (r) => (base ? r.pick(base) : "not simulated") },
        { header: result.recommendation ? `Recommended: ${result.recommendation.target_replicas} replicas` : "Recommended", cell: (r) => (rec ? r.pick(rec) : "no recommendation") },
      ]} />
  );
}

function Assessment() {
  const s = useSession();
  const tenant = s.me.data?.tenant ?? "pending";
  const [stored, setStored] = useStored<{ scenario_id: string; experiment_id: string } | null>(`ucio.assess.${tenant}`, null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody>();
  const state = useJob<PlanResult>(stored?.experiment_id ?? null, tenant);
  const scenario = useAsync(stored ? () => getScenario(stored.scenario_id) : null, [s.token, stored?.scenario_id]);
  const result = succeeded(state.job);
  const assess = async () => {
    setBusy(true);
    setProblem(undefined);
    try {
      const sc = await createBaselineScenario("surge assessment");
      const job = await comparePlans(sc.scenario_id, [1]);
      setStored({ scenario_id: sc.scenario_id, experiment_id: job.experiment_id });
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  };
  const running = state.job !== undefined && (state.job.status === "queued" || state.job.status === "running");
  return (
    <div className="panel">
      <h2>Answer</h2>
      {!stored ? <p>No assessment has been run in this browser session. Assessing takes a snapshot of what is known now, forks a scenario from it and compares candidate replica counts in the twin (about 10 s). It writes no observed state and proposes nothing.</p> : null}
      <p>
        <button type="button" className="btn primary" disabled={busy || running || s.me.data === undefined} onClick={assess}>{stored ? "Assess the surge again" : "Assess the surge"}</button>
      </p>
      {busy ? <p className="status" role="status">Creating the snapshot and scenario…</p> : null}
      {problem ? <ProblemBanner problem={problem} context="The assessment could not start" /> : null}
      {stored ? <JobBanner state={state} what="Surge assessment" /> : null}
      {result ? (
        <>
          <PlanVerdict result={result} />
          {scenario.data ? <ObjectivesTable sc={scenario.data} result={result} /> : null}
          <p className="muted">
            Scope of this answer: tenant {tenant}, snapshot at valid {fmtTime(scenario.data?.snapshot.as_of)} / known {fmtTime(scenario.data?.snapshot.known_at)}; seed {result.seeds.join(", ")}; uncertainty scenarios: {result.uncertainty_scenarios.join(", ")}. The twin is {scenario.data?.config.calibration.status ?? "uncalibrated"}: read this as a property of the model, not a prediction.
          </p>
          <p className="row-actions">
            <Link className="btn" to={`/simulation/${stored?.scenario_id ?? ""}`}>Open the comparison in the simulation lab</Link>
            <Link className="btn" to={`/twin/${stored?.scenario_id ?? ""}`}>See the inputs in the twin studio</Link>
            <Link className="btn" to="/governance">Go to governance to propose the first step</Link>
          </p>
        </>
      ) : null}
    </div>
  );
}

export function StartView() {
  const s = useSession();
  const quality = useAsync(() => getQuality(), [s.token]);
  const cq5 = useAsync(() => getQuestion<CacheAnswer[]>(5), [s.token]);
  const cq8 = useAsync(() => getQuestion<FreshnessAnswer>(8), [s.token]);
  const forecast = useAsync(() => postForecast(900), [s.token]);

  return (
    <section>
      <h1>Can we absorb the next booking surge?</h1>
      <Assessment />

      <div className="panel">
        <h2>Demand <Synthetic label="synthetic fixture data and forecast" /></h2>
        <Async state={forecast} label="demand forecast">
          {(f) => (
            <>
              <DemandChart f={f} />
              {f.vintage ? <p className="muted" data-testid="forecast-vintage">Data freshness: last demand observation at {fmtTime(f.vintage.last_observation_at)}; forecast made at {fmtTime(f.vintage.created_at)} on the fixed demo clock.</p> : null}
            </>
          )}
        </Async>
      </div>

      <div className="grid-2">
        <div className="panel">
          <h2>Scope</h2>
          <Async state={s.me} label="identity">
            {(me) => (
              <p>
                Tenant <strong>{me.tenant}</strong>, seen as {me.actor} ({me.roles.join(", ")}). {me.identity_note}.
              </p>
            )}
          </Async>
          <p className="muted">Everything on this page is computed at the server's “now” (the assessment snapshot states its own time), not at the valid/knowledge times in the top bar.</p>
        </div>

        <div className="panel">
          <h2>Data freshness</h2>
          <Async state={quality} label="freshness">
            {(q) => {
              const stale = q.metric_freshness.filter((m) => m.stale);
              return (
                <>
                  <p>
                    {stale.length} of {q.metric_freshness.length} metric series are stale as of {fmtTime(q.as_of)}. {q.live_connectors.note}
                  </p>
                  <DataTable caption="Stale metric series" hideCaption rows={stale} rowKey={(m) => m.series_id} empty="No stale series."
                    columns={[
                      { header: "Resource", cell: (m) => <ResourceButton id={m.resource_id} label={m.resource_label} />, primary: true },
                      { header: "Series", cell: (m) => m.name },
                      { header: "Last point", cell: (m) => fmtTime(m.last_point_at) },
                      { header: "Age", cell: (m) => fmtAge(m.age_seconds) },
                    ]} />
                  <p>
                    <Link to="/quality">Coverage and quality</Link>
                  </p>
                </>
              );
            }}
          </Async>
        </div>

        <div className="panel">
          <h2>Which cache can fail without stopping booking?</h2>
          <Async state={cq5} label="answer CQ5">
            {(a) => (
              <AnswerFrame a={a}>
                {a.answer.length === 0 ? <Empty>No cache dependency is declared for booking.</Empty> : null}
                {a.answer.map((c) => (
                  <div key={c.id} className="answer">
                    <p>
                      <ResourceButton id={c.id} label={c.cache} /> ({c.strength} dependency): booking would be <StatusBadge value={c.booking_state_if_unavailable} /> — {c.can_fail_without_stopping ? "it can fail without stopping booking" : "its failure stops booking"}.
                    </p>
                    <p>
                      Fallback: {c.fallback ?? "none declared"}. Capacity condition: {c.capacity_condition ?? "none stated"} — <strong>{c.capacity_condition_verified ? "verified" : "not verified"}</strong>.
                    </p>
                    <ul className="plain muted">
                      {c.why.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </AnswerFrame>
            )}
          </Async>
        </div>

        <div className="panel">
          <h2>Which resources lack fresh measurements?</h2>
          <Async state={cq8} label="answer CQ8">
            {(a) => (
              <AnswerFrame a={a}>
                <p>
                  Decision scope: {a.answer.decision_scope}. A series is stale after {a.answer.stale_after_seconds} s without a point.
                </p>
                <DataTable caption="Resources lacking fresh measurements" hideCaption rows={a.answer.lacking} rowKey={(l) => l.id + l.problem} empty="Every series in the decision scope is fresh."
                  columns={[
                    { header: "Resource", cell: (l) => <ResourceButton id={l.id} label={l.resource} />, primary: true },
                    { header: "Problem", cell: (l) => l.problem },
                    { header: "Last point", cell: (l) => fmtTime(l.last_point_at) },
                    { header: "Age", cell: (l) => fmtAge(l.age_seconds) },
                  ]} />
              </AnswerFrame>
            )}
          </Async>
        </div>
      </div>
    </section>
  );
}
