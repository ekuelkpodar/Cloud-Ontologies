"""Bitemporal assertion history (brief §6.2).

Valid time  [valid_from, valid_to)       — when the claim is true in the world.
Knowledge   [recorded_from, recorded_to) — when the system believed this version.

Corrections never update a row in place: the superseded version is closed in
knowledge time and the still-true remainder is re-recorded, so any (as_of, known_at)
question keeps its historically correct answer forever.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from ucio.identity import opaque_id

from .db import Database

FUNCTIONAL_PREDICATES = frozenset({"state", "ownedBy", "managedBy", "instanceOfOffering", "hostedOn", "locatedIn",
                                   "deployedFrom", "realizedBy", "inScope", "hasInstanceType"})
EVIDENCE_KINDS = ("observed", "declared", "inferred", "simulated", "predicted")


@dataclass
class Claim:
    tenant_id: str
    kind: str  # state | group | link (from an upsert) | relation | dependency (reviewed claims)
    subject_id: str
    predicate: str
    valid_from: str
    evidence_kind: str
    origin: str
    source: str
    object_id: str | None = None
    value: dict = field(default_factory=dict)
    valid_to: str | None = None
    confidence: float | None = None
    discriminator: str = ""  # e.g. the condition of a dependency

    @property
    def claim_key(self) -> str:
        """Slot a claim occupies. Sources never overwrite each other: the source is part of the key."""
        if self.predicate in FUNCTIONAL_PREDICATES:
            parts = [self.subject_id, self.predicate, self.source]
        else:
            parts = [self.subject_id, self.predicate, self.object_id or "", self.discriminator, self.source]
        return "|".join(parts)

    def content(self) -> str:
        return json.dumps([self.object_id, self.value, self.evidence_kind, self.confidence], sort_keys=True)


@dataclass
class PutResult:
    assertion_id: str
    changed: bool
    claim_key: str
    superseded: list[str] = field(default_factory=list)


def _row_content(row: dict) -> str:
    return json.dumps([row["object_id"], json.loads(row["value"]), row["evidence_kind"], row["confidence"]], sort_keys=True)


class History:
    def __init__(self, db: Database):
        self.db = db

    # ------------------------------------------------------------------ writes
    def _insert(self, base: dict, **overrides) -> int:
        row = {k: v for k, v in base.items() if k != "row_id"}
        row.update(overrides)
        return self.db.insert("assertions", row, pk="row_id")

    def _current(self, tenant_id: str, claim_key: str) -> list[dict]:
        return self.db.query(
            "SELECT * FROM assertions WHERE tenant_id = ? AND claim_key = ? AND recorded_to IS NULL ORDER BY valid_from",
            (tenant_id, claim_key))

    def put(self, claim: Claim, recorded_at: str, event_seq: int, event_key: str) -> PutResult:
        """Record a claim. Idempotent for identical content; late data never overwrites newer knowledge."""
        if claim.evidence_kind not in EVIDENCE_KINDS:
            raise ValueError(f"unknown evidence kind {claim.evidence_kind!r}")
        if claim.valid_to is not None and claim.valid_to <= claim.valid_from:
            raise ValueError("valid interval must satisfy valid_from < valid_to")
        key = claim.claim_key
        with self.db.transaction():
            current = self._current(claim.tenant_id, key)
            start, end = claim.valid_from, claim.valid_to
            if end is None:  # out-of-order arrival: stop at the next already-known change
                later = [r["valid_from"] for r in current if r["valid_from"] > start]
                end = min(later) if later else None
            for r in current:
                recorded_at = max(recorded_at, r["recorded_from"])  # knowledge time is monotonic per claim
            overlapping = [r for r in current
                           if r["valid_from"] < (end or "9999") and (r["valid_to"] is None or r["valid_to"] > start)]
            content = claim.content()
            for r in overlapping:
                covers = r["valid_from"] <= start and (r["valid_to"] is None or (end is not None and r["valid_to"] >= end))
                if covers and _row_content(r) == content:
                    return PutResult(r["assertion_id"], False, key)
            superseded = []
            for r in overlapping:
                self.db.execute("UPDATE assertions SET recorded_to = ? WHERE row_id = ?", (recorded_at, r["row_id"]))
                superseded.append(r["assertion_id"])
                if r["valid_from"] < start:
                    self._insert(r, valid_to=start, recorded_from=recorded_at, recorded_to=None)
                if end is not None and (r["valid_to"] is None or r["valid_to"] > end):
                    self._insert(r, valid_from=end, recorded_from=recorded_at, recorded_to=None)
            assertion_id = opaque_id("a", claim.tenant_id, key, event_key, start)
            self.db.insert("assertions", {
                "assertion_id": assertion_id, "tenant_id": claim.tenant_id, "kind": claim.kind, "claim_key": key,
                "subject_id": claim.subject_id, "predicate": claim.predicate, "object_id": claim.object_id,
                "value": json.dumps(claim.value, sort_keys=True), "valid_from": start, "valid_to": end,
                "recorded_from": recorded_at, "recorded_to": None, "evidence_kind": claim.evidence_kind,
                "origin": claim.origin, "source": claim.source, "event_seq": event_seq, "confidence": claim.confidence})
            return PutResult(assertion_id, True, key, superseded)

    def end(self, tenant_id: str, at: str, recorded_at: str, *, subject_id: str | None = None,
            claim_key: str | None = None, source: str | None = None) -> list[str]:
        """Close valid time at `at` (tombstone / retraction). Earlier validity is preserved."""
        where, params = ["tenant_id = ?", "recorded_to IS NULL", "(valid_to IS NULL OR valid_to > ?)"], [tenant_id, at]
        if subject_id is not None:
            where.append("subject_id = ?")
            params.append(subject_id)
        if claim_key is not None:
            where.append("claim_key = ?")
            params.append(claim_key)
        if source is not None:
            where.append("source = ?")
            params.append(source)
        if subject_id is None and claim_key is None:
            raise ValueError("end() needs a subject or a claim key")
        touched = []
        with self.db.transaction():
            for r in self.db.query("SELECT * FROM assertions WHERE " + " AND ".join(where), params):
                closed_at = max(recorded_at, r["recorded_from"])
                self.db.execute("UPDATE assertions SET recorded_to = ? WHERE row_id = ?", (closed_at, r["row_id"]))
                if r["valid_from"] < at:
                    self._insert(r, valid_to=at, recorded_from=closed_at, recorded_to=None)
                touched.append(r["claim_key"])
        return sorted(set(touched))

    # ------------------------------------------------------------------ reads
    def as_of(self, tenant_id: str, valid_at: str, known_at: str, *, subject_id: str | None = None,
              predicate: str | None = None, object_id: str | None = None, kinds: tuple[str, ...] | None = None) -> list[dict]:
        """Rows true at `valid_at` as known at `known_at`. The two times are independent."""
        where = ["tenant_id = ?", "valid_from <= ?", "(valid_to IS NULL OR valid_to > ?)",
                 "recorded_from <= ?", "(recorded_to IS NULL OR recorded_to > ?)"]
        params: list = [tenant_id, valid_at, valid_at, known_at, known_at]
        for column, value in (("subject_id", subject_id), ("predicate", predicate), ("object_id", object_id)):
            if value is not None:
                where.append(f"{column} = ?")
                params.append(value)
        if kinds:
            where.append("kind IN (" + ", ".join("?" for _ in kinds) + ")")
            params.extend(kinds)
        rows = self.db.query("SELECT * FROM assertions WHERE " + " AND ".join(where) + " ORDER BY assertion_id, row_id", params)
        for row in rows:
            row["value"] = json.loads(row["value"])
        return rows

    def overlapping(self, tenant_id: str, start: str, end: str, known_at: str, *, predicate: str | None = None,
                    object_id: str | None = None, subject_id: str | None = None) -> list[dict]:
        """Rows whose valid interval intersects [start, end) as known at `known_at` (window questions)."""
        where = ["tenant_id = ?", "valid_from < ?", "(valid_to IS NULL OR valid_to > ?)",
                 "recorded_from <= ?", "(recorded_to IS NULL OR recorded_to > ?)"]
        params: list = [tenant_id, end, start, known_at, known_at]
        for column, value in (("subject_id", subject_id), ("predicate", predicate), ("object_id", object_id)):
            if value is not None:
                where.append(f"{column} = ?")
                params.append(value)
        rows = self.db.query("SELECT * FROM assertions WHERE " + " AND ".join(where) + " ORDER BY valid_from, row_id", params)
        for row in rows:
            row["value"] = json.loads(row["value"])
        return rows

    def versions(self, tenant_id: str, assertion_id: str) -> list[dict]:
        rows = self.db.query("SELECT * FROM assertions WHERE tenant_id = ? AND assertion_id = ? ORDER BY recorded_from, valid_from",
                             (tenant_id, assertion_id))
        for row in rows:
            row["value"] = json.loads(row["value"])
        return rows

    def subject_history(self, tenant_id: str, subject_id: str) -> list[dict]:
        rows = self.db.query("SELECT * FROM assertions WHERE tenant_id = ? AND (subject_id = ? OR object_id = ?) "
                             "ORDER BY recorded_from, valid_from, row_id", (tenant_id, subject_id, subject_id))
        for row in rows:
            row["value"] = json.loads(row["value"])
        return rows

    def counts(self, tenant_id: str) -> dict:
        return {
            "events": self.db.scalar("SELECT COUNT(*) FROM events WHERE tenant_id = ?", (tenant_id,)),
            "assertion_rows": self.db.scalar("SELECT COUNT(*) FROM assertions WHERE tenant_id = ?", (tenant_id,)),
            "current_rows": self.db.scalar("SELECT COUNT(*) FROM assertions WHERE tenant_id = ? AND recorded_to IS NULL", (tenant_id,)),
            "resources": self.db.scalar("SELECT COUNT(*) FROM resources WHERE tenant_id = ?", (tenant_id,)),
        }
