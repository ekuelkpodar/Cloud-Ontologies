"""The published JSON Schemas describe what the code really accepts and emits."""
import json

import jsonschema
import pytest

from aci import contracts
from tests.conftest import ROOT


def published(name: str) -> dict:
    return json.loads((ROOT / "packages" / "contracts" / name).read_text())


def test_published_files_match_the_code():
    for path, text in contracts.outputs(ROOT).items():
        if "apps" in path.relative_to(ROOT).parts and not path.parent.exists():
            continue        # an image without the web client's source (the compose test image) has nothing to compare there
        assert path.read_text() == text, f"{path.name} is stale: run `make docs`"


def test_every_stored_event_is_an_envelope_or_a_system_record(demo):
    envelope = jsonschema.Draft202012Validator(published("schemas/ingestion-envelope.schema.json"))
    system = jsonschema.Draft202012Validator(published("schemas/system-record.schema.json"))
    rows = demo.db.query("SELECT operation, event_id, envelope FROM events")
    assert len(rows) > 300
    seen = {"envelope": 0, "reconcile": 0, "infer": 0}
    for row in rows:
        doc = json.loads(row["envelope"])
        if row["event_id"].startswith(("reconcile:", "infer:")):
            system.validate(doc)
            assert not envelope.is_valid(doc)
            seen[row["event_id"].split(":")[0]] += 1
        else:
            envelope.validate(doc)
            assert not system.is_valid(doc)
            seen["envelope"] += 1
    assert all(seen.values()), seen                      # the demo data exercises all three shapes


def test_the_envelope_schema_refuses_what_the_pipeline_refuses(demo):
    validator = jsonschema.Draft202012Validator(published("schemas/ingestion-envelope.schema.json"))
    good = json.loads(demo.db.one("SELECT envelope FROM events WHERE operation = 'upsert' ORDER BY seq")["envelope"])
    validator.validate(good)
    for broken in (good | {"password": "x"},                                  # unknown field
                   {k: v for k, v in good.items() if k != "tenant_id"},       # missing tenant
                   good | {"operation": "overwrite"},                         # unknown operation
                   good | {"evidence_kind": "guessed"},
                   good | {"schema_version": "2.0.0"}):
        with pytest.raises(jsonschema.ValidationError):
            validator.validate(broken)


def test_every_outbox_row_satisfies_the_event_schema(demo):
    validator = jsonschema.Draft202012Validator(published("schemas/outbox-event.schema.json"))
    rows = demo.db.query("SELECT seq, tenant_id, topic, subject, event_seq, payload, created_at FROM outbox ORDER BY seq")
    assert len(rows) > 100 and [r["seq"] for r in rows] == sorted({r["seq"] for r in rows})
    for row in rows:
        validator.validate(row | {"payload": json.loads(row["payload"])})
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(rows[0] | {"payload": {"claim_keys": [], "attributes": {"secret": "x"}}})   # keys only, never content


def test_openapi_covers_the_api_and_forbids_unknown_request_fields():
    doc = published("openapi.json")
    assert len(doc["paths"]) >= 45 and all(p == "/healthz" or p.startswith("/v1/") for p in doc["paths"]), sorted(doc["paths"])[:5]
    for path in ("/v1/resources", "/v1/drift", "/v1/graph/path", "/v1/conflicts/{conflict_id}/decisions", "/v1/governance/audit", "/v1/proposals"):
        assert path in doc["paths"], path
    for name in ("ProposalRequest", "IngestionRequest", "ConflictDecision", "GovernanceUpdate"):
        assert doc["components"]["schemas"][name]["additionalProperties"] is False, name
