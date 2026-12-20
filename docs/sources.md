# Sources

No web page was fetched while building the vocabulary or mappings: the build workspace was used offline apart from
package installs and read-only clones of the sibling repositories. **Provider type strings and API shapes follow the
public documentation as recalled and are marked `provisional` in each mapping pack. Re-verify against the live
documentation before any real use.**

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
