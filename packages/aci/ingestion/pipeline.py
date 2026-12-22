"""Ingestion pipeline: collect → redact → normalize → validate → reconcile → append → project → verify.

Guarantees (each has a test in tests/integration/test_ingestion.py or elsewhere under tests/integration):
* tenant and scope come from the authenticated context; a mismatching payload is quarantined
* (tenant, source, event_id) is idempotent; same id with different content is flagged, never applied
* knowledge time is the server clock, never the client's `received_at`
* a missing record in a failed or partial scan never means deletion
* events, assertions and outbox rows are written in one transaction
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from ucio.identity import IdentityError, opaque_id
from ucio.temporal import add_seconds
from ucio.vocab import terms

from ..store.db import Database
from ..store.history import Claim, History
from .envelope import Envelope, Ref
from .redaction import ForbiddenRecord, redact_attributes, redact_diagnostic

MAX_FUTURE_SKEW_S = 300.0  # observed_at later than server time by more than this is flagged
MAX_REJECT_SKEW_S = 86400.0  # ... and by more than this is quarantined
CLAIM_ATTRIBUTE_ALLOWLIST = {"predicate", "object", "retention_seconds", "strength", "condition", "fallback", "capacity_condition",
                             "grace_period_seconds", "retry_budget", "confidence", "evidence_ref", "span_count",
                             "sample_coverage", "error_count", "window_seconds", "rationale"}


@dataclass
class IngestContext:
    """Authenticated context. tenant_id here is the ONLY tenant an ingestion may write to."""
    tenant_id: str
    actor: str
    allowed_sources: tuple[str, ...] = ("*",)


@dataclass
class IngestReport:
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    conflicts: int = 0
    quarantined: int = 0
    unchanged: int = 0
    tombstones: int = 0
    warnings: list[str] = field(default_factory=list)
    unresolved_targets: list[dict] = field(default_factory=list)
    quarantine_reasons: dict = field(default_factory=dict)
    redaction: dict = field(default_factory=lambda: {"dropped_keys": 0, "redacted_values": 0, "not_allowlisted": 0})
    by_source: dict = field(default_factory=dict)

    def merge(self, other: IngestReport) -> IngestReport:
        for name in ("received", "accepted", "duplicates", "conflicts", "quarantined", "unchanged", "tombstones"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.warnings += other.warnings
        self.unresolved_targets += other.unresolved_targets
        for k, v in other.quarantine_reasons.items():
            self.quarantine_reasons[k] = self.quarantine_reasons.get(k, 0) + v
        for k, v in other.redaction.items():
            self.redaction[k] += v
        for k, v in other.by_source.items():
            self.by_source[k] = self.by_source.get(k, 0) + v
        return self

    def as_dict(self) -> dict:
        return dict(self.__dict__)


_CLASS_NAMES: set[str] | None = None


def known_classes() -> set[str]:
    global _CLASS_NAMES
    if _CLASS_NAMES is None:
        _CLASS_NAMES = {t.name for t in terms() if t.kind == "class"}
    return _CLASS_NAMES


class Pipeline:
    def __init__(self, db: Database, clock, allowlists: dict[str, set[str]] | None = None):
        self.db = db
        self.clock = clock
        self.history = History(db)
        # native_kind -> attribute allowlist; filled from mapping packs. Unknown kinds keep no attributes.
        self.allowlists = allowlists if allowlists is not None else {}

    # ------------------------------------------------------------------ public
    def ingest(self, ctx: IngestContext, envelopes: list[dict]) -> IngestReport:
        report = IngestReport()
        for raw in envelopes:
            report.received += 1
            self._ingest_one(ctx, raw, report)
        return report

    def record_scan(self, ctx: IngestContext, *, source: str, scope: str, native_kind: str, scan_id: str,
                    status: str, started_at: str, records: int, seen_resource_ids: set[str] | None = None,
                    cursor: str | None = None, detail: str | None = None, observed_at: str | None = None) -> int:
        """Record source coverage. Only a COMPLETE scan may tombstone resources it did not see."""
        now = self.clock.now()
        tombstoned = 0
        with self.db.transaction():
            previous = self.db.one("SELECT last_complete_at FROM source_coverage WHERE tenant_id = ? AND source = ? AND scope = ? AND native_kind = ?",
                                   (ctx.tenant_id, source, scope, native_kind))
            last_complete = now if status == "complete" else (previous or {}).get("last_complete_at")
            self.db.execute("DELETE FROM source_coverage WHERE tenant_id = ? AND source = ? AND scope = ? AND native_kind = ?",
                            (ctx.tenant_id, source, scope, native_kind))
            self.db.insert("source_coverage", {
                "tenant_id": ctx.tenant_id, "source": source, "scope": scope, "native_kind": native_kind,
                "scan_id": scan_id, "status": status, "started_at": started_at, "finished_at": now,
                "last_complete_at": last_complete, "records": records, "cursor": cursor, "detail": detail})
            if status == "complete" and seen_resource_ids is not None:
                at = observed_at or now
                live = self.db.query(
                    "SELECT DISTINCT a.subject_id FROM assertions a JOIN resources r ON r.tenant_id = a.tenant_id AND r.resource_id = a.subject_id "
                    "WHERE a.tenant_id = ? AND a.source = ? AND a.predicate = 'state' AND a.recorded_to IS NULL AND a.valid_to IS NULL "
                    "AND r.native_kind = ? AND (r.scope = ? OR ? = '*')", (ctx.tenant_id, source, native_kind, scope, scope))
                for row in live:
                    if row["subject_id"] in seen_resource_ids:
                        continue
                    seq = self.db.insert("events", {
                        "tenant_id": ctx.tenant_id, "source": source, "event_id": f"reconcile:{scan_id}:{row['subject_id']}",
                        "content_hash": "reconcile", "operation": "delete", "observed_at": at, "received_at": now,
                        "correlation_id": scan_id, "causation_id": None,
                        "envelope": json.dumps({"operation": "delete", "reason": "verified complete reconciliation",
                                                "scan_id": scan_id, "resource_id": row["subject_id"]})}, pk="seq")
                    keys = self.history.end(ctx.tenant_id, at, now, subject_id=row["subject_id"], source=source)
                    self._outbox(ctx.tenant_id, row["subject_id"], seq, keys, now)
                    tombstoned += 1
        return tombstoned

    # ------------------------------------------------------------------ stages
    def _quarantine(self, ctx: IngestContext, source: str, stage: str, reason: str, diagnostics: str, report: IngestReport):
        self.db.insert("quarantine", {"tenant_id": ctx.tenant_id, "source": source[:100], "stage": stage, "reason": reason,
                                      "diagnostics": redact_diagnostic(diagnostics), "received_at": self.clock.now()})
        report.quarantined += 1
        report.quarantine_reasons[reason] = report.quarantine_reasons.get(reason, 0) + 1

    def _outbox(self, tenant_id: str, subject: str, event_seq: int, claim_keys: list[str], now: str):
        self.db.insert("outbox", {"tenant_id": tenant_id, "topic": "assertions.changed", "subject": subject,
                                  "event_seq": event_seq, "payload": json.dumps({"claim_keys": sorted(set(claim_keys))}),
                                  "created_at": now})

    def _ingest_one(self, ctx: IngestContext, raw: dict, report: IngestReport) -> None:
        source = str(raw.get("source", "unknown")) if isinstance(raw, dict) else "unknown"
        # --- validate (schema)
        try:
            env = Envelope.model_validate(raw)
        except ValidationError as exc:
            fields = sorted({".".join(str(p) for p in e["loc"]) + ":" + e["type"] for e in exc.errors()})
            self._quarantine(ctx, source, "validate", "schema_invalid", "; ".join(fields), report)
            return
        # --- tenant / scope come from the authenticated context
        if env.tenant_id != ctx.tenant_id:
            self._quarantine(ctx, env.source, "validate", "tenant_mismatch",
                             "payload tenant does not match authenticated tenant", report)
            return
        if "*" not in ctx.allowed_sources and env.source not in ctx.allowed_sources:
            self._quarantine(ctx, env.source, "validate", "source_not_authorized", "source not in authorized scope", report)
            return
        now = self.clock.now()
        if env.observed_at > add_seconds(now, MAX_REJECT_SKEW_S):
            self._quarantine(ctx, env.source, "validate", "clock_skew_rejected", f"observed_at {env.observed_at} is far in the future", report)
            return
        if env.observed_at > add_seconds(now, MAX_FUTURE_SKEW_S):
            report.warnings.append(f"clock skew: {env.source}/{env.event_id} observed_at is ahead of server time")
        # --- redact
        try:
            if env.operation in ("claim", "retract"):
                allow: set[str] | None = CLAIM_ATTRIBUTE_ALLOWLIST
            else:
                allow = self.allowlists.get(env.native_kind)
            clean, counters = redact_attributes(env.native_kind, env.attributes, allow)
        except ForbiddenRecord as exc:
            self._quarantine(ctx, env.source, "redact", "forbidden_kind", str(exc), report)
            return
        for key, value in counters.items():
            report.redaction[key] += value
        env = env.model_copy(update={"attributes": clean})
        # --- normalize identity
        try:
            subject_id = env.subject_ref().resource_id(ctx.tenant_id)
        except IdentityError as exc:
            self._quarantine(ctx, env.source, "normalize", "identity_invalid", str(exc), report)
            return
        canonical = env.canonical_class or "UnmappedResource"
        if canonical not in known_classes():
            self._quarantine(ctx, env.source, "validate", "unknown_canonical_class", f"class {canonical!r} is not in the vocabulary", report)
            return
        if env.operation in ("claim", "retract"):
            problem = self._check_claim(env)
            if problem:
                self._quarantine(ctx, env.source, "validate", "claim_invalid", problem, report)
                return
        # --- reconcile (dedupe / conflict) and append, atomically
        content_hash = env.content_hash()
        with self.db.transaction():
            existing = self.db.one("SELECT seq, content_hash FROM events WHERE tenant_id = ? AND source = ? AND event_id = ?",
                                   (ctx.tenant_id, env.source, env.event_id))
            if existing:
                if existing["content_hash"] == content_hash:
                    report.duplicates += 1
                else:
                    self.db.insert("event_conflicts", {"tenant_id": ctx.tenant_id, "source": env.source, "event_id": env.event_id,
                                                       "first_hash": existing["content_hash"], "conflicting_hash": content_hash,
                                                       "received_at": now})
                    report.conflicts += 1
                    report.warnings.append(f"event id reused with different content: {env.source}/{env.event_id} (not applied)")
                return
            stored = env.model_dump(mode="json")
            stored["received_at"] = now
            seq = self.db.insert("events", {
                "tenant_id": ctx.tenant_id, "source": env.source, "event_id": env.event_id, "content_hash": content_hash,
                "operation": env.operation, "observed_at": env.observed_at, "received_at": now,
                "correlation_id": env.correlation_id, "causation_id": env.causation_id,
                "envelope": json.dumps(stored, sort_keys=True)}, pk="seq")
            keys = self._apply(ctx, env, subject_id, canonical, seq, now, report)
            self._outbox(ctx.tenant_id, subject_id, seq, keys, now)
            report.accepted += 1
            report.by_source[env.source] = report.by_source.get(env.source, 0) + 1
            if not keys:
                report.unchanged += 1

    @staticmethod
    def _check_claim(env: Envelope) -> str | None:
        attrs = env.attributes
        predicate = attrs.get("predicate")
        if not isinstance(predicate, str) or not predicate:
            return "claim without predicate"
        try:
            Ref.model_validate(attrs.get("object"))
            if attrs.get("fallback") is not None:
                Ref.model_validate(attrs["fallback"])
        except ValidationError:
            return "claim object/fallback is not a valid reference"
        if predicate == "dependsOn":
            if attrs.get("strength") not in ("hard", "soft", "optional", "unknown"):
                return "dependsOn claim needs strength hard|soft|optional|unknown"
            if env.effective_evidence_kind() == "observed" and attrs.get("strength") == "hard":
                return "an observation cannot by itself declare a hard dependency"
        confidence = attrs.get("confidence")
        if confidence is not None and not (isinstance(confidence, (int, float)) and 0 <= confidence <= 1):
            return "confidence outside [0, 1]"
        return None

    def _ensure_resource(self, ctx: IngestContext, env: Envelope, resource_id: str, canonical: str, seq: int):
        row = self.db.one("SELECT canonical_class FROM resources WHERE tenant_id = ? AND resource_id = ?", (ctx.tenant_id, resource_id))
        if row is None:
            ident = env.subject_ref()
            self.db.insert("resources", {"resource_id": resource_id, "tenant_id": ctx.tenant_id, "provider": ident.provider,
                                         "native_kind": env.native_kind, "canonical_class": canonical,
                                         "scope": env.source_scope, "origin": env.effective_origin(), "first_seq": seq})
            self.db.insert("native_ids", {"tenant_id": ctx.tenant_id, "resource_id": resource_id, "native_id": env.native_id})
        elif row["canonical_class"] == "UnmappedResource" and canonical != "UnmappedResource":
            self.db.execute("UPDATE resources SET canonical_class = ? WHERE tenant_id = ? AND resource_id = ?",
                            (canonical, ctx.tenant_id, resource_id))
        if canonical == "UnmappedResource":
            seen = self.db.scalar("SELECT seen FROM unmapped_kinds WHERE tenant_id = ? AND source = ? AND native_kind = ?",
                                  (ctx.tenant_id, env.source, env.native_kind))
            self.db.execute("DELETE FROM unmapped_kinds WHERE tenant_id = ? AND source = ? AND native_kind = ?",
                            (ctx.tenant_id, env.source, env.native_kind))
            self.db.insert("unmapped_kinds", {"tenant_id": ctx.tenant_id, "source": env.source, "native_kind": env.native_kind,
                                              "seen": (seen or 0) + 1, "last_seen_at": self.clock.now()})

    def _apply(self, ctx: IngestContext, env: Envelope, subject_id: str, canonical: str, seq: int, now: str,
               report: IngestReport) -> list[str]:
        tenant, kind, origin = ctx.tenant_id, env.effective_evidence_kind(), env.effective_origin()
        event_key = f"{env.source}/{env.event_id}"
        keys: list[str] = []
        if env.operation == "delete":
            keys = self.history.end(tenant, env.observed_at, now, subject_id=subject_id, source=env.source)
            report.tombstones += 1
            return keys
        if env.operation == "upsert":
            self._ensure_resource(ctx, env, subject_id, canonical, seq)
            base: dict[str, Any] = dict(tenant_id=tenant, subject_id=subject_id, valid_from=env.observed_at, valid_to=env.valid_to,
                        evidence_kind=kind, origin=origin, source=env.source)
            result = self.history.put(Claim(kind="group" if canonical in ("DependencyGroup", "RedundancyGroup") else "state",
                                            predicate="state", value={"class": canonical, **env.attributes}, **base),
                                      now, seq, event_key)
            if result.changed:
                keys.append(result.claim_key)
            # Links asserted by this source for this subject: replace the previous set of each predicate.
            by_predicate: dict[str, set[str]] = {}
            for link in env.links:
                target_id = link.target.resource_id(tenant)
                by_predicate.setdefault(link.predicate, set()).add(target_id)
                claim = Claim(kind="link", predicate=link.predicate, object_id=target_id,
                              **{**base, "evidence_kind": link.evidence_kind or kind})
                result = self.history.put(claim, now, seq, event_key)
                if result.changed:
                    keys.append(result.claim_key)
                self._note_unresolved(tenant, subject_id, link.predicate, target_id, report)
            # A link this source no longer reports for the subject ends at this observation.
            # (Reviewed claims are only ended by an explicit retract.)
            current = self.db.query(
                "SELECT DISTINCT claim_key, predicate, object_id FROM assertions WHERE tenant_id = ? AND subject_id = ? AND source = ? "
                "AND kind = 'link' AND recorded_to IS NULL AND valid_to IS NULL AND valid_from <= ?",
                (tenant, subject_id, env.source, env.observed_at))
            for row in current:
                if row["object_id"] not in by_predicate.get(row["predicate"], set()):
                    keys += self.history.end(tenant, env.observed_at, now, claim_key=row["claim_key"])
            return keys
        # claim / retract
        attrs = env.attributes
        predicate = attrs["predicate"]
        target = Ref.model_validate(attrs["object"])
        object_id = target.resource_id(tenant)
        value = {k: v for k, v in attrs.items() if k not in ("predicate", "object", "fallback", "confidence")}
        if attrs.get("fallback") is not None:
            value["fallback_id"] = Ref.model_validate(attrs["fallback"]).resource_id(tenant)
        claim = Claim(tenant_id=tenant, kind="dependency" if predicate == "dependsOn" else "relation",
                      subject_id=subject_id, predicate=predicate, object_id=object_id, value=value,
                      valid_from=env.observed_at, valid_to=env.valid_to, evidence_kind=kind, origin=origin,
                      source=env.source, confidence=attrs.get("confidence"),
                      discriminator="c:" + str(attrs.get("condition") or ""))
        if env.operation == "retract":
            ended = self.history.end(tenant, env.observed_at, now, claim_key=claim.claim_key)
            from ..graph.inference import retract_unsupported  # conclusions do not outlive their premises
            return ended + retract_unsupported(self.db, tenant, now)
        result = self.history.put(claim, now, seq, event_key)
        if result.changed:
            keys.append(result.claim_key)
            self._detect_conflict(tenant, claim, result.assertion_id, now)
        self._note_unresolved(tenant, subject_id, predicate, object_id, report)
        return keys

    def _note_unresolved(self, tenant: str, subject_id: str, predicate: str, target_id: str, report: IngestReport):
        if self.db.one("SELECT 1 AS x FROM resources WHERE tenant_id = ? AND resource_id = ?", (tenant, target_id)) is None:
            report.unresolved_targets.append({"subject": subject_id, "predicate": predicate, "target": target_id})

    def _detect_conflict(self, tenant: str, claim: Claim, assertion_id: str, now: str):
        """Contradiction = another SOURCE currently says something different about the same slot."""
        if claim.predicate in ("calls",):
            return
        if claim.kind == "dependency":
            others = self.db.query(
                "SELECT assertion_id, value, source FROM assertions WHERE tenant_id = ? AND subject_id = ? AND predicate = ? AND object_id = ? "
                "AND source <> ? AND recorded_to IS NULL AND (valid_to IS NULL OR valid_to > ?)",
                (tenant, claim.subject_id, claim.predicate, claim.object_id, claim.source, claim.valid_from))
            differing = [o for o in others if json.loads(o["value"]).get("strength") != claim.value.get("strength")
                         and json.loads(o["value"]).get("condition") == claim.value.get("condition")]
            reason = "dependency strength differs between sources"
        elif claim.predicate in ("ownedBy", "managedBy", "realizedBy"):
            others = self.db.query(
                "SELECT assertion_id, object_id, source FROM assertions WHERE tenant_id = ? AND subject_id = ? AND predicate = ? "
                "AND source <> ? AND recorded_to IS NULL AND (valid_to IS NULL OR valid_to > ?)",
                (tenant, claim.subject_id, claim.predicate, claim.source, claim.valid_from))
            differing = [o for o in others if o["object_id"] != claim.object_id]
            reason = f"{claim.predicate} differs between sources"
        else:
            return
        for other in differing:
            a, b = sorted([assertion_id, other["assertion_id"]])
            if self.db.one("SELECT 1 AS x FROM conflicts WHERE tenant_id = ? AND assertion_a = ? AND assertion_b = ?", (tenant, a, b)):
                continue
            self.db.insert("conflicts", {"tenant_id": tenant, "claim_key": claim.claim_key, "assertion_a": a, "assertion_b": b,
                                         "reason": reason, "detected_at": now, "resolution": None, "resolved_by": None,
                                         "resolved_at": None})

    # ------------------------------------------------------------------ identity decisions (aliases, merges, reversals)
    def record_identity_decision(self, ctx: IngestContext, *, decision: str, subject_id: str, rationale: str,
                                 other_id: str | None = None, alias_kind: str | None = None, alias: str | None = None,
                                 reverses: int | None = None, valid_from: str | None = None) -> int:
        if decision not in ("alias", "merge", "reverse"):
            raise ValueError("decision must be alias, merge or reverse")
        for rid in (subject_id, other_id):
            if rid and self.db.one("SELECT 1 AS x FROM resources WHERE tenant_id = ? AND resource_id = ?", (ctx.tenant_id, rid)) is None:
                raise ValueError("identity decisions can only reference resources of the authenticated tenant")
        if decision == "merge" and (not other_id or other_id == subject_id):
            raise ValueError("a merge needs two different resources: subject_id survives and absorbs other_id")
        if decision == "reverse":
            target = self.db.one("SELECT decision FROM identity_decisions WHERE tenant_id = ? AND id = ?", (ctx.tenant_id, reverses))
            if target is None or target["decision"] == "reverse":
                raise ValueError("a reversal must name an alias or merge decision of the authenticated tenant")
        now = self.clock.now()
        return self.db.insert("identity_decisions", {
            "tenant_id": ctx.tenant_id, "decision": decision, "subject_id": subject_id, "other_id": other_id,
            "alias_kind": alias_kind, "alias_hash": opaque_id("al", ctx.tenant_id, alias_kind or "", alias) if alias else None,
            "reverses": reverses, "rationale": rationale, "actor": ctx.actor, "valid_from": valid_from or now,
            "recorded_at": now}, pk="id")
