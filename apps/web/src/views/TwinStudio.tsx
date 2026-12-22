import { useEffect, useState } from "react";
import type { ProblemBody } from "../api/client";
import { createScenario, explainReplicas, getScenario, getTwinReference, listScenarios } from "../api/endpoints";
import type { Intervention, Scenario, TwinReference } from "../api/opsTypes";
import { Async, Empty, Note } from "../components/Async";
import { DataTable, KeyValues } from "../components/DataTable";
import { EvidenceList, ScenarioPicker, Synthetic } from "../components/Ops";
import { ProblemBanner } from "../components/ProblemBanner";
import { text } from "../lib/download";
import { Link, navigate } from "../lib/router";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

function flatten(obj: unknown, prefix = ""): [string, unknown][] {
  if (obj === null || typeof obj !== "object" || Array.isArray(obj)) return [[prefix, obj]];
  return Object.entries(obj as Record<string, unknown>).flatMap(([k, v]) => flatten(v, prefix ? `${prefix}.${k}` : k));
}

function Inputs({ sc }: { sc: Scenario }) {
  const graphKeys = new Set(Object.keys(sc.graph_inputs));
  const overridden = sc.effective_overrides;
  const assumptions = flatten(sc.config).filter(([k]) => !graphKeys.has(k) && !(k in overridden) && k !== "model_version" && !k.startsWith("calibration."));
  return (
    <>
      <div className="panel">
        <h2>Inputs taken from the graph</h2>
        <p className="muted">Each value below was read from recorded claims at the snapshot; open a claim to see its evidence.</p>
        <DataTable caption="Graph inputs" hideCaption rows={Object.entries(sc.graph_inputs)} rowKey={([k]) => k} empty="No input was read from the graph."
          columns={[
            { header: "Parameter", primary: true, cell: ([k]) => <code>{k}</code> },
            { header: "Value", cell: ([k, g]) => (k in overridden ? `${text(g.value)} (overridden to ${text(overridden[k].value)})` : text(g.value)) },
            { header: "What it is", cell: ([, g]) => g.what },
            { header: "Evidence", cell: ([, g]) => <EvidenceList ids={g.evidence} /> },
          ]} />
        {sc.missing_graph_inputs.length ? <Note kind="warn">Missing from the graph (a synthetic default is used instead): {sc.missing_graph_inputs.map((m) => text(m)).join(", ")}</Note> : <p className="muted">No graph input is missing.</p>}
      </div>

      <div className="panel">
        <h2>Overrides in this scenario</h2>
        <DataTable caption="Effective overrides" hideCaption rows={Object.entries(overridden)} rowKey={([k]) => k} empty="No override: this scenario uses the graph inputs and the synthetic defaults unchanged."
          columns={[
            { header: "Parameter", primary: true, cell: ([k]) => <code>{k}</code> },
            { header: "Value", cell: ([, o]) => text(o.value) },
            { header: "Set in", cell: ([, o]) => (o.set_in === sc.scenario_id ? "this scenario" : <Link to={`/twin/${o.set_in}`}>{o.set_in}</Link>) },
          ]} />
        <h3>Interventions</h3>
        <DataTable<Intervention> caption="Interventions" hideCaption rows={sc.interventions} rowKey={(_, i) => String(i)} empty="No intervention is scheduled in this scenario."
          columns={[
            { header: "Kind", primary: true, cell: (i) => i.kind },
            { header: "At", cell: (i) => `${i.at_s} s into the run` },
            { header: "Parameter", cell: (i) => (i.factor !== undefined ? `factor ${i.factor}` : i.value !== undefined ? `value ${i.value}` : "—") },
          ]} />
      </div>

      <div className="panel">
        <h2>Synthetic assumptions <Synthetic label="synthetic laboratory defaults (not measured)" /></h2>
        <p className="muted">{sc.assumptions}</p>
        <p>
          Calibration: <strong>{sc.config.calibration.status}</strong> (evidence: {sc.config.calibration.evidence}). Stated validity: arrival rate {sc.config.calibration.valid_arrival_rate_rps.join("–")} requests/s, {sc.config.calibration.valid_api_pods.join("–")} API pods.
        </p>
        <details>
          <summary>Show all {assumptions.length} assumed parameters</summary>
          <DataTable caption="Synthetic assumptions" hideCaption rows={assumptions} rowKey={([k]) => k} empty="None."
            columns={[
              { header: "Parameter", primary: true, cell: ([k]) => <code>{k}</code> },
              { header: "Assumed value", cell: ([, v]) => text(v) },
            ]} />
        </details>
      </div>
    </>
  );
}

function Budget({ sc }: { sc: Scenario }) {
  const b = sc.connection_budget;
  return (
    <div className="panel">
      <h2>Database connection budget</h2>
      <ul className="arith" data-testid="budget-arithmetic">
        {b.explanation.map((line) => <li key={line}>{line}</li>)}
      </ul>
      <KeyValues rows={[
        ["Connection limit", `${b.limit} connections`], ["Reserved", `${b.reserved} connections`], ["Available", `${b.available} connections`],
        ["Pool per API pod", `${b.api_pool} connections`], ["Worker pools", b.worker_pools === null ? "unknown" : `${b.worker_pools} connections`],
        ["API pods in this scenario", String(b.api_pods)], ["Used", `${b.used} of ${b.available} connections`],
        ["Most API pods the budget allows", b.max_api_pods === null ? `at most ${b.max_api_pods_api_only} (upper bound; worker pools unknown)` : String(b.max_api_pods)],
        ["Within budget", b.within_budget ? "yes" : "no: exceeds the budget"],
      ]} />
    </div>
  );
}

function WhyNot({ scenarioId }: { scenarioId: string }) {
  const { token } = useSession();
  const [replicas, setReplicas] = useState(10);
  const [workersKnown, setWorkersKnown] = useState(true);
  const valid = Number.isInteger(replicas) && replicas >= 0 && replicas <= 50;
  const state = useAsync(valid ? () => explainReplicas(scenarioId, replicas, workersKnown) : null, [token, scenarioId, replicas, workersKnown]);
  return (
    <div className="panel">
      <h2>Why not ten replicas?</h2>
      <div className="inline-form">
        <div>
          <label htmlFor="why-replicas">Replicas to test (0–50)</label>
          <input id="why-replicas" type="number" min={0} max={50} step={1} value={Number.isNaN(replicas) ? "" : replicas} onChange={(e) => setReplicas(e.target.valueAsNumber)} />
        </div>
        <label className="checkline">
          <input type="checkbox" checked={workersKnown} onChange={(e) => setWorkersKnown(e.target.checked)} />
          Worker connection pools are known
        </label>
      </div>
      {!valid ? <Note kind="warn">Enter a whole number of replicas between 0 and 50.</Note> : null}
      <Async state={state} label="explanation">
        {(x) => (
          <>
            {x.facts.map((f) => (
              <div key={f.question} data-testid="replica-explanation">
                <p><strong>{f.question}</strong></p>
                <ul className="arith">
                  {f.answer.map((line) => <li key={line}>{line}</li>)}
                </ul>
                <p>
                  Bound: <strong>{f.bound ?? "unknown"} API pods</strong> — {f.bound_kind}. Within the connection budget: {f.within_budget ? "yes" : "no"}.
                </p>
                <DataTable caption="Sources of the arithmetic" hideCaption rows={Object.entries(f.sources)} rowKey={([k]) => k} empty="No source."
                  columns={[
                    { header: "Input", primary: true, cell: ([k]) => <code>{k}</code> },
                    { header: "Value", cell: ([, s]) => text(s.value) },
                    { header: "What it is", cell: ([, s]) => s.what },
                    { header: "Evidence", cell: ([, s]) => <EvidenceList ids={s.evidence} /> },
                  ]} />
              </div>
            ))}
            <ul className="plain muted">
              {x.limitations.map((l) => <li key={l}>Limitation: {l}</li>)}
            </ul>
          </>
        )}
      </Async>
    </div>
  );
}

function ForkForm({ parent, reference, onCreated }: { parent: Scenario; reference: TwinReference; onCreated: (id: string) => void }) {
  const keys = Object.keys(reference.editable).sort();
  const enumKeys = Object.keys(reference.editable_enums).sort();
  const [name, setName] = useState(`${parent.name} fork`);
  const [key, setKey] = useState(keys[0] ?? "");
  const [raw, setRaw] = useState("");
  const [overrides, setOverrides] = useState<Record<string, unknown>>({});
  const [kind, setKind] = useState(reference.interventions[0] ?? "");
  const [at, setAt] = useState("0");
  const [param, setParam] = useState("");
  const [interventions, setInterventions] = useState<Intervention[]>([]);
  const [localError, setLocalError] = useState("");
  const [problem, setProblem] = useState<ProblemBody>();
  const [busy, setBusy] = useState(false);

  const pending = Object.keys(overrides).length + interventions.length;
  const dirty = pending > 0 || raw.trim() !== "" || param.trim() !== "" || name !== `${parent.name} fork`;
  // an edit lives only in this form until "Create fork": warn before the page is left with edits in it
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const discard = () => { setOverrides({}); setInterventions([]); setRaw(""); setParam(""); setName(`${parent.name} fork`); setLocalError(""); setProblem(undefined); };
  const spec = reference.editable[key];
  const isEnum = enumKeys.includes(key);
  const addOverride = () => {
    if (isEnum) {
      if (!reference.editable_enums[key].includes(raw)) return setLocalError(`Choose one of: ${reference.editable_enums[key].join(", ")}.`);
      setOverrides((o) => ({ ...o, [key]: raw }));
      return setLocalError("");
    }
    const value = Number(raw);
    if (raw.trim() === "" || Number.isNaN(value)) return setLocalError(`${key} needs a number.`);
    if (spec.type === "int" && !Number.isInteger(value)) return setLocalError(`${key} must be a whole number.`);
    if (value < spec.minimum || value > spec.maximum) return setLocalError(`${key} must be between ${spec.minimum} and ${spec.maximum}.`);
    setOverrides((o) => ({ ...o, [key]: value }));
    setLocalError("");
    setRaw("");
  };
  const paramName = kind === "database_slowdown" ? "factor" : kind === "set_replicas" || kind === "set_hit_rate" ? "value" : null;
  const addIntervention = () => {
    const atS = Number(at);
    if (at.trim() === "" || Number.isNaN(atS) || atS < 0) return setLocalError("An intervention needs a start time of 0 s or later.");
    const item: Intervention = { kind, at_s: atS };
    if (paramName) {
      const v = Number(param);
      if (param.trim() === "" || Number.isNaN(v)) return setLocalError(`${kind} needs a ${paramName}.`);
      item[paramName] = v;
    }
    setInterventions((list) => [...list, item]);
    setLocalError("");
  };
  const submit = async () => {
    setBusy(true);
    setProblem(undefined);
    try {
      const sc = await createScenario({ name: name.trim(), parent_id: parent.scenario_id, overrides, interventions });
      onCreated(sc.scenario_id);
    } catch (e) {
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel">
      <h2>Fork this scenario</h2>
      <p className="muted">A fork is a new immutable scenario with extra overrides and interventions on top of this one. Ranges come from the twin reference; the server validates again.</p>
      <div className="inline-form">
        <div>
          <label htmlFor="fork-name">Fork name</label>
          <input id="fork-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </div>
      </div>
      <h3>Overrides</h3>
      <div className="inline-form">
        <div>
          <label htmlFor="ov-key">Parameter</label>
          <select id="ov-key" value={key} onChange={(e) => { setKey(e.target.value); setRaw(""); setLocalError(""); }}>
            {[...keys, ...enumKeys].map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ov-value">
            Value <span className="hint">{isEnum ? "(one of the listed options)" : spec ? `(${spec.type === "int" ? "whole number" : "number"}, ${spec.minimum} to ${spec.maximum})` : ""}</span>
          </label>
          {isEnum ? (
            <select id="ov-value" value={raw} onChange={(e) => setRaw(e.target.value)}>
              <option value="">Choose…</option>
              {reference.editable_enums[key].map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          ) : (
            <input id="ov-value" inputMode="decimal" value={raw} onChange={(e) => setRaw(e.target.value)} aria-describedby="fork-error" />
          )}
        </div>
        <button type="button" className="btn" onClick={addOverride}>Add override</button>
      </div>
      {reference.editable_notes?.[key] ? <p className="muted">{reference.editable_notes[key]}</p> : null}
      {Object.keys(overrides).length ? (
        <ul className="chips" aria-label="Overrides to apply">
          {Object.entries(overrides).map(([k, v]) => (
            <li key={k}>
              <code>{k}</code> = {text(v)}
              <button type="button" className="btn small" aria-label={`Remove override ${k}`} onClick={() => setOverrides((o) => Object.fromEntries(Object.entries(o).filter(([x]) => x !== k)))}>Remove</button>
            </li>
          ))}
        </ul>
      ) : <Empty>No override added yet.</Empty>}

      <h3>Interventions</h3>
      <div className="inline-form">
        <div>
          <label htmlFor="iv-kind">Kind</label>
          <select id="iv-kind" value={kind} onChange={(e) => { setKind(e.target.value); setParam(""); }}>
            {reference.interventions.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="iv-at">At (seconds into the run)</label>
          <input id="iv-at" inputMode="decimal" value={at} onChange={(e) => setAt(e.target.value)} />
        </div>
        {paramName ? (
          <div>
            <label htmlFor="iv-param">{kind === "database_slowdown" ? "Slowdown factor" : kind === "set_replicas" ? "Replicas" : "Hit rate (0–1)"}</label>
            <input id="iv-param" inputMode="decimal" value={param} onChange={(e) => setParam(e.target.value)} />
          </div>
        ) : null}
        <button type="button" className="btn" onClick={addIntervention}>Add intervention</button>
      </div>
      {interventions.length ? (
        <ul className="chips" aria-label="Interventions to apply">
          {interventions.map((iv, i) => (
            <li key={i}>
              {iv.kind} at {iv.at_s} s{iv.factor !== undefined ? `, factor ${iv.factor}` : ""}{iv.value !== undefined ? `, value ${iv.value}` : ""}
              <button type="button" className="btn small" aria-label={`Remove intervention ${iv.kind} at ${iv.at_s} s`} onClick={() => setInterventions((list) => list.filter((_, j) => j !== i))}>Remove</button>
            </li>
          ))}
        </ul>
      ) : <Empty>No intervention added yet.</Empty>}

      <p id="fork-error" role="alert" className={localError ? "note note-warn" : undefined}>{localError}</p>
      {problem ? <ProblemBanner problem={problem} context="The server refused the fork" /> : null}
      {reference.editable_notes?.redundancy ? <p className="muted">Redundancy: {reference.editable_notes.redundancy}</p> : null}
      <p role="status" data-testid="unsaved" className={dirty ? "note note-warn" : "muted"}>
        {dirty
          ? `Unsaved changes: ${Object.keys(overrides).length} override(s) and ${interventions.length} intervention(s) are in this form only${raw.trim() !== "" || param.trim() !== "" ? ", and a value has been typed but not added" : ""}. Nothing is stored until “Create fork”; the scenario above and observed state are not changed by this form.`
          : "No unsaved changes."}
      </p>
      <p>
        <button type="button" className="btn primary" disabled={busy || name.trim() === ""} onClick={submit}>Create fork</button>{" "}
        <button type="button" className="btn" disabled={busy || !dirty} onClick={discard}>Discard changes</button>
      </p>
    </div>
  );
}

function ScenarioBody({ id }: { id: string }) {
  const { token } = useSession();
  const scenario = useAsync(() => getScenario(id), [token, id]);
  const reference = useAsync(() => getTwinReference(), [token]);
  return (
    <Async state={scenario} label="scenario">
      {(sc) => (
        <>
          <div className="panel">
            <h2 data-testid="scenario-name">{sc.name}</h2>
            <KeyValues rows={[
              ["Scenario id", <code key="i">{sc.scenario_id}</code>],
              ["Forked from", sc.parent_id ? <Link key="p" to={`/twin/${sc.parent_id}`}>{sc.parent_id}</Link> : `snapshot “${sc.snapshot.name ?? sc.snapshot.snapshot_id}”`],
              ["Snapshot time", `valid ${fmtTime(sc.snapshot.as_of)}, known ${fmtTime(sc.snapshot.known_at)}`],
              ["Created", `${fmtTime(sc.created_at)} by ${sc.created_by}`],
              ["Twin model", sc.model_version],
              ["Config digest", <code key="d">{sc.config_digest}</code>],
              ["Writes observed state", sc.writes_observed_state ? "YES" : "no (a scenario never writes observed state)"],
              ["Target", sc.target ? `Deployment ${sc.target.deployment_id}: ${sc.target.ready_replicas} ready of ${sc.target.spec_replicas} replicas, resource version ${sc.target.resource_version}` : "none resolved"],
            ]} />
            <p>
              <Link className="btn small" to={`/simulation/${sc.scenario_id}`}>Open in the simulation lab</Link>
            </p>
          </div>
          <Inputs sc={sc} />
          <div className="grid-2">
            <Budget sc={sc} />
            <WhyNot scenarioId={sc.scenario_id} />
          </div>
          <Async state={reference} label="twin reference">
            {(ref) => <ForkForm key={sc.scenario_id} parent={sc} reference={ref} onCreated={(newId) => navigate(`/twin/${newId}`)} />}
          </Async>
        </>
      )}
    </Async>
  );
}

export function TwinStudioView({ id }: { id?: string }) {
  const { token } = useSession();
  const list = useAsync(() => listScenarios(), [token, id]);
  return (
    <section>
      <h1>Twin studio</h1>
      <p className="lede">What a scenario is made of: inputs read from the graph with their evidence, synthetic assumptions, overrides, and the connection budget that bounds replica counts.</p>
      <ScenarioPicker value={id ?? null} onChange={(next) => navigate(`/twin/${next}`)} reloadKey={list.data?.items.length ?? 0} />
      {id ? <ScenarioBody id={id} /> : (
        <div className="panel">
          <h2>All scenarios</h2>
          <Async state={list} label="scenarios">
            {(l) => (
              <DataTable caption="Scenarios" hideCaption rows={l.items} rowKey={(s) => s.scenario_id} empty="No scenario exists for this tenant yet. Create a baseline above."
                columns={[
                  { header: "Name", primary: true, cell: (s) => <Link to={`/twin/${s.scenario_id}`}>{s.name}</Link> },
                  { header: "Id", cell: (s) => <code>{s.scenario_id}</code> },
                  { header: "Forked from", cell: (s) => s.parent_id ?? `snapshot ${s.snapshot_id}` },
                  { header: "Created", cell: (s) => `${fmtTime(s.created_at)} by ${s.created_by}` },
                ]} />
            )}
          </Async>
        </div>
      )}
    </section>
  );
}
