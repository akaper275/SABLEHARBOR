"""Tests for full PostgresEpisodeBackend parity (/v1-/v5), live metrics, and container_entry."""

from __future__ import annotations

import io
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sable_harbor_env._server_store import (
    PostgresEpisodeBackend,
    build_postgres_dsn_from_env,
)
from sable_harbor_env.container_entry import build_app_from_env, resolve_container_config
from sable_harbor_env.metrics import MetricsRegistry, configure_json_logging
from sable_harbor_env.server import create_app


class _FakePsycopgCursor:
    def __init__(self, cur: sqlite3.Cursor):
        self._cur = cur

    def fetchone(self) -> dict[str, Any] | None:
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._cur.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class _StrictPostgresShimConnection:
    """In-memory SQLite connection wrapped to enforce PostgreSQL SQL dialect strictly.

    Rejects SQLite-only syntax (``?`` placeholders, ``BEGIN IMMEDIATE``, ``rowid``,
    ``executescript``) while executing ``%s``-parameterized PostgreSQL DDL/DML so
    every query emitted by ``PostgresEpisodeBackend`` is tested end-to-end.
    """

    def __init__(self, db_path: Path):
        self._conn = sqlite3.connect(db_path, timeout=10)
        self._conn.row_factory = sqlite3.Row

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        return self._conn.__exit__(exc_type, exc, tb)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakePsycopgCursor:
        upper = sql.upper()
        assert "BEGIN IMMEDIATE" not in upper, f"SQLite-only BEGIN IMMEDIATE in Postgres SQL: {sql}"
        assert "ROWID" not in upper, f"SQLite-only rowid in Postgres SQL: {sql}"
        assert "?" not in sql, f"SQLite-only '?' placeholder in Postgres SQL: {sql}"
        translated = sql.replace("%s", "?").replace("BIGINT", "INTEGER")
        return _FakePsycopgCursor(self._conn.execute(translated, params))

    def close(self) -> None:
        self._conn.close()


def test_postgres_backend_full_api_v1_through_v5_and_live_metrics(tmp_path):
    backing = tmp_path / "pg_shim.db"
    pg_backend = PostgresEpisodeBackend(
        "postgresql://sable:secret@pg.internal:5432/sable_harbor",
        connection_factory=lambda: _StrictPostgresShimConnection(backing),
    )

    token = "P" * 40
    reg = MetricsRegistry()
    log_stream = io.StringIO()
    audit_logger = configure_json_logging(
        level=logging.INFO, logger_name="test_sable_pg_audit", stream=log_stream
    )

    app = create_app(
        tmp_path / "unused_state",
        token,
        max_episodes=20,
        enable_metrics=True,
        metrics_registry=reg,
        backend=pg_backend,
        audit_logger=audit_logger,
    )
    mgr = {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        # Health confirms postgresql backend without leaking DSN.
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["backend"] == "postgresql"
        assert "secret" not in health.text

        # Auth failure triggers structured audit log without leaking token.
        bad = client.get("/v1/catalog", headers={"Authorization": "Bearer wrong-secret-token"})
        assert bad.status_code == 403

        # /v1 episode + step + export + benchmark
        v1 = client.post("/v1/episodes", headers=mgr, json={"seed": 1, "split": "test"})
        assert v1.status_code == 201
        v1_id, v1_tok = v1.json()["episode_id"], v1.json()["agent_token"]
        st1 = client.post(
            f"/v1/episodes/{v1_id}/step",
            headers={"Authorization": f"Bearer {v1_tok}"},
            json={"action": 0, "expected_step": 0, "request_id": "pg_v1_step_01"},
        )
        assert st1.status_code == 200
        exp1 = client.get(f"/v1/manage/episodes/{v1_id}", headers=mgr)
        assert exp1.status_code == 200
        bm = client.post(
            "/v1/benchmarks",
            headers=mgr,
            json={"policy": "evidence", "split": "test", "start_seed": 0, "episodes": 2},
        )
        assert bm.status_code == 201
        assert len(client.get("/v1/benchmarks", headers=mgr).json()["runs"]) == 1

        # /v2 company episode + step
        v2 = client.post(
            "/v2/episodes",
            headers=mgr,
            json={"seed": 42, "split": "test", "task": "procure_to_pay", "role": "controller"},
        )
        assert v2.status_code == 201
        v2_id, v2_tok = v2.json()["episode_id"], v2.json()["agent_token"]
        st2 = client.post(
            f"/v2/episodes/{v2_id}/step",
            headers={"Authorization": f"Bearer {v2_tok}"},
            json={"action": 0, "expected_step": 0, "request_id": "pg_v2_step_01"},
        )
        assert st2.status_code == 200

        # /v3 whole_company RoleEpisodeStore (multi-role actors + step + fork + delete)
        v3 = client.post(
            "/v3/episodes",
            headers=mgr,
            json={
                "seed": 5000,
                "split": "test",
                "periods": 1,
                "roles": ["scheduler", "treasury"],
            },
        )
        assert v3.status_code == 201
        v3_id = v3.json()["episode_id"]
        sched_tok = v3.json()["actor_tokens"]["scheduler"]
        st3 = client.post(
            f"/v3/episodes/{v3_id}/step",
            headers={"Authorization": f"Bearer {sched_tok}"},
            json={"action": 0, "expected_step": 0, "request_id": "pg_v3_step_01"},
        )
        assert st3.status_code == 200
        fk3 = client.post(
            f"/v3/manage/episodes/{v3_id}/fork",
            headers=mgr,
            json={"step": 1},
        )
        assert fk3.status_code == 201
        del3 = client.delete(f"/v3/manage/episodes/{v3_id}", headers=mgr)
        assert del3.status_code == 200

        # /v4 TPA episode + step
        v4 = client.post(
            "/v4/episodes",
            headers=mgr,
            json={
                "suite_name": "processing_integrity",
                "variant": "CLEAN",
                "seed": 5000,
                "periods": 1,
            },
        )
        assert v4.status_code == 201
        v4_id, v4_tok = v4.json()["episode_id"], v4.json()["agent_token"]
        st4 = client.post(
            f"/v4/episodes/{v4_id}/step",
            headers={"Authorization": f"Bearer {v4_tok}"},
            json={"action": 0, "expected_step": 0, "request_id": "pg_v4_step_01"},
        )
        assert st4.status_code == 200

        # /v5 tool episode + tool-call + batch
        v5 = client.post(
            "/v5/tool-episodes",
            headers=mgr,
            json={"domain": "company", "seed": 42, "split": "test", "task": "procure_to_pay"},
        )
        assert v5.status_code == 201
        v5_id, v5_tok = v5.json()["episode_id"], v5.json()["agent_token"]
        tc5 = client.post(
            f"/v5/tool-episodes/{v5_id}/tool-call",
            headers={"Authorization": f"Bearer {v5_tok}"},
            json={
                "tool_name": "get_status",
                "arguments": {},
                "expected_step": 0,
                "request_id": "pg_v5_call_01",
            },
        )
        assert tc5.status_code == 200

        # Live Prometheus /metrics reflects recorded counters & latency histograms
        prom = client.get("/metrics")
        assert prom.status_code == 200
        assert 'sable_episodes_created_total{domain="v1_engine"} 1' in prom.text
        assert 'sable_episodes_created_total{domain="company"} 2' in prom.text
        assert 'sable_episodes_created_total{domain="whole_company"} 2' in prom.text
        assert 'sable_episodes_created_total{domain="tpa_examination"} 1' in prom.text
        assert 'sable_tool_calls_total{domain="company"} 1' in prom.text
        assert 'sable_step_latency_seconds_count{domain="company"} 2' in prom.text

    # Structured JSON audit logs emitted cleanly without leaking secrets
    raw_logs = log_stream.getvalue()
    assert token not in raw_logs
    assert "wrong-secret-token" not in raw_logs
    events = [json.loads(line)["event"] for line in raw_logs.splitlines() if line.strip()]
    assert "http_manager_auth_failed" in events
    assert "episode_created" in events
    assert "episode_exported" in events
    assert "episode_deleted" in events


def test_build_postgres_dsn_and_container_entry_resolution(tmp_path):
    pw_file = tmp_path / "pg_pw"
    pw_file.write_text("p@ss/w:rd!\n", encoding="utf-8")
    tok_file = tmp_path / "mgr_tok"
    tok_file.write_text("T" * 40 + "\n", encoding="utf-8")

    dsn = build_postgres_dsn_from_env(
        {
            "SABLE_POSTGRES_HOST": "db.internal",
            "SABLE_POSTGRES_PORT": "5432",
            "SABLE_POSTGRES_DB": "sable",
            "SABLE_POSTGRES_USER": "sable_user",
            "SABLE_POSTGRES_PASSWORD_FILE": str(pw_file),
            "SABLE_POSTGRES_SSLMODE": "require",
        }
    )
    assert (
        dsn == "postgresql://sable_user:p%40ss%2Fw%3Ard%21@db.internal:5432/sable?sslmode=require"
    )

    # Container config resolves SQLite cleanly when SABLE_BACKEND=sqlite
    cfg = resolve_container_config(
        {
            "SABLE_MANAGER_TOKEN_FILE": str(tok_file),
            "SABLE_STATE_DIR": str(tmp_path / "state"),
            "SABLE_BACKEND": "sqlite",
        }
    )
    assert cfg["backend"] == "sqlite"
    assert cfg["enable_metrics"] is True
    assert cfg["audit_log"] is True

    app, _ = build_app_from_env(
        {
            "SABLE_MANAGER_TOKEN_FILE": str(tok_file),
            "SABLE_STATE_DIR": str(tmp_path / "state"),
            "SABLE_BACKEND": "sqlite",
        }
    )
    with TestClient(app) as client:
        assert client.get("/health").json()["backend"] == "sqlite"
        assert client.get("/metrics").status_code == 200

    # SABLE_BACKEND=postgres without host/DSN fails fast
    with pytest.raises(ValueError, match="SABLE_BACKEND=postgres"):
        resolve_container_config(
            {"SABLE_MANAGER_TOKEN_FILE": str(tok_file), "SABLE_BACKEND": "postgres"}
        )

    # Short token rejected
    with pytest.raises(ValueError, match=">= 32 characters"):
        resolve_container_config({"SABLE_MANAGER_TOKEN": "too-short"})
