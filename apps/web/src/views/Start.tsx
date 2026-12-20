import { getQuality, getQuestion } from "../api/endpoints";
import type { CacheAnswer, FreshnessAnswer, QuestionAnswer } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { StatusBadge } from "../components/Badges";
import { DataTable } from "../components/DataTable";
import { ClaimButton, ResourceButton } from "../components/Inspector";
import { Link } from "../lib/router";
import { fmtAge, fmtTime } from "../lib/time";
import { useAsync } from "../lib/useAsync";
import { FEATURE_PATHS, useFeature, useSession } from "../session";
import type { ReactNode } from "react";

function AnswerFrame<A>({ a, children }: { a: QuestionAnswer<A>; children: ReactNode }) {
  return (
    <>
      <p className="question">
        <strong>{a.question_id}</strong> {a.question}
      </p>
      {children}
      <p className="muted">
        Scope: valid {fmtTime(a.time_scope.valid_at)}, known {fmtTime(a.time_scope.known_at)}. Uncertainty: {a.uncertainty}
      </p>
      {a.limitations.length ? (
        <ul className="plain muted">
          {a.limitations.map((l) => (
            <li key={l}>Limitation: {l}</li>
          ))}
        </ul>
      ) : null}
      {a.evidence.length ? (
        <p>
          Evidence:{" "}
          {a.evidence.map((id) => (
            <ClaimButton key={id} id={id} />
          ))}
        </p>
      ) : (
        <p className="muted">No claim ids are attached to this answer.</p>
      )}
    </>
  );
}

export function StartView() {
  const s = useSession();
  const simulation = useFeature("simulation");
  const quality = useAsync(() => getQuality(), [s.token]);
  const cq5 = useAsync(() => getQuestion<CacheAnswer[]>(5), [s.token]);
  const cq8 = useAsync(() => getQuestion<FreshnessAnswer>(8), [s.token]);

  return (
    <section>
      <h1>Can we absorb the next booking surge?</h1>
      <div className="panel">
        <h2>Answer</h2>
        {simulation === false ? (
          <Note kind="warn">
            Not answerable in this build. A surge answer needs the simulation backend (<code>{FEATURE_PATHS.simulation}</code>), which this API does not publish. Nothing below is a forecast; it is what the recorded evidence establishes now.
          </Note>
        ) : simulation === true ? (
          <Note>The simulation backend is present in this API, but this client version has no surge view yet. Below is what the recorded evidence establishes now.</Note>
        ) : (
          <p role="status">Checking which backends this build has…</p>
        )}
      </div>

      <div className="grid-2">
        <div className="panel">
          <h2>Scope</h2>
          <Async state={s.me} label="identity">
            {(me) => (
              <p>
                Tenant <strong>{me.tenant}</strong>, seen as {me.actor} ({me.roles.join(", ")}). {me.identity_note}.
              </p>
            )}
          </Async>
          <p className="muted">The answers on this page are computed at the server's “now”, not at the valid/knowledge times in the top bar.</p>
        </div>

        <div className="panel">
          <h2>Data freshness</h2>
          <Async state={quality} label="freshness">
            {(q) => {
              const stale = q.metric_freshness.filter((m) => m.stale);
              return (
                <>
                  <p>
                    {stale.length} of {q.metric_freshness.length} metric series are stale as of {fmtTime(q.as_of)}. {q.live_connectors.note}
                  </p>
                  <DataTable caption="Stale metric series" hideCaption rows={stale} rowKey={(m) => m.series_id} empty="No stale series."
                    columns={[
                      { header: "Resource", cell: (m) => <ResourceButton id={m.resource_id} label={m.resource_label} />, primary: true },
                      { header: "Series", cell: (m) => m.name },
                      { header: "Last point", cell: (m) => fmtTime(m.last_point_at) },
                      { header: "Age", cell: (m) => fmtAge(m.age_seconds) },
                    ]} />
                  <p>
                    <Link to="/quality">Coverage and quality</Link>
                  </p>
                </>
              );
            }}
          </Async>
        </div>

        <div className="panel">
          <h2>Which cache can fail without stopping booking?</h2>
          <Async state={cq5} label="answer CQ5">
            {(a) => (
              <AnswerFrame a={a}>
                {a.answer.length === 0 ? <Empty>No cache dependency is declared for booking.</Empty> : null}
                {a.answer.map((c) => (
                  <div key={c.id} className="answer">
                    <p>
                      <ResourceButton id={c.id} label={c.cache} /> ({c.strength} dependency): booking would be <StatusBadge value={c.booking_state_if_unavailable} /> — {c.can_fail_without_stopping ? "it can fail without stopping booking" : "its failure stops booking"}.
                    </p>
                    <p>
                      Fallback: {c.fallback ?? "none declared"}. Capacity condition: {c.capacity_condition ?? "none stated"} — <strong>{c.capacity_condition_verified ? "verified" : "not verified"}</strong>.
                    </p>
                    <ul className="plain muted">
                      {c.why.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </AnswerFrame>
            )}
          </Async>
        </div>

        <div className="panel">
          <h2>Which resources lack fresh measurements?</h2>
          <Async state={cq8} label="answer CQ8">
            {(a) => (
              <AnswerFrame a={a}>
                <p>
                  Decision scope: {a.answer.decision_scope}. A series is stale after {a.answer.stale_after_seconds} s without a point.
                </p>
                <DataTable caption="Resources lacking fresh measurements" hideCaption rows={a.answer.lacking} rowKey={(l) => l.id + l.problem} empty="Every series in the decision scope is fresh."
                  columns={[
                    { header: "Resource", cell: (l) => <ResourceButton id={l.id} label={l.resource} />, primary: true },
                    { header: "Problem", cell: (l) => l.problem },
                    { header: "Last point", cell: (l) => fmtTime(l.last_point_at) },
                    { header: "Age", cell: (l) => fmtAge(l.age_seconds) },
                  ]} />
              </AnswerFrame>
            )}
          </Async>
        </div>
      </div>
    </section>
  );
}
