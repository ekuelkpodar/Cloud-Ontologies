"""HTTP API (brief §12). Versioned under /v1, typed bodies with unknown fields rejected, bounded
pagination, tenant from the authenticated principal only, request ids and RFC 7807 problem details.
No endpoint executes caller-supplied SQL, SPARQL updates, file paths or URLs."""


import re
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import unquote

import numpy as np
from fastapi import APIRouter, Body, Depends, FastAPI, Header, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from ucio import ONTOLOGY_VERSION
from ucio import __version__ as UCIO_VERSION
from ucio.jsonld import RemoteContextRefused
from ucio.temporal import FixedClock, TimestampError, norm_ts, parse_ts
from ucio.validation import parse_text, validate_two_phase
from ucio.vocab import changelog as vocab_changelog
from ucio.vocab import constraints as vocab_constraints
from ucio.vocab import deprecations, modules, search_terms
from ucio.vocab import query_examples as vocab_queries

from ..connectors.registry import coverage as mapper_coverage
from ..governance import runbooks
from ..graph import anomaly, sparse, spectral
from ..graph import findings as structural
from ..graph.view import GraphView
from ..ingestion import cloudevents
from ..ingestion.bus import Backpressure, IngestLog, Refused, materialize
from ..ingestion.loader import FixtureLoader
from ..security import imports as finding_imports
from ..security import posture
from ..store.db import Database, open_database
from ..twin import cascade, kept_cascades
from . import access, evidence, questions, service
from . import responses as response_shapes
from .auth import PERMISSIONS, AuthError, Principal, permit, require, resolve

MAX_VALIDATION_BYTES = 256 * 1024
MAX_PAGE = 200
_ESCAPED_NUL = re.compile(rb"(?<!\\)(?:\\\\)*\\u0000")   # \u0000 in JSON, but not an escaped backslash followed by u0000
CASCADE_WORK_LIMIT = 20_000_000
SYNCHRONOUS_SPECTRAL_MAX_NODES = 5_000
MAX_OFFSET = 10_000_000          # far past any list here; a larger one is a mistake, and a 64-bit store cannot take an unbounded one
RATE_LIMIT_PER_MINUTE = 1200


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AliasLookup(Strict):
    alias_kind: str = Field(min_length=1, max_length=80)
    alias: str = Field(min_length=1, max_length=512)
    valid_at: str | None = Field(default=None, max_length=40)
    known_at: str | None = Field(default=None, max_length=40)


class ValidationRequest(Strict):
    format: Literal["turtle", "json-ld"] = "turtle"
    content: str = Field(max_length=MAX_VALIDATION_BYTES)


class IngestionRequest(Strict):
    pack: Literal["inventory", "catalog", "operations", "owner-correction", "all"]
    until: str | None = None


class EventBatch(Strict):
    """Envelopes for the caller's own tenant. Each one is checked, redacted and reconciled by the same pipeline as a
    fixture; an envelope that names another tenant is refused before it is stored."""
    envelopes: list[dict] = Field(min_length=1, max_length=500)
    classification: Literal["inventory", "telemetry", "billing", "security", "deployment"] = "inventory"


class GraphQuery(Strict):
    """One bounded analytics query on the caller's graph at a valid time and a knowledge time."""
    query: Literal["summary", "reach", "shortest_path", "components", "dependents_ranking", "bottlenecks",
                   "spectrum", "weakest_cut", "clusters", "topology", "symmetry", "orbits", "failure_domains", "redundancy", "communities"]
    k: int = Field(default=8, ge=2, le=32)
    weighted: bool = False
    node: str | None = Field(default=None, max_length=80)
    target: str | None = Field(default=None, max_length=80)
    direction: Literal["out", "in", "both"] = "out"
    depth: int | None = Field(default=None, ge=0, le=50)
    layers: list[Literal["resource", "service", "iam", "connectivity", "observability", "financial", "organizational", "failure-domain", "governance"]] | None = Field(default=None, max_length=9)
    max_nodes: int = Field(default=5_000, ge=1, le=50_000)
    max_seconds: float = Field(default=1.0, gt=0, le=5.0)
    top: int = Field(default=20, ge=1, le=200)
    limit: int = Field(default=200, ge=1, le=1000)
    offset: int = Field(default=0, ge=0, le=MAX_OFFSET)
    valid_at: str | None = None
    known_at: str | None = None


class CascadeRequest(Strict):
    """A what-if failure scenario. With no `model`, one is derived from the caller's recorded graph by stated rules.
    The scenario runs on the model only; nothing is injected anywhere."""
    model: dict | None = None
    scenario: dict
    seeds: int = Field(default=200, ge=1, le=1000)
    interventions: list[dict] = Field(default_factory=list, max_length=10)
    criticality: bool = False
    valid_at: str | None = None
    known_at: str | None = None


class IncidentReport(Strict):
    """An incident on one of the caller's services. Symptoms are typed; free text is not accepted."""
    service_id: str = Field(max_length=80)
    started_at: str
    symptoms: list[Literal["latency", "errors", "unavailable", "queue_backlog", "saturation"]] = Field(min_length=1, max_length=5)
    baseline_valid_at: str | None = None


class PostureRecord(Strict):
    """Evaluate and keep the answers. Every answer is kept, so there is no status filter or paging here."""
    rule_ids: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=50)
    parameters: dict = Field(default_factory=dict)
    valid_at: str | None = None
    known_at: str | None = None


class PostureEvaluation(Strict):
    """Evaluate posture rules on the caller's recorded graph. Parameters are the caller's own statements (for
    example which Kubernetes versions it considers supported) and are echoed back as such."""
    rule_ids: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=50)
    parameters: dict = Field(default_factory=dict)
    statuses: list[Literal["pass", "fail", "unknown", "stale"]] | None = Field(default=None, max_length=4)
    limit: int = Field(default=200, ge=1, le=1000)
    offset: int = Field(default=0, ge=0, le=MAX_OFFSET)
    valid_at: str | None = None
    known_at: str | None = None


class PostureException(Strict):
    rule_id: str = Field(max_length=80)
    resource_id: str = Field(max_length=80)
    owner: str = Field(min_length=1, max_length=120)
    justification: str = Field(min_length=1, max_length=500)
    expires_at: str


class StructuralScan(Strict):
    """Compare the caller's graph at two valid times. `history_valid_at` gives earlier times, oldest first, from which
    the usual amount of change is taken. `expected_nodes` are resources named by a declared deployment or maintenance."""
    baseline_valid_at: str
    valid_at: str | None = None
    known_at: str | None = None
    history_valid_at: list[str] = Field(default_factory=list, max_length=12)
    expected_nodes: list[Annotated[str, Field(max_length=80)]] = Field(default_factory=list, max_length=500)
    incomplete_classes: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=50)
    store: bool = True


class FindingTriage(Strict):
    state: Literal["open", "acknowledged", "dismissed", "resolved"]
    note: str | None = Field(default=None, max_length=500)
    feedback: Literal["useful", "not_useful"] | None = None


class FindingSuppression(Strict):
    detector: str = Field(max_length=60)
    subject: str = Field(default="*", max_length=600)
    reason: str = Field(min_length=1, max_length=500)
    expires_at: str


class ConflictDecision(Strict):
    decision: Literal["prefer", "both-valid", "reopen"]
    rationale: str = Field(min_length=1, max_length=500)
    preferred_assertion: str | None = Field(default=None, max_length=80)


class SnapshotRequest(Strict):
    name: str | None = Field(default=None, max_length=80)
    as_of: str | None = None
    known_at: str | None = None


PROBLEM_SCHEMA = {
    "type": "object", "title": "Problem",
    "description": "Every error response. Extra members depend on the problem (for example `errors` or `retry_after_seconds`).",
    "required": ["type", "title", "status", "detail", "instance", "request_id"],
    "properties": {"type": {"type": "string", "format": "uri"}, "title": {"type": "string"}, "status": {"type": "integer", "minimum": 400, "maximum": 599},
                   "detail": {"type": "string"}, "instance": {"type": "string"}, "request_id": {"type": ["string", "null"]},
                   "errors": {"type": "array", "items": {"type": "object", "required": ["field", "problem"],
                                                         "properties": {"field": {"type": "string"}, "problem": {"type": "string"}}}},
                   "retry_after_seconds": {"type": "number"}},
    "additionalProperties": True,
}


class Problem(Exception):
    def __init__(self, status: int, title: str, detail: str = "", **extra):
        self.status, self.title, self.detail, self.extra = status, title, detail, extra


class AppState:
    def __init__(self, db: Database, clock, auth_mode: str, verifier=None):
        self.db, self.clock, self.auth_mode, self.verifier = db, clock, auth_mode, verifier
        self.loader = FixtureLoader(db, clock if isinstance(clock, FixedClock) else None)
        self.rate: dict[tuple[str, int], int] = {}
        self.idempotency: dict[tuple[str, str], dict] = {}
        self.runner: Any = None        # the experiment runner, attached by routes_ops.extend
        self.log = IngestLog(db, clock)
        self.snapshots, self.graph_cache = sparse.SnapshotStore(), sparse.ResultCache()
        self.snapshot_keys: dict[tuple, str] = {}


def problem_response(request: Request, status: int, title: str, detail: str = "", **extra) -> JSONResponse:
    body = {"type": f"https://example.org/ucio/problems/{title.lower().replace(' ', '-')}", "title": title, "status": status,
            "detail": detail, "instance": request.url.path, "request_id": getattr(request.state, "request_id", None), **extra}
    return JSONResponse(body, status_code=status, media_type="application/problem+json",
                        headers={"X-Request-ID": body["request_id"] or ""})


def create_app(db_url: str = ":memory:", *, clock=None, load_demo: bool = False, auth_mode: str = "demo",
               static_dir: str | Path | None = None, db: Database | None = None, verifier=None) -> FastAPI:
    database = db or open_database(db_url)
    state = AppState(database, clock or FixedClock("2026-01-01T10:40:00Z"), auth_mode, verifier)
    if load_demo and database.scalar("SELECT COUNT(*) FROM events") == 0:
        state.loader.run()
    app = FastAPI(title="Applied Insight Autonomous Cloud Intelligence Platform — UCIO API", version=UCIO_VERSION,
                  description="Offline, synthetic-data release. No endpoint contacts a cloud provider or cluster.",
                  docs_url=None, openapi_url="/v1/openapi.json", redoc_url=None)
    app.state.aci = state
    from .docs_page import docs_page
    app.add_api_route("/v1/docs", docs_page, include_in_schema=False)   # self-contained page: no CDN, works offline

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID", "")[:64] or uuid.uuid4().hex
        # A NUL character is never part of an identifier, a name or a query here, and PostgreSQL cannot store one in
        # text: refuse it at the door on every store instead of failing in the database on one of them.
        nul = "\x00" in unquote(request.url.path) or "\x00" in unquote(request.url.query)
        if not nul and request.method in ("POST", "PUT", "PATCH"):
            body = await request.body()
            nul = b"\x00" in body or bool(_ESCAPED_NUL.search(body))
        if nul:
            response = problem_response(request, 422, "Invalid request", "the request contains a NUL character")
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"  # responses are tenant-scoped: never cache them in shared caches
        return response

    @app.exception_handler(Problem)
    async def on_problem(request: Request, exc: Problem):
        response = problem_response(request, exc.status, exc.title, exc.detail, **exc.extra)
        if "retry_after_seconds" in exc.extra:
            response.headers["Retry-After"] = str(exc.extra["retry_after_seconds"])
        return response

    @app.exception_handler(AuthError)
    async def on_auth(request: Request, exc: AuthError):
        return problem_response(request, exc.status, {401: "Unauthenticated", 403: "Forbidden"}.get(exc.status, "Unavailable"), exc.detail)

    @app.exception_handler(service.NotFound)
    async def on_not_found(request: Request, exc: service.NotFound):
        return problem_response(request, 404, "Not found", str(exc))

    @app.exception_handler(RequestValidationError)
    async def on_invalid(request: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"]), "problem": e["type"]} for e in exc.errors()]
        return problem_response(request, 422, "Invalid request", "request does not match the schema", errors=errors)

    @app.exception_handler(TimestampError)
    async def on_time(request: Request, exc: TimestampError):
        return problem_response(request, 400, "Invalid timestamp", str(exc))

    def principal(request: Request, authorization: Annotated[str | None, Header()] = None) -> Principal:
        who = resolve(authorization, state.auth_mode, state.verifier)
        now = time.monotonic()
        minute = int(now // 60)
        bucket = (who.tenant_id, minute)
        if bucket not in state.rate:      # a new minute for this tenant: forget every counter of earlier minutes
            for old in [k for k in state.rate if k[1] < minute]:
                del state.rate[old]
        state.rate[bucket] = state.rate.get(bucket, 0) + 1
        if state.rate[bucket] > RATE_LIMIT_PER_MINUTE:
            raise Problem(429, "Quota exceeded", "per-tenant request quota exceeded; retry in the next minute",
                          retry_after_seconds=max(1, int(60 - now % 60)))
        request.state.principal = who
        access.enforce(who, request.method, getattr(request.scope.get("route"), "path", None))
        return who

    Who = Annotated[Principal, Depends(principal)]
    # A stored row number: anything a 64-bit store cannot hold is refused here instead of failing in the database.
    RowId = Annotated[int, PathParam(ge=1, le=2**63 - 1)]

    def times(valid_at: str | None, known_at: str | None) -> tuple[str, str]:
        now = state.clock.now()
        return norm_ts(valid_at) if valid_at else now, norm_ts(known_at) if known_at else now

    v1 = APIRouter(prefix="/v1")

    @v1.get("/health", tags=["meta"])
    def health():
        return {"status": "ok", "version": UCIO_VERSION, "mode_default": "advise", "live_connectors": "none"}

    @v1.get("/me", tags=["meta"])
    def me(who: Who):
        return {"tenant": who.tenant_id, "actor": who.actor, "roles": list(who.roles), "kind": who.kind,
                "permissions": [p for p in PERMISSIONS if who.can(p)],      # so a client can leave out what would be refused; the server still decides
                "identity_note": "demo identity (synthetic tenant); not an authentication mechanism"}

    @v1.get("/time", tags=["meta"])
    def clock_info(who: Who):
        fixed = isinstance(state.clock, FixedClock)
        marks = sorted({s["at"] for s in state.loader.steps(tenants=[who.tenant_id])}) if fixed else []
        return {"now": state.clock.now(), "clock": "fixed demo clock (not live)" if fixed else "system", "timeline_marks": marks}

    # ---------------------------------------------------------------- ontology
    @v1.get("/ontology/terms", tags=["ontology"])
    def ontology_terms(who: Who, q: str = Query("", max_length=80), kind: Literal["class", "relation", "property", "individual"] | None = None,
                       include_deprecated: bool = True, limit: int = Query(50, ge=1, le=MAX_PAGE), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        found = search_terms(q, kind=kind, include_deprecated=include_deprecated)
        coverage_by_class: dict[str, list[dict]] = {}
        for row in mapper_coverage():
            coverage_by_class.setdefault(row["canonical_class"], []).append({"provider": row["provider"], "native_kind": row["native_kind"], "status": row["status"]})
        shapes, queries = vocab_constraints(), vocab_queries()
        constrained_on: dict[str, list[str]] = {}
        for cls, rows in shapes.items():
            for row in rows:
                constrained_on.setdefault(str(row["path"]), []).append(cls)
        items = [t.as_dict() | {"provider_mappings": coverage_by_class.get(t.name, []),
                                # rules a record of this class must satisfy, and for a property the classes that constrain it
                                "constraints": shapes.get(t.name, []), "constrained_on": sorted(set(constrained_on.get(t.name, []))),
                                "query_examples": [{k: q[k] for k in ("file", "description", "text")} for q in queries if t.name in q["terms"]]}
                 for t in found[offset:offset + limit]]
        return {"total": len(found), "limit": limit, "offset": offset, "items": items,
                "next_offset": offset + limit if offset + limit < len(found) else None}

    @v1.get("/ontology/modules", tags=["ontology"])
    def ontology_modules(who: Who):
        return {"version": ONTOLOGY_VERSION, "modules": modules(), "deprecations": deprecations(), "changes": vocab_changelog(),
                "constraint_note": "Constraints are read from ontology/shapes; a class also inherits what its parents declare when data is validated."}

    @v1.get("/ontology/mappings", tags=["ontology"])
    def ontology_mappings(who: Who):
        return {"mapper_coverage": mapper_coverage(), "note": "Mapper coverage is fixture-tested. No live connector is verified."}

    @v1.post("/validation", tags=["ontology"])
    def validation(body: ValidationRequest, who: Who):
        """Validate a bounded local payload. Nothing is persisted; remote contexts and imports are refused."""
        try:
            graph = parse_text(body.content, "json-ld" if body.format == "json-ld" else "turtle")
        except RemoteContextRefused as exc:
            raise Problem(400, "Remote context refused", str(exc)) from exc
        except Exception as exc:  # parser errors are reported, never the payload
            raise Problem(400, "Unparseable payload", type(exc).__name__ + ": " + str(exc)[:200]) from exc
        report, _ = validate_two_phase(graph)
        return report.as_dict() | {"persisted": False}

    # ---------------------------------------------------------------- ingestion
    @v1.post("/ingestions", tags=["ingestion"], status_code=201)
    def ingestions(body: IngestionRequest, who: Who, idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
        """Import a known fixture pack for the caller's tenant. Replays are no-ops (events are idempotent)."""
        require(who, "operator")
        if not isinstance(state.clock, FixedClock):
            raise Problem(409, "Fixture ingestion disabled", "fixture packs need the fixed demo clock")
        key = (who.tenant_id, idempotency_key or "")
        if idempotency_key and key in state.idempotency:
            first = state.idempotency[key]
            if first["request"] != body.model_dump():
                raise Problem(409, "Idempotency key reused", "this key was already used for a different ingestion request; nothing was ingested")
            return first["summary"] | {"idempotent_replay": True}
        now = state.clock.now()
        result = state.loader.run(packs=None if body.pack == "all" else [body.pack], tenants=[who.tenant_id], until=body.until, set_now=False)
        state.clock.set(now)
        summary = {"pack": body.pack, "tenant": who.tenant_id, "steps": [
            {"at": s["at"], "kind": s["kind"], "file": s["file"], "coverage": s.get("coverage"), "tombstoned": s.get("tombstoned"),
             "report": {k: s["report"][k] for k in ("received", "accepted", "duplicates", "conflicts", "quarantined", "quarantine_reasons", "redaction")} if s.get("report") else None,
             "stats": s.get("stats")} for s in result["steps"]], "inference": result["inference"].get(who.tenant_id),
            "projected_outbox_rows": result["projected_outbox_rows"], "idempotent_replay": False}
        if idempotency_key:
            state.idempotency[key] = {"request": body.model_dump(), "summary": summary}
        return summary

    @v1.post("/ingest/events", tags=["ingestion"], status_code=202)
    def ingest_events(body: EventBatch, who: Who):
        """Append envelopes to the durable ingestion log and apply what is waiting. Repeating an event id is a no-op.
        When the log is full the answer is 429 with Retry-After and nothing from the refused envelope on is kept."""
        permit(who, "connectors.manage")
        added = repeated = 0
        for index, envelope in enumerate(body.envelopes):
            try:
                _, new = state.log.publish(who.tenant_id, envelope, classification=body.classification)
            except Refused as exc:
                raise Problem(422, "Envelope refused", f"envelope {index}: {exc}", published=added, repeated=repeated) from None
            except Backpressure as exc:
                raise Problem(429, "Ingestion log full", str(exc), retry_after_seconds=5, published=added, repeated=repeated) from None
            added, repeated = added + new, repeated + (not new)
        report = materialize(state.log, state.loader.pipeline, limit=1000, actor=who.actor)
        return {"published": added, "repeated": repeated, "applied": {k: getattr(report, k) for k in ("received", "accepted", "duplicates", "conflicts", "quarantined", "unchanged", "tombstones")},
                "quarantine_reasons": report.quarantine_reasons, "health": state.log.health("materializer", who.tenant_id)}

    @v1.post("/ingest/cloudevents", tags=["ingestion"], status_code=202)
    def ingest_cloudevents(who: Who, body: Annotated[dict | list, Body(description="One CloudEvents 1.0 event in the JSON format, or a batch: a JSON array of events.")]):
        """Envelopes wrapped as CloudEvents 1.0 (structured mode, JSON). Only this platform's own event type is
        accepted, and the tenant is the caller's. The same log, checks and idempotency as `/v1/ingest/events`."""
        permit(who, "connectors.manage")
        added = repeated = 0
        try:
            events = cloudevents.events_of(body)
        except Refused as exc:
            raise Problem(422, "Event refused", str(exc)) from None
        for index, event in enumerate(events):
            try:
                envelope, classification = cloudevents.unwrap(event, who.tenant_id)
                _, new = state.log.publish(who.tenant_id, envelope, classification=classification)
            except Refused as exc:
                raise Problem(422, "Event refused", f"event {index}: {exc}", published=added, repeated=repeated) from None
            except Backpressure as exc:
                raise Problem(429, "Ingestion log full", str(exc), retry_after_seconds=5, published=added, repeated=repeated) from None
            added, repeated = added + new, repeated + (not new)
        report = materialize(state.log, state.loader.pipeline, limit=1000, actor=who.actor)
        return {"published": added, "repeated": repeated, "applied": {k: getattr(report, k) for k in ("received", "accepted", "duplicates", "conflicts", "quarantined", "unchanged", "tombstones")},
                "quarantine_reasons": report.quarantine_reasons, "health": state.log.health("materializer", who.tenant_id)}

    @v1.get("/ingest/health", tags=["ingestion"])
    def ingest_health(who: Who):
        """Lag and failures of the ingestion log for the caller's tenant only."""
        permit(who, "inventory.read")
        return state.log.health("materializer", who.tenant_id) | {"set_aside_records": state.log.set_aside("materializer", who.tenant_id)}

    # ---------------------------------------------------------------- resources and graph
    @v1.get("/resources", tags=["graph"])
    def resources(who: Who, provider: str | None = Query(None, max_length=40), type: str | None = Query(None, max_length=60),
                  owner: str | None = Query(None, max_length=60), evidence: Literal["observed", "declared"] | None = None,
                  q: str | None = Query(None, max_length=80), scope: str | None = Query(None, max_length=60),
                  valid_at: str | None = None, known_at: str | None = None,
                  limit: int = Query(50, ge=1, le=MAX_PAGE), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        """`scope` is the opaque id of an account, subscription, project, compartment, cluster or namespace record."""
        va, ka = times(valid_at, known_at)
        return service.list_resources(state.db, who.tenant_id, va, ka, provider=provider, cls=type, owner=owner, evidence=evidence,
                                      q=q, scope=scope, limit=limit, offset=offset)

    @v1.get("/resources/{resource_id}", tags=["graph"])
    def resource(resource_id: str, who: Who, valid_at: str | None = None, known_at: str | None = None):
        return service.resource_detail(state.db, who.tenant_id, resource_id, *times(valid_at, known_at))

    @v1.post("/aliases/lookup", tags=["graph"])
    def alias_lookup(body: AliasLookup, who: Who):
        """Which resources of the caller's tenant did this name refer to at that time? Returns candidates, never a single
        resolved identity. The alias goes in the body, not the URL, and is compared by hash."""
        from ..graph import aliases
        try:
            return aliases.lookup(state.db, who.tenant_id, alias_kind=body.alias_kind, alias=body.alias,
                                  valid_at=body.valid_at or state.clock.now(), known_at=body.known_at)
        except ValueError as exc:
            raise Problem(422, "Invalid request", str(exc)[:200]) from exc

    @v1.get("/graph/neighborhood", tags=["graph"])
    def neighborhood(who: Who, center: str = Query(max_length=60), depth: int = Query(1, ge=0, le=4), valid_at: str | None = None,
                     known_at: str | None = None, limit: int = Query(150, ge=1, le=400),
                     direction: str = Query("both", pattern="^(out|in|both)$", description="follow relationships out of each entity, into it, or both"),
                     predicate: list[str] | None = Query(None, max_length=10, description="only follow these relationships; repeat the parameter")):
        view = GraphView(state.db, who.tenant_id, *times(valid_at, known_at))
        if state.db.one("SELECT 1 AS x FROM resources WHERE tenant_id = ? AND resource_id = ?", (who.tenant_id, center)) is None:
            raise service.NotFound("resource not found")
        requested, center = center, view.canonical(center)   # an id absorbed by a merge leads to the surviving record
        return view.neighborhood(center, depth, limit, direction, frozenset(predicate) if predicate else None) | {"center": center, "depth": depth, "owner": view.owner(center),
                                                          **({"requested": requested} if requested != center else {})}

    @v1.get("/graph/impact", tags=["graph"])
    def impact(who: Who, unavailable: Annotated[list[str], Query(max_length=20)] = [], valid_at: str | None = None, known_at: str | None = None):  # noqa: B006
        """What-if: state of each business capability if the listed resources were unavailable. Nothing is written."""
        view = GraphView(state.db, who.tenant_id, *times(valid_at, known_at))
        unavailable = list(dict.fromkeys(view.canonical(u) for u in unavailable))   # merged ids count as their surviving record
        unknown = [u for u in unavailable if u not in view.nodes]
        if unknown:
            raise service.NotFound("resource not found")
        return {"valid_at": view.valid_at, "known_at": view.known_at, "unavailable": [{"id": u, "label": view.label(u)} for u in unavailable],
                "capabilities": view.impact(set(unavailable)),
                "limitations": ["Structural evaluation of declared dependencies; capacity effects need the twin."]}

    @v1.get("/graph/path", tags=["graph"])
    def graph_path(who: Who, source: Annotated[str, Query(max_length=80)], target: Annotated[str, Query(max_length=80)],
                   valid_at: str | None = None, known_at: str | None = None):
        """The shortest chain of statements that links two resources, each hop with the statement that supports it."""
        view = GraphView(state.db, who.tenant_id, *times(valid_at, known_at))
        a, b = view.canonical(source), view.canonical(target)
        if a not in view.nodes or b not in view.nodes:
            raise service.NotFound("resource not found")
        hops = view.shortest_path(a, b)
        return {"valid_at": view.valid_at, "known_at": view.known_at, "source": {"id": a, "label": view.label(a)},
                "target": {"id": b, "label": view.label(b)}, "found": hops is not None, "length": None if hops is None else len(hops),
                "hops": hops or [], "evidence": [h["statement"]["assertion_id"] for h in hops or []],
                "limitations": ["Shortest by number of statements, not by strength or confidence; other paths may exist.",
                                "Relationships are followed in both directions; a path is a chain of recorded statements, not proof of dependency.",
                                "Limited to 12 statements."]}

    def snapshot_at(tenant: str, valid: str, known: str) -> sparse.Snapshot:
        """The tenant's sparse snapshot at these times, rebuilt when the tenant's history has changed."""
        high_water = state.db.scalar("SELECT COALESCE(MAX(seq), 0) FROM events WHERE tenant_id = ?", (tenant,))
        marker = (tenant, valid, known, high_water)
        try:
            return state.snapshots.get(tenant, state.snapshot_keys.get(marker, ""))
        except KeyError:
            snapshot = sparse.from_view(GraphView(state.db, tenant, valid, known))
            if len(state.snapshot_keys) > 64:
                state.snapshot_keys.clear()
            state.snapshot_keys[marker] = state.snapshots.put(snapshot)
            return snapshot

    @v1.post("/graph/analytics", tags=["graph"])
    def graph_analytics(body: GraphQuery, who: Who):
        """A bounded query on a sparse snapshot of the caller's graph. The snapshot is rebuilt when the tenant's history
        changes; every answer says whether it is exact or was cut short by the budget."""
        permit(who, "inventory.read")
        valid, known = times(body.valid_at, body.known_at)
        snapshot = snapshot_at(who.tenant_id, valid, known)
        budget = sparse.Budget(max_nodes=body.max_nodes, max_seconds=body.max_seconds)
        layers = tuple(body.layers) if body.layers is not None else None
        needs = {"reach": ("node",), "shortest_path": ("node", "target")}.get(body.query, ())
        if any(getattr(body, name) is None for name in needs):
            raise Problem(422, "Invalid request", f"{body.query} needs {' and '.join(needs)}")
        try:
            if body.query == "summary":
                result: dict = snapshot.summary() | {"query": "summary", "snapshot": snapshot.key, "exact": True, "truncated": False, "seconds": 0.0}
            elif body.query == "reach":
                result = state.graph_cache.run(snapshot, sparse.reach, body.node, direction=body.direction, depth=body.depth, layers=layers, budget=budget)
            elif body.query == "shortest_path":
                result = state.graph_cache.run(snapshot, sparse.shortest_path, body.node, body.target, direction=body.direction, layers=layers, budget=budget)
            elif body.query == "components":
                result = state.graph_cache.run(snapshot, sparse.components, layers=layers)
            elif body.query == "dependents_ranking":
                result = state.graph_cache.run(snapshot, sparse.dependents_ranking, layers=layers or ("service",), top=body.top)
            elif body.query == "failure_domains":
                result = state.graph_cache.run(snapshot, sparse.failure_domains, top=body.top, budget=budget)
            elif body.query == "redundancy":
                result = state.graph_cache.run(snapshot, sparse.redundancy, top=body.top, budget=budget)
            elif body.query == "bottlenecks":
                result = state.graph_cache.run(snapshot, sparse.bottlenecks, layers=layers or ("service",), top=body.top)
            else:
                if snapshot.n > SYNCHRONOUS_SPECTRAL_MAX_NODES:
                    raise sparse.Unsupported(f"{body.query} is answered in the request only up to {SYNCHRONOUS_SPECTRAL_MAX_NODES} nodes; this graph has {snapshot.n}")
                run = {"spectrum": lambda: spectral.spectrum(snapshot, k=body.k, layers=layers, weighted=body.weighted),
                       "weakest_cut": lambda: spectral.weakest_cut(snapshot, layers=layers, weighted=body.weighted),
                       "clusters": lambda: spectral.clusters(snapshot, k=body.k, layers=layers),
                       "communities": lambda: spectral.communities(snapshot, layers=layers, weighted=body.weighted, top=body.top),
                       "topology": lambda: spectral.topology(snapshot, layers=layers),
                       "symmetry": lambda: spectral.refinement(snapshot, layers=layers),
                       "orbits": lambda: spectral.orbits(snapshot, layers=layers)}[body.query]
                result = run() | {"truncated": False}
        except KeyError:
            raise service.NotFound("resource not found") from None
        except sparse.Unsupported as exc:
            raise Problem(422, "Query not offered for this graph", str(exc)) from None
        except ValueError as exc:
            raise Problem(422, "Invalid request", str(exc)[:200]) from None
        found = result.get("nodes")
        if isinstance(found, list):
            result = result | {"nodes": found[body.offset:body.offset + body.limit], "offset": body.offset, "limit": body.limit}
        return result | {"valid_at": valid, "known_at": known, "described": snapshot.described,
                         "limitations": ["Paths and reach are counted in hops over recorded statements; a path is not proof of dependency.",
                                         "A truncated answer is a lower bound.", "Direct-dependents ranking does not see indirect reliance."]}

    def run_cascade(body: CascadeRequest, who) -> tuple[dict, dict]:
        """What was run (for a record) and the answer."""
        permit(who, "scenarios.run")
        valid, known = times(body.valid_at, body.known_at)
        try:
            if body.model is not None:
                model = cascade.check_model(body.model)
                source: dict = {"from": "request"}
            else:
                snapshot = snapshot_at(who.tenant_id, valid, known)
                model = cascade.from_snapshot(snapshot)
                source = {"from": "graph", "tenant": who.tenant_id, "snapshot": snapshot.key, "valid_at": valid, "known_at": known, "derivation": cascade.DERIVATION}
            runs = body.seeds * (1 + len(body.interventions))
            if runs * (len(model["nodes"]) + len(model["dependencies"])) > CASCADE_WORK_LIMIT:
                raise Problem(422, "Scenario too large for a request", f"seeds x variants x model size is limited to {CASCADE_WORK_LIMIT}; use fewer seeds")
            out: dict = {"model": source | {"nodes": len(model["nodes"]), "groups": len(model["groups"]), "dependencies": len(model["dependencies"]),
                                            "unreviewed_inferred": sum(1 for d in model["dependencies"] if d["origin"] == "inferred" and not d["reviewed"])},
                         "result": cascade.simulate(model, body.scenario, seeds=body.seeds), "comparison": None, "criticality": None}
            if body.interventions:
                out["comparison"] = cascade.compare(model, body.scenario, body.interventions, seeds=body.seeds)
            if body.criticality:
                out["criticality"] = cascade.criticality(model, horizon_s=float(body.scenario.get("horizon_s", 3600)))
        except cascade.Invalid as exc:
            raise Problem(422, "Invalid model or scenario", str(exc)[:300]) from None
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            raise Problem(422, "Invalid model or scenario", f"malformed value: {type(exc).__name__}") from None
        ran = {"scenario": body.scenario, "seeds": body.seeds, "interventions": body.interventions, "criticality": body.criticality,
               "model": body.model if body.model is not None else {"derived_from_graph_snapshot": source["snapshot"]}}
        return ran, out | {"executes_nothing": True}

    @v1.post("/cascades/simulations", tags=["twin"])
    def cascade_simulation(body: CascadeRequest, who: Who):
        """Run a failure scenario on a model: the one given, or one derived from the caller's graph. The answer is
        conditional on the scenario and the model. Nothing is stored, injected or changed."""
        return run_cascade(body, who)[1]

    @v1.post("/cascades/simulations/records", tags=["twin"], status_code=201)
    def cascade_simulation_keep(body: CascadeRequest, who: Who):
        """Run as above and keep the answer with the request as run. Keeping the same request on the same model again
        returns the first record. A record is a conditional what-if, not a forecast; nothing is injected or changed."""
        ran, answer = run_cascade(body, who)
        try:
            return kept_cascades.keep(state.db, who.tenant_id, actor=who.actor, now=state.clock.now(), request=ran, answer=answer)
        except kept_cascades.Refused as exc:
            raise Problem(422, "Invalid request", str(exc)) from None

    @v1.get("/cascades/simulations/records", tags=["twin"])
    def cascade_simulations_kept(who: Who, limit: int = Query(50, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        """Kept simulations, newest first. The request and the full answer are on the single record."""
        return service.page(kept_cascades.listing(state.db, who.tenant_id), limit, offset)

    @v1.get("/cascades/simulations/records/{simulation_id}", tags=["twin"])
    def cascade_simulation_kept(simulation_id: Annotated[str, PathParam(max_length=40)], who: Who):
        found = kept_cascades.find(state.db, who.tenant_id, simulation_id)
        if found is None:
            raise service.NotFound("kept simulation not found")
        return found

    @v1.get("/runbooks", tags=["incidents"])
    def runbook_catalog(who: Who):
        """The versioned runbook catalog, what is never automated, and which entries are connected to an execution path."""
        permit(who, "inventory.read")
        return runbooks.catalog()

    @v1.get("/benchmarks/enterprise", tags=["meta"])
    def enterprise_benchmarks(who: Who):
        """The benchmark report committed with the code: recorded once, on one machine, and not rerun by this call.
        Every measured value in it is synthetic, and a target without measured data reads NOT EVALUATED."""
        return evidence.benchmark_report()

    @v1.post("/incidents", tags=["incidents"], status_code=201)
    def incident_open(body: IncidentReport, who: Who):
        """Rank hypotheses for an incident from the caller's own records and point at a runbook, an escalation, a
        review or nothing. Records the incident once. Creates no proposal and executes nothing."""
        permit(who, "changes.propose")
        now = state.clock.now()
        started = times(body.started_at, None)[0]
        base = times(body.baseline_valid_at, None)[0] if body.baseline_valid_at else norm_ts((parse_ts(started) - timedelta(hours=1)).isoformat())
        if not base < now or started > now:
            raise Problem(422, "Invalid request", "the baseline and the start are not in the future, and the baseline is before now")
        view = GraphView(state.db, who.tenant_id, now, now)
        failures = [r for r in posture.evaluate(view)["results"] if r["status"] == "fail"]
        try:
            correlation = runbooks.correlate(view, snapshot_at(who.tenant_id, base, now), snapshot_at(who.tenant_id, now, now), service_id=body.service_id,
                                             symptoms=list(body.symptoms), posture_failures=failures)
        except LookupError:
            raise service.NotFound("resource not found") from None
        except (runbooks.Refused, sparse.Unsupported) as exc:
            raise Problem(422, "Invalid request", str(exc)) from None
        return runbooks.open_incident(state.db, who.tenant_id, actor=who.actor, now=now, service_id=body.service_id, started_at=started, symptoms=list(body.symptoms),
                                      correlation=correlation | {"baseline_valid_at": base}, recommendation=runbooks.recommend(correlation, view))

    @v1.get("/incidents", tags=["incidents"])
    def incident_list(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        permit(who, "inventory.read")
        return service.page(runbooks.listing(state.db, who.tenant_id), limit, offset)

    @v1.get("/incidents/{incident_id}", tags=["incidents"])
    def incident_get(incident_id: Annotated[str, PathParam(max_length=40)], who: Who):
        permit(who, "inventory.read")
        found = runbooks.get(state.db, who.tenant_id, incident_id)
        if found is None:
            raise service.NotFound("incident not found")
        return found

    @v1.post("/findings/external", tags=["posture"])
    def external_findings_import(body: dict[str, Any], who: Who):
        """Import findings from an external defensive system in the `external-findings/1` envelope. Records are kept
        as that system's statements with their origin. The same finding imported again updates its row."""
        permit(who, "connectors.manage")
        try:
            return finding_imports.ingest(state.db, who.tenant_id, body, expected_tenant_ref=finding_imports.tenant_ref(who.tenant_id), now=state.clock.now())
        except (finding_imports.Refused, TimestampError) as exc:
            raise Problem(422, "Invalid request", str(exc)) from None

    @v1.get("/findings/external", tags=["posture"])
    def external_findings_list(who: Who, status: Literal["open", "resolved"] | None = None, limit: int = Query(100, ge=1, le=service.LIST_MAX),
                               offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        permit(who, "findings.read")
        return service.page(finding_imports.listing(state.db, who.tenant_id, status=status), limit, offset) | {"tenant_ref": finding_imports.tenant_ref(who.tenant_id)}

    @v1.get("/posture/rules", tags=["posture"])
    def posture_rules(who: Who):
        """The rule pack: what each rule reads, what it applies to and which parameters a caller may state."""
        permit(who, "findings.read")
        return {"pack": posture.PACK, "rules": posture.RULES, "parameters": posture.PARAMETERS, "statuses": list(posture.STATUSES)}

    def run_posture(who: Principal, body) -> dict:
        valid, known = times(body.valid_at, body.known_at)
        view = GraphView(state.db, who.tenant_id, valid, known)
        snapshot = snapshot_at(who.tenant_id, valid, known)
        relied = {}
        if "dependsOn" in snapshot.predicates:
            counts = np.diff(snapshot.adjacency("in", ("service",)).indptr)
            relied = {snapshot.name(int(i)): int(counts[i]) for i in np.flatnonzero(counts)}
        gaps = state.db.query("SELECT source, native_kind, status FROM source_coverage WHERE tenant_id = ? AND status IN ('partial', 'failed', 'access_denied') "
                              "ORDER BY source, native_kind", (who.tenant_id,))
        try:
            out = posture.evaluate(view, rule_ids=body.rule_ids, parameters=body.parameters, importance=relied, coverage_gaps=gaps,
                                   exceptions=posture.exceptions(state.db, who.tenant_id, state.clock.now(), active_only=True))
        except posture.Refused as exc:
            raise Problem(422, "Invalid request", str(exc)) from None
        except (TypeError, ValueError) as exc:
            raise Problem(422, "Invalid request", f"malformed parameter: {type(exc).__name__}") from None
        return out

    @v1.post("/posture/evaluations", tags=["posture"])
    def posture_evaluate(body: PostureEvaluation, who: Who):
        """Answer each rule for each resource it applies to: pass, fail, unknown or stale. Reads the store only."""
        permit(who, "findings.read")
        out = run_posture(who, body)
        rows = [r for r in out["results"] if body.statuses is None or r["status"] in body.statuses]
        return out | {"results": rows[body.offset:body.offset + body.limit], "total": len(rows), "limit": body.limit, "offset": body.offset}

    @v1.post("/posture/evaluations/records", tags=["posture"], status_code=201)
    def posture_record(body: PostureRecord, who: Who):
        """Evaluate and keep the answers, and say what changed since the last kept evaluation. A record is a set of
        rule answers at one time; it is not a compliance statement and changes nothing in the estate."""
        permit(who, "findings.triage")
        out = run_posture(who, body)
        try:
            return posture.record_evaluation(state.db, who.tenant_id, actor=who.actor, now=state.clock.now(), evaluation=out,
                                             rule_ids=body.rule_ids if body.rule_ids is not None else [r["id"] for r in posture.RULES])
        except posture.Refused as exc:
            raise Problem(422, "Invalid request", str(exc)) from None

    @v1.get("/posture/evaluations/records", tags=["posture"])
    def posture_records(who: Who, limit: int = Query(50, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        """Kept evaluations, newest first, each with what changed since the one before. Answers are on the single record."""
        permit(who, "findings.read")
        return service.page(posture.recorded_evaluations(state.db, who.tenant_id), limit, offset)

    @v1.get("/posture/evaluations/records/{evaluation_id}", tags=["posture"])
    def posture_record_one(evaluation_id: Annotated[str, PathParam(max_length=40)], who: Who):
        permit(who, "findings.read")
        found = posture.recorded_evaluation(state.db, who.tenant_id, evaluation_id)
        if found is None:
            raise service.NotFound("record not found")
        return found

    @v1.get("/posture/exceptions", tags=["posture"])
    def posture_exceptions(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        permit(who, "findings.read")
        return service.page(posture.exceptions(state.db, who.tenant_id, state.clock.now()), limit, offset)

    @v1.post("/posture/exceptions", tags=["posture"], status_code=201)
    def posture_except(body: PostureException, who: Who):
        """Accept one rule's failure on one of the caller's resources until the expiry, at most 180 days ahead. The
        failure stays a failure in every answer; it is marked as accepted, with its owner and justification."""
        permit(who, "findings.triage")
        try:
            return posture.add_exception(state.db, who.tenant_id, rule_id=body.rule_id, resource_id=body.resource_id, owner=body.owner, justification=body.justification,
                                         actor=who.actor, now=state.clock.now(), expires_at=times(body.expires_at, None)[0])
        except posture.Refused as exc:
            raise Problem(422, "Invalid request", str(exc)) from None
        except LookupError:
            raise service.NotFound("resource not found") from None

    FINDING_LIMITS = ["A finding is a change in the recorded graph that the rules consider unusual. It is not a root cause and not proof of an incident.",
                      "No finding authorizes a change. A scan with no finding is not evidence that nothing is wrong.",
                      "Nodes are compared by resource id; a resource that was re-identified between the two times reads as removed and added."]

    @v1.post("/findings/structural/scans", tags=["findings"], status_code=201)
    def structural_scan(body: StructuralScan, who: Who):
        """Compare the caller's graph at two valid times and, unless asked not to, store what was found. A finding seen
        before is updated, not duplicated. Classes whose last scan was not complete are treated as unseen, not deleted."""
        permit(who, "findings.triage")
        valid, known = times(body.valid_at, body.known_at)
        base_valid, _ = times(body.baseline_valid_at, known)
        if not base_valid < valid:
            raise Problem(422, "Invalid request", "baseline_valid_at must be earlier than valid_at")
        earlier = [times(t, known)[0] for t in body.history_valid_at]
        if earlier != sorted(set(earlier)) or (earlier and earlier[-1] >= base_valid):
            raise Problem(422, "Invalid request", "history_valid_at must be increasing and earlier than baseline_valid_at")
        before, after = snapshot_at(who.tenant_id, base_valid, known), snapshot_at(who.tenant_id, valid, known)
        incomplete = body.incomplete_classes
        gaps = []
        if incomplete is None:
            gaps = state.db.query("SELECT source, native_kind, status FROM source_coverage WHERE tenant_id = ? AND status IN ('partial', 'failed', 'access_denied') "
                                  "ORDER BY source, native_kind", (who.tenant_id,))
            wanted = {re.split(r"[:/.]", g["native_kind"])[-1].lower() for g in gaps}     # "AWS::IAM::Role" names the class Role
            incomplete = [c for c in after.classes if c.lower() in wanted]
        try:
            result = anomaly.compare(before, after, history=[snapshot_at(who.tenant_id, t, known) for t in earlier],
                                     context=anomaly.Context(expected_nodes=frozenset(body.expected_nodes), incomplete_classes=frozenset(incomplete)),
                                     spectral_checks=max(before.n, after.n) <= SYNCHRONOUS_SPECTRAL_MAX_NODES)
        except sparse.Unsupported as exc:
            raise Problem(422, "Scan not offered for this graph", str(exc)) from None
        stored = structural.record(state.db, who.tenant_id, result, state.clock.now()) if body.store else None
        return result | {"baseline_valid_at": base_valid, "valid_at": valid, "known_at": known, "stored": stored,
                         "coverage_gaps_used": [dict(g) for g in gaps], "limitations": FINDING_LIMITS}

    @v1.get("/findings/structural", tags=["findings"])
    def structural_findings(who: Who, finding_state: Annotated[Literal["open", "acknowledged", "dismissed", "resolved"] | None, Query(alias="state")] = None,
                            detector: str | None = Query(None, max_length=60), include_suppressed: bool = False,
                            limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        """Stored structural findings, most severe first. Suppressed ones are left out unless asked for."""
        permit(who, "findings.read")
        rows = structural.listing(state.db, who.tenant_id, state.clock.now(), state=finding_state, detector=detector, include_suppressed=include_suppressed)
        return service.page(rows, limit, offset) | {"feedback": structural.feedback_summary(state.db, who.tenant_id), "limitations": FINDING_LIMITS}

    @v1.get("/findings/structural/suppressions", tags=["findings"])
    def structural_suppressions(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        permit(who, "findings.read")
        return service.page(structural.suppressions(state.db, who.tenant_id, state.clock.now()), limit, offset)

    @v1.post("/findings/structural/suppressions", tags=["findings"], status_code=201)
    def structural_suppress(body: FindingSuppression, who: Who):
        """Hide matching findings from the default listing until the expiry, at most 90 days ahead. Nothing is deleted."""
        permit(who, "findings.triage")
        try:
            return structural.suppress(state.db, who.tenant_id, detector=body.detector, subject=body.subject, reason=body.reason, actor=who.actor,
                                       now=state.clock.now(), expires_at=times(body.expires_at, None)[0])
        except structural.Refused as exc:
            raise Problem(422, "Invalid request", str(exc)) from None

    @v1.get("/findings/structural/{finding_id}", tags=["findings"])
    def structural_finding(finding_id: Annotated[str, PathParam(max_length=40)], who: Who):
        permit(who, "findings.read")
        found = structural.get(state.db, who.tenant_id, finding_id, state.clock.now())
        if found is None:
            raise service.NotFound("finding not found")
        return found

    @v1.post("/findings/structural/{finding_id}/triage", tags=["findings"])
    def structural_triage(finding_id: Annotated[str, PathParam(max_length=40)], body: FindingTriage, who: Who):
        """Record a decision about a finding: who, when, why, and whether it was useful. Nothing else changes."""
        permit(who, "findings.triage")
        try:
            found = structural.triage(state.db, who.tenant_id, finding_id, state=body.state, actor=who.actor, now=state.clock.now(), note=body.note, feedback=body.feedback)
        except structural.Refused as exc:
            raise Problem(409, "Not allowed in this state", str(exc)) from None
        if found is None:
            raise service.NotFound("finding not found")
        return found

    @v1.get("/assertions/{assertion_id}", tags=["graph"])
    def assertion(assertion_id: str, who: Who):
        return service.assertion_detail(state.db, who.tenant_id, assertion_id)

    @v1.get("/assertions/{assertion_id}/evidence", tags=["graph"])
    def assertion_evidence(assertion_id: str, who: Who):
        """Authorized export: a hash-manifested evidence bundle for one claim."""
        return service.evidence_bundle(state.db, who.tenant_id, [assertion_id], state.clock.now())

    @v1.post("/snapshots", tags=["history"], status_code=201)
    def snapshot_create(body: SnapshotRequest, who: Who):
        va, ka = times(body.as_of, body.known_at)
        return service.create_snapshot(state.db, who.tenant_id, name=body.name, as_of=va, known_at=ka, now=state.clock.now())

    @v1.get("/snapshots", tags=["history"])
    def snapshot_list(who: Who, limit: int = Query(100, ge=1, le=service.LIST_MAX), offset: int = Query(0, ge=0, le=MAX_OFFSET)):
        return service.page(service.list_snapshots(state.db, who.tenant_id), limit, offset)

    @v1.get("/snapshots/diff", tags=["history"])
    def snapshot_diff(who: Who, from_snapshot: str | None = None, to_snapshot: str | None = None, from_valid: str | None = None,
                      from_known: str | None = None, to_valid: str | None = None, to_known: str | None = None):
        def point(snapshot_id, valid, known):
            if snapshot_id:
                snap = service.get_snapshot(state.db, who.tenant_id, snapshot_id)
                return snap["as_of"], snap["known_at"]
            if not valid:
                raise Problem(400, "Missing time", "give a snapshot id or a valid time for both sides of the diff")
            return norm_ts(valid), norm_ts(known or valid)
        return service.diff(state.db, who.tenant_id, point(from_snapshot, from_valid, from_known), point(to_snapshot, to_valid, to_known))

    @v1.get("/quality", tags=["quality"])
    def quality(who: Who):
        return service.quality(state.db, who.tenant_id, state.clock.now(), state.clock)

    @v1.get("/drift", tags=["quality"])
    def drift(who: Who, valid_at: str | None = None, known_at: str | None = None):
        """Reviewed desired configuration compared with observed state. Read-only; a difference is never repaired."""
        va, ka = times(valid_at, known_at)
        return service.desired_vs_observed(state.db, who.tenant_id, va, ka)

    @v1.get("/conflicts/{conflict_id}", tags=["quality"])
    def conflict_get(conflict_id: RowId, who: Who):
        return service.conflict_detail(state.db, who.tenant_id, conflict_id)

    @v1.post("/conflicts/{conflict_id}/decisions", tags=["quality"], status_code=201)
    def conflict_decide(conflict_id: RowId, body: ConflictDecision, who: Who):
        """Record a decision about two conflicting statements (operators). Neither statement is changed; every decision
        is kept; `reopen` makes the conflict open again."""
        require(who, "operator")
        try:
            return service.resolve_conflict(state.db, who.tenant_id, conflict_id, decision=body.decision, rationale=body.rationale,
                                            preferred_assertion=body.preferred_assertion, actor=who.actor, now=state.clock.now())
        except service.Conflict as exc:
            raise Problem(409, "Conflict", str(exc)) from exc
        except ValueError as exc:
            raise Problem(422, "Invalid request", str(exc)[:200]) from exc

    @v1.get("/questions", tags=["questions"])
    def question_list(who: Who):
        return {"items": [{"id": n, "question": text} for n, (text, _) in sorted(questions.QUESTIONS.items())]}

    @v1.get("/questions/{number}", tags=["questions"])
    def question(number: int, who: Who, response: Response, valid_at: str | None = None, known_at: str | None = None, at: str | None = None,
                 scenario_id: Annotated[str | None, Query(max_length=80)] = None, decision_id: Annotated[str | None, Query(max_length=80)] = None,
                 seeds: Annotated[str | None, Query(max_length=40, pattern=r"^[0-9,]+$")] = None,
                 burst_rps: Annotated[float | None, Query(ge=0, le=2000)] = None, burst_seconds: Annotated[float | None, Query(ge=1, le=3600)] = None,
                 wait_seconds: Annotated[float | None, Query(ge=0, le=120)] = None):
        """CQ15 runs a plan comparison (about half a minute). With `wait_seconds` it runs as a background job: 200 with the
        answer if it finishes in time, otherwise 202 with the job; repeat the same request to poll. Without it the call blocks."""
        params: dict[str, Any] = {}
        if number in (1, 2, 4):
            params = {"valid_at": valid_at, "known_at": known_at}
        elif number == 3 and at:
            params = {"at": at}
        elif number == 14:
            params = {k: v for k, v in (("burst_rps", burst_rps), ("burst_seconds", burst_seconds)) if v is not None}
        elif number == 15:
            params = {"scenario_id": scenario_id} | ({"seeds": seeds} if seeds else {})
            if wait_seconds is not None and scenario_id:
                from ..twin import experiments as twin_experiments
                try:
                    seed_list = questions.cq15_seeds(seeds or "1,2")
                    job = state.runner.submit(who.tenant_id, who.actor, scenario_id=scenario_id, kind="plan-comparison",
                                              request={"seeds": seed_list},
                                              idempotency_key=f"cq15:{scenario_id}:{','.join(map(str, seed_list))}")
                except ValueError as exc:
                    raise Problem(422, "Invalid request", str(exc)[:200]) from exc
                state.runner.wait(job["experiment_id"], wait_seconds)
                job = twin_experiments.get(state.db, who.tenant_id, job["experiment_id"], include_series=False)
                if job["status"] in ("queued", "running"):
                    response.status_code = 202
                    return {"question_id": "CQ15", "status": job["status"], "experiment_id": job["experiment_id"],
                            "progress": job["progress"], "poll": "repeat this request"}
                if job["status"] != "succeeded":
                    raise Problem(409, "Comparison did not finish", f"the plan comparison job ended as '{job['status']}'")
                params["comparison"] = job["result"]
        elif number in (16, 17):
            params = {"decision_id": decision_id}
        try:
            return questions.answer(state.db, who.tenant_id, number, now=state.clock.now(), **params)
        except ValueError as exc:
            raise Problem(422, "Invalid request", str(exc)[:200]) from exc

    app.include_router(v1)
    app.state.router_v1 = v1
    for extend in EXTENSIONS:
        extend(app, state, Who, Problem)

    if static_dir and Path(static_dir).is_dir():
        root = Path(static_dir)
        if (root / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("v1/"):
                raise service.NotFound("unknown endpoint")
            candidate = (root / path).resolve()
            if path and candidate.is_file() and root.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(root / "index.html")
    def openapi_with_errors() -> dict:
        """The generated document, corrected to say what an error really looks like: every error, validation errors
        included, is a problem document (the generator's default 422 schema does not describe this API)."""
        if app.openapi_schema:
            return app.openapi_schema
        doc = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
        schemas = doc.setdefault("components", {}).setdefault("schemas", {})
        schemas.pop("HTTPValidationError", None), schemas.pop("ValidationError", None)
        schemas["Problem"] = PROBLEM_SCHEMA
        problem = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
        for operations in doc["paths"].values():
            for operation in operations.values():
                responses = operation.setdefault("responses", {})
                responses["401"] = {"description": "No valid bearer token", "content": problem}
                responses["422"] = {"description": "The request does not match the schema; `errors` lists each field", "content": problem}
                responses["default"] = {"description": "Any other refusal or failure (400, 403, 404, 409, 429, 503)", "content": problem}
        schemas.update(response_shapes.SCHEMAS)
        for (method, path), name in response_shapes.SUCCESS.items():
            responses = doc["paths"][path][method]["responses"]
            code = next(c for c in sorted(responses) if c.startswith("2"))     # 200, or 201/202 where the route says so
            responses[code]["content"] = {"application/json": {"schema": {"$ref": f"#/components/schemas/{name}"}}}
        for (method, path, code), (name, description) in response_shapes.ALSO.items():
            doc["paths"][path][method]["responses"][code] = {
                "description": description, "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{name}"}}}}
        app.openapi_schema = doc
        return doc

    app.openapi = openapi_with_errors  # type: ignore[method-assign]
    return app


# Later milestones register their routers here (twin, optimizer, governance) to keep this module small.
EXTENSIONS: list = []

from .routes_ops import extend as _extend_ops  # noqa: E402 — registered after EXTENSIONS exists

EXTENSIONS.append(_extend_ops)
