# Sources

The vocabulary and mappings were first written offline from recall. On 2026-12-20 the native type strings were compared
with the providers' live documentation (read-only page fetches; no account, API or tenant was contacted). Outcome:

| Provider | Page read | Result |
|---|---|---|
| Google Cloud | Cloud Asset Inventory asset types; REST `Asset` reference | all 7 asset types and the `Asset` / `Resource` field names used (`name`, `assetType`, `resource.data`, `resource.location`, `ancestors`, `updateTime`) read verbatim → `type-verified` |
| Azure | Resource Graph supported tables and resource types; "Explore your Azure resources" | 8 of 10 types listed → `type-verified`. **Not listed anywhere on the page (whole page searched, two passes):** `microsoft.storage/storageaccounts/blobservices/containers`, `microsoft.web/sites/functions` → `not-in-docs`. The documented example row has top-level keys `id, kind, location, managedBy, name, plan, properties, resourceGroup, sku, subscriptionId, tags, type`; `tenantId` is not in that example and paths under `properties` were not checked. |
| AWS | AWS Config supported resource types; `ConfigurationItem` and `BaseConfigurationItem` API reference | `AWS::EC2::Instance`, `AWS::EC2::Subnet`, `AWS::EC2::VPC`, `AWS::EKS::Cluster`, `AWS::Lambda::Function`, `AWS::RDS::DBInstance`, `AWS::S3::Bucket`, `AWS::SQS::Queue` read verbatim → `type-verified`. The page has no ElastiCache section at all, so `AWS::ElastiCache::CacheCluster` → `not-in-docs`. Members `resourceType, resourceId, resourceName, awsRegion, availabilityZone, configurationItemCaptureTime, configurationItemStatus, configuration, supplementaryConfiguration, relationships, tags, arn, resourceCreationTime` and status values `OK, ResourceDiscovered, ResourceNotRecorded, ResourceDeleted, ResourceDeletedNotRecorded` read verbatim. **Two documented shapes:** the API names the account member `accountId` and returns `configuration` as a JSON string; the notification examples (`example-sns-notification`) carry `awsAccountId`, an object-valued `configuration`, and relationship entries with `resourceId`, `resourceType`, `name`. The pack accepts both and gives the same identity. A snapshot-file example could not be read (page returned no content), and the old examples show upper-case type names such as `AWS::EC2::VOLUME`, which the pack does not fold. |
| OCI | Search overview, supported resources; `ResourceSummary` model | `ResourceSummary` fields `resourceType, identifier, compartmentId, displayName, lifecycleState, availabilityDomain, timeCreated, additionalDetails, freeformTags, definedTags` read verbatim. Type names are documented in lowercase (`instance`, `vcn`, `bucket`, `dbsystem`, `database`, `functionsapplication`, `functionsfunction`, `clusterscluster`, `compartment`); the casing of returned `resourceType` values is not documented, so the pack now matches kinds case-insensitively. `Tenancy` is not a listed type; keys inside `additionalDetails` are unverified → all still `provisional`. |
| Kubernetes | API reference pages for Namespace, Node, Pod, Service, EndpointSlice, Deployment, ReplicaSet, HorizontalPodAutoscaler | `apiVersion` strings `v1`, `apps/v1`, `discovery.k8s.io/v1`, `autoscaling/v2` read verbatim for all eight kinds. Fields read verbatim: Deployment `spec.replicas`, `status.readyReplicas`, `status.availableReplicas`, `status.observedGeneration`; HPA `spec.minReplicas`, `spec.maxReplicas`, `spec.behavior.scaleDown` (with `stabilizationWindowSeconds` on its rules type), `status.currentReplicas`, `status.desiredReplicas`; Pod `status.phase`, `spec.nodeName`. `metadata.uid`, `metadata.generation`, `metadata.resourceVersion` are defined on the separate ObjectMeta page, which was not read. The connector has only ever read fixture files; no cluster was contacted. |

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
