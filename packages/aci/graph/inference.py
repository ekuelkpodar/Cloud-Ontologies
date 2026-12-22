"""Instance-level rules. Every inferred claim names its rule, rule version and premises,
is stored as evidence kind `inferred`, and is cut back when a premise is retracted or shortened.

R-CALL-CANDIDATE  observed `calls` (≥ MIN_SPANS sampled spans in its window) with no declared
                  dependency between the same endpoints  ⇒  `candidateDependsOn`, awaiting review.
A candidate is never a dependency: nothing downstream treats it as one.
"""

from __future__ import annotations

import json

from ..store.db import Database
from ..store.history import Claim, History

RULE = "R-CALL-CANDIDATE"
RULE_VERSION = "1.0.0"
SOURCE = "rule." + RULE
MIN_SPANS = 5


def retract_unsupported(db: Database, tenant_id: str, now: str) -> list[str]:
    """End inferred claims where their premises no longer hold. A candidate is believed only for the time its premises are
    currently believed: if a premise was retracted or shortened, the conclusion is cut back to match, and nothing of it is left
    when no premise remains. Earlier knowledge stays in history. Returns the claim keys that changed."""
    history, touched = History(db), []
    believed = db.query("SELECT * FROM assertions WHERE tenant_id = ? AND source = ? AND evidence_kind = 'inferred' "
                        "AND recorded_to IS NULL ORDER BY row_id", (tenant_id, SOURCE))
    for row in believed:
        premises = json.loads(row["value"]).get("premises", [])
        support = [p for a in premises for p in db.query(
            "SELECT valid_from, valid_to FROM assertions WHERE tenant_id = ? AND assertion_id = ? AND recorded_to IS NULL", (tenant_id, a))]
        if not support:
            until = row["valid_from"]                                   # nothing supports it any more
        elif any(p["valid_to"] is None for p in support):
            continue
        else:
            until = max(max(p["valid_to"] for p in support), row["valid_from"])
        if row["valid_to"] is None or row["valid_to"] > until:
            touched += history.end(tenant_id, until, now, claim_key=row["claim_key"])
    return sorted(set(touched))


def run_call_candidates(db: Database, tenant_id: str, now: str) -> dict:
    history = History(db)
    retracted = retract_unsupported(db, tenant_id, now)
    made, skipped_declared, skipped_sparse = 0, 0, 0
    calls = db.query("SELECT * FROM assertions WHERE tenant_id = ? AND predicate = 'calls' AND evidence_kind = 'observed' "
                     "AND recorded_to IS NULL ORDER BY row_id", (tenant_id,))
    for call in calls:
        value = json.loads(call["value"])
        if (value.get("span_count") or 0) < MIN_SPANS:
            skipped_sparse += 1
            continue
        declared = db.one("SELECT 1 AS x FROM assertions WHERE tenant_id = ? AND subject_id = ? AND object_id = ? "
                          "AND predicate = 'dependsOn' AND evidence_kind = 'declared' AND recorded_to IS NULL",
                          (tenant_id, call["subject_id"], call["object_id"]))
        if declared:
            skipped_declared += 1
            continue
        event_id = f"infer:{call['assertion_id']}"
        with db.transaction():
            if db.one("SELECT 1 AS x FROM events WHERE tenant_id = ? AND source = ? AND event_id = ?", (tenant_id, SOURCE, event_id)):
                continue
            seq = db.insert("events", {"tenant_id": tenant_id, "source": SOURCE, "event_id": event_id, "content_hash": "rule",
                                       "operation": "infer", "observed_at": call["valid_from"], "received_at": now,
                                       "correlation_id": None, "causation_id": call["assertion_id"],
                                       "envelope": json.dumps({"rule": RULE, "rule_version": RULE_VERSION,
                                                               "premises": [call["assertion_id"]]})}, pk="seq")
            claim = Claim(tenant_id=tenant_id, kind="relation", subject_id=call["subject_id"], predicate="candidateDependsOn",
                          object_id=call["object_id"], valid_from=call["valid_from"], valid_to=call["valid_to"],
                          evidence_kind="inferred", origin=call["origin"], source=SOURCE,
                          value={"rule": RULE, "rule_version": RULE_VERSION, "premises": [call["assertion_id"]],
                                 "span_count": value.get("span_count"), "sample_coverage": value.get("sample_coverage"),
                                 "review_status": "awaiting-review"})
            result = history.put(claim, now, seq, f"{SOURCE}/{event_id}")
            db.insert("outbox", {"tenant_id": tenant_id, "topic": "assertions.changed", "subject": call["subject_id"],
                                 "event_seq": seq, "payload": json.dumps({"claim_keys": [result.claim_key]}), "created_at": now})
            made += 1
    return {"rule": RULE, "rule_version": RULE_VERSION, "candidates_created": made,
            "skipped_already_declared": skipped_declared, "skipped_below_min_spans": skipped_sparse,
            "retracted_for_lost_premises": len(retracted)}
