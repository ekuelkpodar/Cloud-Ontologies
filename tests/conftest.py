from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


# ---------------------------------------------------------------------------- application fixtures
A, B = "demo-freight", "demo-rival"
AWS_SCOPE = "111111111111/us-east-1"


def T(hhmm: str) -> str:
    return f"2026-01-01T{hhmm}:00Z"


class Ids:
    """Resource ids of well-known fixture entities, derived from their identity tuples (never from names)."""

    def __init__(self, tenant: str = A, scope: str = AWS_SCOPE):
        from aci.ingestion.envelope import Ref
        self.tenant, self.scope, self._ref = tenant, scope, Ref

    def cat(self, kind: str, name: str) -> str:
        return self._ref(provider="catalog", native_kind=f"catalog/{kind}", native_id=name).resource_id(self.tenant)

    def aws(self, kind: str, native_id: str) -> str:
        return self._ref(provider="aws", native_kind=kind, native_id=native_id, partition="aws", scope=self.scope).resource_id(self.tenant)

    def k8s(self, kind: str, uid: str) -> str:
        return self._ref(provider="kubernetes", native_kind=kind, native_id=uid,
                         scope="c1a57e00-0000-4000-8000-00000000c001").resource_id(self.tenant)

    @property
    def booking(self): return self.cat("Microservice", "booking-api")
    @property
    def orders(self): return self.aws("AWS::RDS::DBInstance", "db-ORDERS0000000000000000001")
    @property
    def replica_a(self): return self.aws("AWS::RDS::DBInstance", "db-ORDERS0000000000000000002")
    @property
    def replica_b(self): return self.aws("AWS::RDS::DBInstance", "db-ORDERS0000000000000000003")
    @property
    def cache(self): return self.aws("AWS::ElastiCache::CacheCluster", "rate-cache-0001")
    @property
    def queue(self): return self.aws("AWS::SQS::Queue", "confirmations-queue-0001")
    @property
    def bastion(self): return self.aws("AWS::EC2::Instance", "i-00000000000000001")
    @property
    def batch_old(self): return self.aws("AWS::EC2::Instance", "i-00000000000000002")
    @property
    def booking_deploy(self): return self.k8s("apps/v1/Deployment", "00000000-0000-4000-8000-000000000300")


@pytest.fixture()
def loader():
    """Fresh in-memory store with a fixture loader (nothing ingested yet)."""
    from aci.ingestion.loader import FixtureLoader
    from aci.store.db import open_database
    return FixtureLoader(open_database())


@pytest.fixture(scope="session")
def demo():
    """The whole demo fixture set, loaded once. Tests using it must not write."""
    from aci.ingestion.loader import FixtureLoader
    from aci.store.db import open_database
    fl = FixtureLoader(open_database())
    fl.result = fl.run()
    return fl


@pytest.fixture(scope="session")
def ids():
    return Ids()


def auth(token: str = "demo-freight-analyst") -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def api():
    """API over its own fully loaded in-memory store (session-scoped: tests may add proposals, not change inventory)."""
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    return TestClient(create_app(load_demo=True))
