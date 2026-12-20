import { useEffect, useState } from "react";
import { fmtClock, fmtTime, inputToIso, isoToInput } from "../lib/time";
import { useSession } from "../session";

function TimeField({ id, label, hint, value, now, marks, onChange }: {
  id: string; label: string; hint: string; value: string | null; now: string | undefined; marks: string[]; onChange: (iso: string | null) => void;
}) {
  const shown = value ?? now ?? "";
  const [draft, setDraft] = useState(shown ? isoToInput(shown) : "");
  useEffect(() => setDraft(shown ? isoToInput(shown) : ""), [shown]);
  const commit = (raw: string) => {
    setDraft(raw);
    const iso = inputToIso(raw);
    if (iso) onChange(iso);
  };
  return (
    <div className="time-field">
      <label htmlFor={id}>
        {label} <span className="hint">{hint}</span>
      </label>
      <div className="time-inputs">
        <input id={id} type="datetime-local" step={60} value={draft} onChange={(e) => commit(e.target.value)} />
        <label className="sr-only" htmlFor={`${id}-mark`}>
          {label}: jump to a timeline mark
        </label>
        <select id={`${id}-mark`} value="" onChange={(e) => e.target.value && onChange(e.target.value)} disabled={marks.length === 0}>
          <option value="">{marks.length ? "Jump to mark…" : "No marks"}</option>
          {marks.map((m) => (
            <option key={m} value={m}>
              {fmtClock(m)}
            </option>
          ))}
        </select>
      </div>
      <span className="time-state">{value === null ? "following now" : "pinned"}</span>
    </div>
  );
}

/** Global valid-time / knowledge-time controls, shared by every view. Times are UTC. */
export function TimeControls() {
  const s = useSession();
  const now = s.clock.data?.now;
  const marks = s.clock.data?.timeline_marks ?? [];
  const pinned = s.validAt !== null || s.knownAt !== null;
  return (
    <section className="time-controls" aria-label="Time controls">
      <TimeField id="valid-time" label="Valid time (UTC)" hint="what was true at…" value={s.validAt} now={now} marks={marks} onChange={s.setValidAt} />
      <TimeField id="known-time" label="Knowledge time (UTC)" hint="…as known at" value={s.knownAt} now={now} marks={marks} onChange={s.setKnownAt} />
      <button type="button" className="btn" disabled={!pinned} onClick={() => { s.setValidAt(null); s.setKnownAt(null); }}>
        Reset to now
      </button>
    </section>
  );
}

/** The clock indicator: says in the API's own words that this is a fixed demo clock, never "live". */
export function ClockIndicator() {
  const s = useSession();
  return (
    <p className="clock" role="status">
      {s.clock.data ? (
        <>
          <strong>{s.clock.data.clock}</strong> · now = {fmtTime(s.clock.data.now)}
        </>
      ) : s.clock.error ? (
        "Clock unavailable"
      ) : (
        "Reading clock…"
      )}
    </p>
  );
}
