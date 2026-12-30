"""``sable-worldgen`` CLI for compiling, validating, and inspecting WorldPack specs."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .archetypes import ARCHETYPE_CATALOG, sable_harbor_reference_worldpack
from .compiler import ProceduralWorldCompiler, validate_worldpack_invariants
from .spec import ARCHETYPE_IDS, WorldPackSpec, load_worldpack, save_worldpack


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sable-worldgen",
        description="Procedural Enterprise WorldGen ('Enterprise MJCF') & WorldPack SDK CLI",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("archetypes", help="List available procedural enterprise archetypes.")

    p_schema = sub.add_parser("schema", help="Export the WorldPackSpec JSON Schema.")
    p_schema.add_argument("--out", type=str, default=None, help="Optional output file path.")

    p_ref = sub.add_parser(
        "reference-pack",
        help="Emit or inspect the canonical Sable Harbor reference WorldPack.",
    )
    p_ref.add_argument("--out", type=str, default=None, help="Optional output JSON path.")
    p_ref.add_argument(
        "--validate",
        action="store_true",
        help="Run full double-entry & safety invariant checks on the reference pack.",
    )

    p_comp = sub.add_parser(
        "compile",
        help=(
            "Compile a procedural archetype (archetype, seed, split) into a WorldPack & "
            "runtime preview."
        ),
    )
    p_comp.add_argument("--archetype", required=True, choices=list(ARCHETYPE_IDS))
    p_comp.add_argument("--seed", type=int, required=True)
    p_comp.add_argument(
        "--split",
        default="ood",
        choices=["train", "validation", "test", "stress", "ood"],
    )
    p_comp.add_argument("--periods", type=int, default=12)
    p_comp.add_argument("--staff-count", type=int, default=None)
    p_comp.add_argument(
        "--cap-structure",
        default=None,
        choices=["ESOP_UNLEVERAGED", "ESOP_LEVERAGED", "SPONSOR_PRIVATE", "PUBLIC_FLOAT"],
    )
    p_comp.add_argument(
        "--out", type=str, default=None, help="Write compiled WorldPackSpec JSON here."
    )
    p_comp.add_argument(
        "--preview-out",
        type=str,
        default=None,
        help="Optional path to write full compiled preview payload JSON.",
    )

    p_val = sub.add_parser(
        "validate",
        help="Validate a WorldPack JSON/YAML file against schema & double-entry/safety invariants.",
    )
    p_val.add_argument("path", type=str, help="Path to WorldPack JSON or YAML file.")
    p_val.add_argument("--periods", type=int, default=6)
    p_val.add_argument(
        "--skip-strategic",
        action="store_true",
        help="Skip Strategic v3 double-entry execution check (schema + structural checks only).",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    compiler = ProceduralWorldCompiler()

    if args.command == "archetypes":
        print(json.dumps(ARCHETYPE_CATALOG, indent=2, sort_keys=True))
        return 0

    if args.command == "schema":
        schema = WorldPackSpec.export_json_schema()
        text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            print(json.dumps({"written": str(out), "schema_version": schema["x-schema-version"]}))
        else:
            print(text, end="")
        return 0

    if args.command == "reference-pack":
        pack = sable_harbor_reference_worldpack()
        if args.out:
            save_worldpack(pack, args.out)
        result: dict[str, object] = {
            "world_id": pack.world_id,
            "classification": pack.classification,
            "fingerprint": pack.fingerprint(),
            "staff_count": len(pack.staff),
            "entity_count": len(pack.entities),
            "business_line_count": len(pack.business_lines),
            "counterparty_count": len(pack.counterparties),
            "written": args.out,
        }
        if args.validate:
            result["invariants"] = validate_worldpack_invariants(pack)
        print(json.dumps(result, indent=2, sort_keys=True))
        if args.validate and not result["invariants"]["passed"]:  # type: ignore[index]
            return 1
        return 0

    if args.command == "compile":
        bundle = compiler.compile(
            args.archetype,
            args.seed,
            args.split,
            periods=args.periods,
            staff_count=args.staff_count,
            cap_structure=args.cap_structure,
        )
        if args.out:
            save_worldpack(bundle.spec, args.out)
        preview = bundle.preview_payload()
        if args.preview_out:
            pout = Path(args.preview_out)
            pout.parent.mkdir(parents=True, exist_ok=True)
            pout.write_text(json.dumps(preview, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "world_id": bundle.spec.world_id,
                    "company_name": bundle.spec.company_name,
                    "archetype": bundle.spec.archetype,
                    "fingerprint": bundle.fingerprint,
                    "invariants_passed": bundle.invariants["passed"],
                    "strategic_head_hash": bundle.strategic_run_summary["head_hash"],
                    "tprm_state_sha256": bundle.counterparty_world["state_sha256"],
                    "staff_count": len(bundle.spec.staff),
                    "written": args.out,
                    "preview_written": args.preview_out,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if bundle.invariants["passed"] else 1

    if args.command == "validate":
        pack = load_worldpack(args.path)
        report = validate_worldpack_invariants(
            pack,
            run_strategic_check=not args.skip_strategic,
            periods=args.periods,
        )
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["passed"] else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
