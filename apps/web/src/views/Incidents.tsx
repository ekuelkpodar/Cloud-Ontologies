import { useState } from "react";
import { addSuppression, getRunbooks, listIncidents, listResources, listStructuralFindings, listSuppressions, rateFinding, reportIncident, scanStructure, triageFinding } from "../api/endpoints";
import type { ProblemBody } from "../api/client";
import type { Incident, RunbookCatalog, StructuralFinding } from "../api/generated";
import { Async, Empty, Note } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { ProblemBanner } from "../components/ProblemBanner";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { usePermission, useSession } from "../session";

type Runbook = RunbookCatalog["runbooks"][number];
const SYMPTOMS = ["latency", "errors", "unavailable", "queue_backlog", "saturation"];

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
  // up to eight recorded times before the baseline, oldest first: without them a change that builds up over several steps is not seen
  const earlier = marks.filter((m) => m < chosen).slice(0, 8).reverse();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [last, setLast] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const mayReport = usePermission("changes.propose");
  const services = useAsync(mayReport ? () => listResources({ type: "Microservice" }, times, 200, 0) : null, [scopeKey, mayReport]);
  const everything = useAsync(mayRead ? () => listResources({}, times, 200, 0) : null, [scopeKey, mayRead]);
  // a subject is a resource id, or several joined; every id in it is shown by its label and class, the rest as recorded
  const subjectName = (subject: string) => subject.replace(/r_[a-z0-9]+/g, (id) => {
    const found = (everything.data?.items ?? []).find((r) => r.id === id);
    return found ? `${found.label} (${found.class})` : id;
  });
  const [service, setService] = useState("");
  const [symptoms, setSymptoms] = useState<string[]>([]);
  const [reported, setReported] = useState<{ scope: string; incident: Incident } | null>(null);

  async function report() {
    if (!clock.data) return;
    setBusy(true);
    setProblem(null);
    try {
      const incident = await reportIncident(service, times.valid_at ?? clock.data.now, symptoms, chosen || null);
      setReported({ scope: scopeKey, incident });
      setLast(`Incident recorded. Outcome: ${incident.outcome}.`);
      incidents.reload();
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  async function rate(id: string, state: string, feedback: "useful" | "not_useful") {
    setBusy(true);
    setProblem(null);
    try {
      await rateFinding(id, state, feedback);
      setLast(`Recorded that the finding was ${feedback === "useful" ? "useful" : "not useful"}. A rating is an opinion kept with the finding; it changes no detection.`);
      findings.reload();
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  async function scan() {
    setBusy(true);
    setProblem(null);
    try {
      const out = await scanStructure(chosen, times, earlier);
      setLast(`Compared the graph at ${fmtTime(out.baseline_valid_at)} with ${fmtTime(out.valid_at)}, with ${earlier.length} earlier recorded time${earlier.length === 1 ? "" : "s"} as history: `
        + `${out.findings.length} finding${out.findings.length === 1 ? "" : "s"}.`);
      findings.reload();
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  async function triage(id: string, state: "acknowledged" | "dismissed" | "open") {
    setBusy(true);
    setProblem(null);
    try {
      await triageFinding(id, state, state === "dismissed" ? reason.trim() : undefined);
      if (state === "dismissed") setReason("");
      setLast(state === "acknowledged" ? "Finding acknowledged. Acknowledging records that a person has seen it; it changes nothing else."
        : state === "dismissed" ? "Finding dismissed. It stays in the record as dismissed and can be reopened; dismissing is not a statement that the change was safe." : "Finding reopened.");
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
        <p className="muted">{earlier.length} earlier recorded time{earlier.length === 1 ? " is" : "s are"} sent as history. A change that builds up more slowly than that history covers is not reported.</p>
        <p className="muted">Recording findings needs the operator or security-analyst role. A finding is neither a root cause nor an authorization to change anything.</p>
      </div>
      {mayRead === false ? <Note kind="warn">This identity may not read structural findings (permission findings.read). Nothing was requested.</Note> : null}
      <Async state={findings} label="structural findings">
        {(d) => (d.items.length === 0 ? <Empty>No structural finding is recorded. Compare two times to look for changes.</Empty> : (
          <>
          <div className="panel" data-testid="structural-findings">
            {mayRecord ? <p><label>Reason for dismissing <input type="text" aria-label="Reason for dismissing" value={reason} maxLength={500} size={50} onChange={(e) => setReason(e.target.value)} /></label>{" "}
              <span className="muted">A finding can be dismissed only with a reason, which is kept with it.</span></p> : null}
            <DataTable<StructuralFinding> caption={`Recorded findings (${d.total})`} rows={d.items} rowKey={(r) => r.finding_id} empty="No finding."
              columns={[
                { header: "Severity", primary: true, cell: (r) => <strong>{r.severity}</strong> },
                { header: "Kind", cell: (r) => r.detector },
                { header: "What changed", cell: (r) => String(r.finding.what ?? r.subject) },
                { header: "Confidence", cell: (r) => r.confidence.toFixed(2) },
                { header: "State", cell: (r) => r.state + (r.suppressed_by ? " (suppressed)" : "") },
                { header: "Seen", cell: (r) => `${r.occurrences}×, last ${fmtTime(r.last_seen)}` },
                { header: "Triage", cell: (r) => (!mayRecord ? <span className="muted">needs the triage permission</span> : (
                  <>
                  <button type="button" className="btn" disabled={busy} onClick={() => triage(r.finding_id, r.state === "open" ? "acknowledged" : "open")}
                    aria-label={`${r.state === "open" ? "Acknowledge" : "Reopen"} the ${r.detector} finding`}>{r.state === "open" ? "Acknowledge" : "Reopen"}</button>{" "}
                  {r.state === "open" ? <button type="button" className="btn" onClick={() => triage(r.finding_id, "dismissed")} aria-label={`Dismiss the ${r.detector} finding`}
                    disabled={busy || !reason.trim()} title={reason.trim() ? undefined : "Give a reason for dismissing first"}>Dismiss</button> : null}
                  <div>{r.feedback ? <span className="muted">rated {r.feedback === "useful" ? "useful" : "not useful"} </span> : null}
                    <button type="button" className="btn" disabled={busy || r.feedback === "useful"} onClick={() => rate(r.finding_id, r.state, "useful")} aria-label={`Rate the ${r.detector} finding useful`}>Useful</button>{" "}
                    <button type="button" className="btn" disabled={busy || r.feedback === "not_useful"} onClick={() => rate(r.finding_id, r.state, "not_useful")} aria-label={`Rate the ${r.detector} finding not useful`}>Not useful</button></div>
                  </>
                )) },
              ]} />
            {d.limitations.map((line) => <Note key={line}>{line}</Note>)}
          </div>
          <Feedback summary={d.feedback as unknown as FeedbackSummary} />
          </>
        ))}
      </Async>
      {mayRead ? <Suppressions detectors={[...new Set((findings.data?.items ?? []).map((f) => f.detector))].sort()}
        subjects={(findings.data?.items ?? []).map((f) => ({ detector: f.detector, subject: f.subject }))} name={subjectName} mayRecord={mayRecord === true} onChange={() => findings.reload()} /> : null}

      <h2>Incidents</h2>
      {mayReport ? (
        <fieldset className="panel" data-testid="incident-form">
          <legend>Report an incident</legend>
          <label>Service{" "}
            <select value={service} onChange={(e) => setService(e.target.value)}>
              <option value="">choose a service…</option>
              {(services.data?.items ?? []).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </label>
          <div role="group" aria-label="Symptoms">
            {SYMPTOMS.map((s) => (
              <label key={s} style={{ marginRight: "1rem" }}>
                <input type="checkbox" checked={symptoms.includes(s)} onChange={(e) => setSymptoms(e.target.checked ? [...symptoms, s] : symptoms.filter((x) => x !== s))} /> {s.replace("_", " ")}
              </label>
            ))}
          </div>
          <button type="button" className="btn primary" disabled={busy || !service || symptoms.length === 0} onClick={report}>{busy ? "Recording…" : "Record and get advice"}</button>
          <p className="muted">Symptoms are chosen from a fixed list; free text is not accepted. Recording an incident stores it with ranked hypotheses and one of: a runbook, an escalation, a review or an abstention. It starts nothing.</p>
        </fieldset>
      ) : <Note>Reporting an incident needs the operator role.</Note>}
      {reported && reported.scope === scopeKey ? (
        <div className="panel" data-testid="incident-advice">
          <h3>Advice for the incident just recorded: {reported.incident.outcome}</h3>
          <p>{reported.incident.recommendation.reason}</p>
          {reported.incident.runbook_id ? <p>Runbook: <strong>{reported.incident.runbook_id}</strong>. A runbook named here is not an authorization.</p> : <p>No runbook is recommended.</p>}
          <ul>
            {(reported.incident.correlation.hypotheses as { kind: string; share: number; evidence: unknown[] }[]).map((h) => (
              <li key={h.kind}>{h.kind.replace(/_/g, " ")}: share {h.share.toFixed(2)}, from {h.evidence.length} record{h.evidence.length === 1 ? "" : "s"}</li>
            ))}
          </ul>
          {(reported.incident.correlation.shared_dependencies?.items ?? []).map((d) => (
            <p key={d.resource} data-testid="shared-dependency">
              {d.others_relying_count === 0 ? <>Nothing else recorded relies on <code>{d.resource}</code>.</>
                : <>{d.others_relying_count} other resource{d.others_relying_count === 1 ? "" : "s"} can reach <code>{d.resource}</code>, which is recorded as unhealthy
                  {d.their_owners.length ? <>; their owners: {d.their_owners.join(", ")}</> : null}.</>}
            </p>
          ))}
          {(reported.incident.correlation.shared_dependencies?.items ?? []).length > 0
            ? <p className="muted">{reported.incident.correlation.shared_dependencies?.note}</p> : null}
          {reported.incident.correlation.uncertainty.map((u) => <Note key={u}>{u}</Note>)}
        </div>
      ) : null}
      <Async state={incidents} label="incidents">
        {(d) => (d.items.length === 0 ? <Empty>No incident has been reported for this tenant. </Empty> : (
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


function Suppressions({ detectors, subjects, name, mayRecord, onChange }: { detectors: string[]; subjects: { detector: string; subject: string }[]; name: (id: string) => string;
  mayRecord: boolean; onChange: () => void }) {
  const { scopeKey, clock } = useSession();
  const list = useAsync(() => listSuppressions(), [scopeKey]);
  const [detector, setDetector] = useState("");
  const [days, setDays] = useState(7);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const kind = detector || detectors[0] || "";
  const [subject, setSubject] = useState("*");
  const choices = [...new Set(subjects.filter((x) => x.detector === kind).map((x) => x.subject))].sort();
  const about = choices.includes(subject) ? subject : "*";                       // a subject of another kind never carries over

  async function add() {
    if (!clock.data || !kind) return;
    setBusy(true);
    setProblem(null);
    try {
      const until = new Date(Date.parse(clock.data.now) + days * 86_400_000).toISOString();
      const made = await addSuppression(kind, why.trim(), until, about);
      setDone(`Findings of kind ${made.detector}${made.subject === "*" ? "" : ` about ${name(made.subject)}`} are marked suppressed until ${fmtTime(made.expires_at)}. They are still recorded and still listed here.`);
      setWhy("");
      list.reload();
      onChange();
    } catch (e) {
      setDone(null);
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel" data-testid="suppressions">
      <h2>Suppressions</h2>
      <p className="muted">A suppression marks one kind of finding as expected for a limited time, at most 90 days. It deletes nothing and stops no detection; it is not a statement that the changes are safe.</p>
      <Async state={list} label="suppressions">
        {(d) => (d.items.length === 0 ? <Empty>No suppression is recorded.</Empty> : (
          <DataTable caption={`Recorded suppressions (${d.total})`} rows={d.items} rowKey={(r) => r.suppression_id} empty="No suppression."
            columns={[
              { header: "Kind", primary: true, cell: (r) => r.detector },
              { header: "Applies to", cell: (r) => (r.subject === "*" ? "every subject" : name(r.subject)) },
              { header: "Reason", cell: (r) => r.reason },
              { header: "By", cell: (r) => r.created_by },
              { header: "Until", cell: (r) => `${fmtTime(r.expires_at)}${r.active ? "" : " (ended)"}` },
            ]} />
        ))}
      </Async>
      {!mayRecord ? <p className="muted">Recording a suppression needs the triage permission.</p> : detectors.length === 0 ? <p className="muted">A suppression names a kind of finding; none is recorded yet.</p> : (
        <p>
          <label>Kind <select aria-label="Kind to suppress" value={kind} onChange={(e) => setDetector(e.target.value)}>{detectors.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>{" "}
          <label>About <select aria-label="Subject to suppress" value={about} onChange={(e) => setSubject(e.target.value)}>
            <option value="*">every subject</option>{choices.map((x) => <option key={x} value={x}>{name(x)}</option>)}</select></label>{" "}
          <label>For <select aria-label="Suppression length" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90].map((n) => <option key={n} value={n}>{n} days</option>)}</select></label>{" "}
          <label>Reason <input type="text" aria-label="Suppression reason" value={why} maxLength={500} size={40} onChange={(e) => setWhy(e.target.value)} /></label>{" "}
          <button type="button" className="btn" disabled={busy || !why.trim()} onClick={add}>{about === "*" ? "Suppress this kind" : "Suppress for this subject"}</button>
        </p>
      )}
      <p className="status" role="status" aria-live="polite">{done ?? ""}</p>
      {problem ? <ProblemBanner problem={problem} context="The suppression was refused" /> : null}
    </div>
  );
}

interface FeedbackSummary { min_rated_to_read: number; note: string;
  detectors: Record<string, { findings: number; rated: number; useful: number; not_useful: number; useful_share_of_rated: number | null; useful_interval_95: [number, number] | null; enough_to_read: boolean }> }

function Feedback({ summary }: { summary: FeedbackSummary }) {
  const rows = Object.entries(summary.detectors).map(([detector, d]) => ({ detector, ...d })).sort((a, b) => a.detector.localeCompare(b.detector));
  const pct = (x: number) => `${Math.round(x * 100)}%`;
  return (
    <div className="panel" data-testid="finding-feedback">
      <h2>What analysts said about each kind of finding</h2>
      <DataTable<(typeof rows)[number]> caption="Ratings recorded at triage" rows={rows} rowKey={(r) => r.detector} empty="No finding is recorded."
        columns={[
          { header: "Kind", primary: true, cell: (r) => r.detector },
          { header: "Findings", cell: (r) => String(r.findings) },
          { header: "Rated", cell: (r) => `${r.rated} (${r.useful} useful, ${r.not_useful} not)` },
          { header: "Useful, of those rated", cell: (r) => (r.useful_share_of_rated == null || !r.useful_interval_95 ? "not rated yet"
            : <>{pct(r.useful_share_of_rated)} <span className="muted">(95% interval {pct(r.useful_interval_95[0])} to {pct(r.useful_interval_95[1])})</span>
              {r.enough_to_read ? null : <div className="muted">too few to read: fewer than {summary.min_rated_to_read} rated</div>}</>) },
        ]} />
      <p className="muted">{summary.note}</p>
    </div>
  );
}
