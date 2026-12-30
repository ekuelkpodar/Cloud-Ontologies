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
| Azure | REST reference, one `Get` page per type | all paths the pack reads appear in a documented sample or schema, and `properties.extended.instanceView.powerState.code` was read in a Resource Graph sample query. `properties.state` on subscription rows was read in the Resource Graph sample "Secure score per management group" (`where type == 'microsoft.resources/subscriptions' and properties.state == 'Enabled'`); that samples page is marked by Microsoft as no longer updated. |
| Google Cloud | REST resource reference per type | all paths the pack reads are documented fields. Project state is `lifecycleState` in v1 and `state` in v3; Cloud Asset Inventory does not say on the pages read which version its `resource.data` follows, so the pack reads either. |
| OCI | `ResourceSummary` model; Search overview, query and syntax pages; SDK models per resource | `additionalDetails` is described as fields "that match queries with a return clause", with a structure that "depends on the matching resource". The syntax page documents `query <resourceType> resources return <fieldName> ...` and `return allAdditionalFields`. Resource attributes read verbatim in the SDK models: bucket `namespace`, cluster `kubernetesVersion` (states `CREATING, ACTIVE, FAILED, DELETING, DELETED, UPDATING`), function `applicationId` and `memoryInMBs`. **Not read verbatim:** instance and DB system `shape`, VCN `cidrBlocks`, database `dbSystemId` (page tails unreadable). **Not documented on any page read:** a response example, so that `additionalDetails` carries those attribute names, and the casing of returned type names, remain assumptions. A search without a `return` clause would not carry them at all. |
| Kubernetes | ObjectMeta, OwnerReference, Pod, Deployment, HorizontalPodAutoscaler v2, Service, EndpointSlice, Node reference tables; Pod lifecycle page | every field the mapper reads was read verbatim: metadata `name, namespace, uid, generation, resourceVersion, deletionTimestamp, labels, ownerReferences`; HPA `scaleTargetRef`, `metrics[].type`, `resource.name`, `resource.target.averageUtilization`; container `image`, `resources.requests`; Pod and Node condition `type` / `status` (the `Ready` type is documented on the Pod lifecycle page); Deployment `selector`, `template`; EndpointSlice `addressType`, `endpoints[].conditions.ready`, `targetRef`, `nodeName`; Service `selector`, `type`; Node `nodeInfo.kubeletVersion`. |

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
Alignments are references with a stated status, not imports. Checked on 2026-12-22:

| Target | How | Result |
|---|---|---|
| `prov:Entity`, `prov:wasDerivedFrom` | `scripts/check-alignments.py` against https://www.w3.org/ns/prov | declared (class, object property); version 2013-04-30 |
| `dcat:Dataset` | same, https://www.w3.org/ns/dcat | declared; version 3 |
| `sosa:Observation`, `sosa:ObservableProperty` | same, https://www.w3.org/ns/sosa/ | declared (the document carries no version statement) |
| CoCoOn `Service` | same, https://w3id.org/cocoon/v1.0 | declared; the ontology states version 1.0 (the pin said 1.0.1 and was corrected) |
| FOCUS columns `BilledCost`, `BillingCurrency`, `ChargeCategory`, `ChargePeriodStart`, `ChargePeriodEnd`, `ResourceId`, `ServiceName` | each column page under https://focus.finops.org/docs/specification/v1-5/columns/cost-and-usage/ | each identifier appears on its page; allowed values and meanings not compared |
| OpenTelemetry `service.name`, `server.address`, peer service | https://opentelemetry.io/docs/specs/semconv/registry/attributes/ (`service`, `server`, `peer`), version 1.46.0 | `peer.service` and `service.peer.name` are marked deprecated in favour of `server.service.name`; the mapper now accepts all three |
| TOSCA `ServiceTemplate`, STIX `Vulnerability` | — | not checked: no RDF vocabulary is published; the STIX namespace IRI answered 404 (the STIX row asserts no mapping) |

### Licences of the aligned vocabularies (read on each page, 2026-12-22)

Nothing from these vocabularies is copied into this repository: the alignment file names their terms by IRI and the
FOCUS mapping uses seven column identifiers. The terms below are what each publisher's own page states.

| Vocabulary | Terms as stated on the page | Page |
|---|---|---|
| W3C PROV-O (Recommendation 2013-04-30) | "W3C liability, trademark and document use rules apply"; no specific licence is named on the page | https://www.w3.org/TR/prov-o/ |
| W3C / OGC SOSA/SSN (Recommendation 2017-10-19) | copyright OGC and W3C; "W3C liability, trademark and document use rules apply" | https://www.w3.org/TR/vocab-ssn/ |
| W3C DCAT 3 (Recommendation 2024-08-22) | "permissive document license rules apply", linking to the W3C Software and Document Notice and License (the linked licence text itself was not read) | https://www.w3.org/TR/vocab-dcat-3/ |
| FinOps FOCUS 1.5 | Creative Commons Attribution 4.0 International, as summarised from the page; not checked word for word | https://focus.finops.org/focus-specification/ |
| CoCoOn 1.0 (release 2019-02-04) | "Attribution 4.0 International (CC BY 4.0)" | https://w3id.org/cocoon/v1.0 |
| OASIS TOSCA 2.0 (OASIS Standard, 2025-07-22) | copyright OASIS Open; "RF on Limited Terms" mode of the OASIS IPR Policy; the full notices appendix was not read | https://docs.oasis-open.org/tosca/TOSCA/v2.0/TOSCA-v2.0.html |
| OpenTelemetry semantic conventions | Apache License, Version 2.0 (repository `LICENSE` file) | https://github.com/open-telemetry/semantic-conventions/blob/main/LICENSE |
| OASIS STIX 2.1 | copyright OASIS Open; "Non-Assertion Mode" of the OASIS IPR Policy; no mapping to it is asserted here | https://docs.oasis-open.org/cti/stix/v2.1/stix-v2.1.html |

SKOS, OWL, RDFS and Dublin Core Terms are used as namespaces only; their licences were not looked up. This repository
declares Apache-2.0 in `pyproject.toml` and the README but carries no `LICENSE` file: adding one is the owner's decision.

## Sibling repositories (read-only, pinned commits)

See `docs/integrations/inspection-2026-12-20.md` for commit ids and `path:line` citations.

## Tools

rdflib, pySHACL, owlrl, pydantic, FastAPI, hypothesis, pytest (versions in `requirements.lock`); Open Policy Agent
1.4.2 (optional, `scripts/get-opa.sh`, checksum-verified download from the project's GitHub releases).

## Method references

Queueing identities used in checks (M/M/1 sojourn time, Erlang-B recursion, fluid backlog = (arrival − capacity) × time)
are textbook results; no specific edition was consulted.

## AWS service packs for identity, monitoring, keys, DNS, analytics and AI (checked 2026-12-22)

Page read: `https://docs.aws.amazon.com/config/latest/developerguide/resource-config-reference.html` (AWS Config,
supported resource types; the page says it is updated monthly). Read in full on 2026-12-22. These strings were found
verbatim, each on its own row: `AWS::IAM::Role`, `AWS::IAM::User`, `AWS::CloudWatch::Alarm`, `AWS::KMS::Key`,
`AWS::Route53::HostedZone`, `AWS::Glue::Job`, `AWS::SageMaker::Model`.

Not checked: any field inside `configuration` for these types, and how `awsRegion` is filled for account-wide
services. The packs read neither. Google Cloud and Azure packs followed on 2026-12-23 (section below); OCI has none.

## Type names for the Google Cloud and Azure service packs (read 2026-12-23)

Both pages were downloaded and searched as text; each string below was found exactly as written here.

- `https://docs.cloud.google.com/asset-inventory/docs/asset-types` (Cloud Asset Inventory, supported asset types):
  `iam.googleapis.com/ServiceAccount`, `monitoring.googleapis.com/AlertPolicy`, `cloudkms.googleapis.com/CryptoKey`,
  `dns.googleapis.com/ManagedZone`, `bigquery.googleapis.com/Dataset`, `aiplatform.googleapis.com/Endpoint`.
- `https://learn.microsoft.com/en-us/azure/governance/resource-graph/reference/supported-tables-resources` (Azure Resource
  Graph, `resources` table): `microsoft.managedidentity/userassignedidentities`, `microsoft.insights/metricalerts`,
  `microsoft.network/dnszones`, `microsoft.synapse/workspaces/sqlpools`,
  `microsoft.machinelearningservices/workspaces/onlineendpoints`. The same table lists `microsoft.keyvault/vaults` and
  `microsoft.keyvault/managedhsms` but no key type, so no Azure key pack was written.

Not read: any field inside `resource.data` (Google Cloud) or `properties` (Azure) for these types, and whether a real
response for them matches the synthetic recordings. The packs map none of those fields.

## Type names for the OCI service packs (read 2026-12-25)

Page downloaded and searched as text: `https://docs.oracle.com/en-us/iaas/Content/Search/Concepts/queryoverview.htm`
(Overview of Search, supported-resources table, 260 rows). Found exactly as written, each in the row of the service
named: `user` (IAM), `alarm` (Monitoring), `key` (Vault), `application` (Data Flow), `datasciencemodeldeployment`
(Data Science). The table has no DNS row, so no OCI DNS pack was written. It also lists `vaultsecret`, which is
deliberately not mapped.

Not read: any key inside `additionalDetails` for these types, and the letter case a real response uses for
`resourceType` (the table is lower case; the packs match without regard to case), which is why these kinds are marked provisional like the rest of the OCI pack.

## Inventory API shapes for the live read-only transports (read 2026-12-29)

Read from the vendors' own pages for `packages/aci/connectors/live.py`. Facts the pages do not state are listed
as not verified in `docs/enterprise/live-collection.md`.

- Azure Resource Graph `Resources`, api-version 2024-04-01: `options.$skipToken`, `$top` (1–1000),
  `resultFormat`; response `data`, `$skipToken`, `resultTruncated`, `count`, `totalRecords`; quota headers
  `x-ms-user-quota-remaining` and `x-ms-user-quota-resets-after` (hh:mm:ss); throttle error code `RateLimiting`.
  https://learn.microsoft.com/en-us/rest/api/azureresourcegraph/resourcegraph/resources/resources ·
  https://learn.microsoft.com/en-us/azure/governance/resource-graph/concepts/guidance-for-throttled-requests ·
  https://learn.microsoft.com/en-us/azure/governance/resource-graph/concepts/work-with-data
- Google Cloud Asset Inventory v1 `assets.list`: `assetTypes`, `contentType`, `pageSize` (default 100, max 1000),
  `pageToken`; response `assets`, `nextPageToken` (expires after 72 hours), `readTime`.
  https://docs.cloud.google.com/asset-inventory/docs/reference/rest/v1/assets/list ·
  https://docs.cloud.google.com/asset-inventory/docs/quota
- Kubernetes API concepts (page last modified 2026-10-21): `limit` and `continue`, `metadata.continue`,
  `metadata.resourceVersion` constant across the chunks, `410 Gone` for an expired continue token.
  https://kubernetes.io/docs/reference/using-api/api-concepts/
- AWS Config API 2014-11-12: `ListDiscoveredResources` (`resourceType`, `limit` ≤ 100, `nextToken`,
  `includeDeletedResources`; response `resourceIdentifiers`, `nextToken`; `InvalidNextTokenException`),
  `BatchGetResourceConfig` (`resourceKeys` 1–100; response `baseConfigurationItems`, `unprocessedResourceKeys`),
  `ThrottlingException`.
  https://docs.aws.amazon.com/config/latest/APIReference/API_ListDiscoveredResources.html ·
  https://docs.aws.amazon.com/config/latest/APIReference/API_BatchGetResourceConfig.html
- Mixed-integer solver for the multi-resource planner (read 2026-12-29): `scipy.optimize.milp` "is a wrapper of the
  HiGHS linear optimization software" (SciPy 1.18 reference); HiGHS's `LICENSE.txt` reads "MIT License". SciPy is
  already a dependency, so no package was added. The installed wheel carries no bundled-licence text to compare with.
  https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html ·
  https://raw.githubusercontent.com/ERGO-Code/HiGHS/master/LICENSE.txt

## CloudEvents, for the ingestion wrapper (read 2026-12-30)

- CloudEvents specification, version 1.0.2, and its JSON event format, read at the `v1.0.2` tag. Taken from the text:
  the required attributes `id`, `source`, `specversion` (value `1.0`) and `type`, each a non-empty string; the
  optional `datacontenttype`, `dataschema`, `subject` and `time`; attribute names of lower-case letters and digits;
  `source` and `id` together identify an event, and a consumer may treat a repeat as a duplicate; a batch is a JSON
  array, and an empty one is valid; `data` holds a JSON value when the content type is JSON or absent, and
  `data_base64` holds binary data; media types `application/cloudevents+json` and `application/cloudevents-batch+json`.
  https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md ·
  https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/formats/json-format.md
- Caveats: only structured mode in JSON is implemented, for one event type of this platform's own. Binary content
  mode, `data_base64`, other protocol bindings and the documented extensions are not. `time` and `source` are checked
  as non-empty strings, not parsed as RFC 3339 or as a URI reference. No conformance suite was run and no other
  producer has sent an event to this route. The pages read state no licence; no text or code from the specification
  is copied into the repository.
