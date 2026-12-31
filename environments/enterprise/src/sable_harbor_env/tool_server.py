"""HTTP /v5 API for typed JSON-Schema tool-use RLVR episodes.

Follows the exact manager/actor bearer separation, SQLite persistence,
ActiveEpisodeCache O(1) stepping, idempotent ``request_id``, stale-step 409
detection, and exact underlying replay established by /v1-/v4.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Literal

from fastapi import Depends, HTTPException
from pydantic import Field

from ._server_store import EpisodeBackend, EpisodeStore, Strict
from .metrics import MetricsRegistry, log_event
from .tool_env import SUPPORTED_DOMAINS, TOOL_ENV_VERSION, EnterpriseToolEnv


class ToolEpisodeCreate(Strict):
    domain: Literal[
        "company", "whole_company", "unified_company", "tpa_examination", "sociotechnical"
    ] = "tpa_examination"
    seed: int = Field(default=0, ge=0, lt=2**31)
    split: Literal["train", "validation", "test", "stress", "ood"] = "test"
    periods: int = Field(default=3, ge=1, le=12)
    task: str = "company_close"
    role: str = "controller"
    suite_name: str = "processing_integrity"
    variant: Literal["CLEAN", "MESSY"] = "MESSY"
    mode: Literal["auditor", "dual"] = "auditor"
    client_mode: Literal["COOPERATIVE", "DELAYED", "PARTIAL"] = "COOPERATIVE"
    operating_policy: Literal["reference", "adversarial"] = "reference"
    mask_mode: Literal["full", "role_only", "none"] = "full"
    procedural: bool = False
    difficulty: Literal["standard", "stress", "ood"] = "standard"
    edition: dict[str, Any] | None = None
    lens: (
        Literal[
            "workforce_stability",
            "fraud_collusion",
            "third_party_risk",
            "safety_whistleblower",
            "commercial_insider",
        ]
        | None
    ) = None
    regime: str | None = None
    observer_id: str = "P015"
    close_workday: int = Field(default=3, ge=1, le=31)
    adversarial_injections: bool = False
    multimodal_artifacts: bool = False
    world_archetype: (
        Literal[
            "sable_harbor_reference",
            "enterprise_b2b_saas",
            "healthcare_life_sciences",
            "regional_financial_services",
            "regulated_infrastructure",
        ]
        | None
    ) = None
    world_pack: dict[str, Any] | None = None


class ToolCallBody(Strict):
    tool_name: str = Field(min_length=1, max_length=80)
    arguments: dict[str, Any] = Field(default_factory=dict)
    expected_step: int = Field(ge=0, lt=100000)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class ToolForkBody(Strict):
    step: int = Field(ge=0, lt=100000)


class ToolBatchCreateBody(Strict):
    episodes: list[ToolEpisodeCreate] = Field(min_length=1, max_length=64)


class ToolBatchCallItem(Strict):
    episode_id: str = Field(min_length=1, max_length=64)
    tool_name: str = Field(min_length=1, max_length=80)
    arguments: dict[str, Any] = Field(default_factory=dict)
    expected_step: int = Field(ge=0, lt=100000)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class ToolBatchCallBody(Strict):
    calls: list[ToolBatchCallItem] = Field(min_length=1, max_length=128)


def _rebuild_tool_env(record: dict[str, Any]) -> EnterpriseToolEnv:
    env = EnterpriseToolEnv(domain=record["domain"], **record["config"])
    for item in record.get("transcript", []):
        env.call_tool(item["tool"], item["arguments"])
    env.verify_underlying_replay()
    return env


def _create_env_from_spec(body: ToolEpisodeCreate) -> EnterpriseToolEnv:
    kwargs: dict[str, Any] = {
        "seed": body.seed,
        "split": body.split,
        "periods": body.periods,
        "task": body.task,
        "role": body.role,
        "suite_name": body.suite_name,
        "variant": body.variant,
        "mode": body.mode,
        "client_mode": body.client_mode,
        "operating_policy": body.operating_policy,
        "mask_mode": body.mask_mode,
        "procedural": body.procedural,
        "difficulty": body.difficulty,
        "edition": body.edition,
    }
    if body.world_archetype is not None:
        kwargs["world_archetype"] = body.world_archetype
    if body.world_pack is not None:
        kwargs["world_pack"] = body.world_pack
    if body.domain == "sociotechnical":
        kwargs["observer_id"] = body.observer_id
        kwargs["close_workday"] = body.close_workday
        kwargs["adversarial_injections"] = body.adversarial_injections
        kwargs["multimodal_artifacts"] = body.multimodal_artifacts
        if body.lens is not None:
            kwargs["lens"] = body.lens
        if body.regime is not None:
            kwargs["regime"] = body.regime
    return EnterpriseToolEnv(domain=body.domain, **kwargs)


def install_tool_api(
    app,
    connect,
    manager,
    bearer,
    max_episodes,
    *,
    backend: EpisodeBackend | None = None,
    metrics: MetricsRegistry | None = None,
    audit_logger: logging.Logger | None = None,
):
    store = EpisodeStore(
        namespace="v5",
        episodes_table="tool_episodes",
        requests_table="tool_requests",
        replay_fn=_rebuild_tool_env,
        max_episodes=max_episodes,
        cache=getattr(app.state, "episode_cache", None),
        head_key="sha256",
        head_of=lambda env, exported: (
            exported["sha256"] if exported is not None else env.export()["sha256"]
        ),
        unavailable_detail="tool episode unavailable",
        quota_detail="tool episode quota reached",
        backend=backend,
    )
    store.init_tables(connect)
    agent_auth = Depends(bearer)

    @app.get("/v5/catalog", dependencies=[Depends(manager)])
    def tool_catalog():
        return {
            "version": TOOL_ENV_VERSION,
            "domains": list(SUPPORTED_DOMAINS),
            "classification": "SCENARIO_NOT_COMPANY_CANON",
        }

    @app.post("/v5/tool-episodes", dependencies=[Depends(manager)], status_code=201)
    def tool_create(body: ToolEpisodeCreate):
        try:
            env = _create_env_from_spec(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with connect() as db:
            store.backend.begin_write(db)
            episode_id, token, _ = store.insert(db, env)
        if metrics is not None:
            metrics.record_episode_created(env.domain)
        if audit_logger is not None:
            log_event(
                audit_logger,
                "episode_created",
                namespace="v5",
                domain=env.domain,
                episode_id=episode_id,
            )
        return {
            "episode_id": episode_id,
            "agent_token": token,
            "step": env.tool_calls,
            "tools": env.tool_schemas(),
            "observation": env.observation(),
        }

    @app.get("/v5/tool-episodes/{episode_id}")
    def tool_observe(episode_id: str, token=agent_auth):
        with connect() as db:
            env = store.get(db, episode_id, token)
        return {
            "step": env.tool_calls,
            "terminated": env.terminated,
            "tools": env.tool_schemas(),
            "observation": env.observation(),
        }

    @app.post("/v5/tool-episodes/{episode_id}/tool-call")
    def tool_call(episode_id: str, body: ToolCallBody, token=agent_auth):
        t0 = time.perf_counter()
        encoded = body.model_dump_json()
        with connect() as db:
            store.backend.begin_write(db)
            env = store.get(db, episode_id, token)
            prior = store.check_request(db, episode_id, body.request_id, encoded)
            if prior is not None:
                return prior
            if body.expected_step != env.tool_calls:
                raise HTTPException(409, "stale tool episode step")
            res = env.call_tool(body.tool_name, body.arguments)
            res["call_step"] = env.tool_calls
            store.commit_step(db, episode_id, env, body.request_id, encoded, res)
        if metrics is not None:
            metrics.record_step(env.domain, latency_seconds=time.perf_counter() - t0)
            metrics.record_tool_call(
                env.domain, valid=bool((res.get("output") or {}).get("ok", True))
            )
        return res

    @app.get("/v5/manage/tool-episodes/{episode_id}", dependencies=[Depends(manager)])
    def tool_export(episode_id: str):
        with connect() as db:
            env = store.get(db, episode_id, verify_replay=True)
        if audit_logger is not None:
            log_event(
                audit_logger,
                "episode_exported",
                namespace="v5",
                domain=env.domain,
                episode_id=episode_id,
            )
        return env.export()

    @app.post(
        "/v5/manage/tool-episodes/{episode_id}/fork",
        dependencies=[Depends(manager)],
        status_code=201,
    )
    def tool_fork(episode_id: str, body: ToolForkBody):
        with connect() as db:
            store.backend.begin_write(db)
            parent = store.get(db, episode_id, verify_replay=True)
            parent_record = parent.export()
            transcript = parent_record["transcript"]
            if body.step > len(transcript):
                raise HTTPException(422, "Invalid tool fork step")
            child = EnterpriseToolEnv(domain=parent_record["domain"], **parent_record["config"])
            for item in transcript[: body.step]:
                child.call_tool(item["tool"], item["arguments"])
            child_id, token, _ = store.insert(db, child)
        if metrics is not None:
            metrics.record_episode_created(child.domain)
        return {
            "episode_id": child_id,
            "agent_token": token,
            "parent_episode_id": episode_id,
            "fork_step": body.step,
            "step": child.tool_calls,
            "tools": child.tool_schemas(),
            "observation": child.observation(),
        }

    @app.post("/v5/batch/create", dependencies=[Depends(manager)], status_code=201)
    def tool_batch_create(body: ToolBatchCreateBody):
        envs: list[EnterpriseToolEnv] = []
        for spec in body.episodes:
            try:
                envs.append(_create_env_from_spec(spec))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        created: list[dict[str, Any]] = []
        with connect() as db:
            store.backend.begin_write(db)
            current = store.backend.count(db, store.episodes_table)
            if current + len(envs) > max_episodes:
                raise HTTPException(429, store.quota_detail)
            for env in envs:
                episode_id, token, _ = store.insert(db, env)
                if metrics is not None:
                    metrics.record_episode_created(env.domain)
                created.append(
                    {
                        "episode_id": episode_id,
                        "agent_token": token,
                        "domain": env.domain,
                        "step": env.tool_calls,
                        "tools": env.tool_schemas(),
                        "observation": env.observation(),
                    }
                )
        if audit_logger is not None:
            log_event(audit_logger, "batch_episodes_created", namespace="v5", count=len(created))
        return {"episodes": created, "count": len(created)}

    @app.post("/v5/batch/call", dependencies=[Depends(manager)])
    def tool_batch_call(body: ToolBatchCallBody):
        results: list[dict[str, Any]] = []
        with connect() as db:
            store.backend.begin_write(db)
            for item in body.calls:
                t0 = time.perf_counter()
                encoded = item.model_dump_json()
                try:
                    env = store.get(db, item.episode_id)
                    prior = store.check_request(db, item.episode_id, item.request_id, encoded)
                    if prior is not None:
                        results.append(
                            {
                                "episode_id": item.episode_id,
                                "request_id": item.request_id,
                                "ok": True,
                                "status_code": 200,
                                "result": prior,
                            }
                        )
                        continue
                    if item.expected_step != env.tool_calls:
                        results.append(
                            {
                                "episode_id": item.episode_id,
                                "request_id": item.request_id,
                                "ok": False,
                                "status_code": 409,
                                "error": "stale tool episode step",
                            }
                        )
                        continue
                    res = env.call_tool(item.tool_name, item.arguments)
                    res["call_step"] = env.tool_calls
                    store.commit_step(db, item.episode_id, env, item.request_id, encoded, res)
                    if metrics is not None:
                        metrics.record_step(env.domain, latency_seconds=time.perf_counter() - t0)
                        metrics.record_tool_call(
                            env.domain, valid=bool((res.get("output") or {}).get("ok", True))
                        )
                    results.append(
                        {
                            "episode_id": item.episode_id,
                            "request_id": item.request_id,
                            "ok": True,
                            "status_code": 200,
                            "result": res,
                        }
                    )
                except HTTPException as exc:
                    results.append(
                        {
                            "episode_id": item.episode_id,
                            "request_id": item.request_id,
                            "ok": False,
                            "status_code": exc.status_code,
                            "error": exc.detail,
                        }
                    )
        return {"results": results, "count": len(results)}
