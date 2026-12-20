"""Bulk metric storage. Metrics stay outside the semantic graph; the graph only links a series
to its subject. Every series has a unit; a point without a timestamp or a series without a unit is refused."""

from __future__ import annotations

from ucio.identity import opaque_id
from ucio.temporal import add_seconds, norm_ts, parse_ts

from .db import Database


def put_series(db: Database, *, tenant_id: str, resource_id: str, name: str, unit: str, source: str, origin: str,
               points: list[tuple[str, float | None]], received_at: str) -> str:
    if not unit:
        raise ValueError("a metric series needs a unit")
    series_id = opaque_id("m", tenant_id, resource_id, name, source)
    with db.transaction():
        if db.one("SELECT 1 AS x FROM metric_series WHERE tenant_id = ? AND series_id = ?", (tenant_id, series_id)) is None:
            db.insert("metric_series", {"series_id": series_id, "tenant_id": tenant_id, "resource_id": resource_id, "name": name,
                                        "unit": unit, "origin": origin, "source": source})
        known = {r["ts"] for r in db.query("SELECT ts FROM metric_points WHERE tenant_id = ? AND series_id = ?", (tenant_id, series_id))}
        for ts, value in points:
            ts = norm_ts(ts)
            if ts in known:  # replay-safe
                continue
            known.add(ts)
            db.insert("metric_points", {"tenant_id": tenant_id, "series_id": series_id, "ts": ts, "value": value,
                                        "received_at": received_at})
    return series_id


def list_series(db: Database, tenant_id: str, resource_id: str | None = None) -> list[dict]:
    sql, params = "SELECT * FROM metric_series WHERE tenant_id = ?", [tenant_id]
    if resource_id:
        sql += " AND resource_id = ?"
        params.append(resource_id)
    return db.query(sql + " ORDER BY name, series_id", params)


def points(db: Database, tenant_id: str, series_id: str, start: str | None = None, end: str | None = None) -> list[dict]:
    sql, params = "SELECT ts, value FROM metric_points WHERE tenant_id = ? AND series_id = ?", [tenant_id, series_id]
    if start:
        sql += " AND ts >= ?"
        params.append(norm_ts(start))
    if end:
        sql += " AND ts < ?"
        params.append(norm_ts(end))
    return db.query(sql + " ORDER BY ts", params)


def freshness(db: Database, tenant_id: str, now: str, stale_after_seconds: float = 300.0) -> list[dict]:
    """Age of the newest point per series. `stale` blocks decisions that need the series."""
    out = []
    for s in list_series(db, tenant_id):
        last = db.scalar("SELECT MAX(ts) FROM metric_points WHERE tenant_id = ? AND series_id = ?", (tenant_id, s["series_id"]))
        age = None if last is None else (parse_ts(now) - parse_ts(last)).total_seconds()
        out.append({**s, "last_point_at": last, "age_seconds": age, "stale": age is None or age > stale_after_seconds})
    return out


def load_metrics_doc(db: Database, doc: dict, *, tenant_id: str, received_at: str, resolve) -> dict:
    """Load a fixtures/traces/metrics.json document. `resolve(ref) -> resource_id`."""
    epoch, loaded = norm_ts(doc["epoch"]), 0
    for s in doc["series"]:
        pts = [(add_seconds(epoch, t), v) for t, v in s["points"]]
        put_series(db, tenant_id=tenant_id, resource_id=resolve(s["subject"]), name=s["name"], unit=s["unit"],
                   source="fixture.metrics", origin="synthetic", points=pts, received_at=received_at)
        loaded += len(pts)
    return {"series": len(doc["series"]), "points": loaded}
