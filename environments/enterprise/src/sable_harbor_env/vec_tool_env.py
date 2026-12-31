"""Zero-dependency multi-process parallel rollout pool for ``EnterpriseToolEnv``.

Designed for high-throughput CPU RLVR / GRPO rollouts where environments live
in-process inside dedicated worker processes (avoiding HTTP round-trip and
SQLite locking overhead while preserving exact deterministic ``fork()`` and
SHA-256 replay verification).
"""

from __future__ import annotations

import multiprocessing
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from typing import Any

from .tool_env import EnterpriseToolEnv

# Worker-process local slot registry (never pickled between steps).
_WORKER_ENVS: dict[int, EnterpriseToolEnv] = {}


def _worker_reset(slot: int, domain: str, config: dict[str, Any]) -> dict[str, Any]:
    env = EnterpriseToolEnv(domain=domain, **config)
    _WORKER_ENVS[slot] = env
    return dict(env.observation())


def _worker_call(slot: int, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    env = _WORKER_ENVS[slot]
    return dict(env.call_tool(tool_name, arguments))


def _worker_fork_clone(
    source_slot: int, target_slots: list[int], step: int | None
) -> list[dict[str, Any]]:
    parent = _WORKER_ENVS[source_slot]
    observations: list[dict[str, Any]] = []
    for dst in target_slots:
        child = parent.fork(step)
        _WORKER_ENVS[dst] = child
        observations.append(dict(child.observation()))
    return observations


def _worker_grade(slot: int) -> dict[str, Any]:
    return dict(_WORKER_ENVS[slot].grade())


def _worker_verify_replay(slot: int) -> bool:
    return bool(_WORKER_ENVS[slot].verify_underlying_replay())


def _worker_export(slot: int) -> dict[str, Any]:
    return dict(_WORKER_ENVS[slot].export())


def _worker_clear() -> None:
    _WORKER_ENVS.clear()


class ParallelToolEnvPool:
    """Persistent multi-process pool of ``EnterpriseToolEnv`` instances for RLVR/GRPO."""

    def __init__(self, num_workers: int | None = None):
        workers = num_workers if num_workers is not None else max(1, min(4, os.cpu_count() or 1))
        if workers < 1:
            raise ValueError("num_workers must be >= 1")
        self.num_workers = int(workers)
        ctx = multiprocessing.get_context("spawn")
        # Use one single-process executor per worker shard so slot affinity is guaranteed.
        self._executors: list[ProcessPoolExecutor] = [
            ProcessPoolExecutor(max_workers=1, mp_context=ctx) for _ in range(self.num_workers)
        ]
        self._slot_worker: dict[int, int] = {}
        self._closed = False

    def __enter__(self) -> ParallelToolEnvPool:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for ex in self._executors:
            try:
                ex.submit(_worker_clear).result(timeout=5.0)
            except Exception:
                pass
            ex.shutdown(wait=True)
        self._slot_worker.clear()

    def reset_batch(self, specs: Sequence[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
        """Instantiate/reset ``len(specs)`` environments in parallel across worker processes."""
        if self._closed:
            raise RuntimeError("ParallelToolEnvPool is closed")
        self._slot_worker.clear()
        futures = []
        for slot, (domain, cfg) in enumerate(specs):
            w_idx = slot % self.num_workers
            self._slot_worker[slot] = w_idx
            futures.append(self._executors[w_idx].submit(_worker_reset, slot, domain, dict(cfg)))
        return [f.result() for f in futures]

    def call_tool_batch(
        self, calls: Sequence[tuple[int, str, dict[str, Any]]]
    ) -> list[dict[str, Any]]:
        """Execute ``(slot, tool_name, arguments)`` tool calls concurrently across workers."""
        if self._closed:
            raise RuntimeError("ParallelToolEnvPool is closed")
        futures = []
        for slot, tool_name, arguments in calls:
            w_idx = self._slot_worker[slot]
            futures.append(
                self._executors[w_idx].submit(_worker_call, slot, tool_name, dict(arguments))
            )
        return [f.result() for f in futures]

    def fork_group(
        self, source_slot: int, *, group_size: int, step: int | None = None
    ) -> tuple[list[int], list[dict[str, Any]]]:
        """Fork ``source_slot`` into ``group_size`` independent sibling slots for GRPO rollouts."""
        if self._closed:
            raise RuntimeError("ParallelToolEnvPool is closed")
        if group_size < 1:
            raise ValueError("group_size must be >= 1")
        w_idx = self._slot_worker[source_slot]
        next_slot = (max(self._slot_worker) + 1) if self._slot_worker else 0
        target_slots = list(range(next_slot, next_slot + group_size))
        for dst in target_slots:
            self._slot_worker[dst] = w_idx
        obs = (
            self._executors[w_idx]
            .submit(_worker_fork_clone, source_slot, target_slots, step)
            .result()
        )
        return target_slots, obs

    def grade_batch(self, slots: Sequence[int] | None = None) -> list[dict[str, Any]]:
        target = list(sorted(self._slot_worker)) if slots is None else list(slots)
        futures = [self._executors[self._slot_worker[s]].submit(_worker_grade, s) for s in target]
        return [f.result() for f in futures]

    def verify_replays(self, slots: Sequence[int] | None = None) -> list[bool]:
        target = list(sorted(self._slot_worker)) if slots is None else list(slots)
        futures = [
            self._executors[self._slot_worker[s]].submit(_worker_verify_replay, s) for s in target
        ]
        return [f.result() for f in futures]

    def export_batch(self, slots: Sequence[int] | None = None) -> list[dict[str, Any]]:
        target = list(sorted(self._slot_worker)) if slots is None else list(slots)
        futures = [self._executors[self._slot_worker[s]].submit(_worker_export, s) for s in target]
        return [f.result() for f in futures]
