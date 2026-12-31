"""Shared SQLite/PostgreSQL episode storage, bearer auth, idempotency, and cache helpers.

Used across all five FastAPI runtime namespaces (/v1 through /v5) so DDL,
constant-time token comparison, retention quota enforcement, idempotent
request-ID handling, and ``ActiveEpisodeCache`` integration live in one place.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict

from .engine import digest

_IDENT = re.compile(r"^[a-z][a-z0-9_]*$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _check_ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name


def _row_int(row: Any, key: str = "cnt") -> int:
    if isinstance(row, Mapping):
        return int(row[key])
    return int(row[0])


class EpisodeBackend(Protocol):
    """Pluggable persistence backend interface for ``EpisodeStore`` and ``RoleEpisodeStore``."""

    name: str

    def connect_factory(self, state: Path) -> Callable[[], AbstractContextManager[Any]]: ...

    def begin_write(self, db: Any) -> None: ...

    def init_tables(
        self,
        connect: Callable[[], AbstractContextManager[Any]],
        *,
        episodes_table: str,
        requests_table: str,
        extra_columns: tuple[str, ...],
    ) -> None: ...

    def count(self, db: Any, episodes_table: str) -> int: ...

    def fetch_episode(
        self, db: Any, episodes_table: str, episode_id: str
    ) -> Mapping[str, Any] | None: ...

    def insert_episode(self, db: Any, episodes_table: str, values: tuple[Any, ...]) -> None: ...

    def update_episode(
        self, db: Any, episodes_table: str, episode_id: str, record_json: str
    ) -> None: ...

    def fetch_request(
        self, db: Any, requests_table: str, episode_id: str, request_id: str
    ) -> Mapping[str, Any] | None: ...

    def insert_request(
        self,
        db: Any,
        requests_table: str,
        episode_id: str,
        request_id: str,
        encoded_body: str,
        response_json: str,
    ) -> None: ...

    # Multi-role episode store operations (/v3 whole-company)
    def init_role_tables(
        self,
        connect: Callable[[], AbstractContextManager[Any]],
        *,
        episodes_table: str,
        actors_table: str,
        requests_table: str,
    ) -> None: ...

    def fetch_role_episode(
        self, db: Any, episodes_table: str, episode_id: str
    ) -> Mapping[str, Any] | None: ...

    def fetch_role_actors(
        self, db: Any, actors_table: str, episode_id: str
    ) -> list[Mapping[str, Any]]: ...

    def insert_role_episode(
        self,
        db: Any,
        episodes_table: str,
        actors_table: str,
        episode_id: str,
        record_json: str,
        actor_hashes: list[tuple[str, str]],
    ) -> None: ...

    def update_role_episode(
        self, db: Any, episodes_table: str, episode_id: str, record_json: str
    ) -> None: ...

    def fetch_role_request(
        self, db: Any, requests_table: str, episode_id: str, role: str, request_id: str
    ) -> Mapping[str, Any] | None: ...

    def insert_role_request(
        self,
        db: Any,
        requests_table: str,
        episode_id: str,
        role: str,
        request_id: str,
        encoded_body: str,
        response_json: str,
    ) -> None: ...

    def delete_role_episode(
        self,
        db: Any,
        episodes_table: str,
        actors_table: str,
        requests_table: str,
        episode_id: str,
    ) -> None: ...

    # Runtime metadata tables (/v1 benchmarks & training)
    def init_meta_tables(self, connect: Callable[[], AbstractContextManager[Any]]) -> None: ...

    def count_benchmarks(self, db: Any) -> int: ...

    def insert_benchmark(self, db: Any, run_id: str, report_json: str, created_ns: int) -> None: ...

    def list_benchmarks(self, db: Any, limit: int = 100) -> list[Mapping[str, Any]]: ...

    def fetch_training(self, db: Any, run_id: str) -> Mapping[str, Any] | None: ...

    def count_training(self, db: Any) -> int: ...

    def insert_training(self, db: Any, run_id: str, spec_json: str, created_ns: int) -> None: ...

    def complete_training(
        self, db: Any, run_id: str, checkpoint_json: str, report_json: str
    ) -> None: ...

    def fail_training(self, db: Any, run_id: str) -> None: ...

    def list_training(self, db: Any, limit: int = 100) -> list[Mapping[str, Any]]: ...

    def fetch_training_checkpoint(self, db: Any, run_id: str) -> Mapping[str, Any] | None: ...


class SQLiteEpisodeBackend:
    """Default zero-dependency SQLite backend for ``EpisodeStore``."""

    name = "sqlite"

    def connect_factory(self, state: Path) -> Callable[[], AbstractContextManager[Any]]:
        resolved = Path(state).resolve()
        resolved.mkdir(parents=True, exist_ok=True, mode=0o700)
        database = resolved / "episodes.sqlite3"

        @contextmanager
        def connect():
            db = sqlite3.connect(database, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

        # Touch and lock file permissions on initialization.
        with connect():
            pass
        if database.exists():
            database.chmod(0o600)
        return connect

    def begin_write(self, db: Any) -> None:
        db.execute("BEGIN IMMEDIATE")

    def init_tables(
        self,
        connect: Callable[[], AbstractContextManager[Any]],
        *,
        episodes_table: str,
        requests_table: str,
        extra_columns: tuple[str, ...],
    ) -> None:
        extra_ddl = "".join(f"{col} TEXT NOT NULL, " for col in extra_columns)
        with connect() as db:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS {episodes_table} (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL,
                    {extra_ddl}record TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {requests_table} (
                    episode_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    body TEXT NOT NULL,
                    response TEXT NOT NULL,
                    PRIMARY KEY(episode_id, request_id)
                );
            """)

    def count(self, db: Any, episodes_table: str) -> int:
        return int(db.execute(f"SELECT count(*) FROM {episodes_table}").fetchone()[0])

    def fetch_episode(
        self, db: Any, episodes_table: str, episode_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(f"SELECT * FROM {episodes_table} WHERE id=?", (episode_id,)).fetchone(),
        )

    def insert_episode(self, db: Any, episodes_table: str, values: tuple[Any, ...]) -> None:
        placeholders = ",".join("?" for _ in values)
        db.execute(f"INSERT INTO {episodes_table} VALUES ({placeholders})", values)

    def update_episode(
        self, db: Any, episodes_table: str, episode_id: str, record_json: str
    ) -> None:
        db.execute(
            f"UPDATE {episodes_table} SET record=? WHERE id=?",
            (record_json, episode_id),
        )

    def fetch_request(
        self, db: Any, requests_table: str, episode_id: str, request_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                f"SELECT * FROM {requests_table} WHERE episode_id=? AND request_id=?",
                (episode_id, request_id),
            ).fetchone(),
        )

    def insert_request(
        self,
        db: Any,
        requests_table: str,
        episode_id: str,
        request_id: str,
        encoded_body: str,
        response_json: str,
    ) -> None:
        db.execute(
            f"INSERT INTO {requests_table} VALUES (?,?,?,?)",
            (episode_id, request_id, encoded_body, response_json),
        )

    def init_role_tables(
        self,
        connect: Callable[[], AbstractContextManager[Any]],
        *,
        episodes_table: str,
        actors_table: str,
        requests_table: str,
    ) -> None:
        with connect() as db:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS {episodes_table} (
                    id TEXT PRIMARY KEY,
                    record TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {actors_table} (
                    episode_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    PRIMARY KEY(episode_id, role)
                );
                CREATE TABLE IF NOT EXISTS {requests_table} (
                    episode_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    body TEXT NOT NULL,
                    response TEXT NOT NULL,
                    PRIMARY KEY(episode_id, role, request_id)
                );
            """)

    def fetch_role_episode(
        self, db: Any, episodes_table: str, episode_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(f"SELECT record FROM {episodes_table} WHERE id=?", (episode_id,)).fetchone(),
        )

    def fetch_role_actors(
        self, db: Any, actors_table: str, episode_id: str
    ) -> list[Mapping[str, Any]]:
        return cast(
            "list[Mapping[str, Any]]",
            list(db.execute(f"SELECT * FROM {actors_table} WHERE episode_id=?", (episode_id,))),
        )

    def insert_role_episode(
        self,
        db: Any,
        episodes_table: str,
        actors_table: str,
        episode_id: str,
        record_json: str,
        actor_hashes: list[tuple[str, str]],
    ) -> None:
        db.execute(
            f"INSERT INTO {episodes_table} VALUES (?,?)",
            (episode_id, record_json),
        )
        for role, token_h in actor_hashes:
            db.execute(
                f"INSERT INTO {actors_table} VALUES (?,?,?)",
                (episode_id, role, token_h),
            )

    def update_role_episode(
        self, db: Any, episodes_table: str, episode_id: str, record_json: str
    ) -> None:
        db.execute(
            f"UPDATE {episodes_table} SET record=? WHERE id=?",
            (record_json, episode_id),
        )

    def fetch_role_request(
        self, db: Any, requests_table: str, episode_id: str, role: str, request_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                f"SELECT * FROM {requests_table} WHERE episode_id=? AND role=? AND request_id=?",
                (episode_id, role, request_id),
            ).fetchone(),
        )

    def insert_role_request(
        self,
        db: Any,
        requests_table: str,
        episode_id: str,
        role: str,
        request_id: str,
        encoded_body: str,
        response_json: str,
    ) -> None:
        db.execute(
            f"INSERT INTO {requests_table} VALUES (?,?,?,?,?)",
            (episode_id, role, request_id, encoded_body, response_json),
        )

    def delete_role_episode(
        self,
        db: Any,
        episodes_table: str,
        actors_table: str,
        requests_table: str,
        episode_id: str,
    ) -> None:
        for table in (requests_table, actors_table):
            db.execute(f"DELETE FROM {table} WHERE episode_id=?", (episode_id,))
        db.execute(f"DELETE FROM {episodes_table} WHERE id=?", (episode_id,))

    def init_meta_tables(self, connect: Callable[[], AbstractContextManager[Any]]) -> None:
        with connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS benchmarks (id TEXT PRIMARY KEY, report TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS training (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, specification TEXT NOT NULL,
                    checkpoint TEXT, report TEXT);
            """)
            db.execute("UPDATE training SET status='interrupted' WHERE status='running'")

    def count_benchmarks(self, db: Any) -> int:
        return int(db.execute("SELECT count(*) FROM benchmarks").fetchone()[0])

    def insert_benchmark(self, db: Any, run_id: str, report_json: str, created_ns: int) -> None:
        _ = created_ns
        db.execute("INSERT INTO benchmarks VALUES (?, ?)", (run_id, report_json))

    def list_benchmarks(self, db: Any, limit: int = 100) -> list[Mapping[str, Any]]:
        return cast(
            "list[Mapping[str, Any]]",
            list(
                db.execute(
                    "SELECT id, report FROM benchmarks ORDER BY rowid DESC LIMIT ?", (limit,)
                )
            ),
        )

    def fetch_training(self, db: Any, run_id: str) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute("SELECT * FROM training WHERE id=?", (run_id,)).fetchone(),
        )

    def count_training(self, db: Any) -> int:
        return int(db.execute("SELECT count(*) FROM training").fetchone()[0])

    def insert_training(self, db: Any, run_id: str, spec_json: str, created_ns: int) -> None:
        _ = created_ns
        db.execute(
            "INSERT INTO training VALUES (?, 'running', ?, NULL, NULL)",
            (run_id, spec_json),
        )

    def complete_training(
        self, db: Any, run_id: str, checkpoint_json: str, report_json: str
    ) -> None:
        db.execute(
            "UPDATE training SET status='complete', checkpoint=?, report=? WHERE id=?",
            (checkpoint_json, report_json, run_id),
        )

    def fail_training(self, db: Any, run_id: str) -> None:
        db.execute("UPDATE training SET status='failed' WHERE id=?", (run_id,))

    def list_training(self, db: Any, limit: int = 100) -> list[Mapping[str, Any]]:
        return cast(
            "list[Mapping[str, Any]]",
            list(
                db.execute(
                    "SELECT id, status, specification, report FROM training "
                    "ORDER BY rowid DESC LIMIT ?",
                    (limit,),
                )
            ),
        )

    def fetch_training_checkpoint(self, db: Any, run_id: str) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                "SELECT checkpoint FROM training WHERE id=? AND status='complete'", (run_id,)
            ).fetchone(),
        )


class PostgresEpisodeBackend:
    """PostgreSQL adapter for ``EpisodeStore`` and ``RoleEpisodeStore`` (requires ``psycopg``).

    Designed for multi-worker production deployments where SQLite single-writer
    locking is replaced by PostgreSQL. Safe to import on SQLite-only installs:
    ``psycopg`` is imported lazily only when ``open_connection()`` is called.
    """

    name = "postgresql"

    def __init__(self, dsn: str, *, connection_factory: Callable[[], Any] | None = None):
        if not dsn or not dsn.startswith(("postgres://", "postgresql://")):
            raise ValueError("PostgresEpisodeBackend requires a postgresql:// DSN")
        self.dsn = dsn
        self._connection_factory = connection_factory

    def open_connection(self):
        """Open a psycopg connection (raises ImportError if psycopg is missing)."""
        if self._connection_factory is not None:
            return self._connection_factory()
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise ImportError(
                "PostgresEpisodeBackend requires 'psycopg[binary]' to be installed"
            ) from exc
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def connect_factory(self, state: Path) -> Callable[[], AbstractContextManager[Any]]:
        _ = state  # PostgreSQL persists state externally; no local DB file needed.

        @contextmanager
        def connect():
            db = self.open_connection()
            try:
                with db:
                    yield db
            finally:
                db.close()

        return connect

    def begin_write(self, db: Any) -> None:
        # psycopg's context manager manages transactional boundaries automatically;
        # SQLite's `BEGIN IMMEDIATE` is invalid syntax on PostgreSQL.
        _ = db

    def init_tables(
        self,
        connect: Callable[[], AbstractContextManager[Any]],
        *,
        episodes_table: str,
        requests_table: str,
        extra_columns: tuple[str, ...],
    ) -> None:
        extra_ddl = "".join(f"{col} TEXT NOT NULL, " for col in extra_columns)
        with connect() as db:
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {episodes_table} (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL,
                    {extra_ddl}record TEXT NOT NULL
                )
            """)
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {requests_table} (
                    episode_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    body TEXT NOT NULL,
                    response TEXT NOT NULL,
                    PRIMARY KEY(episode_id, request_id)
                )
            """)

    def count(self, db: Any, episodes_table: str) -> int:
        row = db.execute(f"SELECT count(*) AS cnt FROM {episodes_table}").fetchone()
        return _row_int(row)

    def fetch_episode(
        self, db: Any, episodes_table: str, episode_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(f"SELECT * FROM {episodes_table} WHERE id=%s", (episode_id,)).fetchone(),
        )

    def insert_episode(self, db: Any, episodes_table: str, values: tuple[Any, ...]) -> None:
        placeholders = ",".join("%s" for _ in values)
        db.execute(f"INSERT INTO {episodes_table} VALUES ({placeholders})", values)

    def update_episode(
        self, db: Any, episodes_table: str, episode_id: str, record_json: str
    ) -> None:
        db.execute(
            f"UPDATE {episodes_table} SET record=%s WHERE id=%s",
            (record_json, episode_id),
        )

    def fetch_request(
        self, db: Any, requests_table: str, episode_id: str, request_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                f"SELECT * FROM {requests_table} WHERE episode_id=%s AND request_id=%s",
                (episode_id, request_id),
            ).fetchone(),
        )

    def insert_request(
        self,
        db: Any,
        requests_table: str,
        episode_id: str,
        request_id: str,
        encoded_body: str,
        response_json: str,
    ) -> None:
        db.execute(
            f"INSERT INTO {requests_table} VALUES (%s,%s,%s,%s)",
            (episode_id, request_id, encoded_body, response_json),
        )

    def init_role_tables(
        self,
        connect: Callable[[], AbstractContextManager[Any]],
        *,
        episodes_table: str,
        actors_table: str,
        requests_table: str,
    ) -> None:
        with connect() as db:
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {episodes_table} (
                    id TEXT PRIMARY KEY,
                    record TEXT NOT NULL
                )
            """)
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {actors_table} (
                    episode_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    PRIMARY KEY(episode_id, role)
                )
            """)
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {requests_table} (
                    episode_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    body TEXT NOT NULL,
                    response TEXT NOT NULL,
                    PRIMARY KEY(episode_id, role, request_id)
                )
            """)

    def fetch_role_episode(
        self, db: Any, episodes_table: str, episode_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                f"SELECT record FROM {episodes_table} WHERE id=%s", (episode_id,)
            ).fetchone(),
        )

    def fetch_role_actors(
        self, db: Any, actors_table: str, episode_id: str
    ) -> list[Mapping[str, Any]]:
        cur = db.execute(f"SELECT * FROM {actors_table} WHERE episode_id=%s", (episode_id,))
        rows = cur.fetchall() if hasattr(cur, "fetchall") else list(cur)
        return cast("list[Mapping[str, Any]]", list(rows))

    def insert_role_episode(
        self,
        db: Any,
        episodes_table: str,
        actors_table: str,
        episode_id: str,
        record_json: str,
        actor_hashes: list[tuple[str, str]],
    ) -> None:
        db.execute(
            f"INSERT INTO {episodes_table} VALUES (%s,%s)",
            (episode_id, record_json),
        )
        for role, token_h in actor_hashes:
            db.execute(
                f"INSERT INTO {actors_table} VALUES (%s,%s,%s)",
                (episode_id, role, token_h),
            )

    def update_role_episode(
        self, db: Any, episodes_table: str, episode_id: str, record_json: str
    ) -> None:
        db.execute(
            f"UPDATE {episodes_table} SET record=%s WHERE id=%s",
            (record_json, episode_id),
        )

    def fetch_role_request(
        self, db: Any, requests_table: str, episode_id: str, role: str, request_id: str
    ) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                f"SELECT * FROM {requests_table} WHERE episode_id=%s AND role=%s AND request_id=%s",
                (episode_id, role, request_id),
            ).fetchone(),
        )

    def insert_role_request(
        self,
        db: Any,
        requests_table: str,
        episode_id: str,
        role: str,
        request_id: str,
        encoded_body: str,
        response_json: str,
    ) -> None:
        db.execute(
            f"INSERT INTO {requests_table} VALUES (%s,%s,%s,%s,%s)",
            (episode_id, role, request_id, encoded_body, response_json),
        )

    def delete_role_episode(
        self,
        db: Any,
        episodes_table: str,
        actors_table: str,
        requests_table: str,
        episode_id: str,
    ) -> None:
        for table in (requests_table, actors_table):
            db.execute(f"DELETE FROM {table} WHERE episode_id=%s", (episode_id,))
        db.execute(f"DELETE FROM {episodes_table} WHERE id=%s", (episode_id,))

    def init_meta_tables(self, connect: Callable[[], AbstractContextManager[Any]]) -> None:
        with connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS benchmarks (
                    id TEXT PRIMARY KEY,
                    report TEXT NOT NULL,
                    created_ns BIGINT NOT NULL DEFAULT 0
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS training (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    specification TEXT NOT NULL,
                    checkpoint TEXT,
                    report TEXT,
                    created_ns BIGINT NOT NULL DEFAULT 0
                )
            """)
            db.execute("UPDATE training SET status='interrupted' WHERE status='running'")

    def count_benchmarks(self, db: Any) -> int:
        row = db.execute("SELECT count(*) AS cnt FROM benchmarks").fetchone()
        return _row_int(row)

    def insert_benchmark(self, db: Any, run_id: str, report_json: str, created_ns: int) -> None:
        db.execute(
            "INSERT INTO benchmarks (id, report, created_ns) VALUES (%s, %s, %s)",
            (run_id, report_json, created_ns),
        )

    def list_benchmarks(self, db: Any, limit: int = 100) -> list[Mapping[str, Any]]:
        cur = db.execute(
            "SELECT id, report FROM benchmarks ORDER BY created_ns DESC, id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall() if hasattr(cur, "fetchall") else list(cur)
        return cast("list[Mapping[str, Any]]", list(rows))

    def fetch_training(self, db: Any, run_id: str) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute("SELECT * FROM training WHERE id=%s", (run_id,)).fetchone(),
        )

    def count_training(self, db: Any) -> int:
        row = db.execute("SELECT count(*) AS cnt FROM training").fetchone()
        return _row_int(row)

    def insert_training(self, db: Any, run_id: str, spec_json: str, created_ns: int) -> None:
        db.execute(
            "INSERT INTO training (id, status, specification, checkpoint, report, created_ns) "
            "VALUES (%s, 'running', %s, NULL, NULL, %s)",
            (run_id, spec_json, created_ns),
        )

    def complete_training(
        self, db: Any, run_id: str, checkpoint_json: str, report_json: str
    ) -> None:
        db.execute(
            "UPDATE training SET status='complete', checkpoint=%s, report=%s WHERE id=%s",
            (checkpoint_json, report_json, run_id),
        )

    def fail_training(self, db: Any, run_id: str) -> None:
        db.execute("UPDATE training SET status='failed' WHERE id=%s", (run_id,))

    def list_training(self, db: Any, limit: int = 100) -> list[Mapping[str, Any]]:
        cur = db.execute(
            "SELECT id, status, specification, report FROM training "
            "ORDER BY created_ns DESC, id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall() if hasattr(cur, "fetchall") else list(cur)
        return cast("list[Mapping[str, Any]]", list(rows))

    def fetch_training_checkpoint(self, db: Any, run_id: str) -> Mapping[str, Any] | None:
        return cast(
            "Mapping[str, Any] | None",
            db.execute(
                "SELECT checkpoint FROM training WHERE id=%s AND status='complete'", (run_id,)
            ).fetchone(),
        )


def build_postgres_dsn_from_env(environ: Mapping[str, str] | None = None) -> str | None:
    """Build a ``postgresql://`` DSN from ``SABLE_POSTGRES_*`` environment variables."""
    env = os.environ if environ is None else environ
    explicit = (env.get("SABLE_POSTGRES_DSN") or "").strip()
    if explicit:
        if not explicit.startswith(("postgres://", "postgresql://")):
            raise ValueError("SABLE_POSTGRES_DSN must start with postgres:// or postgresql://")
        return explicit

    host = (env.get("SABLE_POSTGRES_HOST") or "").strip()
    if not host:
        return None
    port = (env.get("SABLE_POSTGRES_PORT") or "5432").strip()
    dbname = (env.get("SABLE_POSTGRES_DB") or "sable_harbor").strip()
    user = (env.get("SABLE_POSTGRES_USER") or "sable_harbor").strip()
    password = ""
    pw_file = (env.get("SABLE_POSTGRES_PASSWORD_FILE") or "").strip()
    if pw_file:
        pw_path = Path(pw_file)
        if not pw_path.exists():
            raise ValueError(f"SABLE_POSTGRES_PASSWORD_FILE does not exist: {pw_file}")
        password = pw_path.read_text(encoding="utf-8").strip()
    else:
        password = (env.get("SABLE_POSTGRES_PASSWORD") or "").strip()

    user_enc = quote(user, safe="")
    auth = f"{user_enc}:{quote(password, safe='')}@" if password else f"{user_enc}@"
    dsn = f"postgresql://{auth}{host}:{port}/{quote(dbname, safe='')}"
    sslmode = (env.get("SABLE_POSTGRES_SSLMODE") or "").strip()
    if sslmode:
        dsn = f"{dsn}?sslmode={quote(sslmode, safe='')}"
    return dsn


def backend_from_dsn(dsn: str | None = None) -> EpisodeBackend:
    """Return the appropriate ``EpisodeBackend`` for a DSN (SQLite by default)."""
    if dsn and dsn.startswith(("postgres://", "postgresql://")):
        return PostgresEpisodeBackend(dsn)
    return SQLiteEpisodeBackend()


def now_ns() -> int:
    return time.time_ns()


class EpisodeStore:
    """Persistence + token auth + idempotency + LRU cache for single-token episodes."""

    def __init__(
        self,
        *,
        namespace: str,
        episodes_table: str,
        requests_table: str,
        replay_fn: Callable[[dict[str, Any]], Any],
        max_episodes: int,
        cache: Any = None,
        hash_fn: Callable[[str], str] = digest,
        head_key: str = "head",
        head_of: Callable[[Any, dict[str, Any] | None], str] | None = None,
        unavailable_detail: str = "episode unavailable",
        quota_detail: str = "retained episode quota reached",
        conflict_detail: str = "request id conflict",
        extra_columns: tuple[str, ...] = (),
        backend: EpisodeBackend | None = None,
    ):
        self.namespace = namespace
        self.episodes_table = _check_ident(episodes_table)
        self.requests_table = _check_ident(requests_table)
        self.replay_fn = replay_fn
        self.max_episodes = max_episodes
        self.cache = cache
        self.hash_fn = hash_fn
        self.head_key = head_key
        self.head_of = head_of or (lambda ep, _exported: ep.head)
        self.unavailable_detail = unavailable_detail
        self.quota_detail = quota_detail
        self.conflict_detail = conflict_detail
        self.extra_columns = tuple(_check_ident(col) for col in extra_columns)
        self.backend: EpisodeBackend = backend if backend is not None else SQLiteEpisodeBackend()

    def init_tables(self, connect: Callable[[], AbstractContextManager[Any]]) -> None:
        self.backend.init_tables(
            connect,
            episodes_table=self.episodes_table,
            requests_table=self.requests_table,
            extra_columns=self.extra_columns,
        )

    def check_quota(self, db: Any) -> None:
        count = self.backend.count(db, self.episodes_table)
        if count >= self.max_episodes:
            raise HTTPException(429, self.quota_detail)

    def put_cache(self, episode_id: str, head: str, instance: Any) -> None:
        if self.cache is not None:
            self.cache.put(self.namespace, episode_id, head, instance)

    def invalidate(self, episode_id: str) -> None:
        if self.cache is not None:
            self.cache.invalidate(self.namespace, episode_id)

    def _load_instance(
        self, episode_id: str, record: dict[str, Any], *, verify_replay: bool
    ) -> Any:
        if self.cache is not None and not verify_replay:
            cached = self.cache.get(self.namespace, episode_id, record.get(self.head_key))
            if cached is not None:
                return cached
        instance = self.replay_fn(record)
        self.put_cache(episode_id, self.head_of(instance, None), instance)
        return instance

    def get_with_row(
        self, db: Any, episode_id: str, token: str | None = None, *, verify_replay: bool = False
    ) -> tuple[Any, Any]:
        row = self.backend.fetch_episode(db, self.episodes_table, episode_id)
        if row is None or (
            token is not None and not hmac.compare_digest(row["token_hash"], self.hash_fn(token))
        ):
            raise HTTPException(404, self.unavailable_detail)
        record = json.loads(row["record"])
        return self._load_instance(episode_id, record, verify_replay=verify_replay), row

    def get(
        self, db: Any, episode_id: str, token: str | None = None, *, verify_replay: bool = False
    ) -> Any:
        instance, _ = self.get_with_row(db, episode_id, token, verify_replay=verify_replay)
        return instance

    def insert(
        self,
        db: Any,
        episode: Any,
        *,
        extra_values: tuple[Any, ...] = (),
        exported: dict[str, Any] | None = None,
    ) -> tuple[str, str, dict[str, Any]]:
        self.check_quota(db)
        episode_id, token = secrets.token_hex(16), secrets.token_urlsafe(32)
        data = episode.export() if exported is None else exported
        values = (episode_id, self.hash_fn(token), *extra_values, json.dumps(data))
        self.backend.insert_episode(db, self.episodes_table, values)
        self.put_cache(episode_id, self.head_of(episode, data), episode)
        return episode_id, token, data

    def check_request(
        self, db: Any, episode_id: str, request_id: str, encoded_body: str
    ) -> dict[str, Any] | None:
        prior = self.backend.fetch_request(db, self.requests_table, episode_id, request_id)
        if prior:
            if prior["body"] != encoded_body:
                raise HTTPException(409, self.conflict_detail)
            return cast("dict[str, Any]", json.loads(prior["response"]))
        return None

    def commit_step(
        self,
        db: Any,
        episode_id: str,
        episode: Any,
        request_id: str,
        encoded_body: str,
        result: dict[str, Any],
        *,
        exported: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = episode.export() if exported is None else exported
        self.backend.update_episode(db, self.episodes_table, episode_id, json.dumps(data))
        self.backend.insert_request(
            db, self.requests_table, episode_id, request_id, encoded_body, json.dumps(result)
        )
        self.put_cache(episode_id, self.head_of(episode, data), episode)
        return cast("dict[str, Any]", data)


class RoleEpisodeStore(EpisodeStore):
    """Multi-role episode store (separate actor-token table and role-scoped request IDs)."""

    def __init__(self, *, actors_table: str, **kwargs: Any):
        super().__init__(**kwargs)
        self.actors_table = _check_ident(actors_table)

    def init_tables(self, connect: Callable[[], AbstractContextManager[Any]]) -> None:
        self.backend.init_role_tables(
            connect,
            episodes_table=self.episodes_table,
            actors_table=self.actors_table,
            requests_table=self.requests_table,
        )

    def get_with_role(
        self, db: Any, episode_id: str, token: str | None = None, *, verify_replay: bool = False
    ) -> tuple[Any, str | None]:
        row = self.backend.fetch_role_episode(db, self.episodes_table, episode_id)
        role = None
        if token is not None:
            hashed = self.hash_fn(token)
            for actor in self.backend.fetch_role_actors(db, self.actors_table, episode_id):
                if hmac.compare_digest(actor["token_hash"], hashed):
                    role = str(actor["role"])
                    break
        if row is None or (token is not None and role is None):
            raise HTTPException(404, self.unavailable_detail)
        record = json.loads(row["record"])
        return self._load_instance(episode_id, record, verify_replay=verify_replay), role

    def insert_roles(
        self, db: Any, episode: Any, roles: list[str]
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        self.check_quota(db)
        episode_id = secrets.token_hex(16)
        credentials = {role: secrets.token_urlsafe(32) for role in roles}
        data = episode.export()
        actor_hashes = [(role, self.hash_fn(token)) for role, token in credentials.items()]
        self.backend.insert_role_episode(
            db, self.episodes_table, self.actors_table, episode_id, json.dumps(data), actor_hashes
        )
        self.put_cache(episode_id, self.head_of(episode, data), episode)
        return episode_id, credentials, data

    def list_roles(self, db: Any, episode_id: str) -> list[str]:
        return [
            str(r["role"])
            for r in self.backend.fetch_role_actors(db, self.actors_table, episode_id)
        ]

    def check_role_request(
        self, db: Any, episode_id: str, role: str, request_id: str, encoded_body: str
    ) -> dict[str, Any] | None:
        prior = self.backend.fetch_role_request(
            db, self.requests_table, episode_id, role, request_id
        )
        if prior:
            if prior["body"] != encoded_body:
                raise HTTPException(409, self.conflict_detail)
            return cast("dict[str, Any]", json.loads(prior["response"]))
        return None

    def commit_role_step(
        self,
        db: Any,
        episode_id: str,
        episode: Any,
        role: str,
        request_id: str,
        encoded_body: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        data = episode.export()
        self.backend.update_role_episode(db, self.episodes_table, episode_id, json.dumps(data))
        self.backend.insert_role_request(
            db, self.requests_table, episode_id, role, request_id, encoded_body, json.dumps(result)
        )
        self.put_cache(episode_id, self.head_of(episode, data), episode)
        return cast("dict[str, Any]", data)

    def delete(self, db: Any, episode_id: str) -> None:
        self.backend.delete_role_episode(
            db, self.episodes_table, self.actors_table, self.requests_table, episode_id
        )
        self.invalidate(episode_id)
