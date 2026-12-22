import { useEffect, useState } from "react";
import type { ProblemBody } from "../api/client";
import { getModules, searchTerms, validatePayload } from "../api/endpoints";
import type { Term, TermConstraint, ValidationReport } from "../api/types";
import { Async, Empty, Note } from "../components/Async";
import { StatusBadge } from "../components/Badges";
import { DataTable, KeyValues, Pagination } from "../components/DataTable";
import { ProblemBanner } from "../components/ProblemBanner";
import { text } from "../lib/download";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

const PAGE = 25;
const SAMPLE = `@prefix u: <https://example.org/ucio/core/> .
@prefix ex: <https://example.org/x/> .

ex:vm a u:VirtualMachine .
`;

/** One SHACL property constraint in words: how many values, of what kind, within which limits. */
function rule(c: TermConstraint): string {
  const count = c.min_count !== null && c.max_count !== null ? (c.min_count === c.max_count ? `exactly ${c.min_count}` : `${c.min_count} to ${c.max_count}`)
    : c.min_count !== null ? `at least ${c.min_count}` : c.max_count !== null ? `at most ${c.max_count}` : "any number";
  const kind = c.one_of ? `one of ${c.one_of.join(", ")}` : c.datatype ?? c.class ?? c.node_kind ?? "";
  const range = c.min_inclusive !== null || c.max_inclusive !== null ? `within [${c.min_inclusive ?? "−∞"}, ${c.max_inclusive ?? "∞"}]` : "";
  const order = c.less_than ? `before ${c.less_than}` : "";
  return [count, kind, range, order].filter(Boolean).join("; ");
}

function TermDetail({ term, onPick }: { term: Term; onPick: (name: string) => void }) {
  const registry = Object.entries(term.registry);
  return (
    <div className="panel-stack">
      <header>
        <h3 className="entity-title">
          {term.label} <span className="muted">({term.kind})</span>
        </h3>
        <p className="muted">
          <code>{term.iri}</code>
          {term.domain_number ? ` · domain ${term.domain_number}` : ""}
        </p>
        {term.deprecated ? (
          <Note kind="warn">
            Deprecated.{" "}
            {term.successor ? (
              <>
                Successor:{" "}
                <button type="button" className="linklike" onClick={() => onPick(term.successor!)}>
                  {term.successor}
                </button>
              </>
            ) : (
              "No successor is declared."
            )}
          </Note>
        ) : null}
      </header>
      <section>
        <h4>Definition</h4>
        {term.definition ? <p>{term.definition}</p> : <Empty>No definition is recorded.</Empty>}
      </section>
      <section>
        <h4>Parents</h4>
        {term.parents.length === 0 ? (
          <Empty>No parent term.</Empty>
        ) : (
          <ul className="inline">
            {term.parents.map((p) => (
              <li key={p}>
                <button type="button" className="linklike" onClick={() => onPick(p)}>
                  {p}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {term.kind === "relation" ? (
        <section>
          <h4>Relation registry</h4>
          {registry.length === 0 ? <Empty>No registry annotations for this relation.</Empty> : <KeyValues rows={registry.map(([k, v]) => [k.replace(/_/g, " "), text(v)])} />}
        </section>
      ) : null}
      <section>
        <h4>Examples</h4>
        {term.examples.length === 0 ? <Empty>No example is recorded.</Empty> : term.examples.map((e) => <pre key={e}>{e}</pre>)}
      </section>
      <section data-testid="term-constraints">
        <h4>Constraints</h4>
        {term.constraints.length === 0 ? (
          <Empty>{term.constrained_on.length ? `No shape targets this term directly. It is constrained where it is used on: ${term.constrained_on.join(", ")}.` : "No validation shape targets this term directly."}</Empty>
        ) : (
          <DataTable caption="Validation constraints" hideCaption rows={term.constraints} rowKey={(c, i) => `${c.shape}-${c.path}-${i}`} empty=""
            columns={[
              { header: "Property", cell: (c) => (c.path ? <button type="button" className="linklike" onClick={() => onPick(c.path as string)}>{c.path}</button> : "—"), primary: true },
              { header: "Rule", cell: (c) => rule(c) },
              { header: "Message", cell: (c) => c.message ?? "—" },
              { header: "Suggested repair", cell: (c) => c.suggested_repair ?? "—" },
            ]} />
        )}
      </section>
      <section data-testid="term-queries">
        <h4>Query examples</h4>
        {term.query_examples.length === 0 ? <Empty>No packaged query uses this term.</Empty> : term.query_examples.map((q) => (
          <details key={q.file}>
            <summary><code>{q.file}</code> — {q.description}</summary>
            <pre>{q.text}</pre>
          </details>
        ))}
      </section>
      <section>
        <h4>Provider mappings</h4>
        <DataTable caption="Provider mappings" hideCaption rows={term.provider_mappings} rowKey={(m) => m.provider + m.native_kind} empty="No provider kind maps to this term."
          columns={[
            { header: "Provider", cell: (m) => m.provider, primary: true },
            { header: "Native kind", cell: (m) => m.native_kind },
            { header: "Status", cell: (m) => <StatusBadge value={m.status} /> },
          ]} />
      </section>
    </div>
  );
}

function ValidateBox() {
  const [content, setContent] = useState(SAMPLE);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const run = async () => {
    setBusy(true);
    setProblem(null);
    try {
      setReport(await validatePayload(content));
    } catch (e) {
      setReport(null);
      setProblem(toProblem(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="panel">
      <h2>Validate a payload</h2>
      <p className="muted">Posts Turtle to the validator. Nothing is persisted; remote contexts and imports are refused. Limit 256 KB.</p>
      <label htmlFor="turtle">Turtle</label>
      <textarea id="turtle" rows={8} spellCheck={false} value={content} onChange={(e) => setContent(e.target.value)} />
      <p>
        <button type="button" className="btn primary" onClick={run} disabled={busy || content.trim() === ""}>
          Validate
        </button>
      </p>
      <div role="status" aria-live="polite">
        {busy ? <p className="status">Validating…</p> : null}
        {report ? (
          <p>
            <strong>{report.conforms ? "Conforms" : "Does not conform"}</strong>: {report.violations.length} violation(s), {report.inconsistencies.length} inconsistency(ies), {report.triples_checked} triple(s) checked with {report.ruleset} (phases: {report.phases.join(", ")}). Persisted: {String(report.persisted)}.
          </p>
        ) : null}
      </div>
      {problem ? <ProblemBanner problem={problem} context="Validation request failed" /> : null}
      {report && report.violations.length > 0 ? (
        <DataTable caption="Violations" rows={report.violations} rowKey={(v, i) => v.shape + i} empty=""
          columns={[
            { header: "Message", cell: (v) => v.message, primary: true },
            { header: "Focus node", cell: (v) => <code>{v.focus_node ?? "—"}</code> },
            { header: "Path", cell: (v) => <code>{v.path ?? "—"}</code> },
            { header: "Severity", cell: (v) => v.severity },
            { header: "Suggested repair", cell: (v) => v.suggested_repair ?? "—" },
          ]} />
      ) : null}
      {report && report.inconsistencies.length > 0 ? (
        <>
          <h3>Inconsistencies</h3>
          <ul className="plain">
            {report.inconsistencies.map((x, i) => (
              <li key={i}>{text(x)}</li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}

export function OntologyView() {
  const { token } = useSession();
  const [input, setInput] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQ(input.trim());
      setOffset(0);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [input]);

  const terms = useAsync(() => searchTerms({ q, kind, limit: PAGE, offset }), [token, q, kind, offset]);
  const modules = useAsync(() => getModules(), [token]);
  const current = terms.data?.items.find((t) => t.name === selected) ?? null;
  const pick = (name: string) => {
    setInput(name);
    setKind("");
    setSelected(name);
  };

  return (
    <section>
      <h1>Ontology browser</h1>
      <p className="lede">Terms, modules and validation shapes of the UCIO vocabulary that this API serves.</p>

      <form className="filters" role="search" onSubmit={(e) => e.preventDefault()}>
        <div>
          <label htmlFor="term-q">Search terms</label>
          <input id="term-q" type="search" value={input} maxLength={80} onChange={(e) => setInput(e.target.value)} placeholder="e.g. dependsOn" />
        </div>
        <div>
          <label htmlFor="term-kind">Kind</label>
          <select id="term-kind" value={kind} onChange={(e) => { setKind(e.target.value); setOffset(0); }}>
            <option value="">Any kind</option>
            <option value="class">class</option>
            <option value="relation">relation</option>
            <option value="property">property</option>
            <option value="individual">individual</option>
          </select>
        </div>
      </form>

      <div className="split">
        <div className="panel">
          <h2>Terms</h2>
          <Async state={terms} label="terms">
            {(page) => (
              <>
                {page.items.length === 0 ? <Empty>No term matches this search.</Empty> : (
                  <ul className="term-list">
                    {page.items.map((t) => (
                      <li key={t.iri}>
                        <button type="button" className={t.name === selected ? "term active" : "term"} aria-pressed={t.name === selected} onClick={() => setSelected(t.name)}>
                          <span className="term-name">{t.name}</span>
                          <span className="term-kind">
                            {t.kind}
                            {t.deprecated ? " · deprecated" : ""}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <Pagination total={page.total} limit={page.limit} offset={page.offset} onChange={setOffset} label="Terms" />
              </>
            )}
          </Async>
        </div>
        <div className="panel" aria-live="polite">
          <h2>Term detail</h2>
          {current ? <TermDetail term={current} onPick={pick} /> : <Empty>{selected ? `“${selected}” is not on this page of results.` : "Select a term to see its definition, parents, registry annotations, examples and provider mappings."}</Empty>}
        </div>
      </div>

      <div className="panel">
        <h2>Modules</h2>
        <Async state={modules} label="modules">
          {(m) => (
            <>
              <p className="muted">
                Ontology version {m.version}. Deprecations: {m.deprecations.length === 0 ? "none" : m.deprecations.map((d) => `${d.term} → ${d.successor ?? "no successor"}`).join("; ")}.
              </p>
              <DataTable caption="Ontology modules" hideCaption rows={m.modules} rowKey={(x) => x.iri} empty="No modules."
                columns={[
                  { header: "Module", cell: (x) => x.title, primary: true },
                  { header: "Depth", cell: (x) => <span className="badge">{x.depth}</span> },
                  { header: "Classes", cell: (x) => x.classes.length },
                  { header: "Relations", cell: (x) => x.relations.length },
                  { header: "Competency question", cell: (x) => x.competency_question },
                ]} />
            </>
          )}
        </Async>
      </div>

      <div className="panel" data-testid="ontology-changes">
        <h2>Version changes</h2>
        <Async state={modules} label="version changes">
          {(m) => (m.changes.length === 0 ? <Empty>No release is recorded.</Empty> : (
            <>
              {m.changes.map((r) => (
                <section key={r.version}>
                  <h3>{r.version}{r.date ? ` · ${r.date}` : ""}</h3>
                  <ul>{r.entries.map((e) => <li key={e}>{e}</li>)}</ul>
                </section>
              ))}
              <p className="muted">{m.constraint_note}</p>
            </>
          ))}
        </Async>
      </div>

      <ValidateBox />
    </section>
  );
}
