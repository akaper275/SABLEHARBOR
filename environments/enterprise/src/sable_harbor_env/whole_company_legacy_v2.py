"""Source-grounded, finite whole-company operating scenarios (not company history).

Version 2 preserved for historical trace replay. Shared constants, ledger
posting, invariants, and state transitions live in ``_whole_company_legacy_base``.
"""

from __future__ import annotations

import copy

from ._whole_company_legacy_base import (
    ACCOUNTS,
    ACTIONS,
    BOOKS,
    DONE,
    EDITION_LIMITS,
    FACTS,
    HELD,
    HORIZON,
    LINES,
    OPEN,
    ROLES,
    LegacyWholeCompanyWorldBase,
    fork_world,
    generate_v2_facts,
    legal_actions,
    reference_action,
    replay_world,
    validate_edition,
)
from ._whole_company_legacy_base import PREREQUISITES as _PREREQUISITES
from ._whole_company_legacy_base import action_reason as _reason
from ._whole_company_legacy_base import payout as _payout
from ._whole_company_legacy_base import require as _require
from .engine import digest

VERSION = "whole-company-world-2"

__all__ = [
    "ACCOUNTS",
    "ACTIONS",
    "BOOKS",
    "DONE",
    "EDITION_LIMITS",
    "FACTS",
    "HELD",
    "HORIZON",
    "LINES",
    "OPEN",
    "ROLES",
    "VERSION",
    "WholeCompanyWorld",
    "_PREREQUISITES",
    "_facts",
    "_payout",
    "_reason",
    "_require",
    "fork",
    "legal_actions",
    "reference_action",
    "replay",
    "validate_edition",
]


def _facts(seed, split, period, edition=None):
    return generate_v2_facts(VERSION, seed, split, period, edition)


class WholeCompanyWorld(LegacyWholeCompanyWorldBase):
    """Persistent books and operating obligations over 1–12 synthetic months."""

    VERSION = VERSION

    def observation(self):
        f, result = self._base_observation()
        return self._finish_observation(f, result)

    def grade(self):
        checks, outputs, valid_close, unpaid = self._base_grade_fields()
        return {
            "success": valid_close and unpaid == 0,
            **self._grade_tail(checks, outputs, valid_close, unpaid),
        }

    def step(self, action, *, actor=None):
        _require(not self.terminated, "world terminated")
        _require(type(action) is int and 0 <= action < len(ACTIONS), "invalid action")
        op = ACTIONS[action]
        actor = ROLES[op] if actor is None else actor
        obs = self.observation()
        error = "actor not authorized" if actor != ROLES[op] else _reason(op, obs)
        previous_status = dict(self.status)
        previous_expense = sum(row["expense"] for row in self.books.values())
        if error is None:
            histories = {
                k: len(getattr(self, k))
                for k in ("events", "journals", "closes", "research_history", "custody")
            }
            excluded = set(histories) | {"opening", "_latent", "record", "edition"}
            before = copy.deepcopy({k: v for k, v in self.__dict__.items() if k not in excluded})
            try:
                self._execute(op)
                _require(all(self.invariants(full=False).values()), "transaction invariant failed")
            except ValueError as exc:
                self.__dict__.update(before)
                for name, length in histories.items():
                    del getattr(self, name)[length:]
                error = str(exc)
        reward = -0.15 if error else -0.01
        if error:
            self.invalid_actions += 1
        else:
            for line in LINES:
                if previous_status[line] == OPEN and self.status[line] != OPEN:
                    reward += 0.2 if self.status[line] == DONE else 0.03
            new_cost = sum(row["expense"] for row in self.books.values()) - previous_expense
            reward -= max(0, new_cost) / 100000
        self.tick += 1
        self.age += 1
        if error is None and op == "close":
            arrears = self._arrears()
            reward += 1.0 if not arrears else 0.2
            if self.month == self.periods:
                self.terminated = True
            else:
                self.month += 1
                outstanding = self.internal_due
                self._new_month()
                self.internal_due = outstanding
        elif self.age >= HORIZON:
            self.terminated = True
            reward -= 2.0
        self._deliver()
        self.total_reward = round(self.total_reward + reward, 8)
        result_observation = self.observation()
        event = {
            "action": action,
            "actor": actor,
            "error": error,
            "reward": round(reward, 8),
            "parent": self.head,
            "observation_hash": digest(result_observation),
        }
        self.head = digest(event)
        self.events.append({**event, "hash": self.head})
        return {
            "observation": result_observation,
            "reward": round(reward, 8),
            "terminated": self.terminated,
            "truncated": False,
            "info": {
                "invalid_action": error is not None,
                "reason": error,
                "action_mask": result_observation["action_mask"],
            },
        }

    def export(self):
        body = {
            "version": VERSION,
            "seed": self.seed,
            "split": self.split,
            "periods": self.periods,
            "edition": self.edition,
            "events": self.events,
            "head": self.head,
            "closes": self.closes,
            "journals": self.journals,
            "research_history": self.research_history,
            "custody": self.custody,
            "observation": self.observation(),
            "grade": self.grade(),
        }
        body = copy.deepcopy(body)
        return {**body, "sha256": digest(body)}


def replay(record):
    if record.get("version") == "whole-company-world-1":
        from .whole_company_legacy import replay as legacy_replay

        return legacy_replay(record)
    return replay_world(record, VERSION, WholeCompanyWorld, use_edition=True)


def fork(record, step):
    if record.get("version") == "whole-company-world-1":
        from .whole_company_legacy import fork as legacy_fork

        return legacy_fork(record, step)
    return fork_world(record, step, VERSION, WholeCompanyWorld, replay_fn=replay, use_edition=True)
