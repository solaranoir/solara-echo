"""Calibrated field observation, provenance, and dataset manifest schemas (SE-P3-S01).

Establishes strict unit and calibration contracts for Phase 3 real-world
propagation datasets:
- Coordinates: WGS84 decimal degrees (`GeographicCoordinates`).
- Heights: meters above ground (`height_agl_m`, `[0, 50_000]`).
- Frequency: megahertz (`frequency_mhz`, strictly positive).
- Power / RSSI: `dBm` (decibels relative to 1 mW).
- Antenna gains: `dBi` (decibels relative to isotropic).
- Feedline / additional losses and path loss: `dB`.
- Timestamps: timezone-aware UTC `datetime`.

Uncalibrated measurements and detection-only events (such as SolaraSignal spot
reports) are explicitly separated into ``UncalibratedDetectionEvent`` and cannot
validate as ``CalibratedObservation`` records.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from app.solaraecho.schemas import (
    HZ_PER_MHZ,
    MAX_ANTENNA_HEIGHT_M,
    SCHEMA_VERSION,
    FiniteFloat,
    GeographicCoordinates,
    StrictInt,
    _coordinates_are_coincident,
    _FrozenModel,
    _validate_non_empty_messages,
)

ObservationKind = Literal["calibrated_field_measurement", "detection_summary"]
CalibrationStatus = Literal["calibrated", "uncalibrated", "provisional"]
MeasurementInputKind = Literal["calibrated_received_power_dbm", "rssi_with_offset"]
EnvironmentTag = Literal[
    "open_rural",
    "suburban",
    "urban",
    "dense_urban",
    "indoor",
    "indoor_to_outdoor",
    "maritime",
    "mountainous",
    "unknown",
]
Polarization = Literal[
    "vertical",
    "horizontal",
    "circular_rhcp",
    "circular_lhcp",
    "dual",
    "unknown",
]

DATASET_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
SHA256_HEX_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _require_non_empty_text(value: str, *, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must be a non-empty string")
    return stripped


def _normalize_utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware (UTC recommended)")
    return value.astimezone(UTC)


class AntennaMetadata(_FrozenModel):
    """Explicit TX or RX antenna configuration for a field propagation measurement."""

    gain_dbi: FiniteFloat = Field(
        description="Antenna gain in dBi relative to an isotropic radiator.",
    )
    height_agl_m: FiniteFloat = Field(
        ge=0.0,
        le=MAX_ANTENNA_HEIGHT_M,
        description="Antenna radiation center height above local ground in meters.",
    )
    antenna_type: str = Field(
        default="unknown",
        min_length=1,
        max_length=64,
        description="Antenna form factor (e.g. dipole, yagi, vertical_collinear, patch).",
    )
    polarization: Polarization = Field(
        default="unknown",
        description="Nominal antenna polarization.",
    )
    azimuth_deg: FiniteFloat | None = Field(
        default=None,
        ge=0.0,
        lt=360.0,
        description="Optional boresight azimuth clockwise from true North in degrees [0, 360).",
    )
    tilt_deg: FiniteFloat | None = Field(
        default=None,
        ge=-90.0,
        le=90.0,
        description="Optional mechanical/electrical elevation tilt in degrees [-90, 90].",
    )
    feedline_loss_db: FiniteFloat = Field(
        default=0.0,
        ge=0.0,
        description="Non-negative coaxial/connector feedline loss in dB on this station side.",
    )

    @field_validator("antenna_type")
    @classmethod
    def _strip_antenna_type(cls, value: str) -> str:
        return _require_non_empty_text(value, field_name="antenna_type")


class ReceiverDeviceMetadata(_FrozenModel):
    """Receiver hardware identity, calibration parameters, and dynamic range limits."""

    device_id: str = Field(
        min_length=1,
        max_length=128,
        description="Stable identifier of the receiving hardware unit.",
    )
    hardware_model: str = Field(
        default="unknown",
        min_length=1,
        max_length=128,
        description="Receiver/SDR/spectrum-analyzer hardware model.",
    )
    calibration_status: CalibrationStatus = Field(
        description="Explicit calibration status of this receiver unit.",
    )
    calibration_offset_db: FiniteFloat = Field(
        default=0.0,
        description=(
            "Additive offset in dB applied to raw RSSI to obtain calibrated received power "
            "(received_power_dbm = raw_rssi_dbm + calibration_offset_db)."
        ),
    )
    calibration_uncertainty_db: FiniteFloat | None = Field(
        default=None,
        ge=0.0,
        description="Optional documented 1-sigma calibration uncertainty in dB.",
    )
    noise_floor_dbm: FiniteFloat | None = Field(
        default=None,
        description="Optional calibrated receiver noise floor in dBm.",
    )
    saturation_dbm: FiniteFloat | None = Field(
        default=None,
        description="Optional receiver compression/saturation ceiling in dBm.",
    )
    calibration_date_utc: datetime | None = Field(
        default=None,
        description="Optional timezone-aware UTC timestamp of the most recent calibration.",
    )

    @field_validator("device_id", "hardware_model")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        return _require_non_empty_text(value, field_name="device text field")

    @field_validator("calibration_date_utc")
    @classmethod
    def _validate_cal_date(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _normalize_utc_datetime(value)

    @model_validator(mode="after")
    def _validate_dynamic_range(self) -> ReceiverDeviceMetadata:
        if (
            self.noise_floor_dbm is not None
            and self.saturation_dbm is not None
            and self.saturation_dbm <= self.noise_floor_dbm
        ):
            raise ValueError("saturation_dbm must be strictly greater than noise_floor_dbm")
        return self


class ObservationProvenance(_FrozenModel):
    """Required provenance, calibration, licensing, and spatial grouping metadata."""

    campaign_id: str = Field(
        min_length=1,
        max_length=128,
        description="Measurement campaign or dataset collection identifier.",
    )
    source_system: str = Field(
        min_length=1,
        max_length=128,
        description="Originating measurement or intake system (e.g. field_drive_test).",
    )
    observation_kind: ObservationKind = Field(
        description=(
            "Distinguishes calibrated path-loss measurements ('calibrated_field_measurement') "
            "from uncalibrated detection summaries ('detection_summary')."
        ),
    )
    calibration_status: CalibrationStatus = Field(
        description="Campaign-level calibration status of this record.",
    )
    measurement_conditions: str = Field(
        min_length=1,
        max_length=512,
        description="Documented measurement conditions (environment, mobility, weather, LOS/NLOS).",
    )
    license: str = Field(
        min_length=1,
        max_length=128,
        description="Explicit license or usage rights governing this observation.",
    )
    geographic_group: str = Field(
        min_length=1,
        max_length=128,
        description="Geographic cluster or region identifier used for spatial holdout splits.",
    )
    raw_source_file: str | None = Field(
        default=None,
        max_length=256,
        description="Optional basename or relative path of the originating source file.",
    )
    raw_record_index: StrictInt | None = Field(
        default=None,
        ge=0,
        description="Optional zero-based row/record index in the originating source file.",
    )
    notes: tuple[str, ...] = Field(
        default=(),
        description="Optional provenance or curation notes.",
    )

    @field_validator(
        "campaign_id",
        "source_system",
        "measurement_conditions",
        "license",
        "geographic_group",
    )
    @classmethod
    def _strip_required(cls, value: str) -> str:
        return _require_non_empty_text(value, field_name="provenance field")

    @field_validator("raw_source_file")
    @classmethod
    def _strip_optional_file(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(value, field_name="notes", require_at_least_one=False)


class CalibratedObservation(_FrozenModel):
    """Canonical calibrated terrestrial RF path-loss observation contract (v0.1).

    Strictly enforces that only calibrated field measurements with consistent
    link-budget power/path-loss units can enter empirical evaluation datasets.
    """

    schema_version: Literal["0.1"] = Field(
        default=SCHEMA_VERSION,
        description="Observation contract schema version.",
    )
    observation_id: str = Field(
        min_length=1,
        max_length=128,
        description="Unique identifier of this observation within its campaign/dataset.",
    )
    observed_at_utc: datetime = Field(
        description="Timezone-aware UTC timestamp when the measurement was recorded.",
    )
    tx_coordinates: GeographicCoordinates
    rx_coordinates: GeographicCoordinates
    tx_antenna: AntennaMetadata
    rx_antenna: AntennaMetadata
    tx_power_dbm: FiniteFloat = Field(
        description="Calibrated transmitter output power in dBm.",
    )
    frequency_mhz: FiniteFloat = Field(
        gt=0.0,
        description="Carrier frequency in MHz (strictly positive).",
    )
    additional_losses_db: FiniteFloat = Field(
        default=0.0,
        ge=0.0,
        description="Non-negative additional system/combiner/attenuator losses in dB.",
    )
    measurement_input_kind: MeasurementInputKind = Field(
        description=(
            "Whether received_power_dbm was directly measured ('calibrated_received_power_dbm') "
            "or derived from raw_rssi_dbm + receiver_device.calibration_offset_db."
        ),
    )
    raw_rssi_dbm: FiniteFloat | None = Field(
        default=None,
        description="Raw pre-calibration RSSI reading (required when rssi_with_offset).",
    )
    received_power_dbm: FiniteFloat = Field(
        description="Calibrated received power at the receiver input port in dBm.",
    )
    observed_path_loss_db: FiniteFloat = Field(
        description=(
            "Derived observed propagation path loss in dB: "
            "Pt + Gt + Gr - L_tx_feed - L_rx_feed - L_additional - Pr."
        ),
    )
    environment: EnvironmentTag = Field(
        description="Standardized terrestrial environment classification tag.",
    )
    receiver_device: ReceiverDeviceMetadata
    provenance: ObservationProvenance

    @field_validator("observation_id")
    @classmethod
    def _strip_observation_id(cls, value: str) -> str:
        return _require_non_empty_text(value, field_name="observation_id")

    @field_validator("observed_at_utc")
    @classmethod
    def _validate_observed_at(cls, value: datetime) -> datetime:
        return _normalize_utc_datetime(value)

    @model_validator(mode="after")
    def _enforce_calibration_and_link_budget_invariants(self) -> CalibratedObservation:
        if _coordinates_are_coincident(self.tx_coordinates, self.rx_coordinates):
            raise ValueError(
                "Transmitter and receiver coordinates must not be coincident; "
                "a strictly positive separation distance is required"
            )
        if self.provenance.observation_kind != "calibrated_field_measurement":
            raise ValueError(
                "CalibratedObservation requires provenance.observation_kind == "
                "'calibrated_field_measurement'; detection summaries cannot enter "
                "empirical path-loss datasets"
            )
        if self.provenance.calibration_status != "calibrated":
            raise ValueError(
                "CalibratedObservation requires provenance.calibration_status == 'calibrated'; "
                "uncalibrated or provisional observations must be quarantined"
            )
        if self.receiver_device.calibration_status != "calibrated":
            raise ValueError(
                "CalibratedObservation requires receiver_device.calibration_status == "
                "'calibrated'; uncalibrated receivers cannot enter empirical datasets"
            )
        if self.measurement_input_kind == "rssi_with_offset":
            if self.raw_rssi_dbm is None:
                raise ValueError(
                    "raw_rssi_dbm is required when measurement_input_kind == 'rssi_with_offset'"
                )
            expected_rx = self.raw_rssi_dbm + self.receiver_device.calibration_offset_db
            if not math.isclose(self.received_power_dbm, expected_rx, rel_tol=1e-9, abs_tol=1e-6):
                raise ValueError(
                    "received_power_dbm must equal raw_rssi_dbm + "
                    "receiver_device.calibration_offset_db"
                )

        expected_path_loss_db = (
            self.tx_power_dbm
            + self.tx_antenna.gain_dbi
            + self.rx_antenna.gain_dbi
            - self.tx_antenna.feedline_loss_db
            - self.rx_antenna.feedline_loss_db
            - self.additional_losses_db
            - self.received_power_dbm
        )
        if not math.isclose(
            self.observed_path_loss_db,
            expected_path_loss_db,
            rel_tol=1e-9,
            abs_tol=1e-6,
        ):
            raise ValueError(
                "observed_path_loss_db is inconsistent with link-budget equation: "
                "tx_power_dbm + tx_gain + rx_gain - tx_feedline - rx_feedline "
                "- additional_losses_db - received_power_dbm"
            )
        return self

    @property
    def frequency_hz(self) -> float:
        """Canonical carrier frequency in hertz."""

        return self.frequency_mhz * HZ_PER_MHZ

    @property
    def total_system_losses_db(self) -> float:
        """Combined TX feedline, RX feedline, and additional system losses in dB."""

        return (
            self.tx_antenna.feedline_loss_db
            + self.rx_antenna.feedline_loss_db
            + self.additional_losses_db
        )


class UncalibratedDetectionEvent(_FrozenModel):
    """Explicitly separated contract for uncalibrated reception / spot events.

    Used for detection summaries (e.g. SolaraSignal spot reports, PSKReporter,
    WSPR, or uncalibrated SNR logs) that MUST NOT be treated as calibrated
    path-loss observations without documented end-to-end calibration metadata.
    """

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    event_id: str = Field(min_length=1, max_length=128)
    observed_at_utc: datetime
    tx_coordinates: GeographicCoordinates
    rx_coordinates: GeographicCoordinates
    frequency_mhz: FiniteFloat = Field(gt=0.0)
    reported_snr_db: FiniteFloat | None = Field(
        default=None,
        description="Optional uncalibrated reported signal-to-noise ratio in dB.",
    )
    reported_rssi_raw: FiniteFloat | None = Field(
        default=None,
        description="Optional uncalibrated receiver RSSI value in vendor units.",
    )
    source_system: str = Field(
        min_length=1,
        max_length=128,
        description="Detection network or ingestion source (e.g. solarasignal).",
    )
    provenance: ObservationProvenance
    eligible_for_empirical_path_loss: Literal[False] = Field(
        default=False,
        description="Always false; detection events are not calibrated path-loss observations.",
    )

    @field_validator("event_id", "source_system")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        return _require_non_empty_text(value, field_name="detection event field")

    @field_validator("observed_at_utc")
    @classmethod
    def _validate_observed_at(cls, value: datetime) -> datetime:
        return _normalize_utc_datetime(value)

    @model_validator(mode="after")
    def _verify_detection_provenance(self) -> UncalibratedDetectionEvent:
        if self.provenance.observation_kind != "detection_summary":
            raise ValueError(
                "UncalibratedDetectionEvent requires provenance.observation_kind == "
                "'detection_summary'"
            )
        return self


class DatasetManifest(_FrozenModel):
    """Immutable manifest describing a content-addressed calibrated observation snapshot."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    dataset_id: str = Field(
        min_length=1,
        max_length=64,
        description="Stable lowercase dataset slug.",
    )
    dataset_version: str = Field(
        min_length=1,
        max_length=128,
        description="Deterministic content-addressed version identifier.",
    )
    dataset_kind: Literal["calibrated_field"] = Field(
        default="calibrated_field",
        description="Explicitly identifies this snapshot as calibrated field observations.",
    )
    content_sha256: str = Field(
        description="Lowercase 64-character SHA-256 hex digest of canonical observations.jsonl.",
    )
    created_from_sources: tuple[str, ...] = Field(
        description="Sorted source file names/identifiers ingested into this snapshot.",
    )
    total_input_records: StrictInt = Field(ge=0)
    retained_records: StrictInt = Field(ge=0)
    quarantined_ingestion_records: StrictInt = Field(ge=0)
    filtered_quality_records: StrictInt = Field(ge=0)
    rejection_counts_by_code: dict[str, StrictInt] = Field(
        default_factory=dict,
        description="Auditable counts of quarantined and quality-filtered records by reason code.",
    )
    filter_config: dict[str, Any] = Field(
        default_factory=dict,
        description="Serialized quality-filter configuration applied to build this version.",
    )
    campaigns: tuple[str, ...] = ()
    licenses: tuple[str, ...] = ()
    geographic_groups: tuple[str, ...] = ()
    environments: tuple[EnvironmentTag, ...] = ()
    frequency_range_mhz: tuple[FiniteFloat, FiniteFloat] | None = None
    empirical_accuracy_claimed: Literal[False] = Field(
        default=False,
        description="A dataset manifest records curated inputs, not model accuracy claims.",
    )

    @field_validator("dataset_id")
    @classmethod
    def _validate_dataset_id(cls, value: str) -> str:
        normalized = value.strip()
        if not DATASET_ID_PATTERN.match(normalized):
            raise ValueError(
                "dataset_id must start with a lowercase letter and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator("dataset_version")
    @classmethod
    def _strip_version(cls, value: str) -> str:
        return _require_non_empty_text(value, field_name="dataset_version")

    @field_validator("content_sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        if not SHA256_HEX_PATTERN.match(value):
            raise ValueError("content_sha256 must be a 64-character lowercase hex SHA-256 digest")
        return value

    @model_validator(mode="after")
    def _validate_counts_and_ranges(self) -> DatasetManifest:
        accounted = (
            self.retained_records
            + self.quarantined_ingestion_records
            + self.filtered_quality_records
        )
        if accounted != self.total_input_records:
            raise ValueError(
                "total_input_records must equal retained_records + "
                "quarantined_ingestion_records + filtered_quality_records"
            )
        if self.frequency_range_mhz is not None:
            low, high = self.frequency_range_mhz
            if low <= 0.0 or high < low:
                raise ValueError("frequency_range_mhz must satisfy 0 < min_mhz <= max_mhz")
        return self
