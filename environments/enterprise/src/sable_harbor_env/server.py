"""Optional reference HTTP runtime with manager/episode credential separation.

Run one instance per trusted operator/customer. This is not a multi-tenant SaaS
or an arbitrary-code sandbox. It accepts only the engine's bounded actions.
"""

from __future__ import annotations

import hmac
import json
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from ._server_store import EpisodeStore, Strict, token_hash
from .engine import ACTIONS, ENVIRONMENT_ID, VERSION, Episode, replay
from .episode_cache import ActiveEpisodeCache
from .learning import evaluate, load_checkpoint, train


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
    metrics_registry=None,
) -> FastAPI:
    if len(manager_token) < 32:
        raise ValueError("manager token must contain at least 32 characters")
    state = Path(state).resolve()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    database = state / "episodes.sqlite3"

    @contextmanager
    def connect():
        db = sqlite3.connect(database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    app = FastAPI(title="SABLE HARBOR environment runtime", version=VERSION)
    training_slot = threading.Lock()
    episode_cache = ActiveEpisodeCache(max_entries=256)
    app.state.episode_cache = episode_cache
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
    )
    store.init_tables(connect)
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS benchmarks (id TEXT PRIMARY KEY, report TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS training (
                id TEXT PRIMARY KEY, status TEXT NOT NULL, specification TEXT NOT NULL,
                checkpoint TEXT, report TEXT);
        """)
        db.execute("UPDATE training SET status='interrupted' WHERE status='running'")
    database.chmod(0o600)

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
                return JSONResponse(
                    {"detail": "request body exceeds endpoint limit"}, status_code=413
                )
        request._body = bytes(data)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def bearer(authorization: Annotated[str | None, Header()] = None):
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "bearer credential required")
        return authorization[7:]

    agent_auth = Depends(bearer)

    def manager(token=agent_auth):
        if not hmac.compare_digest(token_hash(token), token_hash(manager_token)):
            raise HTTPException(403, "manager credential required")

    @app.get("/health")
    def health():
        return {"status": "ok", "environment_id": ENVIRONMENT_ID, "version": VERSION}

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
            "deployment_scope": "Dedicated reference instance; not multi-tenant SaaS",
        }

    @app.post("/v1/episodes", dependencies=[Depends(manager)], status_code=201)
    def create(body: CreateEpisode):
        episode = Episode(body.seed, body.split)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            episode_id, token, _ = store.insert(db, episode)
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
        encoded = body.model_dump_json()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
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
        return result

    @app.get("/v1/manage/episodes/{episode_id}", dependencies=[Depends(manager)])
    def export(episode_id: str):
        with connect() as db:
            return store.get(db, episode_id, verify_replay=True).export()

    @app.post("/v1/manage/episodes/{episode_id}/replay", dependencies=[Depends(manager)])
    def verify(episode_id: str):
        with connect() as db:
            episode = store.get(db, episode_id, verify_replay=True)
        return {"matches": True, "head": episode.head, "steps": episode.day}

    @app.post("/v1/benchmarks", dependencies=[Depends(manager)], status_code=201)
    def benchmark(body: Benchmark):
        # Bound both work per request and retained result count.
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM benchmarks").fetchone()[0] >= max_episodes:
                raise HTTPException(429, "retained benchmark quota reached")
            report = evaluate(**body.model_dump())
            run_id = secrets.token_hex(16)
            db.execute("INSERT INTO benchmarks VALUES (?, ?)", (run_id, json.dumps(report)))
        return {"run_id": run_id, "report": report}

    @app.get("/v1/benchmarks", dependencies=[Depends(manager)])
    def benchmarks():
        with connect() as db:
            rows = db.execute("SELECT id, report FROM benchmarks ORDER BY rowid DESC LIMIT 100")
            return {"runs": [{"run_id": r["id"], "report": json.loads(r["report"])} for r in rows]}

    @app.post("/v1/training", dependencies=[Depends(manager)], status_code=201)
    def training(body: TrainingRun):
        if not training_slot.acquire(blocking=False):
            raise HTTPException(429, "a training run is already active")
        run_id = body.request_id
        created = False
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                prior = db.execute("SELECT * FROM training WHERE id=?", (run_id,)).fetchone()
                if prior:
                    if prior["specification"] != body.model_dump_json():
                        raise HTTPException(409, "training request id has different inputs")
                    return {
                        "run_id": run_id,
                        "status": prior["status"],
                        "report": json.loads(prior["report"]) if prior["report"] else None,
                    }
                if db.execute("SELECT count(*) FROM training").fetchone()[0] >= 100:
                    raise HTTPException(429, "retained training quota reached")
                db.execute(
                    "INSERT INTO training VALUES (?, 'running', ?, NULL, NULL)",
                    (run_id, body.model_dump_json()),
                )
                created = True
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
                db.execute(
                    "UPDATE training SET status='complete', checkpoint=?, report=? WHERE id=?",
                    (json.dumps(checkpoint), json.dumps(report), run_id),
                )
            return {"run_id": run_id, "status": "complete", "report": report}
        except Exception:
            if created:
                with connect() as db:
                    db.execute("UPDATE training SET status='failed' WHERE id=?", (run_id,))
            raise
        finally:
            training_slot.release()

    @app.get("/v1/training", dependencies=[Depends(manager)])
    def training_runs():
        with connect() as db:
            rows = db.execute(
                "SELECT id, status, specification, report FROM training "
                "ORDER BY rowid DESC LIMIT 100"
            )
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
            row = db.execute(
                "SELECT checkpoint FROM training WHERE id=? AND status='complete'", (run_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(404, "completed checkpoint unavailable")
        return json.loads(row["checkpoint"])

    from .company_server import install_company_api

    install_company_api(app, connect, manager, bearer, max_episodes)
    from .whole_company_server import install_whole_company_api

    install_whole_company_api(app, connect, manager, bearer, max_episodes)
    from .tpa_server import install_tpa_api

    install_tpa_api(app, connect, manager, bearer, max_episodes)
    from .tool_server import install_tool_api

    install_tool_api(app, connect, manager, bearer, max_episodes)
    if enable_metrics or metrics_registry is not None:
        from .metrics import MetricsRegistry, install_metrics_endpoint

        registry = metrics_registry if metrics_registry is not None else MetricsRegistry()
        app.state.metrics = registry
        install_metrics_endpoint(app, registry)
    return app
