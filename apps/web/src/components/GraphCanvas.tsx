import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import { useEffect, useRef } from "react";
import type { Edge, Resource } from "../api/types";
import { edgeQualifier } from "./ResourcePanel";

// Okabe–Ito colour-blind-safe set. Colour is a secondary cue: every node also prints its
// class, and the table alternative lists provider and class as text.
const PROVIDER_COLOURS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#999999"];
const KNOWN_PROVIDERS = ["catalog", "kubernetes", "aws", "azure", "gcp", "oci", "terraform", "billing"];

export function providerColour(provider: string, all: string[]): string {
  const known = KNOWN_PROVIDERS.indexOf(provider);
  const index = known >= 0 ? known : KNOWN_PROVIDERS.length + Math.max(0, all.filter((p) => !KNOWN_PROVIDERS.includes(p)).indexOf(provider));
  return PROVIDER_COLOURS[index % PROVIDER_COLOURS.length];
}

export const LINE_STYLE: Record<string, "solid" | "dashed" | "dotted"> = { declared: "solid", observed: "dashed", inferred: "dotted" };

function distances(center: string, edges: Edge[]): Map<string, number> {
  const adjacent = new Map<string, string[]>();
  for (const e of edges) {
    adjacent.set(e.subject, [...(adjacent.get(e.subject) ?? []), e.object]);
    adjacent.set(e.object, [...(adjacent.get(e.object) ?? []), e.subject]);
  }
  const dist = new Map([[center, 0]]);
  let frontier = [center];
  while (frontier.length) {
    const next: string[] = [];
    for (const n of frontier) for (const m of adjacent.get(n) ?? []) if (!dist.has(m)) { dist.set(m, (dist.get(n) ?? 0) + 1); next.push(m); }
    frontier = next;
  }
  return dist;
}

/** Cytoscape view of a neighbourhood. Pointer-only; the tables next to it are the keyboard and screen-reader path. */
export function GraphCanvas({ nodes, edges, center, onNodeTap, onEdgeTap }: {
  nodes: Resource[]; edges: Edge[]; center: string; onNodeTap: (id: string) => void; onEdgeTap: (assertionId: string) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const handlers = useRef({ onNodeTap, onEdgeTap });
  handlers.current = { onNodeTap, onEdgeTap };

  useEffect(() => {
    if (!host.current) return;
    const providers = Array.from(new Set(nodes.map((n) => n.provider))).sort();
    const dist = distances(center, edges);
    const maxDist = Math.max(1, ...dist.values());
    const elements: ElementDefinition[] = [
      ...nodes.map((n) => ({
        data: { id: n.id, label: `${n.label.length > 26 ? n.label.slice(0, 12) + "…" : n.label}\n${n.class}`, colour: providerColour(n.provider, providers), level: maxDist - (dist.get(n.id) ?? maxDist) + 1 },
        classes: [n.id === center ? "center" : "", n.present ? "" : "absent"].join(" "),
      })),
      ...edges.map((e, i) => {
        const q = edgeQualifier(e.details);
        return {
          data: { id: `e${i}`, source: e.subject, target: e.object, assertion: e.assertion_id, line: LINE_STYLE[e.evidence_kind] ?? "solid", label: `${e.predicate} · ${e.evidence_kind}${q ? ` · ${q}` : ""}` },
        };
      }),
    ];
    const cy = cytoscape({
      container: host.current,
      elements,
      minZoom: 0.2,
      maxZoom: 3,
      layout: { name: "concentric", concentric: (n) => n.data("level") as number, levelWidth: () => 1, minNodeSpacing: nodes.length > 30 ? 30 : 95, padding: 24, animate: false },
      style: [
        { selector: "node", style: { "background-color": "data(colour)", "border-width": 1.5, "border-color": "#1c2430", width: 22, height: 22, label: "data(label)", "font-size": 10, color: "#1c2430", "text-wrap": "wrap", "text-valign": "bottom", "text-margin-y": 4, "text-background-color": "#ffffff", "text-background-opacity": 0.85, "text-background-padding": "2px", "font-family": "system-ui, sans-serif" } },
        { selector: "node.center", style: { width: 34, height: 34, "border-width": 4, "font-weight": "bold", "font-size": 12 } },
        { selector: "node.absent", style: { "border-style": "dashed", "background-opacity": 0.35 } },
        { selector: "edge", style: { width: 1.8, "line-color": "#3b4656", "target-arrow-color": "#3b4656", "target-arrow-shape": "triangle", "arrow-scale": 1.2, "curve-style": "bezier", "control-point-step-size": 46, "line-style": "data(line)" as never, label: "data(label)", "font-size": 8, color: "#1c2430", "text-rotation": "autorotate", "text-background-color": "#ffffff", "text-background-opacity": 0.9, "text-background-padding": "1px", "font-family": "system-ui, sans-serif" } },
        { selector: "edge:active, node:active", style: { "overlay-opacity": 0.15 } },
      ],
    });
    cy.on("tap", "node", (evt) => handlers.current.onNodeTap(evt.target.id()));
    cy.on("tap", "edge", (evt) => handlers.current.onEdgeTap(evt.target.data("assertion")));
    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [nodes, edges, center]);

  return (
    <div className="graph-frame">
      <div ref={host} className="graph-canvas" role="img" aria-label={`Graph of ${nodes.length} resources and ${edges.length} relationships. The same content is in the relationships table below.`} />
      <div className="graph-tools">
        <button type="button" className="btn small" onClick={() => cyRef.current?.fit(undefined, 24)}>Fit graph</button>
        <button type="button" className="btn small" onClick={() => cyRef.current?.zoom({ level: (cyRef.current.zoom() || 1) * 1.25, renderedPosition: { x: (host.current?.clientWidth ?? 0) / 2, y: (host.current?.clientHeight ?? 0) / 2 } })}>Zoom in</button>
        <button type="button" className="btn small" onClick={() => cyRef.current?.zoom({ level: (cyRef.current.zoom() || 1) / 1.25, renderedPosition: { x: (host.current?.clientWidth ?? 0) / 2, y: (host.current?.clientHeight ?? 0) / 2 } })}>Zoom out</button>
      </div>
    </div>
  );
}

export function GraphLegend({ providers }: { providers: string[] }) {
  return (
    <div className="legend" aria-label="Graph legend">
      <div>
        <strong>Edges</strong> (arrow points from consumer to provider)
        <ul>
          {(["declared", "observed", "inferred"] as const).map((k) => (
            <li key={k}>
              <svg width="44" height="10" aria-hidden="true" focusable="false">
                <line x1="2" y1="5" x2="34" y2="5" stroke="#3b4656" strokeWidth="2" strokeDasharray={k === "declared" ? undefined : k === "observed" ? "6 4" : "1.5 3"} />
                <path d="M34 1 L42 5 L34 9 Z" fill="#3b4656" />
              </svg>
              {k} = {LINE_STYLE[k]} line
            </li>
          ))}
        </ul>
      </div>
      <div>
        <strong>Nodes</strong> (colour = source provider; class is printed under each node)
        <ul>
          {providers.map((p) => (
            <li key={p}>
              <span className="swatch" style={{ background: providerColour(p, providers) }} aria-hidden="true" />
              {p}
            </li>
          ))}
          <li>
            <span className="swatch swatch-absent" aria-hidden="true" />
            dashed outline = no recorded state at this time
          </li>
          <li>
            <span className="swatch swatch-center" aria-hidden="true" />
            thick outline = centre
          </li>
        </ul>
      </div>
    </div>
  );
}
