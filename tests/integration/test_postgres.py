"""PostgreSQL integration profile. Runs only when ACI_TEST_POSTGRES_URL is set
(`scripts/pg-local.sh start` prints one for a throwaway local server). Skipped otherwise — never faked."""

import json
import os

import pytest

from aci.graph.view import GraphView
from aci.ingestion.loader import FixtureLoader
from aci.store.db import open_database
from aci.store.history import History
from tests.conftest import A, B, Ids, T
from tests.integration import test_governance as tg
from tests.integration import test_identity_merge as tm
from tests.integration import test_scenarios as ts

URL = os.environ.get("ACI_TEST_POSTGRES_URL")
pytestmark = [pytest.mark.postgres, pytest.mark.skipif(not URL, reason="ACI_TEST_POSTGRES_URL not set")]


@pytest.fixture()
def pg():
    db = open_database(URL)
    tables = [r["tablename"] for r in db.query("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
    with db.transaction():
        for table in tables:
            if table != "schema_migrations":
                db.execute(f'TRUNCATE "{table}" RESTART IDENTITY')
    yield db
    db.close()


def test_same_golden_replay_and_idempotency_on_postgresql(pg):
    loader = FixtureLoader(pg)
    loader.run()
    ids = Ids()
    assert GraphView(pg, A, T("10:15"), T("10:20")).owner(ids.booking)["label"] == "team-dispatch-platform"
    assert GraphView(pg, A, T("10:15"), T("10:35")).owner(ids.booking)["label"] == "team-booking-core"
    counts, digest = History(pg).counts(A), loader.projector.digest()
    loader.run()
    assert History(pg).counts(A) == counts and loader.projector.digest() == digest
    assert loader.projector.verify()["consistent"]


def test_sqlite_and_postgresql_produce_the_same_graph(pg):
    FixtureLoader(pg).run()
    lite = open_database()
    FixtureLoader(lite).run()
    a, b = GraphView(pg, A, T("10:40")).as_dict(), GraphView(lite, A, T("10:40")).as_dict()
    assert a == b


def test_a_failed_transaction_leaves_no_partial_event(pg):
    with pytest.raises(RuntimeError), pg.transaction():
        pg.insert("outbox", {"tenant_id": "t", "topic": "x", "subject": "s", "event_seq": 1, "payload": "{}", "created_at": T("10:00")})
        raise RuntimeError("boom")
    assert pg.scalar("SELECT COUNT(*) FROM outbox") == 0


# ------------------------------------------------------------- the SQLite suites again, on PostgreSQL
def _single_arg_tests(module, arg):
    import inspect
    return sorted(name for name, fn in vars(module).items()
                  if name.startswith("test_") and inspect.isfunction(fn) and list(inspect.signature(fn).parameters) == [arg])


@pytest.mark.parametrize("name", _single_arg_tests(tg, "w"))
def test_governance_suite_on_postgresql(pg, name):
    getattr(tg, name)(tg.World(db=pg))


@pytest.mark.parametrize("name", _single_arg_tests(ts, "world"))
def test_scenario_suite_on_postgresql(pg, name):
    FixtureLoader(pg).run()
    snap = ts.service.create_snapshot(pg, A, name="before-burst", as_of=ts.NOW, known_at=ts.NOW, now=ts.NOW)
    getattr(ts, name)((pg, snap))


@pytest.mark.parametrize("name", _single_arg_tests(tm, "world"))
def test_identity_merge_suite_on_postgresql(pg, name):
    loader = FixtureLoader(pg)
    loader.run()
    getattr(tm, name)(loader)


# ------------------------------------------------------------- the HTTP API (experiment runner included) on PostgreSQL
def test_api_operations_suite_on_postgresql(pg):
    """The whole ops API walkthrough against one PostgreSQL-backed application: scenarios, background experiment jobs,
    plan comparison, the governed proposal lifecycle, typed capabilities and tenant isolation."""
    import inspect

    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from tests.e2e import test_api_ops as ta
    app = TestClient(create_app(db=pg, load_demo=True))
    snap = app.post("/v1/snapshots", json={"name": "ops"}, headers=ta.ANALYST).json()
    made = app.post("/v1/scenarios", json={"name": "burst", "snapshot_id": snap["snapshot_id"]}, headers=ta.ANALYST)
    assert made.status_code == 201
    sc = made.json()
    ran = []
    for name, fn in vars(ta).items():                      # definition order, as in the SQLite module run
        if not (name.startswith("test_") and inspect.isfunction(fn)):
            continue
        params = list(inspect.signature(fn).parameters)
        if params == ["app", "sc"]:
            fn(app, sc)
        elif params in (["app"], ["api"]):
            fn(app)
        else:
            continue
        ran.append(name)
    assert len(ran) >= 12, ran


def test_cli_on_postgresql(pg, tmp_path, capsys):
    """The command line against a server database: ingest, a question, the read-model rebuild, a simulation with
    replay, and the whole demonstration. `--fresh` never erases a server database: it refuses a non-empty one."""
    from aci.cli.main import main

    def run(*argv):
        capsys.readouterr()
        code = main([*argv, "--data-dir", str(tmp_path / "d"), "--database-url", URL])
        return code, capsys.readouterr().out

    code, out = run("ingest", "--fresh")
    assert code == 0 and "accepted=" in out
    events = pg.scalar("SELECT COUNT(*) FROM events")
    assert events > 0 and not (tmp_path / "d" / "ucio.sqlite").exists()   # nothing was written to a local file store
    code, out = run("query", "cq", "1", "--json")
    assert code == 0 and json.loads(out)["answer"]["count"] == 4
    code, out = run("projection-rebuild", "--json")
    assert code == 0 and json.loads(out)["identical"] is True
    code, out = run("simulate", "--controller", "forecast", "--seed", "5", "--json")
    job = json.loads(out)
    assert code == 0 and job["status"] == "succeeded"
    code, out = run("simulate", "--replay", job["experiment_id"], "--json")
    assert code == 0 and json.loads(out)["matches"] is True
    with pytest.raises(SystemExit, match="already holds events"):
        run("demo")
    assert pg.scalar("SELECT COUNT(*) FROM events") == events             # refused without erasing anything
    with pg.transaction():
        for row in pg.query("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"):
            if row["tablename"] != "schema_migrations":
                pg.execute(f'TRUNCATE "{row["tablename"]}" RESTART IDENTITY')
    code, out = run("demo")
    assert code == 0 and "all checks passed" in out.lower()


def test_the_ingestion_log_applies_and_acknowledges_in_one_transaction_on_postgresql(pg):
    from aci.ingestion.bus import Backpressure, IngestLog, materialize
    from tests.integration.test_ingest_log import pod

    loader = FixtureLoader(pg)
    loader.clock.set(T("12:00"))
    log = IngestLog(pg, loader.clock, max_backlog=4)
    for i in range(4):
        assert log.publish(A, pod(f"p{i}", T("11:00")))[1] is True
    assert log.publish(A, pod("p0", T("11:00")))[1] is False
    with pytest.raises(Backpressure):
        log.publish(A, pod("p9", T("11:00")))

    class Killed(BaseException):
        pass

    def die(record):
        if record.payload["native_id"] == "p2":
            raise Killed()
    with pytest.raises(Killed):
        materialize(log, loader.pipeline, before_ack=die)
    assert log.offset("materializer") == 2 and pg.scalar("SELECT COUNT(*) FROM events") == 2       # the third was rolled back with its ack
    assert materialize(log, loader.pipeline).accepted == 2 and pg.scalar("SELECT COUNT(*) FROM events") == 4
    log.rewind("materializer", 0)
    replay = materialize(log, loader.pipeline)
    assert (replay.accepted, replay.duplicates) == (0, 4) and pg.scalar("SELECT COUNT(*) FROM events") == 4


def test_the_twin_model_registry_on_postgresql(pg):
    from aci.twin import calibrate

    model = {"model_id": "m1", "state": "validated", "data": {"origin": "generated", "dataset_digest": "d1"}, "config_digest": "c1"}
    assert calibrate.register(pg, A, "tester", model, T("12:00"))["state"] == "validated"
    assert calibrate.register(pg, A, "other", model, T("12:10"))["created_by"] == "tester"
    after = calibrate.record_heldout(pg, A, "m1", {"passed": False, "state_after": "degraded"})
    assert after["state"] == "degraded" and after["heldout"]["passed"] is False and calibrate.get(pg, B, "m1") is None
    assert [m["model_id"] for m in calibrate.listing(pg, A)] == ["m1"]


def test_the_audit_chain_and_kept_posture_evaluations_on_postgresql(pg):
    from aci.api.auth import Principal
    from aci.governance import service as gov
    from aci.security import posture

    who, other = Principal(A, f"op@{A}", ("analyst", "operator")), Principal(B, f"op@{B}", ("analyst", "operator"))
    for i in range(4):
        gov.audit(pg, who, T(f"12:0{i}"), action="settings", outcome="changed", detail={"n": i})
    gov.audit(pg, other, T("12:05"), action="settings", outcome="refused", code="forbidden")
    intact = gov.audit_integrity(pg, A)
    assert intact["intact"] and intact["chained_rows"] == 4 and gov.audit_integrity(pg, B)["chained_rows"] == 1
    third = pg.query("SELECT id FROM governance_audit WHERE tenant_id = ? ORDER BY id", (A,))[2]["id"]
    pg.execute("UPDATE governance_audit SET actor = 'someone-else' WHERE id = ?", (third,))
    broken = gov.audit_integrity(pg, A)
    assert not broken["intact"] and broken["first_break"]["row"] == third and gov.audit_integrity(pg, B)["intact"]

    def made(status, at):
        return {"pack": posture.PACK, "valid_at": at, "known_at": at, "parameters": {}, "summary": {"totals": {"pass": 0, "fail": 1, "unknown": 0, "stale": 0}, "excepted": 0},
                "results": [{"rule_id": "rule.a", "resource_id": "r1", "status": status, "exception": None}]}
    first = posture.record_evaluation(pg, A, actor="a", now=T("12:00"), evaluation=made("fail", T("12:00")), rule_ids=["rule.a"])
    again = posture.record_evaluation(pg, A, actor="a", now=T("12:01"), evaluation=made("fail", T("12:00")), rule_ids=["rule.a"])
    later = posture.record_evaluation(pg, A, actor="a", now=T("12:10"), evaluation=made("pass", T("12:10")), rule_ids=["rule.a"])
    assert again["repeated"] and again["evaluation_id"] == first["evaluation_id"] and later["since_previous"]["counts"]["resolved"] == 1
    assert [r["evaluation_id"] for r in posture.recorded_evaluations(pg, A)] == [later["evaluation_id"], first["evaluation_id"]] and posture.recorded_evaluations(pg, B) == []


def test_kept_resource_plans_on_postgresql(pg):
    from aci.twin import kept_plans

    problem = {"schema": "plan-problem/1", "variables": [{"id": "api.replicas"}]}
    result = {"status": "plan", "recommended": {"objectives": {"cost_per_hour": 1.5}}, "abstention": None}
    first = kept_plans.keep(pg, A, actor="a", now=T("12:00"), problem=problem, result=result, model_gate_source=None)
    again = kept_plans.keep(pg, A, actor="b", now=T("12:05"), problem=problem, result=result | {"status": "abstain"}, model_gate_source=None)
    assert first["repeated"] is False and again["repeated"] is True and again["status"] == "plan" and again["recorded_by"] == "a"    # the first answer stands
    other = kept_plans.keep(pg, B, actor="c", now=T("12:06"), problem=problem, result=result, model_gate_source=None)
    assert other["plan_id"] != first["plan_id"]                                          # the same problem in another tenant is another record
    assert [p["plan_id"] for p in kept_plans.listing(pg, A)] == [first["plan_id"]] and kept_plans.find(pg, B, first["plan_id"]) is None
    assert kept_plans.find(pg, A, first["plan_id"])["cost_per_hour"] == 1.5


def test_kept_failure_scenarios_on_postgresql(pg):
    from aci.twin import kept_cascades

    request = {"scenario": {"shocks": [{"node": "db"}], "horizon_s": 60}, "seeds": 1, "interventions": [], "criticality": False, "model": {"derived_from_graph_snapshot": "k1"}}
    answer = {"model": {"from": "graph", "snapshot": "k1", "nodes": 3, "dependencies": 2, "unreviewed_inferred": 0}, "result": {"horizon_s": 60, "runs": 1, "blast_radius": {"mean": 2}}}
    first = kept_cascades.keep(pg, A, actor="a", now=T("12:00"), request=request, answer=answer)
    again = kept_cascades.keep(pg, A, actor="b", now=T("12:05"), request=request, answer=answer)
    assert first["repeated"] is False and again["repeated"] is True and again["recorded_by"] == "a" and first["shocks"] == ["db"]
    later = kept_cascades.keep(pg, A, actor="a", now=T("12:06"), request=request | {"model": {"derived_from_graph_snapshot": "k2"}}, answer=answer)
    assert later["simulation_id"] != first["simulation_id"]                              # the same scenario on a later graph is another record
    assert kept_cascades.listing(pg, B) == [] and kept_cascades.find(pg, B, first["simulation_id"]) is None
    assert [s["simulation_id"] for s in kept_cascades.listing(pg, A)] == [later["simulation_id"], first["simulation_id"]]
