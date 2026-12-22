# Runbook — the model no longer matches the system

**State of the implementation.** The simulator and the forecasters have **never been calibrated against a real
system**: every parameter is a synthetic laboratory assumption and every result says so (`calibration status`,
"synthetic simulation output (not a measurement)"). There is no drift monitor. What exists are the checks below.

**Signals available today.**
- `aci forecast --evaluate` scores each forecaster on the stored history with a rolling origin. A forecaster that
  does worse than "repeat the last value" is not worth using; the report says which.
- A simulation result reports `outside_calibrated_range` when the demand or configuration it was asked about lies
  outside the range the parameters were written for. Such a result is an extrapolation.
- After a governed change, verification compares what was observed in the (simulated) environment with what was
  expected, and rolls back or halts when it does not hold. A run of failed verifications is the strongest sign that
  the model is wrong.
- The Quality page shows metric freshness; a model fed stale history drifts without any change in the system.

**Steps when predictions stop matching.**
1. Stop relying on it: set the mode to `advise` (`PUT /v1/governance {"mode": "advise"}`), or the kill switch if a
   change is in flight. Both are recorded in the audit trail with the previous value.
2. Check the inputs first: freshness, late corrections (question 7), ingestion failures.
3. Re-run `aci forecast --evaluate` and one seeded simulation (`aci simulate`), and compare with earlier reports in
   `docs/test-results.md` and the stored experiments. The same seed and configuration must give the same digest; if
   the digest is the same and the system behaves differently, the system changed, not the code.
4. Record what was found. Changing a model parameter is a code change with a review, and it changes every digest.

Not provided: automatic recalibration, an alert on forecast error, and any comparison with a real system.
