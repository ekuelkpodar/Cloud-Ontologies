import { useMemo } from "react";
import { graphAnalytics, listResources } from "../api/endpoints";
import { Async, Note } from "../components/Async";
import { DataTable, KeyValues } from "../components/DataTable";
import { useAsync } from "../lib/useAsync";
import { useSession } from "../session";

interface Summary { node_count: number; edge_count: number; max_in_degree: number; edges_by_layer: Record<string, number> }
interface Ranking { ranking: { node: string; class: string; direct_dependents: number }[]; limitations: string[] }
interface Spectrum { operator: string; components: number; largest_component_nodes: number; largest_component_connectivity: number | null; exact: boolean; caveat: string | null }
interface Cut { sides: number[]; crossing_statements: number; crossing: { from: string; to: string; predicate: string }[]; meaning: string; exact: boolean }
interface Topology { bridge_count: number; cut_node_count: number; independent_cycles: number; cut_nodes: string[]; meaning: string }
interface Domains { domains: number; nodes_without_recorded_placement: number; exact: boolean; meaning: string; ranking: { domain: string; class: string; placed: number; domains_inside: number; relying_from_outside: number; relying_examples: string[] }[] }
interface Redundancy { sets: number; single_copy: number; sharing_one_placement: number; meaning: string;
  ranking: { group: string; class: string; by: string; copies: number; distinct_placements: number; copies_without_recorded_placement: number; concern: string | null; shared_placement: string | null }[] }
interface Communities { communities: number; single_node_communities: number; modularity: number; joined_pairs: number; pairs_between_communities: number; method: string; meaning: string;
  ranking: { community: number; nodes: number; examples: string[]; classes: Record<string, number> }[] }
interface Symmetry { cells: number; largest_cell: number; singletons: number; meaning: string; is_orbit_partition: boolean }

export function StructureView() {
  const { scopeKey, times } = useSession();
  const resources = useAsync(() => listResources({}, times, 200, 0), [scopeKey]);
  const all = useAsync(async () => {
    const [summary, ranking, spectrum, cut, topology, symmetry, domains, redundancy, communities] = await Promise.all([
      graphAnalytics<Summary>("summary", times), graphAnalytics<Ranking>("dependents_ranking", times), graphAnalytics<Spectrum>("spectrum", times),
      graphAnalytics<Cut>("weakest_cut", times), graphAnalytics<Topology>("topology", times), graphAnalytics<Symmetry>("symmetry", times),
      graphAnalytics<Domains>("failure_domains", times), graphAnalytics<Redundancy>("redundancy", times), graphAnalytics<Communities>("communities", times),
    ]);
    return { summary, ranking, spectrum, cut, topology, symmetry, domains, redundancy, communities };
  }, [scopeKey]);
  const labels = useMemo(() => new Map((resources.data?.items ?? []).map((r) => [r.id, r.label] as const)), [resources.data]);
  const name = (id: string) => labels.get(id) ?? id;
  const classes = useMemo(() => new Map((resources.data?.items ?? []).map((r) => [r.id, r.class] as const)), [resources.data]);
  const named = (id: string) => <>{name(id)} <span className="muted">{classes.get(id) ?? ""}</span></>;   // two resources can share a display name

  return (
    <section>
      <h1>Graph structure</h1>
      <p className="lede">Quantities computed from the shape of the recorded graph at the chosen times. They describe what has been recorded: none of them is a measurement of a system, a risk score or a prediction, and a relationship that was never recorded cannot appear in any of them.</p>
      <Async state={all} label="graph structure">
        {(d) => (
          <>
            <div className="panel" data-testid="structure-summary">
              <h2>Size and connectedness</h2>
              <KeyValues rows={[
                ["Resources and relationships", `${d.summary.node_count} resources, ${d.summary.edge_count} recorded relationships`],
                ["Separate pieces", `${d.spectrum.components} (the largest holds ${d.spectrum.largest_component_nodes} resources)`],
                ["Connectivity of the largest piece", d.spectrum.largest_component_connectivity === null ? "not computed" : `${d.spectrum.largest_component_connectivity.toFixed(4)} (0 means it falls apart; larger is more tightly joined)`],
                ["Single points in the structure", `${d.topology.cut_node_count} resources and ${d.topology.bridge_count} relationships whose removal splits a piece`],
                ["Independent loops", String(d.topology.independent_cycles)],
                ["Resources wired alike", `${d.symmetry.cells} groups; the largest has ${d.symmetry.largest_cell}; ${d.symmetry.singletons} resources are wired like no other`],
              ]} />
              <Note>{d.topology.meaning}</Note>
              <p className="muted">Computed on: {d.spectrum.operator}. {d.spectrum.exact ? "Exact for this graph." : "Approximate."} {d.spectrum.caveat ?? ""}</p>
            </div>

            <div className="panel" data-testid="structure-ranking">
              <DataTable<Ranking["ranking"][number]> caption="Most relied upon, by recorded direct dependents (service relationships)" rows={d.ranking.ranking.slice(0, 10)} rowKey={(r) => r.node} empty="No service relationship is recorded."
                columns={[
                  { header: "Resource", primary: true, cell: (r) => <>{name(r.node)} <span className="muted">{r.class}</span></> },
                  { header: "Direct dependents", cell: (r) => String(r.direct_dependents) },
                ]} />
              {d.ranking.limitations.slice(0, 2).map((line) => <Note key={line}>{line}</Note>)}
            </div>

            <div className="panel" data-testid="structure-cut">
              <h2>Where the largest piece is thinnest</h2>
              <p>A split into {d.cut.sides[0]} and {d.cut.sides[1]} resources is joined by {d.cut.crossing_statements} recorded relationship{d.cut.crossing_statements === 1 ? "" : "s"}{d.cut.exact ? "" : " (found by a heuristic; a thinner split may exist)"}.</p>
              <DataTable<Cut["crossing"][number]> caption="Relationships that join the two sides" rows={d.cut.crossing} rowKey={(r) => `${r.from}|${r.predicate}|${r.to}`} empty="None."
                columns={[
                  { header: "From", primary: true, cell: (r) => named(r.from) },
                  { header: "Relationship", cell: (r) => r.predicate },
                  { header: "To", cell: (r) => named(r.to) },
                ]} />
              <Note>{d.cut.meaning}</Note>
            </div>

            <div className="panel" data-testid="structure-domains">
              <h2>Regions and zones</h2>
              {d.domains.ranking.length === 0 ? <p>No placement in a region or zone is recorded, so nothing can be said about shared location. That is missing information, not an absence of shared location.</p> : (
                <DataTable<Domains["ranking"][number]> caption={`Recorded failure domains (${d.domains.domains})`} rows={d.domains.ranking} rowKey={(r) => r.domain} empty="None."
                  columns={[
                    { header: "Domain", primary: true, cell: (r) => <>{name(r.domain)}<div className="muted">{r.class}{r.domains_inside ? ` · ${r.domains_inside} domains inside` : ""}</div></> },
                    { header: "Recorded as placed there", cell: (r) => String(r.placed) },
                    { header: "Rely on those from elsewhere", cell: (r) => (r.relying_from_outside === 0 ? "none recorded" : <>{r.relying_from_outside}<div className="muted">{r.relying_examples.slice(0, 3).map(name).join(", ")}{r.relying_from_outside > 3 ? ", …" : ""}</div></>) },
                  ]} />
              )}
              <p>{d.domains.nodes_without_recorded_placement} resources have no recorded placement. They are not known to be outside these domains.</p>
              <Note>{d.domains.meaning}</Note>
            </div>

            <div className="panel" data-testid="structure-redundancy">
              <h2>Copies and where they are placed</h2>
              {d.redundancy.ranking.length === 0 ? <p>No set of interchangeable copies is recorded (pods of a replica set, hosts of a cluster, a store and its replicas). That is missing information, not a statement that nothing is replicated.</p> : (
                <DataTable<Redundancy["ranking"][number]> caption={`Recorded sets of copies (${d.redundancy.sets}); those with one copy or one shared placement first`}
                  rows={d.redundancy.ranking} rowKey={(r) => `${r.group}|${r.by}`} empty="None."
                  columns={[
                    { header: "Set", primary: true, cell: (r) => <>{name(r.group)}<div className="muted">{r.class}{r.by === "replicatesTo" ? " and its replicas" : ""}</div></> },
                    { header: "Copies recorded", cell: (r) => String(r.copies) },
                    { header: "Distinct placements", cell: (r) => (r.copies_without_recorded_placement === r.copies ? "none recorded" : <>{r.distinct_placements}{r.copies_without_recorded_placement ? <div className="muted">{r.copies_without_recorded_placement} with none recorded</div> : null}</>) },
                    { header: "To look at", cell: (r) => (r.concern === "single_copy" ? <strong>only one copy recorded</strong>
                      : r.concern === "all_copies_share_one_placement" ? <strong>all copies in {name(r.shared_placement ?? "")}</strong> : "—") },
                  ]} />
              )}
              <Note>{d.redundancy.meaning}</Note>
            </div>

            <div className="panel" data-testid="structure-communities">
              <h2>Groups tied closely together</h2>
              <p>{d.communities.communities} groups, {d.communities.single_node_communities} of them a single resource joined to nothing. {d.communities.pairs_between_communities} of {d.communities.joined_pairs} joined pairs cross between groups (modularity {d.communities.modularity.toFixed(2)}).</p>
              <DataTable<Communities["ranking"][number]> caption="Largest groups" rows={d.communities.ranking.filter((r) => r.nodes > 1).slice(0, 8)} rowKey={(r) => String(r.community)} empty="No group has more than one resource."
                columns={[
                  { header: "Resources", primary: true, cell: (r) => String(r.nodes) },
                  { header: "Mostly", cell: (r) => Object.entries(r.classes).map(([c, n]) => `${n} ${c}`).join(", ") },
                  { header: "For example", cell: (r) => r.examples.slice(0, 3).map(name).join(", ") },
                ]} />
              <p className="muted">{d.communities.method}. Direction of reliance is ignored. Another starting point can give a different grouping.</p>
              <Note>{d.communities.meaning}</Note>
            </div>

            <div className="panel">
              <h2>Resources wired alike</h2>
              <p>{d.symmetry.meaning}</p>
              {d.symmetry.is_orbit_partition ? null : <p className="muted">These groups are an upper bound: resources in one group look alike to this method but may still differ.</p>}
            </div>
          </>
        )}
      </Async>
    </section>
  );
}
