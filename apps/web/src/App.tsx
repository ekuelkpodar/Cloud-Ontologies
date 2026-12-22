import { useEffect, useState, type ReactNode } from "react";
import { InspectorProvider } from "./components/Inspector";
import { ProblemBanner } from "./components/ProblemBanner";
import { ClockIndicator, TimeControls } from "./components/TimeControls";
import { Link, matchPath, navigate, usePath } from "./lib/router";
import { DEMO_IDENTITIES, SessionProvider, useSession } from "./session";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { DependencyMapView } from "./views/DependencyMap";
import { ExplorerView } from "./views/Explorer";
import { HistoryView } from "./views/History";
import { CapabilitiesView } from "./views/Capabilities";
import { IntegrationsView } from "./views/Integrations";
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
interface Route { pattern: string; nav: string; base: string; render: (params: Record<string, string>) => ReactNode }
const ROUTES: Route[] = [
  { pattern: "/", nav: "Start", base: "/", render: () => <StartView /> },
  { pattern: "/ontology", nav: "Ontology", base: "/ontology", render: () => <OntologyView /> },
  { pattern: "/explorer", nav: "Cloud explorer", base: "/explorer", render: () => <ExplorerView /> },
  { pattern: "/map/:id?", nav: "Dependency map", base: "/map", render: (p) => <DependencyMapView id={p.id} /> },
  { pattern: "/history", nav: "History", base: "/history", render: () => <HistoryView /> },
  { pattern: "/twin/:id?", nav: "Twin studio", base: "/twin", render: (p) => <Gate feature="twin"><TwinStudioView id={p.id} /></Gate> },
  { pattern: "/simulation/:id?", nav: "Simulation lab", base: "/simulation", render: (p) => <Gate feature="simulation"><SimulationLabView id={p.id} /></Gate> },
  { pattern: "/governance/:id?", nav: "Governance & audit", base: "/governance", render: (p) => <Gate feature="governance"><GovernanceView id={p.id} /></Gate> },
  { pattern: "/questions/:n?", nav: "Questions", base: "/questions", render: (p) => <QuestionsView n={p.n} /> },
  { pattern: "/quality", nav: "Coverage & quality", base: "/quality", render: () => <QualityView /> },
  { pattern: "/integrations", nav: "Integrations", base: "/integrations", render: () => <IntegrationsView /> },
  { pattern: "/capabilities", nav: "Capabilities", base: "/capabilities", render: () => <CapabilitiesView /> },
];

function TopBar({ current }: { current: Route | undefined }) {
  const s = useSession();
  const [open, setOpen] = useState(false);
  const path = usePath();
  useEffect(() => setOpen(false), [path]);
  return (
    <header className="topbar">
      <div className="topbar-row">
        <Link to="/" className="brand">
          UCIO workspace <span className="brand-sub">offline demo · synthetic data</span>
        </Link>
        <ClockIndicator />
        <button type="button" className="btn nav-toggle" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen((o) => !o)}>
          Menu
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
      <nav id="main-nav" className={open ? "nav open" : "nav"} aria-label="Views">
        <ul>
          {ROUTES.map((r) => (
            <li key={r.base}>
              <Link to={r.base} aria-current={current === r ? "page" : undefined}>
                {r.nav}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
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
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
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
    </>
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
