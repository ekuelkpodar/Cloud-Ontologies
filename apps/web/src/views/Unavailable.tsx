import { Note } from "../components/Async";
import { FEATURE_PATHS, useFeature, useSession, type Feature } from "../session";

const COPY: Record<Feature, { title: string; what: string }> = {
  twin: { title: "Twin studio", what: "Build and calibrate a capacity twin of a service and run scenarios against it." },
  simulation: { title: "Simulation lab", what: "Run seeded surge and failure experiments and compare their outcomes." },
  governance: { title: "Governance & audit", what: "Review proposals, approvals, policy decisions and the audit trail." },
};

/** Honest placeholder: the view exists in the navigation, its backend does not exist in this build. No mock numbers. */
export function UnavailableView({ feature }: { feature: Feature }) {
  const available = useFeature(feature);
  const { apiPaths } = useSession();
  const copy = COPY[feature];
  return (
    <section>
      <h1>{copy.title}</h1>
      <p className="lede">{copy.what}</p>
      <div className="panel" role="status" aria-live="polite">
        {available === undefined && !apiPaths.error ? <p>Checking whether this build includes the {copy.title} backend…</p> : null}
        {apiPaths.error ? <Note kind="warn">The API description could not be read, so availability is unknown: {apiPaths.error.title}.</Note> : null}
        {available === false ? (
          <>
            <h2>Not available in this build</h2>
            <p>
              The API of this build does not publish <code>{FEATURE_PATHS[feature]}</code>, so there is nothing to show here. No figures on this page are estimated or mocked.
            </p>
          </>
        ) : null}
        {available === true ? (
          <>
            <h2>Backend detected, client view not built yet</h2>
            <p>
              The API publishes <code>{FEATURE_PATHS[feature]}</code>, but this version of the web client has no view for it. Use the API documentation at <a href="/v1/docs">/v1/docs</a>.
            </p>
          </>
        ) : null}
      </div>
    </section>
  );
}
