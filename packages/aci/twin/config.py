"""Twin configuration: transparent, editable, versioned (brief §8.1)."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache

import yaml

from ucio.paths import fixtures_dir

# 1.1.0: arrivals are drawn from their own random stream, so runs with the same seed face identical demand whatever the
# controller does. Results for a given seed differ from 1.0.0; manifests written by 1.0.0 do not replay to the same digest.
# 1.2.0: database failover, write quorum and dependency-state accounting. Existing scenarios behave as before, but the
# configuration gained keys and results gained a section, so digests differ from 1.1.0.
MODEL_VERSION = "twin-1.3.0"
ALLOWED_OVERRIDES = {
    "api.ready_pods": (int, 0, 50), "api.concurrency_per_pod": (int, 1, 16), "api.cpu_ms": (float, 1, 5000),
    "api.pool_size_per_pod": (int, 1, 64), "api.readiness_delay_s": (float, 0, 600), "api.request_timeout_s": (float, 0.05, 120),
    "api.queue_limit": (int, 0, 10_000_000), "cache.hit_rate": (float, 0, 1), "cache.hit_ms": (float, 0, 1000),
    "cache.miss_read_ms": (float, 0, 5000), "database.write_ms": (float, 0.1, 5000), "database.concurrent_queries": (int, 1, 512),
    "database.connection_limit": (int, 1, 100000), "database.reserved_connections": (int, 0, 100000),
    "database.members": (int, 1, 9), "database.quorum": (int, 1, 9), "database.standby": (int, 0, 1), "database.failover_time_s": (float, 0, 3600),
    "workers.count": (int, 0, 64), "workers.rate_per_worker_rps": (float, 0.1, 10000), "workers.pool_size_per_pod": (int, 0, 64),
    "confirmation_queue.limit": (int, 0, 100_000_000), "retries.max_retries": (int, 0, 5), "retries.probability": (float, 0, 1),
    "retries.backoff_s": (float, 0.01, 60), "workload.duration_s": (float, 1, 7200), "workload.warmup_s": (float, 0, 3600),
    "workload.read_only_fraction": (float, 0, 1),
    "control.interval_s": (float, 1, 600), "control.observation_delay_s": (float, 0, 600),
}
RATE_SCALE_RANGE = (0.1, 3.0)
ENUM_OVERRIDES = {"service_time_distribution": {"gamma", "exponential", "deterministic"}, "arrival_process": {"poisson", "deterministic"}}


class ConfigError(ValueError):
    pass


@lru_cache(maxsize=1)
def _reference() -> dict:
    return yaml.safe_load((fixtures_dir() / "twin" / "reference-workload.yaml").read_text(encoding="utf-8"))


def reference_config() -> dict:
    return copy.deepcopy(_reference())


def apply_overrides(config: dict, overrides: dict) -> dict:
    """Copy-on-write: returns a new config; the input is never modified. Unknown keys are refused."""
    out = copy.deepcopy(config)
    for key, value in overrides.items():
        if key == "workload.segments":
            if not isinstance(value, list) or not value or len(value) > 50:
                raise ConfigError("workload.segments must be a non-empty list of at most 50 segments")
            segments = []
            def number(v) -> bool:
                return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")
            for seg in value:
                if not isinstance(seg, dict) or set(seg) != {"start_s", "rate_rps"} or not number(seg["start_s"]) or not number(seg["rate_rps"]) \
                        or not (0 <= seg["rate_rps"] <= 100000) or seg["start_s"] < 0:
                    raise ConfigError("each segment is {start_s ≥ 0, rate_rps in [0, 100000]}")
                segments.append({"start_s": float(seg["start_s"]), "rate_rps": float(seg["rate_rps"])})
            if segments[0]["start_s"] != 0 or any(a["start_s"] >= b["start_s"] for a, b in zip(segments, segments[1:], strict=False)):
                raise ConfigError("segments must start at 0 and be strictly increasing")
            out["workload"]["segments"] = segments
            continue
        if key == "service_time_cv":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0.05 <= value <= 3):
                raise ConfigError("service_time_cv must be a number in [0.05, 3]")
            out[key] = float(value)
            continue
        if key == "workload.rate_scale":
            # demand as a whole, relative to the configuration being forked: every segment's rate is multiplied
            low, high = RATE_SCALE_RANGE
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not (low <= value <= high):
                raise ConfigError(f"workload.rate_scale must be a number in [{low}, {high}]")
            out["workload"]["segments"] = [{**seg, "rate_rps": round(seg["rate_rps"] * float(value), 6)} for seg in out["workload"]["segments"]]
            out["workload"]["rate_scale_applied"] = round(out["workload"].get("rate_scale_applied", 1.0) * float(value), 6)
            continue
        if key in ENUM_OVERRIDES:
            if value not in ENUM_OVERRIDES[key]:
                raise ConfigError(f"{key} must be one of {sorted(ENUM_OVERRIDES[key])}")
            out[key] = value
            continue
        if key not in ALLOWED_OVERRIDES:
            raise ConfigError(f"'{key}' is not an editable twin parameter")
        kind, low, high = ALLOWED_OVERRIDES[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not (low <= value <= high):
            raise ConfigError(f"{key} must be a number in [{low}, {high}]")
        section, name = key.split(".")
        out[section][name] = kind(value)
    if out["database"].get("quorum", 1) > out["database"].get("members", 1):
        raise ConfigError("database.quorum cannot exceed database.members")
    return out


def digest(config: dict) -> str:
    return "sha256:" + hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def rate_at(config: dict, t: float) -> float:
    rate = 0.0
    for seg in config["workload"]["segments"]:
        if seg["start_s"] <= t:
            rate = seg["rate_rps"]
    return rate


# ------------------------------------------------------------------ model arithmetic (unit-tested)
def mean_service_ms(config: dict, hit_rate: float | None = None) -> dict:
    h = config["cache"]["hit_rate"] if hit_rate is None else hit_rate
    cache = h * config["cache"]["hit_ms"]
    db = config["database"]["write_ms"] + (1 - h) * config["cache"]["miss_read_ms"]
    return {"cpu_ms": config["api"]["cpu_ms"], "cache_ms": cache, "database_ms": db, "total_ms": config["api"]["cpu_ms"] + cache + db}


def pod_rate_rps(config: dict, hit_rate: float | None = None) -> float:
    """Requests/s one ready pod completes when nothing else binds."""
    return config["api"]["concurrency_per_pod"] * 1000.0 / mean_service_ms(config, hit_rate)["total_ms"]


def database_rate_rps(config: dict, hit_rate: float | None = None) -> float:
    """Requests/s the database can carry for the booking path (its concurrency over database time per request)."""
    return config["database"]["concurrent_queries"] * 1000.0 / mean_service_ms(config, hit_rate)["database_ms"]


@dataclass(frozen=True)
class ConnectionBudget:
    limit: int
    reserved: int
    available: int
    api_pool: int
    worker_pools: int | None      # None = unknown
    api_pods: int
    used: int
    max_api_pods_api_only: int    # upper bound if only API pods consumed the budget
    max_api_pods: int | None      # bound once worker pools are counted (None if those are unknown)
    within_budget: bool

    def explain(self) -> list[str]:
        lines = [f"{self.limit} connections − {self.reserved} reserved = {self.available} available",
                 f"each API pod reserves a pool of {self.api_pool}: {self.available} ÷ {self.api_pool} = "
                 f"{self.available / self.api_pool:g} → at most {self.max_api_pods_api_only} full pools if only API pods used the budget"]
        if self.worker_pools is None:
            lines.append("worker pool reservations are unknown: the API-only figure is an upper bound, not a safe limit")
        else:
            lines.append(f"worker pools reserve {self.worker_pools}: ({self.available} − {self.worker_pools}) ÷ {self.api_pool} = "
                         f"{(self.available - self.worker_pools) / self.api_pool:g} → at most {self.max_api_pods} API pods")
        lines.append(f"{self.api_pods} API pods need {self.api_pods * self.api_pool}"
                     + (f" + {self.worker_pools} = {self.used}" if self.worker_pools is not None else "")
                     + f" of {self.available}: {'within' if self.within_budget else 'EXCEEDS'} the budget")
        return lines


def connection_budget(config: dict, api_pods: int | None = None, workers_known: bool = True) -> ConnectionBudget:
    db, api, workers = config["database"], config["api"], config["workers"]
    available = db["connection_limit"] - db["reserved_connections"]
    pods = api["ready_pods"] if api_pods is None else api_pods
    worker_pools = workers["count"] * workers["pool_size_per_pod"] if workers_known else None
    used = pods * api["pool_size_per_pod"] + (worker_pools or 0)
    return ConnectionBudget(db["connection_limit"], db["reserved_connections"], available, api["pool_size_per_pod"], worker_pools, pods, used,
                            available // api["pool_size_per_pod"],
                            (available - worker_pools) // api["pool_size_per_pod"] if worker_pools is not None else None,
                            used <= available)
