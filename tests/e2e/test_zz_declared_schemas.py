"""Runs last in this directory: every success schema the OpenAPI document declares was checked against a real response."""
from pathlib import Path

import pytest

from tests.schema_seen import VALIDATED_OPERATIONS


def test_every_declared_success_schema_was_checked_against_a_real_response(request):
    here = Path(__file__).parent
    ran = {Path(str(item.fspath)).name for item in request.session.items}
    if request.config.option.keyword or not {p.name for p in here.glob("test_api_*.py")} <= ran:
        pytest.skip("needs the whole API test directory in one run")
    from aci.api.responses import ALSO, SUCCESS
    from aci.contracts import openapi_document
    doc = openapi_document()
    declared = {(method, path, int(code)) for path, operations in doc["paths"].items() for method, operation in operations.items()
                for code, response in operation["responses"].items()
                if code.startswith("2") and response.get("content", {}).get("application/json", {}).get("schema")}
    assert len(declared) == len(SUCCESS) + len(ALSO)
    # The 202 of CQ15 depends on timing (a fast machine answers 200 at once), so it may legitimately go unseen.
    unseen = declared - VALIDATED_OPERATIONS - {(m, p, int(c)) for m, p, c in ALSO}
    assert not unseen, f"declared but never exercised by a test: {sorted(unseen)}"
