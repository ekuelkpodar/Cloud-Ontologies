"""Test helper for merge.test.cjs: record one identity merge in the test server's own throwaway SQLite store.
The public API has no way to record identity decisions (they are a steward action), so the browser test writes
the decision through the same pipeline call the integration tests use. Prints the two record ids as JSON."""
import json
import sys
from pathlib import Path

from aci.ingestion.envelope import Ref
from aci.ingestion.loader import FixtureLoader
from aci.ingestion.pipeline import IngestContext
from aci.store.db import open_database


TENANT, SCOPE = "demo-freight", "111111111111/us-east-1"


def rid(native_id: str) -> str:
    return Ref(provider="aws", native_kind="AWS::RDS::DBInstance", native_id=native_id, partition="aws", scope=SCOPE).resource_id(TENANT)


db = open_database(f"sqlite:///{Path(sys.argv[1]) / 'ucio.sqlite'}")
loader = FixtureLoader(db)
loader.clock.set("2026-01-01T10:39:00Z")          # recorded before the server's fixed "now" (10:40), so the default view knows it
survivor, absorbed = rid("db-ORDERS0000000000000000002"), rid("db-ORDERS0000000000000000003")
loader.pipeline.record_identity_decision(IngestContext(TENANT, "steward"), decision="merge", subject_id=survivor, other_id=absorbed,
                                         rationale="browser test: same instance reported twice", valid_from="2026-01-01T10:00:00Z")
db.close()
print(json.dumps({"survivor": survivor, "absorbed": absorbed}))
