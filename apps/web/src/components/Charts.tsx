// Hand-rolled SVG line chart (no chart library). Rules followed: one y-axis per chart, 2px
// lines, at most two hues (validated colour-blind-safe pair) plus line patterns, a legend for
// >= 2 series, labelled reference lines, a hover crosshair with values, and a table view.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

export const SERIES_COLOURS = ["#0072B2", "#D55E00"] as const;

export interface ChartSeries {
  name: string;
  points: { x: number; y: number | null }[];
  colour?: 0 | 1;
  dashed?: boolean;
  /** Draw as steps (values held until the next point), for counts such as pods. */
  step?: boolean;
}
export interface ChartBand { name: string; points: { x: number; low: number; high: number }[]; colour?: 0 | 1 }

export function niceMax(v: number): number {
  if (v <= 0) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (v <= m * pow) return m * pow;
  return 10 * pow;
}

function useWidth(): [React.RefObject<HTMLDivElement>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => setWidth(Math.floor(el.clientWidth));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width];
}

export function LineChart({ title, unit, xLabel, xFormat, yFormat, series, band, refLines = [], vLine, height = 200, caption, yMax }: {
  title: string;
  /** Unit of the y-axis, always shown. */
  unit: string;
  xLabel: string;
  xFormat: (x: number) => string;
  yFormat?: (y: number) => string;
  series: ChartSeries[];
  band?: ChartBand;
  refLines?: { y: number; label: string }[];
  vLine?: { x: number; label: string };
  height?: number;
  /** Fix the top of the y-axis, so several charts placed side by side share one scale. */
  yMax?: number;
  /** Provenance line under the chart, e.g. "synthetic simulation". */
  caption?: ReactNode;
}) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const fy = yFormat ?? ((y: number) => (y === 0 ? "0" : Math.abs(y) >= 100 ? y.toFixed(0) : Math.abs(y) >= 10 ? y.toFixed(1) : y.toFixed(2)));

  const model = useMemo(() => {
    const xs = Array.from(new Set([...series.flatMap((s) => s.points.map((p) => p.x)), ...(band?.points.map((p) => p.x) ?? [])])).sort((a, b) => a - b);
    const ys = [...series.flatMap((s) => s.points.map((p) => p.y).filter((y): y is number => y !== null)), ...(band?.points.map((p) => p.high) ?? []), ...refLines.map((r) => r.y)];
    return { xs, x0: xs[0] ?? 0, x1: xs[xs.length - 1] ?? 1, yMax: yMax ?? niceMax(Math.max(0, ...ys) * 1.05) };
  }, [series, band, refLines, yMax]);

  const m = { l: 46, r: 12, t: 10, b: 34 };
  const w = Math.max(width, 240);
  const pw = w - m.l - m.r;
  const ph = height - m.t - m.b;
  const sx = (x: number) => m.l + (model.x1 === model.x0 ? 0 : ((x - model.x0) / (model.x1 - model.x0)) * pw);
  const sy = (y: number) => m.t + ph - (y / model.yMax) * ph;
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * model.yMax);
  const tickCount = pw < 360 ? 3 : 5;
  const xTicks = Array.from({ length: tickCount + 1 }, (_, i) => model.x0 + ((model.x1 - model.x0) * i) / tickCount);

  const path = (s: ChartSeries) => {
    let d = "";
    let pen = false;
    let prevY = 0;
    for (const p of s.points) {
      if (p.y === null) {
        pen = false;
        continue;
      }
      const X = sx(p.x).toFixed(1);
      const Y = sy(p.y).toFixed(1);
      d += pen ? (s.step ? `H${X}V${Y}` : `L${X} ${Y}`) : `M${X} ${Y}`;
      pen = true;
      prevY = p.y;
    }
    void prevY;
    return d;
  };
  const bandPath = band && band.points.length > 1
    ? `M${band.points.map((p) => `${sx(p.x).toFixed(1)} ${sy(p.high).toFixed(1)}`).join("L")}L${[...band.points].reverse().map((p) => `${sx(p.x).toFixed(1)} ${sy(p.low).toFixed(1)}`).join("L")}Z`
    : null;

  const onMove = (clientX: number, target: SVGSVGElement) => {
    const rect = target.getBoundingClientRect();
    const x = model.x0 + ((clientX - rect.left - m.l) / pw) * (model.x1 - model.x0);
    let best = 0;
    for (let i = 1; i < model.xs.length; i++) if (Math.abs(model.xs[i] - x) < Math.abs(model.xs[best] - x)) best = i;
    setHover(model.xs.length ? best : null);
  };
  const hx = hover !== null ? model.xs[hover] : null;
  const valueAt = (s: ChartSeries, x: number) => s.points.find((p) => p.x === x)?.y ?? null;
  const bandAt = (x: number) => band?.points.find((p) => p.x === x);
  const empty = model.xs.length === 0;

  return (
    <figure className="chart">
      <figcaption>
        <strong>{title}</strong> <span className="muted">({unit})</span>
      </figcaption>
      {series.length + (band ? 1 : 0) + refLines.length > 1 ? (
        <ul className="chart-legend">
          {series.map((s) => (
            <li key={s.name}>
              <svg width="28" height="8" aria-hidden="true" focusable="false">
                <line x1="1" y1="4" x2="27" y2="4" stroke={SERIES_COLOURS[s.colour ?? 0]} strokeWidth="2" strokeDasharray={s.dashed ? "5 3" : undefined} />
              </svg>
              {s.name} ({s.dashed ? "dashed" : "solid"})
            </li>
          ))}
          {band ? (
            <li>
              <svg width="28" height="10" aria-hidden="true" focusable="false">
                <rect x="1" y="1" width="26" height="8" fill={SERIES_COLOURS[band.colour ?? 0]} opacity="0.18" />
              </svg>
              {band.name} (shaded)
            </li>
          ) : null}
          {refLines.map((r) => (
            <li key={r.label}>
              <svg width="28" height="8" aria-hidden="true" focusable="false">
                <line x1="1" y1="4" x2="27" y2="4" style={{ stroke: "var(--ink)" }} strokeWidth="1.5" strokeDasharray="2 3" />
              </svg>
              {r.label} (dotted)
            </li>
          ))}
        </ul>
      ) : null}
      <div ref={ref} className="chart-plot">
        {empty ? (
          <p className="empty">No data points to draw.</p>
        ) : width > 0 ? (
          <svg width={w} height={height} role="img" aria-label={`${title}, in ${unit}. The values are in the data table below the chart.`}
            onMouseMove={(e) => onMove(e.clientX, e.currentTarget)} onMouseLeave={() => setHover(null)}
            onTouchStart={(e) => onMove(e.touches[0].clientX, e.currentTarget)} onTouchMove={(e) => onMove(e.touches[0].clientX, e.currentTarget)}>
            {yTicks.map((t) => (
              <g key={t}>
                <line x1={m.l} x2={m.l + pw} y1={sy(t)} y2={sy(t)} style={{ stroke: "var(--grid)" }} strokeWidth="1" />
                <text x={m.l - 6} y={sy(t) + 4} textAnchor="end" fontSize="11" style={{ fill: "var(--muted)" }}>{fy(t)}</text>
              </g>
            ))}
            {xTicks.map((t, i) => (
              <text key={i} x={sx(t)} y={m.t + ph + 15} textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"} fontSize="11" style={{ fill: "var(--muted)" }}>{xFormat(t)}</text>
            ))}
            <text x={m.l + pw / 2} y={height - 3} textAnchor="middle" fontSize="11" style={{ fill: "var(--muted)" }}>{xLabel}</text>
            <line x1={m.l} x2={m.l + pw} y1={sy(0)} y2={sy(0)} style={{ stroke: "var(--axis)" }} strokeWidth="1" />
            {bandPath ? <path d={bandPath} fill={SERIES_COLOURS[band?.colour ?? 0]} opacity="0.18" /> : null}
            {refLines.map((r) => (
              <g key={r.label}>
                <line x1={m.l} x2={m.l + pw} y1={sy(r.y)} y2={sy(r.y)} style={{ stroke: "var(--ink)" }} strokeWidth="1.5" strokeDasharray="2 3" />
                <text x={m.l + pw - 2} y={sy(r.y) - 4} textAnchor="end" fontSize="11" style={{ fill: "var(--ink)" }}>{r.label}</text>
              </g>
            ))}
            {vLine && vLine.x >= model.x0 && vLine.x <= model.x1 ? (
              <g>
                <line x1={sx(vLine.x)} x2={sx(vLine.x)} y1={m.t} y2={m.t + ph} style={{ stroke: "var(--axis)" }} strokeWidth="1" />
                <text x={sx(vLine.x) + 4} y={m.t + 10} fontSize="11" style={{ fill: "var(--ink)" }}>{vLine.label}</text>
              </g>
            ) : null}
            {series.map((s) => (
              <path key={s.name} d={path(s)} fill="none" stroke={SERIES_COLOURS[s.colour ?? 0]} strokeWidth="2" strokeDasharray={s.dashed ? "5 3" : undefined} strokeLinejoin="round" />
            ))}
            {hx !== null ? (
              <g>
                <line x1={sx(hx)} x2={sx(hx)} y1={m.t} y2={m.t + ph} style={{ stroke: "var(--ink)" }} strokeWidth="1" />
                {series.map((s) => {
                  const v = valueAt(s, hx);
                  return v === null ? null : <circle key={s.name} cx={sx(hx)} cy={sy(v)} r="4" fill={SERIES_COLOURS[s.colour ?? 0]} stroke="#fff" strokeWidth="2" />;
                })}
              </g>
            ) : null}
          </svg>
        ) : null}
        {hx !== null ? (
          <div className="chart-tip" style={sx(hx) > w / 2 ? { right: w - sx(hx) + 8 } : { left: sx(hx) + 8 }}>
            <strong>{xFormat(hx)}</strong>
            {series.map((s) => {
              const v = valueAt(s, hx);
              return v === null ? null : <div key={s.name}>{s.name}: {fy(v)} {unit}</div>;
            })}
            {bandAt(hx) ? <div>{band?.name}: {fy(bandAt(hx)!.low)}–{fy(bandAt(hx)!.high)} {unit}</div> : null}
          </div>
        ) : null}
      </div>
      {caption ? <p className="muted chart-caption">{caption}</p> : null}
      {!empty ? (
        <details className="chart-table">
          <summary>Show the data as a table</summary>
          <div className="table-wrap" role="region" aria-label={`${title}: data table`} tabIndex={0}>
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">{xLabel}</th>
                  {series.map((s) => <th key={s.name} scope="col">{s.name} ({unit})</th>)}
                  {band ? <th scope="col">{band.name} ({unit})</th> : null}
                </tr>
              </thead>
              <tbody>
                {model.xs.map((x) => (
                  <tr key={x}>
                    <th scope="row">{xFormat(x)}</th>
                    {series.map((s) => {
                      const v = valueAt(s, x);
                      return <td key={s.name}>{v === null ? "—" : fy(v)}</td>;
                    })}
                    {band ? <td>{bandAt(x) ? `${fy(bandAt(x)!.low)}–${fy(bandAt(x)!.high)}` : "—"}</td> : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
    </figure>
  );
}
