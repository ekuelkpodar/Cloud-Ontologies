-- Posture exceptions (enterprise brief W11): an accepted failure of one rule on one resource, with an owner, a
-- justification and an expiry. An exception does not turn a failure into a pass; it marks it as accepted until it expires.
CREATE TABLE posture_exceptions (
  tenant_id TEXT NOT NULL,
  exception_id TEXT NOT NULL,
  rule_id TEXT NOT NULL,
  resource_id TEXT NOT NULL,
  owner TEXT NOT NULL,
  justification TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, exception_id)
);
