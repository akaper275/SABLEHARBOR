"""Security hardening tests for Streamable HTTP MCP transport (`sable-mcp serve`)."""

from __future__ import annotations

import io
import json
import logging

import pytest
from fastapi.testclient import TestClient

from sable_harbor_env.mcp_server import (
    DEFAULT_MCP_PROTOCOL_VERSION,
    MIN_MCP_TOKEN_LENGTH,
    create_mcp_http_app,
)
from sable_harbor_env.metrics import configure_json_logging


def test_mcp_token_floor_requires_32_chars():
    assert MIN_MCP_TOKEN_LENGTH == 32
    with pytest.raises(ValueError, match="at least 32 characters"):
        create_mcp_http_app("S" * 16)
    with pytest.raises(ValueError, match="at least 32 characters"):
        create_mcp_http_app("S" * 31)


def test_mcp_http_body_cap_origin_host_guards_and_audit_logs():
    token = "M" * 40
    log_stream = io.StringIO()
    audit_logger = configure_json_logging(
        level=logging.INFO, logger_name="test_sable_mcp_security_audit", stream=log_stream
    )
    app = create_mcp_http_app(
        token,
        max_body_bytes=2048,
        default_env_config={"domain": "company", "seed": 42, "split": "test"},
        audit_logger=audit_logger,
    )
    auth = {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        # 1. Disallowed browser Origin rejected (DNS-rebinding / cross-origin guard).
        bad_origin = client.post(
            "/mcp",
            headers={**auth, "Origin": "https://evil.example.com"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        )
        assert bad_origin.status_code == 403
        assert "Origin" in bad_origin.json()["detail"]

        # Loopback Origin allowed by default.
        good_origin = client.post(
            "/mcp",
            headers={**auth, "Origin": "http://127.0.0.1:3000"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26"},
            },
        )
        assert good_origin.status_code == 200
        assert good_origin.headers["MCP-Protocol-Version"] == "2025-03-26"
        assert good_origin.headers["Cache-Control"] == "no-store"
        assert good_origin.headers["X-Content-Type-Options"] == "nosniff"
        assert good_origin.json()["result"]["protocolVersion"] == "2025-03-26"
        sid = good_origin.headers["Mcp-Session-Id"]

        # Legacy 2024-11-05 negotiation also succeeds.
        legacy = client.post(
            "/mcp",
            headers=auth,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            },
        )
        assert legacy.status_code == 200
        assert legacy.headers["MCP-Protocol-Version"] == "2024-11-05"
        assert legacy.json()["result"]["protocolVersion"] == "2024-11-05"

        # Unsupported MCP-Protocol-Version header rejected with 400.
        bad_ver = client.post(
            "/mcp",
            headers={**auth, "MCP-Protocol-Version": "1999-01-01"},
            json={"jsonrpc": "2.0", "id": 3, "method": "ping"},
        )
        assert bad_ver.status_code == 400

        # 2. Disallowed Host header rejected (DNS-rebinding defense).
        bad_host = client.post(
            "/mcp",
            headers={**auth, "Host": "attacker.rebind.invalid:8765"},
            json={"jsonrpc": "2.0", "id": 4, "method": "ping"},
        )
        assert bad_host.status_code == 403
        assert "Host" in bad_host.json()["detail"]

        # 3. Oversized request body rejected with HTTP 413.
        oversized = client.post(
            "/mcp",
            headers=auth,
            content=b'{"jsonrpc":"2.0","id":5,"method":"ping","pad":"' + (b"x" * 4096) + b'"}',
        )
        assert oversized.status_code == 413

        # 4. Tool call + replay export emit audit logs without leaking token.
        tc = client.post(
            "/mcp",
            headers={**auth, "Mcp-Session-Id": sid},
            json={
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "get_status", "arguments": {}},
            },
        )
        assert tc.status_code == 200
        rep = client.get(f"/mcp/sessions/{sid}/replay", headers=auth)
        assert rep.status_code == 200
        assert client.delete("/mcp", headers={**auth, "Mcp-Session-Id": sid}).status_code == 200

    # Verify structured JSON security audit logs never leak bearer credentials.
    raw_logs = log_stream.getvalue()
    assert token not in raw_logs
    events = [json.loads(line)["event"] for line in raw_logs.splitlines() if line.strip()]
    assert "mcp_origin_rejected" in events
    assert "mcp_host_rejected" in events
    assert "mcp_payload_too_large" in events
    assert "mcp_session_created" in events
    assert "mcp_tool_called" in events
    assert "mcp_replay_exported" in events
    assert "mcp_session_deleted" in events


def test_mcp_custom_origin_and_host_allowlist():
    token = "A" * 36
    app = create_mcp_http_app(
        token,
        allowed_origins=("https://agent-gateway.corp.internal",),
        allowed_hosts=("mcp.corp.internal",),
        default_env_config={"domain": "company", "seed": 7},
    )
    auth = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        # Allowed corporate gateway passes.
        ok = client.post(
            "/mcp",
            headers={
                **auth,
                "Host": "mcp.corp.internal:8791",
                "Origin": "https://agent-gateway.corp.internal",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert ok.status_code == 200
        assert ok.json()["result"]["protocolVersion"] == DEFAULT_MCP_PROTOCOL_VERSION

        # Loopback origin now blocked because explicit corporate allowlist was configured.
        blocked = client.post(
            "/mcp",
            headers={
                **auth,
                "Host": "mcp.corp.internal:8791",
                "Origin": "http://127.0.0.1:3000",
            },
            json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
        )
        assert blocked.status_code == 403
