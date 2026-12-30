import { setTheme, useTheme } from "./theme";
import { useEffect, useState, type ReactNode } from "react";
import { InspectorProvider } from "./components/Inspector";
import { ProblemBanner } from "./components/ProblemBanner";
import { ClockIndicator, TimeControls } from "./components/TimeControls";
import { Link, matchPath, navigate, usePath } from "./lib/router";
import { DEMO_IDENTITIES, SessionProvider, useSession } from "./session";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { DependencyMapView } from "./views/DependencyMap";
import { BenchmarksView } from "./views/Benchmarks";
import { ExplorerView } from "./views/Explorer";
import { PlanningView } from "./views/Planning";
import { StructureView } from "./views/Structure";
import { TelemetryView } from "./views/Telemetry";
import { FailureScenariosView } from "./views/FailureScenarios";
import { HistoryView } from "./views/History";
import { CapabilitiesView } from "./views/Capabilities";
import { IncidentsView } from "./views/Incidents";
import { IntegrationsView } from "./views/Integrations";
import { PostureView } from "./views/Posture";
import { OntologyView } from "./views/Ontology";
import { QuestionsView } from "./views/Questions";
import { QualityView } from "./views/Quality";
import { StartView } from "./views/Start";
import { GovernanceView } from "./views/Governance";
import { SimulationLabView } from "./views/SimulationLab";
import { TwinStudioView } from "./views/TwinStudio";
import { UnavailableView } from "./views/Unavailable";
import type { Feature } from "./session";
import { useFeature } from "./session";

/** Renders a phase-2 view only when the running API publishes its backend; otherwise the honest "not available" panel. */
function Gate({ feature, children }: { feature: Feature; children: ReactNode }) {
  return useFeature(feature) === true ? <>{children}</> : <UnavailableView feature={feature} />;
}

/** The route table. To add a view: write it under views/ and add one entry here. */
interface Route { pattern: string; nav: string; base: string; group: string; icon: string; render: (params: Record<string, string>) => ReactNode }
const ROUTES: Route[] = [
  { pattern: "/", nav: "Start", base: "/", group: "Overview", icon: "home", render: () => <StartView /> },
  { pattern: "/ontology", nav: "Ontology", base: "/ontology", group: "Model", icon: "book", render: () => <OntologyView /> },
  { pattern: "/explorer", nav: "Cloud explorer", base: "/explorer", group: "Model", icon: "list", render: () => <ExplorerView /> },
  { pattern: "/map/:id?", nav: "Dependency map", base: "/map", group: "Model", icon: "graph", render: (p) => <DependencyMapView id={p.id} /> },
  { pattern: "/history", nav: "History", base: "/history", group: "Model", icon: "clock", render: () => <HistoryView /> },
  { pattern: "/structure", nav: "Graph structure", base: "/structure", group: "Model", icon: "grid", render: () => <StructureView /> },
  { pattern: "/twin/:id?", nav: "Twin studio", base: "/twin", group: "Plan", icon: "sliders", render: (p) => <Gate feature="twin"><TwinStudioView id={p.id} /></Gate> },
  { pattern: "/simulation/:id?", nav: "Simulation lab", base: "/simulation", group: "Plan", icon: "chart", render: (p) => <Gate feature="simulation"><SimulationLabView id={p.id} /></Gate> },
  { pattern: "/failure-scenarios", nav: "Failure scenarios", base: "/failure-scenarios", group: "Plan", icon: "graph", render: () => <FailureScenariosView /> },
  { pattern: "/planning", nav: "Planning studio", base: "/planning", group: "Plan", icon: "sliders", render: () => <PlanningView /> },
  { pattern: "/governance/:id?", nav: "Governance & audit", base: "/governance", group: "Plan", icon: "shield", render: (p) => <Gate feature="governance"><GovernanceView id={p.id} /></Gate> },
  { pattern: "/questions/:n?", nav: "Questions", base: "/questions", group: "Assure", icon: "question", render: (p) => <QuestionsView n={p.n} /> },
  { pattern: "/quality", nav: "Coverage & quality", base: "/quality", group: "Assure", icon: "check", render: () => <QualityView /> },
  { pattern: "/posture", nav: "Security posture", base: "/posture", group: "Assure", icon: "shield", render: () => <PostureView /> },
  { pattern: "/incidents", nav: "Incidents & drift", base: "/incidents", group: "Assure", icon: "clock", render: () => <IncidentsView /> },
  { pattern: "/ingestion", nav: "Ingestion & calibration", base: "/ingestion", group: "Assure", icon: "check", render: () => <TelemetryView /> },
  { pattern: "/benchmarks", nav: "Benchmarks", base: "/benchmarks", group: "Assure", icon: "check", render: () => <BenchmarksView /> },
  { pattern: "/integrations", nav: "Integrations", base: "/integrations", group: "Platform", icon: "plug", render: () => <IntegrationsView /> },
  { pattern: "/capabilities", nav: "Capabilities", base: "/capabilities", group: "Platform", icon: "grid", render: () => <CapabilitiesView /> },
];
const GROUPS = ["Overview", "Model", "Plan", "Assure", "Platform"];

/** Line icons drawn inline: nothing is fetched, and they are decoration only (the link text is the name). */
const ICONS: Record<string, string> = {
  home: "M3 9.5 10 3l7 6.5M5 8.5V17h10V8.5",
  book: "M4 4h5a2 2 0 0 1 2 2v11a2 2 0 0 0-2-2H4zM16 4h-3a2 2 0 0 0-2 2v11a2 2 0 0 1 2-2h3z",
  list: "M7 5h10M7 10h10M7 15h10M3.5 5h.01M3.5 10h.01M3.5 15h.01",
  graph: "M5 5.5a1.5 1.5 0 1 0 0-.01M15 5.5a1.5 1.5 0 1 0 0-.01M10 15.5a1.5 1.5 0 1 0 0-.01M6.4 5.5h7.2M6 6.8l3.2 7.4M14 6.8l-3.2 7.4",
  clock: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14M10 6v4l2.5 2",
  sliders: "M4 6h6M14 6h2M4 14h2M10 14h6M12 4v4M8 12v4",
  chart: "M3 17h14M5 14l3.5-4 3 2.5L16 6",
  shield: "M10 3 4 5.5v4.2c0 3.6 2.4 6.3 6 7.3 3.6-1 6-3.7 6-7.3V5.5zM7.5 10l1.8 1.8L12.8 8",
  question: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14M8 8.2a2 2 0 1 1 3 1.7c-.6.4-1 .8-1 1.6M10 14h.01",
  check: "M4 10.5 8 14.5 16 5.5",
  plug: "M7 3v4M13 3v4M5 7h10v2a5 5 0 0 1-10 0zM10 14v3",
  grid: "M4 4h5v5H4zM11 4h5v5h-5zM4 11h5v5H4zM11 11h5v5h-5z",
};
function Icon({ name }: { name: string }) {
  return (
    <svg className="icon" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={ICONS[name]} />
    </svg>
  );
}

function Sidebar({ current }: { current: Route | undefined }) {
  const [open, setOpen] = useState(false);
  const path = usePath();
  useEffect(() => setOpen(false), [path]);
  return (
    <aside className="sidebar">
      <div className="sidebar-head">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">U</span>
          <span className="brand-text">
            UCIO workspace <span className="brand-sub">offline demo · synthetic data</span>
          </span>
        </Link>
        <button type="button" className="btn nav-toggle" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen((o) => !o)}>
          Menu
        </button>
      </div>
      <nav id="main-nav" className={open ? "nav open" : "nav"} aria-label="Views">
        {GROUPS.map((g) => (
          <div className="nav-group" key={g}>
            <p className="nav-group-title" id={`nav-${g}`}>{g}</p>
            <ul aria-labelledby={`nav-${g}`}>
              {ROUTES.filter((r) => r.group === g).map((r) => (
                <li key={r.base}>
                  <Link to={r.base} aria-current={current === r ? "page" : undefined}>
                    <Icon name={r.icon} />
                    {r.nav}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </aside>
  );
}

function TopBar({ current }: { current: Route | undefined }) {
  const s = useSession();
  const path = usePath();
  const theme = useTheme();
  return (
    <header className="topbar">
      <div className="topbar-row">
        <p className="crumb" aria-hidden="true">
          {current ? (
            <>
              <span className="crumb-group">{current.group}</span>
              <span className="crumb-sep">/</span>
              <span className="crumb-page">{current.nav}</span>
            </>
          ) : null}
        </p>
        <ClockIndicator />
        <button type="button" className="btn small theme-toggle" aria-pressed={theme === "dark"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          Dark theme
        </button>
        <div className="identity">
          <label htmlFor="identity">Demo identity</label>
          <select id="identity" value={s.token} onChange={(e) => {
            s.setToken(e.target.value);
            if (current && current.base !== path) navigate(current.base); // ids in the URL belong to the previous tenant
          }}>
            {DEMO_IDENTITIES.map((i) => (
              <option key={i.token} value={i.token}>
                {i.label}
              </option>
            ))}
          </select>
          <span className="identity-who" role="status">
            {s.me.data ? (
              <>
                tenant <strong>{s.me.data.tenant}</strong> · roles {s.me.data.roles.join(", ")}
              </>
            ) : s.me.error ? (
              "identity not resolved"
            ) : (
              "resolving identity…"
            )}
          </span>
        </div>
      </div>
      <TimeControls />
    </header>
  );
}

function Shell() {
  const path = usePath();
  const s = useSession();
  let current: Route | undefined;
  let params: Record<string, string> = {};
  for (const r of ROUTES) {
    const m = matchPath(r.pattern, path);
    if (m) {
      current = r;
      params = m;
      break;
    }
  }
  useEffect(() => {
    document.title = `${current ? current.nav : "Not found"} · UCIO workspace (offline demo)`;
    document.getElementById("main")?.focus({ preventScroll: true });
  }, [current]);
  return (
    <div className="app">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <Sidebar current={current} />
      <div className="app-main">
        <TopBar current={current} />
        <main id="main" tabIndex={-1}>
          {s.me.error ? <ProblemBanner problem={s.me.error} onRetry={s.me.reload} context="Could not resolve the demo identity" /> : null}
          {s.clock.error ? <ProblemBanner problem={s.clock.error} onRetry={s.clock.reload} context="Could not read the clock" /> : null}
          {current ? (
            <ErrorBoundary key={path}>{current.render(params)}</ErrorBoundary>
          ) : (
            <section>
              <h1>Page not found</h1>
              <p>
                No view is registered for <code>{path}</code>. <Link to="/">Go to the start page</Link>.
              </p>
            </section>
          )}
        </main>
        <footer className="footer">
          Synthetic data on a fixed demo clock. No cloud provider, cluster or tenant is contacted; default mode is advise.
          {" "}<a href="/v1/docs">API reference</a> (served by this build, works offline).
        </footer>
      </div>
    </div>
  );
}

export function App() {
  return (
    <SessionProvider>
      <InspectorProvider>
        <Shell />
      </InspectorProvider>
    </SessionProvider>
  );
}
