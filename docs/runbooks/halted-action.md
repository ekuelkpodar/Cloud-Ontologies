# Runbook — a proposal is `halted`

**Meaning.** Verification failed, and the automatic rollback was *not* applied because the target changed again
after our step (another deployment or controller touched it). Forcing the rollback would overwrite someone else's
change, so the service stops and asks for a person.

**What the system has already done.** Recorded the failed verification, the conflicting version and the reason in the
audit history. It has made no further change and will make none for this proposal.

**Steps.**

1. Read the decision: `aci explain decision <proposal id>` or `GET /v1/decisions/{id}`. Note `expected_version`,
   the version found, and `last_change_id` of the target.
2. Inspect the target: `GET /v1/governance` lists simulated targets with replicas, version and controllers.
3. Decide with the owner of the later change whether the current replica count should stand.
4. If a change is still wanted, take a **new** snapshot, run a new experiment and create a **new** proposal from the
   current state. The halted proposal cannot be resumed past the conflict; `resume` only continues steps that are
   still safe and re-runs every check first.
5. If the target is owned by another controller, stop: policy denies proposals on targets we do not own.
6. If anything looks wrong, set the kill switch (`PUT /v1/governance {"kill_switch": true}`); every later step is denied.

**Do not** edit `sim_targets` by hand, reuse an old approval, or lower the verification threshold to get a pass.

In this repository all of this concerns isolated synthetic rows. Nothing real is running.
