"""How this platform would call a counterpart service (enterprise brief W12): a time limit, a bounded number of
retries, an idempotency key and a correlation id on every call, a circuit breaker, a version check on the answer,
and a degraded result instead of an exception when the counterpart is missing.

The transport is injected. Nothing in the repository constructs one that reaches a network, and no counterpart
service is contacted by any test.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field

RETRYABLE = ("timeout", "unavailable", "throttled")


@dataclass
class CircuitBreaker:
    """Opens after `threshold` consecutive failures and stays open for `cooldown_s`; then lets one call through."""
    threshold: int = 3
    cooldown_s: float = 60.0
    failures: int = 0
    opened_at: float | None = None

    def allows(self, now: float) -> bool:
        return self.opened_at is None or now - self.opened_at >= self.cooldown_s

    def record(self, ok: bool, now: float) -> None:
        if ok:
            self.failures, self.opened_at = 0, None
        else:
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_at = now


@dataclass
class Counterpart:
    """One counterpart service. `send(request) -> response` is the injected transport; a response is a dict with
    `status` ("ok", or one of the failure kinds) and, when ok, `contract_version` and `body`."""
    name: str
    send: Callable[[dict], dict]
    accepted_versions: tuple[str, ...]
    max_attempts: int = 3
    timeout_s: float = 5.0
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)

    def call(self, operation: str, payload: dict, *, tenant: str, now: float, correlation_id: str) -> dict:
        """One logical call. The same (tenant, operation, payload) always carries the same idempotency key."""
        key = hashlib.sha256(repr((tenant, operation, sorted(payload.items(), key=str))).encode()).hexdigest()[:32]
        base = {"counterpart": self.name, "operation": operation, "idempotency_key": key, "correlation_id": correlation_id}
        if not self.breaker.allows(now):
            return base | {"ok": False, "degraded": True, "attempts": 0, "reason": "circuit open: the counterpart failed repeatedly and is not being called"}
        attempts, reason = 0, "no attempt made"
        while attempts < max(1, self.max_attempts):
            attempts += 1
            try:
                response = self.send({"operation": operation, "payload": payload, "idempotency_key": key, "correlation_id": correlation_id,
                                      "timeout_s": self.timeout_s, "accept_versions": list(self.accepted_versions)})
            except TimeoutError:
                response = {"status": "timeout"}
            except Exception as exc:                                  # a transport fault is a failed call, never a crash of the caller
                response = {"status": "unavailable", "detail": type(exc).__name__}
            if not isinstance(response, dict) or "status" not in response:
                reason = "malformed response"
                break
            if response["status"] == "ok":
                if response.get("contract_version") not in self.accepted_versions:
                    reason = f"contract version {response.get('contract_version')!r} is not one of {list(self.accepted_versions)}"
                    break
                if not isinstance(response.get("body"), dict):
                    reason = "schema mismatch: the body is not an object"
                    break
                self.breaker.record(True, now)
                return base | {"ok": True, "degraded": False, "attempts": attempts, "contract_version": response["contract_version"], "body": response["body"]}
            reason = str(response["status"])
            if reason not in RETRYABLE:
                break
        self.breaker.record(False, now)
        return base | {"ok": False, "degraded": True, "attempts": attempts, "reason": reason}
