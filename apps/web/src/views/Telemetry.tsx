import { getIngestHealth, listTwinModels } from "../api/endpoints";
import { Async, Empty, Note } from "../components/Async";
import { DataTable, KeyValues } from "../components/DataTable";
import { fmtTime } from "../lib/time";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

export function TelemetryView() {
  const { scopeKey } = useSession();
  const health = useAsync(() => getIngestHealth(), [scopeKey]);
  const models = useAsync(() => listTwinModels(), [scopeKey]);
  return (
    <section>
      <h1>Ingestion and calibration</h1>
      <p className="lede">The state of this tenant's event queue, and the twin models that have been calibrated for it. Both are read from the store; nothing here contacts a telemetry source.</p>

      <h2>Event queue</h2>
      <Async state={health} label="ingestion health">
        {(h) => (
          <div className="panel" data-testid="ingest-health">
            <KeyValues rows={[
              ["Accepting events", <strong key="a">{h.accepting ? "yes" : "no: the backlog limit is reached"}</strong>],
              ["Waiting to be applied", `${h.waiting} of at most ${h.backlog_limit}${h.oldest_waiting_received_at ? `, oldest received ${fmtTime(h.oldest_waiting_received_at)}` : ""}`],
              ["Being retried", String(h.retrying)],
              ["Set aside after repeated failure", String(h.set_aside)],
            ]} />
            {h.waiting === 0 && h.set_aside === 0 ? <Note>Nothing is waiting. That describes the queue only: it does not say that any source is sending, or that what was sent is complete. See Coverage &amp; quality for what each source has and has not read.</Note> : null}
            {(h.set_aside_records ?? []).length > 0 ? (
              <DataTable<NonNullable<typeof h.set_aside_records>[number]> caption="Events set aside" rows={h.set_aside_records ?? []} rowKey={(r) => String(r.seq)} empty="None."
                columns={[
                  { header: "Source", primary: true, cell: (r) => r.source },
                  { header: "Reason", cell: (r) => r.reason },
                  { header: "Attempts", cell: (r) => String(r.attempts) },
                  { header: "Last tried", cell: (r) => fmtTime(r.updated_at) },
                ]} />
            ) : null}
          </div>
        )}
      </Async>

      <h2>Twin models</h2>
      <Async state={models} label="twin models">
        {(d) => (d.items.length === 0 ? (
          <Empty>No twin model has been calibrated for this tenant. Every prediction in Twin studio and Simulation lab comes from the reference configuration and is uncalibrated: a simulation result, not evidence about a real system.</Empty>
        ) : (
          <div className="panel" data-testid="twin-models">
            <DataTable<(typeof d.items)[number]> caption={`Calibration runs (${d.total})`} rows={d.items} rowKey={(r) => r.model_id} empty="None."
              columns={[
                { header: "Model", primary: true, cell: (r) => r.model_id },
                { header: "State", cell: (r) => <strong>{r.state}</strong> },
                { header: "Fitted to", cell: (r) => (r.data_origin === "measured" ? "measurements" : "generated data (not measurements)") },
                { header: "Recorded", cell: (r) => `${fmtTime(r.created_at)} by ${r.created_by}` },
              ]} />
            <p className="muted">A model fitted to generated data shows that the method recovers known parameters. It says nothing about a real system, and it cannot support a change outside simulation.</p>
          </div>
        ))}
      </Async>
    </section>
  );
}
