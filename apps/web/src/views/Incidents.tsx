import { useState } from "react";
import { getRunbooks, listIncidents, listStructuralFindings, scanStructure, triageFinding } from "../api/endpoints";
import type { ProblemBody } from "../api/client";
import type { RunbookCatalog, StructuralFinding } from "../api/generated";
import { Async, Empty, Note } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { ProblemBanner } from "../components/ProblemBanner";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { usePermission, useSession } from "../session";

type Runbook = RunbookCatalog["runbooks"][number];

export function IncidentsView() {
  const { scopeKey, times, clock } = useSession();
  const mayRead = usePermission("findings.read");
  const mayRecord = usePermission("findings.triage");
  const findings = useAsync(mayRead ? () => listStructuralFindings() : null, [scopeKey, mayRead]);
  const incidents = useAsync(() => listIncidents(), [scopeKey]);
  const runbooks = useAsync(() => getRunbooks(), [scopeKey]);
  const marks = (clock.data?.timeline_marks ?? []).filter((m) => !clock.data || m < clock.data.now).reverse();   // newest first
  const hourEarlier = clock.data ? new Date(Date.parse(clock.data.now) - 3600_000).toISOString() : "";
  const [baseline, setBaseline] = useState("");
  // default: the latest recorded time at least an hour back, so that a comparison spans a meaningful interval
  const chosen = baseline || marks.find((m) => m <= hourEarlier) || marks[marks.length - 1] || "";
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [last, setLast] = useState<string | null>(null);

  async function scan() {
    setBusy(true);
    setProblem(null);
    try {
      const out = await scanStructure(chosen, times);
      setLast(`Compared the graph at ${fmtTime(out.baseline_valid_at)} with ${fmtTime(out.valid_at)}: ${out.findings.length} finding${out.findings.length === 1 ? "" : "s"}.`);
      findings.reload();
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  async function triage(id: string, state: "acknowledged" | "open") {
    setBusy(true);
    setProblem(null);
    try {
      await triageFinding(id, state);
      setLast(state === "acknowledged" ? "Finding acknowledged. Acknowledging records that a person has seen it; it changes nothing else." : "Finding reopened.");
      findings.reload();
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h1>Incidents and drift</h1>
      <p className="lede">Structural changes found between two recorded times, incidents reported for this tenant, and the runbook catalog. Everything here is advice: nothing on this page changes a system.</p>

      <h2>Structural findings</h2>
      <div className="panel">
        <label>Compare the current graph with{" "}
          <select value={chosen} onChange={(e) => setBaseline(e.target.value)} disabled={marks.length === 0}>
            {marks.length === 0 ? <option value="">no earlier time is recorded</option> : marks.map((m) => <option key={m} value={m}>{fmtTime(m)}</option>)}
          </select>
        </label>{" "}
        <button type="button" className="btn primary" onClick={scan} disabled={busy || !chosen || !mayRecord}>{busy ? "Comparing…" : "Compare and record findings"}</button>
        <p className="status" role="status" aria-live="polite">{last ?? ""}</p>
        {problem ? <ProblemBanner problem={problem} context="The request was refused" /> : null}
        <p className="muted">Recording findings needs the operator or security-analyst role. A finding is neither a root cause nor an authorization to change anything.</p>
      </div>
      {mayRead === false ? <Note kind="warn">This identity may not read structural findings (permission findings.read). Nothing was requested.</Note> : null}
      <Async state={findings} label="structural findings">
        {(d) => (d.items.length === 0 ? <Empty>No structural finding is recorded. Compare two times to look for changes.</Empty> : (
          <div className="panel" data-testid="structural-findings">
            <DataTable<StructuralFinding> caption={`Recorded findings (${d.total})`} rows={d.items} rowKey={(r) => r.finding_id} empty="No finding."
              columns={[
                { header: "Severity", primary: true, cell: (r) => <strong>{r.severity}</strong> },
                { header: "Kind", cell: (r) => r.detector },
                { header: "What changed", cell: (r) => String(r.finding.what ?? r.subject) },
                { header: "Confidence", cell: (r) => r.confidence.toFixed(2) },
                { header: "State", cell: (r) => r.state + (r.suppressed_by ? " (suppressed)" : "") },
                { header: "Seen", cell: (r) => `${r.occurrences}×, last ${fmtTime(r.last_seen)}` },
                { header: "Triage", cell: (r) => (!mayRecord ? <span className="muted">needs the triage permission</span> : (
                  <button type="button" className="btn" disabled={busy} onClick={() => triage(r.finding_id, r.state === "open" ? "acknowledged" : "open")}
                    aria-label={`${r.state === "open" ? "Acknowledge" : "Reopen"} the ${r.detector} finding`}>{r.state === "open" ? "Acknowledge" : "Reopen"}</button>
                )) },
              ]} />
            {d.limitations.map((line) => <Note key={line}>{line}</Note>)}
          </div>
        ))}
      </Async>

      <h2>Incidents</h2>
      <Async state={incidents} label="incidents">
        {(d) => (d.items.length === 0 ? <Empty>No incident has been reported for this tenant. Incidents are reported through the API (POST /v1/incidents); this page has no form for it yet.</Empty> : (
          <div className="panel" data-testid="incidents">
            <DataTable<(typeof d.items)[number]> caption={`Reported incidents (${d.total})`} rows={d.items} rowKey={(r) => r.incident_id} empty="No incident."
              columns={[
                { header: "Outcome", primary: true, cell: (r) => <strong>{r.outcome}</strong> },
                { header: "Service", cell: (r) => r.service_id },
                { header: "Started", cell: (r) => fmtTime(r.started_at) },
                { header: "Reported", cell: (r) => fmtTime(r.created_at) },
              ]} />
          </div>
        ))}
      </Async>

      <h2>Runbook catalog</h2>
      <Async state={runbooks} label="runbook catalog">
        {(d) => (
          <div className="panel" data-testid="runbooks">
            <Note kind="warn">{d.note}</Note>
            <DataTable<Runbook> caption={`Runbooks, catalog version ${d.version} (${d.runbooks.length})`} rows={d.runbooks} rowKey={(r) => r.id} empty="The catalog is empty."
              columns={[
                { header: "Runbook", primary: true, cell: (r) => r.title },
                { header: "Risk", cell: (r) => r.risk_class },
                { header: "Approval", cell: (r) => r.approval_class },
                { header: "Verification", cell: (r) => r.verification.join("; ") },
                { header: "Rollback", cell: (r) => r.rollback },
                { header: "Execution path", cell: (r) => (r.execution.connected ? <strong>governed proposal flow (simulated)</strong> : "none: described for a person") },
              ]} />
            <h3>Never automated</h3>
            <ul>{d.never_automated.map((x) => <li key={x}>{x}</li>)}</ul>
          </div>
        )}
      </Async>
    </section>
  );
}
