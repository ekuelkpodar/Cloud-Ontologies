# UCIO vocabulary change history

Term IRIs under `https://example.org/ucio/core/` are stable. A term's meaning never changes
under the same IRI; a changed meaning gets a new term and the old one is deprecated with
`owl:deprecated true`, `u:deprecatedIn` and `u:successor`.

## 0.2.0 — 2026-12-29

Additions only: no existing term changes meaning, and nothing is deprecated. Every ontology's version IRI moves
to `release/0.2.0` and names its predecessor with `owl:priorVersion`. New terms carry `u:addedIn "0.2.0"`.

- Added `u:FailureScenario` with `u:shockTarget` and `u:horizonSeconds` (reliability): a stated what-if, never an observation.
- Added `u:IncidentHypothesis` with `u:hypothesisFor` and `u:hypothesisShare` (service management): a ranked, unconfirmed
  explanation; the share is a weight, not a probability.
- Added `u:ResourcePlan` with `u:plansFor` and `u:constrainedBy` (capacity): advice, not a proposal.
- Added `u:GraphMeasure` with `u:measureOf`, `u:measureName` and `u:measureValue` (dependencies): a property of the
  recorded graph, not a measurement of a system.
- Added `u:evaluates`, `u:evaluatedState` and `u:evaluatedUnder` on the existing `u:DependencyEvaluation`, so that an
  evaluation can say what it judged, how, and under which scenario.
- Added `u:CalibratedModel` with `u:calibrationState` and `u:fittedToOrigin`, and `u:restsOn` from a proposal
  (autonomous operations). Distinct from `u:Model` of the AI domain.
- Added `u:OperationType` with `u:riskClass` and `u:reversible` (autonomous operations).
- Added shapes for the six new classes and three competency queries (`ontology/queries/enterprise-*.rq`).
- Added the annotation property `u:addedIn`.
- Added `u:AlertRule` (observability) and `u:EncryptionKey` (security) so that monitoring and key-management
  inventory maps to a class that means what the resource is. Additions only: no existing term changes.
  (These two were listed as unreleased under 0.1.0 and are released here.)

## 0.1.0 — 2026-12-20

- First release. Core (assertions, evidence kinds, dependency groups, relationship registry),
  30 domain modules (20 at core depth, 10 at extension depth), provider extensions for AWS, Azure,
  Google Cloud, OCI, Kubernetes and private infrastructure, SHACL shapes, external alignments.
- Deprecated: `u:requires` → successor `u:dependsOn` (pre-release name; kept to exercise the
  deprecation and migration path, see `tests/semantic/test_vocabulary.py`).
