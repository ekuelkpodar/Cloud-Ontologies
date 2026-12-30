"""Remove one tenant's rows from a store. This is the only code in the package that deletes history, and it is
reachable only from the local command line (`aci offboard`), never from the API.

Every table that carries a `tenant_id` is listed here; a test compares the list with the schema, so a new table
cannot be forgotten. `projection_checkpoints` has no tenant: it is a position in the shared outbox and stays.
"""
from __future__ import annotations

from .db import Database

TENANT_TABLES = (
    "audit_chain_heads", "incidents", "posture_evaluations", "resource_plans", "cascade_simulations", "posture_exceptions", "external_findings", "external_decisions_seen", "structural_suppressions", "structural_findings", "twin_models", "ingest_failures", "ingest_log", "equation_proposals", "governance_audit", "conflict_resolutions", "executions", "policy_decisions", "approvals", "proposal_transitions", "proposals",
    "sim_targets", "governance_settings", "experiments", "scenarios", "snapshots", "metric_points", "metric_series",
    "projection_edges", "outbox", "unmapped_kinds", "source_coverage", "conflicts", "assertions", "identity_decisions",
    "native_ids", "resources", "quarantine", "event_conflicts", "events",
)


def tenant_rows(db: Database, tenant: str) -> dict[str, int]:
    return {t: int(db.scalar(f"SELECT COUNT(*) FROM {t} WHERE tenant_id = ?", (tenant,)) or 0) for t in TENANT_TABLES}


def offboard_tenant(db: Database, tenant: str) -> dict:
    """Delete every row of `tenant` in one transaction. Returns the number of rows removed per table and what is left
    (always zero on success). Other tenants' rows are not read or written."""
    before = tenant_rows(db, tenant)
    with db.transaction():
        for table in TENANT_TABLES:
            db.execute(f"DELETE FROM {table} WHERE tenant_id = ?", (tenant,))
    after = tenant_rows(db, tenant)
    return {"tenant": tenant, "removed": before, "removed_total": sum(before.values()), "remaining_total": sum(after.values())}
