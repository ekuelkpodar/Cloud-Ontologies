"""Dependency evaluation: recorded readiness, cycles and targets the tenant has no record of."""

from aci.graph.view import GraphView, Node
from tests.conftest import A, T


def _view(demo):
    return GraphView(demo.db, A, T("10:40"), T("10:40"))


def _node(view, name, cls="Microservice", **attrs):
    view.nodes[name] = Node(name, cls, "test", cls, "declared", True, {"display_name": name, **attrs})
    return name


def _depends(view, a, b, strength="hard"):
    edge = {"subject_id": a, "object_id": b, "predicate": "dependsOn", "assertion_id": f"as-{a}-{b}", "source": "test",
            "value": {"strength": strength}}
    view._out.setdefault(a, []).append(edge)
    view._in.setdefault(b, []).append(edge)


def test_a_recorded_not_ready_member_counts_as_unavailable_and_missing_readiness_as_unknown(demo, ids):
    view = _view(demo)
    assert view.evaluate(ids.booking, "accept-booking")["state"] == "Operational"          # the recorded state is healthy
    not_ready = next(n for n in view.nodes.values() if n.cls == "Pod" and n.attrs.get("ready") is False)
    state = view.evaluate(not_ready.id)
    assert state["state"] == "Unavailable" and "recorded as not ready" in state["reasons"][0]
    ready = next(n for n in view.nodes.values() if n.cls == "Pod" and n.attrs.get("ready") is True)
    assert view.evaluate(ready.id)["state"] == "Operational"
    # K_OF_N over pods: two ready replicas are enough, one ready and one not ready is not, one ready and one unrecorded is unknown
    a, b, c = _node(view, "pod-a", "Pod", ready=True), _node(view, "pod-b", "Pod", ready=True), _node(view, "pod-c", "Pod")
    group = _node(view, "pair", "RedundancyGroup", mode="K_OF_N", k_required=2)
    consumer = _node(view, "consumer")
    _depends(view, consumer, group)

    def members(*names):
        view._out[group] = [{"subject_id": group, "object_id": n, "predicate": "member", "assertion_id": f"m-{n}", "value": {}} for n in names]
        return view.evaluate(consumer)

    assert members(a, b)["state"] == "Operational"
    assert members(a, not_ready.id)["state"] == "Unavailable"
    unknown = members(a, c)
    assert unknown["state"] == "ImpactUnknown" and "some member states unknown" in " ".join(unknown["reasons"])
    assert members(a, b, c)["state"] == "Operational"                                       # two known-ready members satisfy 2 of 3
    # a workload with no ready replica is unavailable; a partly ready one is reported, not judged
    none = _node(view, "deploy-none", "Deployment", ready_replicas=0, spec_replicas=2)
    part = _node(view, "deploy-part", "Deployment", ready_replicas=1, spec_replicas=2)
    assert view.evaluate(none)["state"] == "Unavailable"
    partial = view.evaluate(part)
    assert partial["state"] == "Operational" and "1 of 2 replicas ready" in partial["reasons"][0]


def test_a_healthy_cycle_is_operational_and_a_failure_anywhere_in_it_reaches_every_member(demo):
    view = _view(demo)
    a, b, c, leaf = (_node(view, n) for n in ("cyc-a", "cyc-b", "cyc-c", "cyc-leaf"))
    for x, y in ((a, b), (b, c), (c, a), (c, leaf)):
        _depends(view, x, y)
    for member in (a, b, c):
        healthy = view.evaluate(member)
        assert healthy["state"] == "Operational"
        assert any(r.startswith("dependency cycle through") for r in healthy["reasons"])    # the cycle is reported, not hidden
    for member in (a, b, c):                                                               # the cycle is kept: every member sees the leaf
        assert view.evaluate(member, unavailable={leaf})["state"] == "Unavailable"
        assert view.evaluate(member, unavailable={b if member != b else a})["state"] == "Unavailable"
    assert view.evaluate(leaf, unavailable={a})["state"] == "Operational"                  # direction is kept too
    self_loop = _node(view, "cyc-self")
    _depends(view, self_loop, self_loop)
    assert view.evaluate(self_loop)["state"] == "Operational"


def test_a_dependency_on_something_the_tenant_has_no_record_of_is_unknown_not_healthy(demo):
    view = _view(demo)
    consumer = _node(view, "dangling-consumer")
    _depends(view, consumer, "res-that-does-not-exist")
    hard = view.evaluate(consumer)
    assert hard["state"] == "ImpactUnknown" and "no recorded state" in hard["reasons"][0]
    soft_consumer = _node(view, "dangling-soft")
    _depends(view, soft_consumer, "res-that-does-not-exist", "soft")
    assert view.evaluate(soft_consumer)["state"] == "Degraded"                              # a soft dependency in an unknown state degrades
