"""Preflight refuses changed identities before any final case."""

import copy
import gzip
import importlib.util
import json
import random
import shutil
from pathlib import Path

import pytest


@pytest.fixture
def benchmark(monkeypatch):
    examples = Path(__file__).resolve().parents[1] / "examples"
    monkeypatch.syspath_prepend(str(examples))
    path = examples / "capital_abstention_benchmark.py"
    spec = importlib.util.spec_from_file_location("capital_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _current_runtime_fixture(benchmark, monkeypatch, tmp_path):
    body = benchmark.U.unified_example()
    world = benchmark.U.Episode(body, "PUBLIC-UNIFIED", benchmark.PERIODS, 0)
    payloads = {}
    expected = {}
    for seed in ("0", "17", "42"):
        cp_body = {
            "format": benchmark.U.FORMAT,
            "version": benchmark.U.VERSION,
            "scenario_key": "PUBLIC-UNIFIED",
            "periods": benchmark.PERIODS,
            "binding": world.binding,
            "training_seed": int(seed),
            "training_episodes": 200,
            "method": "first_visit_mc",
            "q": {},
        }
        cp = {**cp_body, "sha256": benchmark.U.E.digest(cp_body)}
        member = f"artifacts/first_visit_mc-seed{seed}-episodes200.json.gz"
        payloads[member] = gzip.compress(json.dumps(cp).encode(), mtime=0)
        expected[seed] = cp["sha256"]

    selection = benchmark.read(benchmark.DEFAULT / "development-selection.json")
    selection["population"]["training_operating_seeds"] = {
        str(seed): [
            random.Random(f"{benchmark.U.VERSION}:{seed}:{i}").randrange(2**31) for i in range(200)
        ]
        for seed in (0, 17, 42)
    }
    (tmp_path / "development-selection.json").write_text(json.dumps(selection, indent=2) + "\n")
    shutil.copyfile(
        benchmark.DEFAULT / "static-vote-collapse.json",
        tmp_path / "static-vote-collapse.json",
    )
    monkeypatch.setattr(benchmark, "retained_payloads", lambda: payloads)
    monkeypatch.setattr(benchmark, "EXPECTED", expected)
    return benchmark.freeze(tmp_path), tmp_path


def test_all_three_identities_and_population_preflight(benchmark, monkeypatch, tmp_path):
    historical = benchmark.read(benchmark.DEFAULT / "freeze.json")
    assert historical["sha256"] == benchmark.U.E.digest(
        {k: v for k, v in historical.items() if k != "sha256"}
    )
    assert set(historical["checkpoints"]) == {"0", "17", "42"}
    assert historical["population_overlap"] == []
    assert historical["final_operating_seeds"]["published"] == list(range(9000, 9030))
    assert historical["final_operating_seeds"]["fresh_holdout"] == list(
        range(2130000000, 2130000060)
    )

    protocol, directory = _current_runtime_fixture(benchmark, monkeypatch, tmp_path)
    checkpoints = benchmark.preflight(protocol, directory)
    assert set(checkpoints) == {"0", "17", "42"}
    assert protocol["population_overlap"] == []


def test_changed_last_checkpoint_refused_before_evaluation(benchmark, monkeypatch, tmp_path):
    payloads = benchmark.retained_payloads()
    payloads["artifacts/first_visit_mc-seed42-episodes200.json.gz"] = b"invalid gzip"
    monkeypatch.setattr(benchmark, "retained_payloads", lambda: payloads)
    monkeypatch.setattr(benchmark, "evaluate_policy", lambda *a, **kw: pytest.fail("Final opened"))
    protocol = benchmark.read(benchmark.DEFAULT / "freeze.json")
    with pytest.raises((ValueError, OSError)):
        benchmark.run(protocol, benchmark.DEFAULT, tmp_path / "forbidden")
    assert not (tmp_path / "forbidden").exists()


@pytest.mark.parametrize("field", ["source", "final_operating_seeds", "checkpoints"])
def test_rehashed_changed_freeze_refused(benchmark, monkeypatch, tmp_path, field):
    protocol, directory = _current_runtime_fixture(benchmark, monkeypatch, tmp_path)
    tampered = copy.deepcopy(protocol)
    tampered[field] = {}
    tampered["sha256"] = benchmark.U.E.digest({k: v for k, v in tampered.items() if k != "sha256"})
    with pytest.raises(ValueError, match="Frozen source"):
        benchmark.preflight(tampered, directory)
