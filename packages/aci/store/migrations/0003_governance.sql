-- Governed operation. Nothing here is observed state: `sim_targets` is the isolated synthetic state that the
-- simulated executor changes; events and assertions are never written by governance.

CREATE TABLE governance_settings (
  tenant_id TEXT PRIMARY KEY,
  mode TEXT NOT NULL,                -- observe | advise | shadow | simulated | approved-lab | bounded-lab
  kill_switch INTEGER NOT NULL DEFAULT 0,
  updated_by TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE sim_targets (
  tenant_id TEXT NOT NULL,
  target_uid TEXT NOT NULL,
  cluster_scope TEXT NOT NULL,
  namespace TEXT NOT NULL,
  replicas INTEGER NOT NULL,
  resource_version INTEGER NOT NULL,
  generation INTEGER NOT NULL,
  controllers TEXT NOT NULL,         -- JSON list of other reconcilers that own the replica count
  last_action_at TEXT,
  last_change_id TEXT,               -- which governed step wrote the current version (used to reconcile a lost acknowledgement)
  fault TEXT,                        -- JSON: injected synthetic fault for verification runs
  seeded_from TEXT NOT NULL,         -- snapshot the synthetic copy was taken from
  PRIMARY KEY (tenant_id, target_uid)
);

CREATE TABLE proposals (
  tenant_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  plan TEXT NOT NULL,                -- canonical JSON of the typed proposal
  digest TEXT NOT NULL,
  state TEXT NOT NULL,
  created_by TEXT NOT NULL,
  actor_kind TEXT NOT NULL,
  created_at TEXT NOT NULL,
  idempotency_key TEXT,
  verification TEXT,                 -- JSON result of the last verification
  PRIMARY KEY (tenant_id, proposal_id)
);
CREATE UNIQUE INDEX proposals_idem ON proposals (tenant_id, idempotency_key);

CREATE TABLE proposal_transitions (
  seq {{PK}},
  tenant_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  from_state TEXT,
  to_state TEXT NOT NULL,
  actor TEXT NOT NULL,
  at TEXT NOT NULL,
  detail TEXT NOT NULL               -- JSON: evidence, before/after state, reasons
);
CREATE INDEX proposal_transitions_p ON proposal_transitions (tenant_id, proposal_id, seq);

CREATE TABLE approvals (
  tenant_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  approver TEXT NOT NULL,
  decision TEXT NOT NULL,            -- approve | reject
  digest TEXT NOT NULL,              -- the plan digest the review is bound to
  at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, proposal_id, approver)
);

CREATE TABLE policy_decisions (
  seq {{PK}},
  tenant_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  step TEXT NOT NULL,
  engine TEXT NOT NULL,
  policy_version TEXT,
  decision TEXT NOT NULL,            -- allow | pending_approval | deny
  reasons TEXT NOT NULL,             -- JSON list of {code, detail}
  input_digest TEXT NOT NULL,
  at TEXT NOT NULL
);

CREATE TABLE executions (
  tenant_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  step TEXT NOT NULL,                -- apply | compensate
  idempotency_key TEXT NOT NULL,
  status TEXT NOT NULL,              -- dispatched | applied
  before_state TEXT,
  after_state TEXT,
  at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, proposal_id, step)
);
CREATE UNIQUE INDEX executions_idem ON executions (tenant_id, idempotency_key);
