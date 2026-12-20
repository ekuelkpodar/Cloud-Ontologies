"""PostgreSQL integration profile. Runs only when ACI_TEST_POSTGRES_URL is set
(`scripts/pg-local.sh start` prints one for a throwaway local server). Skipped otherwise — never faked."""

import os

import pytest

from aci.graph.view import GraphView
from aci.ingestion.loader import FixtureLoader
from aci.store.db import open_database
from aci.store.history import History
from tests.conftest import A, Ids, T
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
