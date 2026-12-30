import { useMemo, useState } from "react";
import { keepCascade, listKeptCascades, listResources, simulateCascade } from "../api/endpoints";
import type { ProblemBody } from "../api/client";
import type { CascadeSimulation, KeptCascadeSimulation } from "../api/generated";
import { Async, Empty, Note } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { ProblemBanner } from "../components/ProblemBanner";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

interface Step { node: string; at_s?: number; via?: string; type?: string }
interface Affected { id: string; impact_share: number; mean_loss_s: number; time_to_degradation_s: { min: number; p50: number } | null }
interface Ranked { id: string; indirect_blast_radius: number; stopped: number; loss_fraction: number }
const HORIZONS = [{ s: 600, label: "10 minutes" }, { s: 3600, label: "1 hour" }, { s: 14400, label: "4 hours" }];

export function FailureScenariosView() {
  const { scopeKey, times } = useSession();
  const resources = useAsync(() => listResources({}, times, 200, 0), [scopeKey]);
  const [node, setNode] = useState("");
  const [horizon, setHorizon] = useState(600);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [out, setOut] = useState<{ node: string; horizon: number; scope: string; data: CascadeSimulation } | null>(null);
  const labels = useMemo(() => new Map((resources.data?.items ?? []).map((r) => [r.id, r] as const)), [resources.data]);
  const name = (id: string) => labels.get(id)?.label ?? id;
  const shown = out && out.scope === scopeKey ? out : null;      // a result belongs to the identity and times it was computed for

  const [keptNote, setKeptNote] = useState<string | null>(null);
  const kept = useAsync(() => listKeptCascades(), [scopeKey]);

  async function run(target: string, keep = false) {
    setBusy(true);
    setProblem(null);
    setKeptNote(null);
    try {
      if (keep) {
        const record = await keepCascade(target, horizon, times);
        setOut({ node: target, horizon, scope: scopeKey, data: record.answer as CascadeSimulation });
        setKeptNote(record.repeated ? `This scenario on this graph was already kept on ${fmtTime(record.recorded_at)}; that record is shown and nothing new was stored.`
          : "Kept with the scenario as run. A kept scenario is a what-if on a model, not a forecast.");
        kept.reload();
        return;
      }
      setOut({ node: target, horizon, scope: scopeKey, data: await simulateCascade(target, horizon, times) });
    } catch (e) {
      setOut(null);
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h1>Failure scenarios</h1>
      <p className="lede">What would be affected if one resource stopped, on a model derived from the recorded relationships. This is a calculation on a model: nothing is injected into any system, and the result is not a forecast that the failure will happen.</p>
      <Async state={resources} label="resources">
        {(d) => {
          const choices = d.items.filter((r) => r.present).sort((a, b) => (a.class + a.label).localeCompare(b.class + b.label));
          return (
            <div className="panel">
              <label>Resource that stops{" "}
                <select value={node} onChange={(e) => setNode(e.target.value)}>
                  <option value="">choose a resource…</option>
                  {choices.map((r) => <option key={r.id} value={r.id}>{r.class}: {r.label}</option>)}
                </select>
              </label>{" "}
              <label>Time simulated{" "}
                <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
                  {HORIZONS.map((h) => <option key={h.s} value={h.s}>{h.label}</option>)}
                </select>
              </label>{" "}
              <button type="button" className="btn primary" disabled={busy || !node} onClick={() => run(node)}>{busy ? "Calculating…" : "Run scenario"}</button>{" "}
              <button type="button" className="btn" disabled={busy || !node} onClick={() => run(node, true)}>Run and keep the result</button>
              {d.total > d.items.length ? <p className="muted">Showing the first {d.items.length} of {d.total} resources.</p> : null}
            </div>
          );
        }}
      </Async>
      <p className="status" role="status" aria-live="polite">{shown ? `Scenario calculated for ${name(shown.node)}.` : ""}</p>
      {problem ? <ProblemBanner problem={problem} context="The scenario could not be calculated (a resource that takes no part in the derived model cannot be used)" /> : null}
      {shown ? <Result out={shown.data} stopped={shown.node} horizon={shown.horizon} name={name} cls={(id) => labels.get(id)?.class ?? ""} rerun={(id) => { setNode(id); void run(id); }} busy={busy} /> : (
        !problem ? <Empty>No scenario has been calculated yet.</Empty> : null
      )}
      {keptNote ? <Note>{keptNote}</Note> : null}
      <div className="panel" data-testid="kept-scenarios">
        <h2>Kept scenarios</h2>
        <Async state={kept} label="kept scenarios">
          {(d) => (
            <DataTable<KeptCascadeSimulation> caption="Scenarios kept for this tenant, newest first" rows={d.items} rowKey={(r) => r.simulation_id}
              empty="No scenario has been kept for this tenant."
              columns={[
                { header: "Kept", primary: true, cell: (r) => fmtTime(r.recorded_at) },
                { header: "By", cell: (r) => r.recorded_by },
                { header: "What stops", cell: (r) => (r.shocks as unknown[]).map((id) => name(String(id))).join(", ") },
                { header: "Time simulated", cell: (r) => (r.horizon_s == null ? "—" : `${Math.round(r.horizon_s / 60)} min`) },
                { header: "Model", cell: (r) => (r.model_from === "graph" ? `from the graph (${r.nodes} nodes)` : `supplied (${r.nodes} nodes)`) },
              ]} />
          )}
        </Async>
        <p className="muted">A kept scenario answers one what-if on the model of the graph as it was then. The same scenario on a later graph is a separate record. None is a forecast.</p>
      </div>
    </section>
  );
}

function Result({ out, stopped, horizon, name, cls, rerun, busy }: { out: CascadeSimulation; stopped: string; horizon: number; name: (id: string) => string; cls: (id: string) => string;
  rerun: (id: string) => void; busy: boolean }) {
  const detail = out.result.detail as { impacted?: string[]; paths?: Record<string, Step[]> };
  const byId = new Map((out.result.nodes as Affected[]).map((n) => [n.id, n] as const));
  const affected = (detail.impacted ?? []).filter((id) => id !== stopped).map((id) => ({ id, path: detail.paths?.[id] ?? [], stats: byId.get(id) }));
  const ranking = ((out.criticality as { ranking?: Ranked[] } | null)?.ranking ?? []).slice(0, 10);
  const model = out.model as CascadeSimulation["model"] & { derivation?: string[] };
  return (
    <>
      <div className="panel" data-testid="scenario-summary">
        <h2>If {name(stopped)} stopped for {horizon / 60} minutes</h2>
        <p><strong>{affected.length} other resource{affected.length === 1 ? "" : "s"}</strong> would stop or degrade in this model ({model.nodes} nodes, {model.dependencies} dependencies, derived from the recorded graph{out.result.stochastic ? `, ${out.result.runs} runs` : ", one deterministic run"}).</p>
        {model.unreviewed_inferred > 0 ? <Note kind="warn">{model.unreviewed_inferred} inferred dependenc{model.unreviewed_inferred === 1 ? "y is" : "ies are"} unreviewed and left out of this scenario.</Note> : null}
        {out.result.meaning.map((line) => <Note key={line}>{line}</Note>)}
      </div>
      <div className="panel" data-testid="scenario-affected">
        <DataTable<(typeof affected)[number]> caption={`Affected resources (${affected.length})`} rows={affected} rowKey={(r) => r.id} empty="Nothing else is affected in this model."
          columns={[
            { header: "Resource", primary: true, cell: (r) => <>{name(r.id)} <span className="muted">{cls(r.id)}</span></> },
            { header: "Reached through", cell: (r) => r.path.map((s) => name(s.node)).join(" → ") },
            { header: "After", cell: (r) => (r.stats?.time_to_degradation_s ? `${r.stats.time_to_degradation_s.p50.toFixed(0)} s` : "not stated") },
            { header: "Share of runs", cell: (r) => (r.stats ? `${(r.stats.impact_share * 100).toFixed(0)}%` : "not stated") },
          ]} />
      </div>
      {model.derivation ? (
        <details className="panel">
          <summary>How the model was derived from the graph ({model.derivation.length} rules)</summary>
          <ul>{model.derivation.map((line) => <li key={line}>{line}</li>)}</ul>
        </details>
      ) : null}
      {ranking.length > 0 ? (
        <div className="panel" data-testid="scenario-ranking">
          <DataTable<Ranked> caption="Resources whose stop affects the most, each stopped alone in this model" rows={ranking} rowKey={(r) => r.id} empty="No ranking."
            columns={[
              { header: "Resource", primary: true, cell: (r) => <>{name(r.id)} <span className="muted">{cls(r.id)}</span></> },
              { header: "Others affected", cell: (r) => String(r.indirect_blast_radius) },
              { header: "Share of weighted service time lost", cell: (r) => `${(r.loss_fraction * 100).toFixed(0)}%` },
              { header: "", cell: (r) => <button type="button" className="btn" disabled={busy} onClick={() => rerun(r.id)} aria-label={`Run the scenario for ${name(r.id)}`}>Run this</button> },
            ]} />
          <p className="muted">A ranking within this model. A resource missing from the model is not thereby safe.</p>
        </div>
      ) : null}
    </>
  );
}
