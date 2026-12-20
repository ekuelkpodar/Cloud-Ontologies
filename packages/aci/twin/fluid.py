"""Deterministic fluid reference model (brief §8.1). No randomness, no per-request state.

Used for (a) the reference invariants, (b) fast planning inside the receding-horizon controller.
It is a mean-value model: it has no latency distribution and says so.
"""

from __future__ import annotations

from typing import Any

from .config import database_rate_rps, pod_rate_rps, rate_at


def fluid_backlog(arrival_rps: float, capacity_rps: float, seconds: float, initial: float = 0.0) -> float:
    """Backlog of an unbounded fluid queue after `seconds` of constant arrival and capacity."""
    return max(0.0, initial + (arrival_rps - capacity_rps) * seconds)


def run_fluid(config: dict, *, replicas_plan=None, hit_rate: float | None = None, dt: float = 1.0, bounded: bool = True,
              demand=None, start_s: float = 0.0, duration_s: float | None = None, initial_backlog: float = 0.0,
              initial_ready: int | None = None, pending_ready: list[float] | None = None, initial_confirmation_backlog: float = 0.0) -> dict:
    """Integrate the fluid model. `replicas_plan(t) -> desired replicas` (default: constant).
    `demand(t) -> requests/s` (default: the configured segments). Scale-ups become ready after the readiness delay."""
    api, wk = config["api"], config["workers"]
    duration = config["workload"]["duration_s"] if duration_s is None else duration_s
    mu_pod = pod_rate_rps(config, hit_rate)
    mu_db = database_rate_rps(config, hit_rate)
    mu_workers = wk["count"] * wk["rate_per_worker_rps"]
    ready = api["ready_pods"] if initial_ready is None else initial_ready
    pending = sorted(pending_ready or [])     # times at which already-requested pods become ready
    desired = ready + len(pending)
    q, cq, t = float(initial_backlog), float(initial_confirmation_backlog), start_s
    limit = api["queue_limit"] if bounded else float("inf")
    arrived = served = rejected = confirmed = 0.0
    capacity_seconds = 0.0
    series: list[dict[str, Any]] = []
    steps = int(round(duration / dt))
    for _ in range(steps):
        if replicas_plan is not None:
            want = int(replicas_plan(t))
            if want > desired:
                pending += [t + api["readiness_delay_s"]] * (want - desired)
            elif want < desired:
                drop = desired - want
                while drop and pending:
                    pending.pop()
                    drop -= 1
                ready -= drop
            desired = want
        while pending and pending[0] <= t:
            pending.pop(0)
            ready += 1
        lam = demand(t) if demand is not None else rate_at(config, t)
        capacity = min(ready * mu_pod, mu_db)
        inflow = lam * dt
        can_serve = capacity * dt
        out = min(q + inflow, can_serve)
        q_next = q + inflow - out
        rej = max(0.0, q_next - limit)
        q_next -= rej
        cq_in = out
        cq_out = min(cq + cq_in, mu_workers * dt)
        cq = cq + cq_in - cq_out
        arrived, served, rejected, confirmed = arrived + inflow, served + out, rejected + rej, confirmed + cq_out
        capacity_seconds += desired * dt
        q = q_next
        t += dt
        series.append({"t": round(t, 6), "arrival_rps": lam, "capacity_rps": capacity, "ready_pods": ready, "desired_pods": desired,
                       "backlog": q, "wait_s": q / capacity if capacity > 0 else None,
                       "confirmation_backlog": cq, "confirmation_age_s": cq / mu_workers if mu_workers > 0 else None})
    return {"model": "fluid", "dt": dt, "arrived": arrived, "served": served, "rejected": rejected, "backlog": q,
            "confirmed": confirmed, "confirmation_backlog": cq, "capacity_seconds": capacity_seconds,
            "max_backlog": max((s["backlog"] for s in series), default=0.0),
            "max_wait_s": max((s["wait_s"] or 0.0 for s in series), default=0.0),
            "max_confirmation_age_s": max((s["confirmation_age_s"] or 0.0 for s in series), default=0.0),
            "final_ready": ready, "final_pending": pending, "series": series,
            "limitations": ["mean-value model: no latency percentiles, no variability"]}
