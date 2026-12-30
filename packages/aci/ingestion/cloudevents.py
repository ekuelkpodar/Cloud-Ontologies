"""CloudEvents 1.0 (structured mode, JSON format) as a wrapper around the ingestion envelope.

Only one event type is accepted: this platform's own envelope. An event of any other type is refused, because a
payload that merely looks similar is not a contract. The event's `data` is the envelope; `source` and `id` are the
envelope's source and event id, so the specification's duplicate rule (same source and id) is the log's own.

Checked against the specification text, version 1.0.2 (see docs/sources.md). Not built: binary content mode
(attributes in HTTP headers), `data_base64`, and any protocol binding other than this HTTP route.
"""

from __future__ import annotations

import re

from .bus import CLASSES, Refused

SPEC_VERSION = "1.0"
EVENT_TYPE = "org.ucio.ingestion.envelope.v1"
MEDIA_TYPE, BATCH_MEDIA_TYPE = "application/cloudevents+json", "application/cloudevents-batch+json"
MAX_BATCH = 500
_NAME = re.compile(r"^[a-z0-9]+$")                      # attribute names: lower-case letters and digits only
_KNOWN = {"id", "source", "specversion", "type", "datacontenttype", "dataschema", "subject", "time", "data", "data_base64"}
_JSON_TYPE = re.compile(r"^[a-z0-9.+-]+/(?:json|[a-z0-9.+-]+\+json)(?:\s*;.*)?$", re.I)


def unwrap(event, tenant_id: str) -> tuple[dict, str]:
    """(envelope, classification) for one event, or Refused. The tenant is the caller's; an event cannot choose it."""
    if not isinstance(event, dict):
        raise Refused("an event is a JSON object")
    bad_names = sorted(k for k in event if not isinstance(k, str) or (k not in _KNOWN and not _NAME.match(k)))
    if bad_names:
        raise Refused(f"attribute names are lower-case letters and digits: {bad_names[:3]}")
    for name in ("id", "source", "specversion", "type"):
        if not isinstance(event.get(name), str) or not event[name]:
            raise Refused(f"the required attribute {name} is a non-empty string")
    if event["specversion"] != SPEC_VERSION:
        raise Refused(f"specversion {SPEC_VERSION} is the only one accepted")
    if event["type"] != EVENT_TYPE:
        raise Refused(f"the only event type accepted is {EVENT_TYPE}")
    if "data_base64" in event:
        raise Refused("binary data is not accepted; the envelope is JSON in data")
    content = event.get("datacontenttype", "application/json")
    if not isinstance(content, str) or not _JSON_TYPE.match(content):
        raise Refused("datacontenttype is a JSON media type, or absent")
    for name in ("subject", "dataschema", "time"):
        if name in event and (not isinstance(event[name], str) or not event[name]):
            raise Refused(f"{name}, when present, is a non-empty string")
    data = event.get("data")
    if not isinstance(data, dict):
        raise Refused("data is the ingestion envelope, a JSON object")
    for field, attribute in (("event_id", "id"), ("source", "source")):
        if field in data and data[field] != event[attribute]:
            raise Refused(f"the envelope's {field} and the event's {attribute} differ")
    if "tenant_id" in data and data["tenant_id"] != tenant_id:
        raise Refused("the envelope names another tenant")
    classification = event.get("classification", "inventory")           # an extension attribute of this platform
    if classification not in CLASSES:
        raise Refused(f"the classification extension is one of {list(CLASSES)}")
    return data | {"event_id": event["id"], "source": event["source"], "tenant_id": tenant_id}, classification


def events_of(body) -> list:
    """A single event or a batch (a JSON array of events). An empty batch is valid and carries nothing."""
    events = body if isinstance(body, list) else [body]
    if len(events) > MAX_BATCH:
        raise Refused(f"a batch holds at most {MAX_BATCH} events")
    return events
