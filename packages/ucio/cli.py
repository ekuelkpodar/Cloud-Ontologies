"""`ucio` — ontology-only command line. Works without the application, a dashboard or a model key."""

from __future__ import annotations

import argparse
import json
import sys

from . import ONTOLOGY_VERSION


def _cmd_terms(args) -> int:
    from .vocab import search_terms
    found = search_terms(args.search or "", kind=args.kind)
    if args.json:
        print(json.dumps([t.as_dict() for t in found], indent=1))
    else:
        for t in found:
            flag = " [deprecated → " + (t.successor or "?") + "]" if t.deprecated else ""
            print(f"{t.kind:10} {t.name:28} {t.definition[:90]}{flag}")
        print(f"{len(found)} term(s), UCIO {ONTOLOGY_VERSION}")
    return 0


def _cmd_validate(args) -> int:
    from .validation import load_data, validate_two_phase
    report, _ = validate_two_phase(load_data(args.file))
    if args.json:
        print(json.dumps(report.as_dict(), indent=1))
    else:
        print(f"conforms: {report.conforms}  phases: {', '.join(report.phases)}  triples: {report.triples_checked}")
        for v in report.violations:
            print(f"  [{v.severity}] {v.focus_node} {v.path or ''}\n      {v.message}\n      repair: {v.suggested_repair}")
        for i in report.inconsistencies:
            print(f"  [Inconsistency] {i['message']}")
    return 0 if report.conforms else 1


def _cmd_query(args) -> int:
    from .query import list_queries, packaged_query, select
    from .validation import load_data
    if args.list:
        print("\n".join(list_queries()))
        return 0
    text = packaged_query(args.query) if args.query in list_queries() else open(args.query, encoding="utf-8").read()
    rows = select(load_data(args.data), text)
    print(json.dumps(rows, indent=1, default=str))
    return 0


def _cmd_id(args) -> int:
    from .identity import ABSENT, UNKNOWN, resource_id

    def comp(value):
        return {"@absent": ABSENT, "@unknown": UNKNOWN}.get(value, value)
    print(resource_id(args.tenant, args.provider, comp(args.partition), comp(args.scope), args.native_kind,
                      args.native_id, comp(args.incarnation)))
    return 0


def _cmd_codegen(args) -> int:
    from .codegen import run
    stale = run(check=args.check)
    if args.check and stale:
        print("out of date (run `ucio codegen`):\n  " + "\n  ".join(stale))
        return 1
    print("generated representations are up to date" if not stale else "updated:\n  " + "\n  ".join(stale))
    return 0


def _cmd_modules(args) -> int:
    from .vocab import modules
    for m in modules():
        print(f"{m['number']} {m['depth']:9} {m['title']}: {len(m['classes'])} classes")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ucio", description=f"UCIO ontology toolkit {ONTOLOGY_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("terms", help="search classes, predicates and deprecated terms")
    p.add_argument("--search"); p.add_argument("--kind", choices=["class", "relation", "property", "individual"])
    p.add_argument("--json", action="store_true"); p.set_defaults(fn=_cmd_terms)
    p = sub.add_parser("validate", help="validate a local Turtle/JSON-LD file (validate → infer → validate)")
    p.add_argument("file"); p.add_argument("--json", action="store_true"); p.set_defaults(fn=_cmd_validate)
    p = sub.add_parser("query", help="run a packaged or local read-only SPARQL query")
    p.add_argument("query", nargs="?", default=""); p.add_argument("--data", default="")
    p.add_argument("--list", action="store_true"); p.set_defaults(fn=_cmd_query)
    p = sub.add_parser("id", help="derive an opaque resource id")
    for name in ("tenant", "provider", "native-kind", "native-id"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--partition", default="@absent"); p.add_argument("--scope", default="@absent")
    p.add_argument("--incarnation", default="@absent"); p.set_defaults(fn=_cmd_id)
    p = sub.add_parser("codegen", help="regenerate JSON-LD context, registry, TS types and vocabulary docs")
    p.add_argument("--check", action="store_true"); p.set_defaults(fn=_cmd_codegen)
    p = sub.add_parser("modules", help="list the 30 domain modules with depth"); p.set_defaults(fn=_cmd_modules)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
