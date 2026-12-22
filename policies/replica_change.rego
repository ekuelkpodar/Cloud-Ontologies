# Replica-change policy for a local OPA (optional engine). Mirrors packages/aci/governance/policy.py rule for rule.
# Query: data.aci.replica.result  — the application fails closed on anything but a well-formed result.
package aci.replica

import rego.v1

policy_version := "demo-v1"

deny contains {"code": "kill_switch", "detail": "the kill switch is engaged"} if input.kill_switch

deny contains {"code": "mode", "detail": "the tenant is not in simulated mode"} if input.mode != "simulated"

deny contains {"code": "lab_disabled", "detail": "lab execution is disabled in this release"} if input.requested_mode != "simulated"

deny contains {"code": "operation", "detail": "only set_replicas is permitted"} if not input.operation in input.policy.allowed_operations

deny contains {"code": "wrong_tenant", "detail": "the proposal belongs to another tenant"} if input.tenant != input.plan_tenant

deny contains {"code": "unapproved_target", "detail": "the target is not on the allowlist"} if not input.target.uid in input.policy.target_uids

deny contains {"code": "unexpected_cluster", "detail": "the target is in an unexpected cluster"} if input.target.cluster_scope != input.policy.cluster_scope

deny contains {"code": "namespace_mismatch", "detail": "the target is in an unexpected namespace"} if input.target.namespace != input.policy.namespace

deny contains {"code": "bounds", "detail": "the requested replica count is outside the policy bounds"} if input.to < input.bounds.minimum

deny contains {"code": "bounds", "detail": "the requested replica count is outside the policy bounds"} if input.to > input.bounds.maximum

deny contains {"code": "step", "detail": "the change exceeds the maximum step"} if abs(input.to - input.from) > input.bounds.maximum_step

deny contains {"code": "no_change", "detail": "the proposal changes nothing"} if input.to == input.from

deny contains {"code": "insufficient_headroom", "detail": "the connection budget does not allow this many pods"} if input.to > input.headroom.max_api_pods

deny contains {"code": "stale_snapshot", "detail": "the snapshot is older than the policy allows"} if input.evidence.snapshot_age_seconds > input.policy.max_snapshot_age_seconds

deny contains {"code": "stale_metrics", "detail": "demand metrics are missing or too old"} if not metric_fresh

deny contains {"code": "stale_projection", "detail": "the graph read model is behind the store; rebuild or catch up first"} if not projection_current

deny contains {"code": "missing_evidence", "detail": "no successful experiment supports the change"} if not input.evidence.experiment_ok

deny contains {"code": "source_incomplete", "detail": "a required source is incomplete"} if not input.evidence.sources_complete

deny contains {"code": "expired", "detail": "the proposal has expired"} if input.now >= input.expires_at

deny contains {"code": "altered_proposal", "detail": "the stored plan no longer matches its digest"} if input.plan_digest != input.stored_digest

deny contains {"code": "new_deployment", "detail": "the target changed since the proposal was made"} if input.state.resource_version != input.expected_version

deny contains {"code": "state_drift", "detail": "the current replica count differs from the proposal"} if input.state.replicas != input.from

deny contains {"code": "concurrent_controller", "detail": "another controller owns the replica count"} if count(input.state.controllers) > 0

deny contains {"code": "cooldown", "detail": "the cooldown since the last action has not passed"} if input.state.seconds_since_last_action < input.policy.cooldown_seconds

deny contains {"code": "action_rate", "detail": "the hourly action limit is reached"} if input.actions_last_hour >= input.policy.max_actions_per_hour

projection_current if input.evidence.projection_pending == 0

metric_fresh if {
	input.evidence.metric_age_seconds != null
	input.evidence.metric_age_seconds <= input.policy.max_metric_age_seconds
}

valid_approvals := {a.approver |
	some a in input.approvals
	a.decision == "approve"
	a.digest == input.plan_digest
	a.kind == "human"
	a.approver != input.proposer
}

result := {"decision": "deny", "reasons": sort_reasons, "policy_version": policy_version} if count(deny) > 0

result := {"decision": "pending_approval", "reasons": [{"code": "approval_required", "detail": "an independent approval is required"}], "policy_version": policy_version} if {
	count(deny) == 0
	count(valid_approvals) < input.policy.required_approvals
}

result := {"decision": "allow", "reasons": [], "policy_version": policy_version} if {
	count(deny) == 0
	count(valid_approvals) >= input.policy.required_approvals
}

sort_reasons := [r | some r in deny]
