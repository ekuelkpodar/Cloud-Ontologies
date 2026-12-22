# UCIO vocabulary change history

Term IRIs under `https://example.org/ucio/core/` are stable. A term's meaning never changes
under the same IRI; a changed meaning gets a new term and the old one is deprecated with
`owl:deprecated true`, `u:deprecatedIn` and `u:successor`.

## 0.1.0 — 2026-12-20

- First release. Core (assertions, evidence kinds, dependency groups, relationship registry),
  30 domain modules (20 at core depth, 10 at extension depth), provider extensions for AWS, Azure,
  Google Cloud, OCI, Kubernetes and private infrastructure, SHACL shapes, external alignments.
- Deprecated: `u:requires` → successor `u:dependsOn` (pre-release name; kept to exercise the
  deprecation and migration path, see `tests/semantic/test_vocabulary.py`).

## Unreleased

- Added `u:AlertRule` (observability) and `u:EncryptionKey` (security) so that monitoring and key-management
  inventory maps to a class that means what the resource is. Additions only: no existing term changes.
