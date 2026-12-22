"""Unit tests for deterministic field observation ingestion and SolaraSignal intake (SE-P3-S02)."""

from __future__ import annotations

import csv
import importlib
import json
import math
import types
from pathlib import Path
from typing import Any

import pytest

from app.solaraecho.data import (
    DBD_TO_DBI_OFFSET,
    METERS_PER_FOOT,
    FieldUnitSpec,
    IngestionDefaults,
    SolaraSignalSummaryIntake,
    ingest_field_observations,
    ingest_parquet_observations,
)
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.link_budget import watts_to_dbm


def _sample_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "observation_id": "obs-01",
        "observed_at_utc": "2026-06-15T14:30:00Z",
        "tx_latitude": 45.5231,
        "tx_longitude": -122.6765,
        "rx_latitude": 45.5681,
        "rx_longitude": -122.6765,
        "frequency_mhz": 146.52,
        "tx_power_dbm": 37.0,
        "tx_antenna_gain_dbi": 2.0,
        "rx_antenna_gain_dbi": 0.0,
        "tx_height_agl_m": 15.0,
        "rx_height_agl_m": 2.0,
        "tx_feedline_loss_db": 1.0,
        "rx_feedline_loss_db": 0.5,
        "additional_losses_db": 0.0,
        "received_power_dbm": -55.0,
        "environment": "suburban",
        "receiver_device_id": "rx-sdr-01",
        "hardware_model": "CalibratedSDR-v2",
        "calibration_status": "calibrated",
        "receiver_calibration_status": "calibrated",
        "campaign_id": "pdx_2026",
        "source_system": "field_drive_test",
        "measurement_conditions": "Clear sky, stationary vehicle",
        "license": "CC-BY-4.0",
        "geographic_group": "us_or_pdx_west",
    }
    row.update(overrides)
    return row


class TestCsvJsonAndUnitNormalization:
    def test_csv_ingestion_normalizes_explicit_units_and_preserves_audit_log(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "campaign.csv"
        rows = [
            # Valid row with non-canonical explicit units (GHz, W, ft, dBd)
            _sample_row(
                observation_id="obs-units",
                frequency_mhz=0.915,
                frequency_unit="ghz",
                tx_power_dbm=5.0,
                tx_power_unit="w",
                tx_antenna_gain_dbi=3.0,
                rx_antenna_gain_dbi=0.0,
                gain_unit="dbd",
                tx_height_agl_m=50.0,
                rx_height_agl_m=10.0,
                height_unit="ft",
                received_power_dbm=-62.0,
            ),
            # Valid RSSI + calibration_offset row
            _sample_row(
                observation_id="obs-rssi",
                observed_at_utc="2026-06-15T14:35:00Z",
                received_power_dbm="",
                raw_rssi_dbm=-48.0,
                calibration_offset_db=-10.5,
            ),
            # Uncalibrated row -> quarantined
            _sample_row(observation_id="obs-uncal", calibration_status="uncalibrated"),
            # Malformed numeric -> quarantined (no silent coercion)
            _sample_row(observation_id="obs-badnum", frequency_mhz="146.52 MHz"),
            # Unknown unit -> quarantined
            _sample_row(observation_id="obs-badunit", frequency_unit="parsecs"),
        ]
        fieldnames = sorted({key for row in rows for key in row})
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        first = ingest_field_observations(csv_path)
        second = ingest_field_observations(csv_path)
        assert first == second
        assert first.source_format == "csv"
        assert [obs.observation_id for obs in first.observations] == ["obs-units", "obs-rssi"]

        obs_units, obs_rssi = first.observations
        assert math.isclose(obs_units.frequency_mhz, 915.0, rel_tol=1e-12)
        assert math.isclose(obs_units.tx_power_dbm, watts_to_dbm(5.0), rel_tol=1e-12)
        assert math.isclose(obs_units.tx_antenna.gain_dbi, 3.0 + DBD_TO_DBI_OFFSET, rel_tol=1e-12)
        assert math.isclose(obs_units.rx_antenna.gain_dbi, DBD_TO_DBI_OFFSET, rel_tol=1e-12)
        assert math.isclose(obs_units.tx_antenna.height_agl_m, 50.0 * METERS_PER_FOOT, rel_tol=1e-9)
        assert math.isclose(obs_units.rx_antenna.height_agl_m, 10.0 * METERS_PER_FOOT, rel_tol=1e-9)

        assert obs_rssi.measurement_input_kind == "rssi_with_offset"
        assert obs_rssi.raw_rssi_dbm == -48.0
        assert math.isclose(obs_rssi.received_power_dbm, -58.5, abs_tol=1e-9)

        audit_by_id = {entry.observation_id: entry for entry in first.audit_log}
        assert audit_by_id["obs-units"].raw_values["frequency_mhz"] == "0.915"
        assert audit_by_id["obs-units"].applied_unit_conversions["frequency"] == "ghz->mhz"
        assert audit_by_id["obs-units"].applied_unit_conversions["tx_power"] == "w->dbm"
        assert audit_by_id["obs-units"].applied_unit_conversions["tx_height_agl"] == "ft->m"
        assert audit_by_id["obs-units"].applied_unit_conversions["tx_antenna_gain"] == "dbd->dbi"

        assert first.rejection_counts_by_code == {
            "invalid_unit": 1,
            "malformed_numeric": 1,
            "uncalibrated_source": 1,
        }
        assert len(first.quarantined) == 3

    def test_json_and_jsonl_ingestion_with_campaign_defaults_and_quarantine(
        self, tmp_path: Path
    ) -> None:
        json_path = tmp_path / "batch.json"
        records = [
            {
                "observation_id": "j-02",
                "observed_at_utc": "2026-06-15T15:00:00Z",
                "tx_lat": 45.52,
                "tx_lon": -122.67,
                "rx_lat": 45.55,
                "rx_lon": -122.67,
                "frequency": 433.92,
                "tx_power": 20.0,
                "tx_gain": 0.0,
                "rx_gain": 0.0,
                "tx_height": 10.0,
                "rx_height": 1.5,
                "received_power_dbm": -75.0,
                "device_id": "rx-02",
                "calibration_status": "calibrated",
            },
            # Missing calibration_offset_db for raw_rssi_dbm -> quarantined
            {
                "observation_id": "j-bad-rssi",
                "observed_at_utc": "2026-06-15T15:01:00Z",
                "tx_lat": 45.52,
                "tx_lon": -122.67,
                "rx_lat": 45.55,
                "rx_lon": -122.67,
                "frequency": 433.92,
                "tx_power": 20.0,
                "tx_gain": 0.0,
                "rx_gain": 0.0,
                "tx_height": 10.0,
                "rx_height": 1.5,
                "raw_rssi_dbm": -70.0,
                "device_id": "rx-02",
                "calibration_status": "calibrated",
            },
            # Detection summary tagged explicitly -> quarantined
            {
                "observation_id": "j-spot",
                "observation_kind": "detection_summary",
                "calibration_status": "calibrated",
            },
        ]
        json_path.write_text(json.dumps({"records": records}), encoding="utf-8")
        defaults = IngestionDefaults(
            campaign_id="uhf_test",
            source_system="beacon_network",
            measurement_conditions="Outdoor static test",
            license="CC0-1.0",
            geographic_group="us_or_pdx_east",
            environment="urban",
        )
        res = ingest_field_observations(json_path, defaults=defaults)
        assert res.source_format == "json"
        assert [obs.observation_id for obs in res.observations] == ["j-02"]
        assert res.rejection_counts_by_code == {
            "detection_event_not_calibrated": 1,
            "rssi_calibration_missing": 1,
        }

        jsonl_path = tmp_path / "batch.jsonl"
        jsonl_path.write_text(json.dumps(records[0]) + "\n", encoding="utf-8")
        res_jsonl = ingest_field_observations(jsonl_path, defaults=defaults)
        assert res_jsonl.source_format == "jsonl"
        assert len(res_jsonl.observations) == 1

    def test_parquet_adapter_reads_table_when_pyarrow_present_and_errors_cleanly_when_absent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        parquet_path = tmp_path / "sample.parquet"
        parquet_path.write_bytes(b"PAR1_PLACEHOLDER")

        class _FakeTable:
            def to_pylist(self) -> list[dict[str, Any]]:
                return [_sample_row(observation_id="pq-01")]

        fake_pq = types.SimpleNamespace(read_table=lambda _p: _FakeTable())
        real_import = importlib.import_module

        def _fake_import_present(name: str, package: str | None = None) -> Any:
            if name == "pyarrow.parquet":
                return fake_pq
            return real_import(name, package)

        monkeypatch.setattr(importlib, "import_module", _fake_import_present)
        ok = ingest_field_observations(parquet_path, unit_spec=FieldUnitSpec())
        assert ok.source_format == "parquet"
        assert [obs.observation_id for obs in ok.observations] == ["pq-01"]

        def _fake_import_missing(name: str, package: str | None = None) -> Any:
            if name == "pyarrow.parquet":
                raise ModuleNotFoundError("No module named 'pyarrow'")
            return real_import(name, package)

        monkeypatch.setattr(importlib, "import_module", _fake_import_missing)
        with pytest.raises(SolaraEchoError) as exc_info:
            ingest_parquet_observations(parquet_path)
        assert exc_info.value.code == "optional_dependency_missing"


class TestSolaraSignalSummaryIntake:
    def test_admits_calibrated_summary_and_quarantines_uncalibrated_spots(self) -> None:
        intake = SolaraSignalSummaryIntake()
        calibrated_summary = _sample_row(
            summary_id="ss-cal-01",
            calibration_certificate_id="CERT-2026-009",
            sample_count=12,
        )
        snr_only_spot = {
            "summary_id": "ss-spot-02",
            "observed_at_utc": "2026-06-15T14:31:00Z",
            "tx_latitude": 45.5231,
            "tx_longitude": -122.6765,
            "rx_latitude": 45.5681,
            "rx_longitude": -122.6765,
            "frequency_mhz": 14.074,
            "reported_snr_db": -9.0,
            "calibration_status": "uncalibrated",
        }
        missing_cert = _sample_row(
            summary_id="ss-nocert-03",
            sample_count=5,
        )

        result = intake.admit_summaries([calibrated_summary, snr_only_spot, missing_cert])
        assert result.source_format == "solarasignal_summary"
        assert [obs.observation_id for obs in result.observations] == ["ss-cal-01"]
        assert result.observations[0].provenance.source_system == "solarasignal_validated_summary"
        assert any("CERT-2026-009" in note for note in result.observations[0].provenance.notes)
        assert result.rejection_counts_by_code == {
            "solarasignal_calibration_precondition_failed": 2
        }
        quarantined_ids = {rec.observation_id for rec in result.quarantined}
        assert quarantined_ids == {"ss-spot-02", "ss-nocert-03"}
