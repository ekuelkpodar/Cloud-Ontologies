-- Structural findings (enterprise brief W06). One row per (tenant, detector, subject): a repeat of the same finding
-- updates the row instead of adding one. A finding is an input for a person; no row here authorizes a change.
CREATE TABLE structural_findings (
  tenant_id TEXT NOT NULL,
  finding_id TEXT NOT NULL,
  detector TEXT NOT NULL,
  subject TEXT NOT NULL,
  severity TEXT NOT NULL,
  confidence REAL NOT NULL,
  state TEXT NOT NULL,               -- open | acknowledged | dismissed | resolved
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  occurrences INTEGER NOT NULL,
  document TEXT NOT NULL,            -- JSON: the finding as last reported
  feedback TEXT,                     -- useful | not_useful, given at triage
  triaged_by TEXT,
  triaged_at TEXT,
  note TEXT,
  PRIMARY KEY (tenant_id, finding_id)
);

-- A suppression hides matching findings from the default listing until it expires. It always expires.
CREATE TABLE structural_suppressions (
  tenant_id TEXT NOT NULL,
  suppression_id TEXT NOT NULL,
  detector TEXT NOT NULL,            -- a detector name, or * for any
  subject TEXT NOT NULL,             -- a finding subject, or * for any
  reason TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, suppression_id)
);
