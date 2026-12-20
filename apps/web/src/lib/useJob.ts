import { useCallback, useEffect, useRef, useState } from "react";
import type { ProblemBody } from "../api/client";
import { cancelExperiment, getExperiment } from "../api/endpoints";
import type { Job, JobStatus } from "../api/opsTypes";
import { toProblem } from "./useAsync";

export const TERMINAL: JobStatus[] = ["succeeded", "failed", "canceled", "timed_out"];
export const isTerminal = (status: JobStatus) => TERMINAL.includes(status);

/** Listeners told whenever a watched job is first seen or changes status (the lab's experiment list re-reads itself on this). */
const listeners = new Set<() => void>();
export function onJobChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export interface JobState<R> {
  job: Job<R> | undefined;
  problem: ProblemBody | undefined;
  /** Seconds since this page started watching the job (wall clock of the browser, not the demo clock). */
  watchedSeconds: number;
  cancel: () => void;
}

/**
 * Polls an experiment until it reaches a terminal state. The status shown is always the one the
 * server last reported; nothing is animated or estimated. With `withSeries`, the finished job is
 * fetched once more including its time series.
 */
export function useJob<R>(experimentId: string | null, scopeKey: string, withSeries = false): JobState<R> {
  const [job, setJob] = useState<Job<R>>();
  const [problem, setProblem] = useState<ProblemBody>();
  const [watchedSeconds, setWatched] = useState(0);
  const generation = useRef(0);

  useEffect(() => {
    const mine = ++generation.current;
    setJob(undefined);
    setProblem(undefined);
    setWatched(0);
    if (!experimentId) return;
    let timer = 0;
    const started = Date.now();
    let lastStatus: JobStatus | null = null;
    const poll = async () => {
      try {
        let next = await getExperiment<R>(experimentId, false);
        if (generation.current !== mine) return;
        if (isTerminal(next.status) && withSeries && next.status === "succeeded") {
          next = await getExperiment<R>(experimentId, true);
          if (generation.current !== mine) return;
        }
        if (next.status !== lastStatus) {
          lastStatus = next.status;
          listeners.forEach((l) => l());
        }
        setJob(next);
        setWatched(Math.round((Date.now() - started) / 1000));
        if (!isTerminal(next.status)) timer = window.setTimeout(poll, 1000);
      } catch (e) {
        if (generation.current === mine) setProblem(toProblem(e));
      }
    };
    void poll();
    return () => {
      generation.current++;
      window.clearTimeout(timer);
    };
  }, [experimentId, scopeKey, withSeries]);

  const cancel = useCallback(() => {
    if (experimentId) cancelExperiment(experimentId).catch((e) => setProblem(toProblem(e)));
  }, [experimentId]);
  return { job, problem, watchedSeconds, cancel };
}

/** State kept in sessionStorage so a result survives navigating between views. */
export function useStored<T>(key: string, initial: T): [T, (value: T) => void] {
  const read = (): T => {
    try {
      const raw = window.sessionStorage.getItem(key);
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  };
  const [value, setValue] = useState<T>(read);
  const keyRef = useRef(key);
  if (keyRef.current !== key) {
    keyRef.current = key;
    setValue(read());
  }
  const set = useCallback((next: T) => {
    setValue(next);
    try {
      window.sessionStorage.setItem(keyRef.current, JSON.stringify(next));
    } catch {
      /* in-memory only */
    }
  }, []);
  return [value, set];
}
