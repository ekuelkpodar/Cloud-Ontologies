-- Decisions about a conflict between two statements. Append-only: a later decision (including "reopen") is a new row.
-- The statements themselves are never changed; conflicts.resolution/resolved_by/resolved_at mirror the latest decision.
CREATE TABLE conflict_resolutions (
  id {{PK}},
  tenant_id TEXT NOT NULL,
  conflict_id INTEGER NOT NULL,
  decision TEXT NOT NULL,            -- prefer | both-valid | reopen
  preferred_assertion TEXT,          -- for "prefer": one of the two conflicting assertion ids
  rationale TEXT NOT NULL,
  decided_by TEXT NOT NULL,
  decided_at TEXT NOT NULL
);
CREATE INDEX conflict_resolutions_conflict ON conflict_resolutions (tenant_id, conflict_id);

-- Governance requests that were refused before or outside a policy decision, and every change of mode or kill switch
-- with its previous value. Append-only.
CREATE TABLE governance_audit (
  id {{PK}},
  tenant_id TEXT NOT NULL,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  actor_kind TEXT NOT NULL,
  action TEXT NOT NULL,              -- e.g. settings, propose, review, execute, resume, cancel, inject, capability:<name>
  outcome TEXT NOT NULL,             -- refused | changed
  code TEXT,                         -- refusal code
  subject TEXT,                      -- proposal id or target id, when the request named one
  detail TEXT NOT NULL               -- JSON
);
CREATE INDEX governance_audit_tenant ON governance_audit (tenant_id, id);
