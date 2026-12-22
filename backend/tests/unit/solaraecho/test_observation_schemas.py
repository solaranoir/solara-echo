"""Unit tests for calibrated observation, provenance, and manifest schemas (SE-P3-S01)."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.solaraecho.data import (
    AntennaMetadata,
    CalibratedObservation,
    DatasetManifest,
    ObservationProvenance,
    ReceiverDeviceMetadata,
    UncalibratedDetectionEvent,
)
from app.solaraecho.schemas import GeographicCoordinates

TX_COORDS = GeographicCoordinates(latitude=45.5231, longitude=-122.6765)
RX_COORDS = GeographicCoordinates(latitude=45.5681, longitude=-122.6765)
OBS_TIME = datetime(2026, 6, 15, 14, 30, 0, tzinfo=UTC)


def _tx_antenna(**overrides: Any) -> AntennaMetadata:
    data: dict[str, Any] = {
        "gain_dbi": 2.15,
        "height_agl_m": 15.0,
        "antenna_type": "vertical_dipole",
        "polarization": "vertical",
        "feedline_loss_db": 1.0,
    }
    data.update(overrides)
    return AntennaMetadata(**data)


def _rx_antenna(**overrides: Any) -> AntennaMetadata:
    data: dict[str, Any] = {
        "gain_dbi": 0.0,
        "height_agl_m": 2.0,
        "antenna_type": "whip",
        "polarization": "vertical",
        "feedline_loss_db": 0.5,
    }
    data.update(overrides)
    return AntennaMetadata(**data)


def _receiver_device(**overrides: Any) -> ReceiverDeviceMetadata:
    data: dict[str, Any] = {
        "device_id": "rx-sdr-01",
        "hardware_model": "CalibratedSDR-v2",
        "calibration_status": "calibrated",
        "calibration_offset_db": -12.5,
        "calibration_uncertainty_db": 0.8,
        "noise_floor_dbm": -125.0,
        "saturation_dbm": -15.0,
        "calibration_date_utc": datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC),
    }
    data.update(overrides)
    return ReceiverDeviceMetadata(**data)


def _provenance(**overrides: Any) -> ObservationProvenance:
    data: dict[str, Any] = {
        "campaign_id": "pdx_vhf_2026",
        "source_system": "field_drive_test",
        "observation_kind": "calibrated_field_measurement",
        "calibration_status": "calibrated",
        "measurement_conditions": "Clear sky, stationary mobile RX, line-of-sight urban fringe.",
        "license": "CC-BY-4.0",
        "geographic_group": "us_or_portland_west",
        "raw_source_file": "pdx_drive_01.csv",
        "raw_record_index": 0,
    }
    data.update(overrides)
    return ObservationProvenance(**data)


def _calibrated_observation(**overrides: Any) -> CalibratedObservation:
    # Pt=37.0, Gt=2.15, Gr=0.0, Ltx=1.0, Lrx=0.5, Ladd=0.5, Pr=-55.0 => PL = 92.15 dB
    data: dict[str, Any] = {
        "observation_id": "obs-0001",
        "observed_at_utc": OBS_TIME,
        "tx_coordinates": TX_COORDS,
        "rx_coordinates": RX_COORDS,
        "tx_antenna": _tx_antenna(),
        "rx_antenna": _rx_antenna(),
        "tx_power_dbm": 37.0,
        "frequency_mhz": 146.52,
        "additional_losses_db": 0.5,
        "measurement_input_kind": "calibrated_received_power_dbm",
        "received_power_dbm": -55.0,
        "observed_path_loss_db": 92.15,
        "environment": "suburban",
        "receiver_device": _receiver_device(),
        "provenance": _provenance(),
    }
    data.update(overrides)
    return CalibratedObservation(**data)


class TestCalibratedObservationInvariants:
    def test_valid_direct_power_and_rssi_with_offset_observations(self) -> None:
        direct = _calibrated_observation()
        assert direct.schema_version == "0.1"
        assert math.isclose(direct.frequency_hz, 146_520_000.0)
        assert math.isclose(direct.total_system_losses_db, 2.0)

        # RSSI = -42.5 dBm + offset (-12.5 dB) = -55.0 dBm -> PL = 92.15 dB
        rssi_obs = _calibrated_observation(
            observation_id="obs-0002",
            measurement_input_kind="rssi_with_offset",
            raw_rssi_dbm=-42.5,
            received_power_dbm=-55.0,
            observed_path_loss_db=92.15,
        )
        assert rssi_obs.raw_rssi_dbm == -42.5
        assert rssi_obs.received_power_dbm == -55.0

    def test_rejects_uncalibrated_or_provisional_observations(self) -> None:
        with pytest.raises(ValidationError, match="provenance.calibration_status"):
            _calibrated_observation(provenance=_provenance(calibration_status="uncalibrated"))

        with pytest.raises(ValidationError, match="provenance.calibration_status"):
            _calibrated_observation(provenance=_provenance(calibration_status="provisional"))

        with pytest.raises(ValidationError, match="receiver_device.calibration_status"):
            _calibrated_observation(
                receiver_device=_receiver_device(calibration_status="uncalibrated")
            )

    def test_rejects_detection_summary_entering_calibrated_observation(self) -> None:
        with pytest.raises(ValidationError, match="detection summaries cannot enter"):
            _calibrated_observation(
                provenance=_provenance(
                    source_system="solarasignal",
                    observation_kind="detection_summary",
                )
            )

    def test_rejects_inconsistent_path_loss_or_rssi_offset(self) -> None:
        with pytest.raises(ValidationError, match="observed_path_loss_db is inconsistent"):
            _calibrated_observation(observed_path_loss_db=99.0)

        with pytest.raises(ValidationError, match="raw_rssi_dbm is required"):
            _calibrated_observation(measurement_input_kind="rssi_with_offset", raw_rssi_dbm=None)

        with pytest.raises(ValidationError, match="raw_rssi_dbm \\+"):
            _calibrated_observation(
                measurement_input_kind="rssi_with_offset",
                raw_rssi_dbm=-40.0,
                received_power_dbm=-55.0,
            )

    def test_rejects_naive_timestamp_coincident_coords_and_invalid_receiver_bounds(self) -> None:
        with pytest.raises(ValidationError, match="timezone-aware"):
            _calibrated_observation(observed_at_utc=datetime(2026, 6, 15, 14, 30, 0))

        with pytest.raises(ValidationError, match="must not be coincident"):
            _calibrated_observation(rx_coordinates=TX_COORDS)

        with pytest.raises(ValidationError, match="saturation_dbm must be strictly greater"):
            _receiver_device(noise_floor_dbm=-90.0, saturation_dbm=-100.0)

        with pytest.raises(ValidationError):
            _calibrated_observation(frequency_mhz=math.nan)

        with pytest.raises(ValidationError):
            _calibrated_observation(tx_power_dbm=True)


class TestUncalibratedDetectionEventAndManifest:
    def test_detection_event_is_explicitly_marked_ineligible(self) -> None:
        event = UncalibratedDetectionEvent(
            event_id="spot-991",
            observed_at_utc=OBS_TIME,
            tx_coordinates=TX_COORDS,
            rx_coordinates=RX_COORDS,
            frequency_mhz=14.074,
            reported_snr_db=-11.0,
            source_system="solarasignal",
            provenance=_provenance(
                source_system="solarasignal",
                observation_kind="detection_summary",
                calibration_status="uncalibrated",
            ),
        )
        assert event.eligible_for_empirical_path_loss is False

        with pytest.raises(ValidationError, match="detection_summary"):
            UncalibratedDetectionEvent(
                event_id="spot-bad",
                observed_at_utc=OBS_TIME,
                tx_coordinates=TX_COORDS,
                rx_coordinates=RX_COORDS,
                frequency_mhz=14.074,
                source_system="solarasignal",
                provenance=_provenance(observation_kind="calibrated_field_measurement"),
            )

    def test_dataset_manifest_validates_accounting_and_sha256(self) -> None:
        valid = DatasetManifest(
            dataset_id="pdx_vhf_2026",
            dataset_version="pdx_vhf_2026-0123456789ab",
            content_sha256="a" * 64,
            created_from_sources=("pdx_drive_01.csv",),
            total_input_records=10,
            retained_records=7,
            quarantined_ingestion_records=2,
            filtered_quality_records=1,
            rejection_counts_by_code={"uncalibrated_source": 2, "noise_floor_clipping": 1},
            campaigns=("pdx_vhf_2026",),
            licenses=("CC-BY-4.0",),
            geographic_groups=("us_or_portland_west",),
            environments=("suburban",),
            frequency_range_mhz=(144.0, 148.0),
        )
        assert valid.empirical_accuracy_claimed is False

        with pytest.raises(ValidationError, match="total_input_records"):
            DatasetManifest(**{**valid.model_dump(), "total_input_records": 99})

        with pytest.raises(ValidationError, match="64-character lowercase hex"):
            DatasetManifest(**{**valid.model_dump(), "content_sha256": "not-a-sha256"})
