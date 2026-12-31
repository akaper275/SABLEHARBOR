"""Parallel CPU & Ray/veRL rollout recipe and throughput benchmark for Sable Harbor.

Demonstrates horizontal scaling of ``EnterpriseToolEnv`` without HTTP or SQLite
bottlenecks using:
1. Built-in zero-dependency ``ParallelToolEnvPool`` (``--benchmark-local``).
2. Drop-in Ray Remote Actor class (``make_ray_worker_class()``) for Ray / veRL /
   OpenRLHF GPU training clusters (imports ``ray`` lazily only when requested).

Examples:
    python environments/enterprise/examples/ray_verl_rollout_recipe.py \
        --benchmark-local --domain sociotechnical --lens fraud_collusion \
        --workers 2 --episodes 8 --forks-per-episode 4
"""

from __future__ import annotations

import argparse
import json
import time
from typing import Any

from sable_harbor_env.tool_env import SUPPORTED_DOMAINS, EnterpriseToolEnv
from sable_harbor_env.vec_tool_env import ParallelToolEnvPool


def make_ray_worker_class() -> Any:
    """Return a ``@ray.remote`` actor class wrapping ``EnterpriseToolEnv`` for veRL/Ray."""
    try:
        import ray  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError("Install 'ray' to instantiate SableHarborRayWorker") from exc

    @ray.remote
    class SableHarborRayWorker:
        def __init__(self, domain: str, config: dict[str, Any]):
            self.env = EnterpriseToolEnv(domain=domain, **config)

        def observation(self) -> dict[str, Any]:
            return dict(self.env.observation())

        def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return dict(self.env.call_tool(name, arguments))

        def grpo_branch_rollout(
            self,
            fork_step: int,
            branch_actions: list[list[tuple[str, dict[str, Any]]]],
        ) -> list[dict[str, Any]]:
            """Fork at ``fork_step`` and run ``G`` candidate action branches with exact replay."""
            out: list[dict[str, Any]] = []
            for seq in branch_actions:
                child = self.env.fork(fork_step)
                for tool_name, args in seq:
                    child.call_tool(tool_name, args)
                replay_ok = child.verify_underlying_replay()
                out.append(
                    {
                        "grade": child.grade(),
                        "cumulative_reward": child.cumulative_reward,
                        "replay_verified": replay_ok,
                    }
                )
            return out

    return SableHarborRayWorker


def run_local_throughput_benchmark(
    *,
    domain: str = "sociotechnical",
    lens: str = "fraud_collusion",
    world_archetype: str | None = None,
    workers: int = 2,
    episodes: int = 8,
    steps_per_episode: int = 4,
    forks_per_episode: int = 4,
    start_seed: int = 5000,
) -> dict[str, Any]:
    """Measure local multi-process reset, tool-step, and GRPO fork throughput."""
    specs: list[tuple[str, dict[str, Any]]] = []
    for i in range(episodes):
        cfg: dict[str, Any] = {"seed": start_seed + i, "split": "test"}
        if domain == "sociotechnical":
            cfg["lens"] = lens
        elif domain == "tpa_examination":
            cfg["suite_name"] = "processing_integrity"
            cfg["variant"] = "MESSY"
            cfg["periods"] = 1
        elif domain == "whole_company":
            cfg["periods"] = 1
        elif domain == "unified_company":
            cfg["procedural"] = True
            cfg["periods"] = 2
        if world_archetype is not None:
            cfg["world_archetype"] = world_archetype
        specs.append((domain, cfg))

    with ParallelToolEnvPool(num_workers=workers) as pool:
        t0 = time.perf_counter()
        pool.reset_batch(specs)
        t_reset = time.perf_counter() - t0

        t1 = time.perf_counter()
        for _ in range(steps_per_episode):
            pool.call_tool_batch([(slot, "get_status", {}) for slot in range(episodes)])
        t_steps = time.perf_counter() - t1

        t2 = time.perf_counter()
        total_forks = 0
        if forks_per_episode > 0:
            for slot in range(episodes):
                child_slots, _ = pool.fork_group(slot, group_size=forks_per_episode, step=1)
                total_forks += len(child_slots)
        t_forks = time.perf_counter() - t2

        replays = pool.verify_replays(list(range(episodes)))

    total_tool_calls = episodes * steps_per_episode
    return {
        "schema": "sable-parallel-throughput-1",
        "domain": domain,
        "lens": lens if domain == "sociotechnical" else None,
        "world_archetype": world_archetype,
        "workers": workers,
        "episodes": episodes,
        "steps_per_episode": steps_per_episode,
        "forks_per_episode": forks_per_episode,
        "reset_seconds": round(t_reset, 4),
        "tool_calls_total": total_tool_calls,
        "tool_call_seconds": round(t_steps, 4),
        "tool_calls_per_second": round(total_tool_calls / max(1e-9, t_steps), 2),
        "forks_total": total_forks,
        "fork_seconds": round(t_forks, 4),
        "forks_per_second": round(total_forks / max(1e-9, t_forks), 2) if total_forks else 0.0,
        "replay_verified_rate": round(sum(int(ok) for ok in replays) / max(1, len(replays)), 4),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Parallel CPU & Ray/veRL rollout throughput benchmark for Sable Harbor"
    )
    parser.add_argument("--benchmark-local", action="store_true", default=True)
    parser.add_argument("--domain", choices=SUPPORTED_DOMAINS, default="sociotechnical")
    parser.add_argument("--lens", default="fraud_collusion")
    parser.add_argument("--world-archetype", default=None)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--episodes", type=int, default=8)
    parser.add_argument("--steps-per-episode", type=int, default=4)
    parser.add_argument("--forks-per-episode", type=int, default=4)
    args = parser.parse_args(argv)

    report = run_local_throughput_benchmark(
        domain=args.domain,
        lens=args.lens,
        world_archetype=args.world_archetype,
        workers=args.workers,
        episodes=args.episodes,
        steps_per_episode=args.steps_per_episode,
        forks_per_episode=args.forks_per_episode,
    )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
