# Threat model

Scope: the local reference application as built — loopback API, synthetic fixtures, simulated execution. Deployed
use would need this redone.

## Assets

| Asset | Why it matters |
|---|---|
| Tenant separation | inventory and dependency data of one tenant must not be inferable by another |
| History integrity | corrections must not erase what was believed; audit must be complete |
| The decision path | nothing may be "executed" without a fresh, matching authorization |
| The boundary to real systems | no code path may reach a cloud, cluster or external model |

## Threats and controls

| # | Threat | Control | Evidence |
|---|---|---|---|
| T1 | Cross-tenant read via id guessing, search, counts, traversal, export, error text | tenant in every key and query; tenant from the principal only; identical 404 for foreign and missing ids | CQ18 probe (`tests/integration/test_isolation_question.py`), API isolation tests |
| T2 | Joining on names, addresses or tags | opaque identity tuple; labels are attributes only | `tests/unit/test_identity.py` |
| T3 | Instructions hidden in labels, tags, logs or documentation | all external text is stored and rendered as data; no model reads it; explanations are templates | ADR 0006 |
| T4 | Secrets or customer payloads ingested | connectors map an allow-list of fields; Kubernetes Secret contents, Terraform sensitive values and credentials are not mapped; fixtures are synthetic | mapping packs list unmapped fields |
| T5 | Policy engine down, slow or returning garbage | `policy.checked` denies; executor call count asserted zero on denial | `tests/integration/test_governance.py`, `test_opa.py` |
| T6 | Approval reused for a changed plan, or self-approval | approval binds to the plan digest; approver must differ from proposer; expiry 120 s | governance tests |
| T7 | Acting on stale state, or racing another controller or deployment | expected-version compare-and-set; evidence age limits; ownership check; cooldown; action rate; safe halt instead of forced rollback | governance tests, demo step 7 |
| T8 | Replayed or duplicated execute request | idempotent execution keyed by proposal; repeated request does not dispatch | governance tests |
| T9 | Simulation results mistaken for observations | evidence kind `simulated`; scenarios cannot write the observed store; every report is labelled synthetic | scenario isolation tests, demo step 7 |
| T10 | Reaching real infrastructure | no provider SDK call, no kubeconfig read, no executor other than the simulated one; lab modes refused | `docs/integrations/status.md` |
| T11 | Exposed demo server | loopback bind enforced unless explicitly overridden; demo tokens documented as not authentication | ADR 0007 |
| T12 | Tampered export | bundle carries digests; replay recomputes the experiment digest exactly | demo step 8 |
| T13 | An equation or "fit" from an external discovery tool taken as established, or carrying code or instructions | the expression is plain arithmetic text, stored and never evaluated; free text from the tool is dropped; a proposal has no standing until an approver other than its submitter decides, and even then no model reads it | `tests/contract/test_discovery.py` |
| T14 | An experiment bundle sent outside carrying tenant, identifiers or names | the bundle is built from an allow-list of numeric and code-like values; names and identifiers are excluded and a test searches the output for them | `tests/contract/test_discovery.py` |

## Known weaknesses (not mitigated)

- Demo tokens are static strings. Anyone who can reach the port can act as any demo principal.
- `GET /v1/assertions/{id}` and evidence bundles show native provider ids and the caller's own tenant id to that
  tenant's users. Fine locally; review before sharing bundles outside a tenant.
- Rate limiting is a per-tenant request quota per minute kept in the server process (tested): it is not shared
  between processes, and unauthenticated requests are refused but not counted. No TLS, no audit of read access. Refused governance requests and mode / kill-switch changes are recorded (`GET /v1/governance/audit`), unsigned. A new SQLite store file is created readable by its owner only
  (tested); a file that already exists keeps whatever mode it has.
- Timing side channels between tenants are not measured.
- A de-identified bundle still describes the shape of a workload (rates, pool sizes, timings). Whether that is
  sensitive for a given tenant is a decision for a person before the bundle leaves; nothing here sends it anywhere.
- A reviewer of a proposed equation is shown the tool's claimed fit, which is not verified by this system.
- Web client dev tooling had two published advisories in the Vite/esbuild development server (not part of the built
  client); Vite was moved to 6.4.6 on 2026-12-30 and `npm audit` reported none that day. The dev server must still
  not be exposed. A weekly workflow (`advisories.yml`) checks the lock files for later advisories.
- The compose profile is run by `scripts/compose-smoke.sh` (unprivileged user, read-only root and no network in its
  test mode); the kind manifests were never applied, so their hardening settings are untested.
