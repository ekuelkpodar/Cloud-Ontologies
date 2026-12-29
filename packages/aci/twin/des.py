"""Discrete-event simulator of the booking path (brief §8.1).

    arrivals → [API queue, bounded, timeout] → pod slot (cpu + cache) → database slot (write, + read on a
    cache miss) → accepted → confirmation queue (bounded) → workers → confirmed

A request holds its pod slot while it waits for and uses the database, so a saturated database
backs up into the pods: adding replicas then stops helping. Accepting a booking and confirming it
are separate outcomes with separate objectives.

A plain binary-heap event loop is used instead of a process-based framework: one run of the
reference workload (~145k requests) takes a few seconds, which the benchmark needs.
Everything is driven by one seeded RNG: the same (config, seed, controller, interventions) gives
the same result bit for bit.
"""

from __future__ import annotations

import heapq
import math
import random
from collections import deque
from typing import Any, TypeGuard

from .config import MODEL_VERSION, ConfigError, connection_budget, digest

ARRIVAL, STAGE1_END, DB_END, WORKER_END, POD_READY, CONTROL, BUCKET, INTERVENE = range(8)
INTERVENTIONS = {"cache_down", "cache_up", "queue_down", "queue_up", "database_down", "database_up", "database_slowdown",
                 "set_replicas", "set_hit_rate", "database_failover", "database_member_down", "database_member_up"}


class Stopped(RuntimeError):
    """Raised when a caller cancels a run or its time budget is spent."""


def percentile(sorted_values: list[float], p: float) -> float | None:
    """Nearest-rank percentile of an ascending list; None when there are no samples."""
    if not sorted_values:
        return None
    k = max(0, min(len(sorted_values) - 1, int(-(-p * len(sorted_values) // 100)) - 1))
    return sorted_values[k]


def modeled_cost(capacity_seconds: float, prices: dict | None) -> dict:
    """Hypothetical rate × modelled pod-seconds. Without a usable rate and currency the cost is unknown: it is not
    assumed to be zero and no currency is converted."""
    kind = "hypothetical rate × modelled pod-seconds; not a billed cost"
    prices = prices or {}
    rate, currency = prices.get("api_pod_hour"), prices.get("currency")
    rate_ok = isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate >= 0
    currency_ok = isinstance(currency, str) and bool(currency)
    if not (rate_ok and currency_ok) or rate is None:
        missing = [name for name, ok in (("api_pod_hour", rate_ok), ("currency", currency_ok)) if not ok]
        return {"amount": None, "currency": currency if currency_ok else None, "status": "unknown",
                "price_table_version": prices.get("version"), "kind": kind,
                "reason": f"the price table has no usable {' or '.join(missing)}; capacity-seconds are still reported"}
    return {"amount": round(capacity_seconds / 3600.0 * float(rate), 6), "currency": currency, "status": "modelled",
            "price_table_version": prices.get("version"), "kind": kind}


def _number(value: Any) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_interventions(interventions) -> None:
    """Refuse a fault the model cannot apply as written, before anything runs. A replica count outside the bounds is
    not refused: the model clamps it like any other scaling request and counts the clamp."""
    if not isinstance(interventions, (list, tuple)):
        raise ConfigError("interventions must be a list")
    for item in interventions:
        def bad(why: str, item=item) -> ConfigError:
            return ConfigError(f"malformed intervention {item!r}: {why}")
        if not isinstance(item, dict) or item.get("kind") not in INTERVENTIONS:
            raise ConfigError(f"unknown or malformed intervention: {item!r}")
        kind, value = item["kind"], item.get("value")
        if set(item) - {"at_s", "kind", "value", "factor"}:
            raise bad(f"unknown fields {sorted(set(item) - {'at_s', 'kind', 'value', 'factor'})}")
        if not _number(item.get("at_s")) or item["at_s"] < 0:
            raise bad("at_s must be a number of seconds, zero or more")
        if kind == "set_replicas" and (not _number(value) or value != int(value)):
            raise bad("value must be a whole number of replicas")
        if kind == "set_hit_rate" and (not _number(value) or not 0 <= value <= 1):
            raise bad("value must be a hit rate between 0 and 1")
        if kind == "database_failover" and value is not None and (not _number(value) or value < 0):
            raise bad("value must be a failover time in seconds, zero or more")
        if "factor" in item and (kind != "database_slowdown" or not _number(item["factor"]) or item["factor"] <= 0):
            raise bad("factor applies to database_slowdown only and must be a number above 0")


def simulate(config: dict, *, seed: int = 0, controller=None, interventions: list[dict] | tuple = (), bucket_s: float = 15.0,
             max_events: int = 30_000_000, enforce_budget: bool = True, should_stop=None) -> dict:
    api, cache, db, wk, wl = config["api"], config["cache"], config["database"], config["workers"], config["workload"]
    budget = connection_budget(config)
    if enforce_budget and not budget.within_budget:
        raise ConfigError("configuration violates the database connection budget: " + "; ".join(budget.explain()))
    check_interventions(interventions)
    rng = random.Random(seed)
    # Demand has its own stream: with one stream, the first scaling decision that changes the order of service draws
    # would also change every later arrival, and two controllers run on "the same seed" would face different demand.
    arrival_rng = random.Random(f"{seed}/arrivals")
    distribution = config["service_time_distribution"]
    shape = 1.0 / max(1e-6, float(config.get("service_time_cv", 0.5))) ** 2   # gamma shape from the coefficient of variation
    poisson = config["arrival_process"] == "poisson"
    duration, warmup = float(wl["duration_s"]), float(wl["warmup_s"])
    segments = [(float(s["start_s"]), float(s["rate_rps"])) for s in wl["segments"]]
    conc, timeout, q_limit = api["concurrency_per_pod"], float(api["request_timeout_s"]), api["queue_limit"]
    cpu_s, hit_s, miss_s, write_s = api["cpu_ms"] / 1000, cache["hit_ms"] / 1000, cache["miss_read_ms"] / 1000, db["write_ms"] / 1000
    db_c, worker_mean = db["concurrent_queries"], (1.0 / wk["rate_per_worker_rps"]) if wk["count"] else 0.0
    max_retries, retry_p, backoff = config["retries"]["max_retries"], config["retries"]["probability"], config["retries"]["backoff_s"]
    lo, hi, step = api["min_replicas"], api["max_replicas"], api["max_step"]
    max_by_budget = budget.max_api_pods if budget.max_api_pods is not None else budget.max_api_pods_api_only
    interval, delay = float(config["control"]["interval_s"]), float(config["control"]["observation_delay_s"])

    if distribution == "exponential":
        draw = lambda mean: rng.expovariate(1.0 / mean) if mean > 0 else 0.0  # noqa: E731
    elif distribution == "gamma":
        draw = lambda mean: rng.gammavariate(shape, mean / shape) if mean > 0 else 0.0  # noqa: E731
    else:
        draw = lambda mean: mean  # noqa: E731

    heap: list = []
    seq = 0

    def push(t: float, kind: int, payload=None):
        nonlocal seq
        seq += 1
        heapq.heappush(heap, (t, seq, kind, payload))

    # ---- state
    ready = api["ready_pods"]
    desired = ready
    starting: list[float] = []           # ready-times of pods that are starting
    busy = 0                             # requests holding a pod slot
    api_q: deque = deque()               # (arrival time, attempt)
    db_busy = 0
    db_q: deque = deque()                # (arrival time, attempt) holding a pod slot, waiting for the database
    conf_q: deque = deque()              # enqueue times
    workers_busy = 0
    hit_rate, cache_up, queue_up, db_up, db_slow = cache["hit_rate"], True, True, True, 1.0
    # Database availability has three independent causes: an operator-style outage (database_down), a failover in
    # progress, and too few members for the write quorum. The service is up only when none of them holds.
    db_members = int(db.get("members", 1))
    db_quorum = int(db.get("quorum", 1))
    db_standby = bool(db.get("standby", 0))
    db_failover_s = float(db.get("failover_time_s", 30.0))
    db_forced_down, db_failing_over, db_members_up = False, False, db_members
    failovers: list[dict] = []
    state_seconds = {"available": 0.0, "degraded": 0.0, "unavailable": 0.0}
    state_since = 0.0

    def dependency_state() -> str:
        if not db_up:
            return "unavailable"                      # the database is a hard dependency of accepting a booking
        if not cache_up or not queue_up or db_slow > 1.0 or db_members_up < db_members:
            return "degraded"                         # a soft dependency is missing, or redundancy is reduced
        return "available"

    def account_state(now: float):
        nonlocal state_since
        state_seconds[dependency_state()] += max(0.0, min(now, duration) - state_since)
        state_since = min(now, duration)

    read_share = float(config["workload"].get("read_only_fraction") or 0.0)
    mix_rng = random.Random(f"{seed}/mix")
    c = dict(arrivals=0, retries=0, completed=0, rejected=0, timed_out=0, failed_dependency=0, published=0, unpublished=0, read_only_completed=0,
             confirmation_rejected=0, confirmed=0, budget_clamps=0, scale_events=0, events=0)
    latencies: list[float] = []          # ms, completed requests that arrived after warm-up
    conf_sojourn: list[float] = []       # s
    bucket: dict[str, Any] = dict(arrivals=0, completed=0, rejected=0, timed_out=0, failed=0, lat=[])
    series: list[dict] = []
    obs_log: list[dict] = []             # per control interval, for delayed observation
    interval_arrivals = 0
    interval_lat: list[float] = []
    capacity_seconds = 0.0
    last_cap_t = 0.0
    max_conf_age = 0.0
    scale_log: list[dict] = []

    def account_capacity(t: float):
        nonlocal capacity_seconds, last_cap_t
        capacity_seconds += desired * (t - last_cap_t)
        last_cap_t = t

    def next_arrival(t: float):
        """Next arrival after t for the piecewise-constant rate (memoryless restart at a segment boundary)."""
        while t < duration:
            rate, boundary = 0.0, duration
            for start, r in segments:
                if start <= t:
                    rate = r
                elif start < boundary:
                    boundary = start
                    break
            if rate <= 0:
                t = boundary
                continue
            gap = arrival_rng.expovariate(rate) if poisson else 1.0 / rate
            if t + gap < boundary:
                return t + gap
            if not poisson:
                return boundary if boundary < duration else None
            t = boundary
        return None

    def maybe_retry(t: float, attempt: int):
        if attempt < max_retries and rng.random() < retry_p:
            c["retries"] += 1
            push(t + backoff, ARRIVAL, attempt + 1)

    def start_service(t: float, arrived: float, attempt: int):
        nonlocal busy
        busy += 1
        hit = cache_up and rng.random() < hit_rate
        # request mix: a read-only request (a rate lookup) does no booking write and publishes no confirmation. Its kind
        # comes from its own stream, so a mix of zero leaves every other draw exactly as it was.
        read_only = read_share > 0 and mix_rng.random() < read_share
        push(t + draw(cpu_s) + (hit_s if hit else 0.0), STAGE1_END, (arrived, attempt, hit, read_only))

    def fill_slots(t: float):
        slots = ready * conc
        while api_q and busy < slots:
            arrived, attempt = api_q.popleft()
            if t - arrived > timeout:
                c["timed_out"] += 1
                bucket["timed_out"] += 1
                maybe_retry(t, attempt)
                continue
            start_service(t, arrived, attempt)

    def start_db(t: float, arrived: float, attempt: int, hit: bool, read_only: bool = False):
        nonlocal db_busy
        db_busy += 1
        push(t + ((0.0 if read_only else draw(write_s)) + (0.0 if hit else draw(miss_s))) * db_slow, DB_END, (arrived, attempt, read_only))

    def complete(t: float, arrived: float, read_only: bool):
        nonlocal busy
        busy -= 1
        c["completed"] += 1
        bucket["completed"] += 1
        ms = (t - arrived) * 1000.0
        bucket["lat"].append(ms)
        interval_lat.append(ms)
        if arrived >= warmup:
            latencies.append(ms)
        if read_only:
            c["read_only_completed"] += 1
        elif not queue_up:
            c["unpublished"] += 1
        elif len(conf_q) >= config["confirmation_queue"]["limit"]:
            c["confirmation_rejected"] += 1
        else:
            c["published"] += 1
            conf_q.append(t)
            start_worker(t)
        fill_slots(t)

    def start_worker(t: float):
        nonlocal workers_busy
        while conf_q and workers_busy < wk["count"]:
            enq = conf_q.popleft()
            workers_busy += 1
            push(t + draw(worker_mean), WORKER_END, enq)

    def set_desired(t: float, want: int, source: str):
        nonlocal desired, ready
        want = max(lo, min(hi, want))
        if want > desired + step:
            want = desired + step
        elif want < desired - step:
            want = desired - step
        if want > max_by_budget:
            c["budget_clamps"] += 1
            want = max_by_budget
        if want == desired:
            return
        account_capacity(t)
        if want > desired:
            for _ in range(want - desired):
                starting.append(t + api["readiness_delay_s"])
                push(t + api["readiness_delay_s"], POD_READY)
        else:
            drop = desired - want
            while drop and starting:
                starting.pop()
                drop -= 1
            ready -= drop   # removed pods take no new requests; in-flight work finishes
        scale_log.append({"t": round(t, 3), "from": desired, "to": want, "source": source})
        c["scale_events"] += 1
        desired = want

    first = next_arrival(0.0)
    if first is not None:
        push(first, ARRIVAL, 0)
    t_ctrl = interval
    while t_ctrl <= duration:
        push(t_ctrl, CONTROL)
        t_ctrl += interval
    t_b = bucket_s
    while t_b <= duration + 1e-9:
        push(t_b, BUCKET)
        t_b += bucket_s
    for item in sorted(interventions, key=lambda i: float(i["at_s"])):
        push(float(item["at_s"]), INTERVENE, item)

    t = prev_t = busy_area = 0.0
    while heap:
        if heap[0][0] > duration + 1e-9:
            break                # events after the end stay scheduled (retries among them are counted as pending)
        t, _, kind, payload = heapq.heappop(heap)
        busy_area += busy * (t - prev_t)          # pod-slot busy time, for the interval-mean utilisation the controllers see
        prev_t = t
        c["events"] += 1
        if should_stop is not None and c["events"] % 20_000 == 0 and should_stop():
            raise Stopped("simulation stopped on request")
        if c["events"] > max_events:
            raise RuntimeError("event budget exhausted: simulation stopped to avoid an unbounded loop")
        if kind == ARRIVAL:
            attempt = payload
            if attempt == 0:
                c["arrivals"] += 1
                nxt = next_arrival(t)
                if nxt is not None:
                    push(nxt, ARRIVAL, 0)
            bucket["arrivals"] += 1
            interval_arrivals += 1
            if busy < ready * conc and not api_q:
                start_service(t, t, attempt)
            elif len(api_q) >= q_limit:
                c["rejected"] += 1
                bucket["rejected"] += 1
                maybe_retry(t, attempt)
            else:
                api_q.append((t, attempt))
        elif kind == STAGE1_END:
            arrived, attempt, hit, read_only = payload
            if read_only and hit:
                complete(t, arrived, True)          # answered from the cache: the database is not involved
            elif not db_up:
                busy -= 1
                c["failed_dependency"] += 1
                bucket["failed"] += 1
                maybe_retry(t, attempt)
                fill_slots(t)
            elif db_busy < db_c:
                start_db(t, arrived, attempt, hit, read_only)
            else:
                db_q.append((arrived, attempt, hit, read_only))
        elif kind == DB_END:
            arrived, attempt, read_only = payload
            db_busy -= 1
            if db_q:
                start_db(t, *db_q.popleft())
            complete(t, arrived, read_only)
        elif kind == WORKER_END:
            workers_busy -= 1
            c["confirmed"] += 1
            conf_sojourn.append(t - payload)
            start_worker(t)
        elif kind == POD_READY:
            if starting and starting[0] <= t + 1e-9:
                starting.pop(0)
                ready += 1
                fill_slots(t)
        elif kind == CONTROL:
            lat = sorted(interval_lat)
            obs_log.append({"t": t, "arrival_rps": interval_arrivals / interval, "p95_ms": percentile(lat, 95), "queue": len(api_q),
                            "utilization": min(1.0, busy_area / (ready * conc * interval)) if ready else None, "ready": ready, "desired": desired,
                            "confirmation_queue": len(conf_q)})
            interval_arrivals, interval_lat, busy_area = 0, [], 0.0
            if controller is not None:
                visible = [o for o in obs_log if o["t"] <= t - delay + 1e-9]
                want = controller.decide({"t": t, "ready": ready, "desired": desired, "starting": len(starting),
                                          "observed": visible[-1] if visible else None, "history": visible})
                if want is not None:
                    set_desired(t, int(want), getattr(controller, "name", "controller"))
        elif kind == BUCKET:
            lat = sorted(bucket["lat"])
            age = (t - conf_q[0]) if conf_q else 0.0
            max_conf_age = max(max_conf_age, age) if t >= warmup else max_conf_age
            series.append({"t": round(t, 3), "arrivals": bucket["arrivals"], "arrival_rps": bucket["arrivals"] / bucket_s,
                           "completed": bucket["completed"], "rejected": bucket["rejected"], "timed_out": bucket["timed_out"],
                           "failed": bucket["failed"], "p50_ms": percentile(lat, 50), "p95_ms": percentile(lat, 95),
                           "queue": len(api_q), "in_flight": busy, "ready_pods": ready, "desired_pods": desired,
                           "db_in_use": db_busy, "db_waiting": len(db_q), "confirmation_queue": len(conf_q), "confirmation_age_s": age})
            bucket = dict(arrivals=0, completed=0, rejected=0, timed_out=0, failed=0, lat=[])
        elif kind == INTERVENE:
            what = payload["kind"]
            account_state(t)                          # close the interval spent in the state that held until now
            if what == "database_failover":
                event = {"at_s": t, "standby": db_standby, "restored_at_s": None, "failed_requests_before": c["failed_dependency"]}
                failovers.append(event)
                db_failing_over = True
                if db_standby:
                    wait = float(payload["value"]) if payload.get("value") is not None else db_failover_s
                    push(t + max(0.0, wait), INTERVENE, {"kind": "_failover_complete", "event": len(failovers) - 1})
            elif what == "_failover_complete":
                db_failing_over = False
                failovers[payload["event"]]["restored_at_s"] = t
                failovers[payload["event"]]["failed_requests_during"] = c["failed_dependency"] - failovers[payload["event"]].pop("failed_requests_before")
            elif what == "database_member_down":
                db_members_up = max(0, db_members_up - 1)
            elif what == "database_member_up":
                db_members_up = min(db_members, db_members_up + 1)
            elif what == "cache_down":
                cache_up = False
            elif what == "cache_up":
                cache_up = True
            elif what == "queue_down":
                queue_up = False
            elif what == "queue_up":
                queue_up = True
            elif what == "database_down":
                db_forced_down = True
            elif what == "database_up":
                db_forced_down = False
                if db_failing_over:                   # an explicit restore also ends a failover that had no standby to complete it
                    db_failing_over = False
                    for event in failovers:
                        if event["restored_at_s"] is None:
                            event["restored_at_s"] = t
                            event["failed_requests_during"] = c["failed_dependency"] - event.pop("failed_requests_before")
            elif what == "database_slowdown":
                db_slow = float(payload.get("factor", 1.0))
            elif what == "set_hit_rate":
                hit_rate = min(1.0, max(0.0, float(payload["value"])))
            elif what == "set_replicas":
                set_desired(t, int(payload["value"]), "intervention")
            db_up = not db_forced_down and not db_failing_over and db_members_up >= db_quorum
    account_capacity(duration)
    account_state(duration)
    for event in failovers:
        if event["restored_at_s"] is None:
            event["failed_requests_during"] = c["failed_dependency"] - event.pop("failed_requests_before")
        event["outage_s"] = (duration if event["restored_at_s"] is None else event["restored_at_s"]) - event["at_s"]
        event["restored_within_run"] = event["restored_at_s"] is not None

    attempts = c["arrivals"] + c["retries"]
    pending_retries = sum(1 for e in heap if e[2] == ARRIVAL and e[3] > 0)
    accounted = c["completed"] + c["rejected"] + c["timed_out"] + c["failed_dependency"] + len(api_q) + busy
    latencies.sort()
    slo_ms, slo_age = config["slo"]["accept_p95_ms"], config["slo"]["confirmation_queue_age_s"]
    measured = [s for s in series if s["t"] - bucket_s >= warmup - 1e-9]
    bad = [s for s in measured if (s["p95_ms"] is not None and s["p95_ms"] > slo_ms) or s["rejected"] or s["timed_out"] or s["failed"]
           or s["confirmation_age_s"] > slo_age]
    accept_bad = [s for s in measured if (s["p95_ms"] is not None and s["p95_ms"] > slo_ms) or s["rejected"] or s["timed_out"] or s["failed"]]
    allowed_outside = float(config["slo"].get("max_time_outside_fraction", 0.0)) * len(measured) * bucket_s
    failures = sum(s["rejected"] + s["timed_out"] + s["failed"] for s in measured)
    burst_end = max((start for start, _ in segments), default=0.0)
    recovered_at = None
    for i, s in enumerate(series):
        if s["t"] - bucket_s >= burst_end - 1e-9:
            window = series[i:i + 2]
            if len(window) == 2 and all(w["queue"] == 0 and (w["p95_ms"] is None or w["p95_ms"] <= slo_ms) and not w["timed_out"] and not w["rejected"]
                                        for w in window):
                recovered_at = s["t"] - bucket_s
                break
    post = sum(s["arrivals"] for s in measured)
    cal = config["calibration"]
    peak = max((r for _, r in segments), default=0.0)
    out_of_range = []
    if not (cal["valid_arrival_rate_rps"][0] <= peak <= cal["valid_arrival_rate_rps"][1]):
        out_of_range.append(f"peak demand {peak:g} requests/s is outside the range the defaults were set for {cal['valid_arrival_rate_rps']}")
    peak_pods = max([api["ready_pods"]] + [s["to"] for s in scale_log])
    if not (cal["valid_api_pods"][0] <= peak_pods <= cal["valid_api_pods"][1]):
        out_of_range.append(f"{peak_pods} API pods is outside the modelled range {cal['valid_api_pods']}")
    return {
        "model": "discrete-event", "model_version": MODEL_VERSION, "seed": seed, "config_digest": digest(config),
        "controller": getattr(controller, "name", "none") if controller is not None else "none",
        "interventions": list(interventions), "duration_s": duration, "warmup_s": warmup, "bucket_s": bucket_s,
        "counters": c | {"attempts": attempts, "queued_at_end": len(api_q), "in_flight_at_end": busy, "pending_retries_at_end": pending_retries,
                         "confirmation_queue_at_end": len(conf_q), "confirmations_in_progress_at_end": workers_busy},
        "conservation": {"attempts": attempts, "accounted": accounted + pending_retries * 0, "holds": attempts - pending_retries == accounted,
                         "identity": "arrivals + retries − retries still scheduled = completed + rejected + timed_out + failed_dependency + queued + in_flight",
                         "confirmation_holds": c["completed"] == c["published"] + c["unpublished"] + c["confirmation_rejected"] + c["read_only_completed"]
                         and c["published"] == c["confirmed"] + len(conf_q) + workers_busy},
        "metrics": {
            "latency_ms": {"p50": percentile(latencies, 50), "p95": percentile(latencies, 95), "p99": percentile(latencies, 99),
                           "samples": len(latencies)},
            "failed_request_fraction": (failures / post) if post else None,
            "failed_request_denominator": post,
            "time_outside_slo_s": len(bad) * bucket_s, "measured_window_s": len(measured) * bucket_s,
            "max_confirmation_queue_age_s": max_conf_age,
            "confirmation_sojourn_p95_s": percentile(sorted(conf_sojourn), 95),
            "time_to_recover_s": None if recovered_at is None else max(0.0, recovered_at - burst_end),
            "capacity_seconds": capacity_seconds, "scale_events": c["scale_events"],
            "modeled_cost": modeled_cost(capacity_seconds, config.get("price_table")),
            # Objective: P95 over the measured window within the limit, no failed request, and at most the configured share of
            # 15-second buckets above the limit (a single noisy bucket is not a breach; a sustained excursion is).
            "accept_time_outside_s": len(accept_bad) * bucket_s, "allowed_time_outside_s": allowed_outside,
            "accept_slo_met": failures == 0 and (not latencies or percentile(latencies, 95) <= slo_ms) and len(accept_bad) * bucket_s <= allowed_outside,
            "confirmation_slo_met": max_conf_age <= slo_age and c["unpublished"] == 0 and c["confirmation_rejected"] == 0,
        },
        "scale_log": scale_log, "series": series,
        "dependencies": {
            "state_seconds": state_seconds,
            "unknown_seconds": 0.0,
            "definitions": {"available": "every dependency up and no redundancy lost",
                            "degraded": "the cache or the confirmation queue is down, the database is slowed, or a database member is "
                                        "down while the write quorum still holds",
                            "unavailable": "the database, a hard dependency, cannot serve: forced down, failing over, or below its write quorum",
                            "unknown": "not produced by the simulator, which sets every component's state itself; unknown arises in the "
                                       "graph when a source cannot say"},
            "database": {"members": db_members, "write_quorum": db_quorum, "members_up_at_end": db_members_up, "standby": db_standby,
                         "failover_time_s": db_failover_s},
            "failovers": failovers,
        },
        "outside_calibrated_range": out_of_range,
        "data_label": "synthetic simulation output (not a measurement)",
        "limitations": [
            "All parameters are synthetic laboratory assumptions (calibration status: " + cal["status"] + ").",
            "Workers do not contend for database query slots in this model.",
            "A short synthetic run says nothing about annual availability; none is reported.",
            "Failover is a fixed outage of the configured length; replication lag, lost writes and split-brain are not modelled.",
            "A quorum is counted from member-down and member-up events; members do not differ in load or latency.",
        ],
    }
