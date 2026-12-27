"""Black-box tests for determinism across workers/PYTHONHASHSEED, isolation, and verify."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.evidence_universe.conftest import (
    REQUIRED_MANIFEST_FIELDS,
    build_mini_source_root,
    find_entry,
    run_cli,
    sha256_file,
)


def _representative_subset(source_manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Select a multi-extension, multi-version subset across history-01 and history-02."""
    entries: list[dict[str, Any]] = []
    for history_id in ("history-01", "history-02"):
        entries.extend(
            [
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="backup_object",
                    record="B-BOISE-V2",
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="iam005-human.local_object",
                    record="LOCAL-IAM005-TRACE-OBJECT",
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="finance-history.journal_entry",
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="treasury-history.bank_reconciliation",
                    record="BREC-FTC-ARU-1000-202707",
                    version=1,
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="treasury-history.bank_reconciliation",
                    record="BREC-FTC-ARU-1000-202707",
                    version=2,
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="person-access-history.account_directory",
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="collab-history.produced_message",
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="collab-history.platform_audit_log",
                ),
                find_entry(
                    source_manifest,
                    history_id=history_id,
                    system="bcm.business_impact",
                ),
            ]
        )
    return entries


def test_parallel_workers_and_pythonhashseed_bit_for_bit_determinism(
    tmp_path: Path,
    source_manifest: dict[str, Any],
) -> None:
    """compile yields identical artifact sha256 and manifest.json bytes across workers/seeds."""
    mini_src = build_mini_source_root(
        tmp_path / "mini_src", source_manifest, _representative_subset(source_manifest)
    )

    out_a = tmp_path / "out_w1_seed1"
    out_b = tmp_path / "out_w4_seed42"

    proc_a = run_cli(
        "compile",
        "--history",
        "all",
        "--workers",
        "1",
        "--source-root",
        str(mini_src),
        "--output-root",
        str(out_a),
        env_overrides={"PYTHONHASHSEED": "1"},
    )
    assert proc_a.returncode == 0, proc_a.stderr

    proc_b = run_cli(
        "compile",
        "--history",
        "all",
        "--workers",
        "4",
        "--source-root",
        str(mini_src),
        "--output-root",
        str(out_b),
        env_overrides={"PYTHONHASHSEED": "42"},
    )
    assert proc_b.returncode == 0, proc_b.stderr

    for history_id in ("history-01", "history-02"):
        man_a_path = out_a / history_id / "manifest.json"
        man_b_path = out_b / history_id / "manifest.json"
        assert man_a_path.read_bytes() == man_b_path.read_bytes(), (
            f"manifest.json bytes differ for {history_id} between workers=1 and workers=4"
        )

        man_a = json.loads(man_a_path.read_text(encoding="utf-8"))
        for art in man_a["artifacts"]:
            file_a = out_a / history_id / art["path"]
            file_b = out_b / history_id / art["path"]
            assert file_a.is_file() and file_b.is_file()
            assert sha256_file(file_a) == art["sha256"]
            assert sha256_file(file_b) == art["sha256"]


def test_history_isolation_nailex_schema_and_acyclic_supersedes(
    tmp_path: Path,
    source_manifest: dict[str, Any],
) -> None:
    """Verify strict history-01/02 isolation, NAILEX fields, all 5 extensions, and supersedes."""
    mini_src = build_mini_source_root(
        tmp_path / "mini_src", source_manifest, _representative_subset(source_manifest)
    )
    out_dir = tmp_path / "out"
    proc = run_cli(
        "compile",
        "--history",
        "all",
        "--workers",
        "2",
        "--source-root",
        str(mini_src),
        "--output-root",
        str(out_dir),
    )
    assert proc.returncode == 0, proc.stderr

    m1 = json.loads((out_dir / "history-01" / "manifest.json").read_text(encoding="utf-8"))
    m2 = json.loads((out_dir / "history-02" / "manifest.json").read_text(encoding="utf-8"))

    assert m1["schema"] == "nailex-evidence-universe-v1"
    assert m2["schema"] == "nailex-evidence-universe-v1"
    assert m1["branch"] == "HARBOR-OPERATIONS-A"
    assert m2["branch"] == "HARBOR-OPERATIONS-B"

    ids_1 = {a["artifact_id"] for a in m1["artifacts"]}
    ids_2 = {a["artifact_id"] for a in m2["artifacts"]}
    assert ids_1.isdisjoint(ids_2)
    assert all(a["artifact_id"].startswith("history-01::") for a in m1["artifacts"])
    assert all(a["artifact_id"].startswith("history-02::") for a in m2["artifacts"])
    assert all("history-02" not in a["path"] for a in m1["artifacts"])
    assert all("history-01" not in a["path"] for a in m2["artifacts"])

    for manifest_obj, history_id in ((m1, "history-01"), (m2, "history-02")):
        by_id = {a["artifact_id"]: a for a in manifest_obj["artifacts"]}
        suffixes = {Path(a["path"]).suffix.lower() for a in manifest_obj["artifacts"]}
        assert suffixes == {".pdf", ".xlsx", ".png", ".eml", ".log"}, (
            f"Expected all 5 artifact extensions in {history_id}, got {suffixes}"
        )

        # Required NAILEX fields and acyclic supersedes chains.
        for art in manifest_obj["artifacts"]:
            for field in REQUIRED_MANIFEST_FIELDS:
                assert field in art
            seen = {art["artifact_id"]}
            cur = art["supersedes"]
            while cur is not None:
                assert cur in by_id, f"Dangling supersedes pointer {cur}"
                assert cur not in seen, f"Cycle in supersedes chain at {cur}"
                seen.add(cur)
                cur = by_id[cur]["supersedes"]

        # Confirm v2 bank_reconciliation supersedes v1.
        v1 = next(
            a
            for a in manifest_obj["artifacts"]
            if a["system"] == "treasury-history.bank_reconciliation" and a["version"] == 1
        )
        v2 = next(
            a
            for a in manifest_obj["artifacts"]
            if a["system"] == "treasury-history.bank_reconciliation" and a["version"] == 2
        )
        assert v1["supersedes"] is None
        assert v2["supersedes"] == v1["artifact_id"]


def test_verify_subcommand_exit_codes_valid_and_tampered(
    tmp_path: Path,
    source_manifest: dict[str, Any],
) -> None:
    """verify returns 0 on valid archives, 1 on tampered artifact or manifest, 2 on bad args."""
    mini_src = build_mini_source_root(
        tmp_path / "mini_src", source_manifest, _representative_subset(source_manifest)
    )
    out_dir = tmp_path / "out"
    comp = run_cli(
        "compile",
        "--history",
        "all",
        "--workers",
        "2",
        "--source-root",
        str(mini_src),
        "--output-root",
        str(out_dir),
    )
    assert comp.returncode == 0, comp.stderr

    ok = run_cli(
        "verify",
        "--output-root",
        str(out_dir),
        "--source-root",
        str(mini_src),
        "--history",
        "all",
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr

    bad_args = run_cli("verify", "--history", "history-99")
    assert bad_args.returncode == 2

    # Tamper with an artifact file -> exit 1
    man_path = out_dir / "history-01" / "manifest.json"
    man_orig = man_path.read_text(encoding="utf-8")
    man_data = json.loads(man_orig)
    target_art = out_dir / "history-01" / man_data["artifacts"][0]["path"]
    target_bytes = target_art.read_bytes()
    target_art.write_bytes(target_bytes + b"\nTAMPERED\n")

    tampered_file = run_cli(
        "verify",
        "--output-root",
        str(out_dir),
        "--source-root",
        str(mini_src),
        "--history",
        "history-01",
    )
    assert tampered_file.returncode == 1

    # Restore artifact and tamper with manifest.json -> exit 1
    target_art.write_bytes(target_bytes)
    man_data["artifacts"][0]["sha256"] = "0" * 64
    man_path.write_text(json.dumps(man_data, indent=2) + "\n", encoding="utf-8")

    tampered_manifest = run_cli(
        "verify",
        "--output-root",
        str(out_dir),
        "--source-root",
        str(mini_src),
        "--history",
        "history-01",
    )
    assert tampered_manifest.returncode == 1
