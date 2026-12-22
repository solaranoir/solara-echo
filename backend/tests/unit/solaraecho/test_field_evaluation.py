"""Unit tests for calibrated field evaluation, spatial holdouts, and lineage (SE-P3-S06)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.solaraecho import (
    GeographicCoordinates,
    calculate_fspl_db,
    geodesic_distance_km,
)
from app.solaraecho.data import build_dataset_snapshot, load_dataset_snapshot
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.evaluation import (
    FieldModelSpec,
    SpatialHoldoutConfig,
    build_spatial_holdout_split,
    evaluate_analytical_fixtures,
    evaluate_calibrated_field_dataset,
)
from app.solaraecho.features import FEATURE_PIPELINE_VERSION, build_feature_table_snapshot


def _raw_field_obs(
    obs_id: str,
    *,
    tx_lat: float,
    tx_lon: float,
    rx_lat: float,
    rx_lon: float,
    freq_mhz: float,
    excess_loss_over_fspl_db: float,
    group: str,
    env: str,
    device_id: str,
    timestamp: str,
    cal_uncertainty_db: float = 1.0,
) -> dict[str, Any]:
    tx = GeographicCoordinates(latitude=tx_lat, longitude=tx_lon)
    rx = GeographicCoordinates(latitude=rx_lat, longitude=rx_lon)
    fspl = calculate_fspl_db(distance_km=geodesic_distance_km(tx, rx), frequency_mhz=freq_mhz)
    observed_pl = fspl + excess_loss_over_fspl_db
    tx_power = 30.0
    rx_power = tx_power - observed_pl
    return {
        "observation_id": obs_id,
        "observed_at_utc": timestamp,
        "tx_latitude": tx_lat,
        "tx_longitude": tx_lon,
        "rx_latitude": rx_lat,
        "rx_longitude": rx_lon,
        "frequency_mhz": freq_mhz,
        "tx_power_dbm": tx_power,
        "tx_antenna_gain_dbi": 0.0,
        "rx_antenna_gain_dbi": 0.0,
        "tx_height_agl_m": 20.0,
        "rx_height_agl_m": 2.0,
        "received_power_dbm": rx_power,
        "environment": env,
        "receiver_device_id": device_id,
        "calibration_status": "calibrated",
        "calibration_uncertainty_db": cal_uncertainty_db,
        "campaign_id": "test_field_campaign",
        "source_system": "field_drive_test",
        "measurement_conditions": "Clear sky calibrated benchmark",
        "license": "CC-BY-4.0",
        "geographic_group": group,
    }


class TestSpatialHoldoutAndBufferIsolation:
    def test_enforces_zero_group_leakage_and_physical_buffer_exclusion(
        self, tmp_path: Path
    ) -> None:
        src = tmp_path / "obs.json"
        records = [
            # Holdout group at Portland (45.52, -122.68)
            _raw_field_obs(
                "hold-1",
                tx_lat=45.52,
                tx_lon=-122.68,
                rx_lat=45.56,
                rx_lon=-122.68,
                freq_mhz=146.52,
                excess_loss_over_fspl_db=10.0,
                group="region_pdx",
                env="urban",
                device_id="rx-a",
                timestamp="2026-06-15T14:00:00Z",
            ),
            # Different group name, but only ~2 km away -> MUST be excluded by 10 km buffer!
            _raw_field_obs(
                "near-border",
                tx_lat=45.54,
                tx_lon=-122.68,
                rx_lat=45.58,
                rx_lon=-122.68,
                freq_mhz=146.52,
                excess_loss_over_fspl_db=8.0,
                group="region_vancouver_border",
                env="suburban",
                device_id="rx-a",
                timestamp="2026-06-15T14:05:00Z",
            ),
            # Far group in Seattle (~230 km away) -> retained in in_region
            _raw_field_obs(
                "far-sea",
                tx_lat=47.60,
                tx_lon=-122.33,
                rx_lat=47.64,
                rx_lon=-122.33,
                freq_mhz=915.0,
                excess_loss_over_fspl_db=14.0,
                group="region_seattle",
                env="urban",
                device_id="rx-b",
                timestamp="2026-06-15T14:10:00Z",
            ),
        ]
        src.write_text(json.dumps(records), encoding="utf-8")
        _, ds_dir = build_dataset_snapshot(
            dataset_id="spatial_iso", input_paths=[src], output_dir=tmp_path / "ds"
        )
        _, observations = load_dataset_snapshot(ds_dir)

        split = build_spatial_holdout_split(
            observations,
            config=SpatialHoldoutConfig(
                holdout_groups=("region_pdx",),
                buffer_distance_m=10_000.0,
            ),
        )
        assert split.zero_group_leakage_verified is True
        assert split.holdout_ids == ("hold-1",)
        assert split.buffer_excluded_ids == ("near-border",)
        assert split.in_region_ids == ("far-sea",)
        assert set(split.in_region_groups).isdisjoint(set(split.holdout_groups))


class TestCalibratedFieldStratifiedMetricsAndLineage:
    def test_stratified_metrics_match_hand_calculated_residuals_and_persist_lineage(
        self, tmp_path: Path
    ) -> None:
        # Holdout observations with exact known FSPL residuals:
        #   obs-vhf-rural (VHF, open_rural, rx-a): observed = FSPL + 4.0 dB -> residual = -4.0 dB
        #   obs-uhf-urban (UHF, urban, rx-b):      observed = FSPL + 12.0 dB -> residual = -12.0 dB
        # Overall holdout residuals = [-4.0, -12.0]:
        #   signed_bias = -8.0 dB, MAE = 8.0 dB, RMSE = sqrt((16 + 144) / 2) = sqrt(80) ≈ 8.94427 dB
        src = tmp_path / "field.json"
        records = [
            _raw_field_obs(
                "train-1",
                tx_lat=47.60,
                tx_lon=-122.33,
                rx_lat=47.64,
                rx_lon=-122.33,
                freq_mhz=146.52,
                excess_loss_over_fspl_db=6.0,
                group="region_train",
                env="suburban",
                device_id="rx-a",
                timestamp="2026-06-15T12:00:00Z",
            ),
            _raw_field_obs(
                "obs-vhf-rural",
                tx_lat=45.52,
                tx_lon=-122.68,
                rx_lat=45.56,
                rx_lon=-122.68,
                freq_mhz=146.52,
                excess_loss_over_fspl_db=4.0,
                group="region_hold_a",
                env="open_rural",
                device_id="rx-a",
                timestamp="2026-06-15T13:00:00Z",
                cal_uncertainty_db=0.6,
            ),
            _raw_field_obs(
                "obs-uhf-urban",
                tx_lat=44.05,
                tx_lon=-121.31,
                rx_lat=44.09,
                rx_lon=-121.31,
                freq_mhz=915.0,
                excess_loss_over_fspl_db=12.0,
                group="region_hold_b",
                env="urban",
                device_id="rx-b",
                timestamp="2026-06-15T14:00:00Z",
                cal_uncertainty_db=1.4,
            ),
        ]
        src.write_text(json.dumps(records), encoding="utf-8")

        ds_manifest, ds_dir = build_dataset_snapshot(
            dataset_id="field_eval_test", input_paths=[src], output_dir=tmp_path / "ds"
        )
        ft_manifest, ft_dir = build_feature_table_snapshot(
            dataset_snapshot_dir=ds_dir, output_dir=tmp_path / "ft"
        )

        report = evaluate_calibrated_field_dataset(
            dataset_snapshot_dir=ds_dir,
            feature_snapshot_dir=ft_dir,
            model_spec=FieldModelSpec(
                spec_id="fspl_terrain_checked",
                model_id="fspl",
                terrain_provider_id="fixture_flat_earth",
            ),
            split_config=SpatialHoldoutConfig(
                holdout_groups=("region_hold_a", "region_hold_b"),
                buffer_distance_m=5_000.0,
            ),
            partition="holdout",
        )

        # Clearly separated from synthetic fixture runs
        synthetic = evaluate_analytical_fixtures()
        assert synthetic.dataset_kind == "synthetic_analytical"
        assert report.dataset_kind == "calibrated_field"
        assert report.evaluated_samples == 2
        assert report.failed_samples == 0

        # Exact hand-calculated overall holdout metrics
        assert math.isclose(
            report.overall_path_loss_metrics.signed_bias_db or 0.0, -8.0, abs_tol=1e-6
        )
        assert math.isclose(report.overall_path_loss_metrics.mae_db or 0.0, 8.0, abs_tol=1e-6)
        assert math.isclose(
            report.overall_path_loss_metrics.rmse_db or 0.0, math.sqrt(80.0), abs_tol=1e-6
        )
        assert math.isclose(report.mean_calibration_uncertainty_db or 0.0, 1.0, abs_tol=1e-6)

        # Stratified breakdowns by band, environment, geography, and device
        assert math.isclose(
            report.metrics_by_frequency_band["VHF (30-300 MHz)"].path_loss_metrics.mae_db or 0.0,
            4.0,
            abs_tol=1e-6,
        )
        assert math.isclose(
            report.metrics_by_frequency_band["UHF (300-3000 MHz)"].path_loss_metrics.mae_db or 0.0,
            12.0,
            abs_tol=1e-6,
        )
        assert set(report.metrics_by_environment) == {"open_rural", "urban"}
        assert set(report.metrics_by_geographic_group) == {"region_hold_a", "region_hold_b"}
        assert set(report.metrics_by_device) == {"rx-a", "rx-b"}

        # Full lineage recorded
        assert report.lineage.model_id == "fspl"
        assert report.lineage.model_version == "0.1.0"
        assert report.lineage.dataset_version == ds_manifest.dataset_version
        assert report.lineage.dataset_content_sha256 == ds_manifest.content_sha256
        assert report.lineage.feature_pipeline_version == FEATURE_PIPELINE_VERSION
        assert report.lineage.feature_table_version == ft_manifest.feature_table_version
        assert report.lineage.terrain_provider_id == "fixture_flat_earth"

        # Mismatched feature table snapshot raises lineage_mismatch
        src_other = tmp_path / "other.json"
        src_other.write_text(json.dumps([records[0]]), encoding="utf-8")
        _, other_ds = build_dataset_snapshot(
            dataset_id="other_ds", input_paths=[src_other], output_dir=tmp_path / "other_ds"
        )
        with pytest.raises(SolaraEchoError) as exc_info:
            evaluate_calibrated_field_dataset(
                dataset_snapshot_dir=other_ds,
                feature_snapshot_dir=ft_dir,
                model_spec=FieldModelSpec(spec_id="fspl_only", model_id="fspl"),
            )
        assert exc_info.value.code == "lineage_mismatch"
