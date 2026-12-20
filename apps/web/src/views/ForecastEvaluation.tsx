import { getForecastEvaluation } from "../api/endpoints";
import type { ForecastEvaluation } from "../api/opsTypes";
import { Async, Note } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { RawJson } from "../components/DataView";
import { Synthetic } from "../components/Ops";
import { num, pct } from "../lib/format";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

const minutes = (s: number) => (s % 60 === 0 ? `${s / 60} min` : `${s} s`);
type Horizon = NonNullable<ForecastEvaluation["horizons"]>[number];
type Model = Horizon["models"][number];

function HorizonTable({ h }: { h: Horizon }) {
  return (
    <div data-testid="forecast-horizon">
      <h3>Horizon {minutes(h.horizon_s)}</h3>
      <p>
        Selected baseline: <strong>{h.selected ?? "none"}</strong>{h.selected_on ? <> (chosen on the {h.selected_on})</> : null}.
        {h.strongest_on_test ? <> Lowest test WAPE: <strong>{h.strongest_on_test}</strong>{h.selected && h.strongest_on_test !== h.selected ? " — not the selected one; selection never looks at the test window" : ""}.</> : null}
      </p>
      <DataTable<Model> caption={`Baselines at ${minutes(h.horizon_s)}`} hideCaption rows={h.models} rowKey={(m) => m.model} empty="No baseline was evaluated."
        columns={[
          { header: "Baseline", primary: true, cell: (m) => m.model },
          { header: "Selected", cell: (m) => (m.model === h.selected ? <strong>yes</strong> : "no") },
          { header: "Validation WAPE", cell: (m) => (m.validation ? pct(m.validation.wape, 1) : "—") },
          { header: "Test WAPE", cell: (m) => (m.test ? pct(m.test.wape, 1) : "—") },
          { header: "Test bias (requests/s)", cell: (m) => (m.test ? num(m.test.bias, 2) : "—") },
          { header: "Test points", cell: (m) => (m.test ? String(m.test.n) : "—") },
          { header: "Interval coverage on test", cell: (m) => (m.interval ? `${pct(m.interval.test_coverage, 1)} (nominal ${pct(m.interval.nominal, 0)})` : "—") },
        ]} />
    </div>
  );
}

/** Backtest of the forecasting baselines on the tenant's demand series (GET /v1/forecasts/evaluation). */
export function ForecastEvaluationPanel() {
  const { token } = useSession();
  const state = useAsync(() => getForecastEvaluation(), [token]);
  return (
    <div className="panel" data-testid="forecast-evaluation">
      <h2>Forecast evaluation <Synthetic label="synthetic history" /></h2>
      <p className="muted">How the demand-forecast baselines scored on held-out parts of the recorded demand series. WAPE = sum of absolute errors ÷ sum of actual demand (lower is better). Bias = mean of forecast − actual.</p>
      <Note kind="warn">The synthetic history repeats the same hourly surge. That flatters seasonal methods: these scores describe this fixture, not how the methods would do on real demand.</Note>
      <Async state={state} label="forecast evaluation">
        {(d) => (
          <>
            {d.horizons && d.horizons.length ? (
              <>
                <p>
                  Model revision {d.model_revision ?? "not stated"}; {d.points ?? "?"} points{d.step_s ? ` at ${d.step_s} s steps` : ""}{d.origin ? `, origin: ${d.origin}` : ""}{d.missing_points !== undefined ? `, ${d.missing_points} missing` : ""}.
                  {d.windows ? <> Windows (point index): {Object.entries(d.windows).map(([k, w]) => `${k} ${w[0]}–${w[1]}`).join(", ")}.</> : null}
                </p>
                {d.horizons.map((h) => <HorizonTable key={h.horizon_s} h={h} />)}
              </>
            ) : (
              <Note kind="warn">No evaluation is available{d.status ? ` (${d.status})` : ""}{d.reason ? `: ${d.reason}` : "."}</Note>
            )}
            <h3>Tree model</h3>
            {d.tree_model ? (
              <p data-testid="tree-model">
                {d.tree_model.model ?? "tree model"}: <strong>{d.tree_model.trained ? "trained" : "not trained"}</strong>{d.tree_model.status ? ` (status: ${d.tree_model.status})` : ""}{d.tree_model.reason ? ` — ${d.tree_model.reason}` : ""}.
              </p>
            ) : <p className="muted">The response does not mention a tree model.</p>}
            {d.note ? <p className="muted">{d.note}</p> : null}
            <RawJson value={d} />
          </>
        )}
      </Async>
    </div>
  );
}
