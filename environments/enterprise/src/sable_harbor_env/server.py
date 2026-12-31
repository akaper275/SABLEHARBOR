"""Optional reference HTTP runtime with manager/episode credential separation.

Run one instance per trusted operator/customer (or stateless multi-replica pods
backed by PostgreSQL behind your OIDC/mTLS ingress). This is not an
arbitrary-code sandbox; it accepts only the engine's bounded actions.
"""

from __future__ import annotations

import hmac
import json
import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from ._server_store import (
    EpisodeBackend,
    EpisodeStore,
    Strict,
    backend_from_dsn,
    now_ns,
    token_hash,
)
from .engine import ACTIONS, ENVIRONMENT_ID, VERSION, Episode, replay
from .episode_cache import ActiveEpisodeCache
from .learning import evaluate, load_checkpoint, train
from .metrics import MetricsRegistry, configure_json_logging, install_metrics_endpoint, log_event


class CreateEpisode(Strict):
    seed: int = Field(default=0, ge=0, lt=2**31)
    split: Literal["train", "validation", "test", "stress"] = "train"


class Step(Strict):
    action: int = Field(ge=0, lt=len(ACTIONS))
    expected_step: int = Field(ge=0, lt=12)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class Benchmark(Strict):
    policy: Literal["evidence", "random", "wait"] = "evidence"
    split: Literal["validation", "test", "stress"] = "test"
    start_seed: int = Field(default=0, ge=0, le=2**31 - 201)
    episodes: int = Field(default=30, ge=1, le=200)


class TrainingRun(Strict):
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    seed: int = Field(default=17, ge=0, lt=2**31)
    episodes: int = Field(default=12000, ge=100, le=20000)
    evaluation_seed: int = Field(default=5000, ge=0, le=2**31 - 201)
    evaluation_episodes: int = Field(default=100, ge=1, le=200)


def create_app(
    state: Path,
    manager_token: str,
    *,
    max_episodes: int = 5000,
    enable_metrics: bool = False,
    metrics_registry: MetricsRegistry | None = None,
    backend: EpisodeBackend | None = None,
    postgres_dsn: str | None = None,
    audit_log: bool = False,
    audit_logger: logging.Logger | None = None,
) -> FastAPI:
    if len(manager_token) < 32:
        raise ValueError("manager token must contain at least 32 characters")

    resolved_backend: EpisodeBackend = (
        backend if backend is not None else backend_from_dsn(postgres_dsn)
    )
    connect = resolved_backend.connect_factory(Path(state))

    app = FastAPI(title="SABLE HARBOR environment runtime", version=VERSION)
    training_slot = threading.Lock()
    episode_cache = ActiveEpisodeCache(max_entries=256)
    app.state.episode_cache = episode_cache
    app.state.backend = resolved_backend

    metrics: MetricsRegistry | None = None
    if enable_metrics or metrics_registry is not None:
        metrics = metrics_registry if metrics_registry is not None else MetricsRegistry()
        app.state.metrics = metrics

    logger: logging.Logger | None = None
    if audit_logger is not None:
        logger = audit_logger
    elif audit_log:
        logger = configure_json_logging(logger_name="sable_harbor_env.audit")
    app.state.audit_logger = logger

    def audit(event: str, *, level: int = logging.INFO, **fields) -> None:
        if logger is not None:
            log_event(logger, event, level=level, **fields)

    store = EpisodeStore(
        namespace="v1",
        episodes_table="episodes",
        requests_table="requests",
        replay_fn=replay,
        max_episodes=max_episodes,
        cache=episode_cache,
        hash_fn=token_hash,
        unavailable_detail="episode unavailable",
        quota_detail="retained episode quota reached",
        conflict_detail="request id was already used for another action",
        backend=resolved_backend,
    )
    store.init_tables(connect)
    resolved_backend.init_meta_tables(connect)

    @app.middleware("http")
    async def bound_request(request: Request, call_next):
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            path = request.url.path
            limit = (
                16 * 1024 * 1024
                if (
                    path
                    in {
                        "/v2/train",
                        "/v2/evaluate",
                        "/v2/checkpoints/validate",
                        "/v3/train",
                        "/v3/evaluate",
                        "/v3/checkpoints/validate",
                        "/v4/evaluate",
                    }
                    or path.startswith("/v5/")
                )
                else 32768
            )
            if len(data) > limit:
                audit(
                    "http_payload_too_large",
                    level=logging.WARNING,
                    path=path,
                    limit_bytes=limit,
                )
                return JSONResponse(
                    {"detail": "request body exceeds endpoint limit"}, status_code=413
                )
        request._body = bytes(data)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def bearer(authorization: Annotated[str | None, Header()] = None):
        if not authorization or not authorization.startswith("Bearer "):
            audit("http_auth_missing", level=logging.WARNING)
            raise HTTPException(401, "bearer credential required")
        return authorization[7:]

    agent_auth = Depends(bearer)

    def manager(token=agent_auth):
        if not hmac.compare_digest(token_hash(token), token_hash(manager_token)):
            audit("http_manager_auth_failed", level=logging.WARNING)
            raise HTTPException(403, "manager credential required")

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "environment_id": ENVIRONMENT_ID,
            "version": VERSION,
            "backend": resolved_backend.name,
        }

    @app.get("/v1/catalog", dependencies=[Depends(manager)])
    def catalog():
        return {
            "environments": [
                {
                    "id": ENVIRONMENT_ID,
                    "version": VERSION,
                    "actions": list(ACTIONS),
                    "license": "Apache-2.0",
                    "scenario_scope": "Public synthetic training fixtures",
                    "max_steps": 12,
                }
            ],
            "backend": resolved_backend.name,
            "deployment_scope": "Dedicated reference instance; not multi-tenant SaaS",
        }

    @app.post("/v1/episodes", dependencies=[Depends(manager)], status_code=201)
    def create(body: CreateEpisode):
        episode = Episode(body.seed, body.split)
        with connect() as db:
            resolved_backend.begin_write(db)
            episode_id, token, _ = store.insert(db, episode)
        if metrics is not None:
            metrics.record_episode_created("v1_engine")
        audit("episode_created", namespace="v1", episode_id=episode_id, split=body.split)
        return {
            "episode_id": episode_id,
            "agent_token": token,
            "observation": episode.observation(),
            "step": 0,
        }

    @app.get("/v1/episodes/{episode_id}")
    def observe(episode_id: str, token=agent_auth):
        with connect() as db:
            episode = store.get(db, episode_id, token)
        return {
            "observation": episode.observation(),
            "step": episode.day,
            "terminated": episode.terminated,
            "truncated": episode.truncated,
        }

    @app.post("/v1/episodes/{episode_id}/step")
    def step(episode_id: str, body: Step, token=agent_auth):
        t0 = time.perf_counter()
        encoded = body.model_dump_json()
        with connect() as db:
            resolved_backend.begin_write(db)
            episode = store.get(db, episode_id, token)
            prior = store.check_request(db, episode_id, body.request_id, encoded)
            if prior is not None:
                return prior
            if body.expected_step != episode.day:
                raise HTTPException(409, "stale episode step; observe before retrying")
            try:
                result = episode.step(body.action)
            except ValueError as exc:
                store.invalidate(episode_id)
                raise HTTPException(409, str(exc)) from exc
            result["step"] = episode.day
            store.commit_step(db, episode_id, episode, body.request_id, encoded, result)
        if metrics is not None:
            metrics.record_step("v1_engine", latency_seconds=time.perf_counter() - t0)
        return result

    @app.get("/v1/manage/episodes/{episode_id}", dependencies=[Depends(manager)])
    def export(episode_id: str):
        with connect() as db:
            try:
                exported = store.get(db, episode_id, verify_replay=True).export()
            except ValueError:
                if metrics is not None:
                    metrics.record_replay_failure("v1_engine")
                audit(
                    "replay_verification_failed",
                    level=logging.ERROR,
                    namespace="v1",
                    episode_id=episode_id,
                )
                raise
        audit("episode_exported", namespace="v1", episode_id=episode_id)
        return exported

    @app.post("/v1/manage/episodes/{episode_id}/replay", dependencies=[Depends(manager)])
    def verify(episode_id: str):
        with connect() as db:
            try:
                episode = store.get(db, episode_id, verify_replay=True)
            except ValueError:
                if metrics is not None:
                    metrics.record_replay_failure("v1_engine")
                audit(
                    "replay_verification_failed",
                    level=logging.ERROR,
                    namespace="v1",
                    episode_id=episode_id,
                )
                raise
        return {"matches": True, "head": episode.head, "steps": episode.day}

    @app.post("/v1/benchmarks", dependencies=[Depends(manager)], status_code=201)
    def benchmark(body: Benchmark):
        # Bound both work per request and retained result count.
        with connect() as db:
            resolved_backend.begin_write(db)
            if resolved_backend.count_benchmarks(db) >= max_episodes:
                raise HTTPException(429, "retained benchmark quota reached")
            report = evaluate(**body.model_dump())
            run_id = secrets.token_hex(16)
            resolved_backend.insert_benchmark(db, run_id, json.dumps(report), now_ns())
        audit("benchmark_completed", namespace="v1", run_id=run_id, split=body.split)
        return {"run_id": run_id, "report": report}

    @app.get("/v1/benchmarks", dependencies=[Depends(manager)])
    def benchmarks():
        with connect() as db:
            rows = resolved_backend.list_benchmarks(db, limit=100)
            return {"runs": [{"run_id": r["id"], "report": json.loads(r["report"])} for r in rows]}

    @app.post("/v1/training", dependencies=[Depends(manager)], status_code=201)
    def training(body: TrainingRun):
        if not training_slot.acquire(blocking=False):
            raise HTTPException(429, "a training run is already active")
        run_id = body.request_id
        created = False
        try:
            with connect() as db:
                resolved_backend.begin_write(db)
                prior = resolved_backend.fetch_training(db, run_id)
                if prior:
                    if prior["specification"] != body.model_dump_json():
                        raise HTTPException(409, "training request id has different inputs")
                    return {
                        "run_id": run_id,
                        "status": prior["status"],
                        "report": json.loads(prior["report"]) if prior["report"] else None,
                    }
                if resolved_backend.count_training(db) >= 100:
                    raise HTTPException(429, "retained training quota reached")
                resolved_backend.insert_training(db, run_id, body.model_dump_json(), now_ns())
                created = True
            audit("training_started", namespace="v1", run_id=run_id, episodes=body.episodes)
            checkpoint = train(seed=body.seed, episodes=body.episodes)
            q = load_checkpoint(checkpoint)
            evaluations = {
                "learned": evaluate(
                    policy="qlearning",
                    q=q,
                    start_seed=body.evaluation_seed,
                    episodes=body.evaluation_episodes,
                ),
                "random": evaluate(
                    policy="random",
                    start_seed=body.evaluation_seed,
                    episodes=body.evaluation_episodes,
                ),
                "evidence": evaluate(
                    policy="evidence",
                    start_seed=body.evaluation_seed,
                    episodes=body.evaluation_episodes,
                ),
                "stress": evaluate(
                    policy="qlearning",
                    q=q,
                    split="stress",
                    start_seed=body.evaluation_seed,
                    episodes=body.evaluation_episodes,
                ),
            }
            report = {
                "checkpoint_sha256": checkpoint["sha256"],
                "evaluations": evaluations,
                "training_seed": body.seed,
                "training_episodes": body.episodes,
                "method": "Tabular Q-learning; one seed; public synthetic tasks",
            }
            with connect() as db:
                resolved_backend.complete_training(
                    db, run_id, json.dumps(checkpoint), json.dumps(report)
                )
            audit("training_completed", namespace="v1", run_id=run_id)
            return {"run_id": run_id, "status": "complete", "report": report}
        except Exception:
            if created:
                with connect() as db:
                    resolved_backend.fail_training(db, run_id)
            raise
        finally:
            training_slot.release()

    @app.get("/v1/training", dependencies=[Depends(manager)])
    def training_runs():
        with connect() as db:
            rows = resolved_backend.list_training(db, limit=100)
            return {
                "runs": [
                    {
                        "run_id": row["id"],
                        "status": row["status"],
                        "specification": json.loads(row["specification"]),
                        "report": json.loads(row["report"]) if row["report"] else None,
                    }
                    for row in rows
                ]
            }

    @app.get("/v1/training/{run_id}/checkpoint", dependencies=[Depends(manager)])
    def checkpoint(run_id: str):
        with connect() as db:
            row = resolved_backend.fetch_training_checkpoint(db, run_id)
        if row is None:
            raise HTTPException(404, "completed checkpoint unavailable")
        return json.loads(row["checkpoint"])

    from .company_server import install_company_api

    install_company_api(
        app,
        connect,
        manager,
        bearer,
        max_episodes,
        backend=resolved_backend,
        metrics=metrics,
        audit_logger=logger,
    )
    from .whole_company_server import install_whole_company_api

    install_whole_company_api(
        app,
        connect,
        manager,
        bearer,
        max_episodes,
        backend=resolved_backend,
        metrics=metrics,
        audit_logger=logger,
    )
    from .tpa_server import install_tpa_api

    install_tpa_api(
        app,
        connect,
        manager,
        bearer,
        max_episodes,
        backend=resolved_backend,
        metrics=metrics,
        audit_logger=logger,
    )
    from .tool_server import install_tool_api

    install_tool_api(
        app,
        connect,
        manager,
        bearer,
        max_episodes,
        backend=resolved_backend,
        metrics=metrics,
        audit_logger=logger,
    )
    if metrics is not None:
        install_metrics_endpoint(app, metrics)
    return app
