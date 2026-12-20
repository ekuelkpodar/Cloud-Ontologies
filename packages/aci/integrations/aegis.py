"""AEGIS-T2A boundary. The adapter is proposal-only; see aci.governance.policy.AegisAdapter for the reasons."""
from __future__ import annotations

from ..governance.policy import AegisAdapter

INSPECTED_AEGIS = {"repository": "AEGIS-T2A", "commit": "2a57c9953db7e8a231b1ed839a9b7edef888cfbe"}
DECISIONS = ("ALLOW", "AWAIT_APPROVAL", "DENY")

__all__ = ["AegisAdapter", "INSPECTED_AEGIS", "DECISIONS"]
