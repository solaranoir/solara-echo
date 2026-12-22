"""Reproducible CLI entry point for building and verifying calibrated dataset snapshots (SE-P3-S03).

Usage:
    python -m app.solaraecho.data.cli build \\
        --dataset-id pdx_vhf_2026 \\
        --input path/to/measurements.csv \\
        --output-dir path/to/datasets

    python -m app.solaraecho.data.cli verify \\
        --snapshot-dir path/to/datasets/pdx_vhf_2026/pdx_vhf_2026-<hash12>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.solaraecho.data.ingestion import FieldUnitSpec, IngestionDefaults
from app.solaraecho.data.quality import QualityFilterConfig
from app.solaraecho.data.versioning import build_dataset_snapshot, verify_dataset_snapshot
from app.solaraecho.errors import SolaraEchoError


def _load_optional_json(path: Path | None) -> dict[str, object] | None:
    if path is None:
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise SolaraEchoError(
            f"Configuration file {path} must contain a JSON object",
            code="invalid_config_file",
        )
    return raw


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.solaraecho.data.cli",
        description="Build and verify immutable SolaraEcho calibrated observation snapshots.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build_cmd = sub.add_parser("build", help="Ingest, filter, and persist a dataset snapshot.")
    build_cmd.add_argument("--dataset-id", required=True, help="Stable lowercase dataset slug.")
    build_cmd.add_argument(
        "--input",
        dest="inputs",
        action="append",
        required=True,
        type=Path,
        help="Input field measurement file (CSV/JSON/JSONL/Parquet). Repeatable.",
    )
    build_cmd.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="Root directory where <dataset_id>/<dataset_version>/ is created.",
    )
    build_cmd.add_argument(
        "--filter-config",
        type=Path,
        default=None,
        help="Optional JSON file matching QualityFilterConfig.",
    )
    build_cmd.add_argument(
        "--defaults",
        type=Path,
        default=None,
        help="Optional JSON file matching IngestionDefaults.",
    )
    build_cmd.add_argument(
        "--unit-spec",
        type=Path,
        default=None,
        help="Optional JSON file matching FieldUnitSpec.",
    )

    verify_cmd = sub.add_parser("verify", help="Verify SHA-256 and schema integrity of a snapshot.")
    verify_cmd.add_argument(
        "--snapshot-dir",
        required=True,
        type=Path,
        help="Path to the versioned snapshot directory containing manifest.json.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "build":
            raw_filter = _load_optional_json(args.filter_config)
            raw_defaults = _load_optional_json(args.defaults)
            raw_units = _load_optional_json(args.unit_spec)
            manifest, snapshot_dir = build_dataset_snapshot(
                dataset_id=args.dataset_id,
                input_paths=args.inputs,
                output_dir=args.output_dir,
                filter_config=(
                    QualityFilterConfig.model_validate(raw_filter)
                    if raw_filter is not None
                    else None
                ),
                defaults=(
                    IngestionDefaults.model_validate(raw_defaults)
                    if raw_defaults is not None
                    else None
                ),
                unit_spec=(
                    FieldUnitSpec.model_validate(raw_units) if raw_units is not None else None
                ),
            )
            build_output = {
                "status": "built",
                "snapshot_dir": str(snapshot_dir),
                "manifest": manifest.model_dump(mode="json"),
            }
            print(json.dumps(build_output, indent=2, sort_keys=True))
            return 0

        if args.command == "verify":
            manifest = verify_dataset_snapshot(args.snapshot_dir)
            verify_output = {
                "status": "verified",
                "snapshot_dir": str(args.snapshot_dir),
                "dataset_version": manifest.dataset_version,
                "content_sha256": manifest.content_sha256,
                "retained_records": manifest.retained_records,
            }
            print(json.dumps(verify_output, indent=2, sort_keys=True))
            return 0
    except SolaraEchoError as exc:
        print(
            json.dumps({"status": "error", "code": exc.code, "message": exc.message}, indent=2),
            file=sys.stderr,
        )
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
