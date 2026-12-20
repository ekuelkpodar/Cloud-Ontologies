import { useEffect, useState } from "react";
import { getAssertion, getDiff, getResource } from "../api/endpoints";
import type { Change, TimePoint } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { EvidenceBadge, StatusBadge } from "../components/Badges";
import { DataTable } from "../components/DataTable";
import { ClaimButton, ResourceButton } from "../components/Inspector";
import { text } from "../lib/download";
import { findDefaultSubject } from "../lib/subject";
import { fmtInterval, fmtTime, inputToIso, isoToInput, shiftIso } from "../lib/time";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

const REASONS: { key: string; title: string; meaning: string }[] = [
  { key: "deployment", title: "Deployment", meaning: "configuration fields changed, or a resource appeared or disappeared" },
  { key: "telemetry", title: "Telemetry", meaning: "only runtime-status fields or trace-derived edges changed" },
  { key: "late-correction", title: "Late correction", meaning: "learned after the first point's knowledge time about a fact already in effect at its valid time" },
  { key: "declared-change", title: "Declared change", meaning: "a declared relationship started or ended" },
];

function OwnerSection({ subjectId }: { subjectId: string }) {
  const { times, scopeKey, token } = useSession();
  const detail = useAsync(() => getResource(subjectId, times), [subjectId, scopeKey]);
  const claimId = detail.data?.owner.assertions[0]?.assertion_id ?? null;
  const claim = useAsync(claimId ? () => getAssertion(claimId) : null, [claimId, token]);

  return (
    <div className="panel">
      <h2>Who owns the Booking API at this pair of times?</h2>
      <Async state={detail} label="owner">
        {(d) => (
          <>
            <p className="owner-line" data-testid="owner-answer">
              At valid time <strong>{fmtTime(d.valid_at)}</strong>, as known at <strong>{fmtTime(d.known_at)}</strong>, the owner of <ResourceButton id={d.resource.id} label={d.resource.label} /> is{" "}
              <strong data-testid="owner-label">{d.owner.label ?? "—"}</strong> <StatusBadge value={d.owner.status} />
            </p>
            {d.owner.status === "unknown" ? <Note>No ownership record is known at this pair of times. Unknown is not the same as “explicitly unassigned”.</Note> : null}
            {d.owner.status === "contested" ? <Note kind="warn">More than one owner is claimed at this pair of times.</Note> : null}
            <DataTable caption="Ownership claims in effect at this pair of times" rows={d.owner.assertions} rowKey={(a) => a.assertion_id} empty="No ownership claim is in effect."
              columns={[
                { header: "Owner", cell: (a) => a.object_label, primary: true },
                { header: "Effective (valid)", cell: (a) => fmtInterval(a.valid_from, a.valid_to) },
                { header: "Recorded (known)", cell: (a) => fmtInterval(a.recorded_from, a.recorded_to) },
                { header: "Evidence", cell: (a) => <EvidenceBadge kind={a.evidence_kind} /> },
                { header: "Source", cell: (a) => a.source },
                { header: "Claim", cell: (a) => <ClaimButton id={a.assertion_id} /> },
              ]} />
          </>
        )}
      </Async>

      <h3>Why the answer depends on knowledge time</h3>
      <p>
        Valid time asks what was true in the world at a moment. Knowledge time asks what the store had been told by a moment. A <em>late correction</em> is a record that arrives after the time it takes effect: it changes the answer for a past valid time, but only for knowledge times at or after its arrival. The earlier belief is kept, not overwritten, so both answers stay reproducible.
      </p>
      {claimId ? (
        <Async state={claim} label="ownership record">
          {(c) => (
            <>
              {c.explanation.map((line) => <p key={line}>{line}</p>)}
              <DataTable caption="Full record of this ownership slot (every knowledge time)" rows={c.claim_lineage} rowKey={(_, i) => String(i)} empty="No lineage."
                columns={[
                  { header: "Owner", cell: (r) => r.object_label ?? "—", primary: true },
                  { header: "Effective (valid)", cell: (r) => fmtInterval(r.valid_from, r.valid_to) },
                  { header: "Believed (recorded)", cell: (r) => fmtInterval(r.recorded_from, r.recorded_to) },
                  { header: "Learned", cell: (r) => (r.recorded_from > r.valid_from ? `late: recorded ${fmtTime(r.recorded_from)}, effective ${fmtTime(r.valid_from)}` : "when it took effect") },
                  { header: "Claim", cell: (r) => <ClaimButton id={r.assertion_id} /> },
                ]} />
            </>
          )}
        </Async>
      ) : detail.data ? <Empty>There is no ownership claim at this pair of times, so there is no record to explain. Move the knowledge time forward.</Empty> : null}
    </div>
  );
}

function PointPicker({ legend, idPrefix, value, onChange, onUseGlobal }: { legend: string; idPrefix: string; value: TimePoint; onChange: (p: TimePoint) => void; onUseGlobal: () => void }) {
  const [draft, setDraft] = useState({ v: isoToInput(value.valid_at), k: isoToInput(value.known_at) });
  useEffect(() => setDraft({ v: isoToInput(value.valid_at), k: isoToInput(value.known_at) }), [value.valid_at, value.known_at]);
  const commit = (next: { v: string; k: string }) => {
    setDraft(next);
    const v = inputToIso(next.v);
    const k = inputToIso(next.k);
    if (v && k) onChange({ valid_at: v, known_at: k });
  };
  return (
    <fieldset className="point">
      <legend>{legend}</legend>
      <div>
        <label htmlFor={`${idPrefix}-valid`}>Valid time (UTC)</label>
        <input id={`${idPrefix}-valid`} type="datetime-local" step={60} value={draft.v} onChange={(e) => commit({ ...draft, v: e.target.value })} />
      </div>
      <div>
        <label htmlFor={`${idPrefix}-known`}>Knowledge time (UTC)</label>
        <input id={`${idPrefix}-known`} type="datetime-local" step={60} value={draft.k} onChange={(e) => commit({ ...draft, k: e.target.value })} />
      </div>
      <button type="button" className="btn small" onClick={onUseGlobal}>Use the top-bar times</button>
    </fieldset>
  );
}

function describe(c: Change): string {
  if (c.what === "resource") return `${c.label} (${c.class})`;
  return `${c.subject_label} ${c.predicate} ${c.object_label}`;
}

function DiffSection({ now }: { now: string }) {
  const s = useSession();
  // Default: the same valid time seen from two knowledge times, so a late correction shows up as such.
  const [from, setFrom] = useState<TimePoint>({ valid_at: shiftIso(now, -25), known_at: shiftIso(now, -20) });
  const [to, setTo] = useState<TimePoint>({ valid_at: shiftIso(now, -25), known_at: shiftIso(now, -5) });
  const global = (): TimePoint => ({ valid_at: s.validAt ?? now, known_at: s.knownAt ?? now });
  const diff = useAsync(() => getDiff(from, to), [s.token, from.valid_at, from.known_at, to.valid_at, to.known_at]);

  return (
    <div className="panel">
      <h2>Before / after</h2>
      <p className="muted">Compares two points, each a valid time with a knowledge time. Changes are grouped by a rule-based reason.</p>
      <div className="grid-2">
        <PointPicker legend="Before" idPrefix="diff-from" value={from} onChange={setFrom} onUseGlobal={() => setFrom(global())} />
        <PointPicker legend="After" idPrefix="diff-to" value={to} onChange={setTo} onUseGlobal={() => setTo(global())} />
      </div>
      <Async state={diff} label="differences">
        {(d) => {
          const known = new Set(REASONS.map((r) => r.key));
          const groups = [...REASONS, ...Object.keys(d.summary).filter((k) => !known.has(k)).map((k) => ({ key: k, title: k, meaning: "not classified by the rules" }))];
          return (
            <>
              <p data-testid="diff-summary">
                {d.changes.length} change(s) from valid {fmtTime(d.from.valid_at)} / known {fmtTime(d.from.known_at)} to valid {fmtTime(d.to.valid_at)} / known {fmtTime(d.to.known_at)}.
              </p>
              <ul className="reason-counts">
                {groups.map((g) => (
                  <li key={g.key}>
                    <span className="count">{d.summary[g.key] ?? 0}</span> {g.title}
                  </li>
                ))}
              </ul>
              {groups.map((g) => {
                const rows = d.changes.filter((c) => c.reason === g.key);
                return (
                  <section key={g.key} className="reason-group">
                    <h3>
                      {g.title} ({rows.length})
                    </h3>
                    <p className="muted">Rule: {g.meaning}.</p>
                    <DataTable<Change> caption={`${g.title} changes`} hideCaption rows={rows} rowKey={(_, i) => `${g.key}${i}`} empty={`No ${g.title.toLowerCase()} change between these points.`}
                      columns={[
                        { header: "Change", cell: (c) => `${c.change} ${c.what}` },
                        { header: "What", cell: (c) => describe(c), primary: true },
                        { header: "Detail", cell: (c) => c.what === "resource"
                            ? (c.fields ? Object.entries(c.fields).map(([f, v]) => `${f}: ${text(v.from)} → ${text(v.to)}`).join("; ") : "—")
                            : `effective ${fmtInterval(c.valid_from, c.valid_to)}; recorded ${fmtInterval(c.recorded_from, c.recorded_to)}` },
                        { header: "Open", cell: (c) => (c.what === "resource" ? <ResourceButton id={c.id} label="Details" /> : <ClaimButton id={c.assertion_id} />) },
                      ]} />
                  </section>
                );
              })}
              <ul className="plain muted">
                {d.limitations.map((l) => <li key={l}>Limitation: {l}</li>)}
              </ul>
            </>
          );
        }}
      </Async>
    </div>
  );
}

export function HistoryView() {
  const { times, scopeKey, clock } = useSession();
  const subject = useAsync(() => findDefaultSubject(times), [scopeKey]);
  return (
    <section>
      <h1>History</h1>
      <p className="lede">Move valid time and knowledge time independently with the controls in the top bar and see how the recorded answer changes.</p>
      <Async state={subject} label="subject">
        {(sub) => (sub ? <OwnerSection subjectId={sub.id} /> : <div className="panel"><Empty>No Microservice labelled “Booking API” has recorded state for this tenant at this valid time, so the ownership walk-through has no subject. The before/after comparison below still works.</Empty></div>)}
      </Async>
      {clock.data ? <DiffSection key={clock.data.now} now={clock.data.now} /> : null}
    </section>
  );
}
