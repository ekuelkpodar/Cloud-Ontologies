"""Twin, optimizer, governance and capability endpoints (M4–M6). Registered through app.EXTENSIONS."""


from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import Header, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..agent import capabilities
from ..governance import policy as pol
from ..governance import service as gov
from ..graph import findings as structural
from ..graph.view import GraphView
from ..security import posture
from ..twin import calibrate, experiments, kept_plans, optimize, plans, scenario
from ..twin import config as twin_config
from ..twin import forecast as fc
from ..twin.des import INTERVENTIONS
from . import service
from .auth import Principal, permit, require

if TYPE_CHECKING:
    # For the type checker only: `Who` is the Annotated[Principal, Depends(...)] alias app.py passes to extend().
    Who = Principal

MAX_EXPERIMENTS_PER_TENANT = 500


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalibrationRequest(_Body):
    """Observations to fit the twin to. The dataset declares its origin; one that names a generator cannot be declared measured."""
    dataset: dict
    evaluate_heldout: bool = True
    seeds: int = Field(default=9, ge=3, le=15)


class ResourcePlanRequest(_Body):
    """A planning problem over several resources. With `twin_model_id`, the server takes the model gate from the
    caller's own calibration registry for the stated load; a gate written into the problem is then ignored."""
    problem: dict
    time_budget_s: float = Field(default=10.0, gt=0, le=20.0)
    twin_model_id: str | None = Field(default=None, max_length=80)
    gate_api_pods: int | None = Field(default=None, ge=1, le=50)
    concerns: list[Annotated[str, Field(min_length=1, max_length=80)]] | None = Field(default=None, min_length=1, max_length=50)


class ScenarioRequest(_Body):
    name: str = Field(min_length=1, max_length=80)
    snapshot_id: str | None = Field(default=None, max_length=80)
    parent_id: str | None = Field(default=None, max_length=80)
    overrides: dict = Field(default_factory=dict)
    interventions: list[dict] = Field(default_factory=list, max_length=20)


class ForecastRequest(_Body):
    horizon_s: int = Field(default=900, ge=15, le=3600)
    model: str | None = Field(default=None, pattern=r"^(last-value|seasonal-naive|moving-average)$")
    lag_steps: int = Field(default=0, ge=0, le=40)


class ExperimentRequest(_Body):
    scenario_id: str = Field(max_length=80)
    kind: str = Field(default="run", pattern=r"^(run|benchmark|plan-comparison)$")
    controller: str | None = Field(default=None, pattern=r"^(fixed|reactive|forecast|mpc)$")
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    seeds: list[int] | None = Field(default=None, max_length=experiments.MAX_SEEDS)
    overrides: dict | None = None
    interventions: list[dict] | None = Field(default=None, max_length=20)
    weights: dict | None = None
    candidates: list[dict] | None = Field(default=None, max_length=plans.MAX_CANDIDATES)


class CompareRequest(_Body):
    scenario_id: str = Field(max_length=80)
    seeds: list[int] | None = Field(default=None, max_length=5)
    weights: dict | None = None
    candidates: list[dict] | None = Field(default=None, max_length=plans.MAX_CANDIDATES)
    wait_seconds: float = Field(default=25.0, ge=0, le=30)


class GovernanceUpdate(_Body):
    mode: str | None = Field(default=None, max_length=20)
    kill_switch: bool | None = None


class ReviewRequest(_Body):
    decision: str = Field(pattern=r"^(approve|reject)$")
    digest: str = Field(max_length=80)


class InjectRequest(_Body):
    fault: dict | None = None
    controllers: list[str] | None = Field(default=None, max_length=5)
    redeploy: bool = False


class EquationRequest(_Body):
    experiment_id: str = Field(min_length=1, max_length=100)
    bundle_digest: str = Field(min_length=10, max_length=100)
    target: str = Field(min_length=1, max_length=80)
    expression: str = Field(min_length=1, max_length=500)
    tool: str = Field(min_length=1, max_length=80)
    claimed_fit: dict | None = None


class EquationReview(_Body):
    decision: Literal["accept", "reject"]
    rationale: str = Field(min_length=10, max_length=1000)


class CapabilityCall(_Body):
    arguments: dict = Field(default_factory=dict)


def extend(app, state, who_dependency, Problem):   # noqa: N803 — names follow app.py
    if not TYPE_CHECKING:
        # FastAPI resolves route annotations when each route is defined, so the injected alias must be a real local
        # named `Who` at runtime (this module must not use `from __future__ import annotations`).
        Who = who_dependency  # noqa: N806
    state.runner = experiments.Runner(state.db, state.clock)
    state.runner.recover()          # jobs left queued or running by an earlier process will never finish
    state.gov = gov.Governance(state.db, state.clock)
    state.agent_calls = {}

    def guarded(fn, who=None, action: str | None = None, subject: str | None = None):
        """Translate domain refusals into problem details. Nothing leaks beyond the message written for the caller.
        A refused governance request (one given `who` and `action`) is written to the audit trail first."""
        try:
            return fn()
        except gov.Refused as exc:
            if who is not None and action:
                gov.audit(state.db, who, state.clock.now(), action=action, outcome="refused", code=exc.code, subject=subject,
                          detail={"status": exc.status, "reason": exc.detail})
            raise Problem(exc.status, "Refused", exc.detail, code=exc.code) from exc
        except twin_config.ConfigError as exc:
            raise Problem(422, "Invalid twin request", str(exc)) from exc
        except service.Conflict as exc:
            raise Problem(409, "Conflict", str(exc)) from exc
        except ValidationError as exc:
            raise Problem(422, "Invalid request", "request does not match the schema",
                          errors=[{"field": ".".join(str(p) for p in e["loc"]), "problem": e["type"]} for e in exc.errors()]) from exc
        except ValueError as exc:
            raise Problem(422, "Invalid request", str(exc)[:200]) from exc

    # ----------------------------------------------------------------------------- twin
    @app.get("/v1/twin/reference", tags=["twin"])
    def twin_reference(who: Who):
        ref = twin_config.reference_config()
        return {"model_version": twin_config.MODEL_VERSION, "config": ref, "config_digest": twin_config.digest(ref),
                "editable": {k: {"type": t.__name__, "minimum": lo, "maximum": hi} for k, (t, lo, hi) in twin_config.ALLOWED_OVERRIDES.items()}
                | {"workload.rate_scale": {"type": "float", "minimum": twin_config.RATE_SCALE_RANGE[0], "maximum": twin_config.RATE_SCALE_RANGE[1]}},
                "editable_notes": {"workload.rate_scale": "Multiplies every demand segment of the scenario being forked; a fork of a fork compounds.",
                                   "redundancy": "Editable for the database: database.members and database.quorum (write quorum), database.standby and "
                                                 "database.failover_time_s. Add a database_failover or database_member_down intervention to see "
                                                 "the effect; a run then reports seconds available, degraded and unavailable. Redundancy of other "
                                                 "components is not modelled."},
                "editable_enums": {k: sorted(v) for k, v in twin_config.ENUM_OVERRIDES.items()}, "interventions": sorted(INTERVENTIONS),
                "calibration": ref["calibration"], "data_label": "synthetic laboratory defaults (not measured)"}

    @app.post("/v1/twin/calibrations", tags=["twin"], status_code=201)
    def twin_calibrate(body: CalibrationRequest, who: Who):
        """Fit the twin to a dataset, validate it on later windows and, unless asked not to, compare it once with the
        held-out windows. The run is recorded for the caller's tenant. Nothing is measured and no scenario changes."""
        permit(who, "connectors.manage")

        def run():
            model = calibrate.calibrate(body.dataset, twin_config.reference_config(), seeds=body.seeds)
            stored = calibrate.register(state.db, who.tenant_id, who.actor, model, state.clock.now())
            if body.evaluate_heldout and model["state"] in ("calibrated", "validated") and stored["heldout"] is None:
                stored = calibrate.record_heldout(state.db, who.tenant_id, model["model_id"], calibrate.evaluate_heldout(model, body.dataset, seeds=body.seeds))
            return stored
        return guarded(run)

    def plan_for(body: ResourcePlanRequest, who) -> tuple[dict, dict]:
        """The problem as answered (the model gate included) and the answer."""
        permit(who, "scenarios.run")
        problem = dict(body.problem)
        gate_source = "problem" if isinstance((problem.get("evidence") or {}).get("model_gate"), dict) else None
        if body.twin_model_id is not None:
            found = calibrate.get(state.db, who.tenant_id, body.twin_model_id)
            if found is None:
                raise service.NotFound("model not found")
            if body.gate_api_pods is None:
                raise Problem(422, "Invalid request", "gate_api_pods is needed with twin_model_id")
            demand: dict = problem["demand"] if isinstance(problem.get("demand"), dict) else {}
            evidence: dict = problem["evidence"] if isinstance(problem.get("evidence"), dict) else {}
            try:
                worst = float(demand.get("rate", 0)) * max([float(s.get("factor", 1.0)) for s in demand.get("scenarios") or [{}]])
            except (TypeError, ValueError, AttributeError):
                raise Problem(422, "Invalid planning problem", "demand is malformed") from None
            gate = calibrate.gate(found["report"], arrival_rate_rps=worst, api_pods=body.gate_api_pods, heldout=found["heldout"])
            problem["evidence"] = {**evidence, "model_gate": gate}
            gate_source = f"registry:{body.twin_model_id}"
        try:
            result = optimize.plan(problem, time_budget_s=body.time_budget_s)
        except optimize.Invalid as exc:
            raise Problem(422, "Invalid planning problem", str(exc)[:300]) from None
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            raise Problem(422, "Invalid planning problem", f"malformed value: {type(exc).__name__}") from None
        answer = result | {"model_gate_source": gate_source, "executes_nothing": True, "creates_proposal": False}
        if body.concerns is not None:
            answer["context"] = plan_context(who, sorted(set(body.concerns)))
        return problem, answer

    def plan_context(who, ids: list[str]) -> dict:
        """What is already recorded about the resources a plan concerns: open structural findings that name them and
        standing posture failures on them. Read for a person. It changes no figure of the plan, adds or relaxes no
        constraint, and authorizes nothing; an empty answer is not a statement that the resources are sound."""
        permit(who, "findings.read")
        now = state.clock.now()
        view = GraphView(state.db, who.tenant_id, now, now)
        if any(i not in view.nodes or not view.nodes[i].present for i in ids):
            raise service.NotFound("resource not found")
        wanted = set(ids)
        findings = []
        for f in structural.listing(state.db, who.tenant_id, now, state="open"):
            document = f["finding"]
            named = {str(f["subject"])} | {str(e.get(k)) for e in document.get("evidence") or [] if isinstance(e, dict) for k in ("from", "to", "node")}
            if named & wanted:
                findings.append({"finding_id": f["finding_id"], "detector": f["detector"], "severity": f["severity"], "names": sorted(named & wanted),
                                 "what": document.get("what"), "last_seen": f["last_seen"]})
        failures = [{"rule_id": r["rule_id"], "resource_id": r["resource_id"], "severity": r["severity"], "accepted_by_exception": r["exception"] is not None}
                    for r in posture.evaluate(view)["results"] if r["status"] == "fail" and r["resource_id"] in wanted]
        return {"resources": ids, "open_structural_findings": findings, "standing_posture_failures": failures,
                "review_suggested": any(x["severity"] == "high" for x in findings) or any(x["severity"] == "high" and not x["accepted_by_exception"] for x in failures),
                "changes_the_plan": False, "authorizes_nothing": True,
                "note": "Read at the time asked. Findings and failures are inputs for the person deciding: they changed no figure and no constraint of this plan. "
                        "None listed does not show the resources are sound: unscanned intervals and unrecorded facts leave nothing here."}

    @app.post("/v1/plans/resources", tags=["twin"])
    def resource_plan(body: ResourcePlanRequest, who: Who):
        """Plan over several resources at once, or abstain with the reason. Hard constraints are never relaxed. The
        answer is advice: it creates no proposal, approves nothing and changes nothing."""
        return plan_for(body, who)[1]

    @app.post("/v1/plans/resources/records", tags=["twin"], status_code=201)
    def resource_plan_keep(body: ResourcePlanRequest, who: Who):
        """Plan as above and keep the answer with its problem. Keeping the same problem again returns the first
        record. A kept plan is advice that was given: it is not a proposal and approves nothing."""
        if body.concerns is not None:
            raise Problem(422, "Invalid request", "context is read at the time asked and is not kept with a plan; ask for it with the plan, or keep the plan without it")
        problem, result = plan_for(body, who)
        try:
            return kept_plans.keep(state.db, who.tenant_id, actor=who.actor, now=state.clock.now(), problem=problem, result=result,
                                   model_gate_source=result["model_gate_source"])
        except kept_plans.Refused as exc:
            raise Problem(422, "Invalid request", str(exc)) from None

    @app.get("/v1/plans/resources/records", tags=["twin"])
    def resource_plans_kept(who: Who, limit: int = Query(50, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=10_000_000)):
        """Kept plans, newest first. The problem and the full answer are on the single record."""
        return service.page(kept_plans.listing(state.db, who.tenant_id), limit, offset)

    @app.get("/v1/plans/resources/records/{plan_id}", tags=["twin"])
    def resource_plan_kept(plan_id: str, who: Who):
        found = kept_plans.find(state.db, who.tenant_id, plan_id[:40])
        if found is None:
            raise service.NotFound("kept plan not found")
        return found

    @app.get("/v1/twin/models", tags=["twin"])
    def twin_models(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=10_000_000)):
        return service.page(calibrate.listing(state.db, who.tenant_id), limit, offset)

    @app.get("/v1/twin/models/{model_id}", tags=["twin"])
    def twin_model(model_id: str, who: Who, arrival_rate_rps: float | None = Query(None, gt=0, le=100000), api_pods: int | None = Query(None, ge=1, le=50)):
        """One calibration run. With a load, also whether the model may support a high-risk recommendation at that load."""
        found = calibrate.get(state.db, who.tenant_id, model_id)
        if found is None:
            raise service.NotFound("model not found")
        if arrival_rate_rps is not None and api_pods is not None:
            found["gate"] = calibrate.gate(found["report"], arrival_rate_rps=arrival_rate_rps, api_pods=api_pods, heldout=found["heldout"])
        return found

    @app.post("/v1/scenarios", tags=["twin"], status_code=201)
    def scenario_create(body: ScenarioRequest, who: Who):
        """Immutable copy-on-write fork of a named snapshot (or of another scenario). Identical requests return the same scenario."""
        return guarded(lambda: scenario.create(state.db, who.tenant_id, who.actor, name=body.name, now=state.clock.now(),
                                               snapshot_id=body.snapshot_id, parent_id=body.parent_id, overrides=body.overrides,
                                               interventions=body.interventions))

    @app.get("/v1/scenarios", tags=["twin"])
    def scenario_list(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0)):
        return service.page(scenario.list_scenarios(state.db, who.tenant_id), limit, offset)

    @app.get("/v1/scenarios/{scenario_id}", tags=["twin"])
    def scenario_get(scenario_id: str, who: Who):
        return scenario.resolve(state.db, who.tenant_id, scenario_id)

    def _history(who):
        now = state.clock.now()
        return experiments.demand_history(state.db, who.tenant_id, {"as_of": "9999-01-01T00:00:00Z", "known_at": now}, 15.0)

    @app.post("/v1/forecasts", tags=["twin"])
    def forecast_create(body: ForecastRequest, who: Who):
        """Point and interval demand forecast from what is known now. Nothing is stored."""
        history = _history(who)
        if not history["available"]:
            return {"status": "unknown", "reason": history.get("reason", "no demand history"), "points": []}
        out = guarded(lambda: fc.forecast(history["values"], step_s=15.0, horizon_s=float(body.horizon_s), model=body.model, lag_steps=body.lag_steps))
        recent = [{"ts": None, "value": v} for v in history["values"][-80:]]
        return out | {"vintage": {"created_at": state.clock.now(), "last_observation_at": history["last_ts"], "series_id": history["series_id"],
                                  "unit": history["unit"], "origin": history["origin"]},
                      "recent_observations": {"step_s": 15.0, "ends_at": history["last_ts"], "values": [r["value"] for r in recent]},
                      "note": "A forecast of demand only. It does not predict the effect of an intervention."}

    @app.get("/v1/forecasts/evaluation", tags=["twin"])
    def forecast_evaluation(who: Who, lag_steps: int = 0):
        history = _history(who)
        if not history["available"]:
            return {"status": "unknown", "reason": "no demand history"}
        if not 0 <= lag_steps <= 40:
            raise Problem(422, "Invalid request", "lag_steps must be in [0, 40]")
        return fc.evaluate(history["values"], step_s=15.0, lag_steps=lag_steps) | {"series_id": history["series_id"], "origin": history["origin"]}

    # ----------------------------------------------------------------------- experiments
    def _submit(who, scenario_id, kind, request, key):
        if state.db.scalar("SELECT COUNT(*) FROM experiments WHERE tenant_id = ?", (who.tenant_id,)) >= MAX_EXPERIMENTS_PER_TENANT:
            raise Problem(429, "Quota exceeded", "the per-tenant experiment quota is used up")
        return guarded(lambda: state.runner.submit(who.tenant_id, who.actor, scenario_id=scenario_id, kind=kind, request=request, idempotency_key=key))

    @app.post("/v1/experiments", tags=["twin"], status_code=202)
    def experiment_create(body: ExperimentRequest, who: Who, idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
        """Queue an asynchronous run. Returns 202 with the job; poll GET /v1/experiments/{id}. The same Idempotency-Key
        with the same body returns the same job; with a different body it is a 409."""
        fields = {"run": ("controller", "seed", "overrides", "interventions"), "benchmark": ("seeds", "overrides", "interventions"),
                  "plan-comparison": ("seeds", "weights", "candidates", "overrides", "interventions")}[body.kind]
        given = body.model_dump(exclude_none=True, exclude={"scenario_id", "kind"})
        if set(given) - set(fields):
            raise Problem(422, "Invalid twin request", f"fields {sorted(set(given) - set(fields))} do not apply to a {body.kind} experiment")
        return _submit(who, body.scenario_id, body.kind, given, idempotency_key)

    @app.get("/v1/experiments", tags=["twin"])
    def experiment_list(who: Who, limit: int = Query(50, ge=1, le=service.LIST_MAX)):
        return {"items": experiments.list_experiments(state.db, who.tenant_id, limit)}

    @app.get("/v1/experiments/{experiment_id}", tags=["twin"])
    def experiment_get(experiment_id: str, who: Who, series: bool = True):
        return experiments.get(state.db, who.tenant_id, experiment_id, include_series=series)

    @app.post("/v1/experiments/{experiment_id}/cancel", tags=["twin"])
    def experiment_cancel(experiment_id: str, who: Who):
        return state.runner.cancel(who.tenant_id, experiment_id)

    @app.post("/v1/experiments/{experiment_id}/replay", tags=["twin"])
    def experiment_replay(experiment_id: str, who: Who):
        """Recompute a single-run experiment from its manifest and compare digests. Larger kinds: `aci simulate --replay`."""
        exp = experiments.get(state.db, who.tenant_id, experiment_id)
        if exp["status"] != "succeeded":
            raise Problem(409, "Conflict", "only a succeeded experiment can be replayed")
        if exp["kind"] != "run":
            raise Problem(409, "Conflict", "replay over HTTP is limited to single runs; use the CLI for benchmarks and plan comparisons")
        history = experiments.demand_history(state.db, who.tenant_id, exp["manifest"]["snapshot"], 15.0)
        out = experiments.replay(exp["manifest"], history["values"])
        return {"experiment_id": experiment_id, "stored_result_digest": exp["manifest"]["result_digest"], "replayed_result_digest": out["result_digest"],
                "matches": out["matches"], "tolerance": "exact (bit-identical JSON)"}

    @app.post("/v1/plans/compare", tags=["optimizer"])
    def plans_compare(body: CompareRequest, who: Who, response: Response, idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
        """Feasible alternatives, trade-offs and rejected options. Runs as a job: 200 with the result when it finishes
        within wait_seconds, otherwise 202 with the job to poll."""
        request = body.model_dump(exclude_none=True, exclude={"scenario_id", "wait_seconds"})
        job = _submit(who, body.scenario_id, "plan-comparison", request, idempotency_key)
        state.runner.wait(job["experiment_id"], body.wait_seconds)
        job = experiments.get(state.db, who.tenant_id, job["experiment_id"])
        if job["status"] in ("queued", "running"):
            response.status_code = 202
        return job

    @app.get("/v1/explanations/replica-rejection", tags=["optimizer"])
    def replica_rejection(who: Who, scenario_id: str, replicas: int = 10, workers_known: bool = True):
        if not 0 <= replicas <= 50:
            raise Problem(422, "Invalid request", "replicas must be in [0, 50]")
        return capabilities.explain_replica_rejection(state.db, who.tenant_id, scenario_id, replicas, workers_known)

    # ------------------------------------------------------------------------ governance
    @app.get("/v1/governance", tags=["governance"])
    def governance_get(who: Who):
        policy = pol.tenant_policy(who.tenant_id)
        targets = [gov.target_state(state.db, who.tenant_id, r["target_uid"]) for r in
                   state.db.query("SELECT target_uid FROM sim_targets WHERE tenant_id = ? ORDER BY target_uid", (who.tenant_id,))]
        return {"settings": gov.get_settings(state.db, who.tenant_id), "modes": [{"mode": m, "permits": gov.MODE_PERMITS[m]} for m in gov.MODES],
                "policy": None if policy is None else {k: policy[k] for k in ("policy_version", "allowed_operations", "required_approvals",
                                                                              "proposal_ttl_seconds", "cooldown_seconds", "max_actions_per_hour",
                                                                              "max_snapshot_age_seconds", "max_metric_age_seconds", "lab_profile_enabled")},
                "policy_engine": state.gov.engine.engine, "executor": "simulated", "executor_calls": state.gov.executor.calls,
                "simulated_targets": targets, "production_execution": "not available in this release"}

    @app.get("/v1/governance/audit", tags=["governance"])
    def governance_audit(who: Who, limit: int = 100):
        """Refused governance requests and every change of mode or kill switch (with the previous value), newest first.
        Policy decisions, approvals and executions are on each decision (`GET /v1/decisions/{id}`)."""
        return {"items": gov.audit_trail(state.db, who.tenant_id, limit)}

    @app.get("/v1/governance/audit/integrity", tags=["governance"])
    def governance_audit_integrity(who: Who, checkpoint_row: Annotated[int | None, Query(ge=1)] = None,
                                   checkpoint_hash: Annotated[str | None, Query(pattern="^[0-9a-fA-F]{64}$")] = None):
        """Recompute the hash chain over the tenant's audit trail and report the first break, if any. Reads only. An
        intact chain shows that no covered row was changed, removed or inserted by someone unable to rewrite all of it.
        `head` is the newest row and its hash: note it somewhere this service cannot write, and pass it back later as
        `checkpoint_row` and `checkpoint_hash` to learn whether the trail up to that row is still the one you saw."""
        if (checkpoint_row is None) != (checkpoint_hash is None):
            raise Problem(422, "Invalid request", "checkpoint_row and checkpoint_hash go together")
        return gov.audit_integrity(state.db, who.tenant_id, None if checkpoint_row is None or checkpoint_hash is None else (checkpoint_row, checkpoint_hash))

    @app.put("/v1/governance", tags=["governance"])
    def governance_put(body: GovernanceUpdate, who: Who):
        """Change the tenant's mode or kill switch. Human operators only; lab modes are refused."""
        return guarded(lambda: gov.set_settings(state.db, who, state.clock.now(), mode=body.mode, kill_switch=body.kill_switch),
                       who, "settings")

    @app.post("/v1/proposals", tags=["governance"], status_code=201)
    def proposal_create(body: gov.ProposalRequest, who: Who, idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
        """Typed recommendation. Never dispatched automatically. Unknown fields are rejected; bounds cannot be widened."""
        if idempotency_key and not body.idempotency_key:
            body = body.model_copy(update={"idempotency_key": idempotency_key})
        return guarded(lambda: state.gov.propose(who, body), who, "propose")

    @app.get("/v1/proposals", tags=["governance"])
    def proposal_list(who: Who, limit: int = 50):
        return {"items": state.gov.list(who, limit)}

    @app.get("/v1/proposals/{proposal_id}", tags=["governance"])
    def proposal_get(proposal_id: str, who: Who):
        return state.gov.get(who, proposal_id)

    @app.post("/v1/proposals/{proposal_id}/review", tags=["governance"])
    def proposal_review(proposal_id: str, body: ReviewRequest, who: Who):
        """Independent review bound to the plan digest. Authors and agents cannot approve."""
        return guarded(lambda: state.gov.review(who, proposal_id, decision=body.decision, digest=body.digest), who, "review", proposal_id)

    @app.post("/v1/proposals/{proposal_id}/execute", tags=["governance"])
    def proposal_execute(proposal_id: str, who: Who, idempotency_key: Annotated[str | None, Header(max_length=120)] = None):
        """Authorized simulated action only. Requires a one-time Idempotency-Key; a repeated request never dispatches again."""
        return guarded(lambda: state.gov.execute(who, proposal_id, idempotency_key=idempotency_key or ""), who, "execute", proposal_id)

    @app.post("/v1/proposals/{proposal_id}/resume", tags=["governance"])
    def proposal_resume(proposal_id: str, who: Who):
        return guarded(lambda: state.gov.resume(who, proposal_id), who, "resume", proposal_id)

    @app.post("/v1/proposals/{proposal_id}/cancel", tags=["governance"])
    def proposal_cancel(proposal_id: str, who: Who):
        return guarded(lambda: state.gov.cancel(who, proposal_id), who, "cancel", proposal_id)

    @app.get("/v1/decisions/{decision_id}", tags=["governance"])
    def decision_get(decision_id: str, who: Who):
        return state.gov.decision(who, decision_id)

    @app.post("/v1/simulated-environment/{target_uid}/inject", tags=["governance"])
    def sim_inject(target_uid: str, body: InjectRequest, who: Who):
        """Change the isolated synthetic environment (fault, competing controller, new deployment). Simulated mode only."""
        return guarded(lambda: gov.inject(state.db, who, target_uid, fault=body.fault, controllers=body.controllers, redeploy=body.redeploy),
                       who, "inject", target_uid)

    # ---------------------------------------------------------------------- integrations
    @app.get("/v1/integrations", tags=["integrations"])
    def integration_matrix(who: Who):
        """Capability matrix of optional integrations with honest status labels. Nothing external is contacted."""
        from ..integrations import matrix
        return {"statuses": ["tested locally", "fixture-tested", "implemented but unverified", "blocked", "planned"], "rows": matrix.matrix()}

    def discovered(fn):
        from ..integrations import discovery
        try:
            return fn(discovery)
        except discovery.Refused as exc:
            raise Problem(exc.status, "Refused", exc.detail) from exc
        except service.NotFound as exc:
            raise Problem(404, "Not found", str(exc)) from exc

    @app.get("/v1/experiments/{experiment_id}/bundle", tags=["integrations"])
    def experiment_bundle(experiment_id: str, who: Who):
        """De-identified bundle of one finished experiment for an external discovery tool. Nothing is sent anywhere."""
        return discovered(lambda d: d.export_bundle(state.db, who.tenant_id, experiment_id))

    @app.get("/v1/integrations/equations", tags=["integrations"])
    def equation_list(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0)):
        return discovered(lambda d: service.page(d.list_equations(state.db, who.tenant_id), limit, offset) | {
                                     "note": "Proposals are data. No expression is evaluated and no model reads an accepted equation."})

    @app.post("/v1/integrations/equations", tags=["integrations"], status_code=201)
    def equation_submit(body: EquationRequest, who: Who):
        """Record an equation a discovery tool proposes for a bundle. It stays 'proposed' until reviewed."""
        require(who, "operator")
        return discovered(lambda d: d.submit_equation(state.db, who.tenant_id, who.actor, state.clock.now(), **body.model_dump()))

    @app.post("/v1/integrations/equations/{proposal_id}/review", tags=["integrations"])
    def equation_review(proposal_id: str, body: EquationReview, who: Who):
        """Accept or reject a proposed equation. Approver role; the submitter cannot review their own proposal."""
        require(who, "approver")
        return discovered(lambda d: d.review_equation(state.db, who.tenant_id, who.actor, state.clock.now(), proposal_id,
                                                      decision=body.decision, rationale=body.rationale))

    # ---------------------------------------------------------------------- capabilities
    @app.get("/v1/capabilities", tags=["agent"])
    def capability_list(who: Who):
        return capabilities.describe()

    @app.post("/v1/capabilities/{name}", tags=["agent"])
    def capability_call(name: str, body: CapabilityCall, who: Who):
        """Typed, tenant-scoped, budgeted call. No model is involved; results are data."""
        key = (who.tenant_id, who.actor)
        session = state.agent_calls.get(key)
        if session is None:
            session = state.agent_calls[key] = capabilities.Session(state.db, state.clock, who, state.gov,
                                                                    experiments.Runner(state.db, state.clock, synchronous=True))
        session.who = who
        require(who, capabilities.CAPABILITIES[name][1]) if name in capabilities.CAPABILITIES else None
        return guarded(lambda: session.call(name, body.arguments), who, f"capability:{name[:40]}")
