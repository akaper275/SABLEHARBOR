"""Shared SQLite episode storage, bearer auth, idempotency, and cache helpers.

Used across all five FastAPI runtime namespaces (/v1 through /v5) so SQLite
DDL, constant-time token comparison, retention quota enforcement, idempotent
request-ID handling, and ``ActiveEpisodeCache`` integration live in one place.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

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


class EpisodeBackend(Protocol):
    """Pluggable persistence backend interface for ``EpisodeStore``."""

    name: str

    def init_tables(
        self,
        connect,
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


class SQLiteEpisodeBackend:
    """Default zero-dependency SQLite backend for ``EpisodeStore``."""

    name = "sqlite"

    def init_tables(
        self,
        connect,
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


class PostgresEpisodeBackend:
    """PostgreSQL adapter for ``EpisodeStore`` (requires optional ``psycopg``).

    Designed for multi-worker production deployments where SQLite single-writer
    locking is replaced by PostgreSQL. Safe to import on SQLite-only installs:
    ``psycopg`` is imported lazily only when ``open_connection()`` is called.
    """

    name = "postgresql"

    def __init__(self, dsn: str):
        if not dsn or not dsn.startswith(("postgres://", "postgresql://")):
            raise ValueError("PostgresEpisodeBackend requires a postgresql:// DSN")
        self.dsn = dsn

    def open_connection(self):
        """Open a psycopg connection (raises ImportError if psycopg is missing)."""
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise ImportError(
                "PostgresEpisodeBackend requires 'psycopg[binary]' to be installed"
            ) from exc
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def init_tables(
        self,
        connect,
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
        return int(row["cnt"] if isinstance(row, Mapping) else row[0])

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


def backend_from_dsn(dsn: str | None = None) -> EpisodeBackend:
    """Return the appropriate ``EpisodeBackend`` for a DSN (SQLite by default)."""
    if dsn and dsn.startswith(("postgres://", "postgresql://")):
        return PostgresEpisodeBackend(dsn)
    return SQLiteEpisodeBackend()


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

    def init_tables(self, connect) -> None:
        self.backend.init_tables(
            connect,
            episodes_table=self.episodes_table,
            requests_table=self.requests_table,
            extra_columns=self.extra_columns,
        )

    def check_quota(self, db) -> None:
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
        self, db, episode_id: str, token: str | None = None, *, verify_replay: bool = False
    ) -> tuple[Any, Any]:
        row = self.backend.fetch_episode(db, self.episodes_table, episode_id)
        if row is None or (
            token is not None and not hmac.compare_digest(row["token_hash"], self.hash_fn(token))
        ):
            raise HTTPException(404, self.unavailable_detail)
        record = json.loads(row["record"])
        return self._load_instance(episode_id, record, verify_replay=verify_replay), row

    def get(
        self, db, episode_id: str, token: str | None = None, *, verify_replay: bool = False
    ) -> Any:
        instance, _ = self.get_with_row(db, episode_id, token, verify_replay=verify_replay)
        return instance

    def insert(
        self,
        db,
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
        self, db, episode_id: str, request_id: str, encoded_body: str
    ) -> dict[str, Any] | None:
        prior = self.backend.fetch_request(db, self.requests_table, episode_id, request_id)
        if prior:
            if prior["body"] != encoded_body:
                raise HTTPException(409, self.conflict_detail)
            return cast("dict[str, Any]", json.loads(prior["response"]))
        return None

    def commit_step(
        self,
        db,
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

    def init_tables(self, connect) -> None:
        with connect() as db:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS {self.episodes_table} (
                    id TEXT PRIMARY KEY,
                    record TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {self.actors_table} (
                    episode_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    PRIMARY KEY(episode_id, role)
                );
                CREATE TABLE IF NOT EXISTS {self.requests_table} (
                    episode_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    body TEXT NOT NULL,
                    response TEXT NOT NULL,
                    PRIMARY KEY(episode_id, role, request_id)
                );
            """)

    def get_with_role(
        self, db, episode_id: str, token: str | None = None, *, verify_replay: bool = False
    ) -> tuple[Any, str | None]:
        row = db.execute(
            f"SELECT record FROM {self.episodes_table} WHERE id=?", (episode_id,)
        ).fetchone()
        role = None
        if token is not None:
            hashed = self.hash_fn(token)
            for actor in db.execute(
                f"SELECT * FROM {self.actors_table} WHERE episode_id=?", (episode_id,)
            ):
                if hmac.compare_digest(actor["token_hash"], hashed):
                    role = actor["role"]
                    break
        if row is None or (token is not None and role is None):
            raise HTTPException(404, self.unavailable_detail)
        record = json.loads(row["record"])
        return self._load_instance(episode_id, record, verify_replay=verify_replay), role

    def insert_roles(
        self, db, episode: Any, roles: list[str]
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        self.check_quota(db)
        episode_id = secrets.token_hex(16)
        credentials = {role: secrets.token_urlsafe(32) for role in roles}
        data = episode.export()
        db.execute(
            f"INSERT INTO {self.episodes_table} VALUES (?,?)",
            (episode_id, json.dumps(data)),
        )
        for role, token in credentials.items():
            db.execute(
                f"INSERT INTO {self.actors_table} VALUES (?,?,?)",
                (episode_id, role, self.hash_fn(token)),
            )
        self.put_cache(episode_id, self.head_of(episode, data), episode)
        return episode_id, credentials, data

    def list_roles(self, db, episode_id: str) -> list[str]:
        return [
            r[0]
            for r in db.execute(
                f"SELECT role FROM {self.actors_table} WHERE episode_id=?", (episode_id,)
            )
        ]

    def check_role_request(
        self, db, episode_id: str, role: str, request_id: str, encoded_body: str
    ) -> dict[str, Any] | None:
        prior = db.execute(
            f"SELECT * FROM {self.requests_table} WHERE episode_id=? AND role=? AND request_id=?",
            (episode_id, role, request_id),
        ).fetchone()
        if prior:
            if prior["body"] != encoded_body:
                raise HTTPException(409, self.conflict_detail)
            return cast("dict[str, Any]", json.loads(prior["response"]))
        return None

    def commit_role_step(
        self,
        db,
        episode_id: str,
        episode: Any,
        role: str,
        request_id: str,
        encoded_body: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        data = episode.export()
        db.execute(
            f"UPDATE {self.episodes_table} SET record=? WHERE id=?",
            (json.dumps(data), episode_id),
        )
        db.execute(
            f"INSERT INTO {self.requests_table} VALUES (?,?,?,?,?)",
            (episode_id, role, request_id, encoded_body, json.dumps(result)),
        )
        self.put_cache(episode_id, self.head_of(episode, data), episode)
        return cast("dict[str, Any]", data)

    def delete(self, db, episode_id: str) -> None:
        for table in (self.requests_table, self.actors_table):
            db.execute(f"DELETE FROM {table} WHERE episode_id=?", (episode_id,))
        db.execute(f"DELETE FROM {self.episodes_table} WHERE id=?", (episode_id,))
        self.invalidate(episode_id)
