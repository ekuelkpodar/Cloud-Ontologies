"""Everything the pipeline may store, per native kind, and mapper coverage across all sources."""

from __future__ import annotations

from . import billing, catalog, kubernetes, terraform
from .mapping import all_allowlists, mapping_coverage


def default_allowlists() -> dict[str, set[str]]:
    out = {k: set(v) for k, v in all_allowlists().items()}
    for module in (kubernetes, catalog, terraform, billing):
        for kind, allowed in module.ALLOWLISTS.items():
            out.setdefault(kind, set()).update(allowed)
    return out


def coverage() -> list[dict]:
    """Mapper coverage (fixture-tested). Live connector coverage is reported separately: none is verified."""
    return mapping_coverage() + kubernetes.coverage()
