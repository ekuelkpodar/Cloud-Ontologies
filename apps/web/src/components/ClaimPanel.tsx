import { useState } from "react";
import type { ProblemBody } from "../api/client";
import { getAssertion, getEvidenceBundle } from "../api/endpoints";
import { downloadJson, text } from "../lib/download";
import { fmtInterval, fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";
import { Async, Empty } from "./Async";
import { EvidenceBadge } from "./Badges";
import { DataTable, KeyValues } from "./DataTable";
import { ClaimButton } from "./Inspector";
import { ProblemBanner } from "./ProblemBanner";

/** One claim (assertion): what it says, its bitemporal versions, the evidence event, lineage, conflicts and derivation. */
export function ClaimPanel({ id }: { id: string }) {
  const { token } = useSession();
  const state = useAsync(() => getAssertion(id), [id, token]);
  const [exporting, setExporting] = useState<{ status: "idle" | "busy" | "done"; problem?: ProblemBody; digest?: string }>({ status: "idle" });

  const exportBundle = async () => {
    setExporting({ status: "busy" });
    try {
      const bundle = await getEvidenceBundle(id);
      downloadJson(`evidence-bundle-${id}.json`, bundle);
      setExporting({ status: "done", digest: bundle.bundle_digest });
    } catch (e) {
      setExporting({ status: "idle", problem: toProblem(e) });
    }
  };

  return (
    <Async state={state} label="claim">
      {(a) => (
        <div className="panel-stack">
          <header>
            <h3 className="entity-title">
              {a.subject_label} <span className="predicate">{a.kind === "state" ? "state" : a.predicate}</span> {a.object_label ?? ""}
            </h3>
            <p className="muted">
              <EvidenceBadge kind={a.evidence_kind} /> from {a.source} · origin {a.origin} · <code>{a.assertion_id}</code>
            </p>
            <p>
              <button type="button" className="btn primary" onClick={exportBundle} disabled={exporting.status === "busy"}>
                Download evidence bundle
              </button>
            </p>
            <p className="status" role="status" aria-live="polite">
              {exporting.status === "busy" ? "Preparing evidence bundle…" : ""}
              {exporting.status === "done" ? `Evidence bundle downloaded (${exporting.digest}).` : ""}
            </p>
            {exporting.problem ? <ProblemBanner problem={exporting.problem} context="Export failed" /> : null}
          </header>

          <section>
            <h4>Explanation</h4>
            {a.explanation.length === 0 ? <Empty>The store has no special note for this claim: it was recorded when it took effect and has not been corrected.</Empty> : a.explanation.map((line, i) => <p key={i}>{line}</p>)}
          </section>

          <section>
            <h4>Versions (valid and recorded intervals)</h4>
            <DataTable caption="Versions of this claim" hideCaption rows={a.versions} rowKey={(_, i) => String(i)} empty="No versions."
              columns={[
                { header: "Valid (true in the world)", cell: (v) => fmtInterval(v.valid_from, v.valid_to), primary: true },
                { header: "Recorded (believed by the store)", cell: (v) => fmtInterval(v.recorded_from, v.recorded_to) },
              ]} />
          </section>

          <section>
            <h4>Details</h4>
            {Object.keys(a.details).length === 0 ? <Empty>No qualifying details.</Empty> : <KeyValues rows={[...Object.entries(a.details).map(([k, v]) => [k, text(v)] as [string, string]), ...(a.confidence !== null ? [["confidence", String(a.confidence)] as [string, string]] : [])]} />}
          </section>

          <section>
            <h4>Evidence event</h4>
            {a.evidence ? (
              <KeyValues rows={[
                ["Source", a.evidence.source], ["Event id", a.evidence.event_id], ["Operation", a.evidence.operation],
                ["Observed at", fmtTime(a.evidence.observed_at)], ["Received at", fmtTime(a.evidence.received_at)],
                ["Sequence", String(a.evidence.seq)], ["Content hash", a.evidence.content_hash],
                ["Correlation id", a.evidence.correlation_id ?? "—"], ["Causation id", a.evidence.causation_id ?? "—"],
              ]} />
            ) : (
              <Empty>The evidence event for this claim is not available.</Empty>
            )}
            <p className="muted">The stored event envelope is included in the evidence bundle, not shown here.</p>
          </section>

          <section>
            <h4>Lineage of this claim slot</h4>
            <DataTable caption="Claim lineage" hideCaption rows={a.claim_lineage} rowKey={(_, i) => String(i)} empty="No lineage rows."
              columns={[
                { header: "Value", cell: (r) => r.object_label ?? "—", primary: true },
                { header: "Valid", cell: (r) => fmtInterval(r.valid_from, r.valid_to) },
                { header: "Recorded", cell: (r) => fmtInterval(r.recorded_from, r.recorded_to) },
                { header: "Evidence", cell: (r) => <EvidenceBadge kind={r.evidence_kind} /> },
                { header: "Source", cell: (r) => r.source },
                { header: "Claim", cell: (r) => (r.assertion_id === a.assertion_id ? "this claim" : <ClaimButton id={r.assertion_id} label="Open" />) },
              ]} />
          </section>

          <section>
            <h4>Conflicts</h4>
            <DataTable caption="Conflicts involving this claim" hideCaption rows={a.conflicts} rowKey={(c) => String(c.id)} empty="No conflict involves this claim."
              columns={[
                { header: "Reason", cell: (c) => c.reason, primary: true },
                { header: "Detected", cell: (c) => fmtTime(c.detected_at) },
                { header: "Resolution", cell: (c) => c.resolution ?? "unresolved" },
                { header: "Other claim", cell: (c) => <ClaimButton id={c.assertion_a === a.assertion_id ? c.assertion_b : c.assertion_a} label="Open" /> },
              ]} />
          </section>

          <section>
            <h4>Derivation</h4>
            {a.derivation ? (
              <>
                <KeyValues rows={[["Rule", a.derivation.rule ?? "—"], ["Rule version", a.derivation.rule_version ?? "—"]]} />
                <ul className="plain">
                  {a.derivation.premises.map((p) => (
                    <li key={p}>
                      Premise <code>{p}</code>: {a.derivation?.premises_currently_believed[p] ? "currently believed" : "no longer believed"} <ClaimButton id={p} label="Open premise" />
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <Empty>Not derived by a rule: this claim is {a.evidence_kind} directly by its source.</Empty>
            )}
          </section>
        </div>
      )}
    </Async>
  );
}
