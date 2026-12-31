"""Declared shapes of success responses.

These are written by hand from the code that builds each response and checked against real responses:
`tests/conftest.py` validates every successful JSON response any test receives against the schema declared for its
operation. Objects allow further members, so a response may gain a field without breaking the declaration; the listed
members are the ones a client may rely on. Every operation is named in SUCCESS. Members typed only
as object or array are not described further.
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
                      "kind": {"type": "string"}, "permissions": {"type": "array", "items": {"type": "string"}}, "identity_note": {"type": "string"}}),
    "Clock": _obj({"now": _TS, "clock": {"type": "string", "description": "says in words whether the clock is fixed or live"},
                   "timeline_marks": {"type": "array", "items": _TS}}),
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
         "automatic_dispatch": {"type": "boolean", "const": False}, "executor": _STR,
         "model_basis": {"oneOf": [{"type": "null"}, _obj({"model_id": _NULL_STR, "model_state": _STR, "data_origin": _NULL_STR, "checked_at": _OBJ,
                                                           "supports_change_outside_simulation": _BOOL, "reasons": _STRS, "meaning": _STR})],
                         "description": "the calibration gate's answer when the proposal was made; null for a proposal recorded before this field existed"}},
        {**_REPLAY, "note": _STR},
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
        description="Result of loading a named synthetic fixture pack. This route loads fixture packs only; envelopes go through POST /v1/ingest/events."),
    "IngestHealth": _obj(
        {"consumer": _STR, "waiting": _INT, "oldest_waiting_received_at": _NULL_STR, "set_aside": _INT, "retrying": _INT, "backlog_limit": _INT, "accepting": _BOOL},
        {"set_aside_records": {"type": "array", "items": _obj({"seq": _INT, "source": _STR, "event_id": _STR, "attempts": _INT, "reason": _STR, "updated_at": _STR})}},
        description="Lag and failures of the durable ingestion log, counted for the caller's tenant only."),
    "EventBatchResult": _obj(
        {"published": _INT, "repeated": _INT, "quarantine_reasons": _OBJ, "health": _ref("IngestHealth"),
         "applied": _obj({k: _INT for k in ("received", "accepted", "duplicates", "conflicts", "quarantined", "unchanged", "tombstones")})},
        description="What a batch added to the ingestion log and what the materializer then applied."),
    "GraphAnalytics": _obj(
        {"query": _STR, "snapshot": _STR, "exact": _BOOL, "truncated": _BOOL, "seconds": {"type": "number"}, "valid_at": _TS, "known_at": _TS, "described": _STR, "limitations": _STRS},
        {"tenant": _STR, "algorithm_version": _STR, "cached": _BOOL, "count": _INT, "nodes": _STRS, "node_count": _INT, "edge_count": _INT, "per_hop": {"type": "array", "items": _INT},
         "found": _BOOL, "hops": {"type": ["integer", "null"]}, "path": {"type": ["array", "null"], "items": _STR}, "visited": _INT,
         "components": _INT, "cycles": _INT, "ranking": _ARR, "method": _STR, "offset": _INT, "limit": _INT,
         "domains": _INT, "domains_evaluated": _INT, "nodes_without_recorded_placement": _INT, "relies_on": _STRS,
         "operator": {"type": "string", "description": "which matrix or graph the figures were computed on"}, "meaning": _STR,
         "eigenvalues": {"type": "array", "items": {"type": "number"}}, "zero_eigenvalues": _INT, "algebraic_connectivity": {"type": "number"},
         "numerical_tolerance": {"type": "number"}, "crossing": _ARR, "sides": {"type": "array", "items": _INT}, "sizes": {"type": "array", "items": _INT},
         "bridges": {"type": ["array", "null"]}, "cut_nodes": {"type": ["array", "null"]}, "independent_cycles": _INT,
         "cells": _INT, "cell_sizes": {"type": "array", "items": _INT}, "is_orbit_partition": _BOOL, "orbit_sizes": {"type": "array", "items": _INT}},
        description="Answer to one bounded graph analytics query. `exact` is false when the budget cut the answer short or the method is an estimate."),
    "TwinModel": _obj(
        {"model_id": _STR, "state": {"type": "string", "enum": ["uncalibrated", "calibrated", "validated", "degraded", "unsupported"]},
         "data_origin": {"type": "string", "enum": ["generated", "measured"]}, "dataset_digest": _STR, "created_at": _STR, "created_by": _STR,
         "report": _OBJ, "heldout": {"type": ["object", "null"]}},
        {"gate": _obj({"high_risk_recommendations_allowed": _BOOL, "reasons": _STRS})},
        description="One calibration run of the twin: parameters with intervals, data provenance and split, validation, validity envelope and state."),
    "BenchmarkReport": _obj(
        {"available": _BOOL, "reason": {"type": ["string", "null"]}, "schema": _STR, "recorded_not_live": {"const": True}, "regenerate_with": _STR,
         "environment": {"type": ["object", "null"]}, "summary": {"type": ["object", "null"]}, "notes": _STRS,
         "results": {"type": "array", "items": _obj({
             "id": _STR, "workstream": _STR, "metric": _STR, "status": {"type": "string", "enum": ["measured", "NOT EVALUATED", "blocked"]},
             "classification": {"type": "string", "enum": ["synthetic", "lab", "production", "none"]}, "value": {"type": ["number", "null"]}, "unit": _STR,
             "target": {"type": ["string", "null"]}, "verdict": _STR, "scope": _STR, "uncertainty": _STR, "source": _STR, "needed": {"type": ["string", "null"]},
             "interval_95": {"type": ["array", "null"], "items": {"type": "number"}, "description": "95% Wilson interval where the value is a proportion of generated cases"}})}},
        description="The enterprise benchmark report committed with the code. Recorded, not live; every measured value is synthetic."),
    "AuditIntegrity": _obj(
        {"rows": _INT, "chained_rows": _INT, "rows_without_a_hash": _INT, "intact": _BOOL,
         "first_break": {"type": ["object", "null"]}, "method": _STR, "limits": _STRS,
         "head": {"type": ["object", "null"], "description": "The newest chained row and its hash; null when no row is chained. Keep it outside this service to use as a checkpoint."},
         "checkpoint": {"type": ["object", "null"], "description": "Whether the row named in the request still has the hash given; null when none was given."}},
        description="The result of recomputing the hash chain over the caller's governance audit trail. Tamper-evidence, not tamper-prevention."),
    "RunbookCatalog": _obj({"version": _STR, "never_automated": _STRS, "escalations": _OBJ, "note": _STR,
                            "runbooks": {"type": "array", "items": _obj({"id": _STR, "version": _STR, "title": _STR, "risk_class": _STR, "owner": _STR, "addresses": _STRS,
                                                                         "allowed_actions": _STRS, "allowed_targets": _STRS, "prerequisites": _STRS, "required_evidence": _STRS,
                                                                         "approval_class": _STR, "limits": _OBJ, "verification": _STRS, "rollback": _STR,
                                                                         "execution": _obj({"path": _STR, "connected": _BOOL, "how": _STR})})}}),
    "Incident": _obj(
        {"incident_id": _STR, "service_id": _STR, "started_at": _STR, "created_at": _STR, "created_by": _STR,
         "outcome": {"type": "string", "enum": ["recommend", "escalate", "review", "abstain", "rate_limited"]}, "runbook_id": _NULL_STR, "runbook_version": _NULL_STR,
         "symptoms": _STRS, "correlation": _obj({"hypotheses": _ARR, "leading": _NULL_STR, "ambiguous": _BOOL, "enough_evidence": _BOOL, "uncertainty": _STRS},
                             {"shared_dependencies": _obj({"note": _STR, "items": {"type": "array", "items": _obj(
                                 {"resource": _STR, "others_relying": _STRS, "others_relying_count": _INT, "their_owners": _STRS})}},
                                 description="What else reaches a dependency recorded as unhealthy. Reach in the recorded graph, not a forecast. Absent on incidents recorded before this existed.")}),
         "recommendation": _obj({"outcome": _STR, "reason": _STR, "runbook": {"type": ["object", "null"]}}), "executes_nothing": {"const": True}, "catalog_version": _STR},
        {"repeated": _BOOL},
        description="An incident with ranked hypotheses and a recommendation. Advice only: no proposal is created and nothing is executed."),
    "Incidents": _obj({"total": _INT, "limit": _INT, "offset": _INT,
                       "items": {"type": "array", "items": _obj({"incident_id": _STR, "service_id": _STR, "started_at": _STR, "created_at": _STR, "outcome": _STR})}}),
    "ExternalFindingsImport": _obj({"contract": _STR, "source_system": _STR, "envelope_digest": _STR, "new": _INT, "updated": _INT, "note": _STR,
                                    "rejected": {"type": "array", "items": _obj({"index": _INT, "reason": _STR})}}),
    "ExternalFindings": _obj({"total": _INT, "limit": _INT, "offset": _INT, "tenant_ref": _STR,
                              "items": {"type": "array", "items": _obj({"source_system": _STR, "finding_ref": _STR, "resource_id": _STR, "category": _STR, "severity": _STR,
                                                                        "status": _STR, "title": _STR, "observed_at": _STR, "imports": _INT, "origin": _STR})}}),
    "PostureRules": _obj({"pack": _OBJ, "rules": {"type": "array", "items": _obj({"id": _STR, "version": _STR, "title": _STR, "severity": _STR, "applies_to": _STRS,
                                                                                  "check": _OBJ, "remediation": _STR})}, "parameters": _OBJ, "statuses": _STRS}),
    "PostureEvaluation": _obj(
        {"pack": _OBJ, "tenant": _STR, "valid_at": _STR, "known_at": _STR, "parameters": _OBJ, "total": _INT, "limit": _INT, "offset": _INT,
         "results": {"type": "array", "items": _obj({"rule_id": _STR, "rule_version": _STR, "resource_id": _STR, "label": _STR, "class": _STR,
                                                     "status": {"type": "string", "enum": ["pass", "fail", "unknown", "stale"]}, "reason": _STR, "severity": _STR,
                                                     "evidence": _ARR, "relied_on_by": _INT, "priority": {"type": ["number", "null"]},
                                                     "exception": {"type": ["object", "null"]}, "remediation_suggestion": _NULL_STR})},
         "summary": _obj({"by_rule": _OBJ, "totals": _OBJ, "excepted": _INT, "note": _STR}), "coverage_gaps": _ARR, "limitations": _STRS},
        description="Rule answers on recorded facts. Unknown and stale are not passes; the summary is not a compliance statement."),
    "PostureExceptionRecord": _obj({"exception_id": _STR, "rule_id": _STR, "resource_id": _STR, "owner": _STR, "justification": _STR, "created_by": _STR, "created_at": _STR,
                                    "expires_at": _STR, "active": _BOOL}),
    "PostureRecord": _obj(
        {"evaluation_id": _STR, "recorded_at": _STR, "recorded_by": _STR, "valid_at": _STR, "known_at": _STR, "answers_digest": _STR,
         "pack": _obj({"id": _STR, "version": _STR}), "rule_ids": _STRS, "parameters": _OBJ,
         "totals": _obj({"pass": _INT, "fail": _INT, "unknown": _INT, "stale": _INT}), "excepted": _INT, "answers_recorded": _INT,
         "since_previous": _obj({"previous": {"type": ["string", "null"]}, "comparable": _BOOL, "reason": {"type": ["string", "null"]}},
                                {"previous_recorded_at": _STR, "unchanged": _BOOL, "counts": {"type": "object", "additionalProperties": _INT},
                                 "new_failures": {"type": "array", "items": _OBJ}, "resolved": {"type": "array", "items": _OBJ},
                                 "no_longer_evaluated": {"type": "array", "items": _OBJ}, "no_longer_decided": {"type": "array", "items": _OBJ},
                                 "listed_at_most": _INT, "meaning": _OBJ})},
        {"repeated": _BOOL, "answers": {"type": "array", "items": _obj({"rule_id": _STR, "resource_id": _STR,
                                                                        "status": {"type": "string", "enum": ["pass", "fail", "unknown", "stale"]}, "excepted": _BOOL})}},
        description="One kept posture evaluation: rule answers on recorded facts at one time, and what changed since the one before. Not a compliance statement."),
    "PostureRecords": _obj({"total": _INT, "limit": _INT, "offset": _INT, "items": {"type": "array", "items": _ref("PostureRecord")}}),
    "PostureExceptions": _obj({"total": _INT, "limit": _INT, "offset": _INT, "items": {"type": "array", "items": _ref("PostureExceptionRecord")}}),
    "ResourcePlan": _obj(
        {"schema": _STR, "status": {"type": "string", "enum": ["plan", "abstain"]}, "abstention": {"type": ["object", "null"]}, "recommended": {"type": ["object", "null"]},
         "hard_constraints_relaxed": {"const": False}, "executes_nothing": {"const": True}, "creates_proposal": {"const": False}, "model_gate_source": _NULL_STR},
        {"solver": _OBJ, "baselines": _OBJ, "rejected": _ARR, "rejected_by_constraint": _OBJ, "decision_record": _OBJ, "frontier": _ARR, "frontier_size": _INT,
         "feasible_candidates": _INT, "cheapest_feasible": _OBJ, "sensitivity": _OBJ, "infeasibility": _OBJ, "target": _OBJ,
         "context": _obj({"resources": _STRS, "open_structural_findings": _ARR, "standing_posture_failures": _ARR, "review_suggested": _BOOL,
                          "changes_the_plan": {"const": False}, "authorizes_nothing": {"const": True}, "note": _STR})},
        description="A plan over several resources, or an abstention with its reason. Advice only: no constraint was relaxed and nothing was changed."),
    "KeptCascadeSimulation": _obj(
        {"simulation_id": _STR, "recorded_at": _STR, "recorded_by": _STR, "model_from": {"type": "string", "enum": ["request", "graph"]}, "request_digest": _STR,
         "graph_snapshot": _NULL_STR, "nodes": _INT, "dependencies": _INT, "unreviewed_inferred": _INT, "shocks": {"type": "array"},
         "horizon_s": {"type": ["number", "null"]}, "runs": {"type": ["integer", "null"]}, "blast_radius": {"type": ["object", "null"]},
         "conditional_on_scenario": {"const": True}, "is_forecast": {"const": False}, "authorizes_change": {"const": False}},
        {"request": _OBJ, "answer": _ref("CascadeSimulation"), "repeated": _BOOL},
        description="A failure scenario that was kept, with the request as run. A conditional what-if on a model: not a forecast of an outage."),
    "KeptCascadeSimulations": _obj({"total": _INT, "limit": _INT, "offset": _INT, "items": {"type": "array", "items": _ref("KeptCascadeSimulation")}}),
    "KeptResourcePlan": _obj(
        {"plan_id": _STR, "recorded_at": _STR, "recorded_by": _STR, "status": {"type": "string", "enum": ["plan", "abstain"]}, "problem_digest": _STR,
         "model_gate_source": _NULL_STR, "variables": _INT, "abstention_reason": _NULL_STR, "cost_per_hour": {"type": ["number", "null"]},
         "is_proposal": {"const": False}, "authorizes_change": {"const": False}},
        {"problem": _OBJ, "result": _ref("ResourcePlan"), "repeated": _BOOL},
        description="A plan or abstention that was kept, with the problem it answered. Advice given once: not a proposal, and its figures are those of the stated problem."),
    "KeptResourcePlans": _obj({"total": _INT, "limit": _INT, "offset": _INT, "items": {"type": "array", "items": _ref("KeptResourcePlan")}}),
    "CascadeSimulation": _obj(
        {"model": _obj({"from": {"type": "string", "enum": ["request", "graph"]}, "nodes": _INT, "groups": _INT, "dependencies": _INT, "unreviewed_inferred": _INT}),
         "result": _obj({"schema": _STR, "conditional_on_scenario": {"const": True}, "mechanisms": _STRS, "horizon_s": {"type": "number"}, "stochastic": _BOOL, "runs": _INT,
                         "blast_radius": _OBJ, "weighted_loss_s": _OBJ, "recovery": _OBJ, "nodes": _ARR, "detail": _OBJ, "truncated_runs": _INT, "notes": _STRS,
                         "meaning": _STRS}),
         "comparison": {"type": ["object", "null"]}, "criticality": {"type": ["object", "null"]}, "executes_nothing": {"const": True}},
        description="A failure scenario run on a model. Conditional on the scenario and the model; not a forecast of an outage."),
    "StructuralFinding": _obj({"finding_id": _STR, "detector": _STR, "subject": _STR, "severity": {"type": "string", "enum": ["low", "medium", "high"]}, "confidence": {"type": "number"},
                                 "state": {"type": "string", "enum": ["open", "acknowledged", "dismissed", "resolved"]}, "first_seen": _STR, "last_seen": _STR, "occurrences": _INT,
                                 "feedback": _NULL_STR, "triaged_by": _NULL_STR, "triaged_at": _NULL_STR, "note": _NULL_STR, "finding": _OBJ,
                                 "suppressed_by": {"type": ["object", "null"]}},
                                description="A stored structural finding. It is an input for a person: not a root cause and not an authorization."),
    "StructuralFindings": _obj({"total": _INT, "limit": _INT, "offset": _INT, "items": {"type": "array", "items": _ref("StructuralFinding")}, "feedback": _OBJ, "limitations": _STRS}),
    "StructuralScan": _obj(
        {"tenant": _STR, "engine_version": _STR, "graph_before": _STR, "graph_after": _STR, "baseline_steps": _INT, "baseline_sufficient": _BOOL,
         "findings": {"type": "array", "items": _obj({"finding_id": _STR, "group_id": _STR, "detector": _STR, "subject": _STR, "what": _STR, "metric": _STR,
                                                      "severity": _STR, "confidence": {"type": "number"}, "evidence": _ARR, "evidence_count": _INT, "coverage": _STR,
                                                      "uncertainty": _STR, "benign_alternatives": _STRS, "recommended_investigation": _STR,
                                                      "is_root_cause": {"const": False}, "authorizes_change": {"const": False}})},
         "groups": _ARR, "considered": _OBJ, "notes": _STRS, "baseline_valid_at": _STR, "valid_at": _STR, "known_at": _STR,
         "stored": {"type": ["object", "null"]}, "coverage_gaps_used": _ARR, "limitations": _STRS},
        description="One comparison of the caller's graph at two valid times. Every finding states that it is neither a root cause nor an authorization."),
    "StructuralSuppression": _obj({"suppression_id": _STR, "detector": _STR, "subject": _STR, "reason": _STR, "created_by": _STR, "created_at": _STR, "expires_at": _STR,
                                   "active": _BOOL}),
    "StructuralSuppressions": _obj({"total": _INT, "limit": _INT, "offset": _INT, "items": {"type": "array", "items": _ref("StructuralSuppression")}}),
    "TwinModels": _obj({"total": _INT, "items": {"type": "array", "items": _obj({"model_id": _STR, "state": _STR, "data_origin": _STR, "dataset_digest": _STR,
                                                                                 "created_at": _STR, "created_by": _STR})}}),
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

_NUM = {"type": "number"}
_NULL_NUM = {"type": ["number", "null"]}
_JOB_KIND = {"type": "string", "enum": ["run", "benchmark", "plan-comparison"]}
_JOB_STATUS = {"type": "string", "enum": ["queued", "running", "succeeded", "failed", "canceled", "timed_out"]}
_REASONS = {"type": "array", "items": _obj({"code": _STR, "detail": _STR})}
_GRAPH_INPUTS = {"type": "object", "additionalProperties": _obj({"value": {}, "what": _STR, "evidence": _STRS})}
_CALIBRATION = _obj({"status": _STR, "evidence": _STR, "valid_arrival_rate_rps": {"type": "array", "items": _NUM},
                     "valid_api_pods": {"type": "array", "items": _NUM}})
_TWIN_CONFIG = _obj({"model_version": _STR, "calibration": _CALIBRATION, "api": _obj({"ready_pods": _INT}),
                     "slo": _obj({"accept_p95_ms": _NUM, "confirmation_queue_age_s": _NUM, "max_time_outside_fraction": _NUM}),
                     "price_table": _obj({"version": _STR, "currency": _STR, "api_pod_hour": _NUM})},
                    description="The simulation model's configuration; sections not listed here are open objects.")
_PLAN = _obj({"from": _INT, "to": _INT, "operation": _STR, "bounds": _obj({"minimum": _INT, "maximum": _INT, "maximum_step": _INT}),
              "expected_version": _STR, "expires_at": _TS, "issued_at": _TS, "policy_version": _STR, "mode": _STR, "target_uid": _STR,
              "scenario_id": _STR, "experiment_id": _STR, "snapshot_id": _STR, "verification": _obj({"p95_limit_ms": _NUM, "window_seconds": _NUM}),
              "compensation": _obj({"operation": _STR, "to": _INT})},
             description="The typed change a proposal asks for. The digest binds approvals to exactly this plan.")
SCHEMAS["SimulatedTarget"]["properties"]["controllers"] = _STRS
SCHEMAS["GovernanceSettings"]["properties"]["updated_by"] = {"type": "string", "description": "`default` until someone changes the settings"}
SCHEMAS["Governance"]["properties"]["settings"] = _ref("GovernanceSettings")
SCHEMAS["Governance"]["properties"]["simulated_targets"] = {"type": "array", "items": _ref("SimulatedTarget")}
SCHEMAS["Governance"]["properties"]["modes"] = {"type": "array", "items": _obj({"mode": _STR, "permits": _STR})}
SCHEMAS["Governance"]["properties"]["policy_engine"] = _STR
SCHEMAS["Governance"]["properties"]["policy"] = {"anyOf": [
    {"type": "null", "description": "a tenant without a policy"},
    _obj({"policy_version": _STR, "allowed_operations": _STRS, "required_approvals": _INT, "proposal_ttl_seconds": _NUM, "cooldown_seconds": _NUM,
          "max_actions_per_hour": _NUM, "max_snapshot_age_seconds": _NUM, "max_metric_age_seconds": _NUM, "lab_profile_enabled": _BOOL})]}
SCHEMAS["Governance"]["properties"]["executor"] = _STR
SCHEMAS["Experiment"]["properties"].update({"kind": _JOB_KIND, "status": _JOB_STATUS})
SCHEMAS["Experiment"]["properties"]["progress"] = {"anyOf": [{"type": "null"}, _obj({"done": _INT, "total": _INT, "unit": _STR})]}
SCHEMAS["Scenario"]["properties"].update({
    "effective_overrides": {"type": "object", "additionalProperties": _obj({"value": {}, "set_in": _STR})},
    "interventions": {"type": "array", "items": _obj({"kind": _STR, "at_s": _NUM}, {"factor": _NUM, "value": _NUM})},
    "config": _TWIN_CONFIG, "graph_inputs": _GRAPH_INPUTS,
    "target": {"anyOf": [{"type": "null"}, _obj({"deployment_id": _STR, "resource_version": _STR, "generation": _INT, "spec_replicas": _INT,
                                                  "ready_replicas": _INT, "managed_by": _ARR})]},
    "connection_budget": _obj({"limit": _INT, "reserved": _INT, "available": _INT, "api_pool": _INT, "worker_pools": {"type": ["integer", "null"]},
                               "api_pods": _INT, "used": _INT, "max_api_pods_api_only": _INT, "max_api_pods": {"type": ["integer", "null"]},
                               "within_budget": _BOOL, "explanation": _STRS})})
SCHEMAS["Proposal"]["properties"].update({"plan": _PLAN, "reasons": _REASONS})
SCHEMAS["Decision"]["properties"].update({
    "plan": _PLAN, "why_denied": _REASONS, "fresh_approval_required_if": _STRS, "reproduce": {"type": "object", "additionalProperties": _STR},
    "timeline": {"type": "array", "items": _obj({"seq": _INT, "from_state": _NULL_STR, "to_state": _STR, "actor": _STR, "at": _TS, "detail": _OBJ})},
    "policy_decisions": {"type": "array", "items": _obj({"seq": _INT, "step": _STR, "engine": _STR, "policy_version": _STR, "decision": _STR,
                                                         "reasons": _REASONS, "input_digest": _STR, "at": _TS})},
    "approvals": {"type": "array", "items": _obj({"approver": _STR, "decision": _STR, "digest": _STR, "at": _TS})},
    "executions": {"type": "array", "items": _obj({"step": _STR, "status": _STR, "idempotency_key": _STR, "at": _TS,
                                                   "before_state": {"anyOf": [{"type": "null"}, _ref("SimulatedTarget")]},
                                                   "after_state": {"anyOf": [{"type": "null"}, _ref("SimulatedTarget")]}})}})
SCHEMAS["Explanation"]["properties"]["facts"] = {"type": "array", "items": _obj(
    {"question": _STR, "answer": _STRS, "bound": {"type": ["integer", "null"]}, "bound_kind": _STR, "within_budget": _BOOL, "sources": _GRAPH_INPUTS})}
SCHEMAS["TwinReference"]["properties"].update({
    "config": _TWIN_CONFIG, "calibration": _CALIBRATION, "interventions": _STRS, "editable_notes": {"type": "object", "additionalProperties": _STR},
    "editable": {"type": "object", "additionalProperties": _obj({"type": _STR, "minimum": _NUM, "maximum": _NUM})},
    "editable_enums": {"type": "object", "additionalProperties": _STRS}})
_SCORE = _obj({"wape": _NULL_NUM, "mae": _NULL_NUM, "bias": _NULL_NUM, "n": _INT}, {"defined": _BOOL})
SCHEMAS["Forecast"] = _obj(
    {"status": {"type": "string", "description": "`ok`, or `unknown` with a `reason` and no points when there is nothing to forecast from"},
     "points": {"type": "array", "items": _obj({"offset_s": _NUM, "point": _NUM, "low": _NUM, "high": _NUM})}},
    {"reason": _STR, "model": _STR, "model_revision": _STR, "params": _OBJ, "horizon_s": _NUM, "training_window": _OBJ, "feature_lag_steps": _INT,
     "label": _STR, "note": _STR, "interval": _obj({"nominal": _NUM, "basis": _STR, "available": _BOOL}),
     "vintage": _obj({"created_at": _TS, "last_observation_at": _STR, "series_id": _STR, "unit": _STR, "origin": _STR}),
     "recent_observations": _obj({"step_s": _NUM, "ends_at": _STR, "values": {"type": "array", "items": _NUM}})},
    "A forecast of demand only. Nothing is stored.")
SCHEMAS["ForecastEvaluation"] = _obj(
    {}, {"status": _STR, "reason": _STR, "model_revision": _STR, "points": _INT, "step_s": _NUM, "period_steps": _INT, "missing_points": _INT,
         "windows": {"type": "object", "additionalProperties": {"type": "array", "items": _INT, "minItems": 2, "maxItems": 2}},
         "note": _STR, "series_id": _STR, "origin": _STR,
         "tree_model": _obj({"trained": _BOOL}, {"model": _STR, "status": _STR, "reason": _STR}),
         "horizons": {"type": "array", "items": _obj(
             {"horizon_s": _NUM, "selected": _NULL_STR,
              "models": {"type": "array", "items": _obj({"model": _STR}, {"validation": _SCORE, "test": _SCORE,
                                                                          "interval": _obj({"nominal": _NUM, "test_coverage": _NULL_NUM}, {"n": _INT})})}},
             {"horizon_steps": _INT, "selected_on": _STR, "strongest_on_test": _NULL_STR, "label": _STR})}},
    "Backtest of the forecast models. With no demand history only `status` (`unknown`) and `reason` are present.")


_BOUNDS = _obj({"minimum": _INT, "maximum": _INT, "maximum_step": _INT})
_NUMS = {"type": "object", "additionalProperties": _NUM}
_GATE_REASONS = {"type": "array", "items": _obj({"gate": _STR, "detail": _STR}, {"arithmetic": _STRS})}
_CANDIDATE_METRICS = _obj({"capacity_seconds": _NUM, "modeled_cost": _NULL_NUM, "nominal_p95_ms": _NULL_NUM, "worst_p95_ms": _NULL_NUM,
                           "worst_failed_request_fraction": _NUM, "worst_confirmation_queue_age_s": _NUM, "runs": _INT, "scenarios_completed": _INT})
SCHEMAS.update({
    "RunResult": _obj(
        {"summary": _obj({"p50_ms": _NULL_NUM, "p95_ms": _NULL_NUM, "p99_ms": _NULL_NUM, "failed_request_fraction": _NUM, "time_outside_slo_s": _NUM,
                          "max_confirmation_queue_age_s": _NUM, "time_to_recover_s": _NULL_NUM, "capacity_seconds": _NUM,
                          "modeled_cost": {"type": ["number", "null"], "description": "null when the price table has no usable price"},
                          "scale_events": _INT, "accept_slo_met": _BOOL, "confirmation_slo_met": _BOOL}),
         "metrics": _obj({"measured_window_s": _NUM,
                          "modeled_cost": _obj({"amount": _NULL_NUM, "currency": _NULL_STR, "kind": _STR, "price_table_version": _NULL_STR},
                                               {"status": _STR, "reason": _STR})}),
         "scale_log": {"type": "array", "items": _OBJ}, "controller": _OBJ, "counters": {"type": "object", "additionalProperties": _INT},
         "conservation": _obj({"holds": _BOOL, "confirmation_holds": _BOOL, "identity": _STR}),
         "limitations": _STRS, "outside_calibrated_range": _ARR, "interventions": _ARR, "data_label": _STR, "seed": _INT, "duration_s": _NUM,
         "warmup_s": _NUM, "bucket_s": _NUM, "config_digest": _STR, "model": _STR, "model_version": _STR},
        {"series": {"type": "array", "items": _obj({"t": _NUM, "arrival_rps": _NUM, "p95_ms": _NULL_NUM, "queue": _NUM, "ready_pods": _NUM,
                                                    "desired_pods": _NUM, "confirmation_age_s": _NUM, "db_in_use": _NUM}),
                    "description": "left out when the request says `series=false`"},
         "dependencies": _obj(
             {"state_seconds": _obj({"available": _NUM, "degraded": _NUM, "unavailable": _NUM}), "unknown_seconds": _NUM,
              "definitions": {"type": "object", "additionalProperties": _STR},
              "database": _obj({"members": _INT, "write_quorum": _INT, "members_up_at_end": _INT, "standby": _BOOL, "failover_time_s": _NUM}),
              "failovers": {"type": "array", "items": _obj({"at_s": _NUM, "standby": _BOOL, "restored_at_s": _NULL_NUM, "outage_s": _NUM,
                                                            "restored_within_run": _BOOL, "failed_requests_during": _INT})}})},
        "Result of one simulated run. Synthetic model output, never a measurement."),
    "PlanResult": _obj(
        {"decision": {"type": "string", "description": "recommend, no-action or infeasible"},
         "recommendation": {"anyOf": [{"type": "null"}, _obj(
             {"candidate": _STR, "target_replicas": _INT, "first_step": {"anyOf": [{"type": "null"}, _obj({"from": _INT, "to": _INT}, {"operation": _STR})],
                                                                     "description": "null when the recommendation is to take no action"},
              "why": _STR},
             {"note": _STR, "steps_required": _INT, "cost": _NUM})]},
         "candidates": {"type": "array", "items": _obj(
             {"candidate": _STR, "status": _STR, "reasons": _GATE_REASONS, "executable_as_proposal": _BOOL, "is_no_op": _BOOL},
             {"metrics": _CANDIDATE_METRICS, "cost": _NUM, "rank": _INT, "pareto_efficient": _BOOL, "note": _STR, "replicas": _INT, "evaluated": _BOOL})},
         "rejected": {"type": "array", "items": _obj({"candidate": _STR, "reasons": _GATE_REASONS})}, "pareto_frontier": _STRS,
         "sensitivity": {"type": "object", "additionalProperties": _obj({"best": _NULL_STR, "changes_recommendation": _BOOL, "weights": _NUMS})},
         "no_action_baseline": {"anyOf": [{"type": "null"}, _obj({"candidate": _STR, "meets_objectives": _BOOL, "reasons": _GATE_REASONS, "status": _STR},
                                                                  {"metrics": _CANDIDATE_METRICS})]},
         "weights": _NUMS, "weight_units": {"type": "object", "additionalProperties": _STR}, "hard_gates": _STRS, "notes": _STRS,
         "current_replicas": _INT, "bounds": _BOUNDS, "seeds": {"type": "array", "items": _INT}, "uncertainty_scenarios": _STRS, "data_label": _STR,
         "feasible": _STRS, "kind": _STR},
        {"infeasibility_report": {}},
        "Comparison of candidate plans on the simulation model. It recommends at most one governed first step and dispatches nothing."),
    "ExperimentManifest": _obj(
        {"experiment_id": _STR, "scenario_id": _STR, "kind": _JOB_KIND, "request": _OBJ, "config": _TWIN_CONFIG, "config_digest": _STR,
         "result_digest": _STR, "model_version": _STR, "forecast_revision": _STR, "graph_inputs": _GRAPH_INPUTS, "interventions": _ARR,
         "snapshot": _ref("Snapshot"), "demand_history": _obj({"available": _BOOL}), "replay": _STR, "tenant_id": _STR},
        description="Everything needed to recompute the result: inputs, configuration and digests."),
})
_STAT = _obj({"mean": _NULL_NUM, "min": _NULL_NUM, "max": _NULL_NUM, "n": _INT},
             description="over the seeds that have a value; mean, min and max are null when none has")
_SPREAD = {"anyOf": [{"type": "null"}, _obj({"mean": _NUM, "min": _NUM, "max": _NUM})]}
_PAIRED = _obj({"mean": _NULL_NUM, "ci95": {"anyOf": [{"type": "null"}, {"type": "array", "items": _NUM, "minItems": 2, "maxItems": 2}]}, "n": _INT}, {"method": _STR, "note": _STR})
SCHEMAS["BenchmarkResult"] = _obj(
    {"kind": {"type": "string", "const": "benchmark"}, "seeds": {"type": "array", "items": _INT},
     "controllers": {"type": "object", "additionalProperties": _OBJ},
     "summary": {"type": "array", "items": _obj(
         {"controller": _STR, "runs": _INT, "meets_all_objectives": _BOOL, "accept_slo_met_runs": _INT, "confirmation_slo_met_runs": _INT,
          "capacity_seconds": _STAT, "p95_ms": _STAT, "failed_request_fraction": _STAT, "time_outside_slo_s": _STAT, "modeled_cost": _STAT,
          "scale_events": _STAT, "max_confirmation_queue_age_s": _STAT})},
     "runs": {"type": "object", "additionalProperties": {"type": "array", "items": _obj({"seed": _INT, "accept_slo_met": _BOOL,
                                                                                         "confirmation_slo_met": _BOOL})}},
     "paired_differences": {"type": "object", "additionalProperties": {"type": "object", "additionalProperties": {
         "type": "object", "additionalProperties": _PAIRED}}},
     "timelines": {"type": "object", "additionalProperties": {"type": "array", "items": _obj(
         {"t": _NUM, "seeds": _INT, "p95_ms": _SPREAD, "confirmation_queue": _SPREAD, "ready_pods": _SPREAD, "arrival_rps": _SPREAD})}},
     "timeline_note": _STR,
     "refusals": {"type": "object", "additionalProperties": _obj(
         {"arrivals_per_run": _NUM, "reasons": {"type": "object", "additionalProperties": _obj(
             {"label": _STR, "mean_per_run": _NUM, "share_of_arrivals": _NULL_NUM})}})},
     "baselines": {"type": "object", "additionalProperties": _STR}, "finding": _STR, "cheapest_feasible": _NULL_STR,
     "price_table": {"anyOf": [{"type": "null"}, _obj({"currency": _STR, "version": _STR, "api_pod_hour": _NUM})]}, "notes": _STRS},
    description="Every controller on the same workload and seeds. Differences are properties of the model, not measured savings.")
SCHEMAS["Experiment"]["properties"]["result"] = {
    "anyOf": [{"type": "null"}, _ref("RunResult"), _ref("PlanResult"), _ref("BenchmarkResult")],
    "description": "null until the job succeeds; then the result type that matches `kind`"}
SCHEMAS["Experiment"]["properties"]["manifest"] = {"anyOf": [{"type": "null"}, _ref("ExperimentManifest")]}
SCHEMAS["Experiment"]["allOf"] = [
    {"if": {"properties": {"kind": {"const": kind}, "result": {"type": "object"}}, "required": ["kind", "result"]},
     "then": {"properties": {"result": _ref(name)}}}
    for kind, name in (("run", "RunResult"), ("plan-comparison", "PlanResult"), ("benchmark", "BenchmarkResult"))]


def _page(row: dict, optional: dict | None = None) -> dict:
    return _obj({"items": {"type": "array", "items": row}, "total": _INT, "limit": _INT, "offset": _INT},
                {"next_offset": {"type": ["integer", "null"]}, **(optional or {})}, "One page of a list; `total` counts all matching rows.")


def _whole(row: dict) -> dict:
    return _obj({"items": {"type": "array", "items": row}}, description="A list returned whole.")


SCHEMAS.update({
    "Term": _obj(
        {"iri": _STR, "name": _STR, "kind": {"type": "string", "enum": ["class", "relation", "property", "individual"]}, "label": _STR,
         "definition": _STR, "domain_number": _NULL_STR, "parents": _STRS, "deprecated": _BOOL, "successor": _NULL_STR, "examples": _STRS,
         "registry": {"type": "object", "additionalProperties": _STR},
         "provider_mappings": {"type": "array", "items": _obj({"provider": _STR, "native_kind": _STR, "status": _STR})},
         "constraints": {"type": "array", "items": _OBJ}, "constrained_on": _STRS,
         "query_examples": {"type": "array", "items": _obj({"file": _STR, "description": _STR, "text": _STR})}}),
    "TermPage": _page(_ref("Term")),
    "SnapshotPage": _page(_ref("Snapshot")),
    "ScenarioPage": _page(_obj({"scenario_id": _STR, "name": _STR, "snapshot_id": _STR, "parent_id": _NULL_STR, "config_digest": _STR,
                                "created_by": _STR, "created_at": _TS})),
    "EquationPage": _page(_ref("EquationProposal"), {"note": _STR}),
    "QuestionList": _whole(_obj({"id": _INT, "question": _STR})),
    "ExperimentList": _whole(_obj({"experiment_id": _STR, "scenario_id": _STR, "kind": _STR, "status": _STR, "created_by": _STR, "created_at": _TS,
                                   "finished_at": _NULL_TS})),
    "ProposalList": _whole(_obj({"proposal_id": _STR, "state": _STR, "created_by": _STR, "created_at": _TS, "from": _INT, "to": _INT, "mode": _STR})),
    "AuditTrail": _whole(_obj({"id": _INT, "at": _TS, "actor": _STR, "actor_kind": _STR, "action": _STR, "outcome": _STR, "code": _NULL_STR,
                               "subject": _NULL_STR, "detail": _OBJ})),
})

SCHEMAS["ExperimentList"]["properties"]["items"]["items"]["properties"].update({"kind": _JOB_KIND, "status": _JOB_STATUS})
# Answers of the competency questions: the members every answer the tests produce carries. Nested values are open.
_ANSWERS = {
    "CQ1": _obj({"count": _NUM, "by_provider": _COUNTS, "virtual_machines": _ARR}),
    "CQ2": _obj({"service": _STR, "capabilities": _ARR, "owner_status": _STR, "owner": _NULL_STR, "owner_effective_from": _NULL_STR, "learned_at":
             _NULL_STR, "learned_late": _BOOL}),
    "CQ3": _obj({"target": _STR, "window": _obj({"start": _STR, "end": _STR}), "observed_callers": _ARR, "declared_consumers": _ARR,
             "trace_coverage_until": _NULL_STR}),
    "CQ4": _obj({"no_owner_record": _ARR, "explicitly_unassigned": _ARR}),
    "CQ5": {"type": "array", "items": _obj({"cache": _STR, "id": _STR, "strength": _STR, "booking_state_if_unavailable": _STR,
             "can_fail_without_stopping": _BOOL, "fallback": _NULL_STR, "capacity_condition": _NULL_STR, "capacity_condition_verified": _BOOL, "why":
             _ARR})},
    "CQ6": {"type": "array", "items": _obj({"consumer": _STR, "group": _STR, "mode": _STR, "members": _ARR, "state_with_one_member_unavailable": _STR,
             "members_share_a_failure_domain": _BOOL, "state_if_a_shared_domain_fails": _STR, "explanation": _STR})},
    "CQ7": _obj({"summary": _OBJ, "deployment": _ARR, "telemetry": _ARR, "late-correction": _ARR, "declared-change": _ARR, "other": _ARR}),
    "CQ8": _obj({"decision_scope": _STR, "stale_after_seconds": _NUM, "lacking": _ARR}),
    "CQ9": _obj({"source": _STR, "would_disappear": _ARR}),
    "CQ10": {"type": "array", "items": _obj({"product": _STR, "comparable_to": _STR, "assumptions": _ARR, "other_assumptions": _ARR})},
    "CQ11": _obj({"service": _STR, "allocated_once": _ARR, "shared_not_allocated": _ARR, "unallocated": _ARR, "totals_by_currency":
             _obj({"allocated_to_service": _OBJ, "shared_not_allocated": _OBJ, "unallocated": _OBJ})}),
    "CQ12": _obj({"max_age_days": _NUM, "targets": _ARR, "restore_tested": _ARR}),
    "CQ13": _obj({"assessments": _ARR, "requirements_awaiting_review": _ARR}),
    "CQ14": _obj({"ready_pods": _NUM, "burst_rps": _NUM, "burst_seconds": _NUM, "seed": _NUM, "estimate": _obj({"no_burst": _OBJ, "burst": _OBJ}),
             "graph_inputs": _obj({"api.ready_pods": _NUM, "workers.count": _NUM, "api.pool_size_per_pod": _NUM, "workers.pool_size_per_pod": _NUM,
             "database.connection_limit": _NUM, "database.reserved_connections": _NUM, "slo.accept_p95_ms": _NUM, "slo.confirmation_queue_age_s":
             _NUM, "api.min_replicas": _NUM, "api.max_replicas": _NUM, "api.max_step": _NUM}), "missing_graph_inputs": _ARR, "data_label": _STR}),
    "CQ15": _obj({"decision": _STR, "recommendation": {"anyOf": [{"type": "null"}, _obj({"candidate": _STR, "cost": _NUM, "first_step": _NULL_OBJ, "note": _STR, "steps_required": _NUM,
             "target_replicas": _NUM, "why": _STR})]}, "feasible": _ARR, "rejected": _ARR, "pareto_frontier": _ARR, "uncertainty_scenarios": _ARR,
             "hard_gates": _ARR, "no_action_baseline": _obj({"candidate": _STR, "meets_objectives": _BOOL, "metrics": _OBJ, "reasons": _ARR, "status":
             _STR}), "seeds": _ARR, "data_label": _STR, "scenario_id": _STR}),
    "CQ17": _obj({"decision_id": _STR, "state": _STR, "checks": _obj({"plan_digest_matches": _BOOL, "snapshot_available": _BOOL,
             "observation_recomputed": _BOOL, "simulation_replay_matches": _BOOL, "authorization_recorded": _BOOL, "policy_inputs_recorded": _BOOL,
             "verification_recorded": _BOOL}), "reproducible": _BOOL, "simulation_result_digest": _STR, "verification":
             _obj({"baseline_p95_ms_before_change": _NUM, "data_label": _STR, "demand_point_at": _STR, "demand_rps": _NUM, "failed_request_fraction":
             _NUM, "injected_fault": {}, "max_confirmation_queue_age_s": _NUM, "p95_limit_ms": _NUM, "p95_ms": _NUM, "passed": _BOOL, "replicas":
             _NUM, "seed": _NUM, "status": _STR, "window_seconds": _NUM}), "forecast": _STR}),
}
# Written from `questions.cq16`, which builds this answer from the stored decision record.
_ANSWERS["CQ16"] = _obj(
    {"decision_id": _STR, "state": _STR, "why_denied": _REASONS, "policy_version": _STR, "policy_versions_evaluated": _STRS, "failed_closed": _BOOL,
     "fresh_approval_required_if": _STRS,
     "approvals": {"type": "array", "items": _obj({"approver": _STR, "decision": _STR, "bound_to_digest": _STR})}})
_ANSWERS["CQ5"]["items"]["properties"]["why"] = _STRS
_ANSWERS["CQ8"]["properties"]["lacking"] = {"type": "array", "items": _obj(
    {"resource": _STR, "id": _STR, "problem": _STR, "age_seconds": _NULL_NUM},
    {"last_point_at": {"type": ["string", "null"], "description": "absent when the series has no point at all"}})}
for _question, _answer in _ANSWERS.items():
    SCHEMAS[f"{_question}Answer"] = _answer
SCHEMAS["QuestionAnswer"]["allOf"] = [
    {"if": {"properties": {"question_id": {"const": _question}}, "required": ["question_id"]},
     "then": {"properties": {"answer": _ref(f"{_question}Answer")}}}
    for _question in _ANSWERS]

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
    ("post", "/v1/twin/calibrations"): "TwinModel",
    ("get", "/v1/twin/models"): "TwinModels",
    ("get", "/v1/twin/models/{model_id}"): "TwinModel",
    ("post", "/v1/graph/analytics"): "GraphAnalytics",
    ("get", "/v1/runbooks"): "RunbookCatalog",
    ("get", "/v1/governance/audit/integrity"): "AuditIntegrity",
    ("get", "/v1/benchmarks/enterprise"): "BenchmarkReport",
    ("post", "/v1/incidents"): "Incident",
    ("get", "/v1/incidents"): "Incidents",
    ("get", "/v1/incidents/{incident_id}"): "Incident",
    ("post", "/v1/findings/external"): "ExternalFindingsImport",
    ("get", "/v1/findings/external"): "ExternalFindings",
    ("get", "/v1/posture/rules"): "PostureRules",
    ("post", "/v1/posture/evaluations"): "PostureEvaluation",
    ("get", "/v1/posture/exceptions"): "PostureExceptions",
    ("post", "/v1/posture/evaluations/records"): "PostureRecord",
    ("get", "/v1/posture/evaluations/records"): "PostureRecords",
    ("get", "/v1/posture/evaluations/records/{evaluation_id}"): "PostureRecord",
    ("post", "/v1/posture/exceptions"): "PostureExceptionRecord",
    ("post", "/v1/cascades/simulations"): "CascadeSimulation",
    ("post", "/v1/cascades/simulations/records"): "KeptCascadeSimulation",
    ("get", "/v1/cascades/simulations/records"): "KeptCascadeSimulations",
    ("get", "/v1/cascades/simulations/records/{simulation_id}"): "KeptCascadeSimulation",
    ("post", "/v1/plans/resources"): "ResourcePlan",
    ("post", "/v1/plans/resources/records"): "KeptResourcePlan",
    ("get", "/v1/plans/resources/records"): "KeptResourcePlans",
    ("get", "/v1/plans/resources/records/{plan_id}"): "KeptResourcePlan",
    ("post", "/v1/findings/structural/scans"): "StructuralScan",
    ("get", "/v1/findings/structural"): "StructuralFindings",
    ("get", "/v1/findings/structural/suppressions"): "StructuralSuppressions",
    ("post", "/v1/findings/structural/suppressions"): "StructuralSuppression",
    ("get", "/v1/findings/structural/{finding_id}"): "StructuralFinding",
    ("post", "/v1/findings/structural/{finding_id}/triage"): "StructuralFinding",
    ("post", "/v1/ingest/events"): "EventBatchResult",
    ("post", "/v1/ingest/cloudevents"): "EventBatchResult",
    ("get", "/v1/ingest/health"): "IngestHealth",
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
    ("get", "/v1/ontology/terms"): "TermPage",
    ("get", "/v1/snapshots"): "SnapshotPage",
    ("get", "/v1/scenarios"): "ScenarioPage",
    ("get", "/v1/integrations/equations"): "EquationPage",
    ("get", "/v1/questions"): "QuestionList",
    ("get", "/v1/experiments"): "ExperimentList",
    ("get", "/v1/proposals"): "ProposalList",
    ("get", "/v1/governance/audit"): "AuditTrail",
}
