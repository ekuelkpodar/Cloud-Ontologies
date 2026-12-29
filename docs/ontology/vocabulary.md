# UCIO vocabulary dictionary (release 0.2.0)

Generated from the authoritative Turtle in `ontology/` by `ucio codegen`. Do not edit by hand.

Depth is stated honestly: **core** modules have SHACL shapes, fixtures and executed competency
queries; **extension** modules have vocabulary, one example and one competency question only.

## Domain index

| # | Domain | Depth | Classes | Competency question |
|---|---|---|---|---|
| 01 | Provider | core | CloudProvider, Offering, ProviderService, SKU | Which provider products have comparable functions but incompatible assumptions for this workload? |
| 02 | Geography | core | FaultDomain, Jurisdiction, Region, Zone | In which documented region and zone is each tenant resource located? |
| 03 | Physical | extension | CoolingSystem, DataCenter, Host, PowerDomain, Rack | Which private hosts share a power domain? (Unknown, not empty, for public-cloud resources.) |
| 04 | Compute | core | Accelerator, ComputeResource, InstanceType, VirtualMachine | Which deployed VMs belong to the demo tenant across all four clouds, excluding offerings and other tenants? |
| 05 | Storage | core | Bucket, FileShare, Snapshot, StorageAccount, StorageClass, StorageResource, Volume | Which object-storage containers exist per tenant, and under which parent scope? |
| 06 | Network | core | DNSService, Interface, LoadBalancer, NetworkResource, Route, Subnet, VirtualNetwork | Which subnets belong to which virtual network, and is that network global or regional? |
| 07 | Virtualization | extension | Hypervisor, PlacementGroup, VirtualHost | Which VMs share a placement group? |
| 08 | Containers | core | Autoscaler, Cluster, Container, Deployment, EndpointSlice, Namespace, Pod, ReplicaSet, Service | Which pods back the booking deployment, by owner UID, and how many are ready? |
| 09 | Serverless | core | Function, FunctionApp, Invocation, Revision, Trigger | Which functions exist per tenant and which parent application scopes them? |
| 10 | Databases | core | CacheService, ConnectionPool, DatabaseInstance, DatabaseService, Replica | Which workloads used the orders database in the last 15 minutes, observed calls separately from declared requirements? |
| 11 | Identity | extension | Binding, Permission, Principal, Role, WorkloadIdentity | Which workload identities hold a binding on the orders database scope? (Grant, not proven effective access.) |
| 12 | Defensive security | core | Assessment, Control, EncryptionKey, Evidence, Finding, Remediation | Which evidence supports a control assessment, and which requirements await review? |
| 13 | Data governance | extension | Classification, Dataset, LineageActivity, Steward | Which datasets are classified confidential and who stewards them? |
| 14 | Observability | core | Alert, AlertRule, MeasurementWindow, MetricSeries, Observation, Trace | Which resources lack fresh measurements for decision-making? |
| 15 | Reliability | core | ErrorBudget, FailureDomain, FailureScenario, RedundancyGroup, SLI, SLO | Which consumer still works when one of two ready replicas is unavailable, and what changes if both share a failure domain? |
| 16 | Recovery | core | Backup, RPO, RTO, RecoveryPlan, RestoreTest | Which recovery target has a recent successful restore test? Configuration alone is insufficient. |
| 17 | FinOps | core | Allocation, Charge, Currency, Price, UsageQuantity | Which billing lines can be allocated once to booking, preserving unallocated spend and currency? |
| 18 | Compliance | core | Applicability, Exception, Framework, Obligation, Requirement | Which requirements have evidence awaiting review rather than accepted? |
| 19 | Applications | core | Application, BusinessCapability, BusinessService, Endpoint, Microservice | Which business capability does the booking API support, who owned it at a given time, and when did we learn that? |
| 20 | Delivery | extension | Artifact, Build, ChangeSet, Release, Repository | Which release is each deployment running, by artifact digest? |
| 21 | AI infrastructure | extension | GPUAllocation, InferenceEndpoint, Model, ModelVersion | Which inference endpoints serve which model versions? |
| 22 | Data engineering | extension | DataLake, Job, Pipeline, Warehouse | Which jobs write to the analytics warehouse? |
| 23 | Messaging | core | Broker, Consumer, Producer, Queue, Topic | If the confirmation queue is unavailable, can a booking still be accepted, and can it be confirmed? |
| 24 | Edge | extension | DeviceFleet, EdgeNode, Gateway | Which backends is the freight gateway configured to route to? |
| 25 | Service management | extension | Incident, IncidentHypothesis, Runbook, SLA, ServiceCatalogEntry | Which runbook applies when a booking scaling action is halted? |
| 26 | Capacity | core | CapacityPool, Quota, Reservation, ResourcePlan, ScalingPolicy | How many full API connection pools fit in the database connection budget after reservations? |
| 27 | Organization | core | Account, Compartment, Organization, Project, Subscription, Team, Tenancy, Tenant | Which services have no owner evidence, distinguishing missing coverage from an explicitly unassigned record? |
| 28 | Sustainability | extension | EmissionFactor, EnergyReading, EstimateBoundary | What is the estimated energy for booking compute, with what boundary and data quality? |
| 29 | Dependencies | core | AlternatePath, DependencyAssertion, DependencyEvaluation, DependencyGroup, GraphMeasure | Which cache can fail without stopping booking, with what fallback and capacity condition? |
| 30 | Autonomous operations | core | Agent, Approval, CalibratedModel, Execution, Intent, OperationType, PolicyDecision, Proposal, Verification | Why was a proposal denied, which policy version applied, and what would require fresh approval? |

## Relationship registry

Direction is subject → object. No relation is transitive; indirect paths are scoped query results.

| Predicate | Source → target | Meaning | Evidence rule | Temporal scope | Projection | Inference |
|---|---|---|---|---|---|---|
| `u:assesses` | Assessment → Control | Assessment to the control it judges. | An assessment record that names the control, its assessor and the evidence it used. | The assessment's stated period; a new assessment supersedes, it does not overwrite. | `ASSESSES` | None. |
| `u:attributedTo` | Entity → Entity | Allocated cost to a resource, workload or cost center. | Billing line resource ID or a recorded allocation rule. Each charge is allocated at most once; the rest stays unallocated. | Charge period. | `ATTRIBUTED_TO` | None. |
| `u:authorizes` | Entity → Entity | Policy decision or approval to the specific plan digest and step it authorizes. | Action ledger record bound to plan digest, actor, target, state version, policy version and expiry. | Until expiry or first use. | `AUTHORIZES` | Never inferred. |
| `u:builtFrom` | Artifact → Repository | Artifact to the repository revision it was built from. | Build provenance recorded by the delivery system (repository and revision); never inferred from names or tags. | Permanent: an artifact's origin does not change. | `BUILT_FROM` | None. |
| `u:calls` | Entity → Entity | Caller to callee, observed during an interval. | Trace spans or flow records within a stated observation window with stated sample coverage. Proves a call in that window only; cannot alone prove a hard dependency. A selector or open port is not a call. | The observation window; expires with trace retention. | `CALLS` | May yield an inferred u:candidateDependsOn with unknown strength; never u:dependsOn. |
| `u:candidateDependsOn` | Entity → Entity | An inferred, unreviewed possible dependency (strength unknown) derived from observed calls. | Inferred only; lives in the inferred graph with its premises. | Intersection of the premises' validity; retracted when a premise expires. | `CANDIDATE_DEPENDS_ON` | Produced by rule R-CALL-CANDIDATE. Never used to declare service impact. |
| `u:classifiedAs` | Dataset → Classification | Dataset to its classification. | A reviewed data-governance record; a tag or name alone is not sufficient. | From the review until it is superseded. | `CLASSIFIED_AS` | None. |
| `u:comparableTo` | ProviderProduct → ProviderProduct | Reviewed statement that two provider products serve a comparable function. Never owl:sameAs; incompatible assumptions are recorded with u:incompatibleAssumption. | A human-reviewed comparison citing each provider's documentation, with the incompatible assumptions stated. | Valid for the reviewed product versions; re-review when either product changes. | `COMPARABLE_TO` | None. |
| `u:consumesFrom` | Entity → Entity | Application to the queue or topic it reads from. | Declared configuration or observed consume spans. | Declared interval or observation window. | `CONSUMES_FROM` | None. |
| `u:dependsOn` | Entity → Entity | Consumer to a required or optional provider under explicit conditions. | Declared by an accountable owner or verified by a controlled test. A connection, IAM grant, owner reference, common region or temporal correlation must not imply it. | The validity interval of the underlying u:DependencyAssertion. | `DEPENDS_ON` | NOT transitive. Direct edges are generated per temporal slice from DependencyAssertions and always carry the assertion ID. Cycles are retained and evaluated together: an entity in a cycle takes the worst state reachable from any member of that cycle, so a healthy cycle is operational. |
| `u:deployedFrom` | Entity → Entity | Workload to the artifact or release it runs. | Image digest or release record. A mutable tag is weaker evidence than a digest. | Valid for the rollout interval. | `DEPLOYED_FROM` | None. |
| `u:derivedFrom` | Entity → Entity | Assertion or output to its source evidence. | Recorded at creation; immutable. | Permanent. | `DERIVED_FROM` | Drives retraction of inferred statements. |
| `u:documentedBy` | Entity → Runbook | Service or failure mode to the runbook that documents the response. | Declared in the service catalog; the runbook must exist at the referenced location. | From declaration until withdrawn. | `DOCUMENTED_BY` | None. |
| `u:drawsFrom` | Entity → CapacityPool | Consumer to the finite pool it reserves capacity from. | Provider reservation or quota records, or declared capacity planning; not inferred from usage. | The reservation or quota period. | `DRAWS_FROM` | None. |
| `u:estimatedWithin` | EnergyReading → EstimateBoundary | Reading to the boundary under which it was estimated. | Stated by the source of the reading together with the estimation method. | The reading's interval. | `ESTIMATED_WITHIN` | None. |
| `u:exposes` | Microservice → Endpoint | Service to an endpoint it serves. | Service catalog or deployed configuration (listener, route or port); not observed traffic. | While the configuration is in effect. | `EXPOSES` | None. |
| `u:failsOverTo` | Entity → Entity | Primary to a configured alternate. Evidence of readiness is recorded separately. | Failover configuration only proves intent; a recent successful test proves readiness. | Valid while configured. | `FAILS_OVER_TO` | Does not imply the alternate is ready. |
| `u:governedBy` | Entity → Entity | Resource to a policy or requirement that applies to it. | Applicability decision recorded for review; never an automatic certification. | Applicability interval. | `GOVERNED_BY` | None. |
| `u:grantedTo` | Binding → Principal | Binding to the principal it grants. A grant is not effective access and never implies a dependency. | The provider's binding or role-assignment record. A grant is not proof of effective access. | From the binding's creation to its deletion. | `GRANTED_TO` | None. |
| `u:hasInstanceType` | VirtualMachine → InstanceType | Deployed VM to its machine shape. | Provider inventory field for the machine shape. | While the instance keeps that shape; a resize ends it. | `HAS_INSTANCE_TYPE` | None. |
| `u:hostedOn` | Entity → Resource | Workload to its actual runtime host. | Scheduler or hypervisor report (e.g. pod.spec.nodeName). Unknown when the provider does not expose it. | Valid for the placement interval. | `HOSTED_ON` | None. |
| `u:inFailureDomain` | Entity → FailureDomain | Resource to a failure domain it shares with others. | Provider inventory (zone, fault domain) or private-infrastructure inventory; never inferred from names. | While the placement holds. | `IN_FAILURE_DOMAIN` | None. |
| `u:inJurisdiction` | Region → Jurisdiction | Reviewed mapping of a region to a jurisdiction. | A reviewed mapping that cites its source; provider region names alone are not evidence. | From the review until superseded. | `IN_JURISDICTION` | None. |
| `u:inScope` | Resource → Resource | Resource to the provider scope (account, subscription, project, compartment) that contains it. | Provider inventory: the account, subscription, project or compartment in the resource's identity. | The resource's lifetime in that scope. | `IN_SCOPE` | None. |
| `u:instanceOfOffering` | Resource → ProviderProduct | Links a deployed instance to the provider service or offering it was created from. | The native resource type reported by provider inventory, mapped by a versioned mapping pack. | The resource's lifetime. | `INSTANCE_OF_OFFERING` | None. Two instances of the same offering are not thereby related. |
| `u:locatedIn` | Resource → Entity | Resource to documented geographic scope (region, zone, jurisdiction). | Provider-reported location field. Never used to infer hidden physical infrastructure. | Valid while reported. | `LOCATED_IN` | A common region never implies a dependency. |
| `u:managedBy` | Entity → Entity | Resource to the operator or controller that reconciles it. | Controller field manager, managed-service flag or declared operator. | Valid while reported. | `MANAGED_BY` | Used by governance to detect a competing controller. |
| `u:mapsToRequirement` | Assessment → Requirement | Assessment to a requirement it is offered as evidence for. | Stated by the assessment's author; requires review before it is treated as accepted. | The assessment's period. | `MAPS_TO_REQUIREMENT` | None. |
| `u:measuredBy` | Entity → Entity | Entity to a metric series. Bulk samples stay outside the graph. | Series metadata with unit and resource attributes. | Series lifetime. | `MEASURED_BY` | None. |
| `u:offeredBy` | ProviderProduct → CloudProvider | Provider product to the provider that offers it. | Provider catalog or documentation. | While the product is offered. | `OFFERED_BY` | None. |
| `u:ownedBy` | Entity → Entity | Resource or service to the accountable team. | Service catalog or reviewed ownership record. A tag is a hint, not ownership evidence. Absence of a record is unknown; 'unassigned' must be explicit. | Bitemporal: corrections preserve what was believed earlier. | `OWNED_BY` | An owner reference never implies a dependency. |
| `u:partOf` | Entity → Entity | Child to parent in a named containment hierarchy (pod → replica set → deployment → namespace → cluster; subnet → network). | Owner references by UID or provider parent IDs. A shared name prefix is not evidence. | Valid while the child reports that parent. | `PART_OF` | Containment cycles are impossible and rejected. Ancestors are computed by bounded path queries, not owl:TransitiveProperty. |
| `u:placedIn` | VirtualMachine → PlacementGroup | VM to its placement group. | Provider inventory field for the placement group. | While the instance is in the group. | `PLACED_IN` | None. |
| `u:poweredBy` | Entity → PowerDomain | Physical equipment to the power domain that feeds it. Only asserted from private-infrastructure inventory. | Private-infrastructure inventory only; never asserted for public cloud resources. | While the feed is connected. | `POWERED_BY` | None. |
| `u:proposes` | Entity → Entity | Actor or record to the specific plan it proposes. | Action ledger record. | Instant. | `PROPOSES` | None. |
| `u:protectedBy` | Entity → Entity | Resource to a defensive control that covers it. | Control assessment with evidence references. | Assessment validity interval. | `PROTECTED_BY` | None. |
| `u:publishesTo` | Entity → Entity | Application to the queue or topic it writes to. | Declared configuration or observed produce spans. | Declared interval or observation window. | `PUBLISHES_TO` | None. |
| `u:reachable` | Entity → Entity | Network-level reachability under stated rules. Reachability is not a call and not a dependency. | Computed from recorded network rules, with the rule set named; not observed traffic. | While those rules are in effect. | `REACHABLE` | None. |
| `u:realizedBy` | Entity → Resource | Links a logical component (microservice, database, queue) to the deployed resource that realizes it, by declaration. | Declared catalog link or verified configuration reference. Name similarity is not evidence. | Valid while the declaration is in force. | `REALIZED_BY` | None. |
| `u:replicatesTo` | Entity → Entity | Data origin to replica target. | Provider replication configuration. Replication lag and readiness are separate observations. | Valid while configured. | `REPLICATES_TO` | None. |
| `u:restoreTestOf` | RestoreTest → Entity | Restore test to the protected resource it exercised. | A recorded restore test with its result and time. | Instant: the test's time. | `RESTORE_TEST_OF` | None. |
| `u:routesTo` | Gateway → Entity | Gateway to a backend it is configured to route to. Configuration, not observed traffic. | Gateway or load-balancer configuration; not observed traffic. | While the route is configured. | `ROUTES_TO` | None. |
| `u:selects` | Service → Pod | Service to pods matched by its selector at observation time. Configuration link only. | The service's selector evaluated against pod labels at observation time. | The observation; re-evaluated at each scan. | `SELECTS` | None. |
| `u:servesModel` | InferenceEndpoint → ModelVersion | Endpoint to the model version it serves. | Deployed endpoint configuration naming the model version. | While that version is deployed on the endpoint. | `SERVES_MODEL` | None. |
| `u:snapshotOf` | Snapshot → Resource | Snapshot to the resource it was taken from. | Provider snapshot or backup record naming its source. | Permanent: a snapshot's source does not change. | `SNAPSHOT_OF` | None. |
| `u:supportedByEvidence` | Assessment → Evidence | Assessment to evidence that supports it. | A reference to stored evidence by identifier; the evidence must be retrievable. | The assessment's period. | `SUPPORTED_BY_EVIDENCE` | None. |
| `u:supports` | Entity → Entity | Technical service to the business capability it supports. | Declared in the service catalog by the business owner. | Declared interval. | `SUPPORTS` | None. |
| `u:targetsService` | SLO → Entity | SLO to the service function it constrains. | Declared with the SLO in the service catalog. | While the SLO is in force. | `TARGETS_SERVICE` | None. |
| `u:triggeredBy` | Function → Trigger | Function to its configured trigger. | Deployed function configuration. | While the trigger is configured. | `TRIGGERED_BY` | None. |
| `u:verifies` | Entity → Entity | Verification record to the execution it checked. | Measurements taken after readiness, within the declared window. | Verification window. | `VERIFIES` | None. |
| `u:writesTo` | Job → Entity | Job to a dataset or store it writes. | Job definition or declared lineage; observed writes are recorded separately as evidence. | While the job definition names the target. | `WRITES_TO` | None. |

## Deprecated terms

| Term | Successor |
|---|---|
| `u:requires` | `u:dependsOn` |

## Terms by domain

### Core

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Assertion` | class | http://www.w3.org/ns/prov#Entity | A reified claim with tenant, valid time, knowledge time, evidence kind, data origin and provenance. Distinct claims about the same pair are never collapsed into one edge. |
| `u:ConflictRecord` | class | http://www.w3.org/ns/prov#Entity | Records that two or more assertions contradict each other, and the resolution decision if one was made. |
| `u:CoverageDeclaration` | class | Entity | States whether a source's data for a scope and predicate is complete for an interval. Closed-world checks are applied only where coverage is declared complete; otherwise an absent fact is unknown. |
| `u:DataOrigin` | class |  | Whether a claim ultimately rests on synthetic or real data. A claim derived from a fixture stays synthetic. |
| `u:DependencyStrength` | class |  | Code list: how strongly a consumer relies on a provider. |
| `u:DepthLevel` | class |  | Code list for module implementation depth. |
| `u:DerivedConclusion` | class | Entity | An output computed from other statements (inference, forecast, simulation result). Always carries derivation references and never overwrites observed state. |
| `u:DesiredConfiguration` | class | Entity | Declared intended state (for example a reviewed Terraform plan export or a Deployment spec). Kept in a desired-state graph, never merged into observed state. |
| `u:Entity` | class |  | Anything UCIO can make a time-scoped, evidenced statement about. |
| `u:EvidenceKind` | class |  | How a claim came to be known. |
| `u:GroupMode` | class |  | Code list: how many members of a dependency group must be ready. |
| `u:ImpactState` | class |  | Code list: evaluated state of a service function. Degraded, unavailable and unknown are reported separately. |
| `u:ProviderProduct` | class | Entity | Something a provider sells or documents (service, offering, SKU) as opposed to something a tenant deployed. |
| `u:Readiness` | class |  | Code list: whether a member can currently serve, including an explicit unknown. |
| `u:RegisteredRelation` | class |  | Marker class for the predicates that make up the relationship registry. |
| `u:RelationAssertion` | class | Assertion | A claim that a registry relation holds from a subject to an object during a valid interval. |
| `u:Resource` | class | Entity | A deployed instance that exists (or existed) in a tenant's estate, identified by an opaque identity derived from tenant, provider partition, scope, native type, canonical native ID and incarnation. |
| `u:RuntimeState` | class | Entity | State reported for a resource during an interval (for example 'running', ready replica count). |
| `u:StateAssertion` | class | Assertion | A claim about the existence and attributes of a resource during a valid interval. |
| `u:UnmappedResource` | class | Resource | A deployed instance whose native kind has no canonical mapping yet. Preserved as a typed unknown with its native kind rather than dropped or guessed. |
| `u:All` | individual | GroupMode | Every member must be ready. |
| `u:Any` | individual | GroupMode | At least one member must be ready. |
| `u:CoreDepth` | individual | DepthLevel | core depth |
| `u:Declared` | individual | EvidenceKind | Stated by an accountable party or reviewed configuration. |
| `u:Degraded` | individual | ImpactState | degraded |
| `u:ExplicitlyUnassigned` | individual | Team | Object of u:ownedBy when a reviewed record states that nobody owns the subject. Different from having no ownership record. |
| `u:ExtensionDepth` | individual | DepthLevel | extension depth |
| `u:Hard` | individual | DependencyStrength | The consumer cannot perform the stated function without the provider. |
| `u:ImpactUnknown` | individual | ImpactState | impact unknown |
| `u:Inferred` | individual | EvidenceKind | Derived by a versioned rule from recorded premises. |
| `u:KOfN` | individual | GroupMode | At least u:kRequired members must be ready. |
| `u:NotReady` | individual | Readiness | not ready |
| `u:Observed` | individual | EvidenceKind | Seen in telemetry or inventory during a stated window. |
| `u:Operational` | individual | ImpactState | operational |
| `u:Optional` | individual | DependencyStrength | Loss of the provider has no effect on the stated function. |
| `u:Predicted` | individual | EvidenceKind | Produced by a forecast with a stated vintage and horizon. |
| `u:ReadinessUnknown` | individual | Readiness | No sufficient evidence. Preserved as unknown; never treated as ready or not ready. |
| `u:Ready` | individual | Readiness | ready |
| `u:Real` | individual | DataOrigin | real |
| `u:Simulated` | individual | EvidenceKind | Produced by a model run on a scenario. |
| `u:Soft` | individual | DependencyStrength | The consumer degrades but keeps working, usually via a stated fallback. |
| `u:Synthetic` | individual | DataOrigin | synthetic |
| `u:Unavailable` | individual | ImpactState | unavailable |
| `u:UnknownStrength` | individual | DependencyStrength | Strength has not been established. Never upgraded to hard by default. |
| `up:aws` | individual | CloudProvider | Amazon Web Services |
| `up:aws-ec2` | individual | ProviderService | Amazon EC2 |
| `up:aws-eks` | individual | ProviderService | Amazon EKS |
| `up:aws-lambda` | individual | ProviderService | AWS Lambda |
| `up:aws-rds` | individual | ProviderService | Amazon RDS |
| `up:aws-s3` | individual | ProviderService | Amazon S3 |
| `up:aws-vpc` | individual | ProviderService | Amazon VPC |
| `up:azure` | individual | CloudProvider | Microsoft Azure |
| `up:azure-aks` | individual | ProviderService | Azure Kubernetes Service |
| `up:azure-blob-storage` | individual | ProviderService | Azure Blob Storage |
| `up:azure-functions` | individual | ProviderService | Azure Functions |
| `up:azure-sql` | individual | ProviderService | Azure SQL Database |
| `up:azure-virtual-machines` | individual | ProviderService | Azure Virtual Machines |
| `up:azure-vnet` | individual | ProviderService | Azure Virtual Network |
| `up:gcp` | individual | CloudProvider | Google Cloud |
| `up:gcp-cloud-run-functions` | individual | ProviderService | Cloud Run functions |
| `up:gcp-cloud-sql` | individual | ProviderService | Cloud SQL |
| `up:gcp-cloud-storage` | individual | ProviderService | Cloud Storage |
| `up:gcp-compute-engine` | individual | ProviderService | Compute Engine |
| `up:gcp-gke` | individual | ProviderService | Google Kubernetes Engine |
| `up:gcp-vpc` | individual | ProviderService | VPC network |
| `up:kubernetes` | individual | CloudProvider | Kubernetes (platform API, any distribution) |
| `up:oci` | individual | CloudProvider | Oracle Cloud Infrastructure |
| `up:oci-base-database` | individual | ProviderService | OCI Base Database Service |
| `up:oci-compute` | individual | ProviderService | OCI Compute |
| `up:oci-functions` | individual | ProviderService | OCI Functions |
| `up:oci-object-storage` | individual | ProviderService | OCI Object Storage |
| `up:oci-oke` | individual | ProviderService | OCI Kubernetes Engine |
| `up:oci-vcn` | individual | ProviderService | OCI Virtual Cloud Network |
| `up:private` | individual | CloudProvider | Private infrastructure |
| `u:addedIn` | property |  | added in release |
| `u:assertionObject` | property |  | assertion object |
| `u:assertionPredicate` | property |  | assertion predicate |
| `u:assertionSubject` | property |  | assertion subject |
| `u:capacityCondition` | property |  | The condition under which a fallback or reduced group still carries the load, stated so it can be evaluated. |
| `u:cloudProvider` | property |  | cloud provider |
| `u:competencyQuestion` | property |  | A question the module is expected to answer. |
| `u:condition` | property |  | The function or circumstance for which a dependency holds, e.g. 'accept-booking' or 'confirm-booking'. |
| `u:confidence` | property |  | Reviewer- or rule-assigned confidence in [0, 1]. Not a probability of causation. |
| `u:conflictsWith` | property |  | conflicts with |
| `u:consumer` | property |  | The entity that needs the provider. Direction is consumer → provider. |
| `u:coverageComplete` | property |  | coverage complete |
| `u:coversPredicate` | property |  | covers predicate |
| `u:deprecatedIn` | property |  | deprecated in release |
| `u:depth` | property |  | Honest implementation depth of a module: u:CoreDepth (shapes, fixtures and executed competency queries) or u:ExtensionDepth (vocabulary, one example, one competency question). |
| `u:displayName` | property |  | Human label. Never a join key and never evidence of identity. |
| `u:domainNumber` | property |  | Number (01–30) of the UCIO domain module that owns a term. |
| `u:evidenceKind` | property |  | evidence kind |
| `u:evidenceRule` | property |  | What evidence may support an assertion of this relation, and what must not be taken as evidence. |
| `u:expectedSource` | property |  | Registry annotation: the class a relation's subject is expected to have. Deliberately NOT rdfs:domain, so it never infers a type; SHACL enforces it on input. |
| `u:expectedTarget` | property |  | Registry annotation: the class a relation's object is expected to have. Deliberately NOT rdfs:range. |
| `u:fallback` | property |  | What the consumer uses when a soft dependency is unavailable. |
| `u:gracePeriodSeconds` | property |  | grace period (s) |
| `u:groupMode` | property |  | group mode |
| `u:hasPart` | property |  | Inverse of u:partOf; justified because containment is navigated in both directions. |
| `u:inferenceBehavior` | property |  | Whether and how the relation participates in entailment or derived-edge rules. |
| `u:kRequired` | property |  | k required |
| `u:member` | property |  | member |
| `u:nativeKind` | property |  | The provider's own type string, exactly as documented by the provider. |
| `u:numericValue` | property |  | numeric value |
| `u:origin` | property |  | data origin |
| `u:premise` | property |  | An assertion an inferred assertion was derived from. When a premise expires the conclusion is retracted. |
| `u:projectionName` | property |  | Edge label used in property-graph projections (SQL read model, Cypher export). |
| `u:provider` | property |  | The entity (or dependency group) being relied on. Not the cloud provider: see u:cloudProvider. |
| `u:readiness` | property |  | readiness |
| `u:recordedAt` | property |  | Inclusive start of knowledge time: when the system learned the claim. |
| `u:recordedTo` | property |  | Exclusive end of knowledge time: when this version was superseded by a correction. |
| `u:requires` (deprecated) | property |  | Pre-release name for u:dependsOn. Kept so that the deprecation and migration path are testable; its IRI is never reused with another meaning. |
| `u:resolvedBy` | property |  | The decision record that resolved a conflict. |
| `u:resourceId` | property |  | Deterministic opaque identity (scheme ucio-id-v1). The native ID is not recoverable from it. |
| `u:retryBudget` | property |  | Maximum retries the consumer spends on this dependency per request. |
| `u:ruleVersion` | property |  | Identifier and version of the rule that produced an inferred assertion. |
| `u:source` | property |  | Identifier of the connector or fixture pack that produced the statement. |
| `u:strength` | property |  | strength |
| `u:successor` | property |  | Machine-readable successor of a deprecated term. |
| `u:temporalScope` | property |  | How the validity interval of an assertion of this relation is determined. |
| `u:tenant` | property |  | The tenant a statement or resource belongs to. Derived from authenticated context on ingestion, never from the payload alone. |
| `u:unit` | property |  | UCUM-style unit code for a quantity (e.g. 'ms', '1/s', 'USD', 'kWh'). |
| `u:validFrom` | property |  | Inclusive start of valid time: when the claim is true in the world. |
| `u:validTo` | property |  | Exclusive end of valid time. Absent means open-ended, not unknown. |
| `u:attributedTo` | relation |  | Allocated cost to a resource, workload or cost center. |
| `u:authorizes` | relation |  | Policy decision or approval to the specific plan digest and step it authorizes. |
| `u:calls` | relation |  | Caller to callee, observed during an interval. |
| `u:candidateDependsOn` | relation |  | An inferred, unreviewed possible dependency (strength unknown) derived from observed calls. |
| `u:consumesFrom` | relation |  | Application to the queue or topic it reads from. |
| `u:dependsOn` | relation |  | Consumer to a required or optional provider under explicit conditions. |
| `u:deployedFrom` | relation |  | Workload to the artifact or release it runs. |
| `u:derivedFrom` | relation |  | Assertion or output to its source evidence. |
| `u:failsOverTo` | relation |  | Primary to a configured alternate. Evidence of readiness is recorded separately. |
| `u:governedBy` | relation |  | Resource to a policy or requirement that applies to it. |
| `u:hostedOn` | relation |  | Workload to its actual runtime host. |
| `u:instanceOfOffering` | relation |  | Links a deployed instance to the provider service or offering it was created from. |
| `u:locatedIn` | relation |  | Resource to documented geographic scope (region, zone, jurisdiction). |
| `u:managedBy` | relation |  | Resource to the operator or controller that reconciles it. |
| `u:measuredBy` | relation |  | Entity to a metric series. Bulk samples stay outside the graph. |
| `u:ownedBy` | relation |  | Resource or service to the accountable team. |
| `u:partOf` | relation |  | Child to parent in a named containment hierarchy (pod → replica set → deployment → namespace → cluster; subnet → network). |
| `u:proposes` | relation |  | Actor or record to the specific plan it proposes. |
| `u:protectedBy` | relation |  | Resource to a defensive control that covers it. |
| `u:publishesTo` | relation |  | Application to the queue or topic it writes to. |
| `u:realizedBy` | relation |  | Links a logical component (microservice, database, queue) to the deployed resource that realizes it, by declaration. |
| `u:replicatesTo` | relation |  | Data origin to replica target. |
| `u:supports` | relation |  | Technical service to the business capability it supports. |
| `u:verifies` | relation |  | Verification record to the execution it checked. |

### Domain 01

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:CloudProvider` | class | Entity | An organization that operates cloud services (AWS, Azure, Google Cloud, OCI) or the operator of private infrastructure. |
| `u:Offering` | class | ProviderProduct | A purchasable or selectable variant of a provider service (edition, tier, engine). |
| `u:ProviderService` | class | ProviderProduct | A named service a provider offers, e.g. 'Amazon EC2'. A product, never a deployed instance. |
| `u:SKU` | class | ProviderProduct | A provider's billable stock-keeping unit with a price dimension. |
| `u:comparableTo` | relation |  | Reviewed statement that two provider products serve a comparable function. Never owl:sameAs; incompatible assumptions are recorded with u:incompatibleAssumption. |
| `u:offeredBy` | relation |  | Provider product to the provider that offers it. |

### Domain 02

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:FaultDomain` | class | Entity | A provider-documented grouping that shares a failure cause below the zone level. |
| `u:Jurisdiction` | class | Entity | A legal territory relevant to data residency. Linked by review, never inferred from a region label. |
| `u:Region` | class | Entity | A provider-documented geographic scope in which resources are placed. |
| `u:Zone` | class | Entity | A provider-documented isolation unit inside a region (availability zone / availability domain). |
| `u:inJurisdiction` | relation |  | Reviewed mapping of a region to a jurisdiction. |

### Domain 03

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:CoolingSystem` | class | Entity | Equipment providing cooling to a hall or rack group. |
| `u:DataCenter` | class | Entity | A physical facility. Unknown for public cloud unless the provider documents it. |
| `u:Host` | class | Entity | A physical server. |
| `u:PowerDomain` | class | Entity | Equipment sharing a power feed. |
| `u:Rack` | class | Entity | A physical rack housing hosts. |
| `u:poweredBy` | relation |  | Physical equipment to the power domain that feeds it. Only asserted from private-infrastructure inventory. |

### Domain 04

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Accelerator` | class | Entity | A GPU or other accelerator attached to compute. |
| `u:ComputeResource` | class | Resource | A deployed resource that executes code. |
| `u:InstanceType` | class | ProviderProduct | A provider-defined machine shape (vCPU, memory). A product, not a deployment. |
| `u:VirtualMachine` | class | ComputeResource | A deployed virtual machine instance in a tenant scope. |
| `u:hasInstanceType` | relation |  | Deployed VM to its machine shape. |

### Domain 05

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Bucket` | class | StorageResource | An object-storage container (S3 bucket, Blob container, Cloud Storage bucket, OCI bucket). |
| `u:FileShare` | class | StorageResource | A shared file system. |
| `u:Snapshot` | class | StorageResource | A point-in-time copy of a volume or database. |
| `u:StorageAccount` | class | StorageResource | An Azure storage account: the parent scope of blob containers, not itself a bucket. |
| `u:StorageClass` | class | ProviderProduct | A provider storage tier or class. |
| `u:StorageResource` | class | Resource | A deployed resource that stores data. |
| `u:Volume` | class | StorageResource | A block volume. |
| `u:snapshotOf` | relation |  | Snapshot to the resource it was taken from. |

### Domain 06

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:DNSService` | class | NetworkResource | A DNS zone or resolver. |
| `u:Interface` | class | NetworkResource | A network interface. |
| `u:LoadBalancer` | class | NetworkResource | A load-balancing resource. |
| `u:NetworkResource` | class | Resource | A deployed networking resource. |
| `u:Route` | class | NetworkResource | A routing rule. |
| `u:Subnet` | class | NetworkResource | An address range inside a virtual network. |
| `u:VirtualNetwork` | class | NetworkResource | A tenant virtual network (VPC, VNet, VPC network, VCN). Global or regional per provider. |
| `u:reachable` | relation |  | Network-level reachability under stated rules. Reachability is not a call and not a dependency. |

### Domain 07

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Hypervisor` | class | Entity | Software that runs virtual machines on a host. |
| `u:PlacementGroup` | class | Entity | A provider placement constraint (spread, cluster, partition). |
| `u:VirtualHost` | class | Entity | A dedicated-host or sole-tenant node exposed by a provider. |
| `u:placedIn` | relation |  | VM to its placement group. |

### Domain 08

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Autoscaler` | class | Resource | A HorizontalPodAutoscaler or equivalent reconciler. |
| `u:Cluster` | class | Resource | A container-orchestration cluster. A managed cluster (EKS, AKS, GKE, OKE) is distinct from the workloads inside it. |
| `u:Container` | class | Entity | A container inside a pod. |
| `u:Deployment` | class | Resource | A Kubernetes Deployment, identified by UID, not namespace/name. |
| `u:EndpointSlice` | class | Resource | A Kubernetes EndpointSlice listing endpoints with readiness conditions. |
| `u:Namespace` | class | Resource | A Kubernetes namespace. |
| `u:Pod` | class | Resource | A Kubernetes Pod. |
| `u:ReplicaSet` | class | Resource | A Kubernetes ReplicaSet. |
| `u:Service` | class | Resource | A Kubernetes Service. A selector match is configuration, not evidence of successful requests. |
| `u:selects` | relation |  | Service to pods matched by its selector at observation time. Configuration link only. |

### Domain 09

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Function` | class | ComputeResource | A deployed function (Lambda, Azure function, Cloud Run function, OCI function). |
| `u:FunctionApp` | class | Resource | A parent scope that groups functions (Azure Function App, OCI Functions application). |
| `u:Invocation` | class | Entity | One execution of a function; an observation, not a resource. |
| `u:Revision` | class | Entity | An immutable deployed version of a function or service. |
| `u:Trigger` | class | Entity | The event source binding that invokes a function. |
| `u:triggeredBy` | relation |  | Function to its configured trigger. |

### Domain 10

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:CacheService` | class | Resource | A managed or self-run cache used to avoid database reads. |
| `u:ConnectionPool` | class | Entity | A bounded set of connections a client holds to a database. |
| `u:DatabaseInstance` | class | Resource | A database that a workload connects to. Distinct from the server that hosts it. |
| `u:DatabaseService` | class | Resource | A managed database server or service endpoint (e.g. an Azure SQL logical server). |
| `u:Replica` | class | DatabaseInstance | A read replica or standby of a database instance. |
| `u:connectionLimit` | property |  | Maximum concurrent connections the instance accepts (datatype property). |
| `u:poolSize` | property |  | Maximum connections a pool may hold (datatype property). |

### Domain 11

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Binding` | class | Entity | The grant of a role to a principal on a scope. |
| `u:Permission` | class | Entity | A single allowed operation. |
| `u:Principal` | class | Entity | A human or machine identity that can be granted access. |
| `u:Role` | class | Entity | A named set of permissions. |
| `u:WorkloadIdentity` | class | Principal | An identity assumed by a workload. |
| `u:grantedTo` | relation |  | Binding to the principal it grants. A grant is not effective access and never implies a dependency. |

### Domain 12

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Assessment` | class | Entity | A dated judgement of whether a control is met for a scope, with evidence references and a review status. |
| `u:Control` | class | Entity | A defensive safeguard. |
| `u:EncryptionKey` | class | Entity | A managed cryptographic key as an inventory item. Only its existence and metadata are modelled; key material is never ingested. |
| `u:Evidence` | class | Entity | A referenced artefact that supports an assessment. Referenced by ID and hash, not copied. |
| `u:Finding` | class | Entity | An observed weakness or deviation. |
| `u:Remediation` | class | Entity | A proposed corrective change. |
| `u:assesses` | relation |  | Assessment to the control it judges. |
| `u:supportedByEvidence` | relation |  | Assessment to evidence that supports it. |

### Domain 13

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Classification` | class | Entity | A sensitivity or handling label. |
| `u:Dataset` | class | Entity | A governed collection of data. |
| `u:LineageActivity` | class | Entity | A transformation that produced a dataset from others. |
| `u:Steward` | class | Entity | The party accountable for a dataset. |
| `u:classifiedAs` | relation |  | Dataset to its classification. |

### Domain 14

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Alert` | class | Entity | A fired alerting rule. |
| `u:AlertRule` | class | Entity | A configured condition on a signal that raises an alert when it holds; the rule itself, not a firing of it. |
| `u:MeasurementWindow` | class | Entity | The interval a summary covers. |
| `u:MetricSeries` | class | Entity | A named time series with a unit. Samples are stored outside the graph. |
| `u:Observation` | class | Entity | A summarized measurement with a value, unit and measurement window. Aligned with sosa:Observation. |
| `u:Trace` | class | Entity | A sampled record of calls between services. |
| `u:sampleCoverage` | property |  | Fraction of events the observation is based on, in [0,1] (datatype property). |
| `u:windowEnd` | property |  | Exclusive end of a measurement window (datatype property). |
| `u:windowStart` | property |  | Inclusive start of a measurement window (datatype property). |

### Domain 15

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:ErrorBudget` | class | Entity | The allowed shortfall against an SLO. |
| `u:FailureDomain` | class | Entity | A documented set of resources that can fail together. |
| `u:FailureScenario` | class | Entity | A stated what-if: which resources or failure domains stop, and for how long. A scenario is a premise for an evaluation, never an observation, and stating one changes nothing. |
| `u:RedundancyGroup` | class | DependencyGroup | A set of interchangeable members of which some must be ready. |
| `u:SLI` | class | Entity | A service-level indicator: a defined measurement of service behaviour. |
| `u:SLO` | class | Entity | A target for an SLI over a window. |
| `u:horizonSeconds` | property |  | Length of the period the scenario covers, in seconds (datatype property). |
| `u:shockTarget` | property |  | Failure scenario to a resource or failure domain it assumes has stopped. |
| `u:inFailureDomain` | relation |  | Resource to a failure domain it shares with others. |
| `u:targetsService` | relation |  | SLO to the service function it constrains. |

### Domain 16

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Backup` | class | Entity | A stored copy intended for restore. |
| `u:RPO` | class | Entity | Recovery point objective. |
| `u:RTO` | class | Entity | Recovery time objective. |
| `u:RecoveryPlan` | class | Entity | A documented procedure for recovery. |
| `u:RestoreTest` | class | Entity | A dated attempt to restore from a backup, with outcome. The only evidence that recovery works. |
| `u:outcome` | property |  | Outcome of a test: 'succeeded' or 'failed' (datatype property). |
| `u:restoreTestOf` | relation |  | Restore test to the protected resource it exercised. |

### Domain 17

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Allocation` | class | Entity | The assignment of all or part of a charge to a workload or cost center. |
| `u:Charge` | class | Entity | A billing line for a period. Aligned with a FOCUS charge row. |
| `u:Currency` | class | Entity | An ISO 4217 currency. |
| `u:Price` | class | Entity | A versioned unit price. |
| `u:UsageQuantity` | class | Entity | A consumed quantity with unit. |
| `u:billedCost` | property |  | Billed amount of a charge in its billing currency (datatype property). |
| `u:billingCurrency` | property |  | ISO 4217 code of the billed amount (datatype property). |

### Domain 18

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Applicability` | class | Entity | A reviewed decision that a requirement applies to a scope. |
| `u:Exception` | class | Entity | An approved, time-limited deviation. |
| `u:Framework` | class | Entity | A published set of requirements. |
| `u:Obligation` | class | Entity | A requirement that binds this organization. |
| `u:Requirement` | class | Entity | A statement an organization must or chooses to meet. |
| `u:reviewStatus` | property |  | Review state of a mapping or assessment: 'awaiting-review', 'accepted' or 'rejected'. A mapping is evidence for review, never an automatic certification (datatype property). |
| `u:mapsToRequirement` | relation |  | Assessment to a requirement it is offered as evidence for. |

### Domain 19

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Application` | class | Entity | A deployable software system. |
| `u:BusinessCapability` | class | Entity | Something the business must be able to do, supported by technical services. |
| `u:BusinessService` | class | Entity | A service the business offers to its customers. |
| `u:Endpoint` | class | Entity | A network-addressable interface of a service. |
| `u:Microservice` | class | Application | An independently deployable service of an application. |
| `u:exposes` | relation |  | Service to an endpoint it serves. |

### Domain 20

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Artifact` | class | Entity | An immutable build output, identified by digest. |
| `u:Build` | class | Entity | One execution of a build pipeline. |
| `u:ChangeSet` | class | Entity | A reviewed set of changes. |
| `u:Release` | class | Entity | A versioned set of artifacts approved for deployment. |
| `u:Repository` | class | Entity | A source repository. |
| `u:builtFrom` | relation |  | Artifact to the repository revision it was built from. |

### Domain 21

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:GPUAllocation` | class | Entity | Accelerator capacity assigned to a workload for an interval. |
| `u:InferenceEndpoint` | class | Resource | A deployed endpoint serving a model version. |
| `u:Model` | class | Entity | A trained model as a governed asset. |
| `u:ModelVersion` | class | Entity | An immutable version of a model. |
| `u:servesModel` | relation |  | Endpoint to the model version it serves. |

### Domain 22

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:DataLake` | class | Resource | Object storage organized for analytics. |
| `u:Job` | class | Entity | One scheduled or triggered processing run definition. |
| `u:Pipeline` | class | Entity | A defined sequence of data-processing jobs. |
| `u:Warehouse` | class | Resource | An analytical database. |
| `u:writesTo` | relation |  | Job to a dataset or store it writes. |

### Domain 23

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Broker` | class | Resource | A messaging system instance. |
| `u:Consumer` | class | Entity | A role: something that receives messages. |
| `u:Producer` | class | Entity | A role: something that publishes messages. |
| `u:Queue` | class | Resource | A point-to-point message queue with a bounded or unbounded backlog. |
| `u:Topic` | class | Resource | A publish-subscribe channel. |
| `u:queueLimit` | property |  | Maximum number of messages the queue holds before rejecting (datatype property). |

### Domain 24

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:DeviceFleet` | class | Entity | A managed group of devices. |
| `u:EdgeNode` | class | Resource | Compute located outside a provider region. |
| `u:Gateway` | class | Resource | An entry point that routes requests to services. |
| `u:routesTo` | relation |  | Gateway to a backend it is configured to route to. Configuration, not observed traffic. |

### Domain 25

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Incident` | class | Entity | An unplanned interruption or degradation, with a timeline. |
| `u:IncidentHypothesis` | class | DerivedConclusion | A ranked, unconfirmed explanation of an incident, with the records it rests on. It is not a root cause and authorizes nothing. |
| `u:Runbook` | class | Entity | A documented operational procedure. |
| `u:SLA` | class | Entity | A contractual service commitment. |
| `u:ServiceCatalogEntry` | class | Entity | The catalog record that declares a service, its owner and its dependencies. |
| `u:hypothesisFor` | property |  | Hypothesis to the incident it offers an explanation for. |
| `u:hypothesisShare` | property |  | Relative weight of this hypothesis among those recorded for the same incident, from 0 to 1. A weight, not a probability (datatype property). |
| `u:documentedBy` | relation |  | Service or failure mode to the runbook that documents the response. |

### Domain 26

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:CapacityPool` | class | Entity | A shared, finite capacity that several consumers draw from. |
| `u:Quota` | class | Entity | A provider- or policy-imposed limit on a quantity in a scope. |
| `u:Reservation` | class | Entity | Capacity set aside for a consumer (e.g. reserved database connections). |
| `u:ResourcePlan` | class | DerivedConclusion | A computed allocation of resources to stated demand within stated hard constraints. A plan is advice: it is not a proposal and authorizes nothing. |
| `u:ScalingPolicy` | class | Entity | Declared bounds and rules for changing replica count. |
| `u:capacityUnits` | property |  | Total units in the pool (datatype property). |
| `u:constrainedBy` | property |  | Resource plan to a quota or other limit it treated as a hard constraint. |
| `u:plansFor` | property |  | Resource plan to a service or pool it allocates resources for. |
| `u:reservedUnits` | property |  | Units reserved (datatype property). |
| `u:drawsFrom` | relation |  | Consumer to the finite pool it reserves capacity from. |

### Domain 27

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Account` | class | Resource | An AWS account: a provider scope. |
| `u:Compartment` | class | Resource | An OCI compartment: a nested provider scope. |
| `u:Organization` | class | Entity | A legal or operating entity that owns tenants. |
| `u:Project` | class | Resource | A Google Cloud project: a provider scope. |
| `u:Subscription` | class | Resource | An Azure subscription: a provider scope. |
| `u:Team` | class | Entity | A group of people accountable for services. |
| `u:Tenancy` | class | Resource | An OCI tenancy: the root provider scope. |
| `u:Tenant` | class | Entity | The isolation boundary. Every instance statement belongs to exactly one tenant; nothing is joined across tenants. |
| `u:inScope` | relation |  | Resource to the provider scope (account, subscription, project, compartment) that contains it. |

### Domain 28

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:EmissionFactor` | class | Entity | A versioned factor converting energy to emissions for a grid region and period. |
| `u:EnergyReading` | class | Entity | Measured or estimated energy use with unit, window and data quality. |
| `u:EstimateBoundary` | class | Entity | The stated scope of an estimate (what is included and excluded). |
| `u:dataQuality` | property |  | 'measured', 'estimated' or 'unknown' (datatype property). |
| `u:estimatedWithin` | relation |  | Reading to the boundary under which it was estimated. |

### Domain 29

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:AlternatePath` | class | Entity | A documented alternative way to satisfy a dependency (fallback route, standby). |
| `u:DependencyAssertion` | class | RelationAssertion | A claim that a consumer requires (hard), prefers (soft) or may use (optional) a provider under explicit conditions. A trace alone never produces one. |
| `u:DependencyEvaluation` | class | DerivedConclusion | The evaluated impact state of a service function for a scenario, with the groups and assertions used. |
| `u:DependencyGroup` | class | Entity | A first-class conditional requirement over members with ALL, ANY or K_OF_N semantics, evaluated before service impact is declared. |
| `u:GraphMeasure` | class | DerivedConclusion | A quantity computed from the structure of one recorded snapshot, such as a centrality or a spectral value. It describes the recorded graph; it is not a measurement of a system and not a risk score. |
| `u:evaluatedState` | property |  | Dependency evaluation to the impact state it arrived at. |
| `u:evaluatedUnder` | property |  | Dependency evaluation to the failure scenario it assumed. |
| `u:evaluates` | property |  | Dependency evaluation to the service function it gives a state for. |
| `u:incompatibleAssumption` | property |  | A stated assumption that makes two comparable things non-interchangeable for a workload (datatype property). |
| `u:measureName` | property |  | Name of the computed quantity (datatype property). |
| `u:measureOf` | property |  | Graph measure to the resource it was computed for. Absent for a measure of the whole graph. |
| `u:measureValue` | property |  | Computed value of the quantity (datatype property). |

### Domain 30

| Term | Kind | Parents | Definition |
|---|---|---|---|
| `u:Agent` | class | Entity | A software actor that analyses or proposes. Agents cannot approve their own proposals. |
| `u:Approval` | class | Entity | An independent human authorization bound to a plan digest. |
| `u:CalibratedModel` | class | Entity | A simulation model whose parameters were fitted to a stated dataset, with a calibration state. Distinct from u:Model, which is a trained model asset of the AI domain. |
| `u:Execution` | class | Entity | One attempt to carry out an authorized step. |
| `u:Intent` | class | Entity | A stated objective to be achieved within constraints. |
| `u:OperationType` | class | Entity | A registered kind of typed operation, with its risk class and whether it can be reversed. An execution is one attempt; an operation type is what may be attempted at all. |
| `u:PolicyDecision` | class | Entity | The recorded result of evaluating a proposal against a policy version: allow, await approval or deny. |
| `u:Proposal` | class | Entity | A typed, bounded plan bound to a snapshot, target, expected state version and expiry. |
| `u:Verification` | class | Entity | A post-execution comparison of measured outcome with prediction and SLO. |
| `u:calibrationState` | property |  | One of uncalibrated, calibrated, validated, degraded or unsupported. Only validated, on real data, supports a change outside simulation (datatype property). |
| `u:expiresAt` | property |  | Instant after which a proposal or authorization must be rejected. |
| `u:fittedToOrigin` | property |  | Calibrated model to whether its dataset was synthetic or real. |
| `u:fromReplicas` | property |  | Replica count the plan expects to find. |
| `u:maximumReplicas` | property |  | Upper bound from trusted server policy. |
| `u:maximumStep` | property |  | Largest allowed absolute change in one action. |
| `u:minimumReplicas` | property |  | Lower bound from trusted server policy. |
| `u:operation` | property |  | The typed operation; only 'set_replicas' is defined in this release (datatype property). |
| `u:planDigest` | property |  | Stable digest of the serialized plan that authorizations bind to (datatype property). |
| `u:restsOn` | property |  | Proposal to the calibrated model its prediction came from. Absent when the prediction came from an uncalibrated reference configuration. |
| `u:reversible` | property |  | Whether the operation has a registered compensating operation (datatype property). |
| `u:riskClass` | property |  | One of low, medium or high (datatype property). |
| `u:targetResource` | property |  | The single resource a proposal may change, by opaque resource ID. |
| `u:toReplicas` | property |  | Replica count the plan sets. |

