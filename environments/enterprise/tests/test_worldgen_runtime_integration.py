"""Integration tests wiring WorldGen ('Enterprise MJCF') into EnterpriseToolEnv, MCP, and /v5."""

from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient

from sable_harbor_env import mcp_server
from sable_harbor_env.server import create_app
from sable_harbor_env.sociotechnical import SocioTechnicalEpisode, replay_sociotechnical
from sable_harbor_env.tool_env import EnterpriseToolEnv
from sable_harbor_env.worldgen import (
    build_archetype_worldpack,
    compile_world_input,
    save_worldpack,
)


def test_sociotechnical_world_archetype_fork_and_replay_parity():
    ep = SocioTechnicalEpisode(
        seed=2027,
        split="test",
        lens="fraud_collusion",
        world_archetype="regional_financial_services",
    )
    obs = ep.observation()
    assert "world_context" in obs
    assert obs["world_context"]["archetype"] == "regional_financial_services"
    assert obs["world_context"]["invariants_passed"] is True
    assert ep.manifest["world_archetype"] == "regional_financial_services"
    assert ep.manifest["world_pack_fingerprint"] == obs["world_context"]["fingerprint"]

    # CoW clone preserves world_context cleanly
    cloned = ep.cow_clone()
    assert cloned.world_context == ep.world_context

    # Deterministic replay succeeds with exact SHA-256 parity
    ep.inspect_approval_pairs()
    exported = ep.export()
    replayed = replay_sociotechnical(exported)
    assert replayed.export()["sha256"] == exported["sha256"]


def test_tool_env_world_pack_file_and_unified_archetype(tmp_path):
    spec = build_archetype_worldpack("healthcare_life_sciences", seed=19, split="ood")
    pack_path = tmp_path / "health_pack.json"
    save_worldpack(spec, str(pack_path))

    # 1. Socio-technical domain loaded from WorldPack JSON file
    env = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="third_party_risk",
        seed=19,
        world_pack=pack_path,
    )
    obs = env.observation()
    assert obs["observation"]["world_context"]["archetype"] == "healthcare_life_sciences"
    assert obs["observation"]["world_context"]["fingerprint"] == spec.fingerprint()

    env.call_tool("get_status", {})
    forked = env.fork(1)
    assert forked.observation()["observation"]["world_context"]["fingerprint"] == spec.fingerprint()
    assert env.verify_underlying_replay() is True

    # Export & snapshot round-trip cleanly (path normalized to JSON dict)
    exported = env.export()
    assert isinstance(exported["config"]["world_pack"], dict)
    assert exported["world"]["manifest"]["world_pack_fingerprint"] == spec.fingerprint()

    # 2. Unified company domain with world_archetype
    u_env = EnterpriseToolEnv(
        domain="unified_company",
        procedural=True,
        split="test",
        periods=2,
        seed=9001,
        world_archetype="enterprise_b2b_saas",
    )
    u_obs = u_env.observation()
    assert u_obs["world_context"]["archetype"] == "enterprise_b2b_saas"
    assert u_obs["world_context"]["invariants_passed"] is True
    assert u_env.verify_underlying_replay() is True


def test_worldgen_v5_http_and_mcp_stdio(tmp_path, monkeypatch, capsys):
    token = "W" * 40
    app = create_app(tmp_path / "state", token, max_episodes=10)
    mgr = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        resp = client.post(
            "/v5/tool-episodes",
            headers=mgr,
            json={
                "domain": "sociotechnical",
                "lens": "fraud_collusion",
                "seed": 77,
                "world_archetype": "regulated_infrastructure",
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["observation"]["observation"]["world_context"]["archetype"] == (
            "regulated_infrastructure"
        )
        ep_id = body["episode_id"]
        exp = client.get(f"/v5/manage/tool-episodes/{ep_id}", headers=mgr)
        assert exp.status_code == 200
        assert exp.json()["world"]["manifest"]["world_archetype"] == "regulated_infrastructure"

    # MCP stdio CLI with --world-archetype
    bundle = compile_world_input(
        world_archetype="regional_financial_services", seed=42, split="ood"
    )
    assert bundle.invariants["passed"] is True
    reqs = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "get_status", "arguments": {}},
            }
        ),
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(reqs) + "\n"))
    mcp_server.main(
        [
            "--domain",
            "sociotechnical",
            "--lens",
            "fraud_collusion",
            "--seed",
            "42",
            "--world-archetype",
            "regional_financial_services",
        ]
    )
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(out) == 2
    assert out[1]["result"]["isError"] is False
