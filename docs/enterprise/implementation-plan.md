# Enterprise extension — implementation plan

Specification: `docs/enterprise/implementation-brief.md` (saved verbatim on 2026-12-29). It extends the
reference application described by `docs/implementation-brief.md`; it does not replace it.
Progress is tracked in `docs/enterprise/status.md`, the per-requirement evidence in
`docs/enterprise/requirements-matrix.md`, and the hand-over notes in `docs/enterprise/resume.md`.

## Rules that hold for every milestone

- The offline walkthrough (`make demo`) keeps working with no credentials, no network and no external model.
- No real cloud, cluster, tenant or sibling service is contacted from this repository's tests, CI or demo.
  Live read-only collection and lab execution exist only as explicit opt-in profiles that are refused without
  configuration; nothing here turns them on.
- Turtle under `ontology/` stays authoritative; generated contracts are regenerated, never edited.
- A capability is labelled by the evidence it has: tested locally, fixture-tested, emulator-tested,
  lab-verified, production-approved. Nothing in this repository is above fixture-tested for a real provider.
- A number is reported only if a command in this repository produced it; synthetic results are labelled synthetic.

## Baseline (M0), measured on 2026-12-29 at commit `ba9fb79`

| Command | Result | Duration |
|---|---|---|
| `make validate` | exit 0 | 7 s |
| `make demo` | exit 0, "all checks passed" | 61 s |
| `make ci` (ruff, mypy, tests on SQLite, generated-file drift) | exit 0, 478 tests passed | about 7 min |
| PostgreSQL lane (`-m postgres`, local server from `scripts/pg-local.sh`) | 49 passed | 138 s |
| Browser tests (`apps/web`, `npm run e2e`) | 15 passed | about 3 min |

Environment: Python 3.13.18, Node 22.23.5, FastAPI 0.168.3, pydantic 2.14.4, rdflib 7.6.0, pySHACL 0.40.2,
NumPy 2.5.5, SciPy 1.18.1, NetworkX 3.7; 4 CPU cores, 15 GB memory, Linux container. No skips besides the
PostgreSQL marker in the default lane.

## Milestones

Order follows the brief's dependency table. Each milestone ends with the offline demo and `make ci` passing.

| Phase | Workstreams | What is built here | What cannot be closed here |
|---|---|---|---|
| M0 | baseline | this plan, the requirements matrix, the status ledger | — |
| M1 | W03, W01, W02 | verified OIDC/JWT identity with a permission model; live-transport interfaces with pagination, retry, checkpoints and partial-scan rules behind explicit opt-in; a durable, replayable ingestion log with inbox deduplication and dead-letter quarantine | any exchange with a real identity provider, cloud account or broker |
| M2 | W05, W04 | graph snapshot/diff interfaces, sparse analytics inputs, scale benchmark tiers that fit this machine; a calibration pipeline with a model registry, checked on generated ground truth | measured calibration (no measured data exists); 1M-node tier if it does not fit |
| M3 | W06, W07 | structural anomaly engine with transparent detectors; spectral, symmetry and topology library with reference checks | evaluation on real graphs |
| M4 | W08, W09 | cascade engine with explicit mechanisms; constrained multi-resource planner with abstention | lab validation of a cascade |
| M5 | W11, W10 | posture rules with pass/fail/unknown/not-applicable/stale; incident-to-proposal lifecycle with a typed runbook catalog | native posture-service imports from a real account |
| M6 | W12, W13 | versioned integration contracts with refusal cases; typed execution operations with the ten admission conditions, simulated by default | live interoperability; any lab execution |
| M7 | W14, W15 | benchmark manifest and result schema; readiness checklist, restore drill, security regression tests | independent labels; certifications; production approval |

W14 and W15 run throughout: every milestone adds its benchmark cases and negative tests.

## Decisions taken at M0

- **Identity (W03):** standard JWT verification through PyJWT with the `cryptography` backend (MIT and
  Apache-2.0/BSD). No signature code is written here. Keys come from a configured JWKS document, read from a
  file in tests and offline; fetching a JWKS URL is an opt-in transport.
- **Durable bus (W02):** the primary durable implementation is a log in the existing store (SQLite locally,
  PostgreSQL in production) with consumer offsets. An external broker adapter is an interface only until a
  measured need exists; this avoids running a broker for the offline profile. Recorded as an ADR when built.
- **Graph analytics (W05–W07):** SciPy sparse matrices and NetworkX, both already pinned. No new graph
  service is required for the offline profile; Neo4j stays an optional projection.
- **Optimisation (W09):** bounded enumeration first, then SciPy's `milp` (HiGHS, MIT) where the problem is
  linear. No commercial solver.
