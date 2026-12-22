"""Unit tests for quality filters, immutable dataset versioning, and CLI (SE-P3-S03)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.solaraecho.data import (
    AntennaMetadata,
    CalibratedObservation,
    ObservationProvenance,
    QualityFilterConfig,
    ReceiverDeviceMetadata,
    apply_quality_filters,
    build_dataset_snapshot,
    load_dataset_snapshot,
    verify_dataset_snapshot,
)
from app.solaraecho.data.cli import main as cli_main
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.schemas import GeographicCoordinates

TX = GeographicCoordinates(latitude=45.5231, longitude=-122.6765)
RX_5KM = GeographicCoordinates(latitude=45.5681, longitude=-122.6765)
RX_FAR = GeographicCoordinates(latitude=52.0, longitude=-122.6765)  # ~720 km > 500 km
BASE_TIME = datetime(2026, 6, 15, 14, 0, 0, tzinfo=UTC)


def _make_obs(
    obs_id: str,
    *,
    observed_at_utc: datetime = BASE_TIME,
    rx_coords: GeographicCoordinates = RX_5KM,
    received_power_dbm: float = -65.0,
    noise_floor_dbm: float | None = -120.0,
    saturation_dbm: float | None = -15.0,
    calibration_uncertainty_db: float | None = 0.7,
    calibration_date_utc: datetime | None = datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC),
) -> CalibratedObservation:
    tx_power_dbm = 30.0
    path_loss_db = tx_power_dbm - received_power_dbm
    return CalibratedObservation(
        observation_id=obs_id,
        observed_at_utc=observed_at_utc,
        tx_coordinates=TX,
        rx_coordinates=rx_coords,
        tx_antenna=AntennaMetadata(gain_dbi=0.0, height_agl_m=15.0),
        rx_antenna=AntennaMetadata(gain_dbi=0.0, height_agl_m=2.0),
        tx_power_dbm=tx_power_dbm,
        frequency_mhz=146.52,
        additional_losses_db=0.0,
        measurement_input_kind="calibrated_received_power_dbm",
        received_power_dbm=received_power_dbm,
        observed_path_loss_db=path_loss_db,
        environment="suburban",
        receiver_device=ReceiverDeviceMetadata(
            device_id="rx-01",
            calibration_status="calibrated",
            calibration_uncertainty_db=calibration_uncertainty_db,
            noise_floor_dbm=noise_floor_dbm,
            saturation_dbm=saturation_dbm,
            calibration_date_utc=calibration_date_utc,
        ),
        provenance=ObservationProvenance(
            campaign_id="pdx_2026",
            source_system="field_drive_test",
            observation_kind="calibrated_field_measurement",
            calibration_status="calibrated",
            measurement_conditions="Clear sky",
            license="CC-BY-4.0",
            geographic_group="us_or_pdx_west",
        ),
    )


class TestQualityFilters:
    def test_filters_every_configured_failure_mode_with_auditable_codes(self) -> None:
        config = QualityFilterConfig(
            min_margin_above_noise_floor_db=3.0,
            min_headroom_below_saturation_db=1.0,
            burst_window_seconds=2.0,
            earliest_valid_timestamp_utc=datetime(2025, 1, 1, tzinfo=UTC),
            latest_valid_timestamp_utc=datetime(2027, 1, 1, tzinfo=UTC),
            min_distance_m=10.0,
            max_distance_m=100_000.0,
            require_calibration_date=True,
            require_calibration_uncertainty=True,
            max_calibration_uncertainty_db=1.5,
            max_calibration_age_days=90.0,
        )

        observations = [
            _make_obs("ok-1", observed_at_utc=BASE_TIME),
            # Exact duplicate ID
            _make_obs("ok-1", observed_at_utc=BASE_TIME + timedelta(seconds=10)),
            # Burst repeat (0.5 s after ok-1 on same link/device/freq)
            _make_obs("burst-2", observed_at_utc=BASE_TIME + timedelta(milliseconds=500)),
            # Valid second measurement after burst window
            _make_obs("ok-2", observed_at_utc=BASE_TIME + timedelta(seconds=5)),
            # Noise-floor clipped (-118 dBm <= -120 + 3)
            _make_obs(
                "clip-noise",
                observed_at_utc=BASE_TIME + timedelta(seconds=20),
                received_power_dbm=-118.0,
            ),
            # Saturated (-15.5 dBm >= -15 - 1)
            _make_obs(
                "clip-sat",
                observed_at_utc=BASE_TIME + timedelta(seconds=30),
                received_power_dbm=-15.5,
            ),
            # Implausible timestamp (before 2025)
            _make_obs("old-ts", observed_at_utc=datetime(1999, 12, 31, tzinfo=UTC)),
            # Implausible distance (~720 km > 100 km)
            _make_obs(
                "too-far",
                observed_at_utc=BASE_TIME + timedelta(seconds=40),
                rx_coords=RX_FAR,
            ),
            # Missing calibration date
            _make_obs(
                "no-cal-date",
                observed_at_utc=BASE_TIME + timedelta(seconds=50),
                calibration_date_utc=None,
            ),
            # Excessive calibration uncertainty
            _make_obs(
                "high-unc",
                observed_at_utc=BASE_TIME + timedelta(seconds=60),
                calibration_uncertainty_db=3.0,
            ),
            # Stale calibration (> 90 days old)
            _make_obs(
                "stale-cal",
                observed_at_utc=BASE_TIME + timedelta(seconds=70),
                calibration_date_utc=datetime(2025, 1, 1, tzinfo=UTC),
            ),
        ]

        res = apply_quality_filters(observations, config=config)
        assert [obs.observation_id for obs in res.retained] == ["ok-1", "ok-2"]
        assert res.dropped_counts_by_code == {
            "burst_duplicate": 1,
            "duplicate_observation_id": 1,
            "excessive_calibration_uncertainty": 1,
            "implausible_distance": 1,
            "implausible_timestamp": 1,
            "incomplete_calibration_metadata": 1,
            "noise_floor_clipping": 1,
            "receiver_saturation": 1,
            "stale_calibration": 1,
        }
        assert len(res.dropped) == 9
        assert all(item.reason for item in res.dropped)


def _raw_record(obs_id: str, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "observation_id": obs_id,
        "observed_at_utc": "2026-06-15T14:00:00Z",
        "tx_latitude": 45.5231,
        "tx_longitude": -122.6765,
        "rx_latitude": 45.5681,
        "rx_longitude": -122.6765,
        "frequency_mhz": 146.52,
        "tx_power_dbm": 30.0,
        "tx_antenna_gain_dbi": 0.0,
        "rx_antenna_gain_dbi": 0.0,
        "tx_height_agl_m": 15.0,
        "rx_height_agl_m": 2.0,
        "received_power_dbm": -65.0,
        "noise_floor_dbm": -120.0,
        "saturation_dbm": -15.0,
        "environment": "suburban",
        "receiver_device_id": "rx-01",
        "calibration_status": "calibrated",
        "campaign_id": "pdx_2026",
        "source_system": "field_drive_test",
        "measurement_conditions": "Clear sky",
        "license": "CC-BY-4.0",
        "geographic_group": "us_or_pdx_west",
    }
    row.update(overrides)
    return row


class TestImmutableDatasetVersioningAndCli:
    def test_repeated_builds_produce_byte_identical_hashes_and_detect_tampering(
        self, tmp_path: Path
    ) -> None:
        src = tmp_path / "measurements.json"
        records = [
            _raw_record("obs-b", observed_at_utc="2026-06-15T14:05:00Z"),
            _raw_record("obs-a", observed_at_utc="2026-06-15T14:00:00Z"),
            # Quarantined at ingestion
            _raw_record("obs-uncal", calibration_status="uncalibrated"),
            # Dropped at quality filter (noise-floor clipped)
            _raw_record(
                "obs-clipped",
                observed_at_utc="2026-06-15T14:10:00Z",
                received_power_dbm=-119.0,
            ),
        ]
        src.write_text(json.dumps(records), encoding="utf-8")

        out1 = tmp_path / "run1"
        out2 = tmp_path / "run2"
        m1, dir1 = build_dataset_snapshot(
            dataset_id="pdx_vhf_2026",
            input_paths=[src],
            output_dir=out1,
        )
        m2, dir2 = build_dataset_snapshot(
            dataset_id="pdx_vhf_2026",
            input_paths=[src],
            output_dir=out2,
        )

        assert m1 == m2
        assert m1.dataset_version == f"pdx_vhf_2026-{m1.content_sha256[:12]}"
        assert m1.total_input_records == 4
        assert m1.retained_records == 2
        assert m1.quarantined_ingestion_records == 1
        assert m1.filtered_quality_records == 1
        assert m1.rejection_counts_by_code == {
            "noise_floor_clipping": 1,
            "uncalibrated_source": 1,
        }
        assert m1.empirical_accuracy_claimed is False
        assert (dir1 / "observations.jsonl").read_bytes() == (
            dir2 / "observations.jsonl"
        ).read_bytes()
        assert (dir1 / "quarantine.jsonl").read_bytes() == (dir2 / "quarantine.jsonl").read_bytes()
        assert (dir1 / "manifest.json").read_bytes() == (dir2 / "manifest.json").read_bytes()

        verified_manifest, loaded_obs = load_dataset_snapshot(dir1)
        assert verified_manifest == m1
        assert [obs.observation_id for obs in loaded_obs] == ["obs-a", "obs-b"]

        # Tampering with observations.jsonl is caught by verify_dataset_snapshot
        (dir2 / "observations.jsonl").write_bytes(
            (dir2 / "observations.jsonl").read_bytes() + b"\n"
        )
        with pytest.raises(SolaraEchoError) as exc_info:
            verify_dataset_snapshot(dir2)
        assert exc_info.value.code == "dataset_integrity_error"

    def test_cli_build_and_verify_roundtrip(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        src = tmp_path / "input.jsonl"
        src.write_text(json.dumps(_raw_record("cli-01")) + "\n", encoding="utf-8")
        out_dir = tmp_path / "snapshots"

        rc_build = cli_main(
            [
                "build",
                "--dataset-id",
                "cli_demo",
                "--input",
                str(src),
                "--output-dir",
                str(out_dir),
            ]
        )
        assert rc_build == 0
        built_payload = json.loads(capsys.readouterr().out)
        assert built_payload["status"] == "built"
        snapshot_dir = built_payload["snapshot_dir"]

        rc_verify = cli_main(["verify", "--snapshot-dir", snapshot_dir])
        assert rc_verify == 0
        verified_payload = json.loads(capsys.readouterr().out)
        assert verified_payload["status"] == "verified"
        assert verified_payload["retained_records"] == 1
        assert verified_payload["content_sha256"] == built_payload["manifest"]["content_sha256"]
