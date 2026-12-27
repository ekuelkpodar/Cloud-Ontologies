import { useEffect, useState } from "react";
import type { ProblemBody } from "../api/client";
import { comparePlans, createExperiment, getExperiment, getScenario, listExperiments, replayExperiment } from "../api/endpoints";
import { downloadJson } from "../lib/download";
import type { BenchmarkResult, TimelinePoint, JobRow, PlanResult, Replay, RunResult, Scenario, Stat } from "../api/opsTypes";
import { Async, Empty, Note } from "../components/Async";
import { LineChart, niceMax } from "../components/Charts";
import { DataTable, KeyValues } from "../components/DataTable";
import { JobBanner, PlanTable, PlanVerdict, Reasons, ScenarioPicker, succeeded, Synthetic } from "../components/Ops";
import { ProblemBanner } from "../components/ProblemBanner";
import { text } from "../lib/download";
import { ms, num, pct, podSeconds, secs, yesNo } from "../lib/format";
import { Link, navigate } from "../lib/router";
import { ForecastEvaluationPanel } from "./ForecastEvaluation";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { onJobChange, useJob, useStored } from "../lib/useJob";
import { useSession } from "../session";

const CONTROLLERS = ["fixed", "reactive", "forecast", "mpc"];
/** A short constant-rate workload for a quick look; it replaces the scenario's workload for that run only. */
const QUICK = { "workload.duration_s": 120, "workload.warmup_s": 20, "workload.segments": [{ start_s: 0, rate_rps: 50 }] };

function parseSeeds(raw: string): number[] | null {
  const parts = raw.split(",").map((p) => p.trim()).filter(Boolean);
  const seeds = parts.map(Number);
  return parts.length > 0 && parts.length <= 5 && seeds.every((s) => Number.isInteger(s) && s >= 0) ? seeds : null;
}

function useSubmit(): { busy: boolean; problem: ProblemBody | undefined; run: (fn: () => Promise<void>) => void } {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody>();
  const run = (fn: () => Promise<void>) => {
    setBusy(true);
    setProblem(undefined);
    fn().catch((e) => setProblem(toProblem(e))).finally(() => setBusy(false));
  };
  return { busy, problem, run };
}

function RunResultView({ result, sc, experimentId }: { result: RunResult; sc: Scenario; experimentId: string }) {
  const [replay, setReplay] = useState<Replay>();
  const [downloaded, setDownloaded] = useState(false);
  const submit = useSubmit();
  const s = result.summary;
  const series = result.series ?? [];
  const tf = (t: number) => `${Math.round(t)} s`;
  const caption = <>Synthetic simulation output (seed {result.seed}), one point per {result.bucket_s} s bucket. Not a measurement.</>;
  const cost = result.metrics.modeled_cost;
  return (
    <div data-testid="run-result">
      <h3>Summary <Synthetic label={result.data_label} /></h3>
      <KeyValues rows={[
        ["Accept-booking objective met", `${yesNo(s.accept_slo_met)} (P95 ≤ ${sc.config.slo.accept_p95_ms} ms)`],
        ["Confirmation objective met", `${yesNo(s.confirmation_slo_met)} (queue age ≤ ${sc.config.slo.confirmation_queue_age_s} s)`],
        ["Latency P50 / P95 / P99", `${ms(s.p50_ms)} / ${ms(s.p95_ms)} / ${ms(s.p99_ms)}`],
        ["Failed requests", pct(s.failed_request_fraction)],
        ["Time outside the objective", secs(s.time_outside_slo_s, 0)],
        ["Max confirmation queue age", secs(s.max_confirmation_queue_age_s, 2)],
        ["Time to recover", secs(s.time_to_recover_s, 0)],
        ["Capacity used", podSeconds(s.capacity_seconds)],
        ["Modelled cost", cost.amount === null ? `not known (${cost.reason ?? "the price table has no usable price"})` : `${num(cost.amount, 3)} ${cost.currency} — ${cost.kind}`],
        ["Scale events", String(s.scale_events)],
        ["Run length", `${result.duration_s} s, first ${result.warmup_s} s is warm-up; measured window ${result.metrics.measured_window_s} s`],
      ]} />
      {result.dependencies ? (
        <div data-testid="dependency-states">
          <h3>Dependency states during the run</h3>
          <KeyValues rows={[
            ...(["available", "degraded", "unavailable"] as const).map((k) => [`${k[0].toUpperCase()}${k.slice(1)}`, `${secs(result.dependencies!.state_seconds[k], 0)} — ${result.dependencies!.definitions[k]}`] as [string, string]),
            ["Unknown", `${secs(result.dependencies.unknown_seconds, 0)} — ${result.dependencies.definitions.unknown}`],
            ["Database", `${result.dependencies.database.members} member(s), write quorum ${result.dependencies.database.write_quorum}, ${result.dependencies.database.members_up_at_end} up at the end; standby ${result.dependencies.database.standby ? "available" : "none"}`],
          ]} />
          {result.dependencies.failovers.map((f, i) => (
            <Note key={i} kind="warn">
              Failover at {secs(f.at_s, 0)}: {f.restored_within_run ? `service restored after ${secs(f.outage_s, 0)}` : `not restored within the run (${f.standby ? "standby still taking over" : "no standby"}); down for the remaining ${secs(f.outage_s, 0)}`}; {num(f.failed_requests_during, 0)} request(s) failed meanwhile. The outage length is a configured assumption, not a measurement.
            </Note>
          ))}
        </div>
      ) : null}
      {result.outside_calibrated_range.length ? <Note kind="warn">Outside the stated validity range of the model: {result.outside_calibrated_range.map((x) => text(x)).join("; ")}</Note> : null}

      <h3>Time series</h3>
      {series.length === 0 ? <Empty>This result carries no time series.</Empty> : (
        <div className="subgrid" data-testid="run-charts">
          <LineChart title="Demand" unit="requests/s" xLabel="time into the run" xFormat={tf} caption={caption}
            series={[{ name: "arrival rate", points: series.map((p) => ({ x: p.t, y: p.arrival_rps })) }]} />
          <LineChart title="API pods" unit="pods" xLabel="time into the run" xFormat={tf} yFormat={(y) => y.toFixed(Number.isInteger(y) ? 0 : 1)} caption={caption}
            series={[
              { name: "ready pods", step: true, points: series.map((p) => ({ x: p.t, y: p.ready_pods })) },
              { name: "desired pods", step: true, dashed: true, colour: 1, points: series.map((p) => ({ x: p.t, y: p.desired_pods })) },
            ]} />
          <LineChart title="Accept-booking latency P95" unit="ms" xLabel="time into the run" xFormat={tf} caption={caption}
            refLines={[{ y: sc.config.slo.accept_p95_ms, label: `objective ${sc.config.slo.accept_p95_ms} ms` }]}
            series={[{ name: "P95 per bucket", points: series.map((p) => ({ x: p.t, y: p.p95_ms })) }]} />
          <LineChart title="Confirmation queue age" unit="s" xLabel="time into the run" xFormat={tf} caption={caption}
            refLines={[{ y: sc.config.slo.confirmation_queue_age_s, label: `objective ${sc.config.slo.confirmation_queue_age_s} s` }]}
            series={[{ name: "queue age", points: series.map((p) => ({ x: p.t, y: p.confirmation_age_s })) }]} />
        </div>
      )}

      <h3>Controller and scale log</h3>
      <KeyValues rows={Object.entries(result.controller).map(([k, v]) => [k.replace(/_/g, " "), text(v)])} />
      <DataTable caption="Scale log" hideCaption rows={result.scale_log} rowKey={(_, i) => String(i)} empty="The controller made no scaling change in this run."
        columns={[{ header: "Entry", primary: true, cell: (e) => Object.entries(e).map(([k, v]) => `${k}: ${text(v)}`).join(" · ") }]} />

      <h3>Replay</h3>
      <p>
        <button type="button" className="btn" disabled={submit.busy} onClick={() => submit.run(async () => setReplay(await replayExperiment(experimentId)))}>Replay this run and compare digests</button>{" "}
        <button type="button" className="btn" disabled={submit.busy} onClick={() => submit.run(async () => {
          const job = await getExperiment<RunResult>(experimentId, false);
          downloadJson(`ucio-run-manifest-${experimentId}.json`, { export: "ucio run manifest", experiment_id: experimentId, scenario_id: job.scenario_id, kind: job.kind, status: job.status, manifest: job.manifest, note: "Synthetic simulation. The manifest holds the seed, configuration and digests needed to replay the run." });
          setDownloaded(true);
        })}>Download the run manifest (JSON)</button>{" "}
        <Link className="btn" to={`/governance?experiment=${encodeURIComponent(experimentId)}`}>Use this run in a proposal</Link>
      </p>
      <div role="status" aria-live="polite">
        {submit.busy ? <p className="status">Recomputing the run from its manifest…</p> : null}
        {downloaded ? <p className="status">The run manifest was saved as a JSON file.</p> : null}
        {replay ? (
          <div data-testid="replay">
            <p><strong>{replay.matches ? "Digests match" : "Digests DO NOT match"}</strong> — tolerance: {replay.tolerance}.</p>
            <KeyValues rows={[["Stored result digest", <code key="a">{replay.stored_result_digest}</code>], ["Replayed result digest", <code key="b">{replay.replayed_result_digest}</code>]]} />
          </div>
        ) : null}
      </div>
      {submit.problem ? <ProblemBanner problem={submit.problem} context="Replay failed" /> : null}

      <h3>Limitations</h3>
      <ul className="plain muted">
        {result.limitations.map((l) => <li key={l}>{l}</li>)}
      </ul>
    </div>
  );
}

function RunPanel({ sc, scopeKey }: { sc: Scenario; scopeKey: string }) {
  const [jobId, setJobId] = useStored<string | null>(`ucio.lab.run.${scopeKey}.${sc.scenario_id}`, null);
  const [controller, setController] = useState("fixed");
  const [seed, setSeed] = useState("1");
  const [quick, setQuick] = useState(false);
  const [pods, setPods] = useState("");
  const submit = useSubmit();
  const state = useJob<RunResult>(jobId, scopeKey, true);
  const seedN = Number(seed);
  const podsN = pods.trim() === "" ? null : Number(pods);
  const valid = Number.isInteger(seedN) && seedN >= 0 && (podsN === null || (Number.isInteger(podsN) && podsN >= 0 && podsN <= 50));
  const start = () => submit.run(async () => {
    const overrides: Record<string, unknown> = { ...(quick ? QUICK : {}), ...(podsN !== null ? { "api.ready_pods": podsN } : {}) };
    const job = await createExperiment<RunResult>({ scenario_id: sc.scenario_id, kind: "run", controller, seed: seedN, ...(Object.keys(overrides).length ? { overrides } : {}) });
    setJobId(job.experiment_id);
  });
  const result = succeeded(state.job);
  return (
    <div className="panel">
      <h2>Single run</h2>
      <div className="inline-form">
        <div>
          <label htmlFor="run-controller">Controller</label>
          <select id="run-controller" value={controller} onChange={(e) => setController(e.target.value)}>
            {CONTROLLERS.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="run-seed">Seed</label>
          <input id="run-seed" inputMode="numeric" value={seed} onChange={(e) => setSeed(e.target.value)} />
        </div>
        <div>
          <label htmlFor="run-pods">Starting ready pods <span className="hint">(blank = scenario value, {sc.config.api.ready_pods})</span></label>
          <input id="run-pods" inputMode="numeric" value={pods} onChange={(e) => setPods(e.target.value)} />
        </div>
        <label className="checkline">
          <input type="checkbox" checked={quick} onChange={(e) => setQuick(e.target.checked)} />
          Quick check: 120 s at a constant 50 requests/s instead of the scenario workload
        </label>
        <button type="button" className="btn primary" disabled={!valid || submit.busy} onClick={start}>Start run</button>
      </div>
      {!valid ? <Note kind="warn">The seed must be a whole number ≥ 0 and the pod count, if given, a whole number from 0 to 50.</Note> : null}
      {submit.problem ? <ProblemBanner problem={submit.problem} context="The run was not accepted" /> : null}
      {jobId ? <JobBanner state={state} what="Run" /> : <Empty>No run started for this scenario in this browser session.</Empty>}
      {result && jobId ? <RunResultView result={result} sc={sc} experimentId={jobId} /> : null}
    </div>
  );
}

// A statistic has no value when no seed produced one (for example a cost without a usable price).
const range = (s: Stat, f: (v: number) => string) =>
  s.mean === null || s.min === null || s.max === null ? "not available" : `${f(s.mean)} (min ${f(s.min)}, max ${f(s.max)})`;
const METRIC_UNITS: Record<string, { label: string; f: (v: number) => string }> = {
  capacity_seconds: { label: "Capacity", f: (v) => podSeconds(v) },
  failed_request_fraction: { label: "Failed requests", f: (v) => `${num(v * 100, 2)} pct. points` },
  modeled_cost: { label: "Modelled cost", f: (v) => num(v, 3) },
  p95_ms: { label: "P95", f: (v) => ms(v) },
  time_outside_slo_s: { label: "Time outside objective", f: (v) => secs(v, 0) },
};

const TIMELINE_METRICS: { key: "p95_ms" | "confirmation_queue" | "ready_pods"; label: string; unit: string; step?: boolean }[] = [
  { key: "p95_ms", label: "Accept-booking latency P95", unit: "ms" },
  { key: "confirmation_queue", label: "Confirmation backlog", unit: "messages waiting" },
  { key: "ready_pods", label: "Ready API pods", unit: "pods", step: true },
];

/** One panel per controller on the same axes: the line is the mean over seeds, the band the lowest and highest seed. */
function ControllerTimelines({ r }: { r: BenchmarkResult }) {
  const [metric, setMetric] = useState(0);
  const m = TIMELINE_METRICS[metric];
  const arms = Object.entries(r.timelines);
  const spread = (p: TimelinePoint) => p[m.key];
  const top = niceMax(Math.max(0, ...arms.flatMap(([, rows]) => rows.map((p) => spread(p)?.max ?? 0))) * 1.05);
  const tf = (x: number) => `${Math.round(x / 60)} min`;
  return (
    <div data-testid="controller-timelines">
      <h3>Controllers over time</h3>
      <div className="filters">
        <div>
          <label htmlFor="timeline-metric">Measure</label>
          <select id="timeline-metric" value={metric} onChange={(e) => setMetric(Number(e.target.value))}>
            {TIMELINE_METRICS.map((t, i) => <option key={t.key} value={i}>{t.label}</option>)}
          </select>
        </div>
      </div>
      <p className="muted">Every panel uses the same time axis and the same vertical scale (0 to {top} {m.unit}). {r.timeline_note}</p>
      <div className="subgrid">
        {arms.map(([name, rows]) => {
          const pts = rows.filter((p) => spread(p) !== null);
          return (
            <LineChart key={name + m.key} title={name} unit={m.unit} xLabel="time into the run" xFormat={tf} yMax={top} height={170}
              series={[{ name: "mean over seeds", points: rows.map((p) => ({ x: p.t, y: spread(p)?.mean ?? null })), step: m.step }]}
              band={r.seeds.length > 1 ? { name: `lowest to highest of ${r.seeds.length} seeds`, points: pts.map((p) => ({ x: p.t, low: spread(p)!.min, high: spread(p)!.max })) } : undefined}
              caption={<Synthetic />} />
          );
        })}
      </div>
      <DataTable caption="Requests not served, by reason (mean per run)" rows={Object.entries(r.refusals)} rowKey={([k]) => k} empty="No arm."
        columns={[
          { header: "Controller", primary: true, cell: ([k]) => k },
          ...Object.entries(Object.values(r.refusals)[0]?.reasons ?? {}).map(([key, reason]) => ({
            header: reason.label,
            cell: ([, v]: [string, BenchmarkResult["refusals"][string]]) => { const x = v.reasons[key]; return x.mean_per_run === 0 ? "0" : `${num(x.mean_per_run, 1)} (${x.share_of_arrivals === null ? "—" : pct(x.share_of_arrivals)})`; },
          })),
          { header: "Arrivals per run", cell: ([, v]) => num(v.arrivals_per_run, 0) },
        ]} />
    </div>
  );
}

function BenchmarkView({ r }: { r: BenchmarkResult }) {
  const cur = r.price_table?.currency ?? "no price table";
  return (
    <div data-testid="benchmark-result">
      <p className="verdict">{r.finding}. <Synthetic /></p>
      <p>Cheapest arm that met every objective: <strong>{r.cheapest_feasible ?? "none"}</strong>. Seeds: {r.seeds.join(", ")}.</p>
      <DataTable caption="Controllers compared (mean over seeds, with min and max)" rows={r.summary} rowKey={(a) => a.controller} empty="No arm."
        columns={[
          { header: "Controller", primary: true, cell: (a) => <>{a.controller}{r.baselines[a.controller] ? <div className="muted">baseline: {r.baselines[a.controller]}</div> : null}</> },
          { header: "Meets all objectives", cell: (a) => <strong>{a.meets_all_objectives ? "yes" : "no"}</strong> },
          { header: "Objective met in runs", cell: (a) => `accept ${a.accept_slo_met_runs}/${a.runs}, confirmation ${a.confirmation_slo_met_runs}/${a.runs}` },
          { header: "P95", cell: (a) => range(a.p95_ms, ms) },
          { header: "Failed requests", cell: (a) => range(a.failed_request_fraction, (v) => pct(v)) },
          { header: "Time outside objective", cell: (a) => range(a.time_outside_slo_s, (v) => secs(v, 0)) },
          { header: "Capacity", cell: (a) => range(a.capacity_seconds, podSeconds) },
          { header: `Modelled cost (${cur}, not billed)`, cell: (a) => range(a.modeled_cost, (v) => num(v, 3)) },
          { header: "Scale events", cell: (a) => range(a.scale_events, (v) => num(v, 1)) },
        ]} />
      {r.timelines ? <ControllerTimelines r={r} /> : null}
      {Object.entries(r.paired_differences).map(([base, byController]) => (
        <div key={base}>
          <h3>Paired differences {base.replace("vs_", "versus ")} (controller minus baseline, same seeds)</h3>
          <DataTable caption={`Paired differences ${base}`} hideCaption rows={Object.entries(byController).flatMap(([c, metrics]) => Object.entries(metrics).map(([m, p]) => ({ c, m, p })))} rowKey={(x) => x.c + x.m} empty="No paired difference."
            columns={[
              { header: "Controller", primary: true, cell: (x) => x.c },
              { header: "Metric", cell: (x) => METRIC_UNITS[x.m]?.label ?? x.m },
              { header: "Mean difference", cell: (x) => (x.p.mean === null ? "not available" : (METRIC_UNITS[x.m]?.f ?? ((v: number) => num(v, 3)))(x.p.mean) + (x.m === "modeled_cost" ? ` ${cur}` : "")) },
              { header: "95% interval", cell: (x) => { const f = METRIC_UNITS[x.m]?.f ?? ((v: number) => num(v, 3)); return x.p.ci95 ? `${f(x.p.ci95[0])} to ${f(x.p.ci95[1])}` : `not reported${x.p.note ? ` (${x.p.note})` : ""}`; } },
              { header: "n (seeds)", cell: (x) => `${x.p.n}${x.p.method ? ` · ${x.p.method}` : ""}` },
            ]} />
        </div>
      ))}
      <h3>Controllers</h3>
      <DataTable caption="Controller descriptions" hideCaption rows={Object.entries(r.controllers)} rowKey={([k]) => k} empty="None."
        columns={[
          { header: "Arm", primary: true, cell: ([k]) => k },
          { header: "Real Kubernetes HPA?", cell: ([, c]) => (c.is_real_hpa === false ? "no: a Python approximation of HPA behaviour" : c.is_real_hpa === true ? "yes" : "not applicable") },
          { header: "Description", cell: ([, c]) => Object.entries(c).filter(([k]) => k !== "is_real_hpa").map(([k, v]) => `${k.replace(/_/g, " ")}: ${text(v)}`).join(" · ") },
        ]} />
      <h3>Notes</h3>
      <ul className="plain">
        {r.notes.map((n) => <li key={n}>{n}</li>)}
      </ul>
    </div>
  );
}

function BenchmarkPanel({ sc, scopeKey }: { sc: Scenario; scopeKey: string }) {
  const [jobId, setJobId] = useStored<string | null>(`ucio.lab.bench.${scopeKey}.${sc.scenario_id}`, null);
  const [seeds, setSeeds] = useState("1,2,3");
  const submit = useSubmit();
  const state = useJob<BenchmarkResult>(jobId, scopeKey);
  const parsed = parseSeeds(seeds);
  const result = succeeded(state.job);
  return (
    <div className="panel">
      <h2>Four-controller benchmark</h2>
      <p className="muted">Runs fixed, reactive, forecast and MPC controllers (plus a fixed-at-peak baseline) on the scenario workload with the same seeds. Three seeds take roughly 20 s.</p>
      <div className="inline-form">
        <div>
          <label htmlFor="bench-seeds">Seeds <span className="hint">(comma-separated, at most 5)</span></label>
          <input id="bench-seeds" value={seeds} onChange={(e) => setSeeds(e.target.value)} />
        </div>
        <button type="button" className="btn primary" disabled={!parsed || submit.busy} onClick={() => submit.run(async () => setJobId((await createExperiment({ scenario_id: sc.scenario_id, kind: "benchmark", seeds: parsed! })).experiment_id))}>Start benchmark</button>
      </div>
      {!parsed ? <Note kind="warn">Give one to five whole-number seeds separated by commas.</Note> : null}
      {submit.problem ? <ProblemBanner problem={submit.problem} context="The benchmark was not accepted" /> : null}
      {jobId ? <JobBanner state={state} what="Benchmark" /> : <Empty>No benchmark started for this scenario in this browser session.</Empty>}
      {result ? <BenchmarkView r={result} /> : null}
    </div>
  );
}

function PlanPanel({ sc, scopeKey }: { sc: Scenario; scopeKey: string }) {
  const [jobId, setJobId] = useStored<string | null>(`ucio.lab.plan.${scopeKey}.${sc.scenario_id}`, null);
  const [seeds, setSeeds] = useState("1");
  const submit = useSubmit();
  const state = useJob<PlanResult>(jobId, scopeKey);
  const parsed = parseSeeds(seeds);
  const r = succeeded(state.job);
  const cur = sc.config.price_table.currency;
  return (
    <div className="panel">
      <h2>Plan comparison</h2>
      <p className="muted">Evaluates candidate end states against the hard gates in several uncertainty scenarios. One seed takes roughly 10 s.</p>
      <div className="inline-form">
        <div>
          <label htmlFor="plan-seeds">Seeds <span className="hint">(comma-separated, at most 5)</span></label>
          <input id="plan-seeds" value={seeds} onChange={(e) => setSeeds(e.target.value)} />
        </div>
        <button type="button" className="btn primary" disabled={!parsed || submit.busy} onClick={() => submit.run(async () => setJobId((await comparePlans(sc.scenario_id, parsed!)).experiment_id))}>Compare plans</button>
      </div>
      {!parsed ? <Note kind="warn">Give one to five whole-number seeds separated by commas.</Note> : null}
      {submit.problem ? <ProblemBanner problem={submit.problem} context="The comparison was not accepted" /> : null}
      {jobId ? <JobBanner state={state} what="Plan comparison" /> : <Empty>No plan comparison started for this scenario in this browser session.</Empty>}
      {r ? (
        <div data-testid="plan-result">
          <PlanVerdict result={r} />
          <PlanTable result={r} currency={cur} />
          <h3>No-action baseline</h3>
          {r.no_action_baseline ? (
            <>
              <p>{r.no_action_baseline.candidate}: meets the objectives: <strong>{yesNo(r.no_action_baseline.meets_objectives)}</strong>.</p>
              <Reasons reasons={r.no_action_baseline.reasons} />
            </>
          ) : <Empty>No baseline was reported.</Empty>}
          <h3>Infeasibility report</h3>
          {r.infeasibility_report ? <pre>{JSON.stringify(r.infeasibility_report, null, 2)}</pre> : <Empty>Not applicable: at least one candidate is feasible, or the decision is not “infeasible”.</Empty>}
          <h3>How candidates are ranked</h3>
          <p>Hard gates: {r.hard_gates.join("; ")}. Uncertainty scenarios: {r.uncertainty_scenarios.join(", ")}. Bounds: {r.bounds.minimum}–{r.bounds.maximum} replicas, at most {r.bounds.maximum_step} per step.</p>
          <DataTable caption="Weights" hideCaption rows={Object.entries(r.weights)} rowKey={([k]) => k} empty="No weights."
            columns={[
              { header: "Term", primary: true, cell: ([k]) => k },
              { header: "Weight", cell: ([, v]) => num(v, 1) },
              { header: "Unit of the term", cell: ([k]) => r.weight_units[k] ?? "—" },
            ]} />
          <DataTable caption="Sensitivity to the weights" rows={Object.entries(r.sensitivity)} rowKey={([k]) => k} empty="No sensitivity analysis."
            columns={[
              { header: "Weighting", primary: true, cell: ([k]) => k },
              { header: "Best candidate", cell: ([, s]) => s.best ?? "none" },
              { header: "Changes the recommendation", cell: ([, s]) => yesNo(s.changes_recommendation) },
            ]} />
          <ul className="plain muted">
            {r.notes.map((n) => <li key={n}>{n}</li>)}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function History({ scenarioId, onOpen }: { scenarioId: string; onOpen: (row: JobRow) => void }) {
  const { token } = useSession();
  const list = useAsync(() => listExperiments(), [token, scenarioId]);
  const reload = list.reload;
  useEffect(() => onJobChange(reload), [reload]); // re-read when a watched job is created or changes status
  return (
    <div className="panel">
      <h2>Experiments of this tenant</h2>
      <p className="muted">This list re-reads itself when a job started on this page changes status. <button type="button" className="btn small" onClick={list.reload}>Refresh now</button></p>
      <Async state={list} label="experiments">
        {(l) => (
          <DataTable<JobRow> caption="Experiments" hideCaption rows={l.items} rowKey={(j) => j.experiment_id} empty="No experiment has been submitted yet."
            columns={[
              { header: "Experiment", primary: true, cell: (j) => <code>{j.experiment_id}</code> },
              { header: "Kind", cell: (j) => j.kind },
              { header: "Status", cell: (j) => j.status },
              { header: "Scenario", cell: (j) => <Link to={`/simulation/${j.scenario_id}`}>{j.scenario_id.slice(0, 11)}…</Link> },
              { header: "Created", cell: (j) => `${fmtTime(j.created_at)} by ${j.created_by}` },
              { header: "Open", cell: (j) => (j.scenario_id === scenarioId ? <button type="button" className="btn small" onClick={() => onOpen(j)}>Show result</button> : <span className="muted">other scenario</span>) },
            ]} />
        )}
      </Async>
    </div>
  );
}

function LabBody({ id }: { id: string }) {
  const { token, me } = useSession();
  const scenario = useAsync(() => getScenario(id), [token, id]);
  const [bump, setBump] = useState(0);
  const scopeKey = me.data?.tenant ?? token;
  const open = (row: JobRow) => {
    const slot = row.kind === "run" ? "run" : row.kind === "benchmark" ? "bench" : "plan";
    try {
      window.sessionStorage.setItem(`ucio.lab.${slot}.${scopeKey}.${id}`, JSON.stringify(row.experiment_id));
    } catch {
      /* ignore */
    }
    setBump((n) => n + 1);
  };
  return (
    <Async state={scenario} label="scenario">
      {(sc) => (
        <>
          <p>
            Scenario <strong>{sc.name}</strong> (<Link to={`/twin/${sc.scenario_id}`}>inputs and assumptions</Link>): {sc.config.api.ready_pods} ready API pods, objectives P95 ≤ {sc.config.slo.accept_p95_ms} ms and confirmation queue age ≤ {sc.config.slo.confirmation_queue_age_s} s. Calibration: {sc.config.calibration.status}.
          </p>
          <RunPanel key={`r${bump}`} sc={sc} scopeKey={scopeKey} />
          <BenchmarkPanel key={`b${bump}`} sc={sc} scopeKey={scopeKey} />
          <PlanPanel key={`p${bump}`} sc={sc} scopeKey={scopeKey} />
          <History scenarioId={sc.scenario_id} onOpen={open} />
        </>
      )}
    </Async>
  );
}

export function SimulationLabView({ id }: { id?: string }) {
  return (
    <section>
      <h1>Simulation lab</h1>
      <p className="lede">Run the twin on a scenario. Everything on this page is synthetic simulation output from an uncalibrated model: it shows how this model behaves, not what production will do.</p>
      <ScenarioPicker value={id ?? null} onChange={(next) => navigate(`/simulation/${next}`)} />
      {id ? <LabBody key={id} id={id} /> : <div className="panel"><Empty>Choose a scenario above, or create a baseline, to run experiments.</Empty></div>}
      <ForecastEvaluationPanel />
    </section>
  );
}
