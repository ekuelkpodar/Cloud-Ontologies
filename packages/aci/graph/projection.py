"""Graph read model: a rebuildable projection of the currently-believed assertion rows.

The projector consumes the transactional outbox in order and keeps a checkpoint. If the
projection is lost or suspected wrong, `rebuild()` recreates it from the assertion store
alone and `verify()` compares the two. The store, not the projection, owns history.
"""

from __future__ import annotations

import hashlib
import json

from ..store.db import Database

NAME = "graph"
_COLS = "tenant_id, row_id, claim_key, assertion_id, kind, subject_id, predicate, object_id, valid_from, valid_to, evidence_kind, source"


class Projector:
    def __init__(self, db: Database, clock):
        self.db, self.clock = db, clock

    def checkpoint(self) -> int:
        return self.db.scalar("SELECT last_outbox_seq FROM projection_checkpoints WHERE projection = ?", (NAME,)) or 0

    def _set_checkpoint(self, seq: int) -> None:
        self.db.execute("DELETE FROM projection_checkpoints WHERE projection = ?", (NAME,))
        self.db.insert("projection_checkpoints", {"projection": NAME, "last_outbox_seq": seq, "updated_at": self.clock.now()})

    def lag(self) -> dict:
        head = self.db.scalar("SELECT MAX(seq) FROM outbox") or 0
        at = self.checkpoint()
        pending = self.db.scalar("SELECT COUNT(*) FROM outbox WHERE seq > ?", (at,))
        oldest = self.db.scalar("SELECT MIN(created_at) FROM outbox WHERE seq > ?", (at,))
        return {"projection": NAME, "checkpoint": at, "head": head, "pending": pending, "oldest_pending_created_at": oldest}

    def _refresh(self, tenant_id: str, claim_key: str) -> None:
        self.db.execute("DELETE FROM projection_edges WHERE tenant_id = ? AND claim_key = ?", (tenant_id, claim_key))
        self.db.execute(f"INSERT INTO projection_edges ({_COLS}) SELECT {_COLS} FROM assertions "
                        "WHERE tenant_id = ? AND claim_key = ? AND recorded_to IS NULL", (tenant_id, claim_key))

    def run(self, batch: int = 500) -> int:
        """Apply pending outbox rows. Safe to re-run: each row refreshes whole claim slots."""
        done = 0
        while True:
            rows = self.db.query("SELECT seq, tenant_id, payload FROM outbox WHERE seq > ? ORDER BY seq LIMIT ?", (self.checkpoint(), batch))
            if not rows:
                return done
            with self.db.transaction():
                for row in rows:
                    for key in json.loads(row["payload"]).get("claim_keys", []):
                        self._refresh(row["tenant_id"], key)
                self._set_checkpoint(rows[-1]["seq"])
            done += len(rows)

    def rebuild(self) -> dict:
        with self.db.transaction():
            self.db.execute("DELETE FROM projection_edges")
            self.db.execute(f"INSERT INTO projection_edges ({_COLS}) SELECT {_COLS} FROM assertions WHERE recorded_to IS NULL")
            self._set_checkpoint(self.db.scalar("SELECT MAX(seq) FROM outbox") or 0)
        return {"rows": self.db.scalar("SELECT COUNT(*) FROM projection_edges"), "digest": self.digest()}

    def _digest(self, sql: str) -> str:
        h = hashlib.sha256()
        for row in self.db.query(sql):
            h.update(json.dumps(row, sort_keys=True).encode())
        return h.hexdigest()

    def digest(self) -> str:
        return self._digest(f"SELECT {_COLS} FROM projection_edges ORDER BY tenant_id, row_id")

    def verify(self) -> dict:
        expected = self._digest(f"SELECT {_COLS} FROM assertions WHERE recorded_to IS NULL ORDER BY tenant_id, row_id")
        actual = self.digest()
        return {"consistent": expected == actual and self.lag()["pending"] == 0, "expected_digest": expected,
                "projection_digest": actual, "pending": self.lag()["pending"]}
