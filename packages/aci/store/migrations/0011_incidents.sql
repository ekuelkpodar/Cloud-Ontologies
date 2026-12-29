-- Incidents (enterprise brief W10): one row per reported incident with the hypotheses and the recommendation made
-- for it. Reporting the same incident again returns the same row. A row records advice; it authorizes nothing.
CREATE TABLE incidents (
  tenant_id TEXT NOT NULL,
  incident_id TEXT NOT NULL,
  service_id TEXT NOT NULL,
  started_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL,
  outcome TEXT NOT NULL,             -- recommend | escalate | review | abstain | rate_limited
  runbook_id TEXT,
  runbook_version TEXT,
  document TEXT NOT NULL,            -- JSON: symptoms, hypotheses with evidence, recommendation
  PRIMARY KEY (tenant_id, incident_id)
);
