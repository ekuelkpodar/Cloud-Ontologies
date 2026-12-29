# Enterprise contracts and the UCIO vocabulary

The enterprise extension added API contracts (JSON Schemas under `packages/contracts/`). It added **no ontology
term**. This page says which existing UCIO term each contract object corresponds to, and which objects have no
term yet. `tests/semantic/test_enterprise_crosswalk.py` checks that every term named in the first table exists in
the Turtle files and that every proposed term in the second table does not, so this page cannot drift silently.

The correspondence is a reading aid. The API objects are not serialized as RDF, are not validated by the SHACL
shapes and are not reachable by the competency queries. Doing that is the open work at the bottom.

## Objects that correspond to an existing term

| Contract object | Route | UCIO term | How close |
|---|---|---|---|
| Structural finding | `/v1/findings/structural` | `u:Finding` | a deviation in recorded structure; the ontology's definition speaks of a weakness or deviation |
| Imported finding | `/v1/findings/external` | `u:Finding` | the source's statement, kept with its origin |
| Posture rule | `/v1/posture/rules` | `u:Control` | a rule checks one safeguard on recorded facts; no published control is mapped |
| Posture answer | `/v1/posture/evaluations` | `u:Assessment` | a dated judgement with evidence references; `unknown` and `stale` have no counterpart value in the ontology |
| Evidence reference of an answer | same | `u:Evidence` | referenced by assertion id, not copied |
| Posture exception | `/v1/posture/exceptions` | `u:Exception` | an approved, time-limited deviation |
| Suggested remediation | same | `u:Remediation` | text for a person; not a proposal |
| Incomplete source scan | same | `u:CoverageDeclaration` | the reason an absent fact stays unknown |
| Incident | `/v1/incidents` | `u:Incident` | the API object adds ranked hypotheses, which the ontology does not model |
| Runbook | `/v1/runbooks` | `u:Runbook` | the catalog adds risk class, verification and rollback fields |
| Stated symptom | `/v1/incidents` | `u:Alert` | loosely: symptoms are stated by the caller, not fired by a rule |
| Cascade result for a service | `/v1/cascades/simulations` | `u:DependencyEvaluation` | impact state for a scenario; the timed, stochastic parts have no term |
| Any simulated or planned output | cascade, plan, calibration | `u:DerivedConclusion` | computed from other statements; never overwrites observed state |
| Redundancy and failure domains in a cascade model | same | `u:RedundancyGroup`, `u:FailureDomain`, `u:DependencyGroup`, `u:AlternatePath` | used as inputs when the model is derived from the graph |
| Quota and budget limits of a plan | `/v1/plans/resources` | `u:Quota` | as a hard constraint |
| Governed proposal, decision, approval, execution, verification | `/v1/proposals` and the execution plane | `u:Proposal`, `u:PolicyDecision`, `u:Approval`, `u:Execution`, `u:Verification` | unchanged from the base platform |
| Plan-bound external decision | `integrations/decisions.py` | `u:PolicyDecision` | another system's decision, accepted only when bound to the plan |

## Objects with no term yet

Proposed names only. None of these IRIs exists; minting them is a vocabulary release (a new version, a changelog
entry, shapes, examples and at least one competency query each) and has not been done.

| Contract object | Proposed term | Why an existing term does not fit |
|---|---|---|
| Failure scenario (shocks, mechanisms, horizon) | `u:FailureScenario` | `u:DependencyEvaluation` is the result, not the scenario |
| Resource plan and its alternatives | `u:ResourcePlan` | `u:Proposal` is a bounded change awaiting a decision; a plan is advice and may never become one |
| Calibrated twin model and its validation | `u:CalibratedModel` | `u:Model` is defined as a trained model asset of the AI domain |
| Incident hypothesis | `u:IncidentHypothesis` | nothing models a ranked, unconfirmed explanation |
| Registered execution operation | `u:OperationType` | `u:Execution` is one attempt, not the registered kind of operation |
| Graph measure (spectral or structural) | `u:GraphMeasure` | `u:Observation` is a measured sample of a metric series, not a computed property of a snapshot |

## Open work

1. Decide the release that carries the six terms above, with definitions reviewed against the stability rule in
   `ontology/CHANGELOG.md`.
2. Add shapes and examples, run `.venv/bin/ucio codegen`, and add competency queries (for example: which
   findings were open on a resource when an incident began).
3. Only then project findings, answers and incidents as assertions, so that they carry provenance and
   bitemporal history like the rest of the graph.
