#!/usr/bin/env python3
"""A dependency inventory from the two lock files, in the shape of a CycloneDX 1.5 JSON document.

Components and versions come only from `requirements.lock` and `apps/web/package-lock.json`. Python licence text is
read from the metadata of the packages installed in this environment (what the package declares about itself);
npm licences are the `license` fields of the lock file. Nothing is downloaded and no vulnerability database is
consulted: this is an inventory, not a scan, and it has not been validated against the official CycloneDX schema.

    scripts/dependency_inventory.py            # write docs/enterprise/dependencies.cdx.json and dependencies.md
    scripts/dependency_inventory.py --check    # exit 1 when the committed inventory no longer matches the lock files
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/enterprise/dependencies.cdx.json"
PAGE = ROOT / "docs/enterprise/dependencies.md"
REVIEW = re.compile(r"\b(A?GPL|LGPL|MPL|EPL|CDDL|SSPL|EUPL|BUSL|Commons Clause)\b", re.I)     # licences a person should read before distribution


def python_licence(name: str) -> str | None:
    try:
        meta = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return None
    declared = meta.get("License-Expression") or ""
    if not declared:
        text = (meta.get("License") or "").strip()
        declared = text if text and "\n" not in text and len(text) <= 80 else ""
    if not declared:
        declared = " OR ".join(sorted({c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")}))
    return declared or None


def python_components() -> list[dict]:
    out = []
    for line in (ROOT / "requirements.lock").read_text().splitlines():
        match = re.fullmatch(r"([A-Za-z0-9_.\-]+)==([^\s;]+)", line.strip())
        if match:
            name, version = match.group(1).lower(), match.group(2)
            out.append({"type": "library", "name": name, "version": version, "purl": f"pkg:pypi/{name}@{version}", "licence": python_licence(name), "scope": "required"})
    return out


def npm_components() -> list[dict]:
    lock = json.loads((ROOT / "apps/web/package-lock.json").read_text())
    out = []
    for path, entry in sorted(lock.get("packages", {}).items()):
        if not path.startswith("node_modules/"):
            continue
        name = path.rsplit("node_modules/", 1)[1]
        component = {"type": "library", "name": name, "version": entry["version"], "purl": f"pkg:npm/{name.replace('@', '%40', 1) if name.startswith('@') else name}@{entry['version']}",
                     "licence": entry.get("license"), "scope": "excluded" if entry.get("dev") else ("optional" if entry.get("optional") else "required")}
        if entry.get("integrity", "").startswith("sha512-"):
            component["integrity"] = entry["integrity"]
        out.append(component)
    return out


def build() -> dict:
    components = []
    for item in [*python_components(), *npm_components()]:
        component = {"type": item["type"], "bom-ref": item["purl"], "name": item["name"], "version": item["version"], "purl": item["purl"], "scope": item["scope"]}
        if item["licence"]:
            component["licenses"] = [{"license": {"name": item["licence"]}}]
        if "integrity" in item:
            component["properties"] = [{"name": "npm:integrity", "value": item["integrity"]}]
        components.append(component)
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": {"type": "application", "name": "cloud-ontologies", "bom-ref": "cloud-ontologies"},
                         "properties": [{"name": "inventory:sources", "value": "requirements.lock, apps/web/package-lock.json"},
                                        {"name": "inventory:validated-against-official-schema", "value": "false"},
                                        {"name": "inventory:vulnerability-scan", "value": "not performed"}]},
            "components": sorted(components, key=lambda c: c["purl"])}


def identity(doc: dict) -> list[tuple[str, str]]:
    return [(c["purl"], c["scope"]) for c in doc["components"]]


def summary(doc: dict) -> dict:
    licence = lambda c: c["licenses"][0]["license"]["name"] if c.get("licenses") else None      # noqa: E731
    parts = doc["components"]
    return {"python": sum(c["purl"].startswith("pkg:pypi/") for c in parts), "npm": sum(c["purl"].startswith("pkg:npm/") for c in parts),
            "npm_build_only": sum(c["purl"].startswith("pkg:npm/") and c["scope"] == "excluded" for c in parts),
            "no_licence_declared": sorted(c["purl"] for c in parts if not licence(c)),
            "to_read_before_distribution": sorted(f"{c['purl']} ({licence(c)})" for c in parts if licence(c) and REVIEW.search(licence(c)))}


def page(doc: dict) -> str:
    s = summary(doc)
    lines = ["# Dependency inventory", "",
             "Generated by `scripts/dependency_inventory.py` from `requirements.lock` and `apps/web/package-lock.json`; do not edit by hand.",
             "The machine-readable form is `dependencies.cdx.json`, shaped as CycloneDX 1.5 JSON. It has **not** been validated against the",
             "official CycloneDX schema, **no vulnerability scan** was run, and a licence listed here is what each package declares about itself,",
             "not a legal review.", "",
             f"- Python packages pinned: {s['python']}", f"- npm packages pinned: {s['npm']}, of which {s['npm_build_only']} are used only to build and test the web client",
             f"- Packages declaring no licence in their metadata: {len(s['no_licence_declared'])}",
             f"- Packages whose declared licence a person should read before distributing a build: {len(s['to_read_before_distribution'])}", ""]
    for title, items in (("No licence declared", s["no_licence_declared"]), ("Read before distribution", s["to_read_before_distribution"])):
        lines += [f"## {title}", "", *([f"- `{i}`" for i in items] or ["None."]), ""]
    lines += ["## Not covered", "", "- Operating-system packages and the container base image.", "- The policy engine binary fetched by `scripts/get-opa.sh`.",
              "- Known vulnerabilities, signatures and provenance of any package.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    doc = build()
    if args.check:
        if not OUT.is_file() or identity(json.loads(OUT.read_text())) != identity(doc):
            print("docs/enterprise/dependencies.cdx.json does not match the lock files; run scripts/dependency_inventory.py", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    PAGE.write_text(page(doc))
    s = summary(doc)
    print(f"{s['python']} Python and {s['npm']} npm packages; {len(s['no_licence_declared'])} with no declared licence; {len(s['to_read_before_distribution'])} to read before distribution")
    return 0


if __name__ == "__main__":
    sys.exit(main())
