import { useState } from "react";
import type { ProblemBody } from "../api/client";
import { decideConflict, getDrift, getQuality } from "../api/endpoints";
import type { Conflict, MapperCoverage } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { StatusBadge } from "../components/Badges";
import { DataTable, KeyValues } from "../components/DataTable";
import { ClaimButton, ResourceButton } from "../components/Inspector";
import { fmtAge, fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

function CoverageMatrix({ rows }: { rows: MapperCoverage[] }) {
  const providers = Array.from(new Set(rows.map((r) => r.provider))).sort();
  const families = Array.from(new Set(rows.map((r) => r.family))).sort();
  if (rows.length === 0) return <p className="empty">No mapper is registered.</p>;
  return (
    <div className="table-wrap" role="region" aria-label="Mapper coverage by provider and family" tabIndex={0}>
      <table className="table matrix">
        <caption className="sr-only">Mapper coverage: resource family by provider. Each cell lists the native kind and the mapper status.</caption>
        <thead>
          <tr>
            <th scope="col">Family</th>
            {providers.map((p) => <th key={p} scope="col">{p}</th>)}
          </tr>
        </thead>
        <tbody>
          {families.map((f) => (
            <tr key={f}>
              <th scope="row">{f}</th>
              {providers.map((p) => {
                const cells = rows.filter((r) => r.family === f && r.provider === p);
                return (
                  <td key={p}>
                    {cells.length === 0 ? <span className="muted">no mapper</span> : cells.map((c) => (
                      <div key={c.native_kind} className="matrix-cell">
                        <code>{c.native_kind}</code> <StatusBadge value={c.status} />
                      </div>
                    ))}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Record a decision about one conflict (operators). Neither statement changes; the decision and its reason are kept. */
function ConflictDecision({ conflict, onDone }: { conflict: Conflict; onDone: () => void }) {
  const open = !conflict.resolution;
  const [choice, setChoice] = useState(open ? "both-valid" : "reopen");
  const [rationale, setRationale] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody>();
  const fieldId = `conflict-${conflict.id}`;
  const submit = () => {
    setBusy(true);
    setProblem(undefined);
    const body = choice === "prefer-a" ? { decision: "prefer" as const, preferred_assertion: conflict.assertion_a, rationale }
      : choice === "prefer-b" ? { decision: "prefer" as const, preferred_assertion: conflict.assertion_b, rationale }
        : { decision: choice as "both-valid" | "reopen", rationale };
    decideConflict(conflict.id, body).then(onDone).catch((e) => setProblem(toProblem(e))).finally(() => setBusy(false));
  };
  return (
    <form className="inline-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <label className="sr-only" htmlFor={`${fieldId}-d`}>Decision for conflict {conflict.id}</label>
      <select id={`${fieldId}-d`} value={choice} onChange={(e) => setChoice(e.target.value)}>
        {open ? (
          <>
            <option value="both-valid">Both valid</option>
            <option value="prefer-a">Prefer claim A</option>
            <option value="prefer-b">Prefer claim B</option>
          </>
        ) : <option value="reopen">Reopen</option>}
      </select>{" "}
      <label className="sr-only" htmlFor={`${fieldId}-r`}>Reason for the decision on conflict {conflict.id}</label>
      <input id={`${fieldId}-r`} type="text" maxLength={500} placeholder="Reason (required)" value={rationale} onChange={(e) => setRationale(e.target.value)} />{" "}
      <button type="submit" className="btn" disabled={busy || rationale.trim() === ""}>Record</button>
      {problem ? <span role="alert" className="field-error"> {problem.detail ?? problem.title}</span> : null}
    </form>
  );
}

export function QualityView() {
  const { token, times, scopeKey, me } = useSession();
  const canDecide = (me.data?.roles ?? []).includes("operator");
  const quality = useAsync(() => getQuality(), [token]);
  const drift = useAsync(() => getDrift(times), [token, scopeKey]);
  return (
    <section>
      <h1>Coverage and quality</h1>
      <p className="lede">What the sources covered, what was rejected or unmapped, and how fresh and consistent the stored evidence is. Computed at the server's “now”.</p>
      <Async state={quality} label="quality report">
        {(q) => {
          const incomplete = q.sources.filter((s) => s.status !== "complete");
          const stale = q.metric_freshness.filter((m) => m.stale);
          return (
            <>
              <Note kind="warn">
                Live connectors: <strong>{q.live_connectors.status}</strong>. {q.live_connectors.note}
              </Note>
              {q.name_reuse.length > 0 ? <Note kind="warn"><span data-testid="name-reuse">Reused names: {q.name_reuse.length} name(s) were taken by a different resource after the first one ended ({q.name_reuse.slice(0, 4).map((r) => `${r.name} (${r.native_kind})`).join("; ")}{q.name_reuse.length > 4 ? "; …" : ""}). They are kept as separate resources.</span></Note> : null}
              {q.stale_sources.length > 0 ? <Note kind="warn"><span data-testid="stale-sources">Stale sources: {q.stale_sources.length} source scan(s) last completed more than {Math.round(q.source_stale_after_seconds / 60)} minutes ago or never ({q.stale_sources.slice(0, 6).join("; ")}{q.stale_sources.length > 6 ? "; …" : ""}). What they report may no longer be true.</span></Note> : null}
              {incomplete.length > 0 ? <Note kind="warn">Partial picture: {incomplete.length} of {q.sources.length} source scans did not complete ({incomplete.map((s) => `${s.native_kind}: ${s.status}`).join("; ")}). Absence of a resource of those kinds is not evidence that none exists.</Note> : null}

              <div className="grid-2">
                <div className="panel">
                  <h2>Scan status summary</h2>
                  <ul className="reason-counts">
                    {Object.entries(q.source_summary).map(([status, n]) => (
                      <li key={status}>
                        <span className="count">{n}</span> <StatusBadge value={status} />
                      </li>
                    ))}
                  </ul>
                  <p className="muted">As of {fmtTime(q.as_of)}.</p>
                </div>
                <div className="panel">
                  <h2>Projection</h2>
                  <KeyValues rows={[
                    ["Projection", q.projection.projection],
                    ["Consistency", <StatusBadge key="c" value={q.projection.consistent ? "consistent" : "inconsistent"} />],
                    ["Lag (pending events)", String(q.projection.pending)],
                    ["Checkpoint / head", `${q.projection.checkpoint} / ${q.projection.head}`],
                    ["Oldest pending", fmtTime(q.projection.oldest_pending_created_at)],
                    ...Object.entries(q.counts).map(([k, v]) => [`Store: ${k.replace(/_/g, " ")}`, String(v)] as [string, string]),
                  ]} />
                </div>
              </div>

              <div className="panel" data-testid="model-validation">
                <h2>Model validation status</h2>
                <KeyValues rows={[
                  ["Simulation model", q.model_validation.twin.model_version],
                  ["Calibration", <strong key="cal" style={{ overflowWrap: "anywhere" }}>{q.model_validation.twin.calibration_status.replace(/-/g, ", ")}</strong>],
                  ["Calibration evidence", q.model_validation.twin.calibration_evidence],
                  ["Compared with a real system", q.model_validation.twin.validated_against_a_real_system ? "yes" : "no"],
                  ["Stated range", `${q.model_validation.twin.valid_arrival_rate_rps.join("–")} requests/s, ${q.model_validation.twin.valid_api_pods.join("–")} API pods`],
                ]} />
                {q.model_validation.forecast.available ? (
                  <>
                    <DataTable caption={`Demand forecast ${q.model_validation.forecast.model_revision}: untouched test window, ${q.model_validation.forecast.points} ${q.model_validation.forecast.origin ?? ""} points`}
                      rows={q.model_validation.forecast.horizons} rowKey={(h) => String(h.horizon_s)} empty="No horizon was evaluated."
                      columns={[
                        { header: "Horizon", cell: (h) => `${h.horizon_s / 60} min`, primary: true },
                        { header: "Model chosen on validation", cell: (h) => h.selected_on_validation ?? "—" },
                        { header: "Test error (WAPE)", cell: (h) => (h.test_wape === null ? "undefined" : h.test_wape.toFixed(3)) },
                        { header: "Last-value baseline", cell: (h) => (h.last_value_test_wape === null ? "undefined" : h.last_value_test_wape.toFixed(3)) },
                        { header: "Beats baseline", cell: (h) => (h.beats_last_value === null ? "—" : h.beats_last_value ? "yes" : "no") },
                        { header: "Interval coverage", cell: (h) => (h.interval_test_coverage === null || h.interval_nominal === null ? "—" : `${(h.interval_test_coverage * 100).toFixed(0)}% (nominal ${(h.interval_nominal * 100).toFixed(0)}%)`) },
                      ]} />
                    <p className="muted">Tree model: {q.model_validation.forecast.tree_model.trained ? "trained" : `not trained — ${q.model_validation.forecast.tree_model.reason}`}.</p>
                  </>
                ) : <Empty>Forecast not evaluated: {q.model_validation.forecast.reason}.</Empty>}
                <Note>{q.model_validation.note}</Note>
              </div>

              <div className="panel">
                <h2>Connector / source scans</h2>
                <DataTable caption="Source scans" hideCaption rows={[...incomplete, ...q.sources.filter((s) => s.status === "complete")]} rowKey={(s) => s.source + s.scope + s.native_kind + s.scan_id} empty="No scan is recorded."
                  columns={[
                    { header: "Native kind", cell: (s) => s.native_kind, primary: true },
                    { header: "Status", cell: (s) => <StatusBadge value={s.status} /> },
                    { header: "Source", cell: (s) => s.source },
                    { header: "Scope", cell: (s) => s.scope },
                    { header: "Records", cell: (s) => s.records ?? "—" },
                    { header: "Last complete", cell: (s) => fmtTime(s.last_complete_at) },
                    { header: "Age", cell: (s) => (s.age_seconds === null ? "never completed" : `${Math.round(s.age_seconds / 60)} min`) + (s.stale ? " · stale" : "") },
                    { header: "Detail", cell: (s) => s.detail ?? "—" },
                  ]} />
              </div>

              <div className="grid-2">
                <div className="panel">
                  <h2>Unmapped kinds</h2>
                  <DataTable caption="Unmapped kinds" hideCaption rows={q.unmapped_kinds} rowKey={(u) => u.source + u.native_kind} empty="Every native kind seen has a mapper."
                    columns={[
                      { header: "Native kind", cell: (u) => u.native_kind, primary: true },
                      { header: "Source", cell: (u) => u.source },
                      { header: "Seen", cell: (u) => u.seen },
                      { header: "Last seen", cell: (u) => fmtTime(u.last_seen_at) },
                    ]} />
                </div>
                <div className="panel">
                  <h2>Quarantine reasons</h2>
                  <DataTable caption="Quarantined records by reason" hideCaption rows={q.quarantine} rowKey={(x) => x.source + x.stage + x.reason} empty="Nothing is quarantined."
                    columns={[
                      { header: "Reason", cell: (x) => x.reason, primary: true },
                      { header: "Stage", cell: (x) => x.stage },
                      { header: "Source", cell: (x) => x.source },
                      { header: "Count", cell: (x) => x.count },
                      { header: "Last", cell: (x) => fmtTime(x.last_at) },
                    ]} />
                </div>
                <div className="panel" data-testid="drift">
                  <h2>Desired configuration versus observed state</h2>
                  <Async state={drift} label="desired and observed comparison">
                    {(d) => (
                      <>
                        <p className="muted">
                          {d.summary.drift ?? 0} drift · {d.summary["planned-change"] ?? 0} planned change · {d.summary["in-sync"] ?? 0} in sync
                          {" "}· valid {fmtTime(d.valid_at)}. Read-only: a difference is reported, never repaired.
                        </p>
                        <DataTable caption="Desired configuration versus observed state" hideCaption rows={d.items} rowKey={(x) => x.desired}
                          empty="No reviewed desired configuration governs a resource at this time."
                          columns={[
                            { header: "Resource", cell: (x) => <ResourceButton id={x.resource} label={x.resource_label} />, primary: true },
                            { header: "Status", cell: (x) => <StatusBadge value={x.status} /> },
                            { header: "Plan", cell: (x) => `${x.address ?? "?"} (${x.plan_actions.join(", ") || "no action"})` },
                            { header: "Compared", cell: (x) => x.fields.map((f) => `${f.field}: desired ${String(f.desired)}, observed ${f.observed === null ? "unknown" : String(f.observed)}`).join("; ") || "nothing comparable" },
                            { header: "Evidence", cell: (x) => <span className="row-actions">{x.evidence.map((e) => <ClaimButton key={e} id={e} label="Claim" />)}</span> },
                          ]} />
                        {d.desired_without_resource.length ? <p className="muted">Desired configuration with no matching resource: {d.desired_without_resource.join(", ")}.</p> : null}
                        <Note>{d.limitations.join(" ")}</Note>
                      </>
                    )}
                  </Async>
                </div>
                <div className="panel">
                  <h2>Conflicts</h2>
                  <DataTable caption="Conflicting claims" hideCaption rows={q.conflicts} rowKey={(c) => String(c.id)} empty="No conflicting claims."
                    columns={[
                      { header: "Subject", cell: (c) => <ResourceButton id={c.subject} label={c.subject_label} />, primary: true },
                      { header: "Reason", cell: (c) => c.reason },
                      { header: "Detected", cell: (c) => fmtTime(c.detected_at) },
                      { header: "Resolution", cell: (c) => (c.resolution ? `${c.resolution} — ${c.resolved_by ?? "?"}, ${fmtTime(c.resolved_at ?? null)}` : "unresolved") },
                      ...(canDecide ? [{ header: "Decide", cell: (c: Conflict) => <ConflictDecision key={`${c.id}-${c.resolution ?? "open"}`} conflict={c} onDone={quality.reload} /> }] : []),
                      { header: "Claims", cell: (c) => <span className="row-actions"><ClaimButton id={c.assertion_a} label="Claim A" /><ClaimButton id={c.assertion_b} label="Claim B" /></span> },
                    ]} />
                  <p className="muted">A decision does not change or withdraw either statement; both stay in the history, and every decision is kept. {canDecide ? "" : "Operators can record a decision."}</p>
                  <p className="muted">Event id conflicts (same id, different content): {q.event_id_conflicts}.</p>
                </div>
                <div className="panel">
                  <h2>Unresolved references</h2>
                  <DataTable caption="Unresolved references" hideCaption rows={q.unresolved_references} rowKey={(u, i) => u.assertion_id + i} empty="Every relationship endpoint resolves to a resource of this tenant."
                    columns={[
                      { header: "Relation", cell: (u) => u.predicate, primary: true },
                      { header: "Missing endpoint", cell: (u) => <code>{u.missing}</code> },
                      { header: "Claim", cell: (u) => <ClaimButton id={u.assertion_id} /> },
                    ]} />
                </div>
              </div>

              <div className="panel">
                <h2>Measurement freshness</h2>
                <p>{stale.length} of {q.metric_freshness.length} series are stale.</p>
                <DataTable caption="Metric series freshness" hideCaption rows={[...stale, ...q.metric_freshness.filter((m) => !m.stale)]} rowKey={(m) => m.series_id} empty="No metric series is recorded."
                  columns={[
                    { header: "Resource", cell: (m) => <ResourceButton id={m.resource_id} label={m.resource_label} />, primary: true },
                    { header: "Series", cell: (m) => m.name },
                    { header: "Unit", cell: (m) => m.unit },
                    { header: "Freshness", cell: (m) => <StatusBadge value={m.stale ? "stale" : "fresh"} /> },
                    { header: "Last point", cell: (m) => fmtTime(m.last_point_at) },
                    { header: "Age", cell: (m) => fmtAge(m.age_seconds) },
                  ]} />
              </div>

              <div className="panel">
                <h2>Events by source</h2>
                <DataTable caption="Events by source" hideCaption rows={q.events_by_source} rowKey={(e) => e.source} empty="No events."
                  columns={[
                    { header: "Source", cell: (e) => e.source, primary: true },
                    { header: "Events", cell: (e) => e.events },
                    { header: "First received", cell: (e) => fmtTime(e.first_at) },
                    { header: "Last received", cell: (e) => fmtTime(e.last_at) },
                  ]} />
              </div>

              <div className="panel">
                <h2>Mapper coverage (provider × family)</h2>
                <p className="muted">Mappers are fixture-tested against recorded synthetic payloads. “provisional” means not verified against a live provider API.</p>
                <CoverageMatrix rows={q.mapper_coverage} />
              </div>
            </>
          );
        }}
      </Async>
    </section>
  );
}
