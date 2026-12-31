"""Persistent whole-company episodes with manager and role-bound actor credentials."""

import logging
import threading
import time
from typing import Literal, get_args

from fastapi import Depends, HTTPException
from pydantic import Field, model_validator

from ._server_store import EpisodeBackend, RoleEpisodeStore, Strict
from .metrics import MetricsRegistry, log_event
from .whole_company import ACTIONS, LINES, ROLES, VERSION, WholeCompanyWorld, fork, replay
from .whole_company_learning import evaluate_whole_company, train_whole_company, validate_checkpoint


class Create(Strict):
    seed: int = Field(default=0, ge=0, lt=2**31)
    split: Literal["train", "validation", "test", "stress"] = "train"
    periods: int = Field(default=3, ge=1, le=12)
    roles: list[str] = Field(default_factory=lambda: ["scheduler"], min_length=1, max_length=30)
    edition: dict | None = None

    @model_validator(mode="after")
    def valid_roles(self):
        if len(set(self.roles)) != len(self.roles) or any(
            role not in {*ROLES.values(), "scheduler"} for role in self.roles
        ):
            raise ValueError("roles must be unique supported simulated seats")
        return self


class Step(Strict):
    action: int = Field(ge=0, lt=len(ACTIONS))
    expected_step: int = Field(ge=0, lt=960)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class Train(Strict):
    seed: int = Field(default=17, ge=0, lt=2**31)
    episodes: int = Field(default=20, ge=1, le=200)
    periods: int = Field(default=3, ge=1, le=12)
    checkpoint: dict | None = None


class Evaluate(Strict):
    policy: Literal["reference", "random", "masked_random", "wait", "qlearning"] = "reference"
    start_seed: int = Field(default=5000, ge=0, le=2**31 - 201)
    episodes: int = Field(default=20, ge=1, le=100)
    split: Literal["validation", "test", "stress"] = "test"
    periods: int = Field(default=3, ge=1, le=12)
    checkpoint: dict | None = None
    edition: dict | None = None


class Fork(Strict):
    step: int = Field(ge=0, le=960)


def install_whole_company_api(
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
    store = RoleEpisodeStore(
        namespace="v3",
        episodes_table="whole_episodes",
        actors_table="whole_actors",
        requests_table="whole_requests",
        replay_fn=replay,
        max_episodes=max_episodes,
        cache=getattr(app.state, "episode_cache", None),
        unavailable_detail="whole-company episode unavailable",
        quota_detail="whole-company retained episode quota reached",
        backend=backend,
    )
    store.init_tables(connect)
    work = threading.Lock()
    auth = Depends(bearer)

    def retain(db, world, roles):
        episode_id, credentials, _ = store.insert_roles(db, world, roles)
        return {
            "episode_id": episode_id,
            "actor_tokens": credentials,
            "agent_token": credentials.get("scheduler"),
            "step": world.tick,
            "observation": world.observation(),
        }

    @app.get("/v3/catalog", dependencies=[Depends(manager)])
    def catalog():
        return {
            "version": VERSION,
            "environment": "whole_company",
            "businesses": list(LINES),
            "actions": list(ACTIONS),
            "roles": sorted(set(ROLES.values())),
            "periods": {"min": 1, "max": 12},
            "policies": list(get_args(Evaluate.model_fields["policy"].annotation)),
            "classification": "SCENARIO_NOT_COMPANY_CANON",
            "authority": "Source-bound simulated seats; scheduler explicitly coordinates all seats",
        }

    @app.post("/v3/episodes", dependencies=[Depends(manager)], status_code=201)
    def create(body: Create):
        try:
            world = WholeCompanyWorld(body.seed, body.split, body.periods, edition=body.edition)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with connect() as db:
            store.backend.begin_write(db)
            out = retain(db, world, body.roles)
        if metrics is not None:
            metrics.record_episode_created("whole_company")
        if audit_logger is not None:
            log_event(
                audit_logger,
                "episode_created",
                namespace="v3",
                episode_id=out["episode_id"],
                roles=body.roles,
            )
        return out

    @app.get("/v3/episodes/{episode_id}")
    def observe(episode_id: str, token=auth):
        with connect() as db:
            world, role = store.get_with_role(db, episode_id, token)
        obs = world.observation()
        return {
            "observation": obs,
            "role": role,
            "step": world.tick,
            "terminated": world.terminated,
            "authorized_actions": [
                i for i, op in enumerate(ACTIONS) if role == "scheduler" or ROLES[op] == role
            ],
        }

    @app.post("/v3/episodes/{episode_id}/step")
    def step(episode_id: str, body: Step, token=auth):
        t0 = time.perf_counter()
        encoded = body.model_dump_json()
        with connect() as db:
            store.backend.begin_write(db)
            world, role = store.get_with_role(db, episode_id, token)
            assert role is not None
            prior = store.check_role_request(db, episode_id, role, body.request_id, encoded)
            if prior is not None:
                return prior
            if body.expected_step != world.tick:
                raise HTTPException(409, "stale whole-company step")
            try:
                result = world.step(body.action, actor=None if role == "scheduler" else role)
            except ValueError as exc:
                store.invalidate(episode_id)
                raise HTTPException(409, str(exc)) from exc
            result["step"] = world.tick
            store.commit_role_step(db, episode_id, world, role, body.request_id, encoded, result)
        if metrics is not None:
            metrics.record_step("whole_company", latency_seconds=time.perf_counter() - t0)
            if (
                role != "scheduler"
                and not result.get("accepted", True)
                and ROLES[ACTIONS[body.action]] != role
            ):
                metrics.record_wrong_role_attempt("whole_company")
        return result

    @app.get("/v3/manage/episodes/{episode_id}", dependencies=[Depends(manager)])
    def export(episode_id: str):
        with connect() as db:
            world, _ = store.get_with_role(db, episode_id, verify_replay=True)
        if audit_logger is not None:
            log_event(audit_logger, "episode_exported", namespace="v3", episode_id=episode_id)
        return world.export()

    @app.post(
        "/v3/manage/episodes/{episode_id}/fork", dependencies=[Depends(manager)], status_code=201
    )
    def branch(episode_id: str, body: Fork):
        with connect() as db:
            store.backend.begin_write(db)
            world, _ = store.get_with_role(db, episode_id, verify_replay=True)
            roles = store.list_roles(db, episode_id)
            try:
                child = fork(world.export(), body.step)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            out = {
                **retain(db, child, roles),
                "parent_episode_id": episode_id,
                "fork_step": body.step,
            }
        if metrics is not None:
            metrics.record_episode_created("whole_company")
        return out

    @app.delete("/v3/manage/episodes/{episode_id}", dependencies=[Depends(manager)])
    def delete(episode_id: str):
        with connect() as db:
            store.backend.begin_write(db)
            store.get_with_role(db, episode_id)
            store.delete(db, episode_id)
        if audit_logger is not None:
            log_event(audit_logger, "episode_deleted", namespace="v3", episode_id=episode_id)
        return {"deleted": episode_id}

    @app.post("/v3/checkpoints/validate", dependencies=[Depends(manager)])
    def validate(value: dict):
        try:
            cp = validate_checkpoint(value)
            return {
                k: cp[k]
                for k in (
                    "format",
                    "version",
                    "periods",
                    "training_seed",
                    "training_episodes",
                    "sha256",
                )
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/v3/train", dependencies=[Depends(manager)])
    def train(body: Train):
        if not work.acquire(blocking=False):
            raise HTTPException(429, "whole-company worker busy")
        try:
            return {
                "checkpoint": train_whole_company(
                    body.seed, body.episodes, body.checkpoint, periods=body.periods
                )
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            work.release()

    @app.post("/v3/evaluate", dependencies=[Depends(manager)])
    def evaluate(body: Evaluate):
        if not work.acquire(blocking=False):
            raise HTTPException(429, "whole-company worker busy")
        try:
            cp = validate_checkpoint(body.checkpoint) if body.checkpoint is not None else None
            if cp and cp["periods"] != body.periods:
                raise ValueError("checkpoint periods differ from evaluation")
            return {
                "report": evaluate_whole_company(
                    body.policy,
                    start_seed=body.start_seed,
                    episodes=body.episodes,
                    split=body.split,
                    periods=body.periods,
                    q=cp["q"] if cp else None,
                    edition=body.edition,
                )
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            work.release()
