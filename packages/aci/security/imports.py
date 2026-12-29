"""Import of findings from an external defensive system (enterprise brief W11 and W12).

The envelope is this platform's own contract, `external-findings/1`. It was written from the brief, not agreed
with any counterpart, so accepting it shows nothing about compatibility with a particular product.

An imported finding is the source's statement about one of the tenant's resources. It is stored with where it came
from, shown next to posture answers, and never turned into a fact about the resource. Only a fixed set of short
fields is accepted: no payloads, no free-form objects, nothing that could carry secrets or customer data.
"""

from __future__ import annotations

import hashlib
import json
import re

from ucio.temporal import norm_ts

from ..store.db import Database

CONTRACT, MAX_RECORDS = "external-findings/1", 500
ENVELOPE_KEYS = {"contract", "source_system", "tenant_ref", "generated_at", "records"}
RECORD_KEYS = {"finding_ref", "resource_ref", "category", "severity", "status", "title", "observed_at", "evidence_ref"}
CATEGORIES = ("exposure", "access", "encryption", "logging", "backup", "network", "vulnerability", "configuration", "other")
SEVERITIES = ("low", "medium", "high", "critical")
_REF = re.compile(r"^[A-Za-z0-9_.:\-]{1,120}$")
_SECRET_LIKE = re.compile(r"(?i)(password|passwd|secret|api[_-]?key|token|bearer\s|-----BEGIN)")


def tenant_ref(tenant: str) -> str:
    """The opaque reference a source uses for this tenant in an envelope. Derived, so the tenant id itself never travels."""
    return "tref_" + hashlib.sha256(f"external-findings\x1f{tenant}".encode()).hexdigest()[:20]


class Refused(ValueError):
    """The envelope as a whole is not acceptable. Nothing from it was stored."""


def ingest(db: Database, tenant: str, envelope, *, expected_tenant_ref: str, now: str) -> dict:
    """Store the acceptable records of one envelope. `expected_tenant_ref` is the opaque reference agreed for this
    tenant with the source; an envelope carrying another one is refused whole."""
    if not isinstance(envelope, dict) or set(envelope) != ENVELOPE_KEYS:
        raise Refused("envelope keys differ from the contract")
    if envelope["contract"] != CONTRACT:
        raise Refused(f"contract is not {CONTRACT}")
    if envelope["tenant_ref"] != expected_tenant_ref:
        raise Refused("the envelope is for another tenant reference")
    source = envelope["source_system"]
    if not isinstance(source, str) or not _REF.match(source):
        raise Refused("source_system is a short identifier")
    records = envelope["records"]
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        raise Refused(f"between 1 and {MAX_RECORDS} records")
    norm_ts(envelope["generated_at"])
    digest = hashlib.sha256(json.dumps(envelope, sort_keys=True).encode()).hexdigest()
    now = norm_ts(now)
    new = updated = 0
    rejected: list[dict] = []
    with db.transaction():
        for index, r in enumerate(records):
            why = _check(r)
            if why is None and db.one("SELECT 1 AS x FROM resources WHERE tenant_id = ? AND resource_id = ?", (tenant, r["resource_ref"])) is None:
                why = "resource_ref is not a resource of this tenant"
            if why is not None:
                rejected.append({"index": index, "reason": why})
                continue
            known = db.one("SELECT imports FROM external_findings WHERE tenant_id = ? AND source_system = ? AND finding_ref = ?", (tenant, source, r["finding_ref"]))
            if known is None:
                new += 1
                db.insert("external_findings", {"tenant_id": tenant, "source_system": source, "finding_ref": r["finding_ref"], "resource_id": r["resource_ref"],
                                                "category": r["category"], "severity": r["severity"], "status": r["status"], "title": r["title"],
                                                "observed_at": norm_ts(r["observed_at"]), "evidence_ref": r.get("evidence_ref"), "first_imported_at": now,
                                                "last_imported_at": now, "imports": 1, "envelope_digest": digest})
            else:
                updated += 1
                db.execute("UPDATE external_findings SET resource_id = ?, category = ?, severity = ?, status = ?, title = ?, observed_at = ?, evidence_ref = ?, "
                           "last_imported_at = ?, imports = imports + 1, envelope_digest = ? WHERE tenant_id = ? AND source_system = ? AND finding_ref = ?",
                           (r["resource_ref"], r["category"], r["severity"], r["status"], r["title"], norm_ts(r["observed_at"]), r.get("evidence_ref"), now, digest,
                            tenant, source, r["finding_ref"]))
    return {"contract": CONTRACT, "source_system": source, "envelope_digest": digest, "new": new, "updated": updated, "rejected": rejected,
            "note": "Stored as the source's statements. The contract is this platform's own and has not been agreed with a counterpart."}


def _check(r) -> str | None:
    if not isinstance(r, dict) or not set(r) <= RECORD_KEYS or not (RECORD_KEYS - {"evidence_ref"}) <= set(r):
        return "record keys differ from the contract"
    if not all(isinstance(r[k], str) for k in r):
        return "every field is a string"
    if not _REF.match(r["finding_ref"]) or not _REF.match(r["resource_ref"]) or ("evidence_ref" in r and not _REF.match(r["evidence_ref"])):
        return "references are short identifiers"
    if r["category"] not in CATEGORIES or r["severity"] not in SEVERITIES or r["status"] not in ("open", "resolved"):
        return "unknown category, severity or status"
    if not 1 <= len(r["title"]) <= 160 or _SECRET_LIKE.search(r["title"]):
        return "title is 1 to 160 characters and carries nothing that looks like a credential"
    try:
        norm_ts(r["observed_at"])
    except Exception:
        return "observed_at is not a timestamp"
    return None


def listing(db: Database, tenant: str, *, status: str | None = None) -> list[dict]:
    order = "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, observed_at DESC, source_system, finding_ref"
    rows = db.query(f"SELECT * FROM external_findings WHERE tenant_id = ? ORDER BY {order}", (tenant,))
    return [{k: v for k, v in r.items() if k != "tenant_id"} | {"origin": "imported: the source's statement, not observed by this platform"}
            for r in rows if status is None or r["status"] == status]
