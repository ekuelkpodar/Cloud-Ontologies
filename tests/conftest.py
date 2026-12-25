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


@pytest.fixture(scope="session", autouse=True)
def every_success_response_matches_its_declared_schema():
    """Check each successful JSON response any test receives against the schema the OpenAPI document declares for that
    operation. A response that breaks its declaration fails the test that made the request."""
    import re

    import jsonschema
    from starlette.testclient import TestClient

    from aci.contracts import openapi_document
    from tests.schema_seen import VALIDATED_OPERATIONS
    doc = openapi_document()
    declared = {}
    for path, operations in doc["paths"].items():
        for method, operation in operations.items():
            for code, response in operation["responses"].items():
                schema = response.get("content", {}).get("application/json", {}).get("schema")
                if code.startswith("2") and schema:
                    pattern = re.compile("^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(path)) + "$")
                    declared[(method, path, int(code))] = (pattern, jsonschema.Draft202012Validator({**schema, "components": doc["components"]}))
    original = TestClient.request

    def request(self, method, url, **kwargs):
        response = original(self, method, url, **kwargs)
        if 200 <= response.status_code < 300 and response.headers.get("content-type", "").startswith("application/json"):
            verb, path, code = method.lower(), str(url).split("?")[0], response.status_code
            hit = (verb, path, code) if (verb, path, code) in declared else next(
                (key for key, (pattern, _) in declared.items() if key[0] == verb and key[2] == code and "{" in key[1] and pattern.match(path)), None)
            if hit:
                declared[hit][1].validate(response.json())
                VALIDATED_OPERATIONS.add(hit)
        return response

    TestClient.request = request
    yield
    TestClient.request = original
