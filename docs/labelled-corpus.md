# Scoring against a labelled corpus

The specification asks for inventory recall of at least 99 % and, for declared hard dependencies, precision of at
least 95 % and recall of at least 90 %, measured on an independent labelled set. **No such set exists in this
repository, so none of these targets has been measured.** What exists is the scorer.

## What "independent" means here

The labels must be written by someone who read the raw source exports (or the real environment's own records),
without looking at this system's graph, API or generated documents. Labels produced from the graph, or by the
author of the fixtures, only show that the scorer runs. The scorer cannot check who wrote a file: it repeats the
file's own statement and marks the result `claimable` only when the file sets `independent: true` and names
`labelled_by` and `method`.

## Label file

```json
{
  "schema": "aci-labels-1",
  "tenant_id": "tenant-a",
  "valid_at": "2026-01-01T10:40:00Z",
  "known_at": "2026-01-01T10:40:00Z",
  "labelled_by": "name or team",
  "method": "how the labels were produced",
  "independent": true,
  "resource_scope": {"providers": ["aws"]},
  "resources": [
    {"provider": "aws", "partition": "aws", "scope": "111111111111/us-east-1",
     "native_kind": "AWS::EC2::Instance", "native_id": "i-00000000000000001"}
  ],
  "hard_dependencies": [
    {"from": {"provider": "catalog", "native_kind": "catalog/Microservice", "native_id": "booking-api"},
     "to": {"provider": "aws", "partition": "aws", "scope": "111111111111/us-east-1",
            "native_kind": "AWS::RDS::DBInstance", "native_id": "db-ORDERS0000000000000000001"}}
  ]
}
```

Resources are named by their identity tuple (provider, partition, scope, native kind, native id), never by a display
name. `known_at` is optional and defaults to `valid_at`.

## Running it

```
.venv/bin/aci score-labels path/to/labels.json          # summary; exit 0 only for a claimable result, 3 otherwise
.venv/bin/aci score-labels path/to/labels.json --json   # full report
```

## What the report contains

- **Inventory:** labelled, found, recall, the missed resources, and support per native kind. Resources in the graph
  that the labels do not list are counted as spurious, separately from recall, and only for the providers in
  `resource_scope` (default: the providers that appear in the labels).
- **Hard dependencies:** precision, recall, false positives, false negatives, support per dependent class, and
  unresolved labels (an endpoint that is not in the graph at that time). Precision is judged only for dependents that
  appear in the labels; other hard claims in the graph are counted, not judged.
- **Targets:** each target with the measured value and met / not met / not applicable.

Only declared hard dependencies are scored. Observed calls and soft or optional dependencies are not.
