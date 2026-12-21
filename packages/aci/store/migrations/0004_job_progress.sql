-- Progress of a running job: JSON {"done": n, "total": m, "unit": "..."}; NULL when the job kind reports none.
ALTER TABLE experiments ADD COLUMN progress TEXT;
