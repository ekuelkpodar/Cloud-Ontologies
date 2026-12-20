import { getQuality } from "../api/endpoints";
import type { MapperCoverage } from "../api/types";
import { Async, Note } from "../components/Async";
import { StatusBadge } from "../components/Badges";
import { DataTable, KeyValues } from "../components/DataTable";
import { ClaimButton, ResourceButton } from "../components/Inspector";
import { fmtAge, fmtTime } from "../lib/time";
import { useAsync } from "../lib/useAsync";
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

export function QualityView() {
  const { token } = useSession();
  const quality = useAsync(() => getQuality(), [token]);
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
                <div className="panel">
                  <h2>Conflicts</h2>
                  <DataTable caption="Conflicting claims" hideCaption rows={q.conflicts} rowKey={(c) => String(c.id)} empty="No conflicting claims."
                    columns={[
                      { header: "Subject", cell: (c) => <ResourceButton id={c.subject} label={c.subject_label} />, primary: true },
                      { header: "Reason", cell: (c) => c.reason },
                      { header: "Detected", cell: (c) => fmtTime(c.detected_at) },
                      { header: "Resolution", cell: (c) => c.resolution ?? "unresolved" },
                      { header: "Claims", cell: (c) => <span className="row-actions"><ClaimButton id={c.assertion_a} label="Claim A" /><ClaimButton id={c.assertion_b} label="Claim B" /></span> },
                    ]} />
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
