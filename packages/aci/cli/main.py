"""`aci` command line. Local operator tool for the offline demo: it opens the local data
directory directly and never contacts a cloud provider, a cluster or an external model."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from ucio.paths import ontology_dir
from ucio.temporal import FixedClock, SystemClock

from ..api import questions, service
from ..graph.projection import Projector
from ..graph.rdf import to_rdf
from ..graph.rdf_records import records_to_rdf
from ..graph.view import GraphView
from ..ingestion.loader import FixtureLoader
from ..store.db import Database, open_database

MARKER = ".aci-demo"
DEFAULT_TENANT = "demo-freight"


def data_dir(path: str, fresh: bool = False) -> Path:
    root = Path(path)
    if fresh and root.exists():
        if not (root / MARKER).is_file():
            raise SystemExit(f"refusing to clear {root}: it has no {MARKER} marker")
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text("demo artifacts; safe to delete with `make clean-demo`\n", encoding="utf-8")
    return root


def open_store(args, fresh: bool = False) -> tuple[Database, FixtureLoader]:
    url = database_url(args)
    if url is None:
        root = data_dir(args.data_dir, fresh)
        return (db := open_database(f"sqlite:///{root / 'ucio.sqlite'}")), FixtureLoader(db)
    data_dir(args.data_dir)   # still used for transcripts and exports
    db = open_database(url)
    if fresh and db.scalar("SELECT COUNT(*) FROM events") != 0:
        # a server database is never erased from here: --fresh means "start empty", and only the caller can make it so
        raise SystemExit("this command starts from an empty store; the given database already holds events (use an empty database)")
    return db, FixtureLoader(db)


def database_url(args) -> str | None:
    """--database-url, else ACI_DATABASE_URL, else None (SQLite under --data-dir)."""
    url = getattr(args, "database_url", None) or os.environ.get("ACI_DATABASE_URL")
    if url and not url.startswith(("sqlite:", "postgresql:", "postgres:")):
        raise SystemExit("the database URL must be a sqlite: or postgresql: URL")
    return url or None


def ensure_loaded(db: Database, loader: FixtureLoader) -> None:
    if db.scalar("SELECT COUNT(*) FROM events") == 0:
        loader.run()


def emit(doc, args) -> None:
    if getattr(args, "json", False):
        print(json.dumps(doc, indent=1, sort_keys=True, default=str))
    else:
        print(doc if isinstance(doc, str) else json.dumps(doc, indent=1, default=str))


def short(ts: str | None) -> str:
    return "—" if ts is None else ts[11:16]


# ------------------------------------------------------------------ commands
def cmd_ingest(args) -> int:
    db, loader = open_store(args, args.fresh)
    result = loader.run(packs=None if args.pack == "all" else [args.pack])
    if args.json:
        emit(result, args)
        return 0
    print(f"ingested fixture pack '{args.pack}' with the fixed demo clock (now = {result['now']})")
    for step in result["steps"]:
        report = step.get("report") or {}
        extra = f" tombstoned={step['tombstoned']}" if step.get("tombstoned") else ""
        print(f"  {short(step['at'])} {step['tenant']:<13} {step['kind']:<10} {step['file']:<46} accepted={report.get('accepted', '-')}"
              f" duplicates={report.get('duplicates', '-')} quarantined={report.get('quarantined', '-')}{extra}")
    print("\ncounts by source (provenance: every row is a recorded synthetic fixture):")
    for row in db.query("SELECT tenant_id, source, COUNT(*) AS events FROM events GROUP BY tenant_id, source ORDER BY tenant_id, source"):
        print(f"  {row['tenant_id']:<13} {row['source']:<32} {row['events']:>4} events")
    for tenant in sorted({s["tenant"] for s in result["steps"]}):
        view = GraphView(db, tenant, result["now"])
        by_provider: dict[str, int] = {}
        for node in view.nodes.values():
            if node.present:
                by_provider[node.provider] = by_provider.get(node.provider, 0) + 1
        print(f"  {tenant}: " + ", ".join(f"{p}={n}" for p, n in sorted(by_provider.items())) + f" | relationships={len(view.edges)}")
    return 0


def cmd_validate(args) -> int:
    from ucio.validation import load_data, validate_two_phase
    if args.file:
        graph = load_data(args.file)
    else:
        db, loader = open_store(args)
        ensure_loaded(db, loader)
        now = loader.clock.now()
        graph = to_rdf(GraphView(db, args.tenant, now))
        records, _ = records_to_rdf(db, args.tenant, now)                    # stored findings, incidents, models and proposals are validated too
        for triple in records:
            graph.add(triple)
    report, _ = validate_two_phase(graph)
    emit(report.as_dict() if args.json else f"conforms: {report.conforms} (phases: {', '.join(report.phases)}; {report.triples_checked} triples)"
         + "".join(f"\n  - {v.message} [{v.focus_node}]" for v in report.violations), args)
    return 0 if report.conforms else 1


def cmd_query(args) -> int:
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    now = loader.clock.now()
    if args.what == "cq":
        params = {k: v for k, v in (("valid_at", args.valid_at), ("known_at", args.known_at)) if v and args.number in (1, 2, 4)}
        if args.number == 3 and args.valid_at:
            params["at"] = args.valid_at
        emit(questions.answer(db, args.tenant, args.number, now=now, **params), args)
    else:
        out = service.list_resources(db, args.tenant, args.valid_at or now, args.known_at or now, cls=args.type, provider=args.provider, limit=200)
        if args.json:
            emit(out, args)
        else:
            for item in out["items"]:
                print(f"{item['id']}  {item['provider']:<11} {item['class']:<18} {item['label']:<28} owner={item['owner']['status']}")
            print(f"{out['total']} resources at valid={out['valid_at']} known={out['known_at']}")
    return 0


def cmd_diff(args) -> int:
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    d = service.diff(db, args.tenant, (args.from_valid, args.from_known or args.from_valid), (args.to_valid, args.to_known or args.to_valid))
    if args.json:
        emit(d, args)
        return 0
    print(f"from valid={short(d['from']['valid_at'])} known={short(d['from']['known_at'])}  to valid={short(d['to']['valid_at'])} known={short(d['to']['known_at'])}")
    print("summary:", d["summary"])
    for c in d["changes"]:
        what = c.get("label") or f"{c.get('subject_label')} —{c.get('predicate')}→ {c.get('object_label')}"
        print(f"  [{c['reason']:<15}] {c['change']:<7} {c['what']:<12} {what}" + (f"  {c['fields']}" if c.get("fields") else ""))
    return 0


def owner_story(db: Database, tenant: str) -> list[str]:
    from ..api.questions import _catalog
    sid = _catalog(tenant, "Microservice", "booking-api")
    lines = []
    for valid, known in (("10:15", "10:20"), ("10:15", "10:35")):
        view = GraphView(db, tenant, f"2026-01-01T{valid}:00Z", f"2026-01-01T{known}:00Z")
        owner = view.owner(sid)
        claim = owner["assertions"][0]
        lines.append(f"owner of {view.label(sid)} at valid {valid}, as known at {known}: {owner['label']}"
                     f"  (claim {claim['assertion_id']}, effective {short(claim['valid_from'])}, recorded {short(claim['recorded_from'])})")
    lines.append("both answers are historically correct: the correction was received at 10:30 and is effective from 10:00;"
                 " the earlier belief is preserved, not overwritten")
    return lines


def cmd_replay(args) -> int:
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    emit("\n".join(owner_story(db, args.tenant)), args)
    return 0


def cmd_explain(args) -> int:
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    if args.what == "assertion":
        emit(service.assertion_detail(db, args.tenant, args.id), args)
    elif args.what == "resource":
        emit(service.resource_detail(db, args.tenant, args.id, loader.clock.now(), loader.clock.now()), args)
    else:
        handler = EXPLAINERS.get(args.what)
        if handler is None:
            raise SystemExit(f"unknown explanation '{args.what}'; available: assertion, resource, {', '.join(sorted(EXPLAINERS))}")
        emit(handler(db, args), args)
    return 0


def export_bundle(db: Database, loader: FixtureLoader, tenant: str, out: Path) -> dict:
    """Write the reproducibility bundle. Later milestones add experiment and decision files via EXPORTERS."""
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}

    def put(name: str, content: str | bytes) -> None:
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8") if isinstance(content, str) else content
        path.write_bytes(data)
        import hashlib
        files[name] = "sha256:" + hashlib.sha256(data).hexdigest()

    onto = ontology_dir()
    for path in sorted(onto.rglob("*")):
        if path.is_file() and path.suffix in (".ttl", ".jsonld", ".rq", ".yaml", ".md"):
            put(f"ontology/{path.relative_to(onto)}", path.read_bytes())
    now = loader.clock.now()
    view = GraphView(db, tenant, now)
    snapshot = service.create_snapshot(db, tenant, name="export", as_of=now, known_at=now, now=now)
    put("graph/snapshot.json", service.canonical_json({"snapshot": snapshot, **view.as_dict()}))
    graph = to_rdf(view)
    put("graph/snapshot.nt", "\n".join(sorted(graph.serialize(format="nt").splitlines())) + "\n")
    ids = sorted({e["assertion_id"] for e in view.edges})
    put("evidence/manifest.json", service.canonical_json(service.evidence_bundle(db, tenant, ids, now)))
    put("quality/coverage.json", service.canonical_json(service.quality(db, tenant, now, loader.clock)))
    for exporter in EXPORTERS:
        for name, content in exporter(db, loader, tenant).items():
            put(name, content)
    manifest = {"contract": "ucio-export", "contract_version": "1.0.0", "generated_at": now, "data_label": "synthetic",
                "snapshot": snapshot, "files": dict(sorted(files.items()))}
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def cmd_export(args) -> int:
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    manifest = export_bundle(db, loader, args.tenant, Path(args.out))
    emit(manifest if args.json else f"wrote {len(manifest['files'])} files + MANIFEST.json to {args.out} (snapshot {manifest['snapshot']['snapshot_id']})", args)
    return 0


def cmd_backup(args) -> int:
    """Write a consistent copy of the local SQLite store (SQLite's online backup, safe while the API is running), with
    mode 0600, and report its event count and SHA-256. A server database is backed up with its own tools."""
    import hashlib
    import sqlite3
    if database_url(args) is not None:
        raise SystemExit("`aci backup` copies the local SQLite store only; back a server database up with its own tools (pg_dump)")
    source, target = Path(args.data_dir) / "ucio.sqlite", Path(args.out)
    if not source.is_file():
        raise SystemExit(f"no store at {args.data_dir}")
    if target.exists():
        raise SystemExit(f"{target} exists; a backup never overwrites a file")
    target.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(target, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600))
    src, dst = sqlite3.connect(f"file:{source}?mode=ro", uri=True), sqlite3.connect(target)
    try:
        src.backup(dst)
        events = dst.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        intact = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        src.close()
        dst.close()
    emit({"backup": str(target), "events": events, "integrity_check": intact, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
          "restore": "copy the file to <new data dir>/ucio.sqlite, then run `aci projection-rebuild --data-dir <new data dir>`"}, args)
    return 0 if intact == "ok" else 1


def cmd_offboard(args) -> int:
    """Count, or with --confirm delete, every row of one tenant in the local store. Never erases an empty guess: the
    store is opened as it is, nothing is loaded, and without --confirm <tenant> this only reports."""
    from ..store import offboard
    url = database_url(args)
    if url is None and not (Path(args.data_dir) / "ucio.sqlite").is_file():
        raise SystemExit(f"no store at {args.data_dir}")
    db = open_database(url or f"sqlite:///{Path(args.data_dir) / 'ucio.sqlite'}")
    if args.confirm is None:
        rows = offboard.tenant_rows(db, args.tenant)
        emit({"tenant": args.tenant, "dry_run": True, "rows": rows, "rows_total": sum(rows.values()),
              "next": f"export what must be kept, back the store up, then repeat with --confirm {args.tenant}"}, args)
        return 0
    if args.confirm != args.tenant:
        raise SystemExit("--confirm must repeat the tenant id exactly; nothing was deleted")
    out = offboard.offboard_tenant(db, args.tenant)
    verify = Projector(db, FixtureLoader(db).clock).verify()
    emit(out | {"dry_run": False, "projection_consistent": verify["consistent"]}, args)
    return 0 if out["remaining_total"] == 0 and verify["consistent"] else 1


def cmd_projection_rebuild(args) -> int:
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    projector = Projector(db, loader.clock)
    before = projector.digest()
    rebuilt = projector.rebuild()
    verify = projector.verify()
    emit({"rows": rebuilt["rows"], "digest_before": before, "digest_after": rebuilt["digest"], "identical": before == rebuilt["digest"],
          "consistent_with_store": verify["consistent"]}, args)
    return 0 if verify["consistent"] else 1


def cmd_projection_remote(args) -> int:
    """Bring a Neo4j on loopback up to date with the store through the outbox (or rebuild it), then compare."""
    from ..graph import remote
    db, loader = open_store(args)
    ensure_loaded(db, loader)
    try:
        sink = remote.Neo4jHttpSink(args.neo4j_url, user=os.environ.get("ACI_NEO4J_USER"), password=os.environ.get("ACI_NEO4J_PASSWORD"))
        sink.prepare()
        projector = remote.RemoteProjector(db, loader.clock, sink)
        before = projector.lag()
        result = projector.rebuild() if args.rebuild else (projector.run(), projector.verify())[1]
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    except remote.SinkUnavailable as exc:
        emit({"projection": "neo4j", "consistent": False, "error": str(exc), "note": "nothing was marked as delivered"}, args)
        return 1
    emit({**result, "pending_before": before["pending"], "mode": "rebuild" if args.rebuild else "catch-up"}, args)
    return 0 if result["consistent"] else 1


def cmd_live_check(args) -> int:
    """Validate a live read-only profile and say what a scan would do. Sends nothing: this build carries no provider
    SDK or credential chain, so there is no sender to give a transport."""
    from ..connectors import live
    try:
        profile = live.LiveProfile.load(args.profile, now=SystemClock().now())
    except live.LiveRefused as exc:
        raise SystemExit(f"live collection refused: {exc}") from None
    emit({"profile": "accepted", "provider": profile.provider, "scope": profile.scope, "host": profile.host, "kinds": list(profile.kinds),
          "allowed_by": profile.acknowledged_by, "expires_at": profile.expires_at, "request_budget": profile.max_requests,
          "adapter": live.TRANSPORTS[profile.provider].__name__ if profile.provider in live.TRANSPORTS else None,
          "requests_sent": 0,
          "blocked": "no adapter for this provider" if profile.provider not in live.TRANSPORTS else
                     "no credential chain in this build: an operator supplies the sender (an SDK client or an authorized HTTP client)"}, args)
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from ..api import auth
    from ..api.app import create_app
    mode = os.environ.get("ACI_AUTH", "demo")
    if mode not in ("demo", "oidc"):
        raise SystemExit(f"ACI_AUTH must be demo or oidc, not {mode!r}")
    loopback = args.host in ("127.0.0.1", "localhost", "::1")
    if mode == "demo" and not loopback and not args.demo_identities_in_container:
        # Fixed public bearer strings must not be reachable from a network. The one supported exception is a container
        # whose port the host publishes on its own loopback (deploy/compose.yaml), and it has to be asked for by name.
        raise SystemExit("refusing to serve demo identities on a non-loopback address; set ACI_AUTH=oidc and its settings")
    if not loopback and not args.allow_non_loopback:
        raise SystemExit("refusing to bind a non-loopback address without --allow-non-loopback (TLS must be terminated in front of this service)")
    verifier = None
    if mode == "oidc":
        try:
            verifier = auth.verifier_from_env()
        except auth.AuthConfigError as exc:
            raise SystemExit(f"identity configuration refused: {exc}") from None
    root = data_dir(args.data_dir)
    static = Path(args.static) if args.static else Path(__file__).resolve().parents[3] / "apps" / "web" / "dist"
    db_url = database_url(args) or f"sqlite:///{root / 'ucio.sqlite'}"
    print(f"store: {db_url.split(':', 1)[0]}")   # the scheme only: a URL may carry a password
    # The synthetic demo tenants are loaded only for the demo identities that can read them.
    app = create_app(db_url, clock=FixedClock("2026-01-01T10:40:00Z"), load_demo=mode == "demo", auth_mode=mode, verifier=verifier,
                     static_dir=static if static.is_dir() else None)
    print(f"identities: {mode}")
    print(f"serving on http://{args.host}:{args.port}  (API docs: /v1/docs; web client: {'yes' if static.is_dir() else 'not built — run make setup-web'})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


EXPLAINERS: dict = {}   # name -> fn(db, args); filled by later milestones (e.g. "why-ten")
EXPORTERS: list = []    # fn(db, loader, tenant) -> {relative file name: content}
COMMANDS: list = []     # fn(subparsers, common) registering extra commands


def build_parser() -> argparse.ArgumentParser:
    from . import enterprise, ops  # noqa: F401 — register the twin, governance, demo and enterprise commands
    parser = argparse.ArgumentParser(prog="aci", description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", default=".demo")
    common.add_argument("--tenant", default=DEFAULT_TENANT)
    common.add_argument("--json", action="store_true")
    common.add_argument("--database-url", help="sqlite: or postgresql: URL; default ACI_DATABASE_URL, else SQLite under --data-dir")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ingest", parents=[common], help="load known synthetic fixture packs")
    p.add_argument("--pack", default="all", choices=["all", "inventory", "catalog", "operations", "owner-correction"])
    p.add_argument("--fresh", action="store_true")
    p.set_defaults(fn=cmd_ingest)
    p = sub.add_parser("validate", parents=[common], help="validate a local RDF file, or the tenant's RDF slice")
    p.add_argument("file", nargs="?")
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("query", parents=[common], help="competency questions and inventory")
    p.add_argument("what", choices=["cq", "resources"])
    p.add_argument("number", nargs="?", type=int, default=1)
    p.add_argument("--valid-at")
    p.add_argument("--known-at")
    p.add_argument("--type")
    p.add_argument("--provider")
    p.set_defaults(fn=cmd_query)
    p = sub.add_parser("diff", parents=[common], help="changes between two (valid, known) points")
    p.add_argument("--from-valid", required=True)
    p.add_argument("--from-known")
    p.add_argument("--to-valid", required=True)
    p.add_argument("--to-known")
    p.set_defaults(fn=cmd_diff)
    p = sub.add_parser("replay", parents=[common], help="replay the late owner correction")
    p.set_defaults(fn=cmd_replay)
    p = sub.add_parser("explain", parents=[common], help="explain an assertion, a resource or a decision")
    p.add_argument("what")
    p.add_argument("id", nargs="?")
    p.set_defaults(fn=cmd_explain)
    p = sub.add_parser("export", parents=[common], help="write the reproducibility bundle")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_export)
    p = sub.add_parser("backup", parents=[common], help="write a consistent copy of the local SQLite store")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_backup)
    p = sub.add_parser("offboard", parents=[common], help="count, or with --confirm delete, every row of one tenant in the local store")
    p.add_argument("--confirm", help="repeat the tenant id to delete; without it only row counts are printed")
    p.set_defaults(fn=cmd_offboard)
    p = sub.add_parser("projection-rebuild", parents=[common], help="rebuild the graph read model from the store and verify it")
    p.set_defaults(fn=cmd_projection_rebuild)
    p = sub.add_parser("projection-remote", parents=[common], help="fill or rebuild a Neo4j projection on loopback and verify it")
    p.add_argument("--neo4j-url", default="http://127.0.0.1:7474", help="loopback http URL; credentials, if any, from ACI_NEO4J_USER / ACI_NEO4J_PASSWORD")
    p.add_argument("--rebuild", action="store_true")
    p.set_defaults(fn=cmd_projection_remote)
    p = sub.add_parser("live-check", parents=[common], help="validate an opt-in live read-only profile; sends nothing")
    p.add_argument("--profile", required=True, help="JSON file written by the operator who allows the scan")
    p.set_defaults(fn=cmd_live_check)
    p = sub.add_parser("serve", parents=[common], help="serve the API (and the web client if built) on loopback")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--static")
    p.add_argument("--allow-non-loopback", action="store_true")
    p.add_argument("--demo-identities-in-container", action="store_true",
                   help="serve the demo identities on a non-loopback address; only for a container whose port is published on the host's loopback")
    p.set_defaults(fn=cmd_serve)
    for register in COMMANDS:
        register(sub, common)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    from aci.cli.main import main as _main  # run the importable module, so extension registries are shared

    sys.exit(_main())
