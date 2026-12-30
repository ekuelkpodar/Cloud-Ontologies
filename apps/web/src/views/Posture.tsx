import { useState } from "react";
import { addPostureException, listPostureRecords, recordPosture, evaluatePosture, listExternalFindings } from "../api/endpoints";
import type { ProblemBody } from "../api/client";
import type { PostureEvaluation } from "../api/generated";
import { Async, Empty, Note } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { ProblemBanner } from "../components/ProblemBanner";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { usePermission, useSession } from "../session";

type Result = PostureEvaluation["results"][number];
const ORDER = ["fail", "stale", "unknown", "pass"] as const;
const MEANING: Record<string, string> = {
  fail: "the recorded fact breaks the rule",
  stale: "a fact is recorded, but it is too old to rely on",
  unknown: "the fact the rule needs is not recorded",
  pass: "the recorded fact satisfies the rule",
};

export function PostureView() {
  const { scopeKey, times, clock } = useSession();
  const may = usePermission("findings.read");
  const evaluation = useAsync(may ? () => evaluatePosture(times) : null, [scopeKey, may]);
  const imported = useAsync(may ? () => listExternalFindings() : null, [scopeKey, may]);
  const mayAccept = usePermission("findings.triage");
  const [target, setTarget] = useState("");
  const [owner, setOwner] = useState("");
  const [why, setWhy] = useState("");
  const [days, setDays] = useState(30);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function accept() {
    if (!clock.data) return;
    const [ruleId, resourceId] = target.split("|");
    setBusy(true);
    setProblem(null);
    try {
      const until = new Date(Date.parse(clock.data.now) + days * 86_400_000).toISOString();
      await addPostureException(ruleId, resourceId, owner.trim(), why.trim(), until);
      setDone(`Exception recorded until ${fmtTime(until)}. The answer is still a failure; it is now shown as accepted by ${owner.trim()}.`);
      setTarget("");
      setWhy("");
      evaluation.reload();
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }
  if (may === false) {
    return (
      <section>
        <h1>Security posture</h1>
        <Note kind="warn">This identity may not read posture answers or findings (permission findings.read). The operator, auditor and security-analyst roles hold it. Nothing was requested.</Note>
      </section>
    );
  }
  return (
    <section>
      <h1>Security posture</h1>
      <p className="lede">Rule answers on facts already recorded for this tenant. Nothing is scanned or probed. An unknown or stale answer is not a pass.</p>
      <Async state={evaluation} label="posture evaluation">
        {(d) => {
          const totals = d.summary.totals as Record<string, number>;
          return (
            <>
              <div className="panel" data-testid="posture-summary">
                <h2>Answers ({d.total})</h2>
                <ul>
                  {ORDER.map((s) => (
                    <li key={s}><strong>{totals[s] ?? 0} {s}</strong> — {MEANING[s]}</li>
                  ))}
                </ul>
                <Note kind="warn">{d.summary.note}</Note>
                <p className="muted">Rule pack {String(d.pack.id ?? "")} version {String(d.pack.version ?? "")}. Control mappings: {String(d.pack.control_mappings ?? "none")}.</p>
              </div>
              {d.coverage_gaps.length > 0 ? (
                <div className="panel" data-testid="posture-gaps">
                  <h2>Sources that did not read everything ({d.coverage_gaps.length})</h2>
                  <ul>
                    {d.coverage_gaps.map((g, i) => {
                      const gap = g as Record<string, unknown>;
                      return <li key={i}><strong>{String(gap.native_kind ?? "all kinds")}</strong> from {String(gap.source ?? "an unnamed source")}: {String(gap.status ?? "")} — {String(gap.meaning ?? "")}</li>;
                    })}
                  </ul>
                </div>
              ) : null}
              <div className="panel" data-testid="posture-results">
                <DataTable<Result> caption={`Results, failures first (${d.results.length} of ${d.total})`} rows={d.results} rowKey={(r) => r.rule_id + r.resource_id}
                  empty="No rule applies to any recorded resource."
                  columns={[
                    { header: "Answer", primary: true, cell: (r) => <strong>{r.status}</strong> },
                    { header: "Rule", cell: (r) => r.rule_id },
                    { header: "Resource", cell: (r) => <>{r.label} <span className="muted">({r.class})</span></> },
                    { header: "Why", cell: (r) => r.reason },
                    { header: "Priority", cell: (r) => (r.priority === null ? <span className="muted">none</span> : r.priority.toFixed(1)) },
                    { header: "Suggested remediation", cell: (r) => r.remediation_suggestion ?? <span className="muted">none</span> },
                    { header: "Accepted exception", cell: (r) => (r.exception ? `until ${fmtTime(String(r.exception.expires_at ?? ""))}, owner ${String(r.exception.owner ?? "")}` : <span className="muted">none</span>) },
                  ]} />
                <p className="muted">A suggestion is text for a person. It is not a proposal and authorizes nothing.</p>
              </div>
              {mayAccept ? (
                <fieldset className="panel" data-testid="posture-exception-form">
                  <legend>Accept a failure for a limited time</legend>
                  <label>Failure{" "}
                    <select aria-label="Failure to accept" value={target} onChange={(e) => setTarget(e.target.value)}>
                      <option value="">choose a failing answer…</option>
                      {d.results.filter((r) => r.status === "fail" && !r.exception).map((r) => (
                        <option key={r.rule_id + r.resource_id} value={`${r.rule_id}|${r.resource_id}`}>{r.rule_id} on {r.label}</option>
                      ))}
                    </select>
                  </label>{" "}
                  <label>Owner <input type="text" aria-label="Exception owner" value={owner} maxLength={120} onChange={(e) => setOwner(e.target.value)} /></label>{" "}
                  <label>For{" "}
                    <select aria-label="Exception length" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                      {[30, 90, 180].map((n) => <option key={n} value={n}>{n} days</option>)}
                    </select>
                  </label>
                  <div><label>Justification <input type="text" aria-label="Exception justification" value={why} maxLength={500} size={60} onChange={(e) => setWhy(e.target.value)} /></label></div>
                  <button type="button" className="btn primary" disabled={busy || !target || !owner.trim() || !why.trim()} onClick={accept}>{busy ? "Recording…" : "Record exception"}</button>
                  <p className="muted">An exception does not turn a failure into a pass. It records who accepted it, why and until when, for at most 180 days; after that the failure is shown without it again.</p>
                </fieldset>
              ) : null}
              <p className="status" role="status" aria-live="polite">{done ?? ""}</p>
              {problem ? <ProblemBanner problem={problem} context="The exception was refused" /> : null}
            </>
          );
        }}
      </Async>
      {may ? <History mayRecord={mayAccept === true} /> : null}
      <h2>Findings imported from other systems</h2>
      <Async state={imported} label="imported findings">
        {(d) => (d.items.length === 0 ? <Empty>No finding has been imported for this tenant.</Empty> : (
          <div className="panel" data-testid="external-findings">
            <DataTable<(typeof d.items)[number]> caption={`Imported findings (${d.total})`} rows={d.items} rowKey={(r) => r.source_system + r.finding_ref}
              empty="No finding has been imported."
              columns={[
                { header: "Severity", primary: true, cell: (r) => <strong>{r.severity}</strong> },
                { header: "Title", cell: (r) => r.title },
                { header: "Source", cell: (r) => r.source_system },
                { header: "State at the source", cell: (r) => r.status },
                { header: "Observed", cell: (r) => fmtTime(r.observed_at) },
                { header: "Origin", cell: (r) => r.origin },
              ]} />
          </div>
        ))}
      </Async>
    </section>
  );
}

function History({ mayRecord }: { mayRecord: boolean }) {
  const { scopeKey, times } = useSession();
  const records = useAsync(() => listPostureRecords(), [scopeKey]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function keep() {
    setBusy(true);
    setProblem(null);
    try {
      const made = await recordPosture(times);
      setDone(made.repeated ? "These answers for this time were already kept; no new record was made." : `Kept ${made.answers_recorded} answers as they are now.`);
      records.reload();
    } catch (e) {
      setDone(null);
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel" data-testid="posture-history">
      <h2>Kept evaluations</h2>
      <p className="muted">Keeping an evaluation stores every answer as it is now, so that the next one can say what changed. A kept evaluation is a record of rule answers at one time, not a compliance statement.</p>
      {mayRecord ? <p><button type="button" className="btn" disabled={busy} onClick={keep}>{busy ? "Keeping…" : "Keep this evaluation"}</button></p>
        : <p className="muted">Keeping an evaluation needs the triage permission.</p>}
      <p className="status" role="status" aria-live="polite">{done ?? ""}</p>
      {problem ? <ProblemBanner problem={problem} context="The evaluation was not kept" /> : null}
      <Async state={records} label="kept evaluations">
        {(d) => (d.items.length === 0 ? <Empty>No evaluation has been kept, so there is no earlier one to compare with.</Empty> : (
          <DataTable<(typeof d.items)[number]> caption={`Kept evaluations (${d.total}), newest first`} rows={d.items} rowKey={(r) => r.evaluation_id} empty="None."
            columns={[
              { header: "Kept", primary: true, cell: (r) => <>{fmtTime(r.recorded_at)}<div className="muted">by {r.recorded_by}</div></> },
              { header: "Graph as of", cell: (r) => fmtTime(r.valid_at) },
              { header: "Answers", cell: (r) => `${r.totals.fail} fail, ${r.totals.pass} pass, ${r.totals.unknown} unknown, ${r.totals.stale} stale` },
              { header: "Since the one before", cell: (r) => {
                const s = r.since_previous;
                if (!s.comparable) return <span className="muted">not compared: {s.reason}</span>;
                if (s.unchanged) return "no answer changed";
                const c = s.counts ?? {};
                return `${c.new_failures ?? 0} new failures, ${c.resolved ?? 0} resolved, ${c.no_longer_evaluated ?? 0} no longer evaluated (not a pass), ${c.no_longer_decided ?? 0} no longer decided`;
              } },
            ]} />
        ))}
      </Async>
    </div>
  );
}
