"""Tests for ParallelToolEnvPool deterministic parity, GRPO branching, and throughput recipe."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from sable_harbor_env.tool_env import EnterpriseToolEnv
from sable_harbor_env.vec_tool_env import ParallelToolEnvPool


def test_parallel_tool_env_pool_parity_and_grpo_fork():
    specs = [
        ("company", {"seed": 42, "split": "test", "task": "procure_to_pay"}),
        ("company", {"seed": 43, "split": "test", "task": "procure_to_pay"}),
        (
            "sociotechnical",
            {
                "seed": 11,
                "split": "test",
                "lens": "fraud_collusion",
                "world_archetype": "regional_financial_services",
            },
        ),
        ("tpa_examination", {"seed": 5000, "suite_name": "processing_integrity", "periods": 1}),
    ]

    # Sequential reference outputs
    seq_envs = [EnterpriseToolEnv(domain=d, **cfg) for d, cfg in specs]
    seq_obs = [e.observation() for e in seq_envs]
    seq_res = [e.call_tool("get_status", {}) for e in seq_envs]

    with ParallelToolEnvPool(num_workers=2) as pool:
        par_obs = pool.reset_batch(specs)
        assert par_obs == seq_obs

        par_res = pool.call_tool_batch([(i, "get_status", {}) for i in range(len(specs))])
        assert par_res == seq_res

        # GRPO group fork on sociotechnical slot (slot 2)
        child_slots, child_obs = pool.fork_group(2, group_size=3, step=1)
        assert len(child_slots) == 3
        assert len(child_obs) == 3
        assert all(
            o["observation"]["world_context"]["archetype"] == "regional_financial_services"
            for o in child_obs
        )

        # Mutate only first child slot and confirm sibling isolation
        pool.call_tool_batch([(child_slots[0], "inspect_approval_pairs", {})])
        exports = pool.export_batch(child_slots)
        assert exports[0]["tool_calls"] == 2
        assert exports[1]["tool_calls"] == 1
        assert exports[2]["tool_calls"] == 1

        replays = pool.verify_replays([0, 1, 2, 3, *child_slots])
        assert all(replays)


def test_ray_verl_local_throughput_benchmark_smoke():
    recipe_path = Path(__file__).resolve().parents[1] / "examples" / "ray_verl_rollout_recipe.py"
    spec = importlib.util.spec_from_file_location("ray_verl_rollout_recipe", recipe_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    report = mod.run_local_throughput_benchmark(
        domain="sociotechnical",
        lens="fraud_collusion",
        workers=2,
        episodes=4,
        steps_per_episode=2,
        forks_per_episode=2,
    )
    assert report["replay_verified_rate"] == 1.0
    assert report["tool_calls_total"] == 8
    assert report["forks_total"] == 8
    assert report["tool_calls_per_second"] > 0.0
