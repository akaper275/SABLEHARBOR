import json
import threading

import pytest

from enterprise.audit_suite import custom, review
from enterprise.audit_suite.background_jobs import BackgroundJobs
from enterprise.audit_suite.engine import COLLECTIONS, Engine
from enterprise.audit_suite.store import DomainError


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    engine = Engine(tmp_path / "audit")
    actor = engine.store.provision("Local learner", ["learner"])["id"]
    state = {k: [] for k in COLLECTIONS}
    state.update(
        title="Background exercise",
        phase="ACTIVE",
        mode="CLEAN",
        discipline="IT",
        scope={"boundaries": ["corporate"]},
        simulated_at="2027-01-01T00:00:00Z",
        configuration={},
    )
    state["meetings"] = [{"id": "M1", "kind": "KICKOFF", "person_id": "P1", "messages": []}]
    state["people"] = [{"id": "P1", "name": "Local contact"}]
    state = engine.store.create(actor, state, "create")
    entered, release = threading.Event(), threading.Event()
    calls = []

    def conversation(*args):
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return {"text": "Bounded company statement", "source_refs": [], "proposed_actions": []}

    monkeypatch.setattr(engine, "_conversation", conversation)
    path = tmp_path / "jobs"
    path.mkdir(mode=0o700)
    jobs = BackgroundJobs(path, engine, max_workers=1, max_pending=2)
    command = {
        "command_id": "message1",
        "expected_revision": state["revision"],
        "kind": "meeting.message",
        "payload": {"meeting_id": "M1", "content": "PRIVATE QUESTION"},
    }
    yield jobs, engine, actor, state, command, entered, release, calls
    release.set()
    for thread in list(jobs.threads.values()):
        thread.join(5)


def finish(jobs, job_id):
    thread = jobs.threads.get(job_id)
    if thread:
        thread.join(5)
        assert not thread.is_alive()


@pytest.mark.parametrize(
    "error", [DomainError("Changed source", status=503), RuntimeError("guard")]
)
def test_post_commit_guard_failure_retains_committed_revision(fixture, error):
    jobs, engine, actor, state, command, _, release, _ = fixture
    checks = []

    def guard(*_):
        checks.append(1)
        if len(checks) == 2:
            raise error

    jobs.execution_guard = guard
    release.set()
    job = jobs.submit(actor, state["id"], command)
    jobs.start(actor, state["id"], job["id"])
    finish(jobs, job["id"])
    result = jobs.read(actor, state["id"], job["id"])
    committed = engine.store.get(actor, state["id"])
    assert result["status"] == "INTERRUPTED"
    assert result["error_code"] == "POST_COMMIT_UNVERIFIED"
    assert result["result_revision"] == committed["revision"] == state["revision"] + 1
    assert result["retry_requires_inspection"] is True
    assert len(committed["meetings"][0]["messages"]) == 2


def test_delayed_actual_engine_command_survives_reload_and_deduplicates(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    job = jobs.submit(actor, s["id"], command)
    jobs.start(actor, s["id"], job["id"])
    assert entered.wait(5)
    assert jobs.submit(actor, s["id"], command)["id"] == job["id"]
    reloaded = BackgroundJobs(jobs.root, e)
    assert reloaded.read(actor, s["id"], job["id"])["status"] == "RUNNING"
    reloaded.start(actor, s["id"], job["id"])
    assert "PRIVATE QUESTION" not in str(reloaded.listing(actor, s["id"]))
    release.set()
    finish(jobs, job["id"])
    assert jobs.read(actor, s["id"], job["id"])["status"] == "COMPLETED"
    assert len(calls) == 1
    assert len(e.store.get(actor, s["id"])["meetings"][0]["messages"]) == 2
    assert jobs.submit(actor, s["id"], command)["status"] == "COMPLETED"


def test_revision_conflict_never_rebases_or_retries(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    job = jobs.submit(actor, s["id"], command)
    jobs.start(actor, s["id"], job["id"])
    assert entered.wait(5)
    other = {**command, "command_id": "other", "kind": "local-neutral-change", "payload": {}}
    e.store.command(actor, s["id"], other, lambda state, *_: state, permissions={"learn"})
    release.set()
    finish(jobs, job["id"])
    result = jobs.read(actor, s["id"], job["id"])
    assert result["status"] == "CONFLICTED"
    assert jobs.submit(actor, s["id"], command)["status"] == "CONFLICTED"
    with pytest.raises(DomainError):
        jobs.retry(actor, s["id"], job["id"], observed_job_revision=result["job_revision"])
    assert not e.store.get(actor, s["id"])["meetings"][0]["messages"]


def test_current_permissions_rechecked_and_private_failure_sanitized(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    job = jobs.submit(actor, s["id"], command)
    jobs.start(actor, s["id"], job["id"])
    assert entered.wait(5)
    e.store.grant(s["id"], actor, "review")
    with pytest.raises(DomainError):
        jobs.read(actor, s["id"], job["id"])
    release.set()
    finish(jobs, job["id"])
    e.store.grant(s["id"], actor, "learn")
    result = jobs.read(actor, s["id"], job["id"])
    assert result["status"] == "FAILED" and result["error_code"] == "ACCESS_DENIED"
    assert not e.store.get(actor, s["id"])["meetings"][0]["messages"]
    other = e.store.provision("Other learner", ["learner"])["id"]
    e.store.grant(s["id"], other, "learn")
    with pytest.raises(DomainError):
        jobs.read(other, s["id"], job["id"])


def test_interrupted_restart_requires_explicit_inspection_retry(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    job = jobs.submit(actor, s["id"], command)
    with jobs._db() as db:
        jobs._transition(db, job["id"], "RUNNING")
    restarted = BackgroundJobs(jobs.root, e)
    interrupted = restarted.read(actor, s["id"], job["id"])
    assert interrupted["status"] == "INTERRUPTED" and calls == []
    with pytest.raises(DomainError):
        restarted.retry(actor, s["id"], job["id"], observed_job_revision=0)
    release.set()
    restarted.retry(actor, s["id"], job["id"], observed_job_revision=interrupted["job_revision"])
    finish(restarted, job["id"])
    assert restarted.read(actor, s["id"], job["id"])["status"] == "COMPLETED"


def test_pending_quota_and_worker_bound(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    first = jobs.submit(actor, s["id"], command)
    second = jobs.submit(actor, s["id"], {**command, "command_id": "message2"})
    with pytest.raises(DomainError, match="quota"):
        jobs.submit(actor, s["id"], {**command, "command_id": "message3"})
    jobs.start(actor, s["id"], first["id"])
    assert entered.wait(5)
    with pytest.raises(DomainError, match="capacity"):
        jobs.start(actor, s["id"], second["id"])
    assert jobs.read(actor, s["id"], second["id"])["status"] == "PENDING"
    release.set()
    finish(jobs, first["id"])


def test_private_exception_message_never_enters_status(fixture, monkeypatch):
    jobs, e, actor, s, command, entered, release, calls = fixture

    def fail(*args):
        raise RuntimeError("/private/path SECRET MODEL CONTENT")

    monkeypatch.setattr(e, "_conversation", fail)
    job = jobs.submit(actor, s["id"], command)
    jobs.start(actor, s["id"], job["id"])
    finish(jobs, job["id"])
    result = jobs.read(actor, s["id"], job["id"])
    assert result["status"] == "FAILED" and result["error_code"] == "EXECUTION_FAILED"
    assert "SECRET" not in str(result) and "/private" not in str(result)


def test_interrupted_after_committed_command_replays_receipt_without_compute(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    job = jobs.submit(actor, s["id"], command)
    release.set()
    e.command(actor, s["id"], command)
    assert len(calls) == 1
    with jobs._db() as db:
        jobs._transition(db, job["id"], "RUNNING")
    restarted = BackgroundJobs(jobs.root, e)
    interrupted = restarted.read(actor, s["id"], job["id"])
    restarted.retry(actor, s["id"], job["id"], observed_job_revision=interrupted["job_revision"])
    finish(restarted, job["id"])
    assert restarted.read(actor, s["id"], job["id"])["status"] == "COMPLETED"
    assert len(calls) == 1
    assert len(e.store.get(actor, s["id"])["meetings"][0]["messages"]) == 2


def test_explicit_input_inspection_is_authorized_and_not_in_listing(fixture):
    jobs, e, actor, s, command, entered, release, calls = fixture
    job = jobs.submit(actor, s["id"], command)
    assert jobs.input(actor, s["id"], job["id"]) == command
    assert "PRIVATE QUESTION" not in str(jobs.listing(actor, s["id"]))
    other = e.store.provision("Other", ["learner"])["id"]
    e.store.grant(s["id"], other, "learn")
    with pytest.raises(DomainError):
        jobs.input(other, s["id"], job["id"])
    e.store.grant(s["id"], actor, "review")
    with pytest.raises(DomainError):
        jobs.input(actor, s["id"], job["id"])


def _inference_config(tmp_path):
    path = tmp_path / "inference.json"
    path.write_text(
        json.dumps(
            {
                "endpoint": "http://127.0.0.1:8791",
                "model": "fixture",
                "api_key": "fixture-key",
            }
        )
    )
    path.chmod(0o600)
    return path


def _engagement_state(engine, actor, *, phase="ACTIVE"):
    state = {key: [] for key in COLLECTIONS}
    state.update(
        title="AI background work",
        phase=phase,
        mode="CLEAN",
        discipline="IT",
        scope={
            "boundaries": ["corporate"],
            "programs": ["SOC2"],
            "period_start": "2027-01-01",
            "period_end": "2027-12-31",
        },
        simulated_at="2027-06-01T00:00:00Z",
        configuration={},
        meetings=[{"id": "M1", "kind": "KICKOFF", "person_id": "P1", "messages": []}],
        people=[{"id": "P1", "name": "Local contact"}],
        workpapers=[
            {
                "id": "WP-1",
                "title": "Sample workpaper",
                "prepared_by": actor,
                "versions": [{"version": 1, "text": "PRIVATE WORKPAPER TEXT"}],
            }
        ],
    )
    return engine.store.create(actor, state, f"create-{phase.lower()}")


def test_supported_commands_advertise_ai_kinds_only_when_inference_configured(tmp_path):
    unconfigured = Engine(tmp_path / "audit-plain")
    actor = unconfigured.store.provision("Instructor", ["instructor"])["id"]
    state = _engagement_state(unconfigured, actor, phase="CONFIGURING")
    plain_root = tmp_path / "jobs-plain"
    plain_root.mkdir(mode=0o700)
    plain_jobs = BackgroundJobs(plain_root, unconfigured)
    assert plain_jobs.supported_commands() == ["meeting.message"]
    for kind in ("review.experimental", "scenario.custom.author", "scenario.custom.edit"):
        with pytest.raises(DomainError, match="supported background"):
            plain_jobs.submit(
                actor,
                state["id"],
                {
                    "command_id": f"cmd-{kind}",
                    "expected_revision": state["revision"],
                    "kind": kind,
                    "payload": {},
                },
            )

    configured = Engine(tmp_path / "audit-ai", inference_config=_inference_config(tmp_path))
    ai_root = tmp_path / "jobs-ai"
    ai_root.mkdir(mode=0o700)
    ai_jobs = BackgroundJobs(ai_root, configured)
    assert ai_jobs.supported_commands() == [
        "meeting.message",
        "review.experimental",
        "scenario.custom.author",
        "scenario.custom.edit",
    ]


def test_per_command_membership_authorization_and_ai_job_execution(tmp_path, monkeypatch):
    engine = Engine(tmp_path / "audit", inference_config=_inference_config(tmp_path))
    instructor = engine.store.provision("Instructor", ["instructor"])["id"]
    learner = engine.store.provision("Learner", ["learner"])["id"]
    reviewer = engine.store.provision("Reviewer", ["reviewer"])["id"]
    active = _engagement_state(engine, instructor, phase="ACTIVE")
    configuring = _engagement_state(engine, instructor, phase="CONFIGURING")
    for eng in (active, configuring):
        engine.store.grant(eng["id"], learner, "learn")
        engine.store.grant(eng["id"], reviewer, "review")

    root = tmp_path / "jobs"
    root.mkdir(mode=0o700)
    jobs = BackgroundJobs(root, engine, max_workers=2, max_pending=16)

    # Reviewer cannot submit meeting or custom authoring jobs.
    for kind, eng in (
        ("meeting.message", active),
        ("scenario.custom.author", configuring),
        ("scenario.custom.edit", configuring),
    ):
        with pytest.raises(DomainError) as err:
            jobs.submit(
                reviewer,
                eng["id"],
                {
                    "command_id": f"rev-denied-{kind}",
                    "expected_revision": eng["revision"],
                    "kind": kind,
                    "payload": {},
                },
            )
        assert err.value.status == 403

    # Learner cannot submit custom authoring jobs.
    for kind in ("scenario.custom.author", "scenario.custom.edit"):
        with pytest.raises(DomainError) as err:
            jobs.submit(
                learner,
                configuring["id"],
                {
                    "command_id": f"learn-denied-{kind}",
                    "expected_revision": configuring["revision"],
                    "kind": kind,
                    "payload": {},
                },
            )
        assert err.value.status == 403

    # Review job succeeds for both reviewer and learner, and hides payload in listing.
    monkeypatch.setattr(
        review,
        "run",
        lambda *args, **kwargs: {
            "id": "AI-REVIEW-1",
            "kind": "EXPERIMENTAL_AI",
            "warning": "Experimental",
            "input_digest": "d" * 64,
            "input_layers": {"observable_layer": {"workpaper_ids": ["WP-1"]}},
            "result": {"text": "Observation", "source_refs": []},
            "status": "SUGGESTIONS_ONLY",
            "appeals": [],
            "human_acceptance": "NOT_REVIEWED",
            "automatic_training": False,
            "whole_audit_grade": None,
        },
    )
    review_cmd = {
        "command_id": "rev-exp-1",
        "expected_revision": active["revision"],
        "kind": "review.experimental",
        "payload": {
            "experimental_consent": True,
            "workpaper_ids": ["WP-1"],
            "secret_note": "PRIVATE",
        },
    }
    rev_job = jobs.submit(reviewer, active["id"], review_cmd)
    assert jobs.input(reviewer, active["id"], rev_job["id"]) == review_cmd
    assert "PRIVATE" not in json.dumps(jobs.listing(reviewer, active["id"]))
    jobs.start(reviewer, active["id"], rev_job["id"])
    finish(jobs, rev_job["id"])
    assert jobs.read(reviewer, active["id"], rev_job["id"])["status"] == "COMPLETED"
    assert len(engine.store.get(reviewer, active["id"])["reviews"]) == 1

    # Instructor can run scenario.custom.author and scenario.custom.edit in background.
    draft_counter = {"n": 0}

    def fake_prepare(eng, state, kind, payload):
        draft_counter["n"] += 1
        return {
            "id": f"CUSTOM-{draft_counter['n']:024x}",
            "private_ref": "draft.json",
            "predecessor_id": payload.get("prior_draft_id"),
            "selector_id": "MM-01",
            "option_id": "MM-01.01",
            "status": "REVIEW_REQUIRED",
            "variant_digest": "a" * 64,
            "wrapper_digest": "b" * 64,
            "scope_digest": "c" * 64,
            "bounded_validation": "PASS",
            "critic_observations": 0,
        }

    monkeypatch.setattr(custom, "prepare", fake_prepare)
    author_cmd = {
        "command_id": "custom-author-1",
        "expected_revision": configuring["revision"],
        "kind": "scenario.custom.author",
        "payload": {"selector_id": "MM-01", "text": "PRIVATE PROMPT"},
    }
    author_job = jobs.submit(instructor, configuring["id"], author_cmd)
    assert "PRIVATE PROMPT" not in json.dumps(jobs.listing(instructor, configuring["id"]))
    jobs.start(instructor, configuring["id"], author_job["id"])
    finish(jobs, author_job["id"])
    done_author = jobs.read(instructor, configuring["id"], author_job["id"])
    assert done_author["status"] == "COMPLETED"

    edit_cmd = {
        "command_id": "custom-edit-1",
        "expected_revision": done_author["result_revision"],
        "kind": "scenario.custom.edit",
        "payload": {
            "selector_id": "MM-01",
            "prior_draft_id": f"CUSTOM-{1:024x}",
            "variant": {"id": "draft", "title": "PRIVATE VARIANT"},
        },
    }
    edit_job = jobs.submit(instructor, configuring["id"], edit_cmd)
    assert "PRIVATE VARIANT" not in json.dumps(jobs.listing(instructor, configuring["id"]))
    jobs.start(instructor, configuring["id"], edit_job["id"])
    finish(jobs, edit_job["id"])
    assert jobs.read(instructor, configuring["id"], edit_job["id"])["status"] == "COMPLETED"
    assert len(engine.store.get(instructor, configuring["id"])["custom_drafts"]) == 2

    # Downgrading learner -> review hides prior meeting.message job and blocks access.
    meeting_job = jobs.submit(
        learner,
        active["id"],
        {
            "command_id": "learn-msg-before-downgrade",
            "expected_revision": active["revision"] + 1,
            "kind": "meeting.message",
            "payload": {"meeting_id": "M1", "content": "Hello"},
        },
    )
    learner_rev_job = jobs.submit(
        learner,
        active["id"],
        {
            "command_id": "learn-rev-before-downgrade",
            "expected_revision": active["revision"] + 1,
            "kind": "review.experimental",
            "payload": {"experimental_consent": True, "workpaper_ids": ["WP-1"]},
        },
    )
    engine.store.grant(active["id"], learner, "review")
    listed_ids = [j["id"] for j in jobs.listing(learner, active["id"])]
    assert learner_rev_job["id"] in listed_ids
    assert meeting_job["id"] not in listed_ids
    with pytest.raises(DomainError) as read_err:
        jobs.read(learner, active["id"], meeting_job["id"])
    assert read_err.value.status == 403
    with pytest.raises(DomainError) as input_err:
        jobs.input(learner, active["id"], meeting_job["id"])
    assert input_err.value.status == 403

    # Downgrading instructor -> learn prevents executing pending scenario.custom.author job.
    other_inst = engine.store.provision("Second Instructor", ["instructor"])["id"]
    engine.store.grant(configuring["id"], other_inst, "instruct")
    pending_custom = jobs.submit(
        other_inst,
        configuring["id"],
        {
            "command_id": "inst-custom-before-downgrade",
            "expected_revision": configuring["revision"] + 2,
            "kind": "scenario.custom.author",
            "payload": {"selector_id": "MM-01", "text": "Draft"},
        },
    )
    engine.store.grant(configuring["id"], other_inst, "learn")
    assert jobs.listing(other_inst, configuring["id"]) == []
    with pytest.raises(DomainError) as custom_read_err:
        jobs.read(other_inst, configuring["id"], pending_custom["id"])
    assert custom_read_err.value.status == 403
    calls_before = draft_counter["n"]
    jobs._execute_job(other_inst, configuring["id"], pending_custom["id"])
    assert draft_counter["n"] == calls_before
    engine.store.grant(configuring["id"], other_inst, "instruct")
    failed = jobs.read(other_inst, configuring["id"], pending_custom["id"])
    assert (failed["status"], failed["error_code"]) == ("FAILED", "ACCESS_DENIED")


@pytest.mark.parametrize(
    "exc",
    [
        DomainError("PRIVATE ENDPOINT SECRET", code="INFERENCE_UNAVAILABLE", status=503),
        DomainError("Local review model is not configured SECRET", status=503),
    ],
)
def test_inference_unavailable_maps_to_sanitized_failed_status(tmp_path, monkeypatch, exc):
    engine = Engine(tmp_path / "audit", inference_config=_inference_config(tmp_path))
    actor = engine.store.provision("Instructor", ["instructor"])["id"]
    state = _engagement_state(engine, actor, phase="ACTIVE")
    root = tmp_path / "jobs"
    root.mkdir(mode=0o700)
    jobs = BackgroundJobs(root, engine, max_workers=1)

    def unavailable(*args, **kwargs):
        raise exc

    monkeypatch.setattr(review, "run", unavailable)
    job = jobs.submit(
        actor,
        state["id"],
        {
            "command_id": "rev-unavailable",
            "expected_revision": state["revision"],
            "kind": "review.experimental",
            "payload": {"experimental_consent": True, "workpaper_ids": ["WP-1"]},
        },
    )
    jobs.start(actor, state["id"], job["id"])
    finish(jobs, job["id"])
    result = jobs.read(actor, state["id"], job["id"])
    assert result["status"] == "FAILED"
    assert result["error_code"] == "INFERENCE_UNAVAILABLE"
    assert result["error_message"]
    assert result["retry_requires_inspection"] is True
    assert "SECRET" not in json.dumps(result)
    assert "PRIVATE" not in json.dumps(result)
