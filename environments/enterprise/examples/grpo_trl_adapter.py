"""Reference GRPO / TRL rollout adapter over EnterpriseToolEnv.

Wraps ``EnterpriseToolEnv`` with:
1. Deterministic ``fork()`` prefix branching (uses native ``env.fork(step)`` when
   available in v0.6.0+, with an exact replay-from-transcript fallback for older envs).
2. Replay-backed verifiable rewards aligned with ``grading_contract.py``
   (failed or tampered episodes never yield positive reward).
3. Group-relative advantage computation for GRPO-style post-training.
4. Optional ``trl.GRPOTrainer`` reward-function factory with zero hard dependency
   on ``torch`` or ``trl``.

Usage:
    python environments/enterprise/examples/grpo_trl_adapter.py --demo
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sable_harbor_env.grading_contract import (
    FailureCode,
    build_reward_components,
    cap_failed_reward,
    ordered_failure_codes,
)
from sable_harbor_env.tool_env import SUPPORTED_DOMAINS, EnterpriseToolEnv


@dataclass
class BranchResult:
    """Outcome of a single replay-verified rollout branch."""

    branch_id: int
    fork_step: int
    tool_calls: int
    invalid_tool_calls: int
    terminated: bool
    success: bool
    raw_reward: float
    verified_reward: float
    advantage: float
    replay_verified: bool
    failure_codes: list[str]
    reward_components: dict[str, float]
    export_sha256: str
    transcript: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self, *, include_transcript: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "branch_id": self.branch_id,
            "fork_step": self.fork_step,
            "tool_calls": self.tool_calls,
            "invalid_tool_calls": self.invalid_tool_calls,
            "terminated": self.terminated,
            "success": self.success,
            "raw_reward": round(self.raw_reward, 8),
            "verified_reward": round(self.verified_reward, 8),
            "advantage": round(self.advantage, 8),
            "replay_verified": self.replay_verified,
            "failure_codes": self.failure_codes,
            "reward_components": self.reward_components,
            "export_sha256": self.export_sha256,
        }
        if include_transcript:
            payload["transcript"] = self.transcript
        return payload


def fork_env(env: EnterpriseToolEnv, step: int | None = None) -> EnterpriseToolEnv:
    """Branch an ``EnterpriseToolEnv`` at ``step`` tool calls.

    Uses native ``env.fork(step)`` when implemented; otherwise reconstructs an
    identical branch by replaying the prefix transcript onto a fresh environment.
    """
    target = len(env.transcript) if step is None else int(step)
    if target < 0 or target > len(env.transcript):
        raise ValueError(f"fork step {target} out of range [0, {len(env.transcript)}]")

    if target == len(env.transcript):
        return env.clone()

    native_fork = getattr(env, "fork", None)
    if callable(native_fork):
        try:
            return native_fork(target)
        except NotImplementedError:
            pass

    rebuilt = EnterpriseToolEnv(domain=env.domain, **env.config)
    for entry in env.transcript[:target]:
        rebuilt.call_tool(entry["tool"], entry["arguments"])
    return rebuilt


def compute_replay_verified_reward(env: EnterpriseToolEnv) -> dict[str, Any]:
    """Compute a strictly replay-verified reward bounded by ``grading_contract``."""
    grade = env.grade()
    exported = env.export()
    raw_reward = float(sum(float(entry.get("reward", 0.0)) for entry in env.transcript))
    success = bool(grade.get("success", False))
    failure_codes = list(grade.get("failure_codes") or [])
    budget_exhausted = bool(grade.get("budget_exhausted", False))
    milestones_completed = int(grade.get("milestones_completed", 0))
    milestones_total = int(grade.get("milestones_total", 0))

    try:
        replay_ok = bool(env.verify_underlying_replay())
    except Exception:
        replay_ok = False
        success = False
        failure_codes = ordered_failure_codes([*failure_codes, FailureCode.INVARIANT_VIOLATION])

    if not success or not env.terminated:
        if not env.terminated:
            failure_codes = ordered_failure_codes([*failure_codes, FailureCode.PREMATURE_FINISH])
        verified_reward, adjustment = cap_failed_reward(
            raw_reward,
            milestones_completed=milestones_completed,
            milestones_total=milestones_total,
            budget_exhausted=budget_exhausted,
        )
    else:
        verified_reward, adjustment = round(raw_reward, 8), 0.0

    components = grade.get("reward_components") or build_reward_components()
    return {
        "success": success and env.terminated and replay_ok,
        "replay_verified": replay_ok,
        "raw_reward": round(raw_reward, 8),
        "verified_reward": verified_reward,
        "terminal_adjustment": adjustment,
        "failure_codes": [] if (success and env.terminated and replay_ok) else failure_codes,
        "reward_components": components,
        "export_sha256": exported["sha256"],
    }


def compute_group_advantages(rewards: list[float], *, eps: float = 1e-8) -> list[float]:
    """Standard GRPO group-relative advantages: ``(r_i - mean) / (std + eps)``."""
    if not rewards:
        return []
    mean_r = sum(rewards) / len(rewards)
    var_r = sum((r - mean_r) ** 2 for r in rewards) / len(rewards)
    std_r = math.sqrt(var_r)
    if std_r < eps:
        return [0.0 for _ in rewards]
    return [round((r - mean_r) / (std_r + eps), 8) for r in rewards]


class GRPORolloutAdapter:
    """Reusable adapter connecting ``EnterpriseToolEnv`` to GRPO/TRL trainers."""

    def __init__(
        self,
        *,
        domain: str = "whole_company",
        env_config: dict[str, Any] | None = None,
        max_tool_calls: int = 120,
    ):
        if domain not in SUPPORTED_DOMAINS:
            raise ValueError(f"Unsupported domain: {domain}")
        self.domain = domain
        self.env_config = dict(env_config or {})
        self.max_tool_calls = int(max_tool_calls)

    def make_env(self, *, seed: int) -> EnterpriseToolEnv:
        cfg = {**self.env_config, "seed": seed}
        return EnterpriseToolEnv(domain=self.domain, **cfg)

    def rollout_group(
        self,
        base_env: EnterpriseToolEnv,
        policy_fn: Callable[[EnterpriseToolEnv, int, random.Random], tuple[str, dict[str, Any]]],
        *,
        group_size: int = 4,
        fork_step: int | None = None,
        rng_seed: int = 0,
    ) -> list[BranchResult]:
        """Branch ``group_size`` rollouts from ``base_env`` at ``fork_step`` and score them."""
        if group_size < 1:
            raise ValueError("group_size must be >= 1")
        step_idx = len(base_env.transcript) if fork_step is None else int(fork_step)
        branches: list[BranchResult] = []
        for branch_id in range(group_size):
            branch_env = fork_env(base_env, step_idx)
            rng = random.Random(f"grpo-branch:{rng_seed}:{step_idx}:{branch_id}")
            while not branch_env.terminated and branch_env.tool_calls < self.max_tool_calls:
                tool_name, tool_args = policy_fn(branch_env, branch_id, rng)
                branch_env.call_tool(tool_name, tool_args)
            scored = compute_replay_verified_reward(branch_env)
            branches.append(
                BranchResult(
                    branch_id=branch_id,
                    fork_step=step_idx,
                    tool_calls=branch_env.tool_calls,
                    invalid_tool_calls=branch_env.invalid_tool_calls,
                    terminated=branch_env.terminated,
                    success=scored["success"],
                    raw_reward=scored["raw_reward"],
                    verified_reward=scored["verified_reward"],
                    advantage=0.0,
                    replay_verified=scored["replay_verified"],
                    failure_codes=scored["failure_codes"],
                    reward_components=scored["reward_components"],
                    export_sha256=scored["export_sha256"],
                    transcript=list(branch_env.transcript),
                )
            )
        advantages = compute_group_advantages([b.verified_reward for b in branches])
        for branch, adv in zip(branches, advantages, strict=True):
            branch.advantage = adv
        return branches

    def make_trl_reward_fn(
        self,
        *,
        seed_key: str = "seed",
    ) -> Callable[..., list[float]]:
        """Return a TRL ``GRPOTrainer(reward_funcs=[...])`` compatible reward callable.

        Expects each completion to be either:
        - a JSON string containing a list of ``{"tool": ..., "arguments": ...}`` calls, or
        - a list of ``{"tool": ..., "arguments": ...}`` dicts.
        Invalid JSON / schema violations receive a capped non-positive failure reward.
        """

        def _reward_fn(
            prompts: list[Any],  # noqa: ARG001
            completions: list[Any],
            **kwargs: Any,
        ) -> list[float]:
            seeds = kwargs.get(seed_key) or [int(self.env_config.get("seed", 0))] * len(completions)
            rewards: list[float] = []
            for completion, seed in zip(completions, seeds, strict=False):
                try:
                    if isinstance(completion, str):
                        actions = json.loads(completion)
                    elif (
                        isinstance(completion, list)
                        and completion
                        and isinstance(completion[0], dict)
                    ):
                        content = completion[-1].get("content", "")
                        actions = json.loads(content) if isinstance(content, str) else completion
                    else:
                        actions = []
                    if not isinstance(actions, list):
                        raise ValueError("completion must decode to a list of tool calls")
                except (ValueError, TypeError, json.JSONDecodeError):
                    capped, _ = cap_failed_reward(-0.5, milestones_completed=0, milestones_total=1)
                    rewards.append(capped)
                    continue

                env = self.make_env(seed=int(seed))
                for call in actions[: self.max_tool_calls]:
                    if env.terminated:
                        break
                    if not isinstance(call, dict) or "tool" not in call:
                        continue
                    env.call_tool(str(call["tool"]), dict(call.get("arguments") or {}))
                rewards.append(compute_replay_verified_reward(env)["verified_reward"])
            return rewards

        return _reward_fn


def _demo_legal_policy(
    env: EnterpriseToolEnv,
    branch_id: int,
    rng: random.Random,
) -> tuple[str, dict[str, Any]]:
    """Deterministic demo policy: branch 0 uses reference action where available."""
    if env.domain == "sociotechnical":
        from sable_harbor_env.sociotechnical import DOMAIN_ASSESSMENT_CHOICES

        lens = str(env.config.get("lens", "workforce_stability"))
        choices = DOMAIN_ASSESSMENT_CHOICES[lens]
        if env.tool_calls < 3:
            seq_tools = [
                ("read_chat_channel", {"channel": "#aru-dispatch", "limit": 15}),
                ("inspect_directory", {"view": "requisitions"}),
                ("inspect_approval_pairs", {}),
            ]
            t_name, t_args = seq_tools[env.tool_calls % len(seq_tools)]
            if t_name in {t["function"]["name"] for t in env.tool_schemas()}:
                return t_name, t_args
            return "read_chat_channel", {"channel": "#general", "limit": 10}
        cited = sorted(env.world.observed_custody_ids)[:3]
        pick = choices[0] if branch_id == 0 else rng.choice(choices)
        return "submit_assessment", {
            "regime_assessment": pick,
            "risk_probability_6m": 0.1 if "benign" in pick or "healthy" in pick else 0.85,
            "cited_evidence_ids": cited,
            "clarification_questions": ["Awaiting cutoff close"]
            if pick == "ABSTAIN_OPEN_UNCERTAIN"
            else [],
        }
    legal_res = env.call_tool("list_legal_actions", {})
    legal = legal_res["output"].get("legal_actions") or []
    if env.domain == "whole_company":
        if branch_id == 0:
            from sable_harbor_env.whole_company import ACTIONS as WC_ACTIONS
            from sable_harbor_env.whole_company import reference_action

            obs = env.world.observation()
            return "execute_action", {"action_name": WC_ACTIONS[reference_action(obs)]}
        chosen = rng.choice(legal) if legal else "wait"
        return "execute_action", {"action_name": chosen}
    if legal:
        chosen = legal[0] if branch_id == 0 else rng.choice(legal)
        return "execute_action", {"action_name": chosen}
    return "get_status", {}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="GRPO/TRL rollout adapter for Sable Harbor")
    parser.add_argument("--domain", choices=SUPPORTED_DOMAINS, default="whole_company")
    parser.add_argument("--lens", default=None)
    parser.add_argument("--seed", type=int, default=5000)
    parser.add_argument("--periods", type=int, default=1)
    parser.add_argument("--group-size", type=int, default=4)
    parser.add_argument("--fork-step", type=int, default=2)
    parser.add_argument("--demo", action="store_true", help="Run a deterministic fork+GRPO demo")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    env_cfg: dict[str, Any] = {"periods": args.periods, "split": "test"}
    if args.domain == "sociotechnical" and args.lens:
        env_cfg["lens"] = args.lens
    adapter = GRPORolloutAdapter(
        domain=args.domain,
        env_config=env_cfg,
        max_tool_calls=200,
    )
    env = adapter.make_env(seed=args.seed)

    if args.demo:
        # Advance prefix steps before forking
        rng_prefix = random.Random(f"grpo-prefix:{args.seed}")
        while len(env.transcript) < args.fork_step and not env.terminated:
            name, params = _demo_legal_policy(env, 0, rng_prefix)
            env.call_tool(name, params)
        branches = adapter.rollout_group(
            env,
            _demo_legal_policy,
            group_size=args.group_size,
            fork_step=min(args.fork_step, len(env.transcript)),
            rng_seed=args.seed,
        )
        from sable_harbor_env.sociotechnical.rlvr import pass_at_k, pass_power_k

        n_b = len(branches)
        c_b = sum(1 for b in branches if b.success)
        summary = {
            "domain": args.domain,
            "lens": args.lens,
            "seed": args.seed,
            "periods": args.periods,
            "fork_step": min(args.fork_step, len(env.transcript)),
            "group_size": args.group_size,
            "native_fork_available": callable(getattr(env, "fork", None)),
            "all_replay_verified": all(b.replay_verified for b in branches),
            "pass_at_1": pass_at_k(n_b, c_b, 1),
            "pass_power_k": pass_power_k(n_b, c_b, min(2, n_b)),
            "branches": [b.to_dict() for b in branches],
        }
        text = json.dumps(summary, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text)
        print(text, end="")


if __name__ == "__main__":
    main()
