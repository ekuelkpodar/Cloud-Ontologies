"""Remote graph projection: outbox consumer logic against the in-memory reference sink. The Neo4j sink itself is
verified only by the opt-in `scripts/compose-smoke.sh neo4j`; here it is checked for what it refuses."""
import json

import pytest

from aci.graph import remote
from aci.ingestion.pipeline import IngestContext
from tests.conftest import A, B, T
from ucio.paths import fixtures_dir


def test_remote_projection_lags_catches_up_and_rebuilds_identically(loader):
    sink = remote.MemorySink()
    projector = remote.RemoteProjector(loader.db, loader.clock, sink)
    loader.run(packs=["inventory"], tenants=[A])
    assert projector.lag()["pending"] > 0 and not projector.verify()["consistent"]     # behind, and says so
    assert projector.run() > 0
    first = projector.verify()
    assert first["consistent"] and first["rows"] > 0 and first["pending"] == 0

    loader.clock.set(T("08:10"))
    loader.pipeline.ingest(IngestContext(A, "tester"), json.loads((fixtures_dir() / "normalized/catalog.json").read_text()))
    assert not projector.verify()["consistent"]
    projector.run()
    caught_up = projector.verify()
    assert caught_up["consistent"] and caught_up["rows"] > first["rows"]

    sink.assertions = {k: v for k, v in sink.assertions.items() if v["predicate"] != "dependsOn"}   # a damaged remote copy
    assert not projector.verify()["consistent"]
    rebuilt = projector.rebuild()
    assert rebuilt["consistent"] and rebuilt["remote_digest"] == caught_up["remote_digest"]


def test_a_failed_batch_does_not_advance_the_checkpoint_and_resending_is_harmless(loader):
    sink = remote.MemorySink()
    projector = remote.RemoteProjector(loader.db, loader.clock, sink)
    loader.run(packs=["inventory"], tenants=[A])
    sink.fail_next = True
    with pytest.raises(remote.SinkUnavailable):
        projector.run()
    assert projector.checkpoint() == 0
    projector.run()
    once = projector.verify()
    assert once["consistent"]
    projector._set_checkpoint(0)          # replay everything from the start
    projector.run()
    assert projector.verify()["remote_digest"] == once["remote_digest"] and len(sink.assertions) == once["rows"]


def test_superseded_rows_leave_the_remote_copy_and_both_tenants_stay_apart(demo):
    sink = remote.MemorySink()
    projector = remote.RemoteProjector(demo.db, demo.clock, sink)
    projector.run()
    result = projector.verify()
    assert result["consistent"] and result["cross_tenant_links"] == 0
    believed = demo.db.scalar("SELECT COUNT(*) FROM assertions WHERE recorded_to IS NULL")
    superseded = demo.db.scalar("SELECT COUNT(*) FROM assertions WHERE recorded_to IS NOT NULL")
    assert result["rows"] == believed and superseded > 0          # the late correction's old rows are not in the copy
    assert {t for t, _ in sink.resources} == {A, B}
    for (tenant, _), row in sink.assertions.items():
        assert row["tenant_id"] == tenant and (tenant, row["subject_id"]) in sink.resources
    sent = json.dumps([list(sink.resources.values()), list(sink.assertions.values())])
    for native in demo.db.query("SELECT native_id FROM native_ids"):
        assert native["native_id"] not in sent                    # original identifiers never leave authorized storage


def test_the_neo4j_sink_refuses_anything_but_loopback():
    for url in ("http://10.0.0.5:7474", "https://127.0.0.1:7473", "http://graph.internal:7474", "bolt://127.0.0.1:7687"):
        with pytest.raises(ValueError):
            remote.Neo4jHttpSink(url)
    with pytest.raises(ValueError):
        remote.Neo4jHttpSink(database="neo4j/../x")
    unreachable = remote.Neo4jHttpSink("http://127.0.0.1:9", timeout=1)
    with pytest.raises(remote.SinkUnavailable):
        unreachable.assertion_rows()


def test_cli_reports_an_unreachable_graph_store_without_marking_anything_delivered(tmp_path, capsys):
    from aci.cli.main import main
    data = str(tmp_path / "d")
    assert main(["ingest", "--data-dir", data, "--fresh", "--json"]) == 0
    capsys.readouterr()
    assert main(["projection-remote", "--data-dir", data, "--neo4j-url", "http://127.0.0.1:9", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["consistent"] is False and "unreachable" in out["error"]
    with pytest.raises(SystemExit, match="loopback"):
        main(["projection-remote", "--data-dir", data, "--neo4j-url", "http://graph.example:7474"])
