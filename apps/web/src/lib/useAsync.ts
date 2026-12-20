import { useCallback, useEffect, useRef, useState } from "react";
import { ApiProblem, type ProblemBody } from "../api/client";

export interface AsyncState<T> {
  data: T | undefined;
  error: ProblemBody | undefined;
  /** A request is in flight. */
  loading: boolean;
  /** `data` belongs to earlier inputs (or a failed refresh) while newer data is loading. */
  stale: boolean;
  reload: () => void;
}

export function toProblem(e: unknown): ProblemBody {
  if (e instanceof ApiProblem) return e.problem;
  return { title: "Unexpected client error", status: 0, detail: e instanceof Error ? e.message : String(e), request_id: null };
}

/**
 * Runs `fn` whenever `deps` change. Out-of-date responses are ignored (not aborted). The previous
 * result stays visible and is flagged `stale` until the new one arrives. `fn = null` means "not ready".
 */
export function useAsync<T>(fn: (() => Promise<T>) | null, deps: unknown[]): AsyncState<T> {
  const [state, setState] = useState<{ data?: T; error?: ProblemBody; loading: boolean; stale: boolean }>({ loading: fn !== null, stale: false });
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const ready = fn !== null;

  useEffect(() => {
    const run = fnRef.current;
    const id = ++seq.current;
    if (!run) {
      setState({ loading: false, stale: false });
      return;
    }
    setState((s) => ({ data: s.data, error: undefined, loading: true, stale: s.data !== undefined }));
    run().then(
      (data) => {
        if (seq.current === id) setState({ data, loading: false, stale: false });
      },
      (e) => {
        if (seq.current === id) setState((s) => ({ data: s.data, error: toProblem(e), loading: false, stale: s.data !== undefined }));
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, ready, tick]);

  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { data: state.data, error: state.error, loading: state.loading, stale: state.stale, reload };
}
