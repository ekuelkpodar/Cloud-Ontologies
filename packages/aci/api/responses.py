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

# (method, path) -> schema name
SUCCESS: dict[tuple[str, str], str] = {
    ("get", "/v1/resources"): "ResourceList",
    ("get", "/v1/resources/{resource_id}"): "ResourceDetail",
    ("get", "/v1/graph/neighborhood"): "Neighborhood",
    ("get", "/v1/questions/{number}"): "QuestionAnswer",
    ("get", "/v1/health"): "Health",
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
