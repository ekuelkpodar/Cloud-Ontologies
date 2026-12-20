import { listIntegrations } from "../api/endpoints";
import type { IntegrationRow } from "../api/types";
import { Async } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

const MEANING: Record<string, string> = {
  "tested locally": "exercised by tests that run the real component on this machine",
  "fixture-tested": "exercised against recorded or synthetic fixtures only",
  "implemented but unverified": "code exists; it was never run against the real counterpart",
  blocked: "cannot proceed until the stated blocker is resolved",
  planned: "not implemented",
};

export function IntegrationsView() {
  const { token } = useSession();
  const state = useAsync(() => listIntegrations(), [token]);
  return (
    <section>
      <h1>Integrations</h1>
      <p className="lede">What each optional integration can do in this build and how far that has been verified. No row contacts a live service.</p>
      <Async state={state} label="integrations">
        {(d) => (
          <>
            <div className="panel">
              <h2>Status labels</h2>
              <ul>
                {d.statuses.map((st) => (
                  <li key={st}><strong>{st}</strong>{MEANING[st] ? <> — {MEANING[st]}</> : null} ({d.rows.filter((r) => r.status === st).length} row{d.rows.filter((r) => r.status === st).length === 1 ? "" : "s"})</li>
                ))}
              </ul>
            </div>
            <div className="panel" data-testid="integrations">
              <DataTable<IntegrationRow> caption={`Capability matrix (${d.rows.length} rows)`} rows={d.rows} rowKey={(r) => r.integration + r.capability} empty="The server lists no integration."
                columns={[
                  { header: "Integration", primary: true, cell: (r) => r.integration },
                  { header: "Capability", cell: (r) => r.capability },
                  { header: "Status", cell: (r) => <strong>{r.status}</strong> },
                  { header: "Contacts a live service", cell: (r) => (r.live_contact === true ? "yes" : r.live_contact === false ? "no" : "not stated") },
                  { header: "Evidence", cell: (r) => r.evidence ?? <span className="muted">none given</span> },
                  { header: "Blocker", cell: (r) => r.blocker ?? <span className="muted">none</span> },
                ]} />
            </div>
          </>
        )}
      </Async>
    </section>
  );
}
