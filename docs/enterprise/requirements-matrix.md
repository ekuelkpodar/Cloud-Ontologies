# Enterprise extension — requirements matrix

One row per workstream of `docs/enterprise/implementation-brief.md`. "Existing" is what the repository had at
the M0 baseline (commit `ba9fb79`), traced in code, not taken from documentation. Maturity uses the brief's
words: offline / fixture-tested / emulator-tested / lab-verified / production-approved. The row is updated as
work lands; `docs/enterprise/status.md` has the dated log.

| WS | Requirement | Existing at baseline | Added by this extension | Evidence command | Maturity | External blocker |
|---|---|---|---|---|---|---|
| W01 | Live multi-cloud discovery | `connectors/collect.py` (`Transport` protocol, `RecordedTransport`, `Collector`), 28 mapping packs / 59 kinds, Kubernetes and Terraform readers; recorded payloads only | — | `pytest tests/integration/test_ingestion.py` | fixture-tested | authorized accounts and an operator's permission for any live scan; a real OCI search response |
| W02 | Continuous telemetry ingestion | `ingestion/pipeline.py` (idempotent envelope, redaction), `connectors/otel.py` (spans), `store/metrics.py` (series outside RDF history) | — | `pytest tests/integration/test_ingestion.py` | offline | a broker and a telemetry source for load figures |
| W03 | Production authentication and authorization | `api/auth.py`: fixed demo bearers, refused unless `ACI_AUTH=demo`; three roles; a proposal cannot be reviewed by its author | `ACI_AUTH=oidc`: JWT verified with PyJWT (algorithm allow-list, key id, signature, issuer, audience, expiry, lifetime, rotation, revocation); tenant and roles from claims only; permission model with human-only approval and dispatch; start-up refusal of unsafe configuration; every operation checked for a credential in both modes (ADR 0009) | `pytest tests/unit/test_auth_oidc.py tests/e2e/test_api_identity.py` (16 tests) | offline: verified against keys generated in the tests | a real identity provider; browser login flow; service-to-service mTLS; PostgreSQL row policies |
| W04 | Twin calibration with measurements | `twin/` DES and fluid model, calibration block on scenarios, forecast evaluation with held-out windows; all synthetic | — | `pytest tests/unit/test_twin.py` | offline, uncalibrated | measured time series |
| W05 | Enterprise-scale graph processing | SQLite and PostgreSQL stores, rebuildable projection with digest parity, optional Neo4j HTTP sink, bounded neighbourhood / path / impact queries | — | `pytest tests/integration/test_remote_projection.py tests/integration/test_sparql_parity.py` | offline; PostgreSQL tested locally | hardware for the 1M-node tier |
| W06 | Structural anomaly detection | none (drift report compares desired and observed configuration only) | — | — | not started | labelled real changes |
| W07 | Spectral, symmetry, topology intelligence | none | — | — | not started | — |
| W08 | Cascading failure simulation | single-workload fault injection in the DES (cache, queue, database, failover) | — | `pytest tests/unit/test_twin.py -k failover` | offline | an authorized lab for validation |
| W09 | Multi-resource, multi-objective optimisation | `twin/plans.py`: bounded candidates for one deployment, hard gates, Pareto frontier, infeasibility report | — | `pytest tests/integration/test_scenarios.py` | offline | measured data for any savings claim |
| W10 | Incident remediation beyond scaling | governed replica proposal lifecycle (propose, approve, simulate, verify, compensate, halt) | — | `pytest tests/integration/test_governance.py` | offline, simulated | a lab |
| W11 | Cloud security posture management | compliance assessment records answered by CQ13; no rule packs | — | `pytest tests/integration/test_question_answers.py` | offline | control texts whose licence allows mapping; native findings |
| W12 | Ecosystem integration | offline adapters for AEGIS, cyber-defense, network-dynamics, equation discovery, sector crosswalk; inspected at pinned commits | — | `pytest tests/contract/test_integrations.py` | fixture-tested | running counterparts |
| W13 | Governed execution adapters | `SimulatedExecutor` only; plan digest, approval bound to digest, kill switch, lost-acknowledgement recovery | — | `pytest tests/integration/test_governance.py` | offline, simulated | a sanctioned lab and its operator |
| W14 | Accuracy and performance benchmarks | `experiments/benchmarks` (four-controller report), `quality/corpus.py` scoring harness, `tests/performance` | — | `make benchmark` | synthetic | independently labelled corpus |
| W15 | Reliability and security validation | threat model, runbooks, compose profile on CI, backup and offboarding commands, request probes turned into tests | — | `make ci`, `scripts/compose-smoke.sh` | development | an operator's RPO/RTO, an environment for failover |
