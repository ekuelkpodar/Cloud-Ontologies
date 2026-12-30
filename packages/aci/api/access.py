"""The permission every authenticated route needs before its handler runs.

One table, read by the identity dependency: a route that is not listed here is refused, so a new route cannot
be reachable by accident. Where a comment names a role, the handler or the governance service applies that
stricter check as well; the entry here is the least a caller must hold to reach it at all.
`/v1/health` is the only route with no identity and is not listed.
"""

from __future__ import annotations

from .auth import AuthError, Principal, permit

ROUTE_PERMISSIONS: dict[tuple[str, str], str | None] = {
    ("GET", "/v1/me"): None,  # any authenticated caller
    ("GET", "/v1/time"): None,  # any authenticated caller
    ("GET", "/v1/ontology/terms"): "inventory.read",
    ("GET", "/v1/ontology/modules"): "inventory.read",
    ("GET", "/v1/ontology/mappings"): "inventory.read",
    ("POST", "/v1/validation"): "inventory.read",
    ("POST", "/v1/ingestions"): "inventory.read",  # operator role, in the route
    ("POST", "/v1/ingest/events"): "connectors.manage",
    ("POST", "/v1/ingest/cloudevents"): "connectors.manage",
    ("GET", "/v1/ingest/health"): "inventory.read",
    ("GET", "/v1/resources"): "inventory.read",
    ("GET", "/v1/resources/{resource_id}"): "inventory.read",
    ("POST", "/v1/aliases/lookup"): "inventory.read",
    ("GET", "/v1/graph/neighborhood"): "inventory.read",
    ("GET", "/v1/graph/impact"): "inventory.read",
    ("GET", "/v1/graph/path"): "inventory.read",
    ("POST", "/v1/graph/analytics"): "inventory.read",
    ("POST", "/v1/cascades/simulations"): "scenarios.run",
    ("POST", "/v1/cascades/simulations/records"): "scenarios.run",
    ("GET", "/v1/cascades/simulations/records"): "inventory.read",
    ("GET", "/v1/cascades/simulations/records/{simulation_id}"): "inventory.read",
    ("GET", "/v1/runbooks"): "inventory.read",
    ("GET", "/v1/benchmarks/enterprise"): "inventory.read",
    ("POST", "/v1/incidents"): "changes.propose",
    ("GET", "/v1/incidents"): "inventory.read",
    ("GET", "/v1/incidents/{incident_id}"): "inventory.read",
    ("POST", "/v1/findings/external"): "connectors.manage",
    ("GET", "/v1/findings/external"): "findings.read",
    ("GET", "/v1/posture/rules"): "findings.read",
    ("POST", "/v1/posture/evaluations"): "findings.read",
    ("POST", "/v1/posture/evaluations/records"): "findings.triage",
    ("GET", "/v1/posture/evaluations/records"): "findings.read",
    ("GET", "/v1/posture/evaluations/records/{evaluation_id}"): "findings.read",
    ("GET", "/v1/posture/exceptions"): "findings.read",
    ("POST", "/v1/posture/exceptions"): "findings.triage",
    ("POST", "/v1/findings/structural/scans"): "findings.triage",
    ("GET", "/v1/findings/structural"): "findings.read",
    ("GET", "/v1/findings/structural/suppressions"): "findings.read",
    ("POST", "/v1/findings/structural/suppressions"): "findings.triage",
    ("GET", "/v1/findings/structural/{finding_id}"): "findings.read",
    ("POST", "/v1/findings/structural/{finding_id}/triage"): "findings.triage",
    ("GET", "/v1/assertions/{assertion_id}"): "inventory.read",
    ("GET", "/v1/assertions/{assertion_id}/evidence"): "inventory.read",
    ("POST", "/v1/snapshots"): "scenarios.run",
    ("GET", "/v1/snapshots"): "inventory.read",
    ("GET", "/v1/snapshots/diff"): "inventory.read",
    ("GET", "/v1/quality"): "inventory.read",
    ("GET", "/v1/drift"): "inventory.read",
    ("GET", "/v1/conflicts/{conflict_id}"): "inventory.read",
    ("POST", "/v1/conflicts/{conflict_id}/decisions"): "inventory.read",  # operator role, in the route
    ("GET", "/v1/questions"): "inventory.read",
    ("GET", "/v1/questions/{number}"): "inventory.read",
    ("GET", "/v1/twin/reference"): "inventory.read",
    ("POST", "/v1/twin/calibrations"): "connectors.manage",
    ("POST", "/v1/plans/resources"): "scenarios.run",
    ("POST", "/v1/plans/resources/records"): "scenarios.run",
    ("GET", "/v1/plans/resources/records"): "inventory.read",
    ("GET", "/v1/plans/resources/records/{plan_id}"): "inventory.read",
    ("GET", "/v1/twin/models"): "inventory.read",
    ("GET", "/v1/twin/models/{model_id}"): "inventory.read",
    ("POST", "/v1/scenarios"): "scenarios.run",
    ("GET", "/v1/scenarios"): "inventory.read",
    ("GET", "/v1/scenarios/{scenario_id}"): "inventory.read",
    ("POST", "/v1/forecasts"): "scenarios.run",
    ("GET", "/v1/forecasts/evaluation"): "inventory.read",
    ("POST", "/v1/experiments"): "scenarios.run",
    ("GET", "/v1/experiments"): "inventory.read",
    ("GET", "/v1/experiments/{experiment_id}"): "inventory.read",
    ("POST", "/v1/experiments/{experiment_id}/cancel"): "scenarios.run",
    ("POST", "/v1/experiments/{experiment_id}/replay"): "scenarios.run",
    ("POST", "/v1/plans/compare"): "scenarios.run",
    ("GET", "/v1/explanations/replica-rejection"): "inventory.read",
    ("GET", "/v1/governance"): "inventory.read",
    ("GET", "/v1/governance/audit"): "inventory.read",
    ("GET", "/v1/governance/audit/integrity"): "inventory.read",
    ("PUT", "/v1/governance"): "inventory.read",  # role and human checks in the governance service
    ("POST", "/v1/proposals"): "inventory.read",  # role and human checks in the governance service
    ("GET", "/v1/proposals"): "inventory.read",
    ("GET", "/v1/proposals/{proposal_id}"): "inventory.read",
    ("POST", "/v1/proposals/{proposal_id}/review"): "inventory.read",  # role and human checks in the governance service
    ("POST", "/v1/proposals/{proposal_id}/execute"): "inventory.read",  # role and human checks in the governance service
    ("POST", "/v1/proposals/{proposal_id}/resume"): "inventory.read",  # role and human checks in the governance service
    ("POST", "/v1/proposals/{proposal_id}/cancel"): "inventory.read",  # role and human checks in the governance service
    ("GET", "/v1/decisions/{decision_id}"): "inventory.read",
    ("POST", "/v1/simulated-environment/{target_uid}/inject"): "inventory.read",  # role and human checks in the governance service
    ("GET", "/v1/integrations"): "inventory.read",
    ("GET", "/v1/experiments/{experiment_id}/bundle"): "inventory.read",
    ("GET", "/v1/integrations/equations"): "inventory.read",
    ("POST", "/v1/integrations/equations"): "inventory.read",  # operator role, in the route
    ("POST", "/v1/integrations/equations/{proposal_id}/review"): "inventory.read",  # approver role, in the route
    ("GET", "/v1/capabilities"): "inventory.read",
    ("POST", "/v1/capabilities/{name}"): "inventory.read",  # each capability names its own role
}


def enforce(principal: Principal, method: str, path: str | None) -> None:
    """Refuse unless the caller holds what the matched route declares. An undeclared route refuses everyone."""
    try:
        needed = ROUTE_PERMISSIONS[(method.upper(), path or "")]
    except KeyError:
        raise AuthError(503, "this route declares no permission") from None
    if needed is not None:
        permit(principal, needed)
