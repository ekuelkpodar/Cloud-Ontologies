import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import { useEffect, useRef } from "react";
import { token, useTheme } from "../theme";
import type { Edge, Resource } from "../api/types";
import { edgeQualifier } from "./ResourcePanel";

// Okabe–Ito colour-blind-safe set. Colour is a secondary cue: every node also prints its
// class, and the table alternative lists provider and class as text.
const FAMILY_COLOURS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442"];
const OTHER_COLOUR = "#999999";

/** Colour of a resource family in this view: the first seven families (alphabetically) get a colour of their own, any further ones share grey. */
export function familyColour(family: string, all: string[]): string {
  const index = all.indexOf(family);
  return index >= 0 && index < FAMILY_COLOURS.length ? FAMILY_COLOURS[index] : OTHER_COLOUR;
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
  const theme = useTheme(); // the canvas is redrawn when the theme changes: it cannot read CSS variables itself

  useEffect(() => {
    if (!host.current) return;
    const families = Array.from(new Set(nodes.map((n) => n.family))).sort();
    const dist = distances(center, edges);
    const maxDist = Math.max(1, ...dist.values());
    const elements: ElementDefinition[] = [
      ...nodes.map((n) => ({
        data: { id: n.id, label: `${n.label.length > 26 ? n.label.slice(0, 12) + "…" : n.label}\n${n.class}`, colour: familyColour(n.family, families), level: maxDist - (dist.get(n.id) ?? maxDist) + 1 },
        classes: [n.id === center ? "center" : "", n.present ? "" : "absent"].join(" "),
      })),
      ...edges.map((e, i) => {
        const q = edgeQualifier(e.details);
        return {
          data: { id: `e${i}`, source: e.subject, target: e.object, assertion: e.assertion_id, line: LINE_STYLE[e.evidence_kind] ?? "solid", label: `${e.predicate} · ${e.evidence_kind}${q ? ` · ${q}` : ""}` },
        };
      }),
    ];
    const ink = token("--ink", "#1c2430");
    const edgeInk = token("--edge", "#3b4656");
    const paper = token("--surface", "#ffffff");
    host.current.dataset.ink = ink; // which theme this drawing was made for (read by the browser test)
    const cy = cytoscape({
      container: host.current,
      elements,
      minZoom: 0.2,
      maxZoom: 3,
      layout: { name: "concentric", concentric: (n) => n.data("level") as number, levelWidth: () => 1, minNodeSpacing: nodes.length > 30 ? 30 : 95, padding: 24, animate: false },
      style: [
        { selector: "node", style: { "background-color": "data(colour)", "border-width": 1.5, "border-color": ink, width: 22, height: 22, label: "data(label)", "font-size": 10, color: ink, "text-wrap": "wrap", "text-valign": "bottom", "text-margin-y": 4, "text-background-color": paper, "text-background-opacity": 0.85, "text-background-padding": "2px", "font-family": "system-ui, sans-serif" } },
        { selector: "node.center", style: { width: 34, height: 34, "border-width": 4, "font-weight": "bold", "font-size": 12 } },
        { selector: "node.absent", style: { "border-style": "dashed", "background-opacity": 0.35 } },
        { selector: "edge", style: { width: 1.8, "line-color": edgeInk, "target-arrow-color": edgeInk, "target-arrow-shape": "triangle", "arrow-scale": 1.2, "curve-style": "bezier", "control-point-step-size": 46, "line-style": "data(line)" as never, label: "data(label)", "font-size": 8, color: ink, "text-rotation": "autorotate", "text-background-color": paper, "text-background-opacity": 0.9, "text-background-padding": "1px", "font-family": "system-ui, sans-serif" } },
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
  }, [nodes, edges, center, theme]);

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

export function GraphLegend({ families }: { families: string[] }) {
  return (
    <div className="legend" aria-label="Graph legend">
      <div>
        <strong>Edges</strong> (arrow points from consumer to provider)
        <ul>
          {(["declared", "observed", "inferred"] as const).map((k) => (
            <li key={k}>
              <svg width="44" height="10" aria-hidden="true" focusable="false">
                <line x1="2" y1="5" x2="34" y2="5" style={{ stroke: "var(--edge)" }} strokeWidth="2" strokeDasharray={k === "declared" ? undefined : k === "observed" ? "6 4" : "1.5 3"} />
                <path d="M34 1 L42 5 L34 9 Z" style={{ fill: "var(--edge)" }} />
              </svg>
              {k} = {LINE_STYLE[k]} line
            </li>
          ))}
        </ul>
      </div>
      <div>
        <strong>Nodes</strong> (colour = resource family; class is printed under each node, source provider is in the table)
        <ul>
          {families.slice(0, FAMILY_COLOURS.length).map((f) => (
            <li key={f}>
              <span className="swatch" style={{ background: familyColour(f, families) }} aria-hidden="true" />
              {f}
            </li>
          ))}
          {families.length > FAMILY_COLOURS.length ? (
            <li>
              <span className="swatch" style={{ background: OTHER_COLOUR }} aria-hidden="true" />
              other families: {families.slice(FAMILY_COLOURS.length).join(", ")}
            </li>
          ) : null}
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
