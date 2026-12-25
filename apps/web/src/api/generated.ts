// GENERATED from packages/contracts/openapi.json by `make docs`. Do not edit: CI fails on drift.
// Request bodies, the problem document and the success responses that declare a schema. An operation that is
// not in SuccessResponse declares no success schema yet; its shape is hand-written in types.ts.

export interface AliasLookup {
  alias_kind: string;
  alias: string;
  valid_at?: string | null;
  known_at?: string | null;
}

export interface AliasLookupResult {
  alias_kind: string;
  time_scope: {
    /** UTC timestamp, microsecond precision */
    valid_at: string;
    /** UTC timestamp, microsecond precision */
    known_at: string;
  };
  candidates: unknown[];
  distinct_resources: number;
  ambiguous: boolean;
  withdrawn_decisions: number;
  note: string;
}

export interface AssertionDetail {
  assertion_id: string;
  kind: string;
  predicate: string;
  subject: string;
  subject_label: string;
  object: string | null;
  object_label: string | null;
  evidence_kind: string;
  origin: string;
  source: string;
  confidence: number | null;
  details: Record<string, unknown> | null;
  versions: ({
    /** UTC timestamp, microsecond precision */
    valid_from: string;
    valid_to: string | null;
    /** UTC timestamp, microsecond precision */
    recorded_from: string;
    recorded_to: string | null;
  })[];
  evidence: Record<string, unknown> | null;
  claim_lineage: unknown[];
  conflicts: unknown[];
  derivation: unknown;
  explanation: unknown[];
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

/** Facts, inferences, forecasts and proposed actions are always kept apart. */
export interface CapabilityResult {
  capability: string;
  tenant: string;
  facts: unknown[];
  inferences: unknown[];
  forecasts: unknown[];
  proposed_actions: unknown[];
  evidence: unknown[];
  limitations: unknown[];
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

export interface Conflict {
  id: number;
  assertion_a: string;
  assertion_b: string;
  reason: string;
  /** UTC timestamp, microsecond precision */
  detected_at: string;
  resolution: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  status: string;
  note: string;
  decisions: ({
    decision: string;
    preferred_assertion: string | null;
    rationale: string;
    decided_by: string;
    /** UTC timestamp, microsecond precision */
    decided_at: string;
  })[];
}

export interface ConflictDecision {
  decision: "prefer" | "both-valid" | "reopen";
  rationale: string;
  preferred_assertion?: string | null;
}

export interface Decision {
  decision_id: string;
  proposal_id: string;
  state: string;
  plan: Record<string, unknown>;
  digest: string;
  digest_valid: boolean;
  created_by: string;
  actor_kind: string;
  timeline: unknown[];
  policy_decisions: unknown[];
  approvals: unknown[];
  executions: unknown[];
  verification: Record<string, unknown> | null;
  snapshot: Record<string, unknown>;
  experiment: Record<string, unknown>;
  why_denied: unknown[];
  fresh_approval_required_if: unknown[];
  reproduce: Record<string, unknown>;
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

/** An equation a discovery tool proposes. It is data: no expression is evaluated and no model reads it. */
export interface EquationProposal {
  proposal_id: string;
  experiment_id: string;
  bundle_digest: string;
  target: string;
  expression: string;
  claimed_fit: Record<string, unknown> | null;
  tool: string;
  status: "proposed" | "accepted" | "rejected";
  submitted_by: string;
  /** UTC timestamp, microsecond precision */
  submitted_at: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  rationale: string | null;
  claimed_fit_verified: false;
  in_use: false;
  note: string;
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

export interface EvidenceBundle {
  contract: string;
  contract_version: string;
  /** de-identified reference, never the tenant id */
  tenant_ref: unknown;
  /** UTC timestamp, microsecond precision */
  generated_at: string;
  data_label: string;
  assertions: (Record<string, unknown>)[];
  manifest: unknown[];
  bundle_digest: string;
}

/** A background simulation job. `result` and `manifest` are null until it finishes. */
export interface Experiment {
  experiment_id: string;
  scenario_id: string;
  kind: string;
  status: string;
  request: Record<string, unknown>;
  result: Record<string, unknown> | null;
  manifest: Record<string, unknown> | null;
  error: string | null;
  created_by: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress: Record<string, unknown> | null;
  limitations: string[];
  /** true when this answer repeats an earlier request with the same Idempotency-Key */
  idempotent_replay?: boolean;
}

/** De-identified export of one finished experiment. Nothing is sent anywhere. */
export interface ExperimentBundle {
  bundle: Record<string, unknown>;
  bundle_digest: string;
  experiment_id: string;
  de_identified: true;
  excluded: unknown[];
}

export interface ExperimentReplay {
  experiment_id: string;
  stored_result_digest: string;
  replayed_result_digest: string;
  matches: boolean;
  tolerance: string;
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

export interface Explanation {
  facts: (Record<string, unknown>)[];
  evidence: string[];
  limitations: string[];
}

export interface Forecast {
  status: string;
  model: string;
  model_revision: string;
  params: Record<string, unknown>;
  horizon_s: number;
  interval: Record<string, unknown>;
  training_window: Record<string, unknown>;
  feature_lag_steps: number;
  label: string;
  vintage: Record<string, unknown>;
  recent_observations: Record<string, unknown>;
  note: string;
  points: ({
    offset_s: number;
    point: number;
    low?: number | null;
    high?: number | null;
  })[];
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
  /** null for a tenant that has no policy */
  policy: Record<string, unknown> | null;
  policy_engine: unknown;
  executor: unknown;
  executor_calls: number;
  simulated_targets: unknown[];
  production_execution: string;
}

export interface GovernanceSettings {
  mode: string;
  kill_switch: boolean;
  updated_by: string | null;
  updated_at: string | null;
  permits: string;
  is_default: boolean;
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

/** Result of loading a named synthetic fixture pack. Only fixture packs can be ingested through the API. */
export interface IngestionResult {
  pack: string;
  tenant: string;
  inference: Record<string, unknown>;
  projected_outbox_rows: number;
  idempotent_replay: boolean;
  steps: ({
    at: string;
    kind: string;
    file: string;
  })[];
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

/** A typed recommendation and its state. Nothing is dispatched automatically; only the simulated executor exists. */
export interface Proposal {
  proposal_id: string;
  state: string;
  terminal: boolean;
  plan: Record<string, unknown>;
  digest: string;
  created_by: string;
  actor_kind: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
  reasons: unknown[];
  verification: Record<string, unknown> | null;
  decision_id: string;
  automatic_dispatch: false;
  executor: string;
  /** true when this answer repeats an earlier request with the same Idempotency-Key */
  idempotent_replay?: boolean;
  note?: string;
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

/** The plan comparison behind CQ15 is still running: repeat the same request to poll. */
export interface QuestionJob {
  question_id: string;
  status: "queued" | "running";
  experiment_id: string;
  /** null until the first candidate is reached */
  progress: Record<string, unknown> | null;
  poll: string;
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

/** A what-if on top of one snapshot. It never writes observed state. */
export interface Scenario {
  scenario_id: string;
  name: string;
  snapshot: Snapshot;
  parent_id: string | null;
  overrides: Record<string, unknown>;
  effective_overrides: Record<string, unknown>;
  interventions: unknown[];
  config: Record<string, unknown>;
  config_digest: string;
  model_version: string;
  graph_inputs: Record<string, unknown>;
  missing_graph_inputs: unknown[];
  target: Record<string, unknown>;
  assumptions: string;
  connection_budget: Record<string, unknown>;
  created_by: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
  writes_observed_state: false;
}

export interface ScenarioRequest {
  name: string;
  snapshot_id?: string | null;
  parent_id?: string | null;
  overrides?: Record<string, unknown>;
  interventions?: (Record<string, unknown>)[];
}

/** State of the isolated synthetic target after an injection. No cluster exists behind it. */
export interface SimulatedTarget {
  target_uid: string;
  cluster_scope: string;
  namespace: string;
  replicas: number;
  resource_version: number;
  generation: number;
  controllers: unknown[];
  last_action_at: string | null;
  last_change_id: string | null;
  fault: Record<string, unknown> | null;
  seeded_from: string;
  kind: string;
}

/** A named point in valid time and knowledge time. Recording one writes no observed state. */
export interface Snapshot {
  snapshot_id: string;
  name: string | null;
  /** UTC timestamp, microsecond precision */
  as_of: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  head_seq: number;
  digest: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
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

export interface ValidationReport {
  conforms: boolean;
  phases: string[];
  ruleset: string;
  triples_checked: number;
  inconsistencies: unknown[];
  persisted: boolean;
  violations: ({
    focus_node: string | null;
    path: string | null;
    severity: string;
    message: string;
    shape: string;
    constraint: string;
    value: unknown;
    suggested_repair: string | null;
    phase: string;
  })[];
}

export interface ValidationRequest {
  format?: "turtle" | "json-ld";
  content: string;
}

/** The declared success schema of each operation, keyed by method and path. */
export interface SuccessResponse {
  "POST /v1/aliases/lookup": AliasLookupResult;
  "GET /v1/assertions/{assertion_id}": AssertionDetail;
  "GET /v1/assertions/{assertion_id}/evidence": EvidenceBundle;
  "GET /v1/capabilities": Capabilities;
  "POST /v1/capabilities/{name}": CapabilityResult;
  "GET /v1/conflicts/{conflict_id}": Conflict;
  "POST /v1/conflicts/{conflict_id}/decisions": Conflict;
  "GET /v1/decisions/{decision_id}": Decision;
  "GET /v1/drift": Drift;
  "GET /v1/experiments": ItemList;
  "POST /v1/experiments": Experiment;
  "GET /v1/experiments/{experiment_id}": Experiment;
  "GET /v1/experiments/{experiment_id}/bundle": ExperimentBundle;
  "POST /v1/experiments/{experiment_id}/cancel": Experiment;
  "POST /v1/experiments/{experiment_id}/replay": ExperimentReplay;
  "GET /v1/explanations/replica-rejection": Explanation;
  "POST /v1/forecasts": Forecast;
  "GET /v1/forecasts/evaluation": ForecastEvaluation;
  "GET /v1/governance": Governance;
  "PUT /v1/governance": GovernanceSettings;
  "GET /v1/governance/audit": ItemList;
  "GET /v1/graph/impact": Impact;
  "GET /v1/graph/neighborhood": Neighborhood;
  "GET /v1/graph/path": GraphPath;
  "GET /v1/health": Health;
  "POST /v1/ingestions": IngestionResult;
  "GET /v1/integrations": Integrations;
  "GET /v1/integrations/equations": Page;
  "POST /v1/integrations/equations": EquationProposal;
  "POST /v1/integrations/equations/{proposal_id}/review": EquationProposal;
  "GET /v1/me": Identity;
  "GET /v1/ontology/mappings": Mappings;
  "GET /v1/ontology/modules": Modules;
  "GET /v1/ontology/terms": Page;
  "POST /v1/plans/compare": Experiment;
  "GET /v1/proposals": ItemList;
  "POST /v1/proposals": Proposal;
  "GET /v1/proposals/{proposal_id}": Proposal;
  "POST /v1/proposals/{proposal_id}/cancel": Proposal;
  "POST /v1/proposals/{proposal_id}/execute": Proposal;
  "POST /v1/proposals/{proposal_id}/resume": Proposal;
  "POST /v1/proposals/{proposal_id}/review": Proposal;
  "GET /v1/quality": Quality;
  "GET /v1/questions": ItemList;
  "GET /v1/questions/{number}": QuestionAnswer | QuestionJob;
  "GET /v1/resources": ResourceList;
  "GET /v1/resources/{resource_id}": ResourceDetail;
  "GET /v1/scenarios": Page;
  "POST /v1/scenarios": Scenario;
  "GET /v1/scenarios/{scenario_id}": Scenario;
  "POST /v1/simulated-environment/{target_uid}/inject": SimulatedTarget;
  "GET /v1/snapshots": Page;
  "POST /v1/snapshots": Snapshot;
  "GET /v1/snapshots/diff": Diff;
  "GET /v1/time": Clock;
  "GET /v1/twin/reference": TwinReference;
  "POST /v1/validation": ValidationReport;
}
