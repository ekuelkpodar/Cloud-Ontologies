"""The governance audit trail is chained by hash: a changed, removed or inserted row shows when the chain is checked."""
import pytest
from fastapi.testclient import TestClient

from aci.api.app import create_app
from aci.governance import service as gov
from tests.conftest import A, B, auth

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-operator")
URL = "/v1/governance/audit/integrity"


@pytest.fixture
def client():
    api = TestClient(create_app(load_demo=True))                        # its own store: these tests damage it on purpose
    for kill in (True, False, True, False):
        assert api.put("/v1/governance", json={"kill_switch": kill}, headers=OPERATOR).status_code == 200
    assert api.put("/v1/governance", json={"kill_switch": True}, headers=ANALYST).status_code == 403       # a refusal is a row too
    return api


def rows(api):
    return api.app.state.aci.db.query("SELECT id, prev_hash, row_hash FROM governance_audit WHERE tenant_id = ? ORDER BY id", (A,))


def test_an_untouched_trail_is_intact_and_each_row_names_the_one_before(client):
    out = client.get(URL, headers=OPERATOR).json()
    assert out["intact"] is True and out["first_break"] is None and out["rows"] == out["chained_rows"] == 5 and out["rows_without_a_hash"] == 0
    chain = rows(client)
    assert chain[0]["prev_hash"] == gov.AUDIT_GENESIS and all(b["prev_hash"] == a["row_hash"] for a, b in zip(chain, chain[1:], strict=False))
    assert len({r["row_hash"] for r in chain}) == 5 and any("does not prevent" in line for line in out["limits"])
    assert client.get(URL, headers=RIVAL).json()["rows"] == 0 and client.get(URL).status_code == 401
    again = client.get(URL, headers=OPERATOR).json()
    assert again == out                                                   # checking writes nothing


@pytest.mark.parametrize("damage, problem", [
    ("UPDATE governance_audit SET actor = 'someone-else' WHERE id = ?", "changed after it was written"),
    ("UPDATE governance_audit SET detail = '{}' WHERE id = ?", "changed after it was written"),
    ("DELETE FROM governance_audit WHERE id = ?", "removed, inserted or reordered"),
])
def test_a_changed_or_removed_row_is_found(client, damage, problem):
    db, chain = client.app.state.aci.db, rows(client)
    db.execute(damage, (chain[2]["id"],))
    out = client.get(URL, headers=OPERATOR).json()
    assert out["intact"] is False and problem in out["first_break"]["problem"]
    assert out["first_break"]["row"] == (chain[3]["id"] if damage.startswith("DELETE") else chain[2]["id"])


def test_removed_newest_rows_an_inserted_row_and_another_tenants_trail(client):
    db, chain = client.app.state.aci.db, rows(client)
    db.execute("DELETE FROM governance_audit WHERE id = ?", (chain[-1]["id"],))
    cut = client.get(URL, headers=OPERATOR).json()
    assert cut["intact"] is False and "newest rows were removed" in cut["first_break"]["problem"]
    db.insert("governance_audit", {"tenant_id": A, "at": "2026-01-01T00:00:00.000000Z", "actor": "x", "actor_kind": "human", "action": "settings",
                                   "outcome": "changed", "detail": "{}"})
    forged = client.get(URL, headers=OPERATOR).json()
    assert forged["intact"] is False and forged["rows_without_a_hash"] == 1
    assert client.get(URL, headers=RIVAL).json()["intact"] is True         # one tenant's damage is not another's
    assert client.put("/v1/governance", json={"kill_switch": True}, headers=RIVAL).status_code == 200
    rival = client.get(URL, headers=RIVAL).json()
    assert rival["intact"] is True and rival["chained_rows"] == 1 and B


def test_a_checkpoint_kept_elsewhere_catches_a_rewrite_that_the_chain_alone_cannot(client):
    noted = client.get(URL, headers=OPERATOR).json()["head"]                       # what an operator would write down somewhere else
    assert set(noted) == {"row", "hash"} and len(noted["hash"]) == 64
    check = {"checkpoint_row": noted["row"], "checkpoint_hash": noted["hash"]}
    assert client.get(URL, params=check, headers=OPERATOR).json()["checkpoint"] == {"row": noted["row"], "matches": True, "problem": None}
    assert client.put("/v1/governance", json={"kill_switch": True}, headers=OPERATOR).status_code == 200
    later = client.get(URL, params=check, headers=OPERATOR).json()
    assert later["checkpoint"]["matches"] is True and later["head"]["row"] > noted["row"]            # rows written since do not disturb it

    # Someone with the database rewrites one early row and then rebuilds every hash after it, and the head: a consistent chain.
    db = client.app.state.aci.db
    fields = ", ".join(gov._AUDIT_FIELDS)
    first = rows(client)[0]["id"]
    db.execute("UPDATE governance_audit SET actor = ? WHERE tenant_id = ? AND id = ?", ("someone-else", A, first))
    prev = gov.AUDIT_GENESIS
    for row in db.query(f"SELECT id, {fields} FROM governance_audit WHERE tenant_id = ? ORDER BY id", (A,)):
        new = gov._audit_hash(prev, row)
        db.execute("UPDATE governance_audit SET prev_hash = ?, row_hash = ? WHERE tenant_id = ? AND id = ?", (prev, new, A, row["id"]))
        prev = new
    db.execute("UPDATE audit_chain_heads SET last_hash = ? WHERE tenant_id = ?", (prev, A))
    rebuilt = client.get(URL, headers=OPERATOR).json()
    assert rebuilt["intact"] is True                                                   # the limit the answer states: the chain alone is fooled
    caught = client.get(URL, params=check, headers=OPERATOR).json()
    assert caught["intact"] is True and caught["checkpoint"]["matches"] is False and "rewritten" in caught["checkpoint"]["problem"]
    assert any("checkpoint" in line for line in caught["limits"])


def test_a_checkpoint_is_for_the_callers_trail_only_and_must_be_whole(client):
    noted = client.get(URL, headers=OPERATOR).json()["head"]
    other = client.get(URL, params={"checkpoint_row": noted["row"], "checkpoint_hash": noted["hash"]}, headers=RIVAL).json()
    assert other["checkpoint"]["matches"] is False and "no row with that number" in other["checkpoint"]["problem"]     # another tenant's row is not visible
    assert client.get(URL, params={"checkpoint_row": 10**9, "checkpoint_hash": noted["hash"]}, headers=OPERATOR).json()["checkpoint"]["matches"] is False
    for bad in ({"checkpoint_row": noted["row"]}, {"checkpoint_hash": noted["hash"]}, {"checkpoint_row": noted["row"], "checkpoint_hash": "abc"},
                {"checkpoint_row": 0, "checkpoint_hash": noted["hash"]}):
        assert client.get(URL, params=bad, headers=OPERATOR).status_code == 422, bad
    assert client.get(URL, headers=OPERATOR).json()["checkpoint"] is None
