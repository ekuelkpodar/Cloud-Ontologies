# Sources

The vocabulary and mappings were first written offline from recall. On 2026-12-20 the native type strings were compared
with the providers' live documentation (read-only page fetches; no account, API or tenant was contacted). Outcome:

| Provider | Page read | Result |
|---|---|---|
| Google Cloud | Cloud Asset Inventory asset types; REST `Asset` reference | all 7 asset types and the `Asset` / `Resource` field names used (`name`, `assetType`, `resource.data`, `resource.location`, `ancestors`, `updateTime`) read verbatim → `type-verified` |
| Azure | Resource Graph supported tables and resource types | 8 of 10 types listed (subscriptions under `resourcecontainers`, the rest under `resources`) → `type-verified`. **Not listed:** `microsoft.storage/storageaccounts/blobservices/containers`, `microsoft.web/sites/functions` → `not-in-docs`. Column names appear only in examples (`name, type, location, subscriptionId, resourceGroup`, `properties.*`); `id`, `kind`, `tags`, `tenantId` were not on the page read. |
| AWS | AWS Config supported resource types | `AWS::EC2::Instance`, `AWS::EC2::Subnet`, `AWS::EC2::VPC`, `AWS::EKS::Cluster` read verbatim → `type-verified`. `AWS::ElastiCache::CacheCluster` was not in the section where it would appear → `not-in-docs`. Lambda, RDS, S3 and SQS were not read verbatim (page truncated) → still `provisional`. Configuration-item field names and status values were not on the page read. |
| OCI | Search overview, supported resources | the table lists types in lowercase (`instance`, `vcn`, `bucket`, `dbsystem`, `database`, `functionsapplication`, `functionsfunction`, `clusterscluster`, `compartment`); the pack uses capitalised forms; `Tenancy` is not listed; `ResourceSummary` field names could not be read → all `provisional` |
| Kubernetes | not checked | `provisional` |

Attribute paths inside provider payloads were **not** verified for any provider. The three `not-in-docs` kinds keep their
fixtures and mappers, but a live source of the documented kind may never emit them; treat them as illustrative.

## Provider APIs the mapping packs are shaped after

| Pack | API | Documentation |
|---|---|---|
| `ontology/mappings/aws.yaml` | AWS Config configuration item | https://docs.aws.amazon.com/config/latest/developerguide/config-item-table.html |
| `ontology/mappings/azure.yaml` | Azure Resource Graph | https://learn.microsoft.com/en-us/azure/governance/resource-graph/overview |
| `ontology/mappings/gcp.yaml` | Cloud Asset Inventory v1 | https://cloud.google.com/asset-inventory/docs/overview |
| `ontology/mappings/oci.yaml` | OCI Resource Search | https://docs.oracle.com/en-us/iaas/Content/Search/Concepts/queryoverview.htm |
| Kubernetes connector | Kubernetes API objects (apps/v1, v1, autoscaling/v2) | https://kubernetes.io/docs/reference/kubernetes-api/ |

## Vocabularies aligned to (`ontology/mappings/alignments.ttl`)

W3C PROV-O, SKOS, DCAT, SOSA/SSN, OWL, RDFS, Dublin Core Terms; OASIS TOSCA and STIX namespaces; OpenTelemetry
semantic conventions (https://opentelemetry.io/docs/specs/semconv/); FinOps FOCUS (https://focus.finops.org/).
Alignments are `skos:closeMatch` / `skos:relatedMatch` statements, not imports, and were not validated against the
current published versions.

## Sibling repositories (read-only, pinned commits)

See `docs/integrations/inspection-2026-12-20.md` for commit ids and `path:line` citations.

## Tools

rdflib, pySHACL, owlrl, pydantic, FastAPI, hypothesis, pytest (versions in `requirements.lock`); Open Policy Agent
1.4.2 (optional, `scripts/get-opa.sh`, checksum-verified download from the project's GitHub releases).

## Method references

Queueing identities used in checks (M/M/1 sojourn time, Erlang-B recursion, fluid backlog = (arrival − capacity) × time)
are textbook results; no specific edition was consulted.
