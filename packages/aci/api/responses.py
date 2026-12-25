"""Declared shapes of the success responses of the core read endpoints.

These are written by hand from the code that builds each response and checked against real responses in
`tests/e2e/test_api_ops.py`. Objects allow further members, so a response may gain a field without breaking the
declaration; the listed members are the ones a client may rely on. Endpoints not named in SUCCESS have no declared
success schema yet. `Page` and `ItemList` describe the envelope only, not the rows inside it.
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
         "modes": _ARR, "policy": {"type": "object"}, "policy_engine": {}, "executor": {}, "executor_calls": {"type": "integer"},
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

# (method, path) -> schema name
SUCCESS: dict[tuple[str, str], str] = {
    ("get", "/v1/resources"): "ResourceList",
    ("get", "/v1/resources/{resource_id}"): "ResourceDetail",
    ("get", "/v1/graph/neighborhood"): "Neighborhood",
    ("get", "/v1/questions/{number}"): "QuestionAnswer",
    ("get", "/v1/health"): "Health",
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
