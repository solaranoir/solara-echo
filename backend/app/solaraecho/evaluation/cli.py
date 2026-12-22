"""Reproducible CLI for Phase 3 spatial-holdout baseline benchmarking (SE-P3-S07).

Usage:
    # Benchmark a curated versioned dataset snapshot:
    python -m app.solaraecho.evaluation.cli benchmark \\
        --dataset-dir path/to/datasets/<id>/<version> \\
        --holdout-group us_or_pdx_urban \\
        --buffer-m 5000

    # Reproduce the bundled Phase 3 reference campaign benchmark end-to-end:
    python -m app.solaraecho.evaluation.cli reference-demo --work-dir /tmp/se-p3-demo
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.solaraecho.data.versioning import build_dataset_snapshot
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.evaluation.baseline_report import (
    DEFAULT_REFERENCE_CAMPAIGN_PATH,
    render_baseline_report_markdown,
    run_baseline_benchmark,
)
from app.solaraecho.evaluation.field import SpatialHoldoutConfig
from app.solaraecho.features.pipeline import build_feature_table_snapshot


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.solaraecho.evaluation.cli",
        description="Run reproducible Phase 3 spatial-holdout baseline benchmarks.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    bench = sub.add_parser("benchmark", help="Benchmark physics baselines on a dataset snapshot.")
    bench.add_argument("--dataset-dir", required=True, type=Path)
    bench.add_argument("--feature-dir", type=Path, default=None)
    bench.add_argument("--holdout-group", dest="holdout_groups", action="append", default=[])
    bench.add_argument("--buffer-m", type=float, default=5_000.0)
    bench.add_argument("--seed", type=int, default=2026)
    bench.add_argument("--output-json", type=Path, default=None)
    bench.add_argument("--output-md", type=Path, default=None)

    demo = sub.add_parser(
        "reference-demo",
        help="Build snapshots from the bundled reference fixture and run the baseline benchmark.",
    )
    demo.add_argument("--work-dir", required=True, type=Path)
    demo.add_argument("--output-json", type=Path, default=None)
    demo.add_argument("--output-md", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "benchmark":
            split_cfg = SpatialHoldoutConfig(
                holdout_groups=tuple(args.holdout_groups),
                buffer_distance_m=args.buffer_m,
                split_seed=args.seed,
            )
            report = run_baseline_benchmark(
                dataset_snapshot_dir=args.dataset_dir,
                feature_snapshot_dir=args.feature_dir,
                split_config=split_cfg,
            )
        elif args.command == "reference-demo":
            ds_root = args.work_dir / "datasets"
            ft_root = args.work_dir / "features"
            _, ds_dir = build_dataset_snapshot(
                dataset_id="phase3_reference_campaign",
                input_paths=[DEFAULT_REFERENCE_CAMPAIGN_PATH],
                output_dir=ds_root,
            )
            _, ft_dir = build_feature_table_snapshot(
                dataset_snapshot_dir=ds_dir,
                output_dir=ft_root,
            )
            split_cfg = SpatialHoldoutConfig(
                holdout_groups=("us_ca_bay_urban", "us_wa_puget_suburban"),
                buffer_distance_m=10_000.0,
                split_seed=2026,
            )
            report = run_baseline_benchmark(
                dataset_snapshot_dir=ds_dir,
                feature_snapshot_dir=ft_dir,
                split_config=split_cfg,
                reproduction_command=(
                    "cd backend && python -m app.solaraecho.evaluation.cli "
                    "reference-demo --work-dir /tmp/solaraecho-phase3-demo"
                ),
            )
        else:
            return 1

        json_text = json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
        md_text = render_baseline_report_markdown(report)
        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(json_text, encoding="utf-8")
        if args.output_md is not None:
            args.output_md.parent.mkdir(parents=True, exist_ok=True)
            args.output_md.write_text(md_text, encoding="utf-8")

        summary = {
            "status": "completed",
            "dataset_version": report.dataset_version,
            "feature_pipeline_version": report.feature_pipeline_version,
            "decision": report.checkpoint_assessment.decision,
            "real_field_data_verified": report.checkpoint_assessment.real_field_data_verified,
            "holdout_samples": report.checkpoint_assessment.holdout_sample_count,
            "models_evaluated": [r.spec_id for r in report.model_reports],
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    except SolaraEchoError as exc:
        print(
            json.dumps({"status": "error", "code": exc.code, "message": exc.message}, indent=2),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
