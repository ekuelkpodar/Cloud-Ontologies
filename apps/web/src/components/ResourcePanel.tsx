import { getResource } from "../api/endpoints";
import type { Edge, HistoryRow } from "../api/types";
import { text } from "../lib/download";
import { Link } from "../lib/router";
import { fmtInterval, fmtTime } from "../lib/time";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";
import { Async, Empty, Note } from "./Async";
import { EvidenceBadge, StatusBadge } from "./Badges";
import { DataTable, KeyValues, type Column } from "./DataTable";
import { ClaimButton, useInspector } from "./Inspector";

export function edgeQualifier(details: Record<string, unknown>): string {
  const parts: string[] = [];
  if (typeof details.strength === "string") parts.push(details.strength);
  if (typeof details.condition === "string" && details.condition) parts.push(`for ${details.condition}`);
  if (typeof details.span_count === "number") parts.push(`${details.span_count} spans`);
  if (typeof details.review_status === "string") parts.push(details.review_status);
  return parts.join(", ");
}

export function ResourcePanel({ id }: { id: string }) {
  const { times, scopeKey } = useSession();
  const { closeAll } = useInspector();
  const state = useAsync(() => getResource(id, times), [id, scopeKey]);

  const edgeColumns = (direction: "out" | "in"): Column<Edge>[] => [
    { header: "Relation", cell: (e) => e.predicate, primary: true },
    { header: direction === "out" ? "To" : "From", cell: (e) => (direction === "out" ? e.object_label : e.subject_label) },
    { header: "Evidence", cell: (e) => <EvidenceBadge kind={e.evidence_kind} /> },
    { header: "Qualifier", cell: (e) => edgeQualifier(e.details) || "—" },
    { header: "Valid", cell: (e) => fmtInterval(e.valid_from, e.valid_to) },
    { header: "Claim", cell: (e) => <ClaimButton id={e.assertion_id} /> },
  ];
  const historyColumns: Column<HistoryRow>[] = [
    { header: "Claim", cell: (h) => (h.kind === "state" ? "state" : `${h.predicate} → ${h.object_label ?? "—"}`), primary: true },
    { header: "Evidence", cell: (h) => <EvidenceBadge kind={h.evidence_kind} /> },
    { header: "Source", cell: (h) => h.source },
    { header: "Valid", cell: (h) => fmtInterval(h.valid_from, h.valid_to) },
    { header: "Recorded", cell: (h) => fmtInterval(h.recorded_from, h.recorded_to) },
    { header: "Inspect", cell: (h) => <ClaimButton id={h.assertion_id} /> },
  ];

  return (
    <Async state={state} label="resource">
      {(d) => (
        <div className="panel-stack">
          <header>
            <h3 className="entity-title">{d.resource.label}</h3>
            <p className="muted">
              {d.resource.class} · {d.resource.provider} · <code>{d.resource.id}</code>
            </p>
            <p className="muted">
              Valid {fmtTime(d.valid_at)}, as known at {fmtTime(d.known_at)}
            </p>
            {(() => {
              const others = d.merged ? d.merged.members.filter((m) => m !== d.merged!.resolved_to) : (d.resource.merged_ids ?? []).filter((m) => m !== d.resource.id);
              if (others.length === 0) return null;
              return (
                <Note>
                  This record absorbs {others.length} other identity record{others.length === 1 ? "" : "s"}: {others.map((m, i) => <span key={m}>{i ? ", " : ""}<code>{m}</code></span>)}.
                  {d.merged && d.merged.requested !== d.merged.resolved_to ? <> You asked for <code>{d.merged.requested}</code>, which was merged into this record.</> : null}
                </Note>
              );
            })()}
            {!d.resource.present ? <Note kind="warn">This resource has no recorded state at the chosen valid/knowledge time (deleted, or not yet observed).</Note> : null}
            <p>
              <Link className="btn small" to={`/map/${encodeURIComponent(d.resource.id)}`} onClick={closeAll}>
                Open in dependency map
              </Link>
            </p>
          </header>

          <section>
            <h4>Owner</h4>
            <p>
              <StatusBadge value={d.owner.status} /> {d.owner.label ?? (d.owner.status === "unknown" ? "No ownership record (unknown is not “unassigned”)." : "")}
            </p>
            {d.owner.assertions.map((a) => (
              <p key={a.assertion_id} className="muted">
                {a.object_label}: effective {fmtTime(a.valid_from)}, recorded {fmtTime(a.recorded_from)} <ClaimButton id={a.assertion_id} />
              </p>
            ))}
          </section>

          <section>
            <h4>Attributes</h4>
            {Object.keys(d.resource.attributes).length === 0 ? <Empty>No attributes at this time.</Empty> : <KeyValues rows={Object.entries(d.resource.attributes).map(([k, v]) => [k, text(v)])} />}
          </section>

          <section>
            <h4>Freshness</h4>
            {d.freshness.sources.length === 0 ? <p className="muted">No source has reported this resource's own state at this knowledge time.</p> : (
              <ul className="plain" data-testid="freshness">
                {d.freshness.sources.map((f) => (
                  <li key={f.source}>
                    {f.source}: last reported {fmtTime(f.last_reported_at)} ({f.age_seconds < 5400 ? `${Math.round(f.age_seconds / 60)} min` : `${(f.age_seconds / 3600).toFixed(1)} h`} before the knowledge time){f.stale ? " · stale" : ""}
                  </li>
                ))}
              </ul>
            )}
            <h4>Provenance</h4>
            <KeyValues rows={[["Provider", d.provenance.provider], ["Native kind", d.provenance.native_kind], ["Source scope", d.provenance.source_scope ?? "not recorded"], ["Origin", d.provenance.origin], ["Native id", d.provenance.native_id]]} />
          </section>

          <section>
            <h4>Sources</h4>
            <DataTable caption="Sources of the current state" hideCaption rows={d.resource.sources} rowKey={(s) => s.assertion_id + s.recorded_from} empty="No source at this time."
              columns={[
                { header: "Source", cell: (s) => s.source, primary: true },
                { header: "Evidence", cell: (s) => <EvidenceBadge kind={s.evidence_kind} /> },
                { header: "Valid from", cell: (s) => fmtTime(s.valid_from) },
                { header: "Recorded", cell: (s) => fmtTime(s.recorded_from) },
                { header: "Claim", cell: (s) => <ClaimButton id={s.assertion_id} /> },
              ]} />
          </section>

          <section>
            <h4>Relationships out ({d.relationships.outgoing.length})</h4>
            <DataTable caption="Outgoing relationships" hideCaption rows={d.relationships.outgoing} rowKey={(e, i) => e.assertion_id + i} empty="No outgoing relationship at this time." columns={edgeColumns("out")} />
            <h4>Relationships in ({d.relationships.incoming.length})</h4>
            <DataTable caption="Incoming relationships" hideCaption rows={d.relationships.incoming} rowKey={(e, i) => e.assertion_id + i} empty="No incoming relationship at this time." columns={edgeColumns("in")} />
          </section>

          <section>
            <h4>Metric series</h4>
            <DataTable caption="Metric series" hideCaption rows={d.metric_series} rowKey={(m) => m.series_id} empty="No metric series is recorded for this resource."
              columns={[
                { header: "Name", cell: (m) => m.name, primary: true },
                { header: "Unit", cell: (m) => m.unit },
                { header: "Origin", cell: (m) => m.origin },
              ]} />
            {d.metric_series.length > 0 ? <p className="muted">Series are listed only; this build exposes no endpoint for their data points. Freshness is on the Coverage and quality page.</p> : null}
          </section>

          <section>
            <h4>History known at this knowledge time ({d.history.length})</h4>
            <DataTable caption="Claim history" hideCaption rows={d.history} rowKey={(h, i) => h.assertion_id + i} empty="No history is known at this knowledge time." columns={historyColumns} />
          </section>
        </div>
      )}
    </Async>
  );
}
