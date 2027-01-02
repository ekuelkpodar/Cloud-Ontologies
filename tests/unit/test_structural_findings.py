"""Stored structural findings: one row per finding, suppression that always expires, triage with a reason."""
import pytest

from aci.graph import anomaly, findings, sparse
from aci.store.db import open_database
from tests.conftest import T


def comparison(tenant="t", extra=()):
    names = ["web", "api", "db", "role"]
    base = sparse.from_edges(4, [(0, 1, "dependsOn")], classes=["Service", "Service", "Database", "Role"], ids=names, tenant_id=tenant)
    return anomaly.compare(base, sparse.edit(base, add_edges=[(1, 0, "dependsOn"), (3, 2, "canAccess"), *extra]), spectral_checks=False)


@pytest.fixture
def db():
    return open_database(":memory:")


def test_a_repeat_updates_the_row_and_a_resolved_finding_that_returns_is_reopened(db):
    result = comparison()
    first = findings.record(db, "t", result, T("10:00"))
    assert first["new"] == len(result["findings"]) >= 2 and first["repeated"] == 0
    again = findings.record(db, "t", result, T("11:00"))
    assert again["new"] == 0 and again["repeated"] == first["new"]
    rows = findings.listing(db, "t", T("11:00"))
    assert len(rows) == first["new"] and all(r["occurrences"] == 2 and r["first_seen"] < r["last_seen"] and r["state"] == "open" for r in rows)
    assert [r["severity"] for r in rows] == sorted((r["severity"] for r in rows), key=["high", "medium", "low"].index)
    loop = next(r for r in rows if r["detector"] == "dependency_cycle")
    assert loop["finding"]["authorizes_change"] is False
    done = findings.triage(db, "t", loop["finding_id"], state="resolved", actor="ana", now=T("11:05"), feedback="useful")
    assert done["state"] == "resolved" and done["triaged_by"] == "ana" and done["feedback"] == "useful"
    assert findings.record(db, "t", result, T("12:00"))["reopened"] == 1
    assert findings.get(db, "t", loop["finding_id"], T("12:00"))["state"] == "open"
    with pytest.raises(findings.Refused, match="own tenant"):
        findings.record(db, "someone-else", result, T("12:00"))
    assert findings.listing(db, "someone-else", T("12:00")) == [] and findings.get(db, "someone-else", loop["finding_id"], T("12:00")) is None


def test_triage_needs_a_reason_to_dismiss_and_a_dismissed_finding_stays_dismissed(db):
    result = comparison()
    findings.record(db, "t", result, T("10:00"))
    grant = next(r for r in findings.listing(db, "t", T("10:00")) if r["detector"] == "privilege_relationship")
    with pytest.raises(findings.Refused, match="note"):
        findings.triage(db, "t", grant["finding_id"], state="dismissed", actor="ana", now=T("10:01"))
    findings.triage(db, "t", grant["finding_id"], state="dismissed", actor="ana", now=T("10:01"), note="rotation, ticket checked", feedback="not_useful")
    with pytest.raises(findings.Refused, match="cannot become"):
        findings.triage(db, "t", grant["finding_id"], state="resolved", actor="ana", now=T("10:02"))
    findings.record(db, "t", result, T("11:00"))
    kept = findings.get(db, "t", grant["finding_id"], T("11:00"))
    assert kept["state"] == "dismissed" and kept["occurrences"] == 2 and kept["note"] == "rotation, ticket checked"
    assert findings.triage(db, "other", grant["finding_id"], state="open", actor="x", now=T("11:00")) is None
    summary = findings.feedback_summary(db, "t")
    assert summary["detectors"]["privilege_relationship"] == {"findings": 1, "useful": 0, "not_useful": 1, "dismissed": 1, "useful_share_of_rated": 0.0, "rated": 1,
                                                                    "useful_interval_95": [0.0, 0.793451], "enough_to_read": False}   # one rating: the interval is most of the range
    assert "not a measured precision" in summary["note"] and findings.feedback_summary(db, "other")["detectors"] == {}


def test_a_suppression_hides_until_it_expires_and_cannot_be_open_ended_or_total(db):
    result = comparison()
    findings.record(db, "t", result, T("10:00"))
    total = len(findings.listing(db, "t", T("10:00")))
    made = findings.suppress(db, "t", detector="privilege_relationship", subject="*", reason="role migration this week", actor="ana", now=T("10:00"), expires_at=T("12:00"))
    assert made["active"] and made["expires_at"].startswith("2026-01-01T12:00:00")
    assert len(findings.listing(db, "t", T("10:30"))) == total - 1
    hidden = [r for r in findings.listing(db, "t", T("10:30"), include_suppressed=True) if r["suppressed_by"]]
    assert len(hidden) == 1 and hidden[0]["suppressed_by"]["reason"] == "role migration this week"
    assert findings.record(db, "t", result, T("10:30"))["suppressed"] == 1                       # still counted and stored
    assert len(findings.listing(db, "t", T("12:00"))) == total                                   # back when it expires
    assert [s["active"] for s in findings.suppressions(db, "t", T("12:00"))] == [False]
    assert len(findings.listing(db, "other", T("10:30"))) == 0 and findings.suppressions(db, "other", T("10:30")) == []
    for bad, match in (({"detector": "*", "subject": "*"}, "everything"), ({"detector": "made_up"}, "unknown detector"), ({"reason": "  "}, "reason"),
                       ({"expires_at": T("09:00")}, "future"), ({"expires_at": "2027-06-01T00:00:00Z"}, "90 days")):
        args = {"detector": "new_dependency", "subject": "*", "reason": "r", "actor": "ana", "now": T("10:00"), "expires_at": T("12:00")} | bad
        with pytest.raises(findings.Refused, match=match):
            findings.suppress(db, "t", **args)


def test_a_class_new_to_the_tenant_is_one_finding_not_one_per_relationship_type():
    base = sparse.from_edges(3, [(0, 1, "dependsOn")], classes=["Service", "Service", "Database"], ids=["web", "api", "db"], tenant_id="t")
    after = sparse.edit(base, add_nodes=["Charge"], add_edges=[(3, 0, "attributedTo"), (3, 2, "attributedTo")])
    found = [f for f in anomaly.compare(base, after, spectral_checks=False)["findings"] if f["detector"] == "unexpected_relationship_type"]
    assert len(found) == 1 and found[0]["subject"] == "class|Charge" and found[0]["severity"] == "low" and found[0]["evidence_count"] == 2
