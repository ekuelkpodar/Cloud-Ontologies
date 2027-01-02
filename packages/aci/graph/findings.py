"""Stored structural findings: deduplication across scans, suppression with an expiry, triage and analyst feedback.

A finding is identified by tenant, detector and subject. Seeing it again updates the same row. A suppression hides
matching findings from the default listing until it expires; it never deletes them and never lasts for ever.
Triage records who decided what and why. Nothing here changes infrastructure or authorizes a change.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from ucio.temporal import norm_ts, parse_ts

from ..stats import wilson
from ..store.db import Database
from . import anomaly

STATES = ("open", "acknowledged", "dismissed", "resolved")
MOVES = {"open": {"acknowledged", "dismissed", "resolved"}, "acknowledged": {"open", "dismissed", "resolved"},
         "dismissed": {"open"}, "resolved": {"open"}}
FEEDBACK = ("useful", "not_useful")
MIN_RATED_TO_READ = 20          # below this many rated findings a share is shown but marked too few to read
MAX_SUPPRESSION_DAYS = 90


class Refused(ValueError):
    """The request is understood and not allowed."""


def _active_suppressions(db: Database, tenant: str, now: str) -> list[dict]:
    return db.query("SELECT * FROM structural_suppressions WHERE tenant_id = ? AND expires_at > ? ORDER BY created_at, suppression_id", (tenant, norm_ts(now)))


def _suppressed_by(suppressions: list[dict], detector: str, subject: str) -> dict | None:
    for s in suppressions:
        if s["detector"] in ("*", detector) and s["subject"] in ("*", subject):
            return {"suppression_id": s["suppression_id"], "expires_at": s["expires_at"], "reason": s["reason"]}
    return None


def _row(row: dict, suppressions: list[dict]) -> dict:
    out = {k: row[k] for k in ("finding_id", "detector", "subject", "severity", "confidence", "state", "first_seen", "last_seen", "occurrences", "feedback",
                               "triaged_by", "triaged_at", "note")}
    return out | {"finding": json.loads(row["document"]), "suppressed_by": _suppressed_by(suppressions, row["detector"], row["subject"])}


def record(db: Database, tenant: str, result: dict, now: str) -> dict:
    """Store the findings of one comparison. A finding seen before is updated, not added; a resolved one that comes
    back is reopened; a dismissed one stays dismissed and its count goes up."""
    if result["tenant"] != tenant:
        raise Refused("a comparison is stored for its own tenant only")
    now = norm_ts(now)
    suppressions = _active_suppressions(db, tenant, now)
    new = repeated = reopened = suppressed = 0
    ids = []
    with db.transaction():
        for f in result["findings"]:
            ids.append(f["finding_id"])
            suppressed += _suppressed_by(suppressions, f["detector"], f["subject"]) is not None
            document = json.dumps(f, sort_keys=True)
            known = db.one("SELECT state FROM structural_findings WHERE tenant_id = ? AND finding_id = ?", (tenant, f["finding_id"]))
            if known is None:
                new += 1
                db.insert("structural_findings", {"tenant_id": tenant, "finding_id": f["finding_id"], "detector": f["detector"], "subject": f["subject"],
                                                  "severity": f["severity"], "confidence": f["confidence"], "state": "open", "first_seen": now, "last_seen": now,
                                                  "occurrences": 1, "document": document})
            else:
                repeated += 1
                state = "open" if known["state"] == "resolved" else known["state"]
                reopened += known["state"] == "resolved"
                db.execute("UPDATE structural_findings SET last_seen = ?, occurrences = occurrences + 1, document = ?, severity = ?, confidence = ?, state = ? "
                           "WHERE tenant_id = ? AND finding_id = ?", (now, document, f["severity"], f["confidence"], state, tenant, f["finding_id"]))
    return {"new": new, "repeated": repeated, "reopened": reopened, "suppressed": suppressed, "finding_ids": ids}


def listing(db: Database, tenant: str, now: str, *, state: str | None = None, detector: str | None = None, include_suppressed: bool = False) -> list[dict]:
    order = "CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, last_seen DESC, finding_id"
    rows = db.query(f"SELECT * FROM structural_findings WHERE tenant_id = ? ORDER BY {order}", (tenant,))
    suppressions = _active_suppressions(db, tenant, now)
    out = [_row(r, suppressions) for r in rows if (state is None or r["state"] == state) and (detector is None or r["detector"] == detector)]
    return out if include_suppressed else [r for r in out if r["suppressed_by"] is None]


def get(db: Database, tenant: str, finding_id: str, now: str) -> dict | None:
    row = db.one("SELECT * FROM structural_findings WHERE tenant_id = ? AND finding_id = ?", (tenant, finding_id))
    return None if row is None else _row(row, _active_suppressions(db, tenant, now))


def triage(db: Database, tenant: str, finding_id: str, *, state: str, actor: str, now: str, note: str | None = None, feedback: str | None = None) -> dict | None:
    """Move a finding to another state and record who did it. Dismissing needs a note saying why."""
    if state not in STATES or (feedback is not None and feedback not in FEEDBACK):
        raise Refused("unknown state or feedback")
    with db.transaction():
        row = db.one("SELECT state FROM structural_findings WHERE tenant_id = ? AND finding_id = ?", (tenant, finding_id))
        if row is None:
            return None
        if state != row["state"] and state not in MOVES[row["state"]]:
            raise Refused(f"a finding that is {row['state']} cannot become {state}")
        if state == "dismissed" and row["state"] != "dismissed" and not (note or "").strip():
            raise Refused("dismissing a finding needs a note saying why")
        db.execute("UPDATE structural_findings SET state = ?, triaged_by = ?, triaged_at = ?, note = COALESCE(?, note), feedback = COALESCE(?, feedback) "
                   "WHERE tenant_id = ? AND finding_id = ?", (state, actor, norm_ts(now), note, feedback, tenant, finding_id))
    return get(db, tenant, finding_id, now)


def suppress(db: Database, tenant: str, *, detector: str, subject: str, reason: str, actor: str, now: str, expires_at: str) -> dict:
    """Hide matching findings from the default listing until `expires_at`. Everything may not be suppressed at once."""
    if detector != "*" and detector not in anomaly.DETECTORS:
        raise Refused("unknown detector")
    if detector == "*" and subject == "*":
        raise Refused("a suppression names a detector or a subject; suppressing everything is not offered")
    if not reason.strip():
        raise Refused("a suppression needs a reason")
    now, expires_at = norm_ts(now), norm_ts(expires_at)
    if not now < expires_at <= norm_ts((parse_ts(now) + timedelta(days=MAX_SUPPRESSION_DAYS)).isoformat()):
        raise Refused(f"a suppression expires in the future, at most {MAX_SUPPRESSION_DAYS} days from now")
    row = {"tenant_id": tenant, "suppression_id": hashlib.sha256(f"{tenant}\x1f{detector}\x1f{subject}\x1f{now}".encode()).hexdigest()[:16],
           "detector": detector, "subject": subject, "reason": reason.strip(), "created_by": actor, "created_at": now, "expires_at": expires_at}
    db.insert("structural_suppressions", row)
    return {k: v for k, v in row.items() if k != "tenant_id"} | {"active": True}


def suppressions(db: Database, tenant: str, now: str) -> list[dict]:
    rows = db.query("SELECT * FROM structural_suppressions WHERE tenant_id = ? ORDER BY created_at DESC, suppression_id", (tenant,))
    return [{k: v for k, v in r.items() if k != "tenant_id"} | {"active": r["expires_at"] > norm_ts(now)} for r in rows]


def feedback_summary(db: Database, tenant: str) -> dict:
    """What analysts said about each detector's findings. This is opinion recorded at triage, not ground truth."""
    rows = db.query("SELECT detector, feedback, state, COUNT(*) AS n FROM structural_findings WHERE tenant_id = ? GROUP BY detector, feedback, state", (tenant,))
    per: dict[str, dict] = {}
    for r in rows:
        d = per.setdefault(r["detector"], {"findings": 0, "useful": 0, "not_useful": 0, "dismissed": 0})
        d["findings"] += r["n"]
        if r["feedback"] in FEEDBACK:
            d[r["feedback"]] += r["n"]
        if r["state"] == "dismissed":
            d["dismissed"] += r["n"]
    for d in per.values():
        rated = d["useful"] + d["not_useful"]
        d["rated"] = rated
        d["useful_share_of_rated"] = d["useful"] / rated if rated else None
        d["useful_interval_95"] = wilson(d["useful"], rated) if rated else None
        d["enough_to_read"] = rated >= MIN_RATED_TO_READ
    return {"detectors": per, "min_rated_to_read": MIN_RATED_TO_READ, "tunes_thresholds": False,
            "note": "Analyst feedback recorded at triage. It is not a measured precision: only rated findings count, a person chose which to rate, and the "
                    "interval treats ratings as independent, which findings from one change are not. No threshold is changed from it."}
