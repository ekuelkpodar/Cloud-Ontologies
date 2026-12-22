#!/usr/bin/env bash
# Optional: check that the decision vocabulary the AEGIS adapter interprets is what the sibling AEGIS-T2A gateway
# policy really emits.
#
#   AEGIS_SRC=/path/to/AEGIS-T2A scripts/aegis-crosscheck.sh
#
# Evaluates a COPY of that repository's gateway policy with this project's pinned OPA binary (`make opa`), offline,
# for four intents, and feeds each answer to AegisAdapter.interpret. No AEGIS service is started or contacted, your
# checkout is not modified, and nothing is dispatched. This checks the decision contract only: it does not show that
# AEGIS would accept a proposal from this platform (its API takes natural-language intents, not typed actions).
set -euo pipefail
: "${AEGIS_SRC:?set AEGIS_SRC to a local checkout of AEGIS-T2A}"
root="$(cd "$(dirname "$0")/.." && pwd)"
opa="$root/.tools/opa"; [ -x "$opa" ] || { echo "OPA binary missing: run make opa"; exit 3; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
cp "$AEGIS_SRC/src/governance/policy/opa/gateway.rego" "$work/gateway.rego"
echo "sibling commit: $(git -C "$AEGIS_SRC" rev-parse HEAD 2>/dev/null || echo unknown)"
"$root/.venv/bin/python" - "$opa" "$work" <<'PY'
import json, subprocess, sys
from aci.governance.policy import AegisAdapter
opa, work = sys.argv[1], sys.argv[2]
adapter = AegisAdapter()
def intent(**kw):
    base = {"risk_level": "low", "sensitivity": "internal", "side_effect": False, "action_type": "scale", "budget": {"currency": "USD", "limit": 10, "spent": 0},
            "approval_required": False, "confidence": 0.9, "required_capabilities": []}
    return {"intent": base | kw, "context": {"environment": "lab", "user_id": "u", "user_roles": ["operator"]}}
cases = [("low-risk read", intent(), "ALLOW", "pending_independent_verification"),
         ("medium risk with side effect", intent(risk_level="medium", side_effect=True), "AWAIT_APPROVAL", "pending_independent_verification"),
         ("over the cost threshold", intent(budget={"currency": "USD", "limit": 5000, "spent": 0}), "DENY", "denied"),
         ("malformed intent", {"intent": {"risk_level": "nonsense"}, "context": {}}, "DENY", "denied")]
ok_all = True
for name, doc, want_decision, want_status in cases:
    path = f"{work}/input.json"
    json.dump(doc, open(path, "w"))
    out = subprocess.run([opa, "eval", "--format", "json", "-d", f"{work}/gateway.rego", "-i", path, "data.aegis.gateway.decision"],
                         capture_output=True, text=True, check=True)
    answer = json.loads(out.stdout)["result"][0]["expressions"][0]["value"]
    local = adapter.interpret(answer)
    shape = {"decision", "reason", "policy_id", "rule_id"} <= set(answer)
    ok = answer["decision"] == want_decision and local["status"] == want_status and local["dispatch"] is False and shape
    ok_all &= ok
    print(f"{'ok  ' if ok else 'FAIL'}  {name}: policy says {answer['decision']} ({answer.get('rule_id')}); adapter → {local['status']}, dispatch={local['dispatch']}")
for label, garbage in (("no answer", None), ("unknown decision word", {"decision": "MAYBE"}), ("empty object", {})):
    local = adapter.interpret(garbage)
    ok = local == {"status": "denied", "dispatch": False, "reason": "missing or malformed AEGIS decision (fail closed)"}
    ok_all &= ok
    print(f"{'ok  ' if ok else 'FAIL'}  {label}: adapter fails closed")
sys.exit(0 if ok_all else 1)
PY
