import type { EvidenceKind } from "../api/types";

const KNOWN = new Set(["declared", "observed", "inferred"]);

/** Evidence kind as text plus a border pattern (solid / dashed / dotted) that matches the graph edges. Never colour alone. */
export function EvidenceBadge({ kind }: { kind: EvidenceKind }) {
  return <span className={`badge evidence evidence-${KNOWN.has(kind) ? kind : "other"}`}>{kind}</span>;
}

const TONE: Record<string, string> = {
  complete: "ok", Operational: "ok", assigned: "ok", consistent: "ok", fresh: "ok", "in-sync": "ok",
  partial: "warn", Degraded: "warn", provisional: "warn", stale: "warn", "explicitly-unassigned": "warn", contested: "warn", "planned-change": "warn",
  ImpactUnknown: "unknown", unknown: "unknown",
  failed: "bad", access_denied: "bad", Unavailable: "bad", inconsistent: "bad", drift: "bad",
};

/** A status word in a bordered tag. The word itself carries the meaning; tone only adds emphasis. */
export function StatusBadge({ value }: { value: string }) {
  return <span className={`badge tone-${TONE[value] ?? "neutral"}`}>{value}</span>;
}
