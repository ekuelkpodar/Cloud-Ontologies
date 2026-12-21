"""Data-driven provider mapping packs (brief §6.1).

A pack (ontology/mappings/<provider>.yaml) records, per native kind: provider, API version,
identity fields, canonical class, source paths, transformation, units, null semantics, scope,
unsupported fields, provenance and fixture id. The same engine maps every provider, so mapper
coverage (per kind, fixture-tested) is reported separately from live connector coverage.

Unmapped kinds are preserved as typed unknowns (u:UnmappedResource) with no attributes.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ucio.paths import ontology_dir
from ucio.temporal import norm_ts

ABSENT = "@absent"
UNKNOWN = "@unknown"


def dig(record: dict, path: str):
    """Dotted path lookup. Returns (found, value); a present null is found=True, value=None."""
    node = record
    for part in path.split("."):
        if isinstance(node, list):
            try:
                node = node[int(part)]
            except (ValueError, IndexError):
                return False, None
        elif isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return False, None
    return True, node


def _template(template: str, record: dict) -> str | None:
    if template.startswith("="):
        return template[1:]
    out, ok = template, True
    while "{" in out:
        start, end = out.index("{"), out.index("}")
        found, value = dig(record, out[start + 1:end])
        if not found or value in (None, ""):
            ok = False
            break
        out = out[:start] + str(value) + out[end + 1:]
    return out if ok else None


TRANSFORMS = {
    "lower": lambda v, arg: v.lower() if isinstance(v, str) else v,
    "last_segment": lambda v, arg: v.rstrip("/").rsplit("/", 1)[-1] if isinstance(v, str) else v,
    "first_segments": lambda v, arg: "/".join(v.split("/")[:int(arg) + 1]) if isinstance(v, str) and v.startswith("/") else v,
    "strip_segments": lambda v, arg: "/".join(v.rstrip("/").split("/")[:-int(arg)]) if isinstance(v, str) else v,
    "gcp_asset_name": lambda v, arg: ("//compute.googleapis.com/" + v.split("/compute/v1/", 1)[1]) if isinstance(v, str) and "/compute/v1/" in v else v,
    "prefix": lambda v, arg: f"{arg}{v}" if v is not None else v,
    "int": lambda v, arg: int(v) if v is not None else v,
    "bool": lambda v, arg: bool(v) if v is not None else v,
    "count": lambda v, arg: len(v) if isinstance(v, list) else v,
}


def apply_transform(value, spec):
    if not spec:
        return value
    for step in spec if isinstance(spec, list) else [spec]:
        name, _, arg = str(step).partition(":")
        value = TRANSFORMS[name](value, arg)
    return value


class MappingPack:
    def __init__(self, doc: dict, path: Path | None = None):
        self.doc = doc
        self.path = path
        self.name: str = doc["pack"]
        self.version: str = doc["version"]
        self.provider: str = doc["provider"]
        self.source: str = doc.get("source", f"fixture.{self.provider}")
        # a source API that lists one kind carries no type field: the pack names the kind itself (`kind_const`)
        self.kind_const: str | None = doc["record"].get("kind_const")
        self.kind_path: str = doc["record"].get("kind_path", "")
        self.kind_transform = doc["record"].get("kind_transform")
        self.kinds: dict[str, dict] = {k["native_kind"]: k for k in doc["kinds"]}

    def allowlists(self) -> dict[str, set[str]]:
        out = {}
        for kind, spec in self.kinds.items():
            names = set(spec.get("attributes", {}))
            names |= {f"{n}_unit" for n, a in spec.get("attributes", {}).items() if "unit" in a}
            if spec.get("offering"):
                names.add("offering")
            out[kind] = names
        for derived in self.doc.get("derived_kinds", []):
            out[derived["native_kind"]] = set(derived.get("attributes", []))
        for spec in list(self.kinds.values()) + [self.doc.get("defaults", {})]:
            for link in spec.get("links", []):
                if link.get("ensure"):
                    out.setdefault(link["kind"], set()).add("derived_from_field")
        return out

    def coverage(self) -> list[dict]:
        return [{"pack": self.name, "version": self.version, "provider": self.provider, "native_kind": k,
                 "family": s.get("family"), "canonical_class": s["canonical_class"], "api": self.doc.get("api", {}),
                 "status": s.get("status", self.doc.get("status", "provisional")), "fixture": s.get("fixture"),
                 "unsupported_fields": s.get("unsupported", []), "provenance": s.get("provenance", self.doc.get("sources", []))}
                for k, s in self.kinds.items()]

    def normalize(self, record: dict) -> dict:
        """Bring documented variants of one record shape to the form the pack's paths read (`record.accept`).

        `aliases` copies a field under its other documented name when the expected one is missing; `json_fields`
        decodes a field that one API returns as a JSON string. Undecodable text is left as it is, so paths below it
        simply do not resolve. The input is never modified.
        """
        accept = self.doc["record"].get("accept")
        if not accept:
            return record
        out = dict(record)
        for expected, other in accept.get("aliases", {}).items():
            if expected not in out and other in out:
                out[expected] = out[other]
        for name in accept.get("json_fields", []):
            if isinstance(out.get(name), str):
                try:
                    decoded = json.loads(out[name])
                except ValueError:
                    continue
                if isinstance(decoded, dict):
                    out[name] = decoded
        return out

    def native_kind(self, record: dict) -> str | None:
        if self.kind_const:
            return self.kind_const
        found, value = dig(record, self.kind_path)
        if not found or not isinstance(value, str):
            return None
        value = apply_transform(value, self.kind_transform)
        if self.doc["record"].get("kind_match") == "case-insensitive" and isinstance(value, str):
            # the documented casing of this provider's type names is not settled: accept any casing, keep one canonical key
            folded = {k.lower(): k for k in self.kinds}
            value = folded.get(value.lower(), value)
        return value

    def map(self, record: dict, *, tenant_id: str, source_scope: str, default_observed_at: str) -> list[dict]:
        """Map one provider-shaped record to normalized envelopes (subject first, then derived scopes)."""
        record = self.normalize(record)
        scope_fields = self.doc["record"].get("from_scope")
        if scope_fields:
            # the record does not say where it was listed: the scan's own scope ("account/region") supplies those fields
            parts = source_scope.split("/")
            if len(parts) != len(scope_fields) or not all(parts):
                raise ValueError("scan scope does not have the parts this pack needs")
            record = {**record, **{name: part for name, part in zip(scope_fields, parts, strict=True) if name not in record}}
        kind = self.native_kind(record)
        if kind is None:
            raise ValueError("record has no native kind")
        spec = self.kinds.get(kind)
        defaults = self.doc.get("defaults", {})
        ident = {**defaults.get("identity", {}), **((spec or {}).get("identity", {}))}
        found, native_id = dig(record, ident.get("native_id", "id"))
        if not found or not isinstance(native_id, str) or not native_id:
            raise ValueError("record has no native id")
        observed_path = (spec or {}).get("observed_at", defaults.get("observed_at"))
        observed = default_observed_at
        if observed_path:
            ok, value = dig(record, observed_path)
            if ok and value:
                observed = norm_ts(value)
        identity = {"provider": self.provider,
                    "partition": _template(ident.get("partition", "=" + ABSENT), record) or UNKNOWN,
                    "scope": _template(ident.get("scope", "=" + ABSENT), record) or UNKNOWN,
                    "incarnation": _template(ident.get("incarnation", "=" + ABSENT), record) or ABSENT}
        digest = hashlib.sha256(f"{kind}|{native_id}|{observed}".encode()).hexdigest()[:20]
        found_event, event_id = dig(record, defaults.get("event_id", "__none__"))
        base: dict[str, Any] = {"schema_version": "1.0.0", "tenant_id": tenant_id, "source": self.source, "source_scope": source_scope,
                "observed_at": observed, "native_kind": kind, "native_id": native_id, "identity": identity,
                "evidence_kind": "observed", "mapping_version": self.version,
                "event_id": f"{self.name}:{event_id}" if found_event and event_id else f"{self.name}:{digest}"}
        if spec is None:  # typed unknown: keep identity and native kind, no attributes
            return [{**base, "operation": "upsert", "canonical_class": "UnmappedResource", "attributes": {}, "links": []}]
        deleted = spec.get("deleted_when", defaults.get("deleted_when"))
        if deleted:
            ok, value = dig(record, deleted["path"])
            if ok and value in deleted["in"]:
                return [{**base, "operation": "delete", "canonical_class": spec["canonical_class"], "attributes": {}, "links": []}]
        attributes: dict[str, Any] = {}
        for name, a in spec.get("attributes", {}).items():
            ok, value = dig(record, a["path"])
            for other in a.get("or", []):       # the same fact under the name another documented API version uses
                if ok and value is not None:
                    break
                ok, value = dig(record, other)
            if not ok or value is None:
                # null semantics: 'absent' = field does not apply, omit; 'unknown' = should exist, record explicitly
                if a.get("null", a.get(None, "absent")) == "unknown":  # YAML reads an unquoted `null` key as None
                    attributes[name] = None
                continue
            attributes[name] = apply_transform(value, a.get("transform"))
            if "unit" in a:
                attributes[name + "_unit"] = a["unit"]
        links, derived = [], []
        default_links: list[dict] = [] if spec.get("defaults_links") is False else list(defaults.get("links", []))
        fold = (lambda v: v.lower()) if self.provider == "azure" else (lambda v: v)
        for link in default_links + list(spec.get("links", [])):
            if "id_template" in link:
                value = _template(link["id_template"], record)
                ok = value is not None
            else:
                ok, value = dig(record, link["id_path"])
            if not ok or value in (None, "", []):
                continue
            for item in value if isinstance(value, list) else [value]:
                if link.get("item_path"):
                    ok2, item = dig(item, link["item_path"])
                    if not ok2:
                        continue
                target_id = apply_transform(item, link.get("transform"))
                if not isinstance(target_id, str) or not target_id or fold(target_id) == fold(native_id):
                    continue  # a scope is not contained in itself
                link_kind = next((k for prefix, k in link.get("kind_by_prefix", {}).items() if target_id.startswith(prefix)), link["kind"])
                target = {"provider": link.get("provider", self.provider), "native_kind": link_kind, "native_id": target_id,
                          "partition": _template(link.get("partition", ident.get("partition", "=" + ABSENT)), record) or UNKNOWN,
                          "scope": (identity["scope"] if link.get("scope") == "same" else _template(link.get("scope", "=" + ABSENT), record) or UNKNOWN)}
                links.append({"predicate": link["predicate"], "target": target})
                if link.get("ensure"):
                    derived.append({**base, "operation": "upsert", "native_kind": link["kind"], "native_id": target_id,
                                    "identity": {"provider": target["provider"], "partition": target["partition"], "scope": target["scope"],
                                                 "incarnation": ABSENT},
                                    "canonical_class": link["ensure"], "attributes": {"derived_from_field": link.get("id_path") or link.get("id_template")},
                                    "links": [], "event_id": base["event_id"] + ":" + hashlib.sha256(f"{link['kind']}|{target_id}".encode()).hexdigest()[:12]})
        if spec.get("offering"):
            attributes["offering"] = spec["offering"]
        canonical = spec["canonical_class"]
        for rule in spec.get("class_when", []):
            ok, value = dig(record, rule["path"])
            if ok and value not in (None, "", []) and ("contains" not in rule or rule["contains"] in str(value).lower()):
                canonical = rule["class"]
        subject = {**base, "operation": "upsert", "canonical_class": canonical, "attributes": attributes, "links": links}
        return derived + [subject]


@lru_cache(maxsize=1)
def load_packs() -> dict[str, MappingPack]:
    packs = {}
    for path in sorted((ontology_dir() / "mappings").glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        packs[doc["pack"]] = MappingPack(doc, path)
    return packs


def all_allowlists() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for pack in load_packs().values():
        for kind, allowed in pack.allowlists().items():
            out.setdefault(kind, set()).update(allowed)
    return out


def mapping_coverage() -> list[dict]:
    rows = []
    for pack in load_packs().values():
        rows += pack.coverage()
    return rows
