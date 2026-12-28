import json
import threading

from fastapi.testclient import TestClient

from enterprise.audit_suite import custom, review
from enterprise.audit_suite.engine import COLLECTIONS
from enterprise.audit_suite.service import create_app
from enterprise.audit_suite.store import DomainError


def test_actual_routes_actor_isolation_durable_completion_and_no_prompt_leak(tmp_path, monkeypatch):
    app = create_app(tmp_path / "audit", background_jobs=True, allowed_hosts=["testserver"])
    engine = app.state.engine
    owner = engine.store.provision("Neutral learner", ["learner"])
    other = engine.store.provision("Other learner", ["learner"])
    state = {key: [] for key in COLLECTIONS}
    state.update(
        title="Neutral work",
        phase="ACTIVE",
        mode="CLEAN",
        discipline="IT",
        scope={"boundaries": ["corporate"]},
        simulated_at="2027-01-01T00:00:00Z",
        configuration={},
    )
    state["meetings"] = [{"id": "M1", "kind": "KICKOFF", "person_id": "P1", "messages": []}]
    state["people"] = [{"id": "P1", "name": "Neutral contact"}]
    state = engine.store.create(owner["id"], state, "create")
    engine.store.grant(state["id"], other["id"], "learn")
    release = threading.Event()

    def conversation(*args):
        assert release.wait(5)
        return {"text": "Company answer", "source_refs": [], "proposed_actions": []}

    monkeypatch.setattr(engine, "_conversation", conversation)
    client = TestClient(app, base_url="https://testserver")
    path = f"/api/engagements/{state['id']}/jobs"
    headers = {"authorization": f"Bearer {owner['credential']}"}
    command = {
        "command_id": "bg1",
        "expected_revision": state["revision"],
        "kind": "meeting.message",
        "payload": {"meeting_id": "M1", "content": "PRIVATE QUESTION"},
    }
    try:
        response = client.post(path, headers=headers, json=command)
        assert response.status_code == 200, response.text
        job = response.json()
        assert job["status"] in {"PENDING", "RUNNING"}
        assert "PRIVATE QUESTION" not in response.text
        visible = client.get(path, headers=headers)
        assert len(visible.json()["jobs"]) == 1
        assert "payload" not in visible.text
        other_headers = {"authorization": f"Bearer {other['credential']}"}
        assert client.get(path, headers=other_headers).json()["jobs"] == []
        assert (
            client.post(
                path + "/" + job["id"] + "/retry",
                headers=other_headers,
                json={"observed_job_revision": job["job_revision"]},
            ).status_code
            == 404
        )
        assert client.get(path).status_code == 401
        original = client.get(path + "/" + job["id"] + "/input", headers=headers)
        assert original.status_code == 200
        assert original.json() == command
        assert (
            client.get(path + "/" + job["id"] + "/input", headers=other_headers).status_code == 404
        )
    finally:
        release.set()
        for thread in list(app.state.background_jobs.threads.values()):
            thread.join(5)
    completed = client.get(path, headers=headers).json()["jobs"][0]
    assert completed["status"] == "COMPLETED"
    repeated = client.post(path, headers=headers, json=command)
    assert repeated.json()["id"] == completed["id"]
    assert repeated.json()["status"] == "COMPLETED"
    assert (
        client.post(
            path + "/" + job["id"] + "/retry",
            headers=headers,
            json={"observed_job_revision": completed["job_revision"]},
        ).status_code
        == 409
    )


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


def _join_jobs(app):
    for thread in list(app.state.background_jobs.threads.values()):
        thread.join(5)
        assert not thread.is_alive()


def test_bootstrap_and_routes_enforce_per_command_permissions_and_ai_jobs(tmp_path, monkeypatch):
    app = create_app(
        tmp_path / "audit",
        inference_config=_inference_config(tmp_path),
        background_jobs=True,
        allowed_hosts=["testserver"],
    )
    engine = app.state.engine
    instructor = engine.store.provision("Instructor", ["instructor"])
    learner = engine.store.provision("Learner", ["learner"])
    reviewer = engine.store.provision("Reviewer", ["reviewer"])

    base = {key: [] for key in COLLECTIONS}
    base.update(
        title="AI routes",
        mode="CLEAN",
        discipline="IT",
        scope={"boundaries": ["corporate"], "programs": ["SOC2"]},
        simulated_at="2027-01-01T00:00:00Z",
        configuration={},
        meetings=[{"id": "M1", "kind": "KICKOFF", "person_id": "P1", "messages": []}],
        people=[{"id": "P1", "name": "Neutral contact"}],
        workpapers=[
            {
                "id": "WP-1",
                "title": "WP",
                "prepared_by": instructor["id"],
                "versions": [{"version": 1, "text": "PRIVATE WP"}],
            }
        ],
    )
    active = engine.store.create(instructor["id"], {**base, "phase": "ACTIVE"}, "create-active")
    configuring = engine.store.create(
        instructor["id"], {**base, "phase": "CONFIGURING"}, "create-config"
    )
    for eng in (active, configuring):
        engine.store.grant(eng["id"], learner["id"], "learn")
        engine.store.grant(eng["id"], reviewer["id"], "review")

    client = TestClient(app, base_url="https://testserver")
    inst_headers = {"authorization": f"Bearer {instructor['credential']}"}
    learn_headers = {"authorization": f"Bearer {learner['credential']}"}
    rev_headers = {"authorization": f"Bearer {reviewer['credential']}"}

    boot = client.get("/api/bootstrap", headers=learn_headers)
    assert boot.status_code == 200
    assert boot.json()["background_command_kinds"] == [
        "meeting.message",
        "review.experimental",
        "scenario.custom.author",
        "scenario.custom.edit",
    ]

    # Reviewer cannot submit meeting.message or scenario.custom.* via HTTP.
    assert (
        client.post(
            f"/api/engagements/{active['id']}/jobs",
            headers=rev_headers,
            json={
                "command_id": "rev-msg",
                "expected_revision": active["revision"],
                "kind": "meeting.message",
                "payload": {"meeting_id": "M1", "content": "Hi"},
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/engagements/{configuring['id']}/jobs",
            headers=rev_headers,
            json={
                "command_id": "rev-custom",
                "expected_revision": configuring["revision"],
                "kind": "scenario.custom.author",
                "payload": {"selector_id": "MM-01", "text": "Draft"},
            },
        ).status_code
        == 403
    )

    # Learner cannot submit scenario.custom.* via HTTP.
    for kind in ("scenario.custom.author", "scenario.custom.edit"):
        assert (
            client.post(
                f"/api/engagements/{configuring['id']}/jobs",
                headers=learn_headers,
                json={
                    "command_id": f"learn-{kind}",
                    "expected_revision": configuring["revision"],
                    "kind": kind,
                    "payload": {},
                },
            ).status_code
            == 403
        )

    # Reviewer can submit review.experimental and complete it.
    monkeypatch.setattr(
        review,
        "run",
        lambda *args, **kwargs: {
            "id": "AI-REVIEW-ROUTE",
            "kind": "EXPERIMENTAL_AI",
            "warning": "Experimental",
            "input_digest": "d" * 64,
            "input_layers": {"observable_layer": {"workpaper_ids": ["WP-1"]}},
            "result": {"text": "Route observation", "source_refs": []},
            "status": "SUGGESTIONS_ONLY",
            "appeals": [],
            "human_acceptance": "NOT_REVIEWED",
            "automatic_training": False,
            "whole_audit_grade": None,
        },
    )
    rev_resp = client.post(
        f"/api/engagements/{active['id']}/jobs",
        headers=rev_headers,
        json={
            "command_id": "rev-exp-route",
            "expected_revision": active["revision"],
            "kind": "review.experimental",
            "payload": {"experimental_consent": True, "workpaper_ids": ["WP-1"]},
        },
    )
    assert rev_resp.status_code == 200, rev_resp.text
    _join_jobs(app)
    rev_jobs = client.get(f"/api/engagements/{active['id']}/jobs", headers=rev_headers)
    assert rev_jobs.status_code == 200
    assert rev_jobs.json()["jobs"][0]["status"] == "COMPLETED"
    assert rev_jobs.json()["jobs"][0]["kind"] == "review.experimental"

    # Instructor can submit scenario.custom.author and scenario.custom.edit without leaking payload.
    counter = {"n": 0}

    def fake_prepare(eng, state, kind, payload):
        counter["n"] += 1
        return {
            "id": f"CUSTOM-{counter['n']:024x}",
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
    author_resp = client.post(
        f"/api/engagements/{configuring['id']}/jobs",
        headers=inst_headers,
        json={
            "command_id": "inst-author",
            "expected_revision": configuring["revision"],
            "kind": "scenario.custom.author",
            "payload": {"selector_id": "MM-01", "text": "PRIVATE AUTHOR TEXT"},
        },
    )
    assert author_resp.status_code == 200, author_resp.text
    assert "PRIVATE AUTHOR TEXT" not in author_resp.text
    _join_jobs(app)
    listed = client.get(f"/api/engagements/{configuring['id']}/jobs", headers=inst_headers)
    assert listed.status_code == 200
    assert "PRIVATE AUTHOR TEXT" not in listed.text
    assert listed.json()["jobs"][0]["status"] == "COMPLETED"
    rev1 = listed.json()["jobs"][0]["result_revision"]

    edit_resp = client.post(
        f"/api/engagements/{configuring['id']}/jobs",
        headers=inst_headers,
        json={
            "command_id": "inst-edit",
            "expected_revision": rev1,
            "kind": "scenario.custom.edit",
            "payload": {
                "selector_id": "MM-01",
                "prior_draft_id": f"CUSTOM-{1:024x}",
                "variant": {"id": "draft", "title": "PRIVATE EDITED VARIANT"},
            },
        },
    )
    assert edit_resp.status_code == 200, edit_resp.text
    _join_jobs(app)
    listed_after_edit = client.get(
        f"/api/engagements/{configuring['id']}/jobs", headers=inst_headers
    )
    assert "PRIVATE EDITED VARIANT" not in listed_after_edit.text
    assert any(
        j["kind"] == "scenario.custom.edit" and j["status"] == "COMPLETED"
        for j in listed_after_edit.json()["jobs"]
    )

    # INFERENCE_UNAVAILABLE maps to sanitized FAILED job over HTTP.
    monkeypatch.setattr(
        review,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            DomainError("SECRET ENDPOINT DOWN", code="INFERENCE_UNAVAILABLE", status=503)
        ),
    )
    fail_resp = client.post(
        f"/api/engagements/{active['id']}/jobs",
        headers=learn_headers,
        json={
            "command_id": "learn-exp-unavailable",
            "expected_revision": active["revision"] + 1,
            "kind": "review.experimental",
            "payload": {"experimental_consent": True, "workpaper_ids": ["WP-1"]},
        },
    )
    assert fail_resp.status_code == 200, fail_resp.text
    _join_jobs(app)
    failed_job = client.get(f"/api/engagements/{active['id']}/jobs", headers=learn_headers).json()[
        "jobs"
    ][0]
    assert failed_job["status"] == "FAILED"
    assert failed_job["error_code"] == "INFERENCE_UNAVAILABLE"
    assert failed_job["error_message"]
    assert "SECRET" not in json.dumps(failed_job)
