"""Cascading failure simulation on small networks whose outcome can be worked out by hand."""
import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from aci.twin import cascade
from aci.twin.cascade import SCHEMA, Invalid


def model(nodes, dependencies=(), groups=()):
    return {"schema": SCHEMA, "nodes": [n if isinstance(n, dict) else {"id": n} for n in nodes], "groups": list(groups),
            "dependencies": [d if isinstance(d, dict) else {"from": d[0], "to": d[1], **(d[2] if len(d) > 2 else {})} for d in dependencies]}


def run(m, shocks, horizon=1000, mechanisms=("reachability",), **kw):
    return cascade.simulate(m, {"horizon_s": horizon, "mechanisms": list(mechanisms), "shocks": shocks}, **kw)


CHAIN = model(["web", "api", "db"], [("web", "api", {"delay_s": 5}), ("api", "db", {"delay_s": 10})])


def test_a_chain_fails_in_order_after_its_delays_and_the_loss_is_the_area():
    out = run(CHAIN, [{"node": "db", "at_s": 100}])
    assert not out["stochastic"] and out["runs"] == 1 and out["conditional_on_scenario"]
    d = out["detail"]
    assert d["impacted"] == ["api", "db", "web"] and d["stopped"] == ["api", "db", "web"] and not d["recovered"] and d["time_to_recovery_s"] is None
    assert [d["nodes"][n]["first_degraded_s"] for n in ("db", "api", "web")] == [100, 110, 115]
    assert d["weighted_loss_s"] == pytest.approx(900 + 890 + 885)                    # each node is at 0 from its time to the horizon
    assert [(h["node"], h["via"]) for h in d["paths"]["web"]] == [("db", "shock"), ("api", "dependency"), ("web", "dependency")]
    assert out["blast_radius"]["max"] == 3 and out["nodes"][0]["impact_share"] == 1.0 and out["nodes"][0]["impact_interval"] is None
    assert any("not a forecast" in line for line in out["meaning"])
    up = run(CHAIN, [{"node": "web", "at_s": 0}])["detail"]                            # failure does not travel against the dependency
    assert up["impacted"] == ["web"]


def test_repair_brings_dependents_back_after_the_same_delays_only_when_recovery_is_selected():
    shock = [{"node": "db", "at_s": 100, "duration_s": 200}]
    held = run(CHAIN, shock)
    assert not held["detail"]["recovered"] and any("recovery is not selected" in n for n in held["notes"])
    out = run(CHAIN, shock, mechanisms=("reachability", "recovery"))["detail"]
    assert out["recovered"] and out["time_to_recovery_s"] == 315                       # db back at 300, api at 310, web at 315
    assert out["weighted_loss_s"] == pytest.approx(600) and out["nodes"]["web"]["loss_s"] == pytest.approx(200)


def test_soft_dependencies_partial_degradation_and_fallbacks():
    m = model(["shop", "search", "cache", "db", "replica"],
              [("shop", "search", {"type": "soft", "weight": 0.3}), ("shop", "db"), ("shop", "replica", {"type": "fallback", "fallback_for": "db", "quality": 0.6, "delay_s": 20}),
               ("search", "cache", {"type": "soft", "weight": 0.5})])
    soft = run(m, [{"node": "search"}])["detail"]["nodes"]
    assert soft["shop"]["min_level"] == pytest.approx(0.7) and not soft["shop"]["stopped"]
    half = run(m, [{"node": "cache", "to": 0.5}])["detail"]["nodes"]                  # cache at half: search 0.75, shop 1 - 0.3 * 0.25
    assert half["search"]["min_level"] == pytest.approx(0.75) and half["shop"]["min_level"] == pytest.approx(0.925)
    fallback = run(m, [{"node": "db"}])["detail"]["nodes"]
    assert fallback["shop"]["min_level"] == pytest.approx(0.6) and fallback["shop"]["final_level"] == pytest.approx(0.6)
    both = run(m, [{"node": "db"}, {"node": "replica", "at_s": 50}])["detail"]["nodes"]
    assert both["shop"]["stopped"] and both["shop"]["loss_s"] == pytest.approx(0.4 * 70 + 930)     # the loss of the fallback arrives 20 s later


def test_k_of_n_groups_and_thresholds():
    m = model([{"id": "svc", "threshold": 0.6}, "a", "b", "c"], [("svc", "pool")], groups=[{"id": "pool", "members": ["a", "b", "c"], "k": 2}])
    one = run(m, [{"node": "a"}], mechanisms=("reachability", "threshold"))["detail"]
    assert one["impacted"] == ["a"]                                                    # two of three are enough
    two = run(m, [{"node": "a"}, {"node": "b"}], mechanisms=("reachability", "threshold"))["detail"]["nodes"]
    assert two["pool"]["min_level"] == pytest.approx(0.5) and two["svc"]["stopped"]    # 0.5 is under the threshold of 0.6
    plain = run(m, [{"node": "a"}, {"node": "b"}])
    assert plain["detail"]["nodes"]["svc"]["min_level"] == pytest.approx(0.5) and any("thresholds are ignored" in n for n in plain["notes"])


def test_overload_moves_load_onto_the_remaining_members_until_they_trip():
    pool = {"id": "pool", "mode": "capacity", "members": ["r1", "r2", "r3"], "load": 90, "trip_factor": 1.1, "trip_delay_s": 30}
    m = model(["svc", *[{"id": r, "capacity": 40} for r in ("r1", "r2", "r3")]], [("svc", "pool")], groups=[pool])
    out = run(m, [{"node": "r1", "at_s": 10}], mechanisms=("reachability", "overload"))["detail"]
    # 90 over two members is 45 each, above 1.1 * 40: both trip 30 s later, and the service stops
    assert out["stopped"] == ["r1", "r2", "r3", "svc"] and out["nodes"]["r2"]["first_degraded_s"] == 40 and out["nodes"]["r2"]["cause"] == {"via": "overload", "group": "pool"}
    assert out["nodes"]["svc"]["loss_s"] == pytest.approx((1 - 80 / 90) * 30 + 960)   # two members serve 80 of 90 until they trip
    assert [h["node"] for h in out["paths"]["svc"]][0] == "r1"
    quiet = run(m, [{"node": "r1", "at_s": 10}])                                        # without the mechanism the group only degrades
    assert quiet["detail"]["nodes"]["svc"]["min_level"] == pytest.approx(80 / 90) and any("never trip" in n for n in quiet["notes"])
    roomy = cascade.apply(m, {"type": "raise_capacity", "node": "r2", "capacity": 50})
    assert run(cascade.apply(roomy, {"type": "raise_capacity", "node": "r3", "capacity": 50}), [{"node": "r1", "at_s": 10}],
               mechanisms=("reachability", "overload"))["detail"]["impacted"] == ["r1"]
    flapping = model(["svc", *[{"id": r, "capacity": 40} for r in ("r1", "r2", "r3")]], [("svc", "pool")], groups=[pool | {"reset_s": 60}])
    again = run(flapping, [{"node": "r1", "at_s": 10, "duration_s": 500}], horizon=2000, mechanisms=("reachability", "overload", "recovery"))
    # The cause is repaired at 510 and the pool still never holds: members return one or two at a time, never all three
    # together, and each return is tripped again. The model shows a standstill that outlives its cause.
    assert again["truncated_runs"] == 0 and not again["detail"]["recovered"] and again["detail"]["nodes"]["svc"]["final_level"] < 1
    eased = cascade.compare(flapping, {"horizon_s": 2000, "mechanisms": ["reachability", "overload", "recovery"], "shocks": [{"node": "r1", "at_s": 10, "duration_s": 500}]},
                            [{"type": "defer_load", "group": "pool", "load": 80}])
    assert eased["baseline"]["recovered_share"] == 0.0 and eased["interventions"][0]["recovered_share"] == 1.0


def test_a_shared_failure_domain_takes_its_members_together_and_probabilities_are_reproduced():
    m = model([{"id": "a", "domains": ["zone-1"]}, {"id": "b", "domains": ["zone-1"]}, {"id": "c", "domains": ["zone-2"]}, "svc"],
              [("svc", "pair")], groups=[{"id": "pair", "members": ["a", "c"], "k": 1}])
    zone = run(m, [{"domain": "zone-1"}])["detail"]
    assert zone["impacted"] == ["a", "b"]                                              # the pair spans two zones and holds
    same = model([{"id": "a", "domains": ["zone-1"]}, {"id": "b", "domains": ["zone-1"]}, "svc"], [("svc", "pair")], groups=[{"id": "pair", "members": ["a", "b"], "k": 1}])
    assert run(same, [{"domain": "zone-1"}])["detail"]["stopped"] == ["a", "b", "svc"]  # redundancy inside one zone does not help
    maybe = run(same, [{"domain": "zone-1", "probability": 0.3}], seeds=1000)
    share = {n["id"]: n["impact_share"] for n in maybe["nodes"]}
    assert maybe["stochastic"] and maybe["runs"] == 1000 and share["a"] == share["b"] == share["svc"]      # together or not at all
    assert 0.26 < share["svc"] < 0.34 and maybe["nodes"][0]["impact_interval"][0] < 0.3 < maybe["nodes"][0]["impact_interval"][1]
    assert run(same, [{"domain": "zone-1", "probability": 0.3}], seeds=1000)["blast_radius"] == maybe["blast_radius"]
    independent = run(same, [{"node": "a", "probability": 0.3}, {"node": "b", "probability": 0.3}], seeds=1000)
    both = next(n["impact_share"] for n in independent["nodes"] if n["id"] == "svc")
    assert both < 0.14                                                                 # about 0.09 when the two fail independently


def test_probabilistic_propagation_and_drawn_repair_times():
    m = model(["web", "api"], [("web", "api", {"probability": 0.25})])
    worst = run(m, [{"node": "api"}], seeds=400)
    assert not worst["stochastic"] and worst["detail"]["impacted"] == ["api", "web"] and any("worst case" in n for n in worst["notes"])
    drawn = run(m, [{"node": "api"}], seeds=2000, mechanisms=("reachability", "probabilistic"))
    web = next(n for n in drawn["nodes"] if n["id"] == "web")
    assert 0.22 < web["impact_share"] < 0.28 and web["impact_interval"][0] < 0.25 < web["impact_interval"][1]
    repaired = run(CHAIN, [{"node": "db", "repair": {"dist": "exponential", "mean_s": 100}}], horizon=5000, seeds=1500, mechanisms=("reachability", "recovery"))
    mean = repaired["recovery"]["time_to_recovery_s"]["mean"]
    assert 15 + 100 * 0.9 < mean < 15 + 100 * 1.1 and repaired["recovery"]["recovered_share"] == 1.0


def test_interventions_are_compared_on_the_same_seeds():
    pool = {"id": "pool", "mode": "capacity", "members": ["r1", "r2", "r3"], "load": 90, "trip_factor": 1.1, "trip_delay_s": 30}
    m = model([{"id": "svc", "weight": 5}, *[{"id": r, "capacity": 40, "weight": 0, "domains": [f"z{i}"]} for i, r in enumerate(("r1", "r2", "r3"))], "db", "standby"],
              [("svc", "pool"), ("svc", "db", {"probability": 0.5})], groups=[pool])
    scenario = {"horizon_s": 1000, "mechanisms": ["reachability", "overload", "probabilistic"], "shocks": [{"domain": "z0", "probability": 0.5}, {"node": "db", "probability": 0.5, "at_s": 500}]}
    out = cascade.compare(m, scenario, [{"type": "add_member", "group": "pool", "domains": ["z3"]}, {"type": "defer_load", "group": "pool", "load": 80},
                                        {"type": "add_fallback", "from": "svc", "primary": "db", "to": "standby", "quality": 0.8},
                                        {"type": "remove_dependency", "from": "svc", "to": "db"}], seeds=400)
    assert out["paired_seeds"] and out["runs"] == 400 and out["baseline"]["weighted_loss_s"] > 0
    member, defer, fallback, removed = out["interventions"]
    for row in (member, defer, fallback, removed):
        assert row["runs_worse"] == 0 and row["runs_better"] > 0 and row["loss_change_s"]["mean"] < 0 and row["loss_change_s"]["interval"][1] < 0
    assert member["blast_radius_change"]["mean"] < 0 and removed["loss_change_s"]["mean"] < fallback["loss_change_s"]["mean"]
    # four members of 40 hold 90 when one is lost; with 80 deferred the two that remain hold it too: what is left is the db's share
    assert member["weighted_loss_s"] == pytest.approx(defer["weighted_loss_s"])
    assert any("change to the model" in a for a in out["assumptions"])
    with pytest.raises(Invalid, match="intervention type"):
        cascade.compare(m, scenario, [{"type": "restart_everything"}])


def test_criticality_ranks_single_failures():
    ranking = cascade.criticality(CHAIN, horizon_s=100)["ranking"]
    assert [r["id"] for r in ranking] == ["db", "api", "web"] and [r["indirect_blast_radius"] for r in ranking] == [2, 1, 0]


def test_what_is_refused():
    ok = model(["a", "b"], [("a", "b")])
    for change, match in (({"schema": "x"}, "schema"), ({"nodes": []}, "1 to"), ({"nodes": [{"id": "a"}, {"id": "a"}]}, "unique"),
                          ({"dependencies": [{"from": "a", "to": "zzz"}]}, "another node"), ({"dependencies": [{"from": "a", "to": "b"}, {"from": "a", "to": "b"}]}, "twice"),
                          ({"dependencies": [{"from": "a", "to": "b", "origin": "inferred", "reviewed": False}]}, "cannot be hard"),
                          ({"dependencies": [{"from": "a", "to": "b", "type": "fallback"}]}, "fallback names"),
                          ({"groups": [{"id": "g", "members": ["a"], "mode": "capacity", "load": 10}]}, "states a capacity"),
                          ({"nodes": [{"id": "a", "capacity": 5}, {"id": "b"}], "groups": [{"id": "g", "members": ["a"], "mode": "capacity", "load": 10}]}, "starts overloaded")):
        with pytest.raises(Invalid, match=match):
            cascade.check_model(ok | change)
    for scenario, match in (({"shocks": []}, "at least one"), ({"shocks": [{"node": "zzz"}]}, "unknown"), ({"shocks": [{"node": "a", "domain": "z"}]}, "not both"),
                            ({"shocks": [{"node": "a"}], "mechanisms": ["epidemic"]}, "chosen from"), ({"shocks": [{"node": "a"}], "mechanisms": ["threshold"]}, "always include"),
                            ({"shocks": [{"node": "a", "to": 1.0}]}, "to in"), ({"shocks": [{"node": "a"}], "horizon_s": 10**9}, "horizon")):
        with pytest.raises(Invalid, match=match):
            cascade.simulate(ok, scenario)
    inferred = model(["a", "b"], [("a", "b", {"type": "soft", "weight": 0.8, "origin": "inferred", "reviewed": False})])
    left_out = run(inferred, [{"node": "b"}])
    assert left_out["detail"]["impacted"] == ["b"] and any("left out" in n for n in left_out["notes"])
    included = cascade.simulate(inferred, {"shocks": [{"node": "b"}], "include_unreviewed": True})
    assert included["detail"]["nodes"]["a"]["min_level"] == pytest.approx(0.2)


@st.composite
def layered(draw):
    """A random acyclic model with soft and hard dependencies and one shock."""
    n = draw(st.integers(3, 9))
    deps = []
    for a in range(1, n):
        for b in draw(st.sets(st.integers(0, a - 1), max_size=3)):
            kind = draw(st.sampled_from(["hard", "soft"]))
            deps.append({"from": f"n{a}", "to": f"n{b}", "type": kind, "weight": draw(st.sampled_from([0.25, 0.5, 1.0])), "delay_s": draw(st.sampled_from([0, 3, 10]))})
    return model([f"n{i}" for i in range(n)], deps), draw(st.integers(0, n - 1)), draw(st.sampled_from([0.0, 0.5]))


@given(layered(), st.integers(0, 5))
@settings(max_examples=60, deadline=None)
def test_bounds_hold_and_a_second_shock_never_helps(case, other):
    m, target, to = case
    horizon = 500
    one = run(m, [{"node": f"n{target}", "to": to, "at_s": 20}], horizon=horizon)["detail"]
    total = len(m["nodes"]) * horizon
    assert 0 <= one["weighted_loss_s"] <= total + 1e-6
    for node in one["nodes"].values():
        assert 0 <= node["min_level"] <= 1 and 0 <= node["loss_s"] <= horizon + 1e-6
        assert node["first_degraded_s"] is None or node["first_degraded_s"] >= 20
    assert all(math.isfinite(n["loss_s"]) for n in one["nodes"].values())
    second = f"n{other % len(m['nodes'])}"
    two = run(m, [{"node": f"n{target}", "to": to, "at_s": 20}, {"node": second, "at_s": 40}], horizon=horizon)["detail"]
    assert two["weighted_loss_s"] >= one["weighted_loss_s"] - 1e-6 and set(one["impacted"]) <= set(two["impacted"])
