"""Machine-readable contracts, generated from the code that enforces them (never hand-edited).

  packages/contracts/schemas/ingestion-envelope.schema.json   one ingested record (the pydantic model the pipeline validates with)
  packages/contracts/schemas/system-record.schema.json        the two records the system itself writes to the event store
  packages/contracts/schemas/outbox-event.schema.json         one row of the change feed that projections consume
  packages/contracts/openapi.json                             every API route with its request models

`make docs` writes them and `make ci` fails when they differ from the code. `docs/contracts.md` says which
representation owns which field and what delivery guarantees the event contract gives.
"""
from __future__ import annotations

import json
from pathlib import Path

from .ingestion.envelope import Envelope

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

# The change feed. Written in the same transaction as the event and the statements it announces (ingestion/pipeline.py,
# graph/inference.py); read by projectors in `seq` order from their own checkpoint.
OUTBOX_EVENT = {
    "$schema": SCHEMA_DIALECT, "$id": "urn:ucio:contract:outbox-event:1", "title": "OutboxEvent", "type": "object",
    "description": "One row of the outbox: 'statements about this subject changed'. It carries keys, never content; a "
                   "consumer reads the statements from the store with the tenant of the row.",
    "additionalProperties": False,
    "required": ["seq", "tenant_id", "topic", "subject", "event_seq", "payload", "created_at"],
    "properties": {
        "seq": {"type": "integer", "minimum": 1, "description": "Position in the feed; strictly increasing, gaps possible."},
        "tenant_id": {"type": "string", "minLength": 1},
        "topic": {"const": "assertions.changed"},
        "subject": {"type": "string", "description": "Opaque id of the resource the changed statements are about."},
        "event_seq": {"type": "integer", "minimum": 1, "description": "The stored event that caused the change."},
        "payload": {"type": "object", "additionalProperties": False, "required": ["claim_keys"],
                    "properties": {"claim_keys": {"type": "array", "items": {"type": "string"}, "uniqueItems": True}}},
        "created_at": {"type": "string", "description": "Server knowledge time, UTC, microsecond precision."},
    },
}


# Besides ingested records, the event store holds two kinds of record the system writes itself. They are evidence
# for the statements they caused, so they are part of the contract of the store.
SYSTEM_RECORDS = {
    "$schema": SCHEMA_DIALECT, "$id": "urn:ucio:contract:system-record:1", "title": "SystemRecord",
    "description": "A stored event written by the system, not received from a source.",
    "oneOf": [
        {"title": "Reconciliation", "type": "object", "additionalProperties": False,
         "description": "A resource was absent from a scan that completed for its kind and scope, so its validity ended. "
                        "Event id 'reconcile:<scan id>:<resource id>', operation 'delete'.",
         "required": ["operation", "reason", "scan_id", "resource_id"],
         "properties": {"operation": {"const": "delete"}, "reason": {"const": "verified complete reconciliation"},
                        "scan_id": {"type": "string", "minLength": 1}, "resource_id": {"type": "string", "minLength": 1}}},
        {"title": "Inference", "type": "object", "additionalProperties": False,
         "description": "A rule derived a candidate statement from stored statements. Event id 'infer:<premise id>', "
                        "operation 'infer'; the derived statement has evidence kind 'inferred' and awaits review.",
         "required": ["rule", "rule_version", "premises"],
         "properties": {"rule": {"type": "string", "minLength": 1}, "rule_version": {"type": "string", "minLength": 1},
                        "premises": {"type": "array", "minItems": 1, "items": {"type": "string"}}}},
    ],
}


def envelope_schema() -> dict:
    schema = Envelope.model_json_schema()
    return {"$schema": SCHEMA_DIALECT, "$id": "urn:ucio:contract:ingestion-envelope:1.0.0", **schema}


def openapi_document() -> dict:
    from .api.app import create_app
    return create_app(load_demo=False).openapi()


def _comment(text: str) -> str:
    """One line that cannot end the comment it is written into."""
    return " ".join(text.split()).replace("*/", "* /")


def _ts(schema: dict | bool, depth: int = 1) -> str:
    """One JSON Schema node as a TypeScript type. Members a schema does not list are not typed: objects here allow
    further members, and a client must not rely on them."""
    if schema is True or schema == {} or not isinstance(schema, dict):
        return "unknown"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return " | ".join(json.dumps(v) for v in schema["enum"])
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " | ".join(dict.fromkeys(_ts(option, depth) for option in schema[key]))
    if "allOf" in schema and "properties" not in schema:
        return " & ".join(_ts(option, depth) for option in schema["allOf"])
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(dict.fromkeys(_ts({**schema, "type": k}, depth) for k in kind))
    if kind in ("integer", "number"):
        return "number"
    if kind in ("string", "boolean", "null"):
        return kind
    if kind == "array":
        inner = _ts(schema.get("items", {}), depth)
        if schema.get("minItems") and schema.get("minItems") == schema.get("maxItems") and schema["minItems"] <= 4:
            return "[" + ", ".join([inner] * schema["minItems"]) + "]"     # fixed length: a tuple
        return f"({inner})[]" if " " in inner else f"{inner}[]"
    if kind == "object" or "properties" in schema:
        props = schema.get("properties")
        if not props:
            extra = schema.get("additionalProperties")
            return f"Record<string, {_ts(extra, depth) if isinstance(extra, dict) else 'unknown'}>"
        required, pad = set(schema.get("required", [])), "  " * depth
        lines = []
        for name, sub in props.items():
            if sub.get("description") if isinstance(sub, dict) else None:
                lines.append(f"{pad}/** {_comment(sub['description'])} */")
            key = name if name.isidentifier() else json.dumps(name)
            lines.append(f"{pad}{key}{'' if name in required else '?'}: {_ts(sub, depth + 1)};")
        return "{\n" + "\n".join(lines) + "\n" + "  " * (depth - 1) + "}"
    return "unknown"


def typescript_types(doc: dict) -> str:
    """TypeScript declarations for every schema of the OpenAPI document, plus which schema each operation returns."""
    out = ["// GENERATED from packages/contracts/openapi.json by `make docs`. Do not edit: CI fails on drift.",
           "// Request bodies, the problem document and the success responses that declare a schema. An operation that is",
           "// not in SuccessResponse declares no success schema yet; its shape is hand-written in types.ts.", ""]
    for name, schema in sorted(doc["components"]["schemas"].items()):
        if schema.get("description"):
            out.append(f"/** {_comment(schema['description'])} */")
        body = _ts(schema)
        out.append(f"export interface {name} {body}" if body.startswith("{") else f"export type {name} = {body};")
        out.append("")
    out.append("/** The declared success schema of each operation, keyed by method and path. */")
    out.append("export interface SuccessResponse {")
    for path, operations in sorted(doc["paths"].items()):
        for method, operation in sorted(operations.items()):
            names = []
            for code in ("200", "201", "202"):
                schema = operation["responses"].get(code, {}).get("content", {}).get("application/json", {}).get("schema")
                if schema and "$ref" in schema:
                    names.append(schema["$ref"].rsplit("/", 1)[-1])
            if names:                                                        # more than one when the status code decides the shape
                out.append(f"  {json.dumps(method.upper() + ' ' + path)}: {' | '.join(names)};")
    out.append("}")
    return "\n".join(out) + "\n"


def outputs(root: Path) -> dict[Path, str]:
    def dump(doc: dict) -> str:
        return json.dumps(doc, indent=1, sort_keys=True) + "\n"

    base = root / "packages" / "contracts"
    from .integrations import sector
    out = {base / "schemas" / "ingestion-envelope.schema.json": dump(envelope_schema()),
           base / "schemas" / "outbox-event.schema.json": dump(OUTBOX_EVENT),
           base / "schemas" / "system-record.schema.json": dump(SYSTEM_RECORDS),
           base / "openapi.json": dump(openapi_document())}
    generated = {str(path.relative_to(root)): text for path, text in out.items()}
    out[base / "sector-package.json"] = dump(sector.package(root, generated))
    out[root / "apps" / "web" / "src" / "api" / "generated.ts"] = typescript_types(openapi_document())
    return out
