import { useState } from "react";
import { callCapability, listCapabilities } from "../api/endpoints";
import type { ProblemBody } from "../api/client";
import type { Capability } from "../api/types";
import { Async, Note } from "../components/Async";
import { DataView, RawJson } from "../components/DataView";
import { ProblemBanner } from "../components/ProblemBanner";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

interface Property { type?: string; default?: unknown; minimum?: number; maximum?: number; maxLength?: number; pattern?: string; anyOf?: { type?: string }[] }

function typeOf(p: Property): string {
  const t = p.type ?? (p.anyOf ?? []).map((x) => x.type).filter((x) => x && x !== "null").join(" or ");
  const bounds = [p.minimum !== undefined ? `min ${p.minimum}` : "", p.maximum !== undefined ? `max ${p.maximum}` : "", p.maxLength !== undefined ? `up to ${p.maxLength} characters` : ""].filter(Boolean);
  return bounds.length ? `${t} (${bounds.join(", ")})` : t || "value";
}

/** Example arguments: the declared defaults, and an empty placeholder for each required argument. */
function example(c: Capability): string {
  const props = (c.arguments.properties ?? {}) as Record<string, Property>;
  const doc: Record<string, unknown> = {};
  for (const [name, p] of Object.entries(props)) {
    if ((c.arguments.required ?? []).includes(name)) doc[name] = p.type === "integer" ? 0 : "";
    else if (p.default !== undefined && p.default !== null) doc[name] = p.default;
  }
  return JSON.stringify(doc, null, 1);
}

function CapabilityCard({ c }: { c: Capability }) {
  const [text, setText] = useState(() => example(c));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ProblemBody>();
  const [invalid, setInvalid] = useState<string>();
  const [result, setResult] = useState<unknown>();
  const props = Object.entries((c.arguments.properties ?? {}) as Record<string, Property>);
  const required = c.arguments.required ?? [];
  const run = async () => {
    setProblem(undefined); setInvalid(undefined); setResult(undefined);
    let args: unknown;
    try { args = JSON.parse(text || "{}"); } catch { setInvalid("The arguments are not valid JSON."); return; }
    if (typeof args !== "object" || args === null || Array.isArray(args)) { setInvalid("The arguments must be a JSON object."); return; }
    setBusy(true);
    try { setResult(await callCapability(c.name, args as Record<string, unknown>)); } catch (e) { setProblem(toProblem(e)); } finally { setBusy(false); }
  };
  const inputId = `args-${c.name}`;
  return (
    <div className="panel" data-testid={`capability-${c.name}`}>
      <h2><code>{c.name}</code></h2>
      <p>{c.description} <span className="muted">Needs role: {c.role}.</span></p>
      {props.length ? (
        <ul>
          {props.map(([name, p]) => (
            <li key={name}><code>{name}</code> — {typeOf(p)}{required.includes(name) ? ", required" : p.default !== undefined && p.default !== null ? `, default ${JSON.stringify(p.default)}` : ", optional"}{p.pattern ? <> · pattern <code>{p.pattern}</code></> : null}</li>
          ))}
        </ul>
      ) : <p className="muted">Takes no arguments.</p>}
      <label htmlFor={inputId}>Arguments (JSON)</label>
      <textarea id={inputId} rows={Math.min(8, text.split("\n").length + 1)} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} />
      <p><button type="button" className="btn" onClick={run} disabled={busy}>{busy ? "Calling…" : `Call ${c.name}`}</button></p>
      {invalid ? <Note kind="warn">{invalid}</Note> : null}
      {problem ? <ProblemBanner problem={problem} context="The server refused the call" /> : null}
      {result !== undefined ? (
        <div data-testid={`result-${c.name}`}>
          <h3>Result</h3>
          <DataView value={result} name="result" />
          <RawJson value={result} />
        </div>
      ) : null}
    </div>
  );
}

export function CapabilitiesView() {
  const { token } = useSession();
  const state = useAsync(() => listCapabilities(), [token]);
  return (
    <section>
      <h1>Capabilities</h1>
      <p className="lede">The typed calls an assistant may make on your behalf. Each is limited to your tenant and role, takes only the listed arguments, and returns data. No language model is involved in this build.</p>
      <Async state={state} label="capabilities">
        {(d) => (
          <>
            <div className="panel">
              <h2>Limits</h2>
              <p>{d.budget.calls_per_session} calls per session. {d.note}</p>
              <p>Not available through any capability:</p>
              <ul>{d.not_available.map((n) => <li key={n}>{n}</li>)}</ul>
            </div>
            {d.capabilities.map((c) => <CapabilityCard key={c.name} c={c} />)}
          </>
        )}
      </Async>
    </section>
  );
}
