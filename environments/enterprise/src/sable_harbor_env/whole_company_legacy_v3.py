"""Source-grounded, finite whole-company operating scenarios (not company history).

Version 3 preserved for historical trace replay. Shared constants, ledger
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
from .grading_contract import FailureCode, build_grade_summary, cap_failed_reward

VERSION = "whole-company-world-3"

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

    def __init__(self, seed=0, split="train", periods=3, *, edition=None):
        self.budget_exhausted = False
        self.emitted_evidence = []
        self.economic_return = 0.0
        super().__init__(seed, split, periods, edition=edition)

    def _emit_evidence(self, control_id, artifact_type, payload):
        entry = {
            "artifact_id": f"WC-{len(self.emitted_evidence) + 1:04d}-{control_id}",
            "control_id": control_id,
            "artifact_type": artifact_type,
            "month": self.month,
            "tick": self.tick,
            "available_at": self.tick,
            "payload": copy.deepcopy(payload),
        }
        entry["content_hash"] = digest(entry["payload"])
        self.emitted_evidence.append(entry)

    def _after_access(self):
        self._emit_evidence(
            "CC6-ACCESS-001",
            "access_entitlement_snapshot",
            {"permissions": dict(self.permissions), "workforce_count": len(self.workforce)},
        )

    def _after_access_review(self):
        self._emit_evidence(
            "SH-IAM-007",
            "access_review_signoff",
            dict(self.review["access"]),
        )

    def _after_close(self, close_record):
        self._emit_evidence(
            "PI-RECON-001",
            "monthly_close_package",
            {
                "month": self.month,
                "books_hash": close_record["books_hash"],
                "journal_count": close_record["journal_count"],
                "unpaid": close_record["unpaid"],
            },
        )
        self._emit_evidence(
            "PI-REVENUE-001",
            "deferred_revenue_rollforward",
            {
                "month": self.month,
                "deferred_revenue": self.subscription["remaining"],
                "atlas_status": self.status["atlas-meridian"],
            },
        )

    def _known_obligations_by_book(self):
        host_due = sum(
            h["amount"]
            for h in self.host_obligations
            if h["due_month"] is not None and h["due_month"] <= self.month
        )
        return {
            book: self.payroll_due[book]
            + (self.vendor_due if book == "ARU" else 0)
            + (self.internal_due if book == "RWH" else 0)
            + (host_due if book == "SHI" else 0)
            for book in BOOKS
        }

    def observation(self):
        f, result = self._base_observation()
        known_obligations = self._known_obligations_by_book()
        cash_headroom = {book: self.books[book]["cash"] - known_obligations[book] for book in BOOKS}
        cash_sufficient = {book: cash_headroom[book] >= 0 for book in BOOKS}
        result["known_obligations_by_book"] = known_obligations
        result["cash_headroom_by_book"] = cash_headroom
        result["cash_sufficient_by_book"] = cash_sufficient
        result["emitted_evidence_count"] = len(self.emitted_evidence)
        result = self._finish_observation(f, result)
        result["features"].extend(
            [
                *[cash_headroom[b] for b in BOOKS],
                *[int(cash_sufficient[b]) for b in BOOKS],
            ]
        )
        return result

    def grade(self):
        checks, outputs, valid_close, unpaid = self._base_grade_fields()
        success = valid_close and unpaid == 0
        failure_codes: list[FailureCode] = []
        if not success:
            if self.budget_exhausted:
                failure_codes.append(FailureCode.ACTION_BUDGET_EXHAUSTED)
            if not checks["cash_nonnegative"]:
                failure_codes.append(FailureCode.LEGAL_BOOK_CASH_EXHAUSTED)
            if not all(checks.values()):
                failure_codes.append(FailureCode.INVARIANT_VIOLATION)
            if unpaid > 0:
                failure_codes.append(FailureCode.UNPAID_OBLIGATIONS)
            if len(self.closes) < self.periods:
                failure_codes.append(FailureCode.MISSING_MILESTONE)
        completion_bonus = 1.5 if (self.terminated and success) else 0.0
        summary = build_grade_summary(
            success=success,
            failure_codes=failure_codes,
            milestones_completed=len(self.closes),
            milestones_total=self.periods,
            budget_exhausted=self.budget_exhausted,
            completion_under_constraint=completion_bonus,
            economic_return=self.economic_return,
        )
        return {
            "success": success,
            **self._grade_tail(checks, outputs, valid_close, unpaid),
            **summary,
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
                for k in (
                    "events",
                    "journals",
                    "closes",
                    "emitted_evidence",
                    "research_history",
                    "custody",
                )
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
            self.budget_exhausted = True
            reward -= 2.0
        self.economic_return = round(self.economic_return + reward, 8)
        if self.terminated:
            grade = self.grade()
            if grade["success"]:
                reward += 1.5
            else:
                _, adj = cap_failed_reward(
                    self.total_reward + reward,
                    milestones_completed=grade["milestones_completed"],
                    milestones_total=grade["milestones_total"],
                    budget_exhausted=self.budget_exhausted,
                )
                reward = round(reward + adj, 8)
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
            "emitted_evidence": [e["content_hash"] for e in self.emitted_evidence],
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
            "emitted_evidence": self.emitted_evidence,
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
    if record.get("version") == "whole-company-world-2":
        from .whole_company_legacy_v2 import replay as legacy_v2_replay

        return legacy_v2_replay(record)
    return replay_world(record, VERSION, WholeCompanyWorld, use_edition=True)


def fork(record, step):
    if record.get("version") == "whole-company-world-1":
        from .whole_company_legacy import fork as legacy_fork

        return legacy_fork(record, step)
    if record.get("version") == "whole-company-world-2":
        from .whole_company_legacy_v2 import fork as legacy_v2_fork

        return legacy_v2_fork(record, step)
    return fork_world(record, step, VERSION, WholeCompanyWorld, replay_fn=replay, use_edition=True)
