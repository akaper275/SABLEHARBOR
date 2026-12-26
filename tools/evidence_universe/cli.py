"""Command-line interface for ``python -m tools.evidence_universe``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from tools.evidence_universe.compiler import compile_universe
from tools.evidence_universe.intake import DEFAULT_SOURCE_ROOT
from tools.evidence_universe.manifest import verify_compiled_archive
from tools.evidence_universe.summon import (
    PERIOD_BOUNDS,
    SummonArchiveError,
    SummonInputError,
    summon_evidence,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.evidence_universe",
        description="Sable Harbor Enterprise Business Document & Evidence Universe Compiler",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_compile = sub.add_parser("compile", help="Compile source records into rendered artifacts")
    p_compile.add_argument(
        "--history",
        choices=("history-01", "history-02", "all"),
        default="all",
    )
    p_compile.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    p_compile.add_argument("--output-root", type=Path, default=Path("var/evidence-universe"))
    p_compile.add_argument("--workers", type=int, default=(os.cpu_count() or 4))
    p_compile.add_argument("--skip-source-verify", action="store_true")
    p_compile.add_argument("--json", action="store_true")

    p_summon = sub.add_parser("summon", help="Summon NAILEX evidence package for SH-* control(s)")
    p_summon.add_argument("--control", required=True, help="SH-XXX-NNN or ALL")
    p_summon.add_argument("--history", required=True, help="history-01 or history-02")
    p_summon.add_argument("--period", default="FY2027", help=f"One of {sorted(PERIOD_BOUNDS)}")
    p_summon.add_argument("--out", type=Path, default=None)
    p_summon.add_argument("--compiled-root", type=Path, default=Path("var/evidence-universe"))
    p_summon.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    p_summon.add_argument("--workers", type=int, default=(os.cpu_count() or 4))
    p_summon.add_argument("--no-compile", action="store_true")
    p_summon.add_argument("--skip-source-verify", action="store_true")
    p_summon.add_argument("--json", action="store_true")

    p_verify = sub.add_parser("verify", help="Verify compiled NAILEX archives and artifacts")
    p_verify.add_argument("--output-root", type=Path, default=Path("var/evidence-universe"))
    p_verify.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    p_verify.add_argument(
        "--history",
        choices=("history-01", "history-02", "all"),
        default="all",
    )
    p_verify.add_argument("--check-determinism", action="store_true")
    p_verify.add_argument("--skip-source-verify", action="store_true")
    p_verify.add_argument("--json", action="store_true")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "compile":
        if args.workers < 1:
            print("Error: --workers must be >= 1", file=sys.stderr)
            return 2
        result = compile_universe(
            source_root=args.source_root,
            output_root=args.output_root,
            history=args.history,
            workers=args.workers,
            skip_source_verify=args.skip_source_verify,
        )
        if args.json:
            print(json.dumps(result, sort_keys=True, indent=2))
        else:
            for hid, summary in sorted(result["histories"].items()):
                print(
                    f"Compiled {hid} ({summary['branch']}): "
                    f"{summary['artifact_count']} artifacts from "
                    f"{summary['source_version_count']} source versions "
                    f"-> {summary['manifest_path']}"
                )
        return 0

    if args.command == "summon":
        try:
            result = summon_evidence(
                control=args.control,
                history=args.history,
                period=args.period,
                out=args.out,
                compiled_root=args.compiled_root,
                source_root=args.source_root,
                workers=args.workers,
                no_compile=args.no_compile,
                skip_source_verify=args.skip_source_verify,
            )
        except SummonInputError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        except SummonArchiveError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 3
        if args.json:
            print(json.dumps(result, sort_keys=True, indent=2))
        else:
            print(
                f"Summoned {result['control']} ({result['history_id']}, {result['period']}): "
                f"{result['artifact_count']} artifacts across "
                f"{result['controls_covered']} controls -> {result['manifest_path']}"
            )
        return 0

    if args.command == "verify":
        result = verify_compiled_archive(
            args.output_root,
            source_root=args.source_root,
            history=args.history,
            check_determinism=args.check_determinism,
            skip_source_verify=args.skip_source_verify,
        )
        if args.json:
            print(json.dumps(result, sort_keys=True, indent=2))
        else:
            if result["ok"]:
                print(f"PASS: verified {sorted(result['histories'])}")
            else:
                print(f"FAIL: {result['failure_count']} verification failure(s)", file=sys.stderr)
                for msg in result["failures"][:50]:
                    print(f"  - {msg}", file=sys.stderr)
        return 0 if result["ok"] else 1

    return 2
