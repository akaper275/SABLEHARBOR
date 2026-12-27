import io
import json
import wave

import pytest
from fastapi.testclient import TestClient

from enterprise.audit_suite import custom, review
from enterprise.audit_suite.background_jobs import BackgroundJobs
from enterprise.audit_suite.engine import COLLECTIONS, Engine
from enterprise.audit_suite.service import create_app
from enterprise.audit_suite.store import DomainError
from enterprise.audit_suite.voice import LocalVoice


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
        title="R3 Challenger Engagement",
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


def test_role_downgrade_between_submit_and_execute_blocks_execution(tmp_path, monkeypatch):
    engine = Engine(tmp_path / "audit", inference_config=_inference_config(tmp_path))
    instructor = engine.store.provision("Instructor", ["instructor"])["id"]
    state = _engagement_state(engine, instructor, phase="CONFIGURING")
    root = tmp_path / "jobs"
    root.mkdir(mode=0o700)
    jobs = BackgroundJobs(root, engine, max_workers=1)

    called = []
    monkeypatch.setattr(custom, "prepare", lambda *a, **kw: called.append(1) or {})
    job = jobs.submit(
        instructor,
        state["id"],
        {
            "command_id": "downgrade-custom-edit",
            "expected_revision": state["revision"],
            "kind": "scenario.custom.edit",
            "payload": {"selector_id": "MM-01", "text": "Updated draft"},
        },
    )
    engine.store.grant(state["id"], instructor, "review")
    assert jobs.listing(instructor, state["id"]) == []
    jobs._execute_job(instructor, state["id"], job["id"])
    assert called == []
    engine.store.grant(state["id"], instructor, "instruct")
    result = jobs.read(instructor, state["id"], job["id"])
    assert (result["status"], result["error_code"]) == ("FAILED", "ACCESS_DENIED")


def test_cross_role_and_cross_actor_isolation_for_ai_jobs(tmp_path, monkeypatch):
    engine = Engine(tmp_path / "audit", inference_config=_inference_config(tmp_path))
    inst1 = engine.store.provision("Inst1", ["instructor"])["id"]
    inst2 = engine.store.provision("Inst2", ["instructor"])["id"]
    learner = engine.store.provision("Learner", ["learner"])["id"]
    reviewer = engine.store.provision("Reviewer", ["reviewer"])["id"]
    configuring = _engagement_state(engine, inst1, phase="CONFIGURING")
    engine.store.grant(configuring["id"], inst2, "instruct")
    engine.store.grant(configuring["id"], learner, "learn")
    engine.store.grant(configuring["id"], reviewer, "review")

    root = tmp_path / "jobs"
    root.mkdir(mode=0o700)
    jobs = BackgroundJobs(root, engine, max_workers=1)

    author_job = jobs.submit(
        inst1,
        configuring["id"],
        {
            "command_id": "inst1-author",
            "expected_revision": configuring["revision"],
            "kind": "scenario.custom.author",
            "payload": {"selector_id": "MM-01", "text": "PRIVATE AUTHOR"},
        },
    )
    assert jobs.listing(inst2, configuring["id"]) == []
    with pytest.raises(DomainError) as err:
        jobs.read(inst2, configuring["id"], author_job["id"])
    assert err.value.status == 404

    for actor in (learner, reviewer):
        for kind in ("scenario.custom.author", "scenario.custom.edit"):
            with pytest.raises(DomainError) as deny_err:
                jobs.submit(
                    actor,
                    configuring["id"],
                    {
                        "command_id": f"{actor}-{kind}",
                        "expected_revision": configuring["revision"],
                        "kind": kind,
                        "payload": {},
                    },
                )
            assert deny_err.value.status == 403


def test_inference_none_omits_ai_kinds_from_bootstrap_and_rejects_submit(tmp_path):
    app = create_app(
        tmp_path / "audit",
        inference_config=None,
        background_jobs=True,
        allowed_hosts=["testserver"],
    )
    engine = app.state.engine
    inst = engine.store.provision("Instructor", ["instructor"])
    state = _engagement_state(engine, inst["id"], phase="CONFIGURING")
    client = TestClient(app, base_url="https://testserver")
    headers = {"authorization": f"Bearer {inst['credential']}"}
    boot = client.get("/api/bootstrap", headers=headers)
    assert boot.status_code == 200
    assert boot.json()["background_command_kinds"] == ["meeting.message"]
    for kind in ("review.experimental", "scenario.custom.author", "scenario.custom.edit"):
        resp = client.post(
            f"/api/engagements/{state['id']}/jobs",
            headers=headers,
            json={
                "command_id": f"unconfigured-{kind}",
                "expected_revision": state["revision"],
                "kind": kind,
                "payload": {},
            },
        )
        assert resp.status_code == 422


def test_integrity_503_not_misclassified_as_inference_unavailable(tmp_path, monkeypatch):
    """DomainError(code='INTEGRITY', status=503) must map to INTEGRITY."""
    engine = Engine(tmp_path / "audit", inference_config=_inference_config(tmp_path))
    actor = engine.store.provision("Instructor", ["instructor"])["id"]
    state = _engagement_state(engine, actor, phase="ACTIVE")
    root = tmp_path / "jobs"
    root.mkdir(mode=0o700)
    jobs = BackgroundJobs(root, engine, max_workers=1)

    monkeypatch.setattr(
        review,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            DomainError("Corrupted canonical state", code="INTEGRITY", status=503)
        ),
    )
    job = jobs.submit(
        actor,
        state["id"],
        {
            "command_id": "rev-integrity-503",
            "expected_revision": state["revision"],
            "kind": "review.experimental",
            "payload": {"experimental_consent": True, "workpaper_ids": ["WP-1"]},
        },
    )
    jobs.start(actor, state["id"], job["id"])
    jobs.threads[job["id"]].join(5)
    result = jobs.read(actor, state["id"], job["id"])
    assert result["status"] == "FAILED"
    assert result["error_code"] == "INTEGRITY"


def test_voice_synthesize_unicode_1500_1501_boundary(tmp_path, monkeypatch):
    for name in ["python", "tts", "ffmpeg"]:
        (tmp_path / name).touch()
    (tmp_path / "asr").mkdir()
    cfg = tmp_path / "voice.json"
    cfg.write_text(
        json.dumps(
            {
                "python": str(tmp_path / "python"),
                "tts_model": str(tmp_path / "tts"),
                "asr_model": str(tmp_path / "asr"),
                "ffmpeg": str(tmp_path / "ffmpeg"),
                "temporary": str(tmp_path / "tmp"),
            }
        )
    )
    cfg.chmod(0o600)
    adapter = LocalVoice(cfg)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 1600)
    wav_bytes = buf.getvalue()
    monkeypatch.setattr(adapter, "_run", lambda *a, **kw: wav_bytes)

    assert adapter.synthesize("é" * 1500)["mime"] == "audio/wav"
    with pytest.raises(DomainError, match="1–1500"):
        adapter.synthesize("é" * 1501)
