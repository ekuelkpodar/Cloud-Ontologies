"""Export contract towards the sibling Autonomous-Cyber-Defense platform (validate-only there; no live exchange here).

Shape follows `cloud-ontology-resources` 0.1 as proposed in that repository (docs/integrations/inspection-2026-12-20.md).
The contract is unconfirmed by its owner, so this is fixture-tested against the inspected shape only.
"""
from __future__ import annotations

CONTRACT, VERSION, MAX_RECORDS = "cloud-ontology-resources", "0.1", 1000
PROVIDERS = {"aws": "aws", "azure": "azure", "gcp": "gcp"}
EVIDENCE = {"declared", "observed", "inferred", "simulated"}
# provider packs that describe infrastructure; catalog/billing/terraform records are not cloud resources
INFRASTRUCTURE = {"aws", "azure", "gcp", "oci", "kubernetes", "private"}


def export_resources(view, *, generated_at: str, tenant_ref: str, offset: int = 0) -> dict:
    """One page (≤1000 records). ``tenant_ref`` is an opaque reference chosen by the caller, never the tenant id or name.
    Records carry opaque resource ids only: no display names, addresses, tags, native ids or attribute values."""
    records = []
    for rid in sorted(view.nodes):
        node = view.nodes[rid]
        if node.provider not in INFRASTRUCTURE or not node.present:
            continue
        kinds = {s.get("evidence_kind") for s in node.sources}
        status = "observed" if "observed" in kinds else next((k for k in ("declared", "inferred", "simulated") if k in kinds), "declared")
        scope = next((e["object_id"] for e in view.out_edges(rid, "inScope")), None)
        records.append({"provider": PROVIDERS.get(node.provider, "other"), "account_ref": scope or "unscoped",
                        "resource_type": node.cls, "resource_ref": rid, "as_of": view.valid_at, "evidence_status": status})
    page = records[offset:offset + MAX_RECORDS]
    out = {"contract": CONTRACT, "contract_version": VERSION, "source_system": "ucio", "tenant_ref": tenant_ref,
           "generated_at": generated_at, "data_label": "synthetic" if all(n.origin == "synthetic" for n in view.nodes.values()) else "imported",
           "records": page}
    return {"envelope": out, "total": len(records), "next_offset": offset + MAX_RECORDS if offset + MAX_RECORDS < len(records) else None}


def check(envelope: dict) -> list[str]:
    """Strict local check of the inspected shape (unknown keys are errors, as in the sibling's validator)."""
    errors = []
    want = {"contract", "contract_version", "source_system", "tenant_ref", "generated_at", "data_label", "records"}
    if set(envelope) != want:
        errors.append(f"envelope keys differ: {sorted(set(envelope) ^ want)}")
        return errors
    if envelope["contract"] != CONTRACT or envelope["contract_version"] != VERSION:
        errors.append("contract or version mismatch")
    if envelope["data_label"] not in ("synthetic", "imported"):
        errors.append("bad data_label")
    if len(envelope["records"]) > MAX_RECORDS:
        errors.append("too many records")
    allowed = {"provider", "account_ref", "region", "resource_type", "resource_ref", "as_of", "evidence_status"}
    for i, r in enumerate(envelope["records"]):
        if not set(r) <= allowed or not (allowed - {"region"}) <= set(r):
            errors.append(f"record {i}: keys {sorted(r)}")
        elif r["provider"] not in ("aws", "azure", "gcp", "other") or r["evidence_status"] not in EVIDENCE:
            errors.append(f"record {i}: bad enum")
    return errors
