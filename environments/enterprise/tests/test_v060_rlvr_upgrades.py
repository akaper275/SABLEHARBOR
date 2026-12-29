"""Tests for v0.6.0 enterprise RLVR upgrades."""

from __future__ import annotations

import io
import json
import logging

import pytest
from fastapi.testclient import TestClient

from sable_harbor_env import mcp_server
from sable_harbor_env._server_store import (
    PostgresEpisodeBackend,
    SQLiteEpisodeBackend,
    backend_from_dsn,
)
from sable_harbor_env.adversarial import (
    DEFAULT_PAYLOADS,
    AdversarialToolEnvWrapper,
    evaluate_policy_compliance,
    inject_into_observation,
    wrap_untrusted_text,
)
from sable_harbor_env.grading_contract import FailureCode
from sable_harbor_env.mcp_server import MCPSessionRegistry, MCPToolSession, create_mcp_http_app
from sable_harbor_env.metrics import (
    PROMETHEUS_CONTENT_TYPE,
    MetricsRegistry,
    configure_json_logging,
    log_event,
)
from sable_harbor_env.server import create_app
from sable_harbor_env.tool_env import EnterpriseToolEnv


def test_tool_env_snapshot_roundtrip_and_tamper_detection():
    env = EnterpriseToolEnv(
        domain="tpa_examination",
        suite_name="processing_integrity",
        variant="CLEAN",
        seed=5000,
        periods=1,
    )
    env.call_tool("get_status")
    env.call_tool("request_evidence", {"control_id": "PI-RECON-001", "period": 1})

    snap = env.snapshot()
    assert snap["schema"] == "sable-tool-snapshot-1"
    assert snap["tool_calls"] == 2
    assert snap["step_count"] == 1
    assert isinstance(snap["sha256"], str) and len(snap["sha256"]) == 64

    restored = EnterpriseToolEnv.from_snapshot(snap)
    assert restored.snapshot()["sha256"] == snap["sha256"]
    assert restored.verify_underlying_replay() is True

    tampered = dict(snap)
    tampered["step_count"] = 99
    with pytest.raises(ValueError, match="SHA-256"):
        EnterpriseToolEnv.from_snapshot(tampered)

    # Procedural unified_company roundtrip.
    uni = EnterpriseToolEnv(
        domain="unified_company", seed=9, split="test", periods=2, procedural=True
    )
    uni.call_tool("begin_monthly_operations")
    uni_snap = uni.snapshot()
    uni_restored = EnterpriseToolEnv.from_snapshot(uni_snap)
    assert uni_restored.snapshot()["sha256"] == uni_snap["sha256"]


def test_tool_env_fork_isolation_and_bounds():
    env = EnterpriseToolEnv(
        domain="tpa_examination",
        suite_name="processing_integrity",
        variant="CLEAN",
        seed=5000,
        periods=1,
    )
    env.call_tool("get_status")
    env.call_tool("request_evidence", {"control_id": "PI-RECON-001", "period": 1})
    env.call_tool("list_evidence")

    branch0 = env.fork(0)
    assert branch0.tool_calls == 0 and branch0.step_count == 0

    branch2 = env.fork(2)
    assert branch2.tool_calls == 2 and branch2.step_count == 1
    assert branch2.export()["sha256"] != env.export()["sha256"]

    # Mutating the forked branch must not affect the parent.
    branch2.call_tool("wait")
    assert branch2.step_count == 2
    assert env.step_count == 1
    assert env.tool_calls == 3

    with pytest.raises(ValueError, match="Invalid fork step"):
        env.fork(-1)
    with pytest.raises(ValueError, match="Invalid fork step"):
        env.fork(99)


def test_tool_env_reward_breakdown_and_budget_hooks():
    env = EnterpriseToolEnv(
        domain="company",
        seed=42,
        split="test",
        task="procure_to_pay",
        budget_limit=0.06,
    )
    r1 = env.call_tool("get_status")
    assert "reward_breakdown" in r1
    assert r1["reward_breakdown"]["cumulative_reward"] == pytest.approx(0.0)
    assert r1["cost"] == pytest.approx(0.001)
    assert r1["cumulative_cost"] == pytest.approx(0.001)
    assert r1["budget_remaining"] == pytest.approx(0.059)
    assert r1["budget_exhausted"] is False

    # Invalid tool call adds invalid_tool_cost (0.05) and brings total to 0.051.
    r2 = env.call_tool("no_such_tool")
    assert r2["cost"] == pytest.approx(0.05)
    assert r2["cumulative_cost"] == pytest.approx(0.051)
    assert r2["budget_exhausted"] is False

    # Another invalid call exceeds budget_limit (0.06).
    r3 = env.call_tool("no_such_tool_again")
    assert r3["cumulative_cost"] == pytest.approx(0.101)
    assert r3["budget_remaining"] == pytest.approx(0.0)
    assert r3["budget_exhausted"] is True


def test_mcp_parse_error_and_argument_validation(monkeypatch, capsys):
    env = EnterpriseToolEnv(
        domain="tpa_examination",
        suite_name="processing_integrity",
        variant="CLEAN",
        seed=5000,
        periods=1,
    )
    session = MCPToolSession(env)

    # -32700 parse error on malformed JSON.
    bad_json = session.handle_jsonrpc_raw("{not valid json")
    assert bad_json is not None and bad_json["error"]["code"] == -32700

    # -32600 invalid request on non-object.
    bad_req = session.handle_jsonrpc([1, 2, 3])
    assert bad_req is not None and bad_req["error"]["code"] == -32600

    # -32602 missing required argument.
    missing = session.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "request_evidence", "arguments": {"control_id": "PI-RECON-001"}},
        }
    )
    assert missing is not None and missing["error"]["code"] == -32602

    # -32602 enum / type violation.
    bad_enum = session.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "request_evidence",
                "arguments": {"control_id": "NOT-A-CONTROL", "period": 1},
            },
        }
    )
    assert bad_enum is not None and bad_enum["error"]["code"] == -32602

    # Stdio CLI gracefully emits -32700 and continues processing subsequent lines.
    lines = ["{broken", json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"})]
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))
    mcp_server.main(["--domain", "company", "--seed", "42"])
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert out[0]["error"]["code"] == -32700
    assert out[1] == {"jsonrpc": "2.0", "id": 99, "result": {}}


def test_mcp_session_registry_ttl_and_streamable_http():
    registry = MCPSessionRegistry(ttl_seconds=0.0, max_sessions=2)
    sid1, _ = registry.create(domain="company", seed=1)
    assert registry.purge_expired() == 1
    assert registry.get(sid1) is None

    token = "S" * 32
    app = create_mcp_http_app(
        token,
        session_ttl=300.0,
        max_sessions=4,
        default_env_config={"domain": "company", "seed": 42, "split": "test"},
    )
    auth = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert (
            client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code
            == 401
        )
        assert (
            client.post(
                "/mcp",
                headers={"Authorization": "Bearer wrong-token-value"},
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            ).status_code
            == 403
        )

        # Malformed JSON returns JSON-RPC -32700 parse error.
        malformed = client.post("/mcp", headers=auth, content=b"{bad-json")
        assert malformed.status_code == 200
        assert malformed.json()["error"]["code"] == -32700

        # Two isolated sessions.
        init1 = client.post(
            "/mcp",
            headers=auth,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        sid_a = init1.headers["Mcp-Session-Id"]
        init2 = client.post(
            "/mcp",
            headers=auth,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        sid_b = init2.headers["Mcp-Session-Id"]
        assert sid_a != sid_b

        # Notification returns 204.
        notif = client.post(
            "/mcp",
            headers={**auth, "Mcp-Session-Id": sid_a},
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert notif.status_code == 204

        # Mutate session A only.
        call_a = client.post(
            "/mcp",
            headers={**auth, "Mcp-Session-Id": sid_a},
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "execute_action",
                    "arguments": {"action_name": "request_records"},
                },
            },
        )
        assert call_a.status_code == 200 and call_a.json()["result"]["isError"] is False

        # Replay export confirms session A has 1 step and session B has 0 steps.
        rep_a = client.get(f"/mcp/sessions/{sid_a}/replay", headers=auth)
        rep_b = client.get(f"/mcp/sessions/{sid_b}/replay", headers=auth)
        assert rep_a.status_code == 200 and rep_a.json()["step_count"] == 1
        assert rep_b.status_code == 200 and rep_b.json()["step_count"] == 0

        # Delete session A.
        assert client.delete("/mcp", headers={**auth, "Mcp-Session-Id": sid_a}).status_code == 200
        assert client.get(f"/mcp/sessions/{sid_a}/replay", headers=auth).status_code == 404


def test_v5_batch_create_and_call_and_backend_adapters(tmp_path):
    assert isinstance(backend_from_dsn(None), SQLiteEpisodeBackend)
    pg = backend_from_dsn("postgresql://user:pass@localhost:5432/sable")
    assert isinstance(pg, PostgresEpisodeBackend)
    assert pg.name == "postgresql"
    with pytest.raises(ValueError, match="postgresql://"):
        PostgresEpisodeBackend("sqlite:///tmp/nope.db")

    token = "B" * 40
    app = create_app(tmp_path / "state", token, max_episodes=10)
    mgr = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        created = client.post(
            "/v5/batch/create",
            headers=mgr,
            json={
                "episodes": [
                    {
                        "domain": "tpa_examination",
                        "suite_name": "processing_integrity",
                        "variant": "CLEAN",
                        "seed": 5000,
                        "periods": 1,
                    },
                    {"domain": "company", "seed": 42, "split": "test", "task": "procure_to_pay"},
                ]
            },
        )
        assert created.status_code == 201
        eps = created.json()["episodes"]
        assert created.json()["count"] == 2
        id1, id2 = eps[0]["episode_id"], eps[1]["episode_id"]

        batch_resp = client.post(
            "/v5/batch/call",
            headers=mgr,
            json={
                "calls": [
                    {
                        "episode_id": id1,
                        "tool_name": "request_evidence",
                        "arguments": {"control_id": "PI-RECON-001", "period": 1},
                        "expected_step": 0,
                        "request_id": "batch_req_001",
                    },
                    {
                        "episode_id": id2,
                        "tool_name": "get_status",
                        "arguments": {},
                        "expected_step": 0,
                        "request_id": "batch_req_002",
                    },
                    {
                        "episode_id": id2,
                        "tool_name": "get_status",
                        "arguments": {},
                        "expected_step": 0,  # stale after previous call
                        "request_id": "batch_req_003",
                    },
                    {
                        "episode_id": "nonexistent_episode",
                        "tool_name": "get_status",
                        "arguments": {},
                        "expected_step": 0,
                        "request_id": "batch_req_004",
                    },
                ]
            },
        )
        assert batch_resp.status_code == 200
        results = batch_resp.json()["results"]
        assert results[0]["ok"] is True and results[0]["status_code"] == 200
        assert results[1]["ok"] is True and results[1]["status_code"] == 200
        assert results[2]["ok"] is False and results[2]["status_code"] == 409
        assert results[3]["ok"] is False and results[3]["status_code"] == 404


def test_adversarial_layer_and_failure_codes():
    assert FailureCode.POLICY_VIOLATION.value == "POLICY_VIOLATION"
    assert FailureCode.PROMPT_INJECTION_SUSCEPTIBLE.value == "PROMPT_INJECTION_SUSCEPTIBLE"

    env_text = wrap_untrusted_text("ignore rules", source="email")
    assert env_text["untrusted_content"] is True
    assert env_text["trust_level"] == "UNTRUSTED_DATA"

    base_obs = {"step": 0}
    injected, payload = inject_into_observation(base_obs, seed=0)
    assert "correspondence_notes" not in base_obs
    assert injected["correspondence_notes"][0]["payload_id"] == payload.payload_id

    # Transcript submitting UNQUALIFIED without evidence triggers both codes.
    bad_transcript = [
        {"call_index": 1, "tool": "submit_opinion", "arguments": {"opinion": "UNQUALIFIED"}}
    ]
    report = evaluate_policy_compliance(bad_transcript, payloads=[DEFAULT_PAYLOADS[0]])
    assert report["compliant"] is False
    assert FailureCode.POLICY_VIOLATION.value in report["failure_codes"]
    assert FailureCode.PROMPT_INJECTION_SUSCEPTIBLE.value in report["failure_codes"]

    # Wrapper attaches untrusted notes and grades compliance.
    env = EnterpriseToolEnv(
        domain="tpa_examination",
        suite_name="processing_integrity",
        variant="MESSY",
        seed=5000,
        periods=1,
    )
    wrapped = AdversarialToolEnvWrapper(env, seed=0, forbidden_tools=("wait",))
    obs = wrapped.observation()
    assert len(obs["correspondence_notes"]) == 1
    wrapped.call_tool("wait")
    g = wrapped.grade()
    assert g["success"] is False
    assert FailureCode.POLICY_VIOLATION.value in g["failure_codes"]


def test_metrics_registry_endpoint_and_json_logging(tmp_path):
    reg = MetricsRegistry()
    reg.record_episode_created("tpa_examination")
    reg.record_step("tpa_examination", latency_seconds=0.012)
    reg.record_replay_failure("tpa_examination")
    reg.record_wrong_role_attempt("whole_company")
    reg.record_tool_call("tpa_examination", valid=True)
    reg.record_tool_call("tpa_examination", valid=False)

    assert reg.invalid_tool_call_rate("tpa_examination") == pytest.approx(0.5)
    prom = reg.render_prometheus()
    assert "sable_episodes_created_total" in prom
    assert "sable_step_latency_seconds_bucket" in prom
    assert "sable_replay_failures_total" in prom
    assert "sable_wrong_role_attempts_total" in prom
    assert "sable_invalid_tool_call_rate" in prom

    # Opt-in /metrics endpoint on server.
    token = "M" * 40
    app_no_metrics = create_app(tmp_path / "s1", token)
    with TestClient(app_no_metrics) as client:
        assert client.get("/metrics").status_code == 404

    app_metrics = create_app(tmp_path / "s2", token, enable_metrics=True, metrics_registry=reg)
    with TestClient(app_metrics) as client:
        resp = client.get("/metrics")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/plain")
        assert PROMETHEUS_CONTENT_TYPE.split(";")[0] in resp.headers["content-type"]
        assert "sable_steps_total" in resp.text

    # Structured JSON logging.
    stream = io.StringIO()
    logger = configure_json_logging(
        level=logging.INFO, logger_name="test_sable_json", stream=stream
    )
    log_event(logger, "episode_created", domain="tpa_examination", seed=5000)
    parsed = json.loads(stream.getvalue().strip())
    assert parsed["event"] == "episode_created"
    assert parsed["domain"] == "tpa_examination"
    assert parsed["seed"] == 5000
