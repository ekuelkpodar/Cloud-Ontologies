"""CQ18: an executable cross-tenant probe. It must report no leak on the real services and must notice a planted one."""
from aci.api import questions, service
from aci.twin import scenario
from conftest import T

A, B, NOW = "demo-freight", "demo-rival", T("10:40")


def test_no_tenant_can_reach_another_tenants_resources(loader):
    loader.run()
    db = loader.db
    snap = service.create_snapshot(db, A, name="s", as_of=NOW, known_at=NOW, now=NOW)
    scenario.create(db, A, "analyst", name="base", now=NOW, snapshot_id=snap["snapshot_id"])
    for tenant in (A, B):
        out = questions.answer(db, tenant, 18, now=NOW)
        assert out["answer"]["can_infer"] is False and out["answer"]["leaks"] == 0
        assert all(p["attempts_per_probing_context"] > 0 for p in out["answer"]["probes"].values() if tenant == A)
        assert A not in str(out["answer"]) and B not in str(out["answer"])       # other tenants are neither named nor counted


def test_probe_detects_a_planted_leak(loader, monkeypatch):
    loader.run()
    db = loader.db
    real = service.resource_detail

    def leaky(db_, tenant, resource_id, valid_at, known_at):       # a broken implementation that ignores the caller's tenant
        row = db_.query("SELECT tenant_id FROM resources WHERE resource_id = ?", (resource_id,))
        return real(db_, row[0]["tenant_id"] if row else tenant, resource_id, valid_at, known_at)

    monkeypatch.setattr(service, "resource_detail", leaky)
    out = questions.answer(db, A, 18, now=NOW)["answer"]
    assert out["can_infer"] is True and out["probes"]["detail"]["leaks"] > 0
