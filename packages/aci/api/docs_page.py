"""Self-contained API reference page. It reads /v1/openapi.json from the same origin and loads nothing from any other
host, so it works offline (the stock Swagger UI page pulls its assets from a public CDN)."""

from fastapi.responses import HTMLResponse

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>UCIO API reference</title>
<style>
 body{font:15px/1.5 system-ui,sans-serif;margin:0;color:#1b1f24;background:#f6f7f9}
 main{max-width:960px;margin:0 auto;padding:24px 16px 64px}
 h1{font-size:22px;margin:0 0 4px} h2{font-size:15px;text-transform:uppercase;letter-spacing:.06em;color:#57606a;margin:32px 0 8px}
 p.note{color:#57606a;margin:4px 0 16px}
 input{width:100%;box-sizing:border-box;padding:8px 10px;border:1px solid #c9d1d9;border-radius:6px;font:inherit}
 details{background:#fff;border:1px solid #d8dee4;border-radius:6px;margin:6px 0}
 summary{cursor:pointer;padding:8px 12px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
 .m{font:600 12px ui-monospace,monospace;padding:2px 6px;border-radius:4px;color:#fff;min-width:44px;text-align:center}
 .GET{background:#1a7f37}.POST{background:#0969da}.PUT{background:#9a6700}.DELETE{background:#cf222e}
 code,pre{font:13px ui-monospace,monospace} .path{font:600 13px ui-monospace,monospace;overflow-wrap:anywhere}
 .sum{color:#57606a} .body{padding:4px 12px 12px;border-top:1px solid #d8dee4}
 table{border-collapse:collapse;width:100%} td,th{text-align:left;padding:4px 8px;border-bottom:1px solid #eaeef2;vertical-align:top}
 pre{background:#f6f8fa;padding:8px;border-radius:6px;overflow:auto;max-height:320px}
 @media (prefers-color-scheme:dark){body{background:#0d1117;color:#e6edf3}details{background:#161b22;border-color:#30363d}
  .body{border-color:#30363d}pre{background:#0d1117}td,th{border-color:#21262d}input{background:#0d1117;color:inherit;border-color:#30363d}
  .sum,p.note,h2{color:#8b949e}}
</style></head><body><main>
<h1 id="title">API reference</h1>
<p class="note">Rendered from <a href="/v1/openapi.json">/v1/openapi.json</a>. Every call needs <code>Authorization: Bearer &lt;token&gt;</code>;
the tenant comes from the token. Demo tokens are not authentication. Examples: <code>docs/api-examples.md</code>.</p>
<input id="q" type="search" placeholder="Filter by path, method or text" aria-label="Filter operations">
<div id="out" aria-live="polite">Loading…</div>
</main><script>
(async () => {
  const out = document.getElementById('out');
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  let spec;
  try { spec = await (await fetch('/v1/openapi.json')).json(); } catch (e) { out.textContent = 'Could not load the OpenAPI document.'; return; }
  document.getElementById('title').textContent = spec.info.title + ' ' + spec.info.version;
  const resolve = (s) => (s && s.$ref) ? spec.components.schemas[s.$ref.split('/').pop()] : s;
  const groups = new Map();
  for (const [path, item] of Object.entries(spec.paths)) for (const [method, op] of Object.entries(item)) {
    const tag = (op.tags && op.tags[0]) || 'other';
    if (!groups.has(tag)) groups.set(tag, []);
    groups.get(tag).push({ path, method: method.toUpperCase(), op });
  }
  out.textContent = '';
  for (const [tag, ops] of groups) {
    const section = el('section'); section.append(el('h2', null, tag));
    for (const { path, method, op } of ops) {
      const d = el('details'); d.dataset.text = (method + ' ' + path + ' ' + (op.summary || '') + ' ' + (op.description || '')).toLowerCase();
      const s = el('summary'); s.append(el('span', 'm ' + method, method), el('span', 'path', path), el('span', 'sum', op.summary || ''));
      const b = el('div', 'body');
      if (op.description) b.append(el('p', null, op.description));
      const params = op.parameters || [];
      if (params.length) {
        const t = el('table'); const h = el('tr'); ['Parameter', 'In', 'Type', 'Required'].forEach(x => h.append(el('th', null, x))); t.append(h);
        for (const p of params) { const r = el('tr'); const sc = resolve(p.schema) || {};
          const type = sc.type || (sc.anyOf ? sc.anyOf.map(a => a.type).filter(Boolean).join(' | ') : '');
          [p.name, p.in, type, p.required ? 'yes' : 'no'].forEach(x => r.append(el('td', null, x))); t.append(r); }
        b.append(t);
      }
      const body = op.requestBody && op.requestBody.content && op.requestBody.content['application/json'];
      if (body) { b.append(el('p', null, 'Request body')); b.append(el('pre', null, JSON.stringify(resolve(body.schema), null, 1))); }
      b.append(el('p', null, 'Responses: ' + Object.keys(op.responses || {}).join(', ')));
      d.append(s, b); section.append(d);
    }
    out.append(section);
  }
  document.getElementById('q').addEventListener('input', (e) => {
    const q = e.target.value.trim().toLowerCase();
    for (const d of out.querySelectorAll('details')) d.hidden = q && !d.dataset.text.includes(q);
    for (const s of out.querySelectorAll('section')) s.hidden = ![...s.querySelectorAll('details')].some(d => !d.hidden);
  });
})();
</script></body></html>
"""


def docs_page() -> HTMLResponse:
    return HTMLResponse(PAGE, headers={"Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                                                  "connect-src 'self'; base-uri 'none'; form-action 'none'"})
