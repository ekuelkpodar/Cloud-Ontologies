"""Remote graph projection: the same currently-believed assertion rows as the in-process read model, kept in a
graph database through the transactional outbox.

The consumer has its own checkpoint and speaks to a *sink* in three typed operations, so its logic (ordering, lag,
idempotent refresh of whole claim slots, rebuild, verify) is tested offline against `MemorySink`. `Neo4jHttpSink`
translates the operations to Cypher over Neo4j's HTTP transaction endpoint; it accepts loopback URLs only and is
verified by the opt-in `scripts/compose-smoke.sh neo4j`, never by the default suite.

What is sent: opaque resource ids, class, provider, and the assertion columns of the read model. Native provider
ids, attribute values and evidence payloads are never sent. Every node and relationship carries `tenant_id`, and a
relationship is only ever created between two nodes of the same tenant.
"""

from __future__ import annotations

import base64
import hashlib
import json
import urllib.error
import urllib.request
from typing import Protocol
from urllib.parse import urlparse

from ..store.db import Database

COLS = ("tenant_id", "row_id", "claim_key", "assertion_id", "kind", "subject_id", "predicate", "object_id", "valid_from", "valid_to",
        "evidence_kind", "source")
_SELECT = ", ".join(COLS)
BATCH = 500


class SinkUnavailable(RuntimeError):
    """The remote store could not be reached or refused a statement. The checkpoint is not advanced."""


class Sink(Protocol):
    def clear(self) -> None: ...
    def upsert_resources(self, rows: list[dict]) -> None: ...
    def replace_claims(self, tenant_id: str, claim_keys: list[str], rows: list[dict]) -> None: ...
    def assertion_rows(self) -> list[dict]: ...
    def cross_tenant_links(self) -> int: ...


def digest(rows: list[dict]) -> str:
    h = hashlib.sha256()
    for row in sorted(rows, key=lambda r: (r["tenant_id"], r["row_id"])):
        h.update(json.dumps({c: row.get(c) for c in COLS}, sort_keys=True).encode())
    return h.hexdigest()


class MemorySink:
    """Reference sink used by the default test suite. Holds exactly what a graph database would hold."""

    def __init__(self) -> None:
        self.resources: dict[tuple[str, str], dict] = {}
        self.assertions: dict[tuple[str, int], dict] = {}
        self.fail_next = False

    def _check(self) -> None:
        if self.fail_next:
            self.fail_next = False
            raise SinkUnavailable("injected failure")

    def clear(self) -> None:
        self._check()
        self.resources.clear()
        self.assertions.clear()

    def upsert_resources(self, rows: list[dict]) -> None:
        self._check()
        for row in rows:
            self.resources[(row["tenant_id"], row["id"])] = dict(row)

    def replace_claims(self, tenant_id: str, claim_keys: list[str], rows: list[dict]) -> None:
        self._check()
        keys = set(claim_keys)
        self.assertions = {k: v for k, v in self.assertions.items() if not (v["tenant_id"] == tenant_id and v["claim_key"] in keys)}
        for row in rows:
            if row["tenant_id"] != tenant_id:
                raise ValueError("a claim batch holds one tenant only")
            self.assertions[(tenant_id, row["row_id"])] = dict(row)

    def assertion_rows(self) -> list[dict]:
        return list(self.assertions.values())

    def cross_tenant_links(self) -> int:
        return 0   # links are implied by (tenant_id, subject_id/object_id) of one row, so they cannot cross tenants here


class Neo4jHttpSink:
    """Cypher over `POST {url}/db/{database}/tx/commit`. One call is one transaction. Loopback only.

    Labels and relationship types are fixed words; every value travels as a parameter, so no stored text is ever
    part of a statement. Credentials, if the server needs them, are passed in by the caller and never stored."""

    def __init__(self, url: str = "http://127.0.0.1:7474", *, database: str = "neo4j", user: str | None = None,
                 password: str | None = None, timeout: float = 30.0):
        parsed = urlparse(url)
        if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("the Neo4j sink only talks to a loopback http address")
        if not database.isalnum():
            raise ValueError("the database name must be alphanumeric")
        self.endpoint, self.timeout = f"{url.rstrip('/')}/db/{database}/tx/commit", timeout
        self._auth = None if user is None else "Basic " + base64.b64encode(f"{user}:{password or ''}".encode()).decode()

    def _run(self, statements: list[tuple[str, dict]]) -> list[list[dict]]:
        body = json.dumps({"statements": [{"statement": s, "parameters": p} for s, p in statements]}).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._auth:
            headers["Authorization"] = self._auth
        request = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:   # noqa: S310 — loopback only, checked above
                doc = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise SinkUnavailable(f"graph store unreachable or unreadable ({type(exc).__name__})") from exc
        if doc.get("errors"):
            raise SinkUnavailable(f"graph store refused a statement ({doc['errors'][0].get('code', 'unknown')})")
        return [[dict(zip(result["columns"], item["row"], strict=True)) for item in result["data"]] for result in doc.get("results", [])]

    def prepare(self) -> None:
        """Uniqueness of (tenant_id, id) and (tenant_id, row_id); also gives MERGE and MATCH an index."""
        self._run([("CREATE CONSTRAINT aci_resource IF NOT EXISTS FOR (r:Resource) REQUIRE (r.tenant_id, r.id) IS UNIQUE", {})])
        self._run([("CREATE CONSTRAINT aci_assertion IF NOT EXISTS FOR (a:Assertion) REQUIRE (a.tenant_id, a.row_id) IS UNIQUE", {})])
        self._run([("CREATE INDEX aci_assertion_claim IF NOT EXISTS FOR (a:Assertion) ON (a.tenant_id, a.claim_key)", {})])

    def clear(self) -> None:
        self._run([("MATCH (n) WHERE n:Resource OR n:Assertion DETACH DELETE n", {})])

    def upsert_resources(self, rows: list[dict]) -> None:
        self._run([("UNWIND $rows AS row MERGE (r:Resource {tenant_id: row.tenant_id, id: row.id}) "
                    "SET r.class = row.class, r.provider = row.provider", {"rows": rows})])

    def replace_claims(self, tenant_id: str, claim_keys: list[str], rows: list[dict]) -> None:
        if any(row["tenant_id"] != tenant_id for row in rows):
            raise ValueError("a claim batch holds one tenant only")
        self._run([
            ("MATCH (a:Assertion {tenant_id: $tenant}) WHERE a.claim_key IN $keys DETACH DELETE a", {"tenant": tenant_id, "keys": claim_keys}),
            ("UNWIND $rows AS row CREATE (a:Assertion) SET a = row "
             "WITH a, row MATCH (s:Resource {tenant_id: $tenant, id: row.subject_id}) CREATE (s)-[:ASSERTS {tenant_id: $tenant}]->(a) "
             "WITH a, row MATCH (o:Resource {tenant_id: $tenant, id: row.object_id}) CREATE (a)-[:ABOUT {tenant_id: $tenant}]->(o)",
             {"tenant": tenant_id, "rows": rows}),
        ])

    def assertion_rows(self) -> list[dict]:
        returns = ", ".join(f"a.{c} AS {c}" for c in COLS)
        return self._run([(f"MATCH (a:Assertion) RETURN {returns}", {})])[0]

    def cross_tenant_links(self) -> int:
        return self._run([("MATCH (x)-[r]->(y) WHERE x.tenant_id <> y.tenant_id OR r.tenant_id <> x.tenant_id RETURN count(r) AS n", {})])[0][0]["n"]


class RemoteProjector:
    """Outbox consumer for one remote sink. Mirrors `Projector`: ordered, checkpointed, safe to re-run."""

    def __init__(self, db: Database, clock, sink: Sink, name: str = "neo4j"):
        self.db, self.clock, self.sink, self.name = db, clock, sink, name

    def checkpoint(self) -> int:
        return self.db.scalar("SELECT last_outbox_seq FROM projection_checkpoints WHERE projection = ?", (self.name,)) or 0

    def _set_checkpoint(self, seq: int) -> None:
        with self.db.transaction():
            self.db.execute("DELETE FROM projection_checkpoints WHERE projection = ?", (self.name,))
            self.db.insert("projection_checkpoints", {"projection": self.name, "last_outbox_seq": seq, "updated_at": self.clock.now()})

    def lag(self) -> dict:
        at = self.checkpoint()
        return {"projection": self.name, "checkpoint": at, "head": self.db.scalar("SELECT MAX(seq) FROM outbox") or 0,
                "pending": self.db.scalar("SELECT COUNT(*) FROM outbox WHERE seq > ?", (at,))}

    def _resources(self, tenant_id: str | None = None) -> list[dict]:
        where, params = ("WHERE tenant_id = ?", (tenant_id,)) if tenant_id else ("", ())
        return self.db.query(f"SELECT tenant_id, resource_id AS id, canonical_class AS class, provider FROM resources {where} "
                             "ORDER BY tenant_id, resource_id", params)

    def _send_claims(self, tenant_id: str, keys: list[str]) -> None:
        for i in range(0, len(keys), BATCH):
            part = keys[i:i + BATCH]
            marks = ", ".join("?" for _ in part)
            rows = self.db.query(f"SELECT {_SELECT} FROM assertions WHERE tenant_id = ? AND recorded_to IS NULL AND claim_key IN ({marks}) "
                                 "ORDER BY row_id", (tenant_id, *part))
            self.sink.replace_claims(tenant_id, part, rows)

    def run(self, batch: int = BATCH) -> int:
        """Apply pending outbox rows in order. The checkpoint moves only after the sink accepted a batch, so a failed
        batch is sent again; sending a batch twice leaves the same result."""
        done = 0
        while True:
            rows = self.db.query("SELECT seq, tenant_id, payload FROM outbox WHERE seq > ? ORDER BY seq LIMIT ?", (self.checkpoint(), batch))
            if not rows:
                return done
            by_tenant: dict[str, list[str]] = {}
            for row in rows:
                keys = by_tenant.setdefault(row["tenant_id"], [])
                keys.extend(k for k in json.loads(row["payload"]).get("claim_keys", []) if k not in keys)
            for tenant_id, keys in sorted(by_tenant.items()):
                resources = self._resources(tenant_id)
                for i in range(0, len(resources), BATCH):
                    self.sink.upsert_resources(resources[i:i + BATCH])
                self._send_claims(tenant_id, keys)
            self._set_checkpoint(rows[-1]["seq"])
            done += len(rows)

    def rebuild(self) -> dict:
        """Empty the sink and fill it from the assertion store alone."""
        head = self.db.scalar("SELECT MAX(seq) FROM outbox") or 0
        self.sink.clear()
        resources = self._resources()
        for i in range(0, len(resources), BATCH):
            self.sink.upsert_resources(resources[i:i + BATCH])
        for tenant in sorted({r["tenant_id"] for r in resources}):
            keys = [r["claim_key"] for r in self.db.query(
                "SELECT DISTINCT claim_key FROM assertions WHERE tenant_id = ? AND recorded_to IS NULL ORDER BY claim_key", (tenant,))]
            self._send_claims(tenant, keys)
        self._set_checkpoint(head)
        return self.verify()

    def verify(self) -> dict:
        expected = digest(self.db.query(f"SELECT {_SELECT} FROM assertions WHERE recorded_to IS NULL"))
        remote = self.sink.assertion_rows()
        pending = self.lag()["pending"]
        crossing = self.sink.cross_tenant_links()
        return {"projection": self.name, "consistent": digest(remote) == expected and pending == 0 and crossing == 0,
                "rows": len(remote), "pending": pending, "cross_tenant_links": crossing, "expected_digest": expected,
                "remote_digest": digest(remote)}
