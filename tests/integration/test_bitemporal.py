"""Bitemporal reconstruction (brief M2): golden late-owner replay, end-of-interval, replay, deletion."""

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from aci.graph.view import GraphView
from aci.store.db import open_database
from aci.store.history import Claim, History
from tests.conftest import A, T


def owner(demo, ids, valid, known):
    return GraphView(demo.db, A, T(valid), T(known)).owner(ids.booking)


def test_golden_late_owner_correction(demo, ids):
    # old owner recorded at 09:00; correction received 10:30, effective 10:00
    assert owner(demo, ids, "10:15", "10:20")["label"] == "team-dispatch-platform"   # what we believed then
    assert owner(demo, ids, "10:15", "10:35")["label"] == "team-booking-core"        # what we know now
    assert owner(demo, ids, "09:30", "10:35")["label"] == "team-dispatch-platform"   # earlier validity survives the correction
    assert owner(demo, ids, "08:30", "10:35")["status"] == "unknown"                 # before any record: unknown, not unassigned


def test_correction_boundary_is_half_open(demo, ids):
    assert owner(demo, ids, "09:59", "10:35")["label"] == "team-dispatch-platform"
    assert owner(demo, ids, "10:00", "10:35")["label"] == "team-booking-core"   # [valid_from, valid_to)
    # knowledge boundary: the correction is known from 10:30:00 inclusive
    assert owner(demo, ids, "10:15", "10:29")["label"] == "team-dispatch-platform"
    assert owner(demo, ids, "10:15", "10:30")["label"] == "team-booking-core"


def test_superseded_version_is_kept_not_overwritten(demo, ids):
    rows = [r for r in History(demo.db).subject_history(A, ids.booking) if r["predicate"] == "ownedBy"]
    closed = [r for r in rows if r["recorded_to"] is not None]
    assert len(closed) == 1 and closed[0]["valid_to"] is None  # the belief "old owner, open-ended" is preserved as history
    assert closed[0]["recorded_to"] == "2026-01-01T10:30:00.000000Z"
    assert len([r for r in rows if r["recorded_to"] is None]) == 2  # trimmed old owner + new owner


def test_owner_states_unknown_vs_explicitly_unassigned(demo, ids):
    view = GraphView(demo.db, A, T("10:40"))
    assert view.owner(ids.cat("Microservice", "analytics"))["status"] == "unknown"
    assert view.owner(ids.cat("Microservice", "rate-reader"))["status"] == "explicitly-unassigned"
    assert view.owner(ids.orders)["label"] == "team-data"


def _dump(db):
    return {t: db.query(f"SELECT * FROM {t} ORDER BY 1, 2, 3") for t in ("assertions", "resources", "conflicts", "projection_edges", "metric_points")}


def test_replaying_every_fixture_changes_nothing(loader):
    first = loader.run()
    before, counts = _dump(loader.db), History(loader.db).counts(A)
    digest = loader.projector.digest()
    second = loader.run()
    assert History(loader.db).counts(A) == counts
    assert _dump(loader.db) == before and loader.projector.digest() == digest
    accepted = sum(s.get("report", {}).get("accepted", 0) for s in second["steps"])
    duplicates = sum(s.get("report", {}).get("duplicates", 0) for s in second["steps"])
    assert accepted == 0 and duplicates == sum(s.get("report", {}).get("accepted", 0) for s in first["steps"])
    assert second["inference"][A]["candidates_created"] == 0


def test_deletion_by_complete_scan_keeps_earlier_validity(demo, ids):
    def present(valid, known):
        node = GraphView(demo.db, A, T(valid), T(known)).nodes.get(ids.batch_old)
        return bool(node and node.present)
    assert present("09:00", "10:40")          # it existed then, and we still say so
    assert not present("09:35", "10:40")      # gone after the 09:30 observation
    assert present("09:31", "09:31")          # the scan was only recorded at 09:32: at 09:31 we still believed it existed
    assert not present("09:31", "10:40")
    step = next(s for s in demo.result["steps"] if s["file"].endswith("followup.json"))
    assert step["tombstoned"] == 1
    bastion = GraphView(demo.db, A, T("10:40")).nodes[ids.bastion]
    assert bastion.present


def test_interval_end_and_out_of_order_arrival():
    db = open_database()
    h = History(db)
    base = dict(tenant_id="t", kind="state", subject_id="r1", predicate="state", evidence_kind="observed", origin="synthetic", source="s")
    h.put(Claim(value={"v": 2}, valid_from=T("10:00"), **base), T("10:01"), 1, "e2")
    h.put(Claim(value={"v": 1}, valid_from=T("09:00"), **base), T("10:05"), 2, "e1")  # late, older observation
    value = lambda valid, known: [r["value"]["v"] for r in h.as_of("t", T(valid), T(known))]  # noqa: E731
    assert value("09:30", "10:06") == [1] and value("10:30", "10:06") == [2]  # late data did not overwrite newer knowledge
    assert value("09:30", "10:02") == []                                      # and was not known before it arrived
    h.end("t", T("11:00"), T("11:01"), subject_id="r1")
    assert value("10:59", "11:02") == [2] and value("11:00", "11:02") == []   # end of interval is exclusive
    assert value("11:30", "11:00") == [2]                                     # before the tombstone was recorded


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.integers(0, 50), st.integers(0, 3)), min_size=1, max_size=12))
def test_history_invariants(writes):
    """For any write order: one answer per (valid, known) point, and past answers never change."""
    db = open_database()
    h = History(db)
    ts = lambda m: f"2026-01-01T{10 + m // 60:02d}:{m % 60:02d}:00Z"  # noqa: E731
    base = dict(tenant_id="t", kind="relation", subject_id="r1", predicate="ownedBy", evidence_kind="declared", origin="synthetic", source="s")
    snapshots = []
    for i, (valid_minute, owner_n) in enumerate(writes):
        known = ts(60 + i)
        h.put(Claim(object_id=f"team{owner_n}", valid_from=ts(valid_minute), **base), known, i, f"e{i}")
        probe = {m: [r["object_id"] for r in h.as_of("t", ts(m), known)] for m in range(0, 52, 3)}
        assert all(len(v) <= 1 for v in probe.values())
        snapshots.append((known, probe))
    for known, probe in snapshots:  # every earlier belief is still reproducible
        assert {m: [r["object_id"] for r in h.as_of("t", ts(m), known)] for m in probe} == probe
    rows = db.query("SELECT valid_from, valid_to FROM assertions WHERE recorded_to IS NULL ORDER BY valid_from")
    for a, b in zip(rows, rows[1:], strict=False):
        assert a["valid_to"] is not None and a["valid_to"] <= b["valid_from"]  # current rows never overlap


def test_no_secret_material_is_stored(demo):
    blob = json.dumps({t: demo.db.query(f"SELECT * FROM {t}") for t in ("events", "assertions", "quarantine", "resources")})
    for needle in ("hunter2", "must-be-dropped", "synthetic-token", "must-never-be-stored", "IyEvYmluL2Jhc2g",
                   "c3ludGhldGljLW11c3QtbmV2ZXItYmUtc3RvcmVk", "startup-script", "clusterCaCertificate", "masterUsername", "adminPassword"):
        assert needle not in blob, needle
    report = demo.result["steps"][0]["report"]
    assert report["redaction"]["not_allowlisted"] == 0  # mappers only emit allowlisted fields
