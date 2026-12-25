// GENERATED from packages/contracts/openapi.json by `make docs`. Do not edit: CI fails on drift.
// Request bodies, the problem document and the success responses that declare a schema. An operation that is
// not in SuccessResponse declares no success schema yet; its shape is hand-written in types.ts.

export interface AliasLookup {
  alias_kind: string;
  alias: string;
  valid_at?: string | null;
  known_at?: string | null;
}

export interface Bounds {
  minimum: number;
  maximum: number;
  maximum_step: number;
}

export interface CapabilityCall {
  arguments?: Record<string, unknown>;
}

export interface Clock {
  /** UTC timestamp, microsecond precision */
  now: string;
  /** says in words whether the clock is fixed or live */
  clock: string;
  timeline_marks: string[];
}

export interface CompareRequest {
  scenario_id: string;
  seeds?: number[] | null;
  weights?: Record<string, unknown> | null;
  candidates?: (Record<string, unknown>)[] | null;
  wait_seconds?: number;
}

export interface ConflictDecision {
  decision: "prefer" | "both-valid" | "reopen";
  rationale: string;
  preferred_assertion?: string | null;
}

export interface Edge {
  assertion_id: string;
  kind: string;
  subject: string;
  predicate: string;
  object: string;
  subject_label: string;
  object_label: string;
  /** UTC timestamp, microsecond precision */
  valid_from: string;
  valid_to: string | null;
  /** UTC timestamp, microsecond precision */
  recorded_from: string;
  recorded_to: string | null;
  evidence_kind: string;
  origin: string;
  source: string;
  confidence: number | null;
  details: Record<string, unknown>;
}

export interface EquationRequest {
  experiment_id: string;
  bundle_digest: string;
  target: string;
  expression: string;
  tool: string;
  claimed_fit?: Record<string, unknown> | null;
}

export interface EquationReview {
  decision: "accept" | "reject";
  rationale: string;
}

export interface ExperimentRequest {
  scenario_id: string;
  kind?: string;
  controller?: string | null;
  seed?: number | null;
  seeds?: number[] | null;
  overrides?: Record<string, unknown> | null;
  interventions?: (Record<string, unknown>)[] | null;
  weights?: Record<string, unknown> | null;
  candidates?: (Record<string, unknown>)[] | null;
}

export interface ForecastRequest {
  horizon_s?: number;
  model?: string | null;
  lag_steps?: number;
}

export interface Governance {
  settings: {
    mode: string;
    kill_switch: boolean;
    permits: string;
    is_default: boolean;
    updated_by: string | null;
    updated_at: string | null;
  };
  modes: unknown[];
  policy: Record<string, unknown>;
  policy_engine: unknown;
  executor: unknown;
  executor_calls: number;
  simulated_targets: unknown[];
  production_execution: string;
}

export interface GovernanceUpdate {
  mode?: string | null;
  kill_switch?: boolean | null;
}

export interface Health {
  status: string;
  version: string;
  mode_default: string;
  live_connectors: string;
}

export interface Identity {
  tenant: string;
  actor: string;
  roles: string[];
  kind: string;
  identity_note: string;
}

export interface IngestionRequest {
  pack: "inventory" | "catalog" | "operations" | "owner-correction" | "all";
  until?: string | null;
}

export interface InjectRequest {
  fault?: Record<string, unknown> | null;
  controllers?: string[] | null;
  redeploy?: boolean;
}

/** A list returned whole. */
export interface ItemList {
  items: (Record<string, unknown>)[];
}

export interface Neighborhood {
  tenant: string;
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  center: string;
  depth: number;
  direction: "out" | "in" | "both";
  truncated: boolean;
  predicates: string[] | null;
  nodes: Resource[];
  edges: Edge[];
  unresolved: ({
    assertion_id: string;
    predicate: string;
    /** id of the endpoint that is not in this view */
    missing: string;
  })[];
  owner: Owner;
}

export interface Owner {
  status: "assigned" | "explicitly-unassigned" | "unknown" | "contested";
  owner: string | null;
  label: string | null;
  assertions: Edge[];
}

/** One page of a list; `total` counts all matching rows. */
export interface Page {
  items: (Record<string, unknown>)[];
  total: number;
  limit: number;
  offset: number;
  next_offset?: number | null;
  note?: string;
}

/** Every error response. Extra members depend on the problem (for example `errors` or `retry_after_seconds`). */
export interface Problem {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance: string;
  request_id: string | null;
  errors?: ({
    field: string;
    problem: string;
  })[];
  retry_after_seconds?: number;
}

/** What a client may say. Everything else in the plan is computed by the server from trusted state. */
export interface ProposalRequest {
  scenario_id: string;
  experiment_id: string;
  to: number;
  mode?: string;
  operation?: string;
  target_uid?: string | null;
  bounds?: Bounds | null;
  idempotency_key?: string | null;
}

export interface Quality {
  /** UTC timestamp, microsecond precision */
  as_of: string;
  source_stale_after_seconds: number;
  stale_sources: string[];
  sources: ({
    source: string;
    scope: string;
    native_kind: string;
    status: string;
    records: number | null;
    last_complete_at: string | null;
    age_seconds: number | null;
    stale: boolean;
  })[];
  source_summary: Record<string, unknown>;
  unmapped_kinds: unknown[];
  quarantine: unknown[];
  conflicts: unknown[];
  event_id_conflicts: number;
  unresolved_references: unknown[];
  name_reuse: unknown[];
  metric_freshness: unknown[];
  projection: Record<string, unknown>;
  model_validation: Record<string, unknown>;
  mapper_coverage: unknown[];
  live_connectors: Record<string, unknown>;
  counts: Record<string, unknown>;
  events_by_source: unknown[];
}

export interface QuestionAnswer {
  question_id: string;
  question: string;
  /** shape depends on the question */
  answer: unknown;
  /** valid_at and known_at for a question about one moment; `from` and `to` (each with valid_at, known_at, snapshot_id) for a comparison; empty for a question about the vocabulary */
  time_scope: Record<string, unknown>;
  /** null when the answer does not rest on one stored snapshot */
  snapshot_id: string | null;
  evidence: string[];
  uncertainty: string;
  limitations: string[];
}

export interface Resource {
  id: string;
  /** canonical class (local name) */
  class: string;
  /** domain module of the class, or Unclassified */
  family: string;
  provider: string;
  native_kind: string;
  origin: "synthetic" | "real";
  /** false when the resource is only referred to, or absent at this time */
  present: boolean;
  label: string;
  attributes: Record<string, unknown>;
  sources: ({
    source: string;
    assertion_id: string;
    evidence_kind: string;
    /** UTC timestamp, microsecond precision */
    valid_from: string;
    /** UTC timestamp, microsecond precision */
    recorded_from: string;
  })[];
  merged_ids?: string[];
}

export interface ResourceDetail {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  resource: Resource;
  provenance: {
    provider: string;
    native_kind: string;
    source_scope: string | null;
    origin: string;
    /** always withheld */
    native_id: string;
  };
  owner: Owner;
  relationships: {
    outgoing: Edge[];
    incoming: Edge[];
  };
  dependencies: ({
    provider: string;
    condition: string;
    strength: string;
    contested: boolean;
    provider_label: string;
  })[];
  freshness: {
    /** UTC timestamp, microsecond precision */
    as_of: string;
    stale_after_seconds: number;
    note: string;
    sources: ({
      source: string;
      /** UTC timestamp, microsecond precision */
      last_reported_at: string;
      age_seconds: number;
      stale: boolean;
    })[];
  };
  metric_series: ({
    series_id: string;
    name: string;
    unit: string;
    origin: string;
  })[];
  history: (Record<string, unknown>)[];
  merged?: {
    requested: string;
    resolved_to: string;
    members: string[];
  };
}

export interface ResourceList {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  total: number;
  limit: number;
  offset: number;
  next_offset: number | null;
  items: Resource[];
}

export interface ReviewRequest {
  decision: string;
  digest: string;
}

export interface ScenarioRequest {
  name: string;
  snapshot_id?: string | null;
  parent_id?: string | null;
  overrides?: Record<string, unknown>;
  interventions?: (Record<string, unknown>)[];
}

export interface SnapshotRequest {
  name?: string | null;
  as_of?: string | null;
  known_at?: string | null;
}

export interface ValidationRequest {
  format?: "turtle" | "json-ld";
  content: string;
}

/** The declared success schema of each operation, keyed by method and path. */
export interface SuccessResponse {
  "GET /v1/experiments": ItemList;
  "GET /v1/governance": Governance;
  "GET /v1/governance/audit": ItemList;
  "GET /v1/graph/neighborhood": Neighborhood;
  "GET /v1/health": Health;
  "GET /v1/integrations/equations": Page;
  "GET /v1/me": Identity;
  "GET /v1/ontology/terms": Page;
  "GET /v1/proposals": ItemList;
  "GET /v1/quality": Quality;
  "GET /v1/questions": ItemList;
  "GET /v1/questions/{number}": QuestionAnswer;
  "GET /v1/resources": ResourceList;
  "GET /v1/resources/{resource_id}": ResourceDetail;
  "GET /v1/scenarios": Page;
  "GET /v1/snapshots": Page;
  "GET /v1/time": Clock;
}
