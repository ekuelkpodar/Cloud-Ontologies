-- Equations proposed by an external discovery tool for a de-identified experiment bundle. A proposal is data: the
-- expression is stored as text and never evaluated. It stays "proposed" until a person with the approver role, other
-- than the submitter, accepts or rejects it. No model in this system reads this table.
CREATE TABLE equation_proposals (
  proposal_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  experiment_id TEXT NOT NULL,
  bundle_digest TEXT NOT NULL,
  target TEXT NOT NULL,              -- the quantity the equation claims to describe
  expression TEXT NOT NULL,
  claimed_fit TEXT,                  -- JSON as supplied by the tool; unverified
  tool TEXT NOT NULL,
  status TEXT NOT NULL,              -- proposed | accepted | rejected
  submitted_by TEXT NOT NULL,
  submitted_at TEXT NOT NULL,
  reviewed_by TEXT,
  reviewed_at TEXT,
  rationale TEXT,
  PRIMARY KEY (tenant_id, proposal_id)
);
