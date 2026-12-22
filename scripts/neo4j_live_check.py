#!/usr/bin/env python3
"""Run by `scripts/compose-smoke.sh neo4j` against the throwaway compose Neo4j service on loopback. Loads the synthetic demo into an
in-memory store, projects it through the outbox, and checks the remote copy row for row."""
from __future__ import annotations

import sys

from aci.graph import remote
from aci.ingestion.loader import FixtureLoader
from aci.store.db import open_database


def main(url: str) -> int:
    loader = FixtureLoader(open_database(":memory:"))
    sink = remote.Neo4jHttpSink(url)
    sink.prepare()
    sink.clear()
    projector = remote.RemoteProjector(loader.db, loader.clock, sink)
    checks: list[tuple[str, bool, str]] = []

    loader.run(packs=["inventory"])
    projector.run()
    partial = projector.verify()
    checks.append(("inventory pack projected through the outbox", partial["consistent"], f"{partial['rows']} rows"))

    loader.run()                                    # the remaining packs, including the late owner correction
    behind = projector.verify()
    checks.append(("the copy reports that it is behind", not behind["consistent"] and behind["pending"] > 0, f"{behind['pending']} pending"))
    projector.run()
    full = projector.verify()
    believed = loader.db.scalar("SELECT COUNT(*) FROM assertions WHERE recorded_to IS NULL")
    checks.append(("caught up; row for row equal to the believed assertions", full["consistent"] and full["rows"] == believed, f"{full['rows']} rows"))
    checks.append(("no relationship joins two tenants", full["cross_tenant_links"] == 0, str(full["cross_tenant_links"])))

    projector._set_checkpoint(0)
    projector.run()
    again = projector.verify()
    checks.append(("replaying the whole outbox changes nothing", again["remote_digest"] == full["remote_digest"] and again["rows"] == full["rows"], ""))

    sink._run([("MATCH (a:Assertion {predicate: 'dependsOn'}) DETACH DELETE a", {})])
    checks.append(("a damaged copy is detected", not projector.verify()["consistent"], ""))
    rebuilt = projector.rebuild()
    checks.append(("rebuild from the store restores it", rebuilt["consistent"] and rebuilt["remote_digest"] == full["remote_digest"], ""))

    nodes = sink._run([("MATCH (r:Resource) RETURN r.tenant_id AS tenant, count(r) AS n ORDER BY tenant", {})])[0]
    local = loader.db.query("SELECT tenant_id AS tenant, COUNT(*) AS n FROM resources GROUP BY tenant_id ORDER BY tenant_id")
    checks.append(("resource nodes per tenant match the store", nodes == local, str(nodes)))
    hops = sink._run([("MATCH (s:Resource {tenant_id: $t})-[:ASSERTS]->(a:Assertion {predicate: 'dependsOn'})-[:ABOUT]->(o:Resource) "
                       "RETURN count(a) AS n, count(CASE WHEN o.tenant_id <> $t THEN 1 END) AS foreign", {"t": "demo-freight"})])[0][0]
    want = loader.db.scalar("SELECT COUNT(*) FROM assertions WHERE tenant_id = 'demo-freight' AND predicate = 'dependsOn' "
                            "AND recorded_to IS NULL AND object_id IS NOT NULL")
    checks.append(("a dependency traversal in Cypher finds the same edges, none foreign", hops == {"n": want, "foreign": 0}, str(hops)))
    props = sink._run([("MATCH (n) UNWIND keys(n) AS k RETURN collect(DISTINCT k) AS keys", {})])[0][0]["keys"]
    allowed = set(remote.COLS) | {"id", "class", "provider"}
    checks.append(("only the documented properties were sent", set(props) <= allowed, ", ".join(sorted(set(props) - allowed))))
    sink.clear()

    for name, ok, detail in checks:
        print(f"{'ok  ' if ok else 'FAIL'}  {name}{'  (' + detail + ')' if detail else ''}")
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:7474"))
