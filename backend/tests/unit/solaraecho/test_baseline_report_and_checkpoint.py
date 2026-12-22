"""Unit and CLI tests for Phase 3 baseline benchmark report and readiness checkpoint (SE-P3-S07)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.solaraecho import GeographicCoordinates, calculate_fspl_db, geodesic_distance_km
from app.solaraecho.data import build_dataset_snapshot
from app.solaraecho.evaluation import (
    DEFAULT_REFERENCE_CAMPAIGN_PATH,
    BaselineBenchmarkReport,
    Phase3ReadinessCriteria,
    SpatialHoldoutConfig,
    render_baseline_report_markdown,
    run_baseline_benchmark,
)
from app.solaraecho.evaluation.cli import main as eval_cli_main
from app.solaraecho.features import build_feature_table_snapshot


def _make_real_field_records(count_per_group: int = 8) -> list[dict[str, Any]]:
    groups = [
        ("real_region_a", "open_rural", 44.50, -123.00),
        ("real_region_b", "suburban", 45.50, -122.60),
        ("real_region_c", "urban", 47.60, -122.30),
        ("real_region_d", "urban", 37.77, -122.42),
    ]
    records: list[dict[str, Any]] = []
    idx = 0
    for g_name, env, lat0, lon0 in groups:
        for step in range(count_per_group):
            idx += 1
            freq = 146.52 if step % 2 == 0 else 915.0
            dev = "rx-field-1" if step % 2 == 0 else "rx-field-2"
            rx_lat = round(lat0 + 0.015 * (step + 1), 6)
            tx = GeographicCoordinates(latitude=lat0, longitude=lon0)
            rx = GeographicCoordinates(latitude=rx_lat, longitude=lon0)
            fspl = calculate_fspl_db(
                distance_km=geodesic_distance_km(tx, rx),
                frequency_mhz=freq,
            )
            tx_power = 37.0
            obs_pl = round(fspl + 8.0 + (step % 3) * 2.0, 4)
            records.append(
                {
                    "observation_id": f"real-{idx:04d}",
                    "observed_at_utc": f"2026-07-01T10:{idx // 60:02d}:{idx % 60:02d}Z",
                    "tx_latitude": lat0,
                    "tx_longitude": lon0,
                    "rx_latitude": rx_lat,
                    "rx_longitude": lon0,
                    "frequency_mhz": freq,
                    "tx_power_dbm": tx_power,
                    "tx_antenna_gain_dbi": 0.0,
                    "rx_antenna_gain_dbi": 0.0,
                    "tx_height_agl_m": 20.0,
                    "rx_height_agl_m": 2.0,
                    "received_power_dbm": round(tx_power - obs_pl, 4),
                    "environment": env,
                    "receiver_device_id": dev,
                    "calibration_status": "calibrated",
                    "calibration_uncertainty_db": 0.9,
                    "campaign_id": "pnw_calibrated_drive_2026",
                    "source_system": "field_drive_test",
                    "measurement_conditions": "Calibrated mobile drive campaign",
                    "license": "CC-BY-4.0",
                    "geographic_group": g_name,
                }
            )
    return records


class TestBaselineBenchmarkAndReadinessCheckpoint:
    def test_reference_campaign_benchmark_is_reproducible_and_flags_collection_gaps(
        self, tmp_path: Path
    ) -> None:
        _, ds_dir = build_dataset_snapshot(
            dataset_id="phase3_ref",
            input_paths=[DEFAULT_REFERENCE_CAMPAIGN_PATH],
            output_dir=tmp_path / "ds",
        )
        _, ft_dir = build_feature_table_snapshot(
            dataset_snapshot_dir=ds_dir,
            output_dir=tmp_path / "ft",
        )
        split_cfg = SpatialHoldoutConfig(
            holdout_groups=("us_ca_bay_urban", "us_wa_puget_suburban"),
            buffer_distance_m=10_000.0,
        )

        r1 = run_baseline_benchmark(
            dataset_snapshot_dir=ds_dir,
            feature_snapshot_dir=ft_dir,
            split_config=split_cfg,
        )
        r2 = run_baseline_benchmark(
            dataset_snapshot_dir=ds_dir,
            feature_snapshot_dir=ft_dir,
            split_config=split_cfg,
        )
        assert r1 == r2
        assert render_baseline_report_markdown(r1) == render_baseline_report_markdown(r2)
        assert [m.spec_id for m in r1.model_reports] == [
            "fspl_baseline",
            "fspl_terrain_checked",
            "log_distance_n2_5",
            "log_distance_n3_0",
        ]
        assert r1.empirical_accuracy_claimed is False
        assert r1.checkpoint_assessment.real_field_data_verified is False
        assert r1.checkpoint_assessment.decision == "collect_more_field_data"
        assert r1.checkpoint_assessment.owner_approval_required is True
        assert any("reference fixture" in gap for gap in r1.checkpoint_assessment.collection_gaps)
        assert len(r1.environment_target_proposals) == 2

        # Enforces guard preventing empirical_accuracy_claimed=True on non-real fixtures
        with pytest.raises(ValidationError, match="empirical_accuracy_claimed must be False"):
            BaselineBenchmarkReport(**{**r1.model_dump(), "empirical_accuracy_claimed": True})

    def test_real_diverse_field_campaign_passes_phase3_readiness_criteria(
        self, tmp_path: Path
    ) -> None:
        src = tmp_path / "real_campaign.json"
        src.write_text(json.dumps(_make_real_field_records(count_per_group=10)), encoding="utf-8")
        _, ds_dir = build_dataset_snapshot(
            dataset_id="pnw_real_drive",
            input_paths=[src],
            output_dir=tmp_path / "ds",
        )
        report = run_baseline_benchmark(
            dataset_snapshot_dir=ds_dir,
            split_config=SpatialHoldoutConfig(
                holdout_groups=("real_region_c", "real_region_d"),
                buffer_distance_m=10_000.0,
            ),
            criteria=Phase3ReadinessCriteria(min_holdout_samples=20),
        )
        assess = report.checkpoint_assessment
        assert assess.real_field_data_verified is True
        assert assess.decision == "ready_for_ml"
        assert assess.collection_gaps == ()
        assert assess.holdout_sample_count == 20
        assert assess.geographic_group_count == 4
        assert assess.environment_count == 3
        assert assess.frequency_band_count == 2
        assert assess.receiver_device_count == 2
        assert all(
            prop.target_status == "field_derived_proposal"
            for prop in report.environment_target_proposals
        )

    def test_cli_reference_demo_writes_reproducible_json_and_markdown(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out_json = tmp_path / "out" / "report.json"
        out_md = tmp_path / "out" / "report.md"
        rc = eval_cli_main(
            [
                "reference-demo",
                "--work-dir",
                str(tmp_path / "work"),
                "--output-json",
                str(out_json),
                "--output-md",
                str(out_md),
            ]
        )
        assert rc == 0
        summary = json.loads(capsys.readouterr().out)
        assert summary["status"] == "completed"
        assert summary["decision"] == "collect_more_field_data"
        assert summary["real_field_data_verified"] is False
        assert out_json.is_file()
        assert out_md.is_file()
        parsed_report = BaselineBenchmarkReport.model_validate(
            json.loads(out_json.read_text(encoding="utf-8"))
        )
        assert parsed_report.dataset_version == summary["dataset_version"]
        assert "End Phase 3 Readiness Checkpoint" in out_md.read_text(encoding="utf-8")
