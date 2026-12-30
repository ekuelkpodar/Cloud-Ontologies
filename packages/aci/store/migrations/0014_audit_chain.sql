-- Governance audit hash chain (enterprise brief W13/W15): each new audit row records the hash of the row before it
-- for the same tenant, and its own hash over that and its content. A changed, removed or inserted row then shows
-- as a break when the chain is checked. Rows written before this migration have no hash and are reported as such.
-- This makes tampering evident to a reader; it does not prevent it, and someone who can rewrite the whole table
-- and the head row can rebuild a consistent chain.
ALTER TABLE governance_audit ADD COLUMN prev_hash TEXT;
ALTER TABLE governance_audit ADD COLUMN row_hash TEXT;
CREATE TABLE audit_chain_heads (
  tenant_id TEXT NOT NULL,
  last_id BIGINT NOT NULL,
  last_hash TEXT NOT NULL,
  chained_rows BIGINT NOT NULL,
  PRIMARY KEY (tenant_id)
);
