"""Run by scripts/defense-crosscheck.sh inside a throwaway environment that holds a COPY of the sibling
Autonomous-Cyber-Defense checkout. Feeds this platform's export to that repository's own reader
(`packages.aigov.integrations.read`, the function behind its validate-only endpoint) and reports what it accepted.
The reader is a pure function: no database, no network, nothing stored."""
import json
import sys

from packages.aigov import integrations  # the sibling's module, from the copied checkout on sys.path
from packages.aigov.service import AiError

doc = json.load(open(sys.argv[1], encoding="utf-8"))
checks = []
for page in doc["pages"]:
    result = integrations.read(page, doc["tenant_ref"])
    ok = result["received"] == len(page["records"]) and not result["rejected"] and len(result["accepted"]) == result["received"] and result["stored"] == 0
    checks.append((f"page of {result['received']} records accepted whole by {integrations.INTEGRATIONS_VERSION}", ok,
                   json.dumps(result["rejected"][:3])))


def refused(document, tenant, code):
    try:
        integrations.read(document, tenant)
    except AiError as exc:
        return code in repr(exc) or code in str(getattr(exc, "code", "")) or code in str(exc.args)
    return False


first = doc["pages"][0]
checks.append(("a document naming another tenant is refused whole", refused(first, "someone-else", "tenant_mismatch"), ""))
checks.append(("an unknown envelope field is refused", refused({**first, "extra": 1}, doc["tenant_ref"], "invalid_envelope"), ""))
bad = {**first, "records": [{**first["records"][0], "display_name": "x"}]}
result = integrations.read(bad, doc["tenant_ref"])
checks.append(("a record with an extra field is rejected, not accepted", len(result["rejected"]) == 1 and not result["accepted"], ""))
for name, ok, detail in checks:
    print(f"{'ok  ' if ok else 'FAIL'}  {name}{'  ' + detail if detail and not ok else ''}")
sys.exit(0 if all(ok for _, ok, _ in checks) else 1)
