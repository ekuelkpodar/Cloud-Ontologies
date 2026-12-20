"""Service-catalog / CMDB / operations envelopes are already normalized (fixtures/normalized/*.json).
This module only declares which attributes of those kinds may be stored."""

from __future__ import annotations

_COMMON = {"display_name"}
ALLOWLISTS = {
    "catalog/BusinessService": _COMMON, "catalog/BusinessCapability": _COMMON, "catalog/Team": _COMMON,
    "catalog/Microservice": _COMMON,
    "catalog/DependencyGroup": {"display_name", "mode", "k_required", "grace_period_seconds", "retry_budget"},
    "catalog/CapacityPool": {"capacity_units", "unit", "evidence_ref"},
    "catalog/Reservation": {"reserved_units", "unit", "purpose"},
    "catalog/ConnectionPool": {"pool_size", "per", "unit"},
    "catalog/SLO": {"objective", "numeric_value", "unit", "window_seconds"},
    "catalog/ScalingPolicy": {"minimum", "maximum", "maximum_step", "unit"},
    "catalog/Backup": {"schedule", "display_name"},
    "catalog/RestoreTest": {"outcome", "duration_seconds", "rto_target_seconds"},
    "catalog/Control": _COMMON, "catalog/Evidence": {"reference", "sha256"},
    "catalog/Requirement": {"display_name", "framework"},
    "catalog/Assessment": {"result", "review_status", "assessed_scope"},
}
