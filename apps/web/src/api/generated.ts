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

export interface Capabilities {
  capabilities: ({
    name: string;
    role: string;
    description: string;
    /** JSON Schema of the arguments */
    arguments: Record<string, unknown>;
  })[];
  not_available: string[];
  model_required: boolean;
  budget: {
    calls_per_session: number;
  };
  note: string;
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

export interface Diff {
  from: {
    /** UTC timestamp, microsecond precision */
    valid_at: string;
    /** UTC timestamp, microsecond precision */
    known_at: string;
  };
  to: {
    /** UTC timestamp, microsecond precision */
    valid_at: string;
    /** UTC timestamp, microsecond precision */
    known_at: string;
  };
  summary: Record<string, number>;
  limitations: string[];
  changes: ({
    change: "added" | "removed" | "updated";
    what: "resource" | "relationship";
    reason: string;
  })[];
}

/** Desired configuration compared with what was observed. Never a write: nothing is reconciled. */
export interface Drift {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  snapshot_id: string;
  summary: Record<string, number>;
  desired_without_resource: string[];
  compared_fields: string[];
  limitations: string[];
  items: ({
    resource: string;
    resource_label: string;
    present: boolean;
    desired: string;
    address: string | null;
    plan_actions: string[];
    status: "drift" | "planned-change" | "not-comparable" | "in-sync";
    evidence: string[];
    reviewed_by: string | null;
    fields: ({
      field: string;
      desired: unknown;
      observed: unknown;
      status: "match" | "differs" | "not-comparable";
    })[];
  })[];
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

export interface ForecastEvaluation {
  model_revision: string;
  points: number;
  step_s: number;
  missing_points: number;
  windows: Record<string, unknown>;
  tree_model: Record<string, unknown>;
  note: string;
  series_id: string;
  origin: string;
  horizons: ({
    horizon_s: number;
    horizon_steps: number;
    models: unknown[];
    selected: string;
    selected_on: string;
    strongest_on_test: string;
    label: string;
  })[];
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

export interface GraphPath {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  source: {
    id: string;
    label: string;
  };
  target: {
    id: string;
    label: string;
  };
  found: boolean;
  /** null when no chain links the two */
  length: number | null;
  evidence: string[];
  limitations: string[];
  hops: ({
    from: string;
    from_label: string;
    to: string;
    to_label: string;
    direction: "forward" | "reverse";
    statement: Edge;
  })[];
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

export interface Impact {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  unavailable: ({
    id: string;
    label: string;
  })[];
  limitations: string[];
  capabilities: ({
    capability: string;
    label: string;
    state: string;
    supporters: ({
      entity: string;
      label: string;
      function: string | null;
      state: string;
      reasons: string[];
      evidence: string[];
      supports_assertion: string;
      contested: ({
        provider: string;
        claimed_strengths: Record<string, string>;
      })[];
    })[];
  })[];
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

export interface Integrations {
  statuses: string[];
  rows: ({
    integration: string;
    capability: string;
    status: string;
    live_contact?: boolean;
    evidence?: string;
    blocker?: string;
  })[];
}

/** A list returned whole. */
export interface ItemList {
  items: (Record<string, unknown>)[];
}

/** Mapper coverage is fixture-tested; it says nothing about a live connector. */
export interface Mappings {
  note: string;
  mapper_coverage: ({
    pack: string;
    version: string;
    provider: string;
    native_kind: string;
    family: string;
    canonical_class: string;
    status: string;
  })[];
}

export interface Modules {
  version: string;
  constraint_note: string;
  modules: ({
    number: string;
    iri: string;
    version_iri: string;
    title: string;
    depth: string;
    competency_question: string;
    classes: string[];
    relations: string[];
  })[];
  deprecations: ({
    term: string;
    successor: string | null;
  })[];
  changes: ({
    version: string;
    date: string | null;
    entries: string[];
  })[];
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

/** The reference configuration of the simulation model and which of its fields a scenario may override. */
export interface TwinReference {
  model_version: string;
  config: Record<string, unknown>;
  config_digest: string;
  editable: Record<string, unknown>;
  editable_notes: Record<string, unknown>;
  editable_enums: Record<string, unknown>;
  interventions: unknown;
  calibration: unknown;
  data_label: string;
}

export interface ValidationRequest {
  format?: "turtle" | "json-ld";
  content: string;
}

/** The declared success schema of each operation, keyed by method and path. */
export interface SuccessResponse {
  "GET /v1/capabilities": Capabilities;
  "GET /v1/drift": Drift;
  "GET /v1/experiments": ItemList;
  "GET /v1/forecasts/evaluation": ForecastEvaluation;
  "GET /v1/governance": Governance;
  "GET /v1/governance/audit": ItemList;
  "GET /v1/graph/impact": Impact;
  "GET /v1/graph/neighborhood": Neighborhood;
  "GET /v1/graph/path": GraphPath;
  "GET /v1/health": Health;
  "GET /v1/integrations": Integrations;
  "GET /v1/integrations/equations": Page;
  "GET /v1/me": Identity;
  "GET /v1/ontology/mappings": Mappings;
  "GET /v1/ontology/modules": Modules;
  "GET /v1/ontology/terms": Page;
  "GET /v1/proposals": ItemList;
  "GET /v1/quality": Quality;
  "GET /v1/questions": ItemList;
  "GET /v1/questions/{number}": QuestionAnswer;
  "GET /v1/resources": ResourceList;
  "GET /v1/resources/{resource_id}": ResourceDetail;
  "GET /v1/scenarios": Page;
  "GET /v1/snapshots": Page;
  "GET /v1/snapshots/diff": Diff;
  "GET /v1/time": Clock;
  "GET /v1/twin/reference": TwinReference;
}
