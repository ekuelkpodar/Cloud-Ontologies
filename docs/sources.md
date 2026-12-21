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

## Kinds read from a second API (2026-12-21)

The inventory sources do not list three kinds, so each is read from the API that does return it:

| Kind | Source API | What was read |
|---|---|---|
| `AWS::ElastiCache::CacheCluster` | ElastiCache `DescribeCacheClusters` | `CacheCluster` members `CacheClusterId`, `CacheClusterStatus` (values `available`, `creating`, `deleted`, `deleting`, …), `Engine`, `EngineVersion`, `CacheNodeType`, `NumCacheNodes`, `ARN`, `PreferredAvailabilityZone`, `CacheSubnetGroupName`; paging by `Marker`. The item has no type, account or region: the kind is the CloudFormation type name (read on its reference page) and account and region come from the scan scope. The ARN format is not documented on the pages read and is not used. |
| `microsoft.storage/storageaccounts/blobservices/containers` | Storage resource provider, Blob Containers - List | sample item with `id`, `name`, `type`, `etag`, `properties.publicAccess` (`Container`, `Blob`, `None`), `leaseState`, `leaseStatus`, `lastModifiedTime`, `hasImmutabilityPolicy`, `hasLegalHold`; paging by `nextLink`; no `location` or `subscriptionId` on the item → `type-verified` |
| `microsoft.web/sites/functions` | App Service, Web Apps - List Functions | `FunctionEnvelope` properties `language`, `isDisabled`, `config`, `script_href`, `function_app_id`, `invoke_url_template`, `href`, `test_data`; the request path contains `Microsoft.Web/sites/{name}/functions`, but the page shows no sample item, so the item's `type` value was not read → `provisional` |

## Attribute paths inside the records (2026-12-21)

| Provider | Source read | Result |
|---|---|---|
| AWS | AWS's published AWS Config property lists (`awslabs/aws-config-resource-schema`, one file per type) | every path the pack reads is listed with that spelling, **except** the EKS status, which is `configuration.ClusterStatus` (the pack read `configuration.Status`; corrected). All eight files list `accountId`, none lists `awsAccountId`. `tags` is listed as `tags.key` / `tags.value`; the pack reads `tags.Name` as in the notification examples. |
| Azure | REST reference, one `Get` page per type | all paths the pack reads appear in a documented sample or schema, and `properties.extended.instanceView.powerState.code` was read in a Resource Graph sample query. **Not confirmed:** `properties.state` on subscriptions (the ARM subscription has a top-level `state`; no Resource Graph page read shows the `resourcecontainers` shape). |
| Google Cloud | REST resource reference per type | all paths the pack reads are documented fields. Project uses the v1 field `lifecycleState`; v3 names it `state`, and Cloud Asset Inventory does not say on the pages read which version its `resource.data` follows. |
| OCI | `ResourceSummary` model; Search overview and query pages | `additionalDetails` is described as fields "that match queries with a return clause", and its structure "depends on the matching resource". No page read documents the keys the pack reads (`shape`, `namespace`, `cidrBlocks`, `kubernetesVersion`, `applicationId`, `memoryInMBs`, `dbSystemId`), so those stay unverified, and a search without a `return` clause would not carry them at all. |
| Kubernetes | `OwnerReference` definition read in full | `apiVersion`, `kind`, `name`, `uid`, `controller` confirmed. The ObjectMeta, Pod container, Pod condition, HPA metric, Service and EndpointSlice fields the mapper reads could not be read verbatim (pages too long for the reader); they remain as recalled. |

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
