"""Run packaged or ad-hoc SPARQL against a local graph. No SERVICE federation, no remote fetch."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, cast

from rdflib import Graph
from rdflib.term import Identifier, Literal

from .ns import SPARQL_PREFIXES
from .paths import ontology_dir

if TYPE_CHECKING:
    from rdflib.query import ResultRow
    from rdflib.term import Variable

_FORBIDDEN = re.compile(r"\b(SERVICE|LOAD|INSERT|DELETE|CLEAR|DROP|CREATE|COPY|MOVE|ADD)\b", re.IGNORECASE)


def packaged_query(name: str) -> str:
    path = ontology_dir() / "queries" / (name if name.endswith(".rq") else name + ".rq")
    return path.read_text(encoding="utf-8")


def list_queries() -> list[str]:
    return sorted(p.stem for p in (ontology_dir() / "queries").glob("*.rq"))


def strip_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _plain(value):
    if value is None:
        return None
    return value.toPython() if isinstance(value, Literal) else str(value)


def select(graph: Graph, query: str, bindings: dict | None = None) -> list[dict]:
    """Read-only SELECT/ASK. Updates and federation are refused."""
    body = strip_comments(query)
    # Keywords only: variables, IRIs, prefixed names and string literals are removed before the check.
    skeleton = re.sub(r'"""[\s\S]*?"""|"[^"\n]*"|<[^>\s]*>|[?$]\w+|\w*:[\w-]+', " ", body)
    if _FORBIDDEN.search(skeleton):
        raise ValueError("only read-only, non-federated SPARQL is allowed")
    if "PREFIX" not in body.upper():
        body = SPARQL_PREFIXES + body
    # Plain Python values are bound as literals (never spliced into the query text).
    bound = {k: v if isinstance(v, Identifier) else Literal(v) for k, v in (bindings or {}).items()}
    result = graph.query(body, initBindings=bound)
    if result.type == "ASK":
        return [{"ask": bool(result.askAnswer)}]
    rows = []
    for row in result:
        # a SELECT result: rdflib types rows and vars for every query form, so narrow for the checker only
        rows.append({str(var): _plain(cast("ResultRow", row)[var]) for var in cast("list[Variable]", result.vars)})
    return rows


def run_file(graph: Graph, path: str | Path, bindings: dict | None = None) -> list[dict]:
    return select(graph, Path(path).read_text(encoding="utf-8"), bindings)
