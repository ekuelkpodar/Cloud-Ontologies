import { useState } from "react";
import { getEnterpriseBenchmarks } from "../api/endpoints";
import type { BenchmarkReport } from "../api/generated";
import { Async, Empty, Note } from "../components/Async";
import { DataTable, KeyValues } from "../components/DataTable";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

type Row = BenchmarkReport["results"][number];
interface Summary { results: number; targets: number; targets_passed: number; targets_not_evaluated: number; by_status: Record<string, number>; by_classification: Record<string, number> }
const figure = (r: Row) => (r.value === null ? "no value" : `${Number(r.value.toPrecision(4))} ${r.unit}`);

export function BenchmarksView() {
  const { scopeKey } = useSession();
  const report = useAsync(() => getEnterpriseBenchmarks(), [scopeKey]);
  const [workstream, setWorkstream] = useState("all");
  const [only, setOnly] = useState<"all" | "measured" | "NOT EVALUATED" | "targets">("all");
  return (
    <section>
      <h1>Benchmarks</h1>
      <p className="lede">The benchmark report committed with the code. It was recorded once, on one machine, and this page does not rerun it. It is not a readiness assessment and not a measurement of any real estate.</p>
      <Async state={report} label="benchmark report">
        {(data) => {
          if (!data.available) {
            return <Empty>No recorded report to show: {data.reason}. No figures are displayed. It is produced with <code>{data.regenerate_with}</code>.</Empty>;
          }
          const summary = data.summary as unknown as Summary;
          const env = (data.environment ?? {}) as { commit?: string; platform?: string; cpus?: number | null; python?: string };
          const streams = [...new Set(data.results.map((r) => r.workstream))].sort();
          const rows = data.results.filter((r) => (workstream === "all" || r.workstream === workstream)
            && (only === "all" || (only === "targets" ? r.target !== null : r.status === only)));
          return (
            <>
              <div className="panel" data-testid="benchmark-summary">
                <h2>What was recorded</h2>
                <KeyValues rows={[
                  ["Results", `${summary.results}: ${summary.by_status["measured"] ?? 0} measured, ${summary.by_status["NOT EVALUATED"] ?? 0} not evaluated, ${summary.by_status["blocked"] ?? 0} blocked`],
                  ["Kind of data behind the measured values", `synthetic ${summary.by_classification["synthetic"] ?? 0}, lab ${summary.by_classification["lab"] ?? 0}, production ${summary.by_classification["production"] ?? 0}`],
                  ["Targets from the brief", `${summary.targets}: ${summary.targets_passed} passed, ${summary.targets_not_evaluated} NOT EVALUATED`],
                  ["Recorded at commit", env.commit ? env.commit.slice(0, 7) : "not recorded"],
                  ["Machine", `${env.platform ?? "not recorded"}; ${env.cpus ?? "?"} CPUs; Python ${env.python ?? "?"}`],
                ]} />
                {data.notes.map((n) => <Note key={n} kind="warn">{n}</Note>)}
              </div>
              <div className="panel" data-testid="benchmark-results">
                <p>
                  <label>Workstream <select aria-label="Workstream" value={workstream} onChange={(e) => setWorkstream(e.target.value)}>
                    <option value="all">all</option>
                    {streams.map((w) => <option key={w} value={w}>{w}</option>)}
                  </select></label>{" "}
                  <label>Show <select aria-label="Show results" value={only} onChange={(e) => setOnly(e.target.value as typeof only)}>
                    <option value="all">every result</option>
                    <option value="measured">measured only</option>
                    <option value="NOT EVALUATED">not evaluated only</option>
                    <option value="targets">results with a target</option>
                  </select></label>
                </p>
                <DataTable<Row> caption={`Results (${rows.length} of ${data.results.length})`} rows={rows} rowKey={(r) => r.id} empty="No result matches this filter."
                  columns={[
                    { header: "Metric", primary: true, cell: (r) => <><strong>{r.metric}</strong><div className="muted">{r.workstream} · {r.id}</div></> },
                    { header: "Value", cell: (r) => (r.status !== "measured" ? <strong>{r.status}</strong>
                      : <>{figure(r)}{r.interval_95 ? <div className="muted">95% interval {Number(r.interval_95[0].toPrecision(3))} to {Number(r.interval_95[1].toPrecision(3))}, over generated cases</div> : null}</>) },
                    { header: "Data", cell: (r) => (r.classification === "none" ? "none" : r.classification) },
                    { header: "Target", cell: (r) => (r.target === null ? "none set" : <>{r.target}<div><strong>{r.verdict}</strong></div></>) },
                    { header: "Scope and caveat", cell: (r) => <>{r.scope}<div className="muted">{r.needed ?? r.uncertainty}</div></> },
                  ]} />
                <Note>A measured value here says how the code behaved on generated data on one machine. A target reads NOT EVALUATED until measured or independent data exists for it; a synthetic value is never scored against a target.</Note>
              </div>
            </>
          );
        }}
      </Async>
    </section>
  );
}
