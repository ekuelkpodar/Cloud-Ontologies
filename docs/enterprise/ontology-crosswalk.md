# Enterprise contracts and the UCIO vocabulary

The enterprise extension added API contracts (JSON Schemas under `packages/contracts/`). This page says which
UCIO term each contract object corresponds to. Six of those terms were added in vocabulary release 0.2.0
(see `ontology/CHANGELOG.md`); the rest existed before. `tests/semantic/test_enterprise_crosswalk.py` checks
that every term named here exists in the Turtle files, so this page cannot drift silently.

What is written as RDF (`packages/aci/graph/rdf_records.py`, included in `aci validate` for a tenant):
structural findings, posture exceptions, incidents with the hypotheses that rest on a record, calibration
runs, proposals with the model they rest on, and the registered operation types. Those records are validated
by the shapes, and the incident-hypothesis and unvalidated-model queries answer on them
(`tests/integration/test_rdf_records.py`).

What is **not written as RDF**: failure scenarios and their evaluations, resource plans and graph measures are
computed on request and returned, not kept. Posture answers are stored when an evaluation is kept (migration 0013)
but are not projected: `u:Assessment` has no property for the answer itself, so a projected answer would carry its
result only in a label. Adding that property is a vocabulary change and has not been made. For those the
shapes and the failure-scenario query are exercised on the hand-written module examples only. A hypothesis that
rests only on a stated symptom is also left out of the projection, since a symptom is not a record.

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

## Objects whose term was added in release 0.2.0

| Contract object | Term | Properties added with it | Shape |
|---|---|---|---|
| Failure scenario (stopped resources, horizon) | `u:FailureScenario` | `u:shockTarget`, `u:horizonSeconds`; `u:evaluatedUnder` from an evaluation | tenant; at least one stopped resource; a positive horizon if stated |
| Resource plan | `u:ResourcePlan` | `u:plansFor`, `u:constrainedBy` | tenant; what it plans for; the inputs it was derived from |
| Calibrated twin model | `u:CalibratedModel` | `u:calibrationState`, `u:fittedToOrigin`; `u:restsOn` from a proposal | tenant; one of five states; synthetic or real |
| Incident hypothesis | `u:IncidentHypothesis` | `u:hypothesisFor`, `u:hypothesisShare` | tenant; exactly one incident; a share in 0..1; at least one record behind it |
| Registered execution operation | `u:OperationType` | `u:riskClass`, `u:reversible` | one risk class; reversibility stated |
| Graph measure (spectral or structural) | `u:GraphMeasure` | `u:measureOf`, `u:measureName`, `u:measureValue` | tenant; one name; one value; the snapshot it came from |

Not modelled by these terms: mechanisms, delays and probabilities of a scenario; a plan's alternatives and
objective values; a model's parameters and validity envelope; the parameter bounds of an operation type.

## Open work

1. Decide whether scenarios, plans, posture answers and graph measures should be stored. Until they are, there
   is nothing to project and their terms describe objects that exist only in a response.
2. The projected records carry a tenant and a recorded time, but not the full assertion form (both time axes,
   evidence kind, source) that the inventory graph has.
3. Decide whether the parts listed as not modelled deserve terms.
