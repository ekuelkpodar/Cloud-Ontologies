# Runbook — measurements are late or missing

**How it shows.** The Quality page and question 8 ("Which resources lack fresh measurements?") list each metric
series with the time of its last point and its age. A resource with no series at all is reported as unmeasured,
which is different from stale.

**What the system does about it.**
- Policy refuses a proposal with `stale_metrics` when the newest point for the target is older than the tenant's
  `max_metric_age_seconds` (300 s in the demo policy), or when there is no point at all. It is checked again before
  execution, so a proposal approved on fresh data is still refused if the data went stale meanwhile.
- A late point is stored with the time it describes and the time it arrived. Answers "as known at" an earlier time do
  not include it; a diff reports it as a late correction, not as a change in the system.
- A point whose time is far in the future is quarantined; one slightly ahead is accepted with a clock-skew warning.
- Forecasts and simulations use the history that exists; they do not fill gaps with invented points.

**Steps.**
1. Find which series are late and whether one source explains all of them (Quality page, question 8).
2. Fix the sender. When points arrive, nothing needs to be done here; they are placed at the time they describe.
3. If a decision cannot wait: it must wait. There is no override for `stale_metrics`; raising the limit means
   changing the tenant's policy file, which is a reviewed change, not an operational step.
4. After the gap closes, take a new snapshot and run a new experiment; an experiment made on the old data keeps
   pointing at the old snapshot.

In this repository all series are synthetic.
