import { useEffect, useMemo, useState } from "react";
import { getImpact, getNeighborhood, getPath, getResource, listResources } from "../api/endpoints";
import type { Dependency, Edge, Resource } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { EvidenceBadge, StatusBadge } from "../components/Badges";
import { DataTable } from "../components/DataTable";
import { GraphCanvas, GraphLegend } from "../components/GraphCanvas";
import { ClaimButton, useInspector } from "../components/Inspector";
import { edgeQualifier } from "../components/ResourcePanel";
import { navigate } from "../lib/router";
import { findDefaultSubject } from "../lib/subject";
import { fmtInterval, fmtTime } from "../lib/time";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

const MAX_UNAVAILABLE = 20;

function WhatIf({ nodes, center }: { nodes: Resource[]; center: string }) {
  const { times, scopeKey } = useSession();
  const [down, setDown] = useState<string[]>([]);
  const ids = nodes.map((n) => n.id).join(",");
  useEffect(() => setDown((d) => d.filter((x) => ids.split(",").includes(x))), [ids]);
  const impact = useAsync(() => getImpact(down, times), [scopeKey, down.join(",")]);
  const candidates = nodes.filter((n) => n.id !== center && n.present);
  const toggle = (id: string) => setDown((d) => (d.includes(id) ? d.filter((x) => x !== id) : d.length < MAX_UNAVAILABLE ? [...d, id] : d));

  return (
    <div className="panel">
      <h2>What-if: mark neighbours unavailable</h2>
      <Note>Structural what-if; nothing is written. It evaluates declared dependencies only and says nothing about capacity.</Note>
      {candidates.length === 0 ? <Empty>No neighbour with recorded state at this time.</Empty> : (
        <fieldset className="checks">
          <legend>Unavailable resources ({down.length} selected, at most {MAX_UNAVAILABLE})</legend>
          {candidates.map((n) => (
            <label key={n.id}>
              <input type="checkbox" checked={down.includes(n.id)} onChange={() => toggle(n.id)} /> {n.label} <span className="muted">({n.class})</span>
            </label>
          ))}
        </fieldset>
      )}
      {down.length > 0 ? <p><button type="button" className="btn small" onClick={() => setDown([])}>Clear selection</button></p> : null}
      <Async state={impact} label="capability impact">
        {(r) => (
          <>
            <p className="muted">
              {r.unavailable.length === 0 ? "Baseline (nothing marked unavailable)" : `With ${r.unavailable.map((u) => u.label).join(", ")} unavailable`} · valid {fmtTime(r.valid_at)} · known {fmtTime(r.known_at)}
            </p>
            {r.capabilities.length === 0 ? <Empty>No business capability is recorded for this tenant at this time.</Empty> : null}
            {r.capabilities.map((c) => (
              <div key={c.capability} className="capability" data-testid="capability">
                <h3>
                  {c.label} <StatusBadge value={c.state} />
                </h3>
                {c.supporters.length === 0 ? <Empty>No supporting service function is declared, so the impact is unknown.</Empty> : (
                  <ul className="plain">
                    {c.supporters.map((s) => (
                      <li key={s.supports_assertion}>
                        <strong>{s.label}</strong>
                        {s.function ? ` (${s.function})` : ""}: <StatusBadge value={s.state} />
                        {s.reasons.length ? (
                          <ul>
                            {s.reasons.map((reason) => <li key={reason}>{reason}</li>)}
                          </ul>
                        ) : <span className="muted"> no reason recorded (no declared dependency is affected)</span>}
                        {s.contested.length ? <p className="muted">Contested dependency strength: {s.contested.map((x) => Object.entries(x.claimed_strengths).map(([src, v]) => `${src} says ${v}`).join(", ")).join("; ")}.</p> : null}
                        {s.evidence.length ? <p>Evidence: {s.evidence.map((id) => <ClaimButton key={id} id={id} />)}</p> : null}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
            <ul className="plain muted">
              {r.limitations.map((l) => <li key={l}>Limitation: {l}</li>)}
            </ul>
          </>
        )}
      </Async>
    </div>
  );
}

/** The shortest chain of recorded statements from the centre to another resource; every hop opens its claim. */
function PathFinder({ center }: { center: string }) {
  const { times, scopeKey } = useSession();
  const [target, setTarget] = useState("");
  useEffect(() => setTarget(""), [center, scopeKey]);
  const all = useAsync(() => listResources({}, times, 200, 0), [scopeKey]);
  const options = useMemo(() => (all.data?.items ?? []).filter((r) => r.id !== center && r.present).map((r) => ({ id: r.id, label: `${r.label} · ${r.class}` }))
    .sort((x, y) => x.label.localeCompare(y.label)), [all.data, center]);
  const path = useAsync(() => (target ? getPath(center, target, times) : Promise.resolve(null)), [center, target, scopeKey]);
  return (
    <div className="panel" data-testid="path-finder">
      <h2>Shortest supporting path</h2>
      <div className="filters">
        <div>
          <label htmlFor="path-target">From the centre to</label>
          <select id="path-target" value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Choose a resource…</option>
            {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
          </select>
        </div>
      </div>
      {target ? (
        <Async state={path} label="path">
          {(p) => (p === null ? null : !p.found ? <Empty>No chain of at most 12 statements links {p.source.label} and {p.target.label} at this time.</Empty> : (
            <>
              <p className="muted">{p.length} statement(s) link {p.source.label} and {p.target.label} · valid {fmtTime(p.valid_at)} · known {fmtTime(p.known_at)}.</p>
              <ol className="path-hops">
                {p.hops.map((h) => (
                  <li key={h.statement.assertion_id}>
                    {h.from_label} {h.direction === "forward" ? "—" : "←"}{h.statement.predicate}{h.direction === "forward" ? "→" : "—"} {h.to_label}{" "}
                    <EvidenceBadge kind={h.statement.evidence_kind} /> <span className="muted">{h.statement.source}</span>{" "}
                    <ClaimButton id={h.statement.assertion_id} label={`Inspect ${h.statement.predicate} claim`} />
                  </li>
                ))}
              </ol>
              <ul className="plain muted">{p.limitations.map((l) => <li key={l}>Limitation: {l}</li>)}</ul>
            </>
          ))}
        </Async>
      ) : <p className="muted">Pick a resource to see which recorded statements connect it to the centre.</p>}
    </div>
  );
}

function MapBody({ id }: { id: string }) {
  const { times, scopeKey } = useSession();
  const { openResource, openClaim } = useInspector();
  const [depth, setDepth] = useState(1);
  const [direction, setDirection] = useState("both");
  const hood = useAsync(() => getNeighborhood(id, depth, times, direction), [id, depth, scopeKey, direction]);
  const detail = useAsync(() => getResource(id, times), [id, scopeKey]);
  const centreId = hood.data?.center ?? id;   // an id absorbed by a merge is answered with the surviving record
  const centre = hood.data?.nodes.find((n) => n.id === centreId);
  const families = useMemo(() => Array.from(new Set((hood.data?.nodes ?? []).map((n) => n.family))).sort(), [hood.data]);
  const onNode = (nodeId: string) => (nodeId === centreId ? openResource(nodeId) : navigate(`/map/${encodeURIComponent(nodeId)}`));

  return (
    <>
      <form className="filters" onSubmit={(e) => e.preventDefault()}>
        <div>
          <label htmlFor="depth">Neighbourhood depth</label>
          <select id="depth" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
            <option value={1}>1 (direct)</option>
            <option value={2}>2</option>
            <option value={3}>3</option>
          </select>
        </div>
        <div>
          <label htmlFor="direction">Direction</label>
          <select id="direction" value={direction} onChange={(e) => setDirection(e.target.value)}>
            <option value="both">Both directions</option>
            <option value="out">What the centre relies on (outgoing)</option>
            <option value="in">What relies on the centre (incoming)</option>
          </select>
        </div>
        <div className="filter-actions">
          <button type="button" className="btn" onClick={() => openResource(centreId)}>Details of the centre</button>
        </div>
      </form>

      <Async state={hood} label="neighbourhood">
        {(g) => {
          const kinds = g.edges.reduce<Record<string, number>>((acc, e) => ({ ...acc, [e.evidence_kind]: (acc[e.evidence_kind] ?? 0) + 1 }), {});
          return (
            <>
              <h2 className="map-title">
                {centre?.label ?? id} <span className="muted">{centre ? `· ${centre.class}` : ""}</span>
              </h2>
              {g.requested ? <Note>You asked for <code>{g.requested}</code>, which was merged into this record.</Note> : null}
              <p className="muted" data-testid="map-summary">
                {g.nodes.length} resources, {g.edges.length} relationships ({["declared", "observed", "inferred"].map((k) => `${kinds[k] ?? 0} ${k}`).join(", ")}) · valid {fmtTime(g.valid_at)} · known {fmtTime(g.known_at)} · owner: {g.owner.label ?? g.owner.status}
              </p>
              {!(kinds.observed || kinds.inferred) ? <Note>No observed or inferred relationship is valid at this valid/knowledge time. Trace-derived edges only exist for the window in which calls were observed; move the valid time to see them.</Note> : null}
              {g.truncated ? <Note kind="warn">This neighbourhood was cut at {g.nodes.length} resources; more exist within this depth. Reduce the depth or follow one direction.</Note> : null}
              {g.unresolved.length ? <Note kind="warn">{g.unresolved.length} relationship(s) point to a resource this tenant has no record of; they are not drawn and never joined to another tenant.</Note> : null}
              <div className="map-layout">
                <GraphCanvas nodes={g.nodes} edges={g.edges} center={centreId} onNodeTap={onNode} onEdgeTap={openClaim} />
                <GraphLegend families={families} />
              </div>
              <p className="muted">Click a node to recentre (click the centre for its details); click an edge to inspect the claim. The tables below hold the same content and work with the keyboard.</p>

              <PathFinder center={centreId} />

              <div className="panel">
                <h2>Relationships (table alternative)</h2>
                <DataTable<Edge> caption="Relationships in this neighbourhood" hideCaption rows={g.edges} rowKey={(e, i) => e.assertion_id + i} empty="No relationship at this time."
                  columns={[
                    { header: "From (consumer)", cell: (e) => e.subject_label, primary: true },
                    { header: "Relation", cell: (e) => e.predicate },
                    { header: "To (provider)", cell: (e) => e.object_label },
                    { header: "Evidence", cell: (e) => <EvidenceBadge kind={e.evidence_kind} /> },
                    { header: "Qualifier", cell: (e) => edgeQualifier(e.details) || "—" },
                    { header: "Source", cell: (e) => e.source },
                    { header: "Valid", cell: (e) => fmtInterval(e.valid_from, e.valid_to) },
                    { header: "Claim", cell: (e) => <ClaimButton id={e.assertion_id} label={`Inspect ${e.predicate} claim`} /> },
                  ]} />
              </div>

              <div className="panel">
                <h2>Resources (table alternative)</h2>
                <DataTable<Resource> caption="Resources in this neighbourhood" hideCaption rows={g.nodes} rowKey={(n) => n.id} empty="No resources."
                  columns={[
                    { header: "Resource", cell: (n) => n.label, primary: true },
                    { header: "Type", cell: (n) => n.class },
                    { header: "Provider", cell: (n) => n.provider },
                    { header: "State", cell: (n) => (n.present ? "recorded" : "no recorded state") },
                    { header: "Actions", cell: (n) => (
                      <span className="row-actions">
                        {n.id === centreId ? <span className="muted">centre</span> : <button type="button" className="btn small" onClick={() => navigate(`/map/${encodeURIComponent(n.id)}`)}>Recentre</button>}
                        <button type="button" className="btn small" onClick={() => openResource(n.id)}>Details</button>
                      </span>
                    ) },
                  ]} />
              </div>

              <WhatIf nodes={g.nodes} center={centreId} />
            </>
          );
        }}
      </Async>

      <div className="panel">
        <h2>Declared dependencies of the centre</h2>
        <Async state={detail} label="declared dependencies">
          {(d) => (
            <DataTable<Dependency> caption="Declared dependencies" hideCaption rows={d.dependencies} rowKey={(x) => x.provider + x.condition} empty="No dependency is declared for this resource at this time."
              columns={[
                { header: "Depends on", cell: (x) => x.provider_label, primary: true },
                { header: "Strength", cell: (x) => (x.contested ? `${x.strength} (contested: ${Object.entries(x.claimed_strengths).map(([s, v]) => `${s} says ${v}`).join(", ")})` : x.strength) },
                { header: "For function", cell: (x) => x.condition || "any" },
                { header: "Fallback", cell: (x) => x.fallback_label ?? "none declared" },
                { header: "Capacity condition", cell: (x) => x.capacity_condition ?? "—" },
                { header: "Claims", cell: (x) => <span className="row-actions">{x.assertions.map((a) => <ClaimButton key={a} id={a} />)}</span> },
              ]} />
          )}
        </Async>
      </div>
    </>
  );
}

export function DependencyMapView({ id }: { id?: string }) {
  const { times, scopeKey } = useSession();
  const fallback = useAsync(id ? null : () => findDefaultSubject(times), [id, scopeKey]);
  return (
    <section>
      <h1>Dependency map</h1>
      <p className="lede">Relationships around one resource, by evidence kind, at the chosen valid and knowledge times.</p>
      {id ? <MapBody id={id} /> : (
        <Async state={fallback} label="default resource">
          {(subject) => subject ? <MapBody id={subject.id} /> : <Empty>No default resource (a Microservice labelled “Booking API”) exists for this tenant at this time. Pick a resource in the Cloud explorer and choose “Open in dependency map”.</Empty>}
        </Async>
      )}
    </section>
  );
}
