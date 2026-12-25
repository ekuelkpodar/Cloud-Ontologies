"""Declared shapes of success responses.

These are written by hand from the code that builds each response and checked against real responses:
`tests/conftest.py` validates every successful JSON response any test receives against the schema declared for its
operation. Objects allow further members, so a response may gain a field without breaking the declaration; the listed
members are the ones a client may rely on. Every operation is named in SUCCESS. `Page` and
`ItemList` describe the envelope only, not the rows inside it; members typed only as object or array are not described
further.
"""
from __future__ import annotations

_TS = {"type": "string", "description": "UTC timestamp, microsecond precision"}
_NULL_TS = {"type": ["string", "null"]}
_NULL_STR = {"type": ["string", "null"]}


def _obj(required: dict, optional: dict | None = None, description: str = "") -> dict:
    out = {"type": "object", "required": sorted(required), "properties": {**required, **(optional or {})}, "additionalProperties": True}
    return {**out, "description": description} if description else out


def _ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


SCHEMAS: dict[str, dict] = {
    "Resource": _obj(
        {"id": {"type": "string"}, "class": {"type": "string", "description": "canonical class (local name)"}, "family": {"type": "string", "description": "domain module of the class, or Unclassified"},
         "provider": {"type": "string"}, "native_kind": {"type": "string"}, "origin": {"type": "string", "enum": ["synthetic", "real"]},
         "present": {"type": "boolean", "description": "false when the resource is only referred to, or absent at this time"},
         "label": {"type": "string"}, "attributes": {"type": "object"},
         "sources": {"type": "array", "items": _obj({"source": {"type": "string"}, "assertion_id": {"type": "string"}, "evidence_kind": {"type": "string"},
                                                     "valid_from": _TS, "recorded_from": _TS})}},
        {"merged_ids": {"type": "array", "items": {"type": "string"}}}),
    "Edge": _obj(
        {"assertion_id": {"type": "string"}, "kind": {"type": "string"}, "subject": {"type": "string"}, "predicate": {"type": "string"},
         "object": {"type": "string"}, "subject_label": {"type": "string"}, "object_label": {"type": "string"}, "valid_from": _TS, "valid_to": _NULL_TS,
         "recorded_from": _TS, "recorded_to": _NULL_TS, "evidence_kind": {"type": "string"}, "origin": {"type": "string"}, "source": {"type": "string"},
         "confidence": {"type": ["number", "null"]}, "details": {"type": "object"}}),
    "Owner": _obj({"status": {"type": "string", "enum": ["assigned", "explicitly-unassigned", "unknown", "contested"]}, "owner": _NULL_STR,
                   "label": _NULL_STR, "assertions": {"type": "array", "items": _ref("Edge")}}),
    "ResourceList": _obj({"valid_at": _TS, "known_at": _TS, "total": {"type": "integer"}, "limit": {"type": "integer"}, "offset": {"type": "integer"},
                          "next_offset": {"type": ["integer", "null"]}, "items": {"type": "array", "items": _ref("Resource")}}),
    "ResourceDetail": _obj(
        {"valid_at": _TS, "known_at": _TS, "resource": _ref("Resource"),
         "provenance": _obj({"provider": {"type": "string"}, "native_kind": {"type": "string"}, "source_scope": _NULL_STR, "origin": {"type": "string"},
                             "native_id": {"type": "string", "description": "always withheld"}}),
         "owner": _ref("Owner"),
         "relationships": _obj({"outgoing": {"type": "array", "items": _ref("Edge")}, "incoming": {"type": "array", "items": _ref("Edge")}}),
         "dependencies": {"type": "array", "items": _obj({"provider": {"type": "string"}, "condition": {"type": "string"}, "strength": {"type": "string"},
                                                          "contested": {"type": "boolean"}, "provider_label": {"type": "string"}})},
         "freshness": _obj({"as_of": _TS, "stale_after_seconds": {"type": "number"}, "note": {"type": "string"},
                            "sources": {"type": "array", "items": _obj({"source": {"type": "string"}, "last_reported_at": _TS,
                                                                        "age_seconds": {"type": "number"}, "stale": {"type": "boolean"}})}}),
         "metric_series": {"type": "array", "items": _obj({"series_id": {"type": "string"}, "name": {"type": "string"}, "unit": {"type": "string"}, "origin": {"type": "string"}})},
         "history": {"type": "array", "items": {"type": "object"}}},
        {"merged": _obj({"requested": {"type": "string"}, "resolved_to": {"type": "string"}, "members": {"type": "array", "items": {"type": "string"}}})}),
    "Neighborhood": _obj(
        {"tenant": {"type": "string"}, "valid_at": _TS, "known_at": _TS, "center": {"type": "string"}, "depth": {"type": "integer"},
         "direction": {"type": "string", "enum": ["out", "in", "both"]}, "truncated": {"type": "boolean"},
         "predicates": {"type": ["array", "null"], "items": {"type": "string"}}, "nodes": {"type": "array", "items": _ref("Resource")},
         "edges": {"type": "array", "items": _ref("Edge")}, "unresolved": {"type": "array", "items": _obj({"assertion_id": {"type": "string"}, "predicate": {"type": "string"},
                                                                 "missing": {"type": "string", "description": "id of the endpoint that is not in this view"}})},
         "owner": _ref("Owner")}),
    "QuestionAnswer": _obj(
        {"question_id": {"type": "string"}, "question": {"type": "string"}, "answer": {"description": "shape depends on the question"},
         "time_scope": {"type": "object", "description": "valid_at and known_at for a question about one moment; `from` and `to` (each with "
                                                         "valid_at, known_at, snapshot_id) for a comparison; empty for a question about the vocabulary"},
         "snapshot_id": {"type": ["string", "null"], "description": "null when the answer does not rest on one stored snapshot"},
         "evidence": {"type": "array", "items": {"type": "string"}}, "uncertainty": {"type": "string"}, "limitations": {"type": "array", "items": {"type": "string"}}}),
}

_ARR = {"type": "array"}
SCHEMAS.update({
    "Health": _obj({"status": {"type": "string"}, "version": {"type": "string"}, "mode_default": {"type": "string"}, "live_connectors": {"type": "string"}}),
    "Identity": _obj({"tenant": {"type": "string"}, "actor": {"type": "string"}, "roles": {"type": "array", "items": {"type": "string"}},
                      "kind": {"type": "string"}, "identity_note": {"type": "string"}}),
    "Clock": _obj({"now": _TS, "clock": {"type": "string", "description": "says in words whether the clock is fixed or live"},
                   "timeline_marks": {"type": "array", "items": _TS}}),
    "Page": _obj({"items": {"type": "array", "items": {"type": "object"}}, "total": {"type": "integer"}, "limit": {"type": "integer"},
                  "offset": {"type": "integer"}}, {"next_offset": {"type": ["integer", "null"]}, "note": {"type": "string"}},
                 "One page of a list; `total` counts all matching rows."),
    "ItemList": _obj({"items": {"type": "array", "items": {"type": "object"}}}, description="A list returned whole."),
    "Quality": _obj(
        {"as_of": _TS, "source_stale_after_seconds": {"type": "number"}, "stale_sources": {"type": "array", "items": {"type": "string"}},
         "sources": {"type": "array", "items": _obj({"source": {"type": "string"}, "scope": {"type": "string"}, "native_kind": {"type": "string"},
                                                     "status": {"type": "string"}, "records": {"type": ["integer", "null"]},
                                                     "last_complete_at": _NULL_TS, "age_seconds": {"type": ["number", "null"]}, "stale": {"type": "boolean"}})},
         "source_summary": {"type": "object"}, "unmapped_kinds": _ARR, "quarantine": _ARR, "conflicts": _ARR, "event_id_conflicts": {"type": "integer"},
         "unresolved_references": _ARR, "name_reuse": _ARR, "metric_freshness": _ARR, "projection": {"type": "object"},
         "model_validation": {"type": "object"}, "mapper_coverage": _ARR, "live_connectors": {"type": "object"}, "counts": {"type": "object"},
         "events_by_source": _ARR}),
    "Governance": _obj(
        {"settings": _obj({"mode": {"type": "string"}, "kill_switch": {"type": "boolean"}, "permits": {"type": "string"}, "is_default": {"type": "boolean"},
                           "updated_by": _NULL_STR, "updated_at": _NULL_TS}),
         "modes": _ARR, "policy": {"type": ["object", "null"], "description": "null for a tenant that has no policy"}, "policy_engine": {}, "executor": {}, "executor_calls": {"type": "integer"},
         "simulated_targets": _ARR, "production_execution": {"type": "string"}}),
})

_STR = {"type": "string"}
_STRS = {"type": "array", "items": _STR}
_LABELLED = _obj({"id": _STR, "label": _STR})
_COUNTS = {"type": "object", "additionalProperties": {"type": "integer"}}
SCHEMAS.update({
    "Capabilities": _obj(
        {"capabilities": {"type": "array", "items": _obj({"name": _STR, "role": _STR, "description": _STR,
                                                          "arguments": {"type": "object", "description": "JSON Schema of the arguments"}})},
         "not_available": _STRS, "model_required": {"type": "boolean"}, "budget": _obj({"calls_per_session": {"type": "integer"}}), "note": _STR}),
    "Drift": _obj(
        {"valid_at": _TS, "known_at": _TS, "snapshot_id": _STR, "summary": _COUNTS, "desired_without_resource": _STRS, "compared_fields": _STRS,
         "limitations": _STRS,
         "items": {"type": "array", "items": _obj(
             {"resource": _STR, "resource_label": _STR, "present": {"type": "boolean"}, "desired": _STR, "address": _NULL_STR, "plan_actions": _STRS,
              "status": {"type": "string", "enum": ["drift", "planned-change", "not-comparable", "in-sync"]}, "evidence": _STRS, "reviewed_by": _NULL_STR,
              "fields": {"type": "array", "items": _obj({"field": _STR, "desired": {}, "observed": {},
                                                         "status": {"type": "string", "enum": ["match", "differs", "not-comparable"]}})}})}},
        description="Desired configuration compared with what was observed. Never a write: nothing is reconciled."),
    "ForecastEvaluation": _obj(
        {"model_revision": _STR, "points": {"type": "integer"}, "step_s": {"type": "number"}, "missing_points": {"type": "integer"},
         "windows": {"type": "object"}, "tree_model": {"type": "object"}, "note": _STR, "series_id": _STR, "origin": _STR,
         "horizons": {"type": "array", "items": _obj({"horizon_s": {"type": "integer"}, "horizon_steps": {"type": "integer"}, "models": _ARR,
                                                      "selected": _STR, "selected_on": _STR, "strongest_on_test": _STR, "label": _STR})}}),
    "Impact": _obj(
        {"valid_at": _TS, "known_at": _TS, "unavailable": {"type": "array", "items": _LABELLED}, "limitations": _STRS,
         "capabilities": {"type": "array", "items": _obj(
             {"capability": _STR, "label": _STR, "state": _STR,
              "supporters": {"type": "array", "items": _obj(
                  {"entity": _STR, "label": _STR, "function": _NULL_STR, "state": _STR, "reasons": _STRS, "evidence": _STRS, "supports_assertion": _STR,
                   "contested": {"type": "array", "items": _obj({"provider": _STR, "claimed_strengths": {"type": "object", "additionalProperties": _STR}})}})}})}}),
    "GraphPath": _obj(
        {"valid_at": _TS, "known_at": _TS, "source": _LABELLED, "target": _LABELLED, "found": {"type": "boolean"},
         "length": {"type": ["integer", "null"], "description": "null when no chain links the two"}, "evidence": _STRS, "limitations": _STRS,
         "hops": {"type": "array", "items": _obj({"from": _STR, "from_label": _STR, "to": _STR, "to_label": _STR,
                                                  "direction": {"type": "string", "enum": ["forward", "reverse"]}, "statement": _ref("Edge")})}}),
    "Integrations": _obj(
        {"statuses": _STRS,
         "rows": {"type": "array", "items": _obj({"integration": _STR, "capability": _STR, "status": _STR},
                                                 {"live_contact": {"type": "boolean"}, "evidence": _STR, "blocker": _STR})}}),
    "Mappings": _obj(
        {"note": _STR,
         "mapper_coverage": {"type": "array", "items": _obj({"pack": _STR, "version": _STR, "provider": _STR, "native_kind": _STR, "family": _STR,
                                                             "canonical_class": _STR, "status": _STR})}},
        description="Mapper coverage is fixture-tested; it says nothing about a live connector."),
    "Modules": _obj(
        {"version": _STR, "constraint_note": _STR,
         "modules": {"type": "array", "items": _obj({"number": _STR, "iri": _STR, "version_iri": _STR, "title": _STR, "depth": _STR,
                                                     "competency_question": _STR, "classes": _STRS, "relations": _STRS})},
         "deprecations": {"type": "array", "items": _obj({"term": _STR, "successor": _NULL_STR})},
         "changes": {"type": "array", "items": _obj({"version": _STR, "date": _NULL_STR, "entries": _STRS})}}),
    "TwinReference": _obj(
        {"model_version": _STR, "config": {"type": "object"}, "config_digest": _STR, "editable": {"type": "object"}, "editable_notes": {"type": "object"},
         "editable_enums": {"type": "object"}, "interventions": {}, "calibration": {}, "data_label": _STR},
        description="The reference configuration of the simulation model and which of its fields a scenario may override."),
    "Diff": _obj(
        {"from": _obj({"valid_at": _TS, "known_at": _TS}), "to": _obj({"valid_at": _TS, "known_at": _TS}), "summary": _COUNTS, "limitations": _STRS,
         "changes": {"type": "array", "items": _obj({"change": {"type": "string", "enum": ["added", "removed", "updated"]},
                                                     "what": {"type": "string", "enum": ["resource", "relationship"]}, "reason": _STR})}}),
})

_BOOL = {"type": "boolean"}
_INT = {"type": "integer"}
_OBJ = {"type": "object"}
_NULL_OBJ = {"type": ["object", "null"]}
_REPLAY = {"idempotent_replay": {"type": "boolean", "description": "true when this answer repeats an earlier request with the same Idempotency-Key"}}
SCHEMAS.update({
    "Snapshot": _obj({"snapshot_id": _STR, "name": _NULL_STR, "as_of": _TS, "known_at": _TS, "head_seq": _INT, "digest": _STR, "created_at": _TS},
                     description="A named point in valid time and knowledge time. Recording one writes no observed state."),
    "Scenario": _obj(
        {"scenario_id": _STR, "name": _STR, "snapshot": _ref("Snapshot"), "parent_id": _NULL_STR, "overrides": _OBJ, "effective_overrides": _OBJ,
         "interventions": _ARR, "config": _OBJ, "config_digest": _STR, "model_version": _STR, "graph_inputs": _OBJ, "missing_graph_inputs": _ARR,
         "target": _OBJ, "assumptions": _STR, "connection_budget": _OBJ, "created_by": _STR, "created_at": _TS,
         "writes_observed_state": {"type": "boolean", "const": False}},
        description="A what-if on top of one snapshot. It never writes observed state."),
    "Experiment": _obj(
        {"experiment_id": _STR, "scenario_id": _STR, "kind": _STR, "status": _STR, "request": _OBJ, "result": _NULL_OBJ, "manifest": _NULL_OBJ,
         "error": _NULL_STR, "created_by": _STR, "created_at": _TS, "started_at": _NULL_TS, "finished_at": _NULL_TS, "progress": _NULL_OBJ,
         "limitations": _STRS}, _REPLAY,
        "A background simulation job. `result` and `manifest` are null until it finishes."),
    "ExperimentReplay": _obj({"experiment_id": _STR, "stored_result_digest": _STR, "replayed_result_digest": _STR, "matches": _BOOL, "tolerance": _STR}),
    "Proposal": _obj(
        {"proposal_id": _STR, "state": _STR, "terminal": _BOOL, "plan": _OBJ, "digest": _STR, "created_by": _STR, "actor_kind": _STR, "created_at": _TS,
         "reasons": _ARR, "verification": _NULL_OBJ, "decision_id": _STR,
         "automatic_dispatch": {"type": "boolean", "const": False}, "executor": _STR}, {**_REPLAY, "note": _STR},
        "A typed recommendation and its state. Nothing is dispatched automatically; only the simulated executor exists."),
    "Decision": _obj(
        {"decision_id": _STR, "proposal_id": _STR, "state": _STR, "plan": _OBJ, "digest": _STR, "digest_valid": _BOOL, "created_by": _STR,
         "actor_kind": _STR, "timeline": _ARR, "policy_decisions": _ARR, "approvals": _ARR, "executions": _ARR, "verification": _NULL_OBJ,
         "snapshot": _OBJ, "experiment": _OBJ, "why_denied": _ARR, "fresh_approval_required_if": _ARR, "reproduce": _OBJ}),
    "GovernanceSettings": _obj({"mode": _STR, "kill_switch": _BOOL, "updated_by": _NULL_STR, "updated_at": _NULL_TS, "permits": _STR, "is_default": _BOOL}),
    "Conflict": _obj(
        {"id": _INT, "assertion_a": _STR, "assertion_b": _STR, "reason": _STR, "detected_at": _TS, "resolution": _NULL_STR, "resolved_by": _NULL_STR,
         "resolved_at": _NULL_TS, "status": _STR, "note": _STR,
         "decisions": {"type": "array", "items": _obj({"decision": _STR, "preferred_assertion": _NULL_STR, "rationale": _STR, "decided_by": _STR,
                                                       "decided_at": _TS})}}),
    "AssertionDetail": _obj(
        {"assertion_id": _STR, "kind": _STR, "predicate": _STR, "subject": _STR, "subject_label": _STR, "object": _NULL_STR, "object_label": _NULL_STR,
         "evidence_kind": _STR, "origin": _STR, "source": _STR, "confidence": {"type": ["number", "null"]}, "details": _NULL_OBJ,
         "versions": {"type": "array", "items": _obj({"valid_from": _TS, "valid_to": _NULL_TS, "recorded_from": _TS, "recorded_to": _NULL_TS})},
         "evidence": _NULL_OBJ, "claim_lineage": _ARR, "conflicts": _ARR, "derivation": {}, "explanation": _ARR}),
    "EvidenceBundle": _obj(
        {"contract": _STR, "contract_version": _STR, "tenant_ref": {"description": "de-identified reference, never the tenant id"}, "generated_at": _TS,
         "data_label": _STR, "assertions": {"type": "array", "items": _OBJ}, "manifest": _ARR, "bundle_digest": _STR}),
    "CapabilityResult": _obj({"capability": _STR, "tenant": _STR, "facts": _ARR, "inferences": _ARR, "forecasts": _ARR, "proposed_actions": _ARR,
                              "evidence": _ARR, "limitations": _ARR},
                             description="Facts, inferences, forecasts and proposed actions are always kept apart."),
    "AliasLookupResult": _obj({"alias_kind": _STR, "time_scope": _obj({"valid_at": _TS, "known_at": _TS}), "candidates": _ARR,
                               "distinct_resources": _INT, "ambiguous": _BOOL, "withdrawn_decisions": _INT, "note": _STR}),
    "Explanation": _obj({"facts": {"type": "array", "items": _OBJ}, "evidence": _STRS, "limitations": _STRS}),
    "Forecast": _obj(
        {"status": _STR, "model": _STR, "model_revision": _STR, "params": _OBJ, "horizon_s": {"type": "number"}, "interval": _OBJ,
         "training_window": _OBJ, "feature_lag_steps": _INT, "label": _STR, "vintage": _OBJ, "recent_observations": _OBJ, "note": _STR,
         "points": {"type": "array", "items": _obj({"offset_s": {"type": "number"}, "point": {"type": "number"}},
                                                   {"low": {"type": ["number", "null"]}, "high": {"type": ["number", "null"]}})}}),
    "IngestionResult": _obj(
        {"pack": _STR, "tenant": _STR, "inference": _OBJ, "projected_outbox_rows": _INT, "idempotent_replay": _BOOL,
         "steps": {"type": "array", "items": _obj({"at": _STR, "kind": _STR, "file": _STR})}},
        description="Result of loading a named synthetic fixture pack. Only fixture packs can be ingested through the API."),
    "ValidationReport": _obj(
        {"conforms": _BOOL, "phases": _STRS, "ruleset": _STR, "triples_checked": _INT, "inconsistencies": _ARR, "persisted": _BOOL,
         "violations": {"type": "array", "items": _obj({"focus_node": _NULL_STR, "path": _NULL_STR, "severity": _STR, "message": _STR, "shape": _STR,
                                                        "constraint": _STR, "value": {}, "suggested_repair": _NULL_STR, "phase": _STR})}}),
})

SCHEMAS.update({
    "ExperimentBundle": _obj({"bundle": _OBJ, "bundle_digest": _STR, "experiment_id": _STR, "de_identified": {"type": "boolean", "const": True},
                              "excluded": _ARR},
                             description="De-identified export of one finished experiment. Nothing is sent anywhere."),
    "EquationProposal": _obj(
        {"proposal_id": _STR, "experiment_id": _STR, "bundle_digest": _STR, "target": _STR, "expression": _STR, "claimed_fit": _NULL_OBJ, "tool": _STR,
         "status": {"type": "string", "enum": ["proposed", "accepted", "rejected"]}, "submitted_by": _STR, "submitted_at": _TS,
         "reviewed_by": _NULL_STR, "reviewed_at": _NULL_TS, "rationale": _NULL_STR,
         "claimed_fit_verified": {"type": "boolean", "const": False}, "in_use": {"type": "boolean", "const": False}, "note": _STR},
        description="An equation a discovery tool proposes. It is data: no expression is evaluated and no model reads it."),
    "SimulatedTarget": _obj(
        {"target_uid": _STR, "cluster_scope": _STR, "namespace": _STR, "replicas": _INT, "resource_version": _INT, "generation": _INT,
         "controllers": _ARR, "last_action_at": _NULL_TS, "last_change_id": _NULL_STR, "fault": _NULL_OBJ, "seeded_from": _STR, "kind": _STR},
        description="State of the isolated synthetic target after an injection. No cluster exists behind it."),
})

SCHEMAS["QuestionJob"] = _obj(
    {"question_id": _STR, "status": {"type": "string", "enum": ["queued", "running"]}, "experiment_id": _STR,
     "progress": {"type": ["object", "null"], "description": "null until the first candidate is reached"}, "poll": _STR},
    description="The plan comparison behind CQ15 is still running: repeat the same request to poll.")

# Further success responses of an operation, by status code: (method, path, code) -> (schema name, description)
ALSO: dict[tuple[str, str, str], tuple[str, str]] = {
    ("get", "/v1/questions/{number}", "202"): ("QuestionJob", "Accepted: the answer is not ready yet (CQ15 with `wait_seconds`)"),
}

# (method, path) -> schema name
SUCCESS: dict[tuple[str, str], str] = {
    ("get", "/v1/resources"): "ResourceList",
    ("get", "/v1/resources/{resource_id}"): "ResourceDetail",
    ("get", "/v1/graph/neighborhood"): "Neighborhood",
    ("get", "/v1/questions/{number}"): "QuestionAnswer",
    ("get", "/v1/health"): "Health",
    ("post", "/v1/snapshots"): "Snapshot",
    ("post", "/v1/scenarios"): "Scenario",
    ("get", "/v1/scenarios/{scenario_id}"): "Scenario",
    ("post", "/v1/experiments"): "Experiment",
    ("get", "/v1/experiments/{experiment_id}"): "Experiment",
    ("post", "/v1/experiments/{experiment_id}/cancel"): "Experiment",
    ("post", "/v1/plans/compare"): "Experiment",
    ("post", "/v1/experiments/{experiment_id}/replay"): "ExperimentReplay",
    ("post", "/v1/proposals"): "Proposal",
    ("get", "/v1/proposals/{proposal_id}"): "Proposal",
    ("post", "/v1/proposals/{proposal_id}/review"): "Proposal",
    ("post", "/v1/proposals/{proposal_id}/execute"): "Proposal",
    ("post", "/v1/proposals/{proposal_id}/cancel"): "Proposal",
    ("post", "/v1/proposals/{proposal_id}/resume"): "Proposal",
    ("post", "/v1/simulated-environment/{target_uid}/inject"): "SimulatedTarget",
    ("get", "/v1/experiments/{experiment_id}/bundle"): "ExperimentBundle",
    ("post", "/v1/integrations/equations"): "EquationProposal",
    ("post", "/v1/integrations/equations/{proposal_id}/review"): "EquationProposal",
    ("get", "/v1/decisions/{decision_id}"): "Decision",
    ("put", "/v1/governance"): "GovernanceSettings",
    ("get", "/v1/conflicts/{conflict_id}"): "Conflict",
    ("post", "/v1/conflicts/{conflict_id}/decisions"): "Conflict",
    ("get", "/v1/assertions/{assertion_id}"): "AssertionDetail",
    ("get", "/v1/assertions/{assertion_id}/evidence"): "EvidenceBundle",
    ("post", "/v1/capabilities/{name}"): "CapabilityResult",
    ("post", "/v1/aliases/lookup"): "AliasLookupResult",
    ("get", "/v1/explanations/replica-rejection"): "Explanation",
    ("post", "/v1/forecasts"): "Forecast",
    ("post", "/v1/ingestions"): "IngestionResult",
    ("post", "/v1/validation"): "ValidationReport",
    ("get", "/v1/capabilities"): "Capabilities",
    ("get", "/v1/drift"): "Drift",
    ("get", "/v1/forecasts/evaluation"): "ForecastEvaluation",
    ("get", "/v1/graph/impact"): "Impact",
    ("get", "/v1/graph/path"): "GraphPath",
    ("get", "/v1/integrations"): "Integrations",
    ("get", "/v1/ontology/mappings"): "Mappings",
    ("get", "/v1/ontology/modules"): "Modules",
    ("get", "/v1/twin/reference"): "TwinReference",
    ("get", "/v1/snapshots/diff"): "Diff",
    ("get", "/v1/me"): "Identity",
    ("get", "/v1/time"): "Clock",
    ("get", "/v1/quality"): "Quality",
    ("get", "/v1/governance"): "Governance",
    ("get", "/v1/ontology/terms"): "Page",
    ("get", "/v1/snapshots"): "Page",
    ("get", "/v1/scenarios"): "Page",
    ("get", "/v1/integrations/equations"): "Page",
    ("get", "/v1/questions"): "ItemList",
    ("get", "/v1/experiments"): "ItemList",
    ("get", "/v1/proposals"): "ItemList",
    ("get", "/v1/governance/audit"): "ItemList",
}
