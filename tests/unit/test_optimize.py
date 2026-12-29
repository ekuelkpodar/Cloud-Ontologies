"""The multi-resource planner on problems small enough to solve by hand."""
import itertools

import pytest

from aci.twin import optimize
from aci.twin.optimize import SCHEMA, Invalid


def problem(**changes):
    """An API tier in front of a database. 300 rps nominal, 360 in the +20% scenario.
    API: 50 rps per replica at 0.10 per hour. Database: tier m carries 300 rps with 200 connections, tier l 600 with 500.
    Each API replica holds 60 database connections."""
    base = {
        "schema": SCHEMA, "currency": "USD",
        "variables": [
            {"id": "api.replicas", "type": "replicas", "current": 6, "min": 2, "max": 14, "step": 1, "unit_cost": 0.10, "max_step": 4},
            {"id": "db.tier", "type": "db_capacity", "current": "m", "requires_approval": True,
             "options": {"m": {"cost": 0.50, "capacity": 300, "connections": 200}, "l": {"cost": 1.20, "capacity": 600, "connections": 500}}},
        ],
        "stages": [
            {"id": "api", "capacity": [{"variable": "api.replicas", "coef": 50}], "service_time_s": 0.02, "max_utilization": 0.8, "unit": "api.replicas", "survive_one_loss": True},
            {"id": "db", "capacity": [{"variable": "db.tier", "attribute": "capacity"}], "demand_share": 0.5, "service_time_s": 0.01, "max_utilization": 0.8},
        ],
        "demand": {"rate": 300, "scenarios": [{"name": "nominal", "factor": 1.0}, {"name": "+20%", "factor": 1.2}]},
        "constraints": [{"id": "db-connections", "class": "coupling", "op": "<=", "bound": 0, "reason": "each replica holds 60 connections",
                         "terms": [{"variable": "api.replicas", "coef": 60}, {"variable": "db.tier", "attribute": "connections", "coef": -1}]}],
    }
    return base | changes


def test_the_hand_solved_case():
    # API needs 360 / 0.8 = 450 rps, so 9 replicas (and 9 - 1 = 8 still carry 360). The database needs 180 / 0.8 = 225, so tier m is enough for load,
    # but 9 replicas hold 540 connections: more than tier l's 500. Eight replicas fit the connections (480) and carry 400 >= 360, but 360 / 400 = 0.9 > 0.8.
    out = optimize.plan(problem())
    assert out["status"] == "abstain" and out["abstention"]["reason"] == "no_feasible_plan" and out["hard_constraints_relaxed"] is False
    assert out["infeasibility"]["proven"] and out["solver"]["min_cost_milp"]["proven_infeasible"]
    assert set(out["rejected_by_constraint"]) == {"headroom:api", "db-connections", "one-loss:api"}
    # with 40 connections per replica: 9 replicas need 360 connections, so tier l; cost 0.9 + 1.2 = 2.1 is the cheapest feasible
    easier = problem()
    easier["constraints"][0]["terms"][0]["coef"] = 40
    out = optimize.plan(easier)
    assert out["status"] == "plan" and out["solver"]["exact"] and out["solver"]["gap"] == 0.0 and out["solver"]["space"] == 26
    cheapest = out["cheapest_feasible"]
    assert cheapest["assignment"] == {"api.replicas": 9, "db.tier": "l"} and cheapest["objectives"]["cost_per_hour"] == pytest.approx(2.1)
    assert out["solver"]["min_cost_milp"]["proven_optimal"] and out["solver"]["min_cost_milp"]["cost_per_hour"] == pytest.approx(2.1)
    assert out["solver"]["min_cost_milp"]["assignment"] == cheapest["assignment"]
    assert cheapest["objectives"]["max_utilization"] == pytest.approx(0.8) and cheapest["objectives"]["one_loss_utilization"] == pytest.approx(0.9)
    assert cheapest["objectives"]["latency_proxy_s"] == pytest.approx(0.02 / (1 - 300 / 450) + 0.01 / (1 - 150 / 600))
    assert out["baselines"]["no_op"]["feasible"] is False and {v["id"] for v in out["baselines"]["no_op"]["violated"]} == {"headroom:api", "one-loss:api", "db-connections"}
    assert out["baselines"]["fixed_capacity"]["feasible"] is False                    # 14 replicas hold 560 connections: more is not always allowed
    reactive = out["baselines"]["reactive"]                                           # fits 300 rps only: 8 replicas and tier l
    assert reactive["assignment"] == {"api.replicas": 8, "db.tier": "l"} and reactive["feasible"] is False
    rec = out["recommended"]
    assert rec["is_advice_not_approval"] and rec["needs_approval"] == ["db.tier"] and rec["assignment"]["db.tier"] == "l" and 9 <= rec["assignment"]["api.replicas"] <= 12
    # the database tier has to change first: more replicas on tier m would make the connection limit worse
    order = [s["variable"] for s in rec["steps"]]
    assert order[0] == "db.tier" and set(order[1:]) == {"api.replicas"} and rec["steps"][0]["requires_approval"]
    assert len(order) - 1 == -(-(rec["assignment"]["api.replicas"] - 6) // 4)             # replicas move at most four per step
    assert rec["cascade_check"]["by_stage"]["api"]["service_stops"] is False
    frontier = out["frontier"]
    assert all(not optimize._dominates(a["objectives"], b["objectives"]) for a, b in itertools.permutations(frontier, 2)) and out["frontier_size"] == len(frontier) >= 2
    assert {f["assignment"]["api.replicas"] for f in frontier} <= {9, 10, 11, 12} and all(f["assignment"]["db.tier"] == "l" for f in frontier)
    assert out["decision_record"]["objective_units"]["cost_per_hour"].startswith("USD") and "coupling" in out["decision_record"]["hard_constraint_classes"]
    assert set(out["sensitivity"]) == {"cost-heavy", "headroom-heavy", "change-averse"} and out["sensitivity"]["cost-heavy"]["assignment"]["api.replicas"] == 9


def easier(**changes):
    p = problem(**changes)
    p["constraints"][0]["terms"][0]["coef"] = 40
    return p


def test_budget_quota_forbidden_options_and_approval_are_hard():
    assert optimize.plan(easier(limits={"budget_per_hour": 2.0}))["abstention"]["reason"] == "no_feasible_plan"        # the cheapest feasible costs 2.1
    assert optimize.plan(easier(limits={"budget_per_hour": 2.1}))["recommended"]["assignment"] == {"api.replicas": 9, "db.tier": "l"}
    quota = easier()
    quota["constraints"].append({"id": "replica-quota", "class": "quota", "op": "<=", "bound": 8, "terms": [{"variable": "api.replicas"}]})
    out = optimize.plan(quota)
    assert out["status"] == "abstain" and "replica-quota" in out["rejected_by_constraint"]
    blocked = optimize.plan(easier(forbidden=[{"variable": "db.tier", "option": "l", "reason": "tier l is not approved for this data class"}]))
    assert blocked["status"] == "abstain" and "forbidden:db.tier=l" in blocked["rejected_by_constraint"]
    unapproved = optimize.plan(easier(limits={"approval_available": False}))
    assert unapproved["status"] == "abstain" and "approval:db.tier" in unapproved["rejected_by_constraint"]
    assert optimize.plan(easier(limits={"max_changes": 1}))["status"] == "abstain"                                     # both variables have to change
    for out in (blocked, unapproved):
        assert out["hard_constraints_relaxed"] is False and out["recommended"] is None and "no constraint was relaxed" in out["abstention"]["escalate"]


def test_conflicting_objectives_give_a_frontier_and_weights_move_the_choice():
    roomy = easier()
    roomy["variables"][1]["options"]["l"]["connections"] = 2000
    out = optimize.plan(roomy)
    replicas = sorted(f["assignment"]["api.replicas"] for f in out["frontier"])
    assert replicas == list(range(9, 15))                                              # each extra replica costs more and lowers utilization
    cheap = optimize.plan(roomy | {"weights": {"cost_per_hour": 10}})["recommended"]["assignment"]["api.replicas"]
    safe = optimize.plan(roomy | {"weights": {"max_utilization": 10, "one_loss_utilization": 10, "cost_per_hour": 0.1}})["recommended"]["assignment"]["api.replicas"]
    assert cheap == 9 and safe == 14
    assert out["recommended"]["compared_with_no_op"]["cost_per_hour"] > 0              # the plan costs more than now, and says so


def test_abstentions_for_stale_evidence_wide_uncertainty_an_unvalidated_model_and_a_timeout():
    stale = optimize.plan(easier(evidence={"age_s": 7200, "max_age_s": 3600}))
    assert stale["abstention"]["reason"] == "stale_evidence" and "solver" not in stale
    wide = easier(limits={"max_scenario_spread": 1.5})
    wide["demand"]["scenarios"].append({"name": "x2", "factor": 2.0})
    assert optimize.plan(wide)["abstention"]["reason"] == "uncertainty_too_high"
    risky = easier(evidence={"model_gate": {"high_risk_recommendations_allowed": False, "reasons": ["outside the validated load range"]}})
    risky["variables"][1]["high_risk"] = True
    gated = optimize.plan(risky)
    assert gated["abstention"]["reason"] == "model_not_validated" and "outside the validated load range" in gated["abstention"]["detail"] and gated["frontier"]
    risky["evidence"]["model_gate"]["high_risk_recommendations_allowed"] = True
    assert optimize.plan(risky)["status"] == "plan"
    big = easier()
    big["variables"] += [{"id": f"cache{i}.nodes", "type": "cache_capacity", "current": 1, "min": 1, "max": 6, "unit_cost": 0.05} for i in range(4)]
    out = optimize.plan(big, time_budget_s=0.0)
    assert out["abstention"]["reason"] == "solver_timeout" and out["solver"]["exact"] is False and out["solver"]["candidates_evaluated"] < out["solver"]["space"]


def test_an_order_of_steps_never_breaks_what_holds_and_abstains_when_there_is_none():
    out = optimize.plan(easier())
    p = optimize.check_problem(easier())
    state = [v["current"] for v in p["variables"].values()]
    ids = list(p["variables"])
    held = {v["id"]: v["excess"] for v in optimize.evaluate(p, tuple(state))["violated"]}
    for step in out["recommended"]["steps"]:
        levels = [level["value"] for level in p["variables"][step["variable"]]["levels"]]
        assert abs(levels.index(step["to"]) - levels.index(step["from"])) <= p["variables"][step["variable"]]["max_step"]
        state[ids.index(step["variable"])] = levels.index(step["to"])
        now = {v["id"]: v["excess"] for v in optimize.evaluate(p, tuple(state))["violated"]}
        assert all(k in held and x <= held[k] + 1e-9 for k, x in now.items()) and sorted(now) == step["still_broken_after"]
        held = now
    assert held == {} and [s["step"] for s in out["recommended"]["steps"]] == list(range(1, len(out["recommended"]["steps"]) + 1))
    # two limits that each forbid going first: a swap that is fine at both ends and broken in between
    swap = {"schema": SCHEMA,
            "variables": [{"id": "a", "type": "instances", "current": 2, "min": 0, "max": 2, "unit_cost": 1, "max_step": 2},
                          {"id": "b", "type": "instances", "current": 0, "min": 0, "max": 2, "unit_cost": 0.4, "max_step": 2}],
            "stages": [{"id": "s", "capacity": [{"variable": "a", "coef": 100}, {"variable": "b", "coef": 100}], "max_utilization": 0.9}],
            "demand": {"rate": 150},
            "constraints": [{"id": "licences", "class": "quota", "op": "<=", "bound": 2, "terms": [{"variable": "a"}, {"variable": "b"}]}],
            "weights": {"cost_per_hour": 10, "churn": 0}}
    out = optimize.plan(swap)
    assert out["status"] == "abstain" and out["abstention"]["reason"] == "no_safe_ordering" and out["target"]["assignment"] == {"a": 0, "b": 2}
    # removing a first leaves 0 units and adding b first needs 4 licences: with one spare licence the order b then a exists
    swap["constraints"][0]["bound"] = 4
    spare = optimize.plan(swap)
    assert spare["status"] == "plan" and [(s["variable"], s["to"]) for s in spare["recommended"]["steps"]] == [("b", 2), ("a", 0)]
    swap["variables"][0]["max_step"] = swap["variables"][1]["max_step"] = 1                 # one unit at a time: three licences are enough
    swap["constraints"][0]["bound"] = 3
    stepped = optimize.plan(swap)
    assert stepped["status"] == "plan" and [(s["variable"], s["to"]) for s in stepped["recommended"]["steps"]] == [("b", 1), ("a", 1), ("b", 2), ("a", 0)]


def test_a_large_space_uses_the_exact_minimum_cost_solve_and_says_the_frontier_is_partial():
    names = [f"tier{i}" for i in range(6)]
    big = {"schema": SCHEMA,
           "variables": [{"id": f"{n}.units", "type": "instances", "current": 2, "min": 1, "max": 30, "unit_cost": 0.1 * (i + 1)} for i, n in enumerate(names)],
           "stages": [{"id": n, "capacity": [{"variable": f"{n}.units", "coef": 40}], "max_utilization": 0.8, "unit": f"{n}.units", "demand_share": 1 - 0.1 * i}
                      for i, n in enumerate(names)],
           "demand": {"rate": 400, "scenarios": [{"name": "nominal", "factor": 1.0}, {"name": "+25%", "factor": 1.25}]},
           "constraints": [{"id": "total-units", "class": "quota", "op": "<=", "bound": 90, "terms": [{"variable": f"{n}.units"} for n in names]}]}
    out = optimize.plan(big)
    assert out["status"] == "plan" and out["solver"]["space"] == 30 ** 6 and out["solver"]["exact"] is False and "neighbourhood" in out["solver"]["caveat"]
    need = [-(-400 * 1.25 * (1 - 0.1 * i) // (40 * 0.8)) for i in range(6)]            # ceil(demand / (40 * 0.8)) per tier, by hand
    milp = out["solver"]["min_cost_milp"]
    assert milp["proven_optimal"] and [milp["assignment"][f"{n}.units"] for n in names] == need
    assert milp["cost_per_hour"] == pytest.approx(sum(0.1 * (i + 1) * k for i, k in enumerate(need)))
    assert out["cheapest_feasible"]["objectives"]["cost_per_hour"] == pytest.approx(milp["cost_per_hour"])
    assert out["baselines"]["reactive"] is None and out["solver"]["candidates_evaluated"] <= optimize.NEIGHBOURHOOD_MAX * 8


def test_what_is_refused():
    for change, match in (({"schema": "x"}, "schema"), ({"variables": []}, "between 1"), ({"stages": []}, "at least one stage"), ({"demand": {"rate": 0}}, "positive rate"),
                          ({"weights": {"speed": 1}}, "weights"), ({"forbidden": [{"variable": "db.tier", "option": "xl"}]}, "forbidden"),
                          ({"constraints": [{"id": "c", "class": "taste", "op": "<=", "terms": [{"variable": "api.replicas"}]}]}, "class from"),
                          ({"constraints": [{"id": "c", "class": "quota", "op": "<=", "terms": [{"variable": "db.tier"}]}]}, "attribute that every level"),
                          ({"stages": [{"id": "api", "capacity": [{"variable": "api.replicas", "coef": 50}], "max_utilization": 1.0}]}, "strictly between"),
                          ({"stages": [{"id": "api", "capacity": [{"variable": "api.replicas", "coef": 50}], "survive_one_loss": True}]}, "needs a unit")):
        with pytest.raises(Invalid, match=match):
            optimize.plan(problem(**change))
    bad = problem()
    bad["variables"][0]["current"] = 99
    with pytest.raises(Invalid, match="current is one of its levels"):
        optimize.plan(bad)
