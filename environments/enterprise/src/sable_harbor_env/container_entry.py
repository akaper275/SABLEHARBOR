"""Container and Kubernetes entrypoint for the SABLE HARBOR HTTP runtime.

Reads runtime configuration from standard ``SABLE_*`` environment variables and
mounted secret files (Docker Secrets / Kubernetes Secrets / External Secrets
Operator), supports both PostgreSQL (multi-replica stateless HA) and SQLite
(single-replica local/dev), and enables Prometheus ``/metrics`` and structured
JSON security audit logging by default.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ._server_store import build_postgres_dsn_from_env
from .server import create_app


def _env_bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None or not raw.strip():
        return default
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{key} must be a boolean value (true/false), got {raw!r}")


def _load_manager_token(env: Mapping[str, str]) -> str:
    token_file = (env.get("SABLE_MANAGER_TOKEN_FILE") or "").strip()
    if token_file:
        path = Path(token_file)
        if not path.exists():
            raise ValueError(f"SABLE_MANAGER_TOKEN_FILE does not exist: {token_file}")
        token = path.read_text(encoding="utf-8").strip()
    else:
        token = (env.get("SABLE_MANAGER_TOKEN") or "").strip()
    if len(token) < 32:
        raise ValueError("SABLE_MANAGER_TOKEN or SABLE_MANAGER_TOKEN_FILE must be >= 32 characters")
    return token


def resolve_container_config(environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Parse and validate ``SABLE_*`` container environment variables."""
    env = os.environ if environ is None else environ
    token = _load_manager_token(env)
    state_dir = Path((env.get("SABLE_STATE_DIR") or "/var/lib/sable-harbor").strip())
    host = (env.get("SABLE_HOST") or "0.0.0.0").strip()
    port = int((env.get("SABLE_PORT") or "8790").strip())
    max_episodes = int((env.get("SABLE_MAX_EPISODES") or "5000").strip())
    enable_metrics = _env_bool(env, "SABLE_ENABLE_METRICS", True)
    audit_log = _env_bool(env, "SABLE_AUDIT_LOG", True)
    backend_mode = (env.get("SABLE_BACKEND") or "auto").strip().lower()
    if backend_mode not in {"auto", "sqlite", "postgres", "postgresql"}:
        raise ValueError(
            f"SABLE_BACKEND must be 'auto', 'sqlite', or 'postgres', got {backend_mode!r}"
        )

    postgres_dsn: str | None = None
    if backend_mode in {"auto", "postgres", "postgresql"}:
        postgres_dsn = build_postgres_dsn_from_env(env)
    if backend_mode in {"postgres", "postgresql"} and not postgres_dsn:
        raise ValueError(
            "SABLE_BACKEND=postgres requires SABLE_POSTGRES_DSN or SABLE_POSTGRES_HOST"
        )
    if backend_mode == "sqlite":
        postgres_dsn = None

    return {
        "state_dir": state_dir,
        "manager_token": token,
        "host": host,
        "port": port,
        "max_episodes": max_episodes,
        "enable_metrics": enable_metrics,
        "audit_log": audit_log,
        "postgres_dsn": postgres_dsn,
        "backend": "postgresql" if postgres_dsn else "sqlite",
    }


def build_app_from_env(environ: Mapping[str, str] | None = None):
    """Construct the FastAPI app from ``SABLE_*`` environment variables."""
    cfg = resolve_container_config(environ)
    app = create_app(
        cfg["state_dir"],
        cfg["manager_token"],
        max_episodes=cfg["max_episodes"],
        enable_metrics=cfg["enable_metrics"],
        postgres_dsn=cfg["postgres_dsn"],
        audit_log=cfg["audit_log"],
    )
    return app, cfg


def main(environ: Mapping[str, str] | None = None) -> None:
    import uvicorn

    try:
        app, cfg = build_app_from_env(environ)
    except (ValueError, ImportError, OSError) as exc:
        sys.exit(f"sable-harbor container startup failed: {exc}")
    uvicorn.run(
        app,
        host=cfg["host"],
        port=cfg["port"],
        proxy_headers=True,
    )


if __name__ == "__main__":
    main()
