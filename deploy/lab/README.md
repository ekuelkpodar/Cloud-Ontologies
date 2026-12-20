# Local lab manifests — implemented but unverified, never applied

These manifests describe the *only* place a future `approved-lab` / `bounded-lab` mode could act: a disposable
`kind` cluster on a developer machine, namespace `ucio-lab`, one synthetic deployment.

**Status: implemented but unverified.** They were written from the specification and have not been applied to any
cluster. The service refuses both lab modes today (`packages/aci/governance/service.py`), there is no Kubernetes
executor in the code base, and nothing in this repository reads a kubeconfig.

Before anyone enables a lab mode, all of the following must exist and be tested (none does yet):

1. an executor that pins the expected cluster UID, namespace and deployment UID and refuses anything else;
2. the `ucio-lab-scaler` role below as the only credential, scoped to `deployments/scale` on one named deployment;
3. the pre-mutation check sequence of `docs/runbooks/governed-change.md` running against live reads;
4. a written authorization from the owner of the machine. This brief authorizes no cluster at all.

Files: `kind-config.yaml` (single node, API server on loopback), `namespace.yaml`, `networkpolicy.yaml`
(default deny in and out), `rbac.yaml`, `booking-api.yaml` (a pause container standing in for the workload).
