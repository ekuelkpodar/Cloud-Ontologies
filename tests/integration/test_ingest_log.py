"""The durable ingestion log: what is promised in aci/ingestion/bus.py, and nothing more."""
import pytest

from aci.graph.view import GraphView
from aci.ingestion.bus import Backpressure, IngestLog, Refused, materialize
from aci.ingestion.loader import FixtureLoader
from aci.store.db import open_database
from tests.conftest import A, B, T


def pod(uid, at, tenant=A, operation="upsert", **attributes):
    return {"schema_version": "1.0.0", "event_id": f"log:{uid}:{operation}:{at}", "tenant_id": tenant, "source": "fixture.kubernetes",
            "source_scope": "cluster-log", "observed_at": at, "operation": operation, "native_kind": "v1/Pod", "native_id": uid,
            "identity": {"provider": "kubernetes", "scope": "cluster-log"}, "canonical_class": "Pod", "evidence_kind": "observed",
            "attributes": {} if operation == "delete" else {"name": uid, "namespace": "batch", "ready": True} | attributes, "links": [],
            "mapping_version": "test"}


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'log.sqlite'}"
    loader = FixtureLoader(open_database(url))
    loader.clock.set(T("12:00"))
    return url, loader, IngestLog(loader.db, loader.clock)


def counts(db):
    return (db.scalar("SELECT COUNT(*) FROM events"), db.scalar("SELECT COUNT(*) FROM assertions"), db.scalar("SELECT COUNT(*) FROM resources"))


def test_published_records_are_applied_once_and_a_repeat_is_not_a_second_record(store):
    _, loader, log = store
    first = [log.publish(A, pod(f"p{i}", T("11:00"))) for i in range(5)]
    assert [added for _, added in first] == [True] * 5 and [seq for seq, _ in first] == sorted(seq for seq, _ in first)
    assert log.publish(A, pod("p0", T("11:00"))) == (first[0][0], False)                     # same event id: the first record's number
    assert log.health("materializer")["waiting"] == 5
    report = materialize(log, loader.pipeline)
    assert (report.received, report.accepted, report.quarantined) == (5, 5, 0) and log.health("materializer")["waiting"] == 0
    before = counts(loader.db)
    assert materialize(log, loader.pipeline).received == 0 and counts(loader.db) == before   # nothing waiting: nothing happens


def test_a_stop_between_applying_and_acknowledging_neither_loses_nor_repeats_a_record(store):
    url, loader, log = store
    for i in range(4):
        log.publish(A, pod(f"p{i}", T("11:00")))

    class Killed(BaseException):                                                             # not an Exception: nothing may catch and record it
        pass

    def die_on_third(record):
        if record.payload["native_id"] == "p2":
            raise Killed()
    with pytest.raises(Killed):
        materialize(log, loader.pipeline, before_ack=die_on_third)
    assert log.offset("materializer") == 2 and loader.db.scalar("SELECT COUNT(*) FROM events") == 2      # p2 was rolled back with its ack
    loader.db.close()

    again = FixtureLoader(open_database(url))                                                # a new process on the same store
    again.clock.set(T("12:05"))
    resumed = IngestLog(again.db, again.clock)
    assert resumed.offset("materializer") == 2 and resumed.health("materializer")["waiting"] == 2
    report = materialize(resumed, again.pipeline)
    assert (report.accepted, report.duplicates) == (2, 0)
    assert again.db.scalar("SELECT COUNT(*) FROM events") == 4 and len({r["event_id"] for r in again.db.query("SELECT event_id FROM events")}) == 4


def test_a_replay_materializes_nothing_twice(store):
    _, loader, log = store
    for i in range(6):
        log.publish(A, pod(f"p{i}", T("11:00")))
    materialize(log, loader.pipeline)
    before = counts(loader.db)
    log.rewind("materializer", 0)
    report = materialize(log, loader.pipeline)
    assert (report.received, report.accepted, report.duplicates) == (6, 0, 6) and counts(loader.db) == before


def test_a_late_record_is_applied_late_with_its_own_event_time(store):
    _, loader, log = store
    log.publish(A, pod("p", T("11:30"), ready=False))                                        # arrives first, happened second
    log.publish(A, pod("p", T("11:10"), ready=True))                                         # arrives second, happened first
    assert [r.event_time for r in log.poll("materializer")] == [T("11:30"), T("11:10")]      # arrival order, event times kept
    assert materialize(log, loader.pipeline).accepted == 2

    def ready(at):
        view = GraphView(loader.db, A, T(at), T("12:00"))
        return next(n for n in view.nodes.values() if n.attrs.get("name") == "p").attrs["ready"]
    assert ready("11:20") is True and ready("11:40") is False                                # history is by event time, not by arrival


def test_a_full_log_tells_the_producer_and_accepts_again_once_the_consumer_catches_up(store):
    _, loader, _ = store
    log = IngestLog(loader.db, loader.clock, max_backlog=3)
    for i in range(3):
        log.publish(A, pod(f"p{i}", T("11:00")))
    assert log.health("materializer")["accepting"] is False
    with pytest.raises(Backpressure):
        log.publish(A, pod("p3", T("11:00")))
    assert log.publish(A, pod("p0", T("11:00")))[1] is False                                 # a repeat is still answered while full
    assert loader.db.scalar("SELECT COUNT(*) FROM ingest_log") == 3                          # the refused record was not kept anywhere
    materialize(log, loader.pipeline, limit=2)
    assert log.publish(A, pod("p3", T("11:00")))[1] is True
    slow = IngestLog(loader.db, loader.clock, max_backlog=3, consumers=("materializer", "exporter"))
    materialize(slow, loader.pipeline)
    assert slow.backlog() == 4 and slow.health("materializer")["accepting"] is False         # bounded by the slowest consumer, not the fastest


def test_a_record_that_keeps_failing_is_set_aside_with_its_reason_and_the_rest_goes_on(store):
    _, loader, log = store
    for i in range(3):
        log.publish(A, pod(f"p{i}", T("11:00")))
    real = loader.pipeline.ingest

    def flaky(ctx, envelopes):
        if envelopes[0]["native_id"] == "p1":
            raise RuntimeError("downstream unavailable")
        return real(ctx, envelopes)
    loader.pipeline.ingest = flaky
    first = materialize(log, loader.pipeline)
    assert first.accepted == 1 and log.offset("materializer") == 1                           # stops at the failing record: order is kept
    assert log.health("materializer")["retrying"] == 1
    materialize(log, loader.pipeline)
    third = materialize(log, loader.pipeline)                                                # third attempt: set aside, then p2 is applied
    assert third.accepted == 1 and third.quarantine_reasons == {"set_aside_after_retries": 1}
    aside = log.set_aside("materializer", A)
    assert [(row["event_id"], row["attempts"]) for row in aside] == [(pod("p1", T("11:00"))["event_id"], 3)] and "downstream unavailable" in aside[0]["reason"]
    assert log.set_aside("materializer", B) == [] and log.health("materializer", B)["set_aside"] == 0     # another tenant sees none of it
    loader.pipeline.ingest = real
    log.rewind("materializer", 1)                                                            # the cause is fixed: replay from there
    assert materialize(log, loader.pipeline).accepted == 1 and log.set_aside("materializer", A) == []
    assert loader.db.scalar("SELECT COUNT(*) FROM events") == 3


def test_an_invalid_envelope_is_quarantined_by_the_pipeline_and_does_not_block_the_log(store):
    _, loader, log = store
    log.publish(A, pod("p0", T("11:00")) | {"operation": "overwrite"})
    log.publish(A, pod("p1", T("11:00")))
    report = materialize(log, loader.pipeline)
    assert (report.accepted, report.quarantined) == (1, 1) and report.quarantine_reasons == {"schema_invalid": 1}
    assert log.health("materializer")["waiting"] == 0 and log.health("materializer")["set_aside"] == 0


def test_the_log_is_tenant_scoped_and_refuses_what_it_cannot_carry(store):
    _, loader, log = store
    with pytest.raises(Refused, match="another tenant"):
        log.publish(A, pod("p", T("11:00"), tenant=B))
    for bad in ("text", {"event_id": "e"}, pod("p", T("11:00")) | {"event_id": ""}, pod("p", T("11:00")) | {"source": 7}):
        with pytest.raises(Refused):
            log.publish(A, bad)
    with pytest.raises(Refused, match="classification"):
        log.publish(A, pod("p", T("11:00")), classification="secrets")
    with pytest.raises(Refused, match="at most"):
        log.publish(A, pod("p", T("11:00"), blob="x" * 300_000))
    assert loader.db.scalar("SELECT COUNT(*) FROM ingest_log") == 0
    log.publish(A, pod("same", T("11:00")))
    assert log.publish(B, pod("same", T("11:00"), tenant=B))[1] is True                      # the same event id in two tenants is two records
    log.publish(B, pod("other", T("11:00"), tenant=B), classification="telemetry")
    assert (log.health("materializer", A)["waiting"], log.health("materializer", B)["waiting"]) == (1, 2)
    materialize(log, loader.pipeline)
    assert {n.attrs.get("name") for n in GraphView(loader.db, A, T("11:30"), T("12:00")).nodes.values()} == {"same"}
    with pytest.raises(KeyError):
        log.health("nobody")


def test_trimming_keeps_what_a_consumer_still_needs(store):
    _, loader, _ = store
    log = IngestLog(loader.db, loader.clock, consumers=("materializer", "exporter"))
    for i in range(5):
        log.publish(A, pod(f"p{i}", T("11:00")))
    materialize(log, loader.pipeline)
    assert log.trim() == 0                                                                   # the exporter has read nothing yet
    log.ack("exporter", 3)
    assert log.trim(keep_last=1) == 2 and [r.seq for r in log.poll("exporter")] == [4, 5]
    assert log.trim() == 1 and loader.db.scalar("SELECT MIN(seq) FROM ingest_log") == 4
    log.ack("exporter", 2)                                                                   # an acknowledgement never moves an offset back
    assert log.offset("exporter") == 3


def test_offboarding_a_tenant_removes_its_log_records_and_leaves_the_other_tenant_waiting(store):
    from aci.store.offboard import offboard_tenant
    _, loader, log = store
    log.publish(A, pod("a", T("11:00")))
    log.publish(B, pod("b", T("11:00"), tenant=B))
    out = offboard_tenant(loader.db, A)
    assert out["removed"]["ingest_log"] == 1 and out["remaining_total"] == 0
    assert (log.health("materializer", A)["waiting"], log.health("materializer", B)["waiting"]) == (0, 1)
    assert materialize(log, loader.pipeline).accepted == 1
