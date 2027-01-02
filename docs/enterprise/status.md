# Enterprise extension — status

Dated log of what landed, with the commit and the command that shows it. Newest first.
The per-workstream summary is `docs/enterprise/requirements-matrix.md`.

## 2027-01-02 — Supplied cascade models in the web client: changes compared, result kept (W08)

- Failure scenarios view, "a model you write": the text may carry `interventions`; the answer then lists the same
  scenario with each change to the model (fewer affected, loss, runs better or worse) and the API's own
  assumptions, including that whether a change can be made, what it costs and who approves it are not considered.
- "Run on this model and keep the result" stores the record through the existing route; the kept list marks it as
  a supplied model. The page says it is not a forecast and not a record of the graph.
- No API change. Browser suite 17 passed, 0 failed.

## 2027-01-02 — Analyst ratings of findings: an interval, a "too few" mark, and the page (W06)

- The feedback summary on `GET /v1/findings/structural` now gives, per kind of finding, the number rated, a 95%
  Wilson interval on the share rated useful, and `enough_to_read` (false under 20 rated). `tunes_thresholds` is
  false: no threshold is changed from ratings.
- The summary says why it is not a measured precision: only rated findings count, a person chose which to rate,
  and the interval treats ratings as independent, which findings from one change are not.
- A finding that is already dismissed can now be rated without giving the dismissal reason again; dismissing for
  the first time still needs one (409 without).
- Incidents view: "Useful" and "Not useful" on each finding, and a panel with the summary.
- `aci/stats.py` holds the interval helper; the benchmark script imports it instead of its own copy.
- Tests: one more in `tests/e2e/test_api_structural_findings.py`; browser suite 17 passed, 0 failed.

## 2027-01-01 — A failure scenario on a model the user writes, in the web client (W08)

- Failure scenarios view: a section takes a `cascade-model/1` model and a scenario as JSON and runs them through
  `POST /v1/cascades/simulations`. The API already accepted a supplied model; the page could only use the model
  derived from the graph.
- The example text is labelled as made up. A supplied model is not checked against the recorded graph and is not
  kept. A refused model shows the refusal and leaves no earlier answer on screen.
- Browser test covers a run, invalid JSON and a refused model; suite 17 passed, 0 failed.

## 2026-12-31 — Suppress a finding for one subject from the web client (W06)

- Incidents view: the suppression form has an "About" choice listing the subjects of findings of the chosen kind,
  shown by label and class. The API already accepted a subject; the page could only suppress a whole kind.
- A suppression still deletes nothing, stops no detection and ends by itself, at most 90 days ahead.
- Browser test: a single-subject suppression is recorded and listed by the subject's name; suite 17 passed, 0 failed.

## 2026-12-31 — Failure-domain and redundancy queries timed on generated graphs; redundancy made faster (W05)

- `scripts/bench_graph_scale.py` now times both whole-graph answers with a 60 s budget; `graph-scale.json` was
  regenerated for all three tiers (one run, one process, 4 CPUs, generated graphs).
- First run: redundancy took 2.9 s at 1,000,000 nodes, more than the API's default budget of 1 s per answer
  (5 s at most), so over the API it would have been cut short. It looped over every statement in Python.
- `sparse.redundancy` now counts with array operations and builds only the rows it returns. A new test compares it
  with a plain recount on a generated estate; the hand-worked test is unchanged. Ties in the listing are now broken
  by node index instead of name.
- Wall time now at 10,000 / 100,000 / 1,000,000 nodes: failure domains 0.003 / 0.03 / 0.49 s (3 / 20 / 60
  domains); redundancy 0.012 / 0.07 / 0.70 s (1,419 / 14,219 / 142,482 sets). None was cut short.
- These are runtimes on a generated shape, one run each. They say nothing about a real estate or about resilience.
- Roll-up: 96 results (81 measured synthetic, 15 NOT EVALUATED), 0 of 9 targets evaluated.

## 2026-12-31 — Posture rule for single-replica deployments (W11)

- New rule `workload.more-than-one-replica` (low severity; pack version 3, nine rules): fails when a deployment's
  recorded `spec_replicas` is below 2; unknown when it is missing or not a number (a string or a flag is not read
  as a count). The remediation says more than one replica is not by itself spread across hosts or zones.
- Demo estate: 44 answers (was 41): 7 fail, 24 unknown, 13 pass. All three demo deployments pass.
- Tests: one more in `tests/unit/test_posture.py`; counts updated in two existing tests.

## 2026-12-31 — Three benchmark timings repeated (W14)

- `scripts/enterprise_benchmarks.py`: the posture evaluation, the cascade run and the plan are each timed 7 times;
  the report gives the median and says the range. They were single samples before.
- Still single runs: the scale timings and the ingestion rates. Still one machine, in-process; no interval is
  claimed for any timing, and no target is evaluated (0 of 9).

## 2026-12-31 — A plan can carry what is recorded about the resources it concerns (W06 → W09)

- `POST /v1/plans/resources` accepts `concerns` (up to 50 of the caller's resource ids). The answer then has
  `context`: open structural findings that name those resources and standing posture failures on them, with
  `review_suggested` when one is of high severity (a failure accepted by an exception does not count).
- The context changes no figure of the plan and adds or relaxes no constraint (`changes_the_plan: false`,
  `authorizes_nothing: true`); a test compares the plan with and without it. An empty context is not a statement
  that the resources are sound.
- It needs `findings.read` as well as `scenarios.run`; an analyst without it gets 403. Another tenant's id is 404.
- Context is read at the time asked and is refused on the keep route (422), so a kept plan never carries a stale copy.
- Planning view: an optional resource choice and a panel listing what is recorded.
- Tests: one more in `tests/e2e/test_api_resource_plan.py`; browser suite 17 passed, 0 failed.

## 2026-12-31 — Shared unhealthy dependencies tested through the API (W10)

- `tests/e2e/test_api_incidents.py`: the demo database is recorded again by its own source as unavailable; an
  incident on the booking service then leads with `dependency_unavailable`, escalates, and names the 4 other
  resources that can reach the database and their owners. Until now only a unit test covered this.
- Not covered in a browser: the lines in the Incidents view that show it. A browser test would need a way to record
  the database as unavailable from the page, and the envelope it needs is not exposed over the API.
- Noted while writing it: an upsert for a native kind with no mapping pack keeps no attributes (by design), so a
  test that needs a status has to use a mapped kind.

## 2026-12-31 — Community query (W05)

- `spectral.communities`, `query: "communities"` on `/v1/graph/analytics`, and a panel in the Graph structure view:
  Louvain modularity maximization as implemented in NetworkX (already a dependency) on the undirected graph of the
  chosen layers. Every connected piece is covered and the caller does not choose the number of groups.
- Direction is dropped and the answer says so. The method is a heuristic with a random start: `exact` is false and
  another seed can give another grouping. A group is not a team, an application or a failure domain.
- Answered in the request only up to 5,000 nodes, like the other spectral queries. Not timed at scale and not
  compared with any labelled grouping, so nothing is claimed about how well the groups match real boundaries.
- On the demo estate, all layers: 12 groups, 4 of them a single resource, modularity 0.72, 16 of 160 joined pairs between groups.
- Tests: one in `tests/unit/test_graph_spectral.py` (two cliques and a lone node), one in `tests/e2e/test_api_graph_analytics.py`; browser suite 17 passed, 0 failed.

## 2026-12-30 — Posture rule for replicas in one place; context listed after causes (W11, W10)

- New rule `database.replica-elsewhere` (pack version 2, eight rules): fails when a database and all its recorded
  replicas are recorded in one region or zone; unknown when no replica is recorded or any copy has no recorded
  placement. The remediation text says a replica elsewhere is not by itself a tested failover.
- On the demo estate: 41 answers (was 37), 7 fail, 24 unknown, 10 pass. The new failure is the orders database with
  both replicas in one region. Kept evaluations made with pack version 1 are reported as not comparable with new ones.
- Found while adding it: incident advice sorted standing posture failures, which are context, by score together with
  causal hypotheses, so enough of them were listed first. They are now always listed after the causes. The leading
  hypothesis and the outcome were never affected, only the order of the list.
- Tests: one more in `tests/unit/test_posture.py`, one more in `tests/unit/test_runbooks.py`; counts updated in
  three existing tests and the benchmark report regenerated.

## 2026-12-30 — Redundancy query (W05)

- `sparse.redundancy`, `query: "redundancy"` on `/v1/graph/analytics`, and a panel in the Graph structure view: for
  each recorded set of copies, the number of copies and of distinct recorded placements; sets with one copy or
  with all copies in one placement come first.
- A first version treated every `partOf` as a redundancy group and flagged a network with one subnet. The rule now
  counts `partOf` only for members of class Pod or VirtualHost, plus a store with the stores it replicates to.
- On the demo estate: 5 sets, none with a single copy, one with all copies in one placement (the database and its
  two replicas are recorded in one region).
- It counts recorded statements. A copy with no recorded placement is not treated as sharing one, and nothing here
  says a copy can take over or that the remaining capacity would do. Not timed at scale.
- Tests: one in `tests/unit/test_graph_sparse.py` (hand-worked), one in `tests/e2e/test_api_graph_analytics.py`; browser suite 17 passed, 0 failed.

## 2026-12-30 — Kept failure scenarios (W08)

- Migration 0016 `cascade_simulations`; `twin/kept_cascades.py`; routes `POST/GET /v1/cascades/simulations/records`
  and `GET …/records/{simulation_id}`. A record holds the request as run and the answer. For a model derived from
  the graph it names the graph snapshot, so the same scenario on a later graph is a separate record; keeping the
  same request on the same graph again stores nothing.
- A record is a conditional what-if on a model: not a forecast, nothing injected, nothing authorized. Not projected to RDF.
- Failure scenarios view: "Run and keep the result" and a list of kept scenarios.
- Tests: one more in `tests/e2e/test_api_cascade.py`, one on PostgreSQL (54 passed there), browser suite 17 passed, 0 failed.

## 2026-12-30 — A weekly advisory check on GitHub (W15)

- `.github/workflows/advisories.yml`: `pip-audit` on `requirements.lock` and `npm audit` on the web lock file,
  on Mondays, on demand, and when a lock file or the workflow changes. Kept apart from `ci.yml` so that a newly
  published advisory does not fail an unrelated push.
- It sends package names and versions to the public PyPI and npm advisory services. No secret is used.
- A pass means no advisory was known that day. The scheduled run only happens on the default branch.
- First hosted run, on the push that added it (`b22a6c1`): both jobs passed.

## 2026-12-30 — Pinned dependencies checked against public advisories (W15)

- Run by hand, with tools installed outside the project: `pip-audit 2.10.1 -r requirements.lock` found no known
  advisory for the 59 pinned Python packages. `npm audit` in `apps/web` reported two, one rated critical and one
  moderate, both on the build tool (Vite 5.4.21 and its esbuild 0.21.5) and both about its development server.
- Vite moved to 6.4.6, the first release line without them (esbuild 0.25.12). `npm audit` then reports 0. Build,
  type-check and the browser suite (17 passed, 0 failed) pass on it. The inventory now lists 59 Python and 124 npm packages.
- What was exposed: the development server (`npm run dev`), not the built files the tests and the container serve.
- Limits: a point-in-time check; advisories published later are not seen, and nothing runs this in CI. The
  checks sent package names and versions from the lock files to the public PyPI and npm advisory services, nothing else.

## 2026-12-30 — Kept resource plans (W09)

- Migration 0015 `resource_plans`; `twin/kept_plans.py`; routes `POST/GET /v1/plans/resources/records` and
  `GET …/records/{plan_id}`. A kept record holds the problem as answered (model gate included) and the answer,
  plan or abstention. Keeping the same problem again returns the first record and stores nothing.
- A kept plan is advice that was given: it creates no proposal and approves nothing, and its figures are the
  stated problem's, not measurements. Kept plans are not projected to RDF.
- Planning studio: "Plan and keep the answer" and a list of kept plans.
- Tests: one more in `tests/e2e/test_api_resource_plan.py`, one on PostgreSQL (53 passed there), browser suite 17 passed, 0 failed.

## 2026-12-30 — What else relies on an unhealthy dependency (W10)

- `runbooks.correlate` returns `shared_dependencies`: for each dependency recorded as unhealthy, the other
  resources that reach it within four steps and their owners. An escalation's route names those owners too.
- It is reach in the recorded graph. How each resource uses the dependency, and any fallback, is not recorded,
  so it is not a forecast and the answer says so. The W08 cascade model is still not read by incident advice.
- Incidents recorded earlier do not carry the field; the schema marks it optional and the view tolerates its absence.
- Tests: one more in `tests/unit/test_runbooks.py`. The lines the Incidents view shows for it are implemented but not
  exercised by a browser test: no demo incident has an unhealthy dependency. The suite still passes 17 of 17.

## 2026-12-30 — Credential-pattern check over the git history (W15)

- `scripts/secret_scan.py --history` reads every line added by a commit reachable from HEAD and reports commit,
  file and pattern, never the matched text. Without git it says the history was not read and exits non-zero.
- Run here on a full checkout: 133 commits read, 0 findings. A pattern check: an empty result is not proof.
- Not in `make ci`: the hosted checkout is shallow, where it would read one commit. Other branches, stashes
  and unreachable objects are not read.
- Tests: two more in `tests/unit/test_secret_scan.py` (a value committed and then removed is found in a throwaway repository).
  The throwaway-repository test is skipped where git is not installed (the container image); the hosted compose job
  failed on it once (commit `4b1e305`) before that condition was added. The no-git path has its own test.

## 2026-12-30 — A checkpoint for the audit chain (W13, W15)

- `GET /v1/governance/audit/integrity` now returns `head` (newest chained row and its hash) and accepts
  `checkpoint_row` with `checkpoint_hash`: whether that row still has the hash noted earlier.
- Why: someone able to rewrite the whole table and its head row can rebuild a chain that checks out. A test does
  exactly that and shows the chain alone reports intact while the checkpoint reports the rewrite.
- Still manual: a person has to note the pair and keep it elsewhere. Nothing signs, exports or anchors it.
  A matching checkpoint says nothing about rows written after it.
- Governance & audit view shows the pair and has a check control. Tests: two more in
  `tests/e2e/test_api_audit_chain.py`; browser suite 17 passed, 0 failed.

## 2026-12-30 — A concentration that builds up slowly (W06, W14)

- Found by a probe on development seeds: nine new callers of one database arriving over 3 or 9 steps were never
  reported as a concentration (0 of 5), only as a new dependency per step.
- `graph/anomaly.py` (engine `structural-2`): a node's dependents are also compared with the fewest it had in the
  earlier steps supplied; reported on a step in which the count grew, with lower confidence than a one-step jump.
- `anomaly_eval.evaluate_gradual`, seeds 200 to 219 run once: 20 of 20 reported for 1, 3, 9 and 18 steps with all
  earlier steps given (median: when 5 or 6 of 9 callers had arrived); 0 of 20 for 18 steps with 4 earlier steps.
- One-step held-out cases rerun after the rule change: every count unchanged, 242 false positives as before.
- Limit: the rule sees only the history a caller supplies. One shape of gradual change, generated data.
- Connected afterwards: the Incidents & drift view sends up to eight earlier recorded times as history and says how
  many; `tests/e2e/test_api_structural_findings.py` drives the route on ingested inventory (six services adopting
  one database a minute apart: one new dependency from two points, the concentration once the earlier minutes are given).

## 2026-12-30 — In-process ingestion rate in the benchmark report (W02, W14)

- The roll-up posts 1,000 generated envelopes (20 batches of 50) through `POST /v1/ingest/events` into a fresh
  SQLite store, then the same batches again. Recorded run: about 1,507 new envelopes per second logged and
  applied, about 5,935 per second recognized as repeats. Every envelope is accounted for and none is left waiting.
- One writer, one machine, in process, no network, no broker, not PostgreSQL: a floor for the code path, not a
  throughput figure for a deployment. The W02 throughput and recovery target stays NOT EVALUATED.
- The report now has 82 results (67 measured, all synthetic; 15 not evaluated).

## 2026-12-30 — Intervals on counted proportions in the benchmark report (W14)

- A result that is a proportion of generated cases now carries a 95% Wilson interval (`interval_95`): the
  detector precision and recall figures and the incident replay ratios, 26 results. Example: 40 of 40 reads
  1 with an interval of 0.912 to 1, so a clean sweep of 40 is not shown as certainty.
- The interval describes sampling from the generator only and says nothing about a real estate; the report,
  the API and the Benchmarks view say so. Error measures (forecast WAPE) and the posture census get none.
- Tests: one more in `tests/unit/test_enterprise_benchmarks.py`; expected values checked by a separate calculation.

## 2026-12-30 — Incident replay on generated cases (W10, W14)

- `aci.governance.incident_eval` and `scripts/eval_incident_replay.py`: generated incidents with one injected
  condition, replayed through the incident advice. Result file `docs/enterprise/benchmarks/incident-replay.json`.
- Held-out run (100 seeds × 8 kinds, run once): leading hypothesis correct 800/800, designed outcome 800/800,
  0 false attributions in 300 cases with no cause in scope. Blind spots, scored apart: cause missed 200/200
  (no recorded health; five steps away), abstained in all 200.
- Agreement is high by construction; this is a regression check on generated data and is labelled synthetic.
  The W10 target stays NOT EVALUATED. Two corrections were made on the development seeds before the held-out
  run and are described in the benchmarks README.
- The roll-up then had 80 results (65 measured, all synthetic; 15 not evaluated); 0 of 9 targets evaluated.
- Tests: `tests/unit/test_incident_replay.py` (3).

## 2026-12-30 — Hash chain over the governance audit trail (W13, W15)

- Migration 0014: each new governance audit row stores the hash of the tenant's previous row and its own hash
  (SHA-256 from the standard library; nothing custom). A head row per tenant records the newest hash and count.
- `GET /v1/governance/audit/integrity` recomputes the chain and reports the first break: a row whose content
  changed, a row removed or inserted, or newest rows removed. It reads only.
- Limits, stated in the answer itself: rows from before the migration have no hash; this shows tampering, it
  does not prevent it; the head is in the same database, with no external anchor or signature.
- On PostgreSQL a per-tenant advisory lock keeps two writers from naming the same predecessor.
- Governance & audit view: the latest audit rows (which the page did not list before) and the result of the
  chain check, with its main limit. Browser suite 17 passed, 0 failed.
- Tests: `tests/e2e/test_api_audit_chain.py` (5, each damaging its own store) and one PostgreSQL test.
  `make ci` exit 0 (656 tests); PostgreSQL lane 52 passed.

## 2026-12-30 — CloudEvents wrapper for ingestion (W02)

- `POST /v1/ingest/cloudevents`: a CloudEvents 1.0 event in the JSON format, or a batch, whose `data` is the
  ingestion envelope. It goes into the same log through the same checks. The event's `source` and `id` are the
  envelope's, so a repeat is a duplicate whichever route it arrived by.
- Only this platform's event type (`org.ucio.ingestion.envelope.v1`) is accepted. The tenant is the caller's:
  an envelope without one gets it, and one naming another tenant is refused.
- Read from the specification text at tag v1.0.2 before writing it (`docs/sources.md`). Not implemented:
  binary content mode, `data_base64`, other bindings. No conformance suite was run and no outside producer has
  used the route: implemented and tested locally, not interoperability-tested.
- Tests: two more in `tests/e2e/test_api_ingest.py`.

## 2026-12-30 — Failure-domain query (W05)

- `sparse.failure_domains` and `query: "failure_domains"` on `POST /v1/graph/analytics`: for each recorded
  region or zone, how many resources are recorded as placed there (directly or through a domain inside it) and
  how many placed elsewhere or nowhere rely on one of them. Bounded by the time budget; a cut-short answer is
  marked truncated.
- It is reachability over recorded statements, and says so: not a prediction of what fails, and a resource
  with no recorded placement is not known to be outside a domain (88 of 113 on the demo estate).
- Checked against a hand-worked estate and against NetworkX on a generated one. Shown in the Graph structure
  view. Not timed at scale.
- Decision recorded in the crosswalk: kept posture answers are not projected to RDF, because the vocabulary
  has no property for the answer itself.

## 2026-12-30 — Kept posture evaluations (W11)

- Migration 0013 `posture_evaluations`. `POST /v1/posture/evaluations/records` evaluates and keeps every answer;
  `GET` lists the kept ones, and `GET .../{id}` returns one with its answers. Keeping the same answers for the
  same times again returns the first record.
- Each record says what changed since the one before: new failures, resolved (a failure that now passes), no
  longer evaluated (a failure with no answer now, reported as that and never as resolved) and no longer decided.
  Two records are compared only when pack version, rules and parameters are the same; otherwise the record
  says why not.
- Security posture view: a "Keep this evaluation" button and the list of kept evaluations.
- The browser suite caught a fault before commit: the panel asked for records before the role's permission
  was known, so an analyst's page made a refused request. Fixed; suite 17 passed, 0 failed.
- Checks: `make ci` exit 0 (646 tests); PostgreSQL lane 51 passed.
- Not done: kept evaluations are not projected to RDF, and there is no CLI command to keep one.

## 2026-12-30 — Credential-pattern check in CI (W15)

- `scripts/secret_scan.py` reads every file git tracks and reports credential-shaped text: provider key
  formats, private key blocks, tokens, signed JWTs, URLs with a password, and a quoted value assigned to a name
  such as password or token. It prints file, line and pattern name, never the match. `make ci` runs it.
- The deliberate fake values (ingestion canaries in fixtures, demo bearer names) are allowed by exact text in
  the script; no path is exempt. Result on the repository: 0 findings.
- Limits: the working tree only, not git history; a pattern check, not proof that no secret is present.
- Also corrected the W06 row: its findings have a web view, and incident ranking reads structural changes.
- Tests: `tests/unit/test_secret_scan.py` (3).

## 2026-12-30 — Suppression control and calibration form

- Incidents & drift: a suppression of one kind of finding for 7, 30 or 90 days, with a reason. Suppressed
  findings stay in the list, marked; the page says a suppression deletes nothing and stops no detection.
- Ingestion & calibration: a form takes an observations file, fits the twin and records the run. A generated
  dataset is recorded and shown as generated; a file that is not JSON is not sent.
- Browser suite: 17 passed, 0 failed. Every web control named in the brief's remainders now exists except a
  suppression of a single subject and custom cascade models.

## 2026-12-30 — Benchmarks route and view (brief §4, W14)

- `GET /v1/benchmarks/enterprise` serves the committed `docs/enterprise/benchmarks/report.json` unchanged. It
  runs nothing. Where the file is absent (the container image does not ship `docs/`), unreadable or in another
  format, it answers `available: false` with the reason and no figures.
- `/benchmarks` shows the summary, the report's own notes and the 75 results with filters. All 9 targets read
  NOT EVALUATED and none is shown as met; the page says it is not a readiness assessment.
- Tests: `tests/e2e/test_api_benchmarks.py` (2). The route table now has 81 authenticated routes.

## 2026-12-30 — Planning studio view (brief §4)

- `/planning` sends a stated problem to `POST /v1/plans/resources` and shows the recommended allocation, the
  cheapest allocation that satisfies every constraint, the ordered steps with which need approval, and how
  many candidates each constraint ruled out; or the abstention with its reason.
- The problem the page opens with is an example of the format and is labelled as made-up figures, not the
  tenant's. The page does not build a problem from the tenant's inventory: nothing stored holds capacities or
  unit costs.
- Browser test: a plan, an abstention after one coefficient is changed, and invalid JSON that is not sent.
  Suite: 17 passed, 0 failed. The client now has eighteen views.

## 2026-12-30 — Every route declares its permission (W03)

- `packages/aci/api/access.py` holds one table of the permission each of the 80 authenticated routes needs.
  The identity dependency enforces it before the handler runs; a route missing from the table refuses
  everyone (503), so a new route cannot be reachable by accident. `/v1/health` is the only route without an
  identity.
- Behaviour change: creating a snapshot, scenario, forecast, experiment or plan comparison now needs
  `scenarios.run`. Before, any authenticated role could (auditor, security-analyst and policy-admin do not
  hold it). The demo identities all hold it, so the demo is unchanged.
- Twelve changing routes are still reachable on `inventory.read` because their handler or the governance
  service applies a stricter role check itself; the table names each, and a test pins that list.
- Tests: `tests/e2e/test_route_permissions.py` (3): the table matches the published contract exactly; an
  undeclared route refuses; an auditor and a policy admin are refused and nothing is created.

## 2026-12-30 — CLI: plan and calibrate

- `aci plan PROBLEM.json` plans over several resources or abstains, and says that no hard constraint was
  relaxed. `aci calibrate DATASET.json --rate R --pods N` fits the twin to a dataset file and prints the
  model's state, whether the data were generated or measured, and the gate's reasons. Neither reads a store
  for its answer and neither records anything (a test compares row counts).
- Recording a calibration run still goes through `POST /v1/twin/calibrations`.

## 2026-12-30 — Exception and dismissal controls

- Security posture: an operator can accept one failing answer for 30, 90 or 180 days with an owner and a
  justification. The answer stays a failure and is still counted as one; it is shown as accepted.
- Incidents & drift: a finding can be dismissed, only with a reason (the server refuses otherwise and the
  button stays disabled until one is typed). The page says dismissing is not a statement that the change was safe.
- Browser suite: 17 passed, 0 failed. Suppressions still have no control.

## 2026-12-30 — Graph structure view (brief §4, item 5)

- New view on `POST /v1/graph/analytics`: size, separate pieces, connectivity of the largest piece, single
  points, loops, resources wired alike, the ten most relied upon and the thinnest place with the
  relationships that cross it. Each figure is described as a property of the recorded graph, not a
  measurement, risk score or prediction. No route was added. Not on the page: reach, shortest path, clusters,
  layer filters and weights.
- Browser suite: 17 passed, 0 failed.

## 2026-12-30 — Stored enterprise records as RDF

- `packages/aci/graph/rdf_records.py` projects one tenant's stored findings, posture exceptions, incidents
  (with the hypotheses that rest on a record), calibration runs, proposals (with the model they rest on) and
  the registered operation types, limited to what was recorded by the time asked for.
- `aci validate --tenant` now validates these records together with the inventory graph.
- `tests/integration/test_rdf_records.py` (2 tests): the records conform in both validation phases; the
  incident-hypothesis and unvalidated-model queries return the real incident and proposal; another tenant
  and an earlier time see nothing. The calibration run in that test is inserted into the registry directly.
- Not projected: posture answers, failure scenarios, plans and graph measures. They are computed on request
  and not stored, so the failure-scenario query still returns nothing on real records.

## 2026-12-29 — Vocabulary release 0.2.0 (owner approved 2026-12-29)

- Six classes added: `u:FailureScenario`, `u:ResourcePlan`, `u:CalibratedModel`, `u:IncidentHypothesis`,
  `u:OperationType`, `u:GraphMeasure`, with 17 properties (three of them on the existing
  `u:DependencyEvaluation`), six shapes, examples in five modules and three queries
  (`ontology/queries/enterprise-*.rq`). Additions only; nothing deprecated; every new term carries
  `u:addedIn "0.2.0"`.
- All 34 vocabulary ontologies moved to `release/0.2.0` with `owl:priorVersion` naming 0.1.0. The sector
  package was not changed and keeps its own version. The Python package version is still 0.1.0;
  `GET /v1/ontology/modules` now reports the vocabulary version, which it previously took from the package.
- The two terms that sat under "Unreleased" (`u:AlertRule`, `u:EncryptionKey`) are released in 0.2.0.
- Tests: `tests/semantic` 175 passed (14 new: conformance of the examples, ten rejections, the three queries).
- Not done: the API objects are still not written as RDF, so the shapes and queries run on hand-written
  examples only. `ontology-crosswalk.md` says so.

## 2026-12-29 — Ingestion and calibration view (brief §4, items 2 and 6)

- New view on `GET /v1/ingest/health` and `GET /v1/twin/models`. On the demo estate the queue is empty and no
  model exists; the page says that an empty queue is not evidence that a source is sending, and that every
  prediction is uncalibrated. No route was added. Running a calibration still needs the API.
- Browser suite: 17 passed, 0 failed.

## 2026-12-29 — Incident form in the web client (brief §4, item 9)

- Incidents & drift: an operator chooses a service and symptoms from the fixed list and records an incident;
  the page then shows the outcome, the reason, the ranked hypotheses and the stated uncertainty. An analyst
  sees a note that the operator role is needed. Another tenant sees neither the incident nor the advice.
- Browser suite: 17 passed, 0 failed.

## 2026-12-29 — The calibration gate is recorded with every proposal (W04 → governance)

- When a proposal is made, the calibration gate is asked about the tenant's newest validated twin model (else
  its newest, else none) at the scenario's peak arrival rate and the proposed replica count. The answer is
  stored with the proposal's first transition and returned as `model_basis`; it is not recomputed on read.
- The governance page shows it to the approver. On the demo estate it reads: no model, uncalibrated, a
  simulation result and not evidence about a real system.
- `execution.admit` has a new check, "prediction rests on a validated, measured model". Absent, empty or
  negative, it refuses. That plane is still not connected to the service.
- Simulated proposals are not blocked: they change only the synthetic copy. This is a stated choice, not an
  oversight: "high-risk" is taken here to mean any change outside simulation.
- Tests: `tests/e2e/test_api_governance_basis.py`, `tests/unit/test_execution_plane.py`, and the browser test.

## 2026-12-29 — Dependency inventory (W15, supply chain)

- `scripts/dependency_inventory.py` writes `dependencies.cdx.json` (CycloneDX 1.5 shape) and `dependencies.md`
  from the two lock files: 59 Python and 118 npm packages (the npm count includes build-only packages).
  `make ci` fails when the committed inventory no longer matches the lock files.
- It found five packages with MPL or LGPL terms (certifi, hypothesis, pathspec, psycopg, psycopg-binary). They
  are listed for a person to read; no judgement about them is made here.
- Correction: `readiness.md` said package licences were recorded in `docs/sources.md`. That page records only
  the licences of the aligned vocabularies. The row now says what exists.
- Not done: validation against the official schema, a vulnerability scan, signing, the container base image.

## 2026-12-29 — Failure scenarios view and finding triage (brief §4, items 7 and 9)

- New view "Failure scenarios": choose a recorded resource and a duration; the page shows what the derived
  model says would be affected, through which path, the rules the model was derived by, and a ranking of
  single stops. It states that this is a calculation and not a forecast, and that nothing is injected.
  It uses the existing `POST /v1/cascades/simulations`; no route was added. Not on the page: custom models,
  interventions, repair and failover times, failure domains as shocks.
- Incidents & drift: an operator can acknowledge or reopen a finding. Dismissal, notes, feedback and
  suppressions still have no control.
- Browser suite: 17 passed, 0 failed (the enterprise test now covers both additions at two widths).

## 2026-12-29 — Ontology crosswalk, CLI commands, and a stricter incident rule

- `ontology-crosswalk.md`: each new contract object against the existing UCIO terms, with a test that the
  mapped terms exist and the six proposed ones do not. No term was minted; that is a vocabulary release.
- CLI: `aci posture`, `drift`, `runbooks`, `incident`, `cascade`. All read the local store and print advice;
  a test compares row counts before and after to show nothing is written.
- Correction to W10: a runbook was being recommended when only the caller's stated symptom pointed to the
  hypothesis. A stated symptom is not recorded evidence, so that case is now an abstention. On the demo estate
  (no replica shortfall recorded) a saturation incident therefore abstains; a recommendation from recorded
  evidence is covered by the unit tests. Step 11 of the walk is now "partly done" and says so.

## 2026-12-29 — Web views for posture, incidents and drift (brief §4, items 4, 9, 10)

- Two views in the existing React client: "Security posture" (answers with unknown and stale kept apart from
  pass, the server's no-compliance note, sources that did not read everything, suggested remediation as text,
  imported findings) and "Incidents & drift" (compare two recorded times and record findings, recorded
  findings, reported incidents, the runbook catalog with which entries have an execution path).
- `/v1/me` now lists the caller's permissions, so a page leaves out requests the role would be refused. The
  server still decides; a test shows the refusal is unchanged.
- `apps/web/e2e/enterprise.test.cjs` (two widths): an analyst is told what is missing and nothing is requested;
  an operator sees the answers; another tenant sees none of it.
- Not built: triage and suppression controls, an incident report form, exception entry, and views for
  telemetry health, spectral analytics, calibration, the cascade lab, the planning studio and
  benchmarks/readiness. Those routes are reachable through the API only.

## 2026-12-29 — End-to-end walk (brief §8)

- `make enterprise-scenario` (`scripts/enterprise_scenario.py`) walks the fifteen steps on the synthetic freight
  estate in one process and writes a report to `.demo/enterprise-scenario/` (not in git). Nine steps are done and
  six are partly done (ten and five before the incident rule below was tightened); each partly done step states what is missing. `tests/e2e/test_enterprise_scenario.py`
  runs the walk.
- Partly done: benign deployment changes and a removed dependency are not injected (scenarios never write
  observed state), spectral analysis is one spectrum with no before/after, compensation is shown in the
  governance tests and not in the walk, and exports come from other commands.
- The original `make demo` is unchanged. No browser walkthrough of the new routes exists yet.

## 2026-12-29 — M7 / W14 and W15 (first slices)

- W14: `make enterprise-benchmarks` writes `benchmarks/report.{json,md}` under a result schema. 60 values are
  measured, all synthetic. Nine targets from the brief are listed and all nine read NOT EVALUATED, each with the
  data it would need. A synthetic forecast error under the target is reported and still given no verdict.
- W15: a sweep that every versioned route refuses missing and bad credentials, hostile-input tests, property
  tests on the typed checks, and `readiness.md`. The readiness decision is no-go beyond a workstation.

## 2026-12-29 — M6 / W12 and W13 (first slices)

- W12: a verifier for decisions bound to a plan step, a call policy for counterpart services, and an import of
  external findings. All three are tested on fixtures. Neither new contract was agreed with a counterpart, so
  nothing here shows live interoperability, and the integration matrix says so.
- W13: a typed operation registry, the admission conditions as one check, and a lab adapter for Deployment
  replicas exercised with a mock client. The service does not use it. Lab modes stay refused.
- No sibling repository was modified; all three are at the commits inspected on 2026-12-20.

## 2026-12-29 — M5 / W10 incident hypotheses and runbook catalog (first slice)

- `governance/runbooks.py` ranks hypotheses for an incident from the tenant's own records and answers with a
  runbook, an escalation, a request for review or nothing. It creates no proposal and executes nothing.
- Identity changes, isolation, destructive changes, deletion, secret handling and disabling protections are
  escalations by construction; no catalog entry carries such an action, and a test checks that.
- Only one runbook is connected to an execution path: replica changes through the existing governed flow,
  which is simulated. The other four are honest descriptions without an adapter.
- An ownership change is kept as context with a low weight: on the demo it had first outranked a stated
  saturation symptom, which made no sense as a cause.
- Not done: reading alert streams, simulating non-replica runbook steps, an incident replay corpus.

## 2026-12-29 — M5 / W11 posture rules (first slice)

- `security/posture.py`: seven rules over facts the store already records. A missing fact is `unknown`, an old
  one is `stale`, and neither counts as a pass. On the demo estate: 10 pass, 6 fail, 21 unknown.
- The Kubernetes version rule concludes nothing unless the caller states which versions it supports; no list
  is built in, because that list changes and was not verified.
- An exception keeps the failure a failure and marks it accepted until it expires.
- No published control catalogue is mapped and nothing claims compliance. Nothing is scanned or probed.
- Most of the brief's rule areas (identity, network exposure, encryption, logging, vulnerabilities) need facts
  the connectors do not record yet; that is connector and ontology work, listed as open.

## 2026-12-29 — M4 / W09 multi-resource planner (first slice)

- `twin/optimize.py` plans over several typed variables at once, or abstains with a reason. Hard constraints are
  checked, counted and reported; none is ever traded against cost or relaxed, and every result says so.
- The hand-solved case (API replicas in front of a database tier with a connection limit) is matched by full
  enumeration and by the mixed-integer solve: 9 replicas and the larger tier at 2.10 per hour. With 60
  connections per replica the same problem has no feasible plan, and the solver proves it.
- Step ordering found a real gap while it was written: the first version allowed a step that made an already
  broken limit worse. It now refuses that, and the test checks every step.
- `POST /v1/plans/resources` is advice: it creates no proposal. With a model id it takes the gate from the
  caller's calibration registry, so a caller cannot declare its own model validated.
- Not done: coupling to the calibrated twin for latency, robust and receding-horizon methods, carbon, turning a
  plan into governed proposals.

## 2026-12-29 — M4 / W08 cascading failure simulation (first slice)

- `twin/cascade.py`: a scenario engine over a typed model (`cascade-model/1`). Mechanisms are selected per
  scenario and the result says when one was selected and unused, or needed and not selected.
- The golden cases are worked out by hand in the tests: a chain failing after its delays with the loss as the
  area, repair travelling back, soft and fallback levels, two-of-three groups, three replicas of 40 carrying 90
  that all trip once one is lost, and a pool that stays down after its cause is repaired because members never
  return together.
- A shock on a shared failure domain takes its members together (0.30 joint share against about 0.09 for
  independent shocks, 1,000 runs).
- From the recorded graph a model has reachability only: the graph records no capacities, delays or
  probabilities and none are assumed. On the demo estate, losing the cluster stops every service realized on it.
- Nothing is injected anywhere; the route stores nothing. No lab validation was run (none is authorized).

## 2026-12-29 — M3 / W06 structural anomaly engine (first slice)

- `graph/anomaly.py`: stated rules over two snapshots, with thresholds from the tenant's earlier steps where
  there are at least four. Pods coming and going, declared changes and incompletely scanned classes are taken
  out before anything is reported. No finding is a root cause or an authorization, and each says so.
- Scored on held-out generated cases (`docs/enterprise/benchmarks/`): 680 steps, no finding on any
  scaling or declared-change step; three detectors have precision between 0.28 and 0.50 because small
  undeclared partial scans read as deletions and every access change is reported. Recall on the labelled
  cases is 1.00, which mostly restates the rules.
- The first evaluation run showed 594 false positives from undeclared partial scans in 10 cases; the
  suspected-gap rule was added because of it and the figure is now zero for large gaps, unchanged for small ones.
- Second slice: findings are stored (migration 0009), one row per finding however often it is seen; a resolved
  finding that returns is reopened, a dismissed one stays dismissed. Suppressions always expire. Routes under
  `/v1/findings/structural`; scanning and triage need the new `findings.triage` permission (operator,
  security-analyst). Classes whose last source scan was partial, failed or denied are treated as unseen.
- On the demo estate a scan from 09:00 finds the owner change, a workload down to one member and the billing
  source's first appearance (one finding for the new class, not one per relationship type).
- Not built yet: web view; W09/W10 do not read findings yet.

## 2026-12-29 — M3 / W07 spectral, symmetry and topology library (first slice)

- `graph/spectral.py` on sparse snapshots. Every result names the operator it used (direction is discarded for
  spectra, on purpose and in writing; weights are strengths, never costs) and what the figure does and does not
  mean.
- Checked against closed forms (paths, cycles, cliques), a dense NumPy reference, relabelling, and a barbell
  whose bridge the cut, the bridge finder and the two-cluster split must all find.
- The reference tests found two real defects, both fixed: repeated eigenvalues undercounted by a single-vector
  solver, and a factorization ordering that made 10k nodes take 23 s (now 1.4 s).
- Limits are refusals, not silent approximations: eigenvalues to 50,000 nodes per connected piece and only when
  the solver's residual is below 1e-6; exact orbits to 64 nodes; refinement to 50,000; bridges to 250,000.
- Not built: persistent homology, directed operators, cross-layer comparison.

## 2026-12-29 — M2 / W04 twin calibration (first slice)

- `twin/calibrate.py` fits stage times, cache hit rate and variability from the calibration windows, chooses the
  service-time family on the validation windows and never reads the held-out windows (tested by changing
  everything in them and getting the same fit).
- On generated ground truth: parameters recovered within 6%; validation P95 error 1–6% over six generated
  datasets; prediction ranges held the observation in 64 of 72 checks (nominal 80%) once parameter
  uncertainty was drawn into each run. Before that change they held 1 of 6, which is why it was made.
- Failure cases behave as intended: a truth whose database concurrency differs (not estimated) fails validation
  and stays `calibrated`; a log-normal tail is named a structure mismatch; too little data is `unsupported`.
- `gate` refuses high-risk use unless the model is validated, fitted to measured data, passed a held-out test
  and the load is inside the validated range. A model fitted to generated data is always refused.
- NOT EVALUATED: error against real measurements. None exist in this repository and none were invented.

## 2026-12-29 — M2 / W05 sparse graph analytics (first slice)

- `graph/sparse.py`: snapshots as arrays and compressed adjacency, no dense matrix; queries take a budget and
  say `exact` or `truncated`. Each query is checked against NetworkX on generated graphs and on the demo graph.
- `POST /v1/graph/analytics`: the caller's tenant only, budgets capped by the server, node lists paged.
- Measured (`docs/enterprise/benchmarks/`): 10k, 100k and 1M generated nodes, in-process. At 1M nodes
  p99 is under 2 ms for neighbourhood, reach from a random service and shortest path; reach into a top hub has
  p99 14 ms and 21 of 50 such queries were truncated by the 50,000-node budget.
- Not measured: building a snapshot from the assertion store at those sizes; anything over HTTP or under load.
- Not built: durable graph jobs, incremental metrics, communities, redundancy and failure-domain queries.

## 2026-12-29 — M1 / W02 durable ingestion log (first slice)

- `ingestion/bus.py` with migration 0007 and ADR 0010: the log lives in the store, so the built-in consumer
  applies a record and advances its offset in one transaction.
- Tested: a stop between applying and acknowledging neither loses nor repeats a record (new process on the
  same file store; and on PostgreSQL); replay materializes nothing twice; late records keep their event time;
  a full log answers the producer (HTTP 429 with Retry-After) and keeps nothing of the refused record;
  failing records are set aside with a reason and can be replayed; health is per tenant.
- API: `POST /v1/ingest/events` (needs `connectors.manage`), `GET /v1/ingest/health`. These are the first
  routes that check a permission instead of a role.
- Not built: protocol receivers (OTLP, Prometheus, CloudEvents), schema registry and upcasting, windowed
  stream processing, tiered metric storage, an external broker adapter. No throughput figure: NOT EVALUATED.

## 2026-12-29 — M1 / W01 live read-only transports (first slice)

- `connectors/live.py`: four read-only adapters behind a profile an operator must write and opt into
  (`docs/enterprise/live-collection.md`). Request and response shapes were read from the providers' pages on
  2026-12-29 (`docs/sources.md`).
- Tested with fake senders: pagination, throttling with retry-after, denial, timeout, transport error, expired
  page token, truncated result, unexpected shape, request budget, and that no incomplete scan retires a resource.
- `aci live-check` validates a profile and sends nothing. No sender exists in this build, so no real scan can
  be started from it; that is the blocker, together with an operator's read-only identity.
- Not built: OCI adapter (shape unverified), Kubernetes watch, incremental change feeds, per-property coverage.

## 2026-12-29 — M1 / W03 verified identity (first slice)

- `ACI_AUTH=oidc`: bearer JWTs verified by PyJWT against a JWKS file (ADR 0009). New dependency group `auth`
  (PyJWT 2.15.1, cryptography 51.0.1), locked.
- Tested refusals: expired, not yet valid, wrong issuer, wrong audience, missing claims, over-long lifetime,
  tampered signature, changed claims, `alg: none`, public key used as a shared secret, unknown key id, unknown
  tenant, no known role, revoked subject or token, unreadable revocation list (denies).
- Key rotation without restart, rate-limited; an unreadable key set keeps the keys already held.
- Every operation in the API document answers 401 without a valid credential, in both modes (every operation
  in the document; health, the API page and the contract are public). An unconfigured provider answers 503 to all.
- The server refuses to start with demo identities on a non-loopback address, an unknown mode or incomplete
  OIDC settings. The compose profile uses a flag named for what it does.
- Open in W03: permissions are defined and tested but routes still check roles; browser login; mTLS; row
  policies; the worker and CLI paths are not yet covered by the permission matrix.

## 2026-12-29 — M0 baseline

- Brief saved verbatim as `docs/enterprise/implementation-brief.md`.
- Baseline taken at `ba9fb79`: `make validate`, `make demo`, `make ci` (478 tests), PostgreSQL lane (49) and
  browser tests (15) all pass; figures and versions in `implementation-plan.md`.
- Inventory traced in code for all 15 workstreams (`requirements-matrix.md`). Two have no implementation
  at baseline (W06, W07); the rest exist in an offline or fixture-tested form.
- Nothing in the repository is verified against a real provider, identity provider, broker, lab or sibling
  service, and this extension does not change that without an operator's authorization.
