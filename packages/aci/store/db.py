"""Thin SQL layer: SQLite (zero-credential demo) and PostgreSQL (integration profile).

SQL is written once with `?` placeholders and a `{{PK}}` token; nothing is ever built by
string-concatenating caller input. Transactions are explicit.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import overload

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


class Database:
    def __init__(self, url: str = ":memory:"):
        self.url = url
        self._lock = threading.RLock()
        self._depth = 0
        self._conn: sqlite3.Connection
        if url.startswith("postgresql://") or url.startswith("postgres://"):
            import psycopg  # optional dependency: pip install ucio[postgres]
            from psycopg.rows import dict_row
            self.dialect = "postgresql"
            # psycopg's Connection is used through the DB-API subset it shares with sqlite3; the stubs have no common base
            self._conn = psycopg.connect(url, row_factory=dict_row, autocommit=False)  # type: ignore[assignment]
        else:
            self.dialect = "sqlite"
            path = url.removeprefix("sqlite:///")
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            if path != ":memory:" and not Path(path).exists():
                # create the file readable and writable by its owner only, whatever the umask; an existing file is left as it is
                os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
            self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            if path != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL")

    # ------------------------------------------------------------------ helpers
    def _sql(self, sql: str) -> str:
        if self.dialect == "postgresql":
            sql = sql.replace("{{PK}}", "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY")
            return sql.replace("?", "%s")
        return sql.replace("{{PK}}", "INTEGER PRIMARY KEY AUTOINCREMENT")

    @contextmanager
    def transaction(self):
        """Re-entrant transaction; the outermost block commits or rolls back atomically."""
        with self._lock:
            outer = self._depth == 0
            self._depth += 1
            try:
                if outer and self.dialect == "sqlite":
                    self._conn.execute("BEGIN IMMEDIATE")
                yield self
                if outer:
                    self._conn.commit() if self.dialect == "postgresql" else self._conn.execute("COMMIT")
            except BaseException:
                if outer:
                    self._conn.rollback() if self.dialect == "postgresql" else self._conn.execute("ROLLBACK")
                raise
            finally:
                self._depth -= 1

    def execute(self, sql: str, params: tuple | list = ()) -> None:
        with self.transaction():
            self._conn.execute(self._sql(sql), tuple(params))

    @overload
    def insert(self, table: str, row: dict, pk: str) -> int: ...

    @overload
    def insert(self, table: str, row: dict, pk: None = None) -> int | None: ...

    def insert(self, table: str, row: dict, pk: str | None = None) -> int | None:
        if not re.fullmatch(r"[a-z_]+", table) or not all(re.fullmatch(r"[a-z_]+", c) for c in row):
            raise ValueError("invalid identifier")
        columns = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        sql = f"INSERT INTO {table} ({columns}) VALUES ({marks})"
        with self.transaction():
            if self.dialect == "postgresql":
                if pk:
                    cur = self._conn.execute(self._sql(sql + f" RETURNING {pk}"), tuple(row.values()))
                    return cur.fetchone()[pk]
                self._conn.execute(self._sql(sql), tuple(row.values()))
                return None
            return self._conn.execute(sql, tuple(row.values())).lastrowid

    def query(self, sql: str, params: tuple | list = ()) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(self._sql(sql), tuple(params))
            rows = [dict(r) for r in cur.fetchall()]
            if self.dialect == "postgresql" and self._depth == 0:
                self._conn.commit()
            return rows

    def one(self, sql: str, params: tuple | list = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: tuple | list = ()):
        row = self.one(sql, params)
        return next(iter(row.values())) if row else None

    # ------------------------------------------------------------------ migrations
    def migrate(self) -> list[str]:
        with self.transaction():
            self._conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        applied = {r["name"] for r in self.query("SELECT name FROM schema_migrations")}
        ran = []
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in applied:
                continue
            statements = [s.strip() for s in re.sub(r"--[^\n]*", "", path.read_text()).split(";") if s.strip()]
            with self.transaction():
                for statement in statements:
                    self._conn.execute(self._sql(statement))
                self._conn.execute(self._sql("INSERT INTO schema_migrations (name, applied_at) VALUES (?, ?)"),
                                   (path.name, "migration"))
            ran.append(path.name)
        return ran

    def close(self) -> None:
        self._conn.close()


def open_database(url: str = ":memory:") -> Database:
    db = Database(url)
    db.migrate()
    return db
