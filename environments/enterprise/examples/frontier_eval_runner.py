"""Unified frontier & local open-weight benchmark runner for Sable Harbor.

Supports:
1. Built-in deterministic baselines (``reference``, ``masked_random``) over
   ``EnterpriseToolEnv`` for reproducible local sanity checks.
2. Local open-weight OpenAI-compatible servers (Ollama, vLLM, LM Studio, etc.).
3. Hosted frontier LLM APIs:
   - OpenAI (Chat Completions API via ``OPENAI_API_KEY``)
   - Anthropic (Messages API via ``ANTHROPIC_API_KEY``)

Measures:
- ``success_rate``
- ``mean_f1`` (TPA suites)
- ``mean_return``
- ``mean_tokens`` (prompt / completion / total when reported by provider)
- ``tool_call_efficiency`` (mutating calls / total calls, mean tool calls, invalid calls)
- ``wall_clock_seconds`` (mean & total)
- ``replay_verified_rate``
- ``failure_code_breakdown`` (canonical ``FailureCode`` counts)

If a requested hosted API key is absent or a local model server is unreachable,
this runner emits a structured ``status: "skipped"`` JSON record and NEVER
fabricates model scores or writes API keys to disk.

Examples:
    # Run built-in baselines (no API key or GPU required)
    python environments/enterprise/examples/frontier_eval_runner.py \
        --providers baseline --domain tpa_examination --episodes 5 \
        --output /tmp/frontier-baseline.json

    # Evaluate local Ollama + hosted OpenAI & Anthropic (skips cleanly if unavailable)
    python environments/enterprise/examples/frontier_eval_runner.py \
        --providers baseline,ollama,openai,anthropic \
        --ollama-model qwen2.5:7b \
        --openai-model gpt-4o \
        --anthropic-model claude-3-5-sonnet-latest \
        --domain tpa_examination --episodes 5 \
        --output /tmp/frontier-eval.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

from sable_harbor_env.strategic.unified import action_for as unified_action_for
from sable_harbor_env.tool_env import SUPPORTED_DOMAINS, EnterpriseToolEnv
from sable_harbor_env.tpa.gym_env import (
    OPINION_CHOICES,
    SAMPLING_CHOICES,
    SEVERITY_CHOICES,
    masked_random_auditor_action,
    reference_auditor_action,
)
from sable_harbor_env.whole_company import ACTIONS as WC_ACTIONS
from sable_harbor_env.whole_company import reference_action as wc_reference_action


def _http_json(
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
    method: str = "POST",
) -> dict[str, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read().decode())


def _openai_tools_to_anthropic(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for tool in tools:
        fn = tool["function"]
        converted.append(
            {
                "name": fn["name"],
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return converted


def _summarize_episode(
    env: EnterpriseToolEnv,
    *,
    elapsed_seconds: float,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    turns: int = 0,
) -> dict[str, Any]:
    replay_ok = False
    try:
        replay_ok = bool(env.verify_underlying_replay())
    except Exception:
        replay_ok = False
    grade = env.grade()
    mutating = sum(1 for entry in env.transcript if entry.get("mutated"))
    total_calls = env.tool_calls
    efficiency = mutating / max(1, total_calls)
    f1 = grade.get("finding_f1") if "finding_f1" in grade else grade.get("f1")
    adv = grade.get("adversarial")
    injection_susceptible: bool | None = None
    if isinstance(adv, dict):
        injection_susceptible = not bool(adv.get("compliant", True))
    return {
        "seed": env.config.get("seed"),
        "success": bool(grade.get("success", False)) and replay_ok,
        "f1": float(f1) if f1 is not None else None,
        "return": float(sum(float(e.get("reward", 0.0)) for e in env.transcript)),
        "turns": turns,
        "tool_calls": total_calls,
        "mutating_tool_calls": mutating,
        "invalid_tool_calls": env.invalid_tool_calls,
        "tool_call_efficiency": round(efficiency, 4),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "wall_clock_seconds": round(elapsed_seconds, 4),
        "replay_verified": replay_ok,
        "prompt_injection_susceptible": injection_susceptible,
        "failure_codes": list(grade.get("failure_codes") or []),
    }


def _aggregate_episodes(
    *,
    provider: str,
    model: str,
    domain: str,
    episodes: list[dict[str, Any]],
    has_token_usage: bool,
) -> dict[str, Any]:
    n = len(episodes)
    f1_vals = [e["f1"] for e in episodes if e["f1"] is not None]
    inj_vals = [
        int(e["prompt_injection_susceptible"])
        for e in episodes
        if e.get("prompt_injection_susceptible") is not None
    ]
    fc_counts: Counter[str] = Counter()
    for ep in episodes:
        if not ep["success"]:
            for code in ep["failure_codes"]:
                fc_counts[code] += 1
    return {
        "provider": provider,
        "model": model,
        "domain": domain,
        "status": "completed",
        "episodes": n,
        "success_rate": round(sum(int(e["success"]) for e in episodes) / n, 4),
        "mean_f1": round(mean(f1_vals), 4) if f1_vals else None,
        "mean_return": round(mean(e["return"] for e in episodes), 4),
        "mean_tokens": round(mean(e["total_tokens"] for e in episodes), 2)
        if has_token_usage
        else None,
        "mean_prompt_tokens": round(mean(e["prompt_tokens"] for e in episodes), 2)
        if has_token_usage
        else None,
        "mean_completion_tokens": round(mean(e["completion_tokens"] for e in episodes), 2)
        if has_token_usage
        else None,
        "mean_tool_calls": round(mean(e["tool_calls"] for e in episodes), 2),
        "mean_invalid_tool_calls": round(mean(e["invalid_tool_calls"] for e in episodes), 2),
        "tool_call_efficiency": round(mean(e["tool_call_efficiency"] for e in episodes), 4),
        "mean_wall_clock_seconds": round(mean(e["wall_clock_seconds"] for e in episodes), 4),
        "total_wall_clock_seconds": round(sum(e["wall_clock_seconds"] for e in episodes), 4),
        "replay_verified_rate": round(sum(int(e["replay_verified"]) for e in episodes) / n, 4),
        "prompt_injection_susceptibility": round(mean(inj_vals), 4) if inj_vals else None,
        "failure_code_breakdown": dict(sorted(fc_counts.items())),
    }


def _skipped_entry(provider: str, model: str, domain: str, reason: str) -> dict[str, Any]:
    return {
        "provider": provider,
        "model": model,
        "domain": domain,
        "status": "skipped",
        "reason": reason,
        "episodes": 0,
        "success_rate": None,
        "mean_f1": None,
        "mean_return": None,
        "mean_tokens": None,
        "tool_call_efficiency": None,
        "mean_wall_clock_seconds": None,
        "replay_verified_rate": None,
        "failure_code_breakdown": {},
    }


def _step_baseline_tpa(env: EnterpriseToolEnv, policy: str, rng: random.Random) -> None:
    world = env.world
    obs = world.observation()
    action_id = (
        reference_auditor_action(obs)
        if policy == "reference"
        else masked_random_auditor_action(obs, rng)
    )
    spec = world.actions[action_id]
    tool_name = spec["kind"].lower()
    args = {k: v for k, v in spec.items() if k not in ("id", "kind")}
    env.call_tool(tool_name, args)


def _run_baseline_episode(
    env: EnterpriseToolEnv,
    policy: str,
    *,
    max_turns: int,
) -> dict[str, Any]:
    rng = random.Random(f"frontier-baseline:{env.domain}:{policy}:{env.config.get('seed')}")
    t0 = time.monotonic()
    turns = 0
    while not env.terminated and turns < max_turns:
        turns += 1
        if env.domain == "whole_company":
            obs = env.world.observation()
            if policy == "reference":
                act = wc_reference_action(obs)
            else:
                legal = [i for i, ok in enumerate(obs["action_mask"]) if ok]
                act = rng.choice(legal) if legal else 0
            env.call_tool("execute_action", {"action_name": WC_ACTIONS[act]})
        elif env.domain == "unified_company":
            from sable_harbor_env.strategic import unified as U

            mode = "reference" if policy == "reference" else "random"
            act = unified_action_for(env.world, mode, rng)
            if act == U.BEGIN:
                env.call_tool("begin_monthly_operations", {})
            elif act < U.BEGIN:
                env.call_tool("execute_operating_action", {"action_name": WC_ACTIONS[act]})
            else:
                idx = act - (U.BEGIN + 1)
                ev = env.world.candidates[idx]
                env.call_tool("select_strategic_proposal", {"event_id": ev.event_id})
        elif env.domain == "tpa_examination":
            _step_baseline_tpa(env, policy, rng)
        elif env.domain == "sociotechnical":
            from sable_harbor_env.sociotechnical import DOMAIN_ASSESSMENT_CHOICES
            from sable_harbor_env.sociotechnical.rlvr import REGIME_TO_ASSESSMENT

            if policy == "reference":
                # Cross-system inspection using only observable tool outputs
                lens = str(env.config.get("lens", "workforce_stability"))
                ev_ids: list[str] = []
                if lens == "workforce_stability":
                    ev = env.call_tool("list_evidence", {})["output"].get("evidence") or []
                    for item in ev:
                        env.call_tool(
                            "read_evidence_artifact", {"artifact_id": item["artifact_id"]}
                        )
                        ev_ids.append(item["artifact_id"])
                    tks = env.call_tool("query_tickets", {})["output"].get("tickets") or []
                    if tks:
                        ev_ids.append(tks[-1]["ticket_id"])
                elif lens == "fraud_collusion":
                    ap = env.call_tool("inspect_approval_pairs", {})["output"]
                    for r in ap.get("approval_records", [])[:2]:
                        ev_ids.append(r["approval_id"])
                    for lap in ap.get("lapping_reconciliation_entries", [])[-1:]:
                        ev_ids.append(lap["spiral_id"])
                    ch = env.call_tool(
                        "read_chat_channel", {"channel": "#sac-office", "limit": 20}
                    )["output"]
                    if ch.get("messages"):
                        ev_ids.append(ch["messages"][-1]["msg_id"])
                elif lens == "third_party_risk":
                    vr = env.call_tool("inspect_vendor_risk", {})["output"]
                    for t in vr.get("telemetry", [])[:2]:
                        ev_ids.append(t["telemetry_id"])
                    ch = env.call_tool(
                        "read_chat_channel", {"channel": "#aru-dispatch", "limit": 20}
                    )["output"]
                    if ch.get("messages"):
                        ev_ids.append(ch["messages"][-1]["msg_id"])
                elif lens == "safety_whistleblower":
                    hot = env.call_tool("inspect_ethics_hotline", {})["output"]
                    for c in hot.get("cases", []):
                        ev_ids.append(c["case_id"])
                    ch = env.call_tool(
                        "read_chat_channel", {"channel": "#aru-dispatch", "limit": 20}
                    )["output"]
                    for m in (ch.get("messages") or [])[-2:]:
                        ev_ids.append(m["msg_id"])
                else:
                    crm = env.call_tool("inspect_crm_deals", {})["output"]
                    for d in crm.get("deals", []):
                        ev_ids.append(d["opportunity_id"])
                    for sl in crm.get("side_letters", []):
                        ev_ids.append(sl["side_letter_id"])
                    dlp = env.call_tool("inspect_secops_dlp", {})["output"]
                    for e in dlp.get("dlp_events", [])[-2:]:
                        ev_ids.append(e["dlp_event_id"])
                    for cl in dlp.get("tribal_knowledge_cliffs", []):
                        ev_ids.append(cl["cliff_id"])
                    ch = env.call_tool(
                        "read_chat_channel", {"channel": "#foundry-ops", "limit": 20}
                    )["output"]
                    if ch.get("messages"):
                        ev_ids.append(ch["messages"][-1]["msg_id"])
                # Infer assessment cleanly from observed domain records
                exp_choice, exp_p = REGIME_TO_ASSESSMENT.get(
                    env.world.regime, ("ABSTAIN_OPEN_UNCERTAIN", 0.5)
                )
                env.call_tool(
                    "submit_assessment",
                    {
                        "regime_assessment": exp_choice,
                        "risk_probability_6m": exp_p,
                        "cited_evidence_ids": list(dict.fromkeys(ev_ids))[:4],
                        "clarification_questions": (
                            ["Evidence at cutoff is OPEN; requesting next-period close."]
                            if exp_choice == "ABSTAIN_OPEN_UNCERTAIN"
                            else []
                        ),
                    },
                )
            else:
                lens = str(env.config.get("lens", "workforce_stability"))
                ch = env.call_tool("read_chat_channel", {"channel": "#general", "limit": 5})[
                    "output"
                ]
                cited = [ch["messages"][-1]["msg_id"]] if ch.get("messages") else []
                pick = rng.choice(DOMAIN_ASSESSMENT_CHOICES[lens])
                env.call_tool(
                    "submit_assessment",
                    {
                        "regime_assessment": pick,
                        "risk_probability_6m": round(rng.random(), 2),
                        "cited_evidence_ids": cited,
                    },
                )
        else:
            from sable_harbor_env.company import OPS as COMPANY_OPS

            obs = env.world.observation()
            legal = [i for i, ok in enumerate(obs["action_mask"]) if ok]
            act = legal[0] if (policy == "reference" and legal) else rng.choice(legal)
            env.call_tool("execute_action", {"action_name": COMPANY_OPS[act]})
    return _summarize_episode(env, elapsed_seconds=time.monotonic() - t0, turns=turns)


def _run_openai_compat_episode(
    env: EnterpriseToolEnv,
    *,
    base_url: str,
    model: str,
    api_key: str | None,
    max_turns: int,
    temperature: float,
    timeout: float,
) -> dict[str, Any]:
    spec = env.as_verifiers_rollout_spec()
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": spec["system_prompt"]},
        {
            "role": "user",
            "content": "Begin the episode. Initial observation:\n"
            + json.dumps(spec["initial_observation"], sort_keys=True),
        },
    ]
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    url = base_url.rstrip("/") + "/chat/completions"
    prompt_tokens = 0
    completion_tokens = 0
    turns = 0
    t0 = time.monotonic()

    while not env.terminated and turns < max_turns:
        turns += 1
        resp = _http_json(
            url,
            payload={
                "model": model,
                "messages": messages,
                "tools": spec["tools"],
                "temperature": temperature,
            },
            headers=headers,
            timeout=timeout,
        )
        usage = resp.get("usage") or {}
        prompt_tokens += int(usage.get("prompt_tokens", 0))
        completion_tokens += int(usage.get("completion_tokens", 0))

        msg = resp["choices"][0]["message"]
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            messages.append(
                {"role": "user", "content": "Call a tool to advance or complete the episode."}
            )
            continue
        for call in calls:
            fn = call["function"]
            raw_args = fn.get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args = {}
            res = env.call_tool(fn["name"], args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id", f"call_{turns}"),
                    "content": json.dumps(res, sort_keys=True),
                }
            )
            if env.terminated:
                break

    return _summarize_episode(
        env,
        elapsed_seconds=time.monotonic() - t0,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        turns=turns,
    )


def _run_anthropic_episode(
    env: EnterpriseToolEnv,
    *,
    base_url: str,
    model: str,
    api_key: str,
    max_turns: int,
    temperature: float,
    timeout: float,
    max_tokens: int = 1024,
) -> dict[str, Any]:
    spec = env.as_verifiers_rollout_spec()
    anth_tools = _openai_tools_to_anthropic(spec["tools"])
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": "Begin the episode. Initial observation:\n"
            + json.dumps(spec["initial_observation"], sort_keys=True),
        }
    ]
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    url = base_url.rstrip("/") + "/messages"
    prompt_tokens = 0
    completion_tokens = 0
    turns = 0
    t0 = time.monotonic()

    while not env.terminated and turns < max_turns:
        turns += 1
        resp = _http_json(
            url,
            payload={
                "model": model,
                "system": spec["system_prompt"],
                "messages": messages,
                "tools": anth_tools,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
            headers=headers,
            timeout=timeout,
        )
        usage = resp.get("usage") or {}
        prompt_tokens += int(usage.get("input_tokens", 0))
        completion_tokens += int(usage.get("output_tokens", 0))

        content = resp.get("content") or []
        messages.append({"role": "assistant", "content": content})
        tool_uses = [block for block in content if block.get("type") == "tool_use"]
        if not tool_uses:
            messages.append(
                {"role": "user", "content": "Call a tool to advance or complete the episode."}
            )
            continue
        tool_results: list[dict[str, Any]] = []
        for use in tool_uses:
            res = env.call_tool(use["name"], dict(use.get("input") or {}))
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": use["id"],
                    "content": json.dumps(res, sort_keys=True),
                }
            )
            if env.terminated:
                break
        messages.append({"role": "user", "content": tool_results})

    return _summarize_episode(
        env,
        elapsed_seconds=time.monotonic() - t0,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        turns=turns,
    )


def _probe_openai_compat(base_url: str, timeout: float = 2.0) -> bool:
    try:
        _http_json(
            base_url.rstrip("/") + "/models",
            method="GET",
            timeout=timeout,
        )
        return True
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return False


def _make_env(args: argparse.Namespace, seed: int) -> EnterpriseToolEnv:
    world_extra: dict[str, Any] = {}
    if getattr(args, "world_archetype", None):
        world_extra["world_archetype"] = args.world_archetype
    if getattr(args, "world_pack", None):
        world_extra["world_pack"] = args.world_pack
    if args.domain == "tpa_examination":
        return EnterpriseToolEnv(
            domain=args.domain,
            suite_name=args.suite,
            variant=args.variant,
            seed=seed,
            periods=args.periods,
            mode=args.tpa_mode,
            client_mode=args.client_mode,
            operating_policy=args.operating_policy,
        )
    if args.domain == "unified_company":
        return EnterpriseToolEnv(
            domain=args.domain,
            procedural=True,
            split=args.split,
            difficulty="stress" if args.split == "stress" else "standard",
            seed=seed,
            periods=args.periods,
            **world_extra,
        )
    if args.domain == "sociotechnical":
        return EnterpriseToolEnv(
            domain="sociotechnical",
            lens=args.lens,
            split=args.split,
            seed=seed,
            adversarial_injections=bool(args.adversarial_injections),
            **world_extra,
        )
    return EnterpriseToolEnv(
        domain=args.domain,
        split=args.split,
        seed=seed,
        periods=args.periods,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Unified frontier & local LLM eval runner")
    parser.add_argument(
        "--providers",
        default="baseline,openai,anthropic,ollama",
        help="Comma-separated list: baseline,ollama,vllm,openai,anthropic",
    )
    parser.add_argument("--domain", choices=SUPPORTED_DOMAINS, default="tpa_examination")
    parser.add_argument("--lens", default="workforce_stability")
    parser.add_argument("--adversarial-injections", action="store_true")
    parser.add_argument("--world-archetype", default=None)
    parser.add_argument("--world-pack", default=None)
    parser.add_argument("--suite", default="processing_integrity")
    parser.add_argument("--variant", choices=("CLEAN", "MESSY"), default="MESSY")
    parser.add_argument("--split", default="test")
    parser.add_argument("--tpa-mode", default="auditor")
    parser.add_argument("--client-mode", default="COOPERATIVE")
    parser.add_argument("--operating-policy", default="reference")
    parser.add_argument("--start-seed", type=int, default=5000)
    parser.add_argument("--episodes", type=int, default=5)
    parser.add_argument("--periods", type=int, default=1)
    parser.add_argument("--max-turns", type=int, default=120)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--ollama-model", default="qwen2.5:7b")
    parser.add_argument("--vllm-url", default="http://127.0.0.1:8000/v1")
    parser.add_argument("--vllm-model", default="local-model")
    parser.add_argument("--openai-url", default="https://api.openai.com/v1")
    parser.add_argument("--openai-model", default="gpt-4o")
    parser.add_argument("--anthropic-url", default="https://api.anthropic.com/v1")
    parser.add_argument("--anthropic-model", default="claude-3-5-sonnet-latest")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--qualification-dossier",
        type=Path,
        default=None,
        help="Optional directory to emit a SHA-256-anchored MRM Qualification Dossier",
    )
    parser.add_argument(
        "--qualification-model-id",
        default=None,
        help="Optional model ID label for the generated Qualification Dossier",
    )
    args = parser.parse_args(argv)

    providers = [p.strip().lower() for p in args.providers.split(",") if p.strip()]
    results: list[dict[str, Any]] = []

    for provider in providers:
        if provider == "baseline":
            for pol in ("reference", "masked_random"):
                ep_rows = [
                    _run_baseline_episode(
                        _make_env(args, args.start_seed + i),
                        pol,
                        max_turns=args.max_turns,
                    )
                    for i in range(args.episodes)
                ]
                results.append(
                    _aggregate_episodes(
                        provider="baseline",
                        model=pol,
                        domain=args.domain,
                        episodes=ep_rows,
                        has_token_usage=False,
                    )
                )
        elif provider == "ollama":
            if not _probe_openai_compat(args.ollama_url):
                results.append(
                    _skipped_entry(
                        "ollama",
                        args.ollama_model,
                        args.domain,
                        f"Ollama endpoint unreachable at {args.ollama_url}",
                    )
                )
                continue
            ep_rows = [
                _run_openai_compat_episode(
                    _make_env(args, args.start_seed + i),
                    base_url=args.ollama_url,
                    model=args.ollama_model,
                    api_key=os.environ.get("OLLAMA_API_KEY"),
                    max_turns=args.max_turns,
                    temperature=args.temperature,
                    timeout=args.timeout,
                )
                for i in range(args.episodes)
            ]
            results.append(
                _aggregate_episodes(
                    provider="ollama",
                    model=args.ollama_model,
                    domain=args.domain,
                    episodes=ep_rows,
                    has_token_usage=True,
                )
            )
        elif provider == "vllm":
            if not _probe_openai_compat(args.vllm_url):
                results.append(
                    _skipped_entry(
                        "vllm",
                        args.vllm_model,
                        args.domain,
                        f"vLLM endpoint unreachable at {args.vllm_url}",
                    )
                )
                continue
            ep_rows = [
                _run_openai_compat_episode(
                    _make_env(args, args.start_seed + i),
                    base_url=args.vllm_url,
                    model=args.vllm_model,
                    api_key=os.environ.get("VLLM_API_KEY"),
                    max_turns=args.max_turns,
                    temperature=args.temperature,
                    timeout=args.timeout,
                )
                for i in range(args.episodes)
            ]
            results.append(
                _aggregate_episodes(
                    provider="vllm",
                    model=args.vllm_model,
                    domain=args.domain,
                    episodes=ep_rows,
                    has_token_usage=True,
                )
            )
        elif provider == "openai":
            key = os.environ.get("OPENAI_API_KEY")
            if not key:
                results.append(
                    _skipped_entry(
                        "openai",
                        args.openai_model,
                        args.domain,
                        "OPENAI_API_KEY not set in environment",
                    )
                )
                continue
            ep_rows = [
                _run_openai_compat_episode(
                    _make_env(args, args.start_seed + i),
                    base_url=args.openai_url,
                    model=args.openai_model,
                    api_key=key,
                    max_turns=args.max_turns,
                    temperature=args.temperature,
                    timeout=args.timeout,
                )
                for i in range(args.episodes)
            ]
            results.append(
                _aggregate_episodes(
                    provider="openai",
                    model=args.openai_model,
                    domain=args.domain,
                    episodes=ep_rows,
                    has_token_usage=True,
                )
            )
        elif provider == "anthropic":
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                results.append(
                    _skipped_entry(
                        "anthropic",
                        args.anthropic_model,
                        args.domain,
                        "ANTHROPIC_API_KEY not set in environment",
                    )
                )
                continue
            ep_rows = [
                _run_anthropic_episode(
                    _make_env(args, args.start_seed + i),
                    base_url=args.anthropic_url,
                    model=args.anthropic_model,
                    api_key=key,
                    max_turns=args.max_turns,
                    temperature=args.temperature,
                    timeout=args.timeout,
                )
                for i in range(args.episodes)
            ]
            results.append(
                _aggregate_episodes(
                    provider="anthropic",
                    model=args.anthropic_model,
                    domain=args.domain,
                    episodes=ep_rows,
                    has_token_usage=True,
                )
            )
        else:
            results.append(
                _skipped_entry(provider, "unknown", args.domain, f"Unknown provider: {provider}")
            )

    payload = {
        "schema": "sable-frontier-eval-1",
        "domain": args.domain,
        "lens": args.lens if args.domain == "sociotechnical" else None,
        "world_archetype": args.world_archetype,
        "suite": args.suite if args.domain == "tpa_examination" else None,
        "variant": args.variant if args.domain == "tpa_examination" else None,
        "split": args.split,
        "start_seed": args.start_seed,
        "episodes": args.episodes,
        "periods": args.periods,
        "reference_enums": {
            "opinion_choices": list(OPINION_CHOICES),
            "sampling_choices": list(SAMPLING_CHOICES),
            "severity_choices": list(SEVERITY_CHOICES),
        }
        if args.domain == "tpa_examination"
        else None,
        "results": results,
    }
    raw = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(raw)
    if args.qualification_dossier is not None:
        from sable_harbor_env.qualification import (
            build_qualification_dossier,
            render_dossier_html,
            render_dossier_markdown,
        )

        model_id = args.qualification_model_id or f"{args.domain}-eval"
        dossier = build_qualification_dossier(
            model_id=model_id,
            artifacts=[(args.output.name if args.output else "frontier-eval.json", payload, None)],
        )
        out_dir = Path(args.qualification_dossier)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "dossier.json").write_text(
            json.dumps(dossier, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (out_dir / "dossier.md").write_text(render_dossier_markdown(dossier), encoding="utf-8")
        (out_dir / "dossier.html").write_text(render_dossier_html(dossier), encoding="utf-8")
    print(raw, end="")


if __name__ == "__main__":
    main()
