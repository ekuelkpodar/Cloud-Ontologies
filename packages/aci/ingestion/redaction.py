"""Field allowlisting and redaction (brief §6.2). Runs before anything is stored.

Raw evidence is kept only after allowlisting. Secrets, customer payloads, credentials,
Terraform sensitive values and Kubernetes Secret contents are forbidden; a record whose
kind is itself secret material is rejected, not stored redacted.
"""

from __future__ import annotations

import re

FORBIDDEN_KINDS = frozenset({"v1/Secret", "Secret", "AWS::SecretsManager::Secret::Value"})
FORBIDDEN_KEY = re.compile(
    r"(secret|password|passwd|token|credential|private[_-]?key|api[_-]?key|access[_-]?key|connection[_-]?string|"
    r"(?<![a-z])sas(?![a-z])|client[_-]?secret|authorization|cookie|user[_-]?data|sensitive[_-]?values?|stringdata|payload|body)", re.IGNORECASE)
SECRET_VALUE = re.compile(
    r"(AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.|"
    r"(?i:password|secret|token)\s*[=:]\s*\S+)")
REDACTED = "[REDACTED]"


class ForbiddenRecord(ValueError):
    pass


def _scrub(value, counters: dict):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if FORBIDDEN_KEY.search(str(key)):
                counters["dropped_keys"] += 1
                continue
            out[key] = _scrub(item, counters)
        return out
    if isinstance(value, list):
        return [_scrub(item, counters) for item in value]
    if isinstance(value, str) and SECRET_VALUE.search(value):
        counters["redacted_values"] += 1
        return REDACTED
    return value


def redact_attributes(native_kind: str, attributes: dict, allowlist: set[str] | None) -> tuple[dict, dict]:
    """Return (clean attributes, counters). `allowlist=None` means "no mapping": keep nothing."""
    if native_kind in FORBIDDEN_KINDS:
        raise ForbiddenRecord("records of secret material are never ingested")
    counters = {"dropped_keys": 0, "redacted_values": 0, "not_allowlisted": 0}
    kept = {}
    for key, value in attributes.items():
        if allowlist is None or key not in allowlist:
            counters["not_allowlisted"] += 1
            continue
        if FORBIDDEN_KEY.search(key):
            counters["dropped_keys"] += 1
            continue
        kept[key] = _scrub(value, counters)
    return kept, counters


def redact_diagnostic(text: str, limit: int = 240) -> str:
    """Diagnostics for quarantine: no payload values, bounded length."""
    return SECRET_VALUE.sub(REDACTED, text)[:limit]
