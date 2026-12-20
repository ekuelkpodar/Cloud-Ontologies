import type { ReactNode } from "react";
import type { AsyncState } from "../lib/useAsync";
import { ProblemBanner } from "./ProblemBanner";

/**
 * Standard rendering of an async resource: loading, error (with request id), stale (earlier
 * data kept visible and labelled while newer data loads or after a failed refresh) and data.
 */
export function Async<T>({ state, label, children }: { state: AsyncState<T>; label: string; children: (data: T) => ReactNode }) {
  return (
    <div className="async" aria-busy={state.loading}>
      <p className="status" role="status" aria-live="polite">
        {state.loading ? (state.data !== undefined ? `Updating ${label}… showing earlier results` : `Loading ${label}…`) : ""}
        {!state.loading && state.error && state.data !== undefined ? `Showing earlier ${label}; the refresh failed.` : ""}
      </p>
      {state.error ? <ProblemBanner problem={state.error} onRetry={state.reload} context={`Could not load ${label}`} /> : null}
      {state.data !== undefined ? <div className={state.stale ? "is-stale" : undefined}>{children(state.data)}</div> : null}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}

export function Note({ children, kind = "info" }: { children: ReactNode; kind?: "info" | "warn" }) {
  return <p className={`note note-${kind}`}>{children}</p>;
}
