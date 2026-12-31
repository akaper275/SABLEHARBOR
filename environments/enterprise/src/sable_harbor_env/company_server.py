"""Remote company episodes and bounded deterministic worker batches."""

import logging
import threading
import time
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import Field

from ._server_store import EpisodeBackend, EpisodeStore, Strict
from .company import COMPANY_VERSION, OPS, ROLES, TASKS, CompanyEpisode, replay_company
from .company_learning import evaluate_company, train_company, validate_checkpoint
from .metrics import MetricsRegistry, log_event


class CompanyCreate(Strict):
    seed: int = Field(default=0, ge=0, lt=2**31)
    split: Literal["train", "validation", "test", "stress"] = "train"
    task: Literal[
        "procure_to_pay", "freight_to_cash", "revenue_cutoff", "treasury_close", "company_close"
    ] = "company_close"
    role: Literal["controller", "operations", "payables", "treasury", "revenue"] = "controller"
    edition: dict | None = None


class CompanyStep(Strict):
    action: int = Field(ge=0, lt=len(OPS))
    expected_step: int = Field(ge=0, lt=40)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class TrainBatch(Strict):
    seed: int = Field(default=17, ge=0, lt=2**31)
    episodes: int = Field(default=100, ge=1, le=1000)
    checkpoint: dict | None = None


class EvaluateBatch(Strict):
    policy: Literal["reference", "random", "wait", "qlearning"] = "reference"
    start_seed: int = Field(default=5000, ge=0, le=2**31 - 201)
    episodes: int = Field(default=20, ge=1, le=200)
    split: Literal["validation", "test", "stress"] = "test"
    checkpoint: dict | None = None
    edition: dict | None = None


def install_company_api(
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
        namespace="v2",
        episodes_table="company_episodes",
        requests_table="company_requests",
        replay_fn=replay_company,
        max_episodes=max_episodes,
        cache=getattr(app.state, "episode_cache", None),
        unavailable_detail="company episode unavailable",
        quota_detail="company episode quota reached",
        extra_columns=("role",),
        backend=backend,
    )
    store.init_tables(connect)
    work = threading.Lock()
    agent_auth = Depends(bearer)

    @app.get("/v2/catalog", dependencies=[Depends(manager)])
    def catalog():
        return {
            "version": COMPANY_VERSION,
            "tasks": [{"id": k, "goals": list(v)} for k, v in TASKS.items()],
            "actions": list(OPS),
            "roles": ROLES,
            "training": "resumable Q-learning batches",
            "classification": "SCENARIO_NOT_COMPANY_CANON",
        }

    @app.post("/v2/episodes", dependencies=[Depends(manager)], status_code=201)
    def create(body: CompanyCreate):
        try:
            world = CompanyEpisode(body.seed, body.split, body.task, edition=body.edition)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with connect() as db:
            store.backend.begin_write(db)
            episode_id, token, _ = store.insert(db, world, extra_values=(body.role,))
        if metrics is not None:
            metrics.record_episode_created("company")
        if audit_logger is not None:
            log_event(
                audit_logger,
                "episode_created",
                namespace="v2",
                episode_id=episode_id,
                task=body.task,
                role=body.role,
            )
        return {
            "episode_id": episode_id,
            "agent_token": token,
            "observation": world.observation(body.role),
            "step": 0,
        }

    @app.get("/v2/episodes/{episode_id}")
    def observe(episode_id: str, token=agent_auth):
        with connect() as db:
            world, row = store.get_with_row(db, episode_id, token)
        return {
            "observation": world.observation(row["role"]),
            "step": world.tick,
            "terminated": world.terminated,
        }

    @app.post("/v2/episodes/{episode_id}/step")
    def step(episode_id: str, body: CompanyStep, token=agent_auth):
        t0 = time.perf_counter()
        encoded = body.model_dump_json()
        with connect() as db:
            store.backend.begin_write(db)
            world, row = store.get_with_row(db, episode_id, token)
            prior = store.check_request(db, episode_id, body.request_id, encoded)
            if prior is not None:
                return prior
            if world.tick != body.expected_step:
                raise HTTPException(409, "stale company step")
            try:
                result = world.step(body.action, row["role"])
            except ValueError as exc:
                store.invalidate(episode_id)
                raise HTTPException(409, str(exc)) from exc
            result["step"] = world.tick
            store.commit_step(db, episode_id, world, body.request_id, encoded, result)
        if metrics is not None:
            metrics.record_step("company", latency_seconds=time.perf_counter() - t0)
        return result

    @app.get("/v2/manage/episodes/{episode_id}", dependencies=[Depends(manager)])
    def export(episode_id: str):
        with connect() as db:
            world = store.get(db, episode_id, verify_replay=True)
        if audit_logger is not None:
            log_event(audit_logger, "episode_exported", namespace="v2", episode_id=episode_id)
        return world.export()

    @app.post("/v2/train", dependencies=[Depends(manager)])
    def train(body: TrainBatch):
        if not work.acquire(blocking=False):
            raise HTTPException(429, "company worker busy")
        try:
            return {"checkpoint": train_company(body.seed, body.episodes, body.checkpoint)}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            work.release()

    @app.post("/v2/checkpoints/validate", dependencies=[Depends(manager)])
    def validate(value: dict):
        try:
            checkpoint = validate_checkpoint(value)
            return {
                "sha256": checkpoint["sha256"],
                "version": checkpoint["version"],
                "training_seed": checkpoint["training_seed"],
                "training_episodes": checkpoint["training_episodes"],
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/v2/evaluate", dependencies=[Depends(manager)])
    def evaluate(body: EvaluateBatch):
        if not work.acquire(blocking=False):
            raise HTTPException(429, "company worker busy")
        try:
            q = validate_checkpoint(body.checkpoint)["q"] if body.checkpoint is not None else None
            if body.policy == "qlearning" and q is None:
                raise ValueError("learned evaluation requires checkpoint")
            return {
                "report": evaluate_company(
                    body.policy,
                    start_seed=body.start_seed,
                    episodes=body.episodes,
                    split=body.split,
                    q=q,
                    edition=body.edition,
                )
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            work.release()
