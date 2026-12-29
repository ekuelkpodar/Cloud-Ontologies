-- Findings imported from an external defensive system (enterprise brief W11, W12). One row per (source system,
-- finding id): importing the same finding again updates it. The row keeps where it came from; it is that system's
-- statement, not a fact this platform observed.
CREATE TABLE external_findings (
  tenant_id TEXT NOT NULL,
  source_system TEXT NOT NULL,
  finding_ref TEXT NOT NULL,
  resource_id TEXT NOT NULL,
  category TEXT NOT NULL,
  severity TEXT NOT NULL,
  status TEXT NOT NULL,              -- open | resolved, as the source states it
  title TEXT NOT NULL,
  observed_at TEXT NOT NULL,
  evidence_ref TEXT,
  first_imported_at TEXT NOT NULL,
  last_imported_at TEXT NOT NULL,
  imports INTEGER NOT NULL,
  envelope_digest TEXT NOT NULL,
  PRIMARY KEY (tenant_id, source_system, finding_ref)
);

-- Decision ids of external decision points that were already presented, so that a decision cannot be replayed.
CREATE TABLE external_decisions_seen (
  tenant_id TEXT NOT NULL,
  issuer TEXT NOT NULL,
  decision_id TEXT NOT NULL,
  plan_digest TEXT NOT NULL,
  seen_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, issuer, decision_id)
);
