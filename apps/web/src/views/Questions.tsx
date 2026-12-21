import { useEffect, useRef, useState } from "react";
import type { ProblemBody } from "../api/client";
import { getQuestion, listProposals, listQuestions, listScenarios } from "../api/endpoints";
import type { QuestionAnswer } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { DataTable } from "../components/DataTable";
import { DataView, humanKey, RawJson } from "../components/DataView";
import { EvidenceList, Synthetic } from "../components/Ops";
import { ProblemBanner } from "../components/ProblemBanner";
import { Link, navigate } from "../lib/router";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

type Params = Record<string, string | number | null | undefined>;
interface RunState { status: "idle" | "running" | "done" | "failed"; data?: QuestionAnswer<unknown>; problem?: ProblemBody; elapsed: number; took?: number; job?: { id: string; status: string; progress?: { done: number; total: number; unit: string } | null } }
/** A 202 from the server: the question is running as a background job; the same request is repeated to poll. */
interface Pending { status: string; experiment_id: string; poll: string; progress?: { done: number; total: number; unit: string } | null }
const isPending = (v: unknown): v is Pending => typeof v === "object" && v !== null && typeof (v as Pending).poll === "string" && typeof (v as Pending).experiment_id === "string";
const POLL_WAIT_SECONDS = 5;
const POLL_LIMIT_SECONDS = 600;

/** One run per click. CQ15 runs as a server-side job and is polled; the job reports its state and how many candidates are finished; the elapsed wall-clock time is shown with it. */
function useQuestionRun(resetKey: string) {
  const [state, setState] = useState<RunState>({ status: "idle", elapsed: 0 });
  const seq = useRef(0);
  const timer = useRef(0);
  useEffect(() => {
    seq.current++;
    window.clearInterval(timer.current);
    setState({ status: "idle", elapsed: 0 });
    return () => {
      seq.current++;
      window.clearInterval(timer.current);
    };
  }, [resetKey]);
  const run = (n: number, params: Params) => {
    const mine = ++seq.current;
    const started = Date.now();
    window.clearInterval(timer.current);
    setState({ status: "running", elapsed: 0 });
    timer.current = window.setInterval(() => {
      if (seq.current === mine) setState((s) => (s.status === "running" ? { ...s, elapsed: Math.round((Date.now() - started) / 1000) } : s));
    }, 1000);
    const ask = async (): Promise<QuestionAnswer<unknown>> => {
      const asJob = n === 15;
      for (;;) {
        const data: unknown = await getQuestion<unknown>(n, asJob ? { ...params, wait_seconds: POLL_WAIT_SECONDS } : params);
        if (!isPending(data)) return data as QuestionAnswer<unknown>;
        if (seq.current !== mine) throw new Error("superseded");
        if ((Date.now() - started) / 1000 > POLL_LIMIT_SECONDS) throw new Error(`The job ${data.experiment_id} was still ${data.status} after ${POLL_LIMIT_SECONDS} s; this page stopped waiting. It keeps running on the server.`);
        setState((s) => (s.status === "running" ? { ...s, job: { id: data.experiment_id, status: data.status, progress: data.progress } } : s));
      }
    };
    ask().then(
      (data) => {
        if (seq.current !== mine) return;
        window.clearInterval(timer.current);
        setState({ status: "done", data, elapsed: 0, took: (Date.now() - started) / 1000 });
      },
      (e) => {
        if (seq.current !== mine) return;
        window.clearInterval(timer.current);
        setState({ status: "failed", problem: toProblem(e), elapsed: 0 });
      },
    );
  };
  return { state, run };
}

const SIMULATED = new Set([14, 15]);
const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** CQ18: one row per probe with its leak count; the verdict is stated in words. */
function IsolationAnswer({ answer }: { answer: Record<string, unknown> }) {
  const probes = isRecord(answer.probes) ? Object.entries(answer.probes) : [];
  const rest = Object.fromEntries(Object.entries(answer).filter(([k]) => !["probes", "can_infer", "leaks"].includes(k)));
  return (
    <div data-testid="isolation">
      <p className="verdict">
        {answer.can_infer === false ? "No: the probing tenant could not infer any resource of the other tenant." : answer.can_infer === true ? "YES: at least one probe leaked. Treat this as a defect." : "The answer did not state whether inference is possible."}{" "}
        Total leaks: <strong>{String(answer.leaks ?? "not reported")}</strong>.
      </p>
      <DataTable<[string, unknown]> caption="Leak count per probe" rows={probes} rowKey={([k]) => k} empty="The answer lists no probe."
        columns={[
          { header: "Probe", primary: true, cell: ([k]) => humanKey(k) },
          { header: "Attempts per probing context", cell: ([, v]) => (isRecord(v) && typeof v.attempts_per_probing_context === "number" ? String(v.attempts_per_probing_context) : "not reported") },
          { header: "Leaks", cell: ([, v]) => (isRecord(v) && typeof v.leaks === "number" ? <strong>{v.leaks === 0 ? "0 (none)" : `${v.leaks} LEAKED`}</strong> : "not reported") },
        ]} />
      {Object.keys(rest).length ? <DataView value={rest} name="answer" /> : null}
    </div>
  );
}

function Answer({ n, result, took }: { n: number; result: QuestionAnswer<unknown>; took?: number }) {
  const top = result as unknown as Record<string, unknown>;
  const scope = result.time_scope ?? {};
  const extra = Object.fromEntries(Object.entries(top).filter(([k]) => !["question_id", "question", "answer", "time_scope", "evidence", "uncertainty", "limitations", "valid_at", "known_at"].includes(k)));
  return (
    <div data-testid="question-answer">
      <h3>Answer to {result.question_id} {SIMULATED.has(n) ? <Synthetic label="synthetic simulation output (not a measurement)" /> : null}</h3>
      {took !== undefined ? <p className="muted">The server answered in {took < 1 ? "under 1" : Math.round(took)} s (browser wall clock).</p> : null}
      {n === 18 && isRecord(result.answer) ? <IsolationAnswer answer={result.answer} /> : <DataView value={result.answer} name="answer" />}
      <h3>Time scope</h3>
      {Object.keys(scope).length ? <div data-testid="time-scope"><DataView value={scope} name="time scope" /><p className="muted">All times are UTC.</p></div> : <p className="muted">This answer is not tied to a valid or knowledge time.</p>}
      {Object.keys(extra).length ? <DataView value={extra} name="other fields" /> : null}
      <h3>Evidence ({result.evidence.length} claim{result.evidence.length === 1 ? "" : "s"})</h3>
      {result.evidence.length ? <EvidenceList ids={result.evidence} /> : <p className="muted">The answer cites no recorded claim.</p>}
      <h3>Uncertainty</h3>
      <p>{result.uncertainty || <span className="muted">not stated</span>}</p>
      <h3>Limitations</h3>
      {result.limitations.length ? <ul>{result.limitations.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="muted">none stated</p>}
      <RawJson value={result} />
    </div>
  );
}

function QuestionRunner({ n, question }: { n: number; question: string }) {
  const s = useSession();
  const { state, run } = useQuestionRun(`${n}|${s.scopeKey}`);
  const [burstRps, setBurstRps] = useState("140");
  const [burstSeconds, setBurstSeconds] = useState("600");
  const [scenarioId, setScenarioId] = useState("");
  const [decisionId, setDecisionId] = useState("");
  const scenarios = useAsync(n === 15 ? () => listScenarios() : null, [s.token, n]);
  const proposals = useAsync(n === 16 || n === 17 ? () => listProposals() : null, [s.token, n]);

  const rps = Number(burstRps);
  const dur = Number(burstSeconds);
  let invalid: string | null = null;
  if (n === 14 && !(burstRps.trim() !== "" && rps >= 0 && rps <= 2000 && burstSeconds.trim() !== "" && dur >= 1 && dur <= 3600)) invalid = "The burst rate must be 0 to 2000 requests/s and the duration 1 to 3600 s.";
  if (n === 15 && !scenarioId) invalid = "Choose a scenario first.";
  if ((n === 16 || n === 17) && !decisionId) invalid = "Choose a decision first.";

  const params = (): Params => {
    if (n === 1 || n === 2 || n === 4) return { valid_at: s.times.valid_at, known_at: s.times.known_at };
    if (n === 3) return { at: s.times.valid_at };
    if (n === 14) return { burst_rps: rps, burst_seconds: dur };
    if (n === 15) return { scenario_id: scenarioId };
    if (n === 16 || n === 17) return { decision_id: decisionId };
    return {};
  };

  return (
    <div className="panel" data-testid="question-panel">
      <h2>CQ{n}</h2>
      <p><strong>{question}</strong></p>
      {n === 1 || n === 2 || n === 4 ? <p className="muted">Asked at the valid and knowledge time chosen in the top bar ({s.times.valid_at ? fmtTime(s.times.valid_at) : "now"} / {s.times.known_at ? fmtTime(s.times.known_at) : "now"}).</p> : null}
      {n === 3 ? <p className="muted">The 15-minute window ends at the valid time chosen in the top bar ({s.times.valid_at ? fmtTime(s.times.valid_at) : "now"}).</p> : null}
      {n >= 5 && n <= 13 || n === 18 ? <p className="muted">This question takes no parameter and is answered at the server&apos;s &quot;now&quot;.</p> : null}
      {n === 14 ? (
        <div className="inline-form">
          <div>
            <label htmlFor="cq-rps">Burst rate <span className="hint">(requests/s, 0–2000)</span></label>
            <input id="cq-rps" inputMode="decimal" value={burstRps} onChange={(e) => setBurstRps(e.target.value)} />
          </div>
          <div>
            <label htmlFor="cq-dur">Burst duration <span className="hint">(s, 1–3600)</span></label>
            <input id="cq-dur" inputMode="decimal" value={burstSeconds} onChange={(e) => setBurstSeconds(e.target.value)} />
          </div>
        </div>
      ) : null}
      {n === 14 ? <p className="muted">Running this question runs the twin once with and once without the burst (a few seconds).</p> : null}
      {n === 15 ? (
        <Async state={scenarios} label="scenarios">
          {(l) => (l.items.length === 0 ? (
            <Note kind="warn">This tenant has no scenario yet. <Link to="/twin">Create a baseline in the twin studio</Link>, then return here.</Note>
          ) : (
            <div className="inline-form">
              <div>
                <label htmlFor="cq-scenario">Scenario</label>
                <select id="cq-scenario" value={scenarioId} onChange={(e) => setScenarioId(e.target.value)}>
                  <option value="">Choose…</option>
                  {l.items.map((sc) => <option key={sc.scenario_id} value={sc.scenario_id}>{sc.name} · {sc.scenario_id.slice(0, 11)}…</option>)}
                </select>
              </div>
            </div>
          ))}
        </Async>
      ) : null}
      {n === 15 ? <p className="muted">This question compares plans by simulation and takes roughly 30 s. It runs as a background job on the server; while it runs the job reports how many candidate plans it has finished.</p> : null}
      {n === 16 || n === 17 ? (
        <Async state={proposals} label="decisions">
          {(l) => (l.items.length === 0 ? (
            <Note kind="warn">This tenant has no proposal yet, so there is no decision to ask about. <Link to="/governance">Create one under Governance &amp; audit</Link>.</Note>
          ) : (
            <div className="inline-form">
              <div>
                <label htmlFor="cq-decision">Decision (proposal)</label>
                <select id="cq-decision" value={decisionId} onChange={(e) => setDecisionId(e.target.value)}>
                  <option value="">Choose…</option>
                  {l.items.map((p) => <option key={p.proposal_id} value={p.proposal_id}>{p.proposal_id} · {p.from} → {p.to} replicas · {p.state}</option>)}
                </select>
              </div>
            </div>
          ))}
        </Async>
      ) : null}
      <p>
        <button type="button" className="btn primary" disabled={invalid !== null || state.status === "running"} onClick={() => run(n, params())}>
          {state.status === "done" || state.status === "failed" ? "Run again" : "Run this question"}
        </button>
      </p>
      {invalid ? <p className="muted">{invalid}</p> : null}
      <div role="status" aria-live="polite">
        {state.status === "idle" ? <Empty>Not run yet in this view.</Empty> : null}
        {state.status === "running" && !state.job ? <p className="job">Waiting for the server… {state.elapsed} s elapsed{n === 15 ? "" : " (no progress is reported for this request)"}.</p> : null}
        {state.status === "running" && state.job ? <p className="job" data-testid="question-job">Background job <code>{state.job.id}</code> is {state.job.status}{state.job.progress ? <>: <span data-testid="question-job-progress">{state.job.progress.done} of {state.job.progress.total} {state.job.progress.unit} finished</span></> : null}. {state.elapsed} s elapsed.</p> : null}
      </div>
      {state.status === "failed" && state.problem ? <ProblemBanner problem={state.problem} context={`CQ${n} was not answered`} /> : null}
      {state.status === "done" && state.data ? <Answer n={n} result={state.data} took={state.took} /> : null}
    </div>
  );
}

export function QuestionsView({ n }: { n?: string }) {
  const { token } = useSession();
  const list = useAsync(() => listQuestions(), [token]);
  const selected = n !== undefined && /^\d+$/.test(n) ? Number(n) : null;
  return (
    <section>
      <h1>Competency questions</h1>
      <p className="lede">The questions this workspace is built to answer. Each answer comes with its time scope, the claims it rests on, its uncertainty and its limitations.</p>
      <Async state={list} label="questions">
        {(l) => {
          const current = l.items.find((q) => q.id === selected);
          return (
            <div className="subgrid">
              <div className="panel">
                <h2>All questions ({l.items.length})</h2>
                <ol className="question-list">
                  {l.items.map((q) => (
                    <li key={q.id}>
                      <button type="button" className="btn" aria-current={q.id === selected ? "true" : undefined} onClick={() => navigate(`/questions/${q.id}`)}>
                        <span><strong>CQ{q.id}</strong> {q.question}</span>
                      </button>
                    </li>
                  ))}
                </ol>
              </div>
              <div>
                {current ? <QuestionRunner key={current.id} n={current.id} question={current.question} /> : (
                  <div className="panel">
                    {selected !== null ? <Note kind="warn">The server does not list a question number {selected}.</Note> : <Empty>Choose a question to see its parameters and run it.</Empty>}
                  </div>
                )}
              </div>
            </div>
          );
        }}
      </Async>
    </section>
  );
}
