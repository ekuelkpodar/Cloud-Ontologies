// Renders an API value whose shape is not fixed (competency-question answers) without guessing at
// meaning: objects become name/value lists, lists of records become tables, and every string is
// shown as text. Ids that look like claims (a_…) or resources (r_…) open the existing inspectors.
import type { ReactNode } from "react";
import { fmtTime } from "../lib/time";
import { DataTable } from "./DataTable";
import { ClaimButton, ResourceButton } from "./Inspector";

const CLAIM = /^a_[a-z0-9]{16,}$/;
const RESOURCE = /^r_[a-z0-9]{16,}$/;
const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;

export const humanKey = (key: string) => key.replace(/_+/g, " ");
const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isScalar = (v: unknown) => v === null || typeof v !== "object";

function scalar(v: unknown): ReactNode {
  if (v === null || v === undefined) return <span className="muted">none</span>;
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Number(v.toFixed(4)));
  if (typeof v === "string") {
    if (v === "") return <span className="muted">(empty text)</span>;
    if (CLAIM.test(v)) return <ClaimButton id={v} label={`Claim ${v.slice(0, 10)}…`} />;
    if (RESOURCE.test(v)) return <ResourceButton id={v} label={v} />;
    if (ISO.test(v)) return fmtTime(v);
    return v;
  }
  return String(v);
}

export function DataView({ value, name = "value" }: { value: unknown; name?: string }): JSX.Element {
  if (isScalar(value)) return <span>{scalar(value)}</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="muted">none (empty list)</span>;
    if (value.every(isScalar)) {
      return (
        <ul className="plain dv-list">
          {value.map((v, i) => <li key={i}>{scalar(v)}</li>)}
        </ul>
      );
    }
    if (value.every((v) => Array.isArray(v) && v.length > 0 && v.every(isScalar))) {
      // rows of unnamed values (the API gives no column names): one row per line, values in the order given
      return (
        <ul className="plain dv-list">
          {(value as unknown[][]).map((row, i) => (
            <li key={i}>{row.map((v, n) => <span key={n}>{n ? " · " : ""}{scalar(v)}</span>)}</li>
          ))}
        </ul>
      );
    }
    if (value.every(isRecord)) {
      const rows = value as Record<string, unknown>[];
      const keys = Array.from(new Set(rows.flatMap((r) => Object.keys(r))));
      return (
        <DataTable<{ row: Record<string, unknown>; i: number }> caption={`${humanKey(name)} (${rows.length})`} hideCaption
          rows={rows.map((row, i) => ({ row, i }))} rowKey={(r) => String(r.i)} empty="None."
          columns={keys.map((k, n) => ({ header: humanKey(k), primary: n === 0, cell: (r) => (k in r.row ? <DataView value={r.row[k]} name={k} /> : <span className="muted">—</span>) }))} />
      );
    }
    return (
      <ol className="dv-list">
        {value.map((v, i) => <li key={i}><DataView value={v} name={name} /></li>)}
      </ol>
    );
  }
  const entries = Object.entries(value as Record<string, unknown>);
  if (entries.length === 0) return <span className="muted">none (empty record)</span>;
  return (
    <dl className="dv">
      {entries.map(([k, v]) => (
        <div key={k} className={isScalar(v) ? "dv-row" : "dv-row dv-block"}>
          <dt>{humanKey(k)}</dt>
          <dd><DataView value={v} name={k} /></dd>
        </div>
      ))}
    </dl>
  );
}

/** The untouched response, for readers who want the exact fields. */
export function RawJson({ value, summary = "Show the raw response (JSON)" }: { value: unknown; summary?: string }) {
  return (
    <details>
      <summary>{summary}</summary>
      <pre className="raw-json" tabIndex={0}>{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
