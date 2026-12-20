"""FOCUS-shaped billing mapper (column names follow the FinOps FOCUS specification as recalled;
provisional until re-verified, see docs/sources.md).

* A charge without a valid ISO 4217 currency is rejected, never defaulted.
* Amounts are kept as decimal strings; different currencies are never summed.
* A charge is attributed to a resource only when its provider resource id resolves through the
  declared kind table within the same tenant, account and region. Everything else stays unallocated.
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation

from ucio.temporal import norm_ts

SOURCE = "fixture.billing"
PACK_VERSION = "focus-1.0.0"
KIND = "focus/Charge"
ALLOWLISTS = {KIND: {"billed_cost", "billing_currency", "charge_period_start", "charge_period_end", "service_name",
                     "charge_category", "allocation"}}
# provider service name -> (native kind, scoped?)  — an explicit table, never a name match on resources
SERVICE_KINDS = {"AmazonRDS": ("AWS::RDS::DBInstance", True), "AmazonElastiCache": ("AWS::ElastiCache::CacheCluster", True),
                 "AmazonSQS": ("AWS::SQS::Queue", True), "AmazonEC2": ("AWS::EC2::Instance", True),
                 "AmazonEKS": ("AWS::EKS::Cluster", True), "AmazonS3": ("AWS::S3::Bucket", False)}
CURRENCY = re.compile(r"^[A-Z]{3}$")


def map_charges(text: str, *, tenant_id: str) -> tuple[list[dict], list[dict], dict]:
    """Return (envelopes, rejected rows as {charge, reason}, stats)."""
    envelopes, rejected = [], []
    stats = {"rows": 0, "attributed": 0, "unallocated": 0}
    for row in csv.DictReader(io.StringIO(text)):
        stats["rows"] += 1
        charge_id = row.get("x_ChargeId") or f"row-{stats['rows']}"
        currency = (row.get("BillingCurrency") or "").strip()
        if not CURRENCY.match(currency):
            rejected.append({"charge": charge_id, "reason": "missing or invalid BillingCurrency"})
            continue
        try:
            cost = Decimal(row["BilledCost"])
        except (InvalidOperation, KeyError, TypeError):
            rejected.append({"charge": charge_id, "reason": "BilledCost is not a decimal"})
            continue
        links = []
        kind = SERVICE_KINDS.get(row.get("ServiceName", ""))
        if kind and row.get("ResourceId"):
            scope = f"{row.get('SubAccountId')}/{row.get('RegionId')}" if kind[1] else "@absent"
            links.append({"predicate": "attributedTo", "target": {"provider": "aws", "native_kind": kind[0],
                                                                  "native_id": row["ResourceId"], "partition": "aws", "scope": scope}})
            stats["attributed"] += 1
        else:
            stats["unallocated"] += 1
        end = norm_ts(row["ChargePeriodEnd"])
        envelopes.append({"schema_version": "1.0.0", "event_id": f"focus:{charge_id}", "tenant_id": tenant_id, "source": SOURCE,
                          "source_scope": f"billing/{row.get('SubAccountId')}", "observed_at": end, "operation": "upsert",
                          "native_kind": KIND, "native_id": charge_id, "identity": {"provider": "billing"},
                          "canonical_class": "Charge",
                          "attributes": {"billed_cost": str(cost), "billing_currency": currency,
                                         "charge_period_start": norm_ts(row["ChargePeriodStart"]), "charge_period_end": end,
                                         "service_name": row.get("ServiceName"), "charge_category": row.get("ChargeCategory"),
                                         "allocation": "resource" if links else "unallocated"},
                          "links": links, "evidence_kind": "observed", "mapping_version": PACK_VERSION})
    return envelopes, rejected, stats
