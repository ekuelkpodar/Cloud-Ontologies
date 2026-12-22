import { useEffect, useMemo, useState } from "react";
import type { ProblemBody } from "../api/client";
import { listResources, type ResourceFilter } from "../api/endpoints";
import type { ResourceRow } from "../api/types";
import { Async, Note } from "../components/Async";
import { EvidenceBadge, StatusBadge } from "../components/Badges";
import { DataTable, Pagination } from "../components/DataTable";
import { useInspector } from "../components/Inspector";
import { ProblemBanner } from "../components/ProblemBanner";
import { downloadJson } from "../lib/download";
import { fmtTime } from "../lib/time";
import { toProblem, useAsync } from "../lib/useAsync";
import { useSession } from "../session";

const PAGE = 25;
const FACET_LIMIT = 200;
const OWNER_STATUSES = ["assigned", "explicitly-unassigned", "unknown", "contested"];

export function ExplorerView() {
  const { times, scopeKey, me } = useSession();
  const { openResource } = useInspector();
  const [filter, setFilter] = useState<Required<ResourceFilter>>({ provider: "", type: "", owner: "", evidence: "", q: "", scope: "" });
  const [qInput, setQInput] = useState("");
  const [offset, setOffset] = useState(0);
  const [exporting, setExporting] = useState<{ busy: boolean; message?: string; problem?: ProblemBody }>({ busy: false });

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setFilter((f) => (f.q === qInput.trim() ? f : { ...f, q: qInput.trim() }));
      setOffset(0);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [qInput]);
  useEffect(() => setOffset(0), [scopeKey]);

  const set = (patch: Partial<ResourceFilter>) => {
    setFilter((f) => ({ ...f, ...patch }));
    setOffset(0);
  };
  const filterKey = JSON.stringify(filter);
  const page = useAsync(() => listResources(filter, times, PAGE, offset), [scopeKey, filterKey, offset]);
  // Filter options come from the unfiltered inventory at the same times (the API has no facet endpoint).
  const facets = useAsync(() => listResources({}, times, FACET_LIMIT, 0), [scopeKey]);
  const options = useMemo(() => {
    const items = facets.data?.items ?? [];
    const scopes = new Map<string, string>();
    for (const i of items) for (const sc of i.scopes ?? []) scopes.set(sc.id, sc.label);
    return { providers: Array.from(new Set(items.map((i) => i.provider))).sort(), types: Array.from(new Set(items.map((i) => i.class))).sort(),
      scopes: Array.from(scopes, ([id, label]) => ({ id, label })).sort((x, y) => x.label.localeCompare(y.label)) };
  }, [facets.data]);
  const active = Object.values(filter).some((v) => v !== "");

  const exportAll = async () => {
    setExporting({ busy: true });
    try {
      const rows: ResourceRow[] = [];
      let next: number | null = 0;
      let scope = { valid_at: "", known_at: "" };
      while (next !== null && rows.length < 5000) {
        const chunk = await listResources(filter, times, 200, next);
        rows.push(...chunk.items);
        scope = { valid_at: chunk.valid_at, known_at: chunk.known_at };
        next = chunk.next_offset;
      }
      downloadJson("ucio-resources-filtered.json", { export: "ucio-web filtered resources", tenant: me.data?.tenant ?? null, ...scope, filter, count: rows.length, complete: next === null, items: rows });
      setExporting({ busy: false, message: `Exported ${rows.length} row(s) as JSON${next === null ? "" : " (truncated at 5000)"}.` });
    } catch (e) {
      setExporting({ busy: false, problem: toProblem(e) });
    }
  };

  return (
    <section>
      <h1>Cloud explorer</h1>
      <p className="lede">Inventory of the tenant's resources at the chosen valid and knowledge times.</p>

      <form className="filters" role="search" aria-label="Inventory filters" onSubmit={(e) => e.preventDefault()}>
        <div>
          <label htmlFor="f-q">Text (label or native kind)</label>
          <input id="f-q" type="search" maxLength={80} value={qInput} onChange={(e) => setQInput(e.target.value)} />
        </div>
        <div>
          <label htmlFor="f-provider">Provider</label>
          <select id="f-provider" value={filter.provider} onChange={(e) => set({ provider: e.target.value })}>
            <option value="">Any provider</option>
            {options.providers.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="f-type">Type</label>
          <select id="f-type" value={filter.type} onChange={(e) => set({ type: e.target.value })}>
            <option value="">Any type</option>
            {options.types.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="f-scope">Scope (account, project, cluster, namespace…)</label>
          <select id="f-scope" value={filter.scope} onChange={(e) => set({ scope: e.target.value })}>
            <option value="">Any scope</option>
            {options.scopes.map((sc) => <option key={sc.id} value={sc.id}>{sc.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="f-owner">Owner status</label>
          <select id="f-owner" value={filter.owner} onChange={(e) => set({ owner: e.target.value })}>
            <option value="">Any owner status</option>
            {OWNER_STATUSES.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="f-evidence">Evidence kind</label>
          <select id="f-evidence" value={filter.evidence} onChange={(e) => set({ evidence: e.target.value })}>
            <option value="">Any evidence</option>
            <option value="observed">observed</option>
            <option value="declared">declared</option>
          </select>
        </div>
        <div className="filter-actions">
          <button type="button" className="btn" disabled={!active} onClick={() => { setQInput(""); set({ provider: "", type: "", owner: "", evidence: "", q: "", scope: "" }); }}>
            Clear filters
          </button>
          <button type="button" className="btn" onClick={exportAll} disabled={exporting.busy || !page.data || page.data.total === 0}>
            Export filtered results
          </button>
        </div>
      </form>
      {facets.data && facets.data.next_offset !== null ? <Note>Provider and type options are taken from the first {FACET_LIMIT} of {facets.data.total} resources and may be incomplete.</Note> : null}
      {facets.error ? <Note kind="warn">Provider and type options could not be loaded ({facets.error.title}); text, owner and evidence filters still work.</Note> : null}
      <p className="status" role="status" aria-live="polite">{exporting.busy ? "Collecting filtered rows…" : exporting.message ?? ""}</p>
      {exporting.problem ? <ProblemBanner problem={exporting.problem} context="Export failed" /> : null}

      <Async state={page} label="resources">
        {(p) => (
          <>
            <p className="muted" data-testid="result-count">
              {p.total} resource(s){active ? " match the filters" : ""} · valid {fmtTime(p.valid_at)} · known {fmtTime(p.known_at)}
            </p>
            <DataTable caption="Resources" hideCaption rows={p.items} rowKey={(r) => r.id}
              empty={active ? "No resource matches these filters at the chosen times." : "No resource is recorded for this tenant at the chosen times."}
              columns={[
                { header: "Resource", primary: true, cell: (r) => <button type="button" className="linklike" onClick={() => openResource(r.id)}>{r.label}</button> },
                { header: "Type", cell: (r) => r.class },
                { header: "Provider", cell: (r) => r.provider },
                { header: "Native kind", cell: (r) => r.native_kind },
                { header: "Owner", cell: (r) => <><StatusBadge value={r.owner.status} /> {r.owner.label ?? ""}</> },
                { header: "Evidence", cell: (r) => Array.from(new Set(r.sources.map((s) => s.evidence_kind))).map((k) => <EvidenceBadge key={k} kind={k} />) },
              ]} />
            <Pagination total={p.total} limit={p.limit} offset={p.offset} onChange={setOffset} label="Resources" />
          </>
        )}
      </Async>
    </section>
  );
}
