"""JSON-LD helpers. Remote contexts are never fetched: only the packaged UCIO context is allowed."""

from __future__ import annotations

import json
from functools import lru_cache

from .ns import BASE
from .paths import ontology_dir

CONTEXT_IRI = BASE + "context/ucio.context.jsonld"


class RemoteContextRefused(ValueError):
    pass


@lru_cache(maxsize=1)
def local_context() -> dict:
    return json.loads((ontology_dir() / "contexts" / "ucio.context.jsonld").read_text(encoding="utf-8"))["@context"]


def _resolve(ctx):
    if isinstance(ctx, str):
        if ctx == CONTEXT_IRI:
            return local_context()
        raise RemoteContextRefused(f"remote JSON-LD context refused: {ctx!r}")
    if isinstance(ctx, list):
        return [_resolve(c) for c in ctx]
    if isinstance(ctx, dict):
        for value in ctx.values():
            if isinstance(value, dict) and "@context" in value:
                value["@context"] = _resolve(value["@context"])
        return ctx
    return ctx


def inline_local_context(doc):
    """Replace the known context IRI by the packaged context; refuse any other string context."""
    if isinstance(doc, list):
        return [inline_local_context(d) for d in doc]
    if isinstance(doc, dict):
        out = {}
        for key, value in doc.items():
            if key == "@context":
                out[key] = _resolve(value)
            else:
                out[key] = inline_local_context(value) if isinstance(value, (dict, list)) else value
        return out
    return doc
