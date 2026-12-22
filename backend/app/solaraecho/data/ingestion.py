"""Deterministic field-measurement ingestion pipeline and SolaraSignal intake (SE-P3-S02).

Supports offline deterministic ingestion from CSV, JSON, JSONL, and optional
Parquet exports with:
- Explicit unit normalization to canonical ``MHz``, ``m``, ``dBm``, ``dBi``, and ``dB``
  with zero silent unit coercions.
- Verbatim raw-value retention and structured ingestion audit logs.
- Explicit quarantine with stable machine-readable rejection codes for malformed,
  ambiguous, or uncalibrated records.
- ``SolaraSignalSummaryIntake`` enforcing calibration preconditions before any
  future SolaraSignal summary can be admitted as a ``CalibratedObservation``.
"""

from __future__ import annotations

import csv
import importlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError

from app.solaraecho.data.schemas import (
    AntennaMetadata,
    CalibratedObservation,
    EnvironmentTag,
    MeasurementInputKind,
    ObservationProvenance,
    Polarization,
    ReceiverDeviceMetadata,
)
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.link_budget import watts_to_dbm
from app.solaraecho.schemas import (
    GeographicCoordinates,
    StrictInt,
    _FrozenModel,
)

# Exact international unit conversion constants.
METERS_PER_FOOT = 0.3048
DBD_TO_DBI_OFFSET = 2.15

FrequencyUnit = Literal["hz", "khz", "mhz", "ghz"]
PowerUnit = Literal["dbm", "w", "mw"]
HeightUnit = Literal["m", "ft"]
GainUnit = Literal["dbi", "dbd"]
LossUnit = Literal["db"]
IngestionSourceFormat = Literal["csv", "json", "jsonl", "parquet", "solarasignal_summary"]

_VALID_FREQUENCY_UNITS = frozenset({"hz", "khz", "mhz", "ghz"})
_VALID_POWER_UNITS = frozenset({"dbm", "w", "mw"})
_VALID_HEIGHT_UNITS = frozenset({"m", "ft"})
_VALID_GAIN_UNITS = frozenset({"dbi", "dbd"})
_VALID_LOSS_UNITS = frozenset({"db"})
_VALID_ENVIRONMENTS = frozenset(
    {
        "open_rural",
        "suburban",
        "urban",
        "dense_urban",
        "indoor",
        "indoor_to_outdoor",
        "maritime",
        "mountainous",
        "unknown",
    }
)
_VALID_POLARIZATIONS = frozenset(
    {"vertical", "horizontal", "circular_rhcp", "circular_lhcp", "dual", "unknown"}
)


class FieldUnitSpec(_FrozenModel):
    """Explicit input unit specification applied when rows omit per-row unit columns."""

    frequency_unit: FrequencyUnit = "mhz"
    tx_power_unit: PowerUnit = "dbm"
    rx_power_unit: PowerUnit = "dbm"
    height_unit: HeightUnit = "m"
    gain_unit: GainUnit = "dbi"
    loss_unit: LossUnit = "db"


class IngestionDefaults(_FrozenModel):
    """Optional campaign-level metadata defaults for tabular field-measurement files."""

    campaign_id: str | None = None
    source_system: str | None = None
    measurement_conditions: str | None = None
    license: str | None = None
    geographic_group: str | None = None
    environment: EnvironmentTag | None = None
    hardware_model: str = "unknown"
    tx_antenna_type: str = "unknown"
    rx_antenna_type: str = "unknown"
    tx_polarization: Polarization = "unknown"
    rx_polarization: Polarization = "unknown"


class QuarantinedRecord(_FrozenModel):
    """Auditable record quarantined during ingestion due to validation or calibration failure."""

    source_file: str = Field(min_length=1)
    record_index: StrictInt = Field(ge=0)
    observation_id: str | None = None
    rejection_code: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    raw_record: dict[str, Any] = Field(
        description="Verbatim raw source record preserved for audit and debugging.",
    )


class IngestionAuditRecord(_FrozenModel):
    """Per-record audit trail preserving raw values and applied unit conversions."""

    observation_id: str = Field(min_length=1)
    source_file: str = Field(min_length=1)
    record_index: StrictInt = Field(ge=0)
    raw_values: dict[str, Any]
    applied_unit_conversions: dict[str, str] = Field(default_factory=dict)


class IngestionResult(_FrozenModel):
    """Deterministic output of ingesting one or more field measurement sources."""

    source_format: IngestionSourceFormat
    source_files: tuple[str, ...]
    observations: tuple[CalibratedObservation, ...]
    quarantined: tuple[QuarantinedRecord, ...]
    audit_log: tuple[IngestionAuditRecord, ...]
    rejection_counts_by_code: dict[str, StrictInt]


class _RecordRejection(Exception):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


def _get_field(
    row: Mapping[str, Any],
    *keys: str,
    default: Any = None,
) -> Any:
    for key in keys:
        if key in row and not _is_missing(row[key]):
            return row[key]
    return default


def _require_str(row: Mapping[str, Any], *keys: str, default: str | None = None) -> str:
    val = _get_field(row, *keys, default=default)
    if _is_missing(val) or isinstance(val, bool):
        raise _RecordRejection(
            "missing_required_field",
            f"Missing required text field: {' / '.join(keys)}",
        )
    text = str(val).strip()
    if not text:
        raise _RecordRejection(
            "missing_required_field",
            f"Empty required text field: {' / '.join(keys)}",
        )
    return text


def _parse_strict_float(value: object, *, field_name: str) -> float:
    if isinstance(value, bool):
        raise _RecordRejection(
            "malformed_numeric",
            f"Field '{field_name}' cannot be a boolean",
        )
    if isinstance(value, (int, float)):
        numeric = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise _RecordRejection(
                "missing_required_field", f"Missing numeric field '{field_name}'"
            )
        try:
            numeric = float(text)
        except ValueError as exc:
            raise _RecordRejection(
                "malformed_numeric",
                f"Field '{field_name}' value {value!r} is not a pure numeric literal",
            ) from exc
    else:
        raise _RecordRejection(
            "malformed_numeric",
            f"Field '{field_name}' has unsupported numeric type {type(value).__name__}",
        )
    if not math.isfinite(numeric):
        raise _RecordRejection(
            "malformed_numeric",
            f"Field '{field_name}' must be finite, got {value!r}",
        )
    return numeric


def _require_float(row: Mapping[str, Any], *keys: str) -> float:
    val = _get_field(row, *keys)
    if _is_missing(val):
        raise _RecordRejection(
            "missing_required_field",
            f"Missing required numeric field: {' / '.join(keys)}",
        )
    return _parse_strict_float(val, field_name=keys[0])


def _optional_float(row: Mapping[str, Any], *keys: str) -> float | None:
    val = _get_field(row, *keys)
    if _is_missing(val):
        return None
    return _parse_strict_float(val, field_name=keys[0])


def _parse_unit(
    row: Mapping[str, Any],
    *,
    column: str,
    default_unit: str,
    allowed: frozenset[str],
) -> str:
    raw = _get_field(row, column)
    if raw is None:
        return default_unit
    if isinstance(raw, bool) or not isinstance(raw, str):
        raise _RecordRejection("invalid_unit", f"Unit column '{column}' must be a string")
    normalized = raw.strip().lower()
    if normalized not in allowed:
        raise _RecordRejection(
            "invalid_unit",
            f"Unsupported unit {raw!r} for '{column}'; allowed: {sorted(allowed)}",
        )
    return normalized


def _convert_frequency_to_mhz(
    value: float,
    *,
    unit: str,
    conversions: dict[str, str],
) -> float:
    if value <= 0.0:
        raise _RecordRejection("invalid_physical_value", "Frequency must be strictly positive")
    if unit == "mhz":
        return value
    conversions["frequency"] = f"{unit}->mhz"
    if unit == "hz":
        return value / 1_000_000.0
    if unit == "khz":
        return value / 1_000.0
    if unit == "ghz":
        return value * 1_000.0
    raise _RecordRejection("invalid_unit", f"Unsupported frequency unit {unit!r}")


def _convert_power_to_dbm(
    value: float,
    *,
    unit: str,
    field_key: str,
    conversions: dict[str, str],
) -> float:
    if unit == "dbm":
        return value
    if value <= 0.0:
        raise _RecordRejection(
            "invalid_physical_value",
            f"Linear power '{field_key}' in {unit} must be strictly positive",
        )
    conversions[field_key] = f"{unit}->dbm"
    if unit == "w":
        return watts_to_dbm(value)
    if unit == "mw":
        return 10.0 * math.log10(value)
    raise _RecordRejection("invalid_unit", f"Unsupported power unit {unit!r}")


def _convert_height_to_m(
    value: float,
    *,
    unit: str,
    field_key: str,
    conversions: dict[str, str],
) -> float:
    if unit == "m":
        return value
    if unit == "ft":
        conversions[field_key] = "ft->m"
        return value * METERS_PER_FOOT
    raise _RecordRejection("invalid_unit", f"Unsupported height unit {unit!r}")


def _convert_gain_to_dbi(
    value: float,
    *,
    unit: str,
    field_key: str,
    conversions: dict[str, str],
) -> float:
    if unit == "dbi":
        return value
    if unit == "dbd":
        conversions[field_key] = "dbd->dbi"
        return value + DBD_TO_DBI_OFFSET
    raise _RecordRejection("invalid_unit", f"Unsupported gain unit {unit!r}")


def _parse_iso_datetime(value: object, *, field_name: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise _RecordRejection("missing_required_field", f"Missing timestamp '{field_name}'")
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _RecordRejection(
                "malformed_timestamp",
                f"Invalid ISO-8601 timestamp for '{field_name}': {value!r}",
            ) from exc
    else:
        raise _RecordRejection(
            "malformed_timestamp",
            f"Field '{field_name}' must be an ISO-8601 timestamp string",
        )
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise _RecordRejection(
            "malformed_timestamp",
            f"Timestamp '{field_name}' must be timezone-aware (include UTC offset or 'Z')",
        )
    return dt


def _normalize_row(
    row: Mapping[str, Any],
    *,
    source_file: str,
    record_index: int,
    defaults: IngestionDefaults,
    unit_spec: FieldUnitSpec,
) -> tuple[CalibratedObservation, IngestionAuditRecord]:
    conversions: dict[str, str] = {}

    obs_id = _require_str(row, "observation_id", "id")

    # Reject non-calibrated or detection-only records up front with explicit codes.
    obs_kind_raw = _get_field(row, "observation_kind", default="calibrated_field_measurement")
    obs_kind = str(obs_kind_raw).strip().lower()
    if obs_kind == "detection_summary":
        raise _RecordRejection(
            "detection_event_not_calibrated",
            "Detection summaries (e.g. spot reports) cannot be ingested as calibrated observations",
        )
    if obs_kind != "calibrated_field_measurement":
        raise _RecordRejection(
            "invalid_observation_kind",
            f"Unsupported observation_kind {obs_kind_raw!r}",
        )

    cal_status_raw = _get_field(row, "calibration_status")
    if _is_missing(cal_status_raw):
        raise _RecordRejection(
            "missing_calibration_status",
            "Explicit calibration_status is required and cannot be defaulted silently",
        )
    cal_status = str(cal_status_raw).strip().lower()
    if cal_status != "calibrated":
        raise _RecordRejection(
            "uncalibrated_source",
            f"Observation calibration_status is {cal_status!r}; only 'calibrated' is admitted",
        )

    rx_cal_raw = _get_field(row, "receiver_calibration_status", default=cal_status)
    rx_cal_status = str(rx_cal_raw).strip().lower()
    if rx_cal_status != "calibrated":
        raise _RecordRejection(
            "uncalibrated_receiver",
            f"Receiver calibration_status is {rx_cal_status!r}; only 'calibrated' is admitted",
        )

    # Units (strict — reject unknown units rather than coercing).
    freq_unit = _parse_unit(
        row,
        column="frequency_unit",
        default_unit=unit_spec.frequency_unit,
        allowed=_VALID_FREQUENCY_UNITS,
    )
    tx_power_unit = _parse_unit(
        row,
        column="tx_power_unit",
        default_unit=unit_spec.tx_power_unit,
        allowed=_VALID_POWER_UNITS,
    )
    rx_power_unit = _parse_unit(
        row,
        column="rx_power_unit",
        default_unit=unit_spec.rx_power_unit,
        allowed=_VALID_POWER_UNITS,
    )
    height_unit = _parse_unit(
        row,
        column="height_unit",
        default_unit=unit_spec.height_unit,
        allowed=_VALID_HEIGHT_UNITS,
    )
    gain_unit = _parse_unit(
        row,
        column="gain_unit",
        default_unit=unit_spec.gain_unit,
        allowed=_VALID_GAIN_UNITS,
    )
    _parse_unit(
        row,
        column="loss_unit",
        default_unit=unit_spec.loss_unit,
        allowed=_VALID_LOSS_UNITS,
    )

    observed_at = _parse_iso_datetime(
        _get_field(row, "observed_at_utc", "timestamp_utc"),
        field_name="observed_at_utc",
    )

    tx_lat = _require_float(row, "tx_latitude", "tx_lat")
    tx_lon = _require_float(row, "tx_longitude", "tx_lon")
    rx_lat = _require_float(row, "rx_latitude", "rx_lat")
    rx_lon = _require_float(row, "rx_longitude", "rx_lon")

    freq_mhz = _convert_frequency_to_mhz(
        _require_float(row, "frequency_mhz", "frequency"),
        unit=freq_unit,
        conversions=conversions,
    )
    tx_power_dbm = _convert_power_to_dbm(
        _require_float(row, "tx_power_dbm", "tx_power"),
        unit=tx_power_unit,
        field_key="tx_power",
        conversions=conversions,
    )
    tx_gain_dbi = _convert_gain_to_dbi(
        _require_float(row, "tx_antenna_gain_dbi", "tx_gain"),
        unit=gain_unit,
        field_key="tx_antenna_gain",
        conversions=conversions,
    )
    rx_gain_dbi = _convert_gain_to_dbi(
        _require_float(row, "rx_antenna_gain_dbi", "rx_gain"),
        unit=gain_unit,
        field_key="rx_antenna_gain",
        conversions=conversions,
    )
    tx_height_m = _convert_height_to_m(
        _require_float(row, "tx_height_agl_m", "tx_antenna_height_m", "tx_height"),
        unit=height_unit,
        field_key="tx_height_agl",
        conversions=conversions,
    )
    rx_height_m = _convert_height_to_m(
        _require_float(row, "rx_height_agl_m", "rx_antenna_height_m", "rx_height"),
        unit=height_unit,
        field_key="rx_height_agl",
        conversions=conversions,
    )
    tx_feed_loss = _optional_float(row, "tx_feedline_loss_db")
    rx_feed_loss = _optional_float(row, "rx_feedline_loss_db")
    add_losses = _optional_float(row, "additional_losses_db")
    tx_feed_loss_db = 0.0 if tx_feed_loss is None else tx_feed_loss
    rx_feed_loss_db = 0.0 if rx_feed_loss is None else rx_feed_loss
    additional_losses_db = 0.0 if add_losses is None else add_losses

    direct_rx_raw = _optional_float(row, "received_power_dbm", "received_power")
    raw_rssi_val = _optional_float(row, "raw_rssi_dbm", "rssi_dbm", "raw_rssi")
    cal_offset_val = _optional_float(row, "calibration_offset_db")

    if direct_rx_raw is not None and raw_rssi_val is not None:
        # Both present: verify exact calibration consistency rather than guessing.
        cal_offset_db = 0.0 if cal_offset_val is None else cal_offset_val
        received_power_dbm = _convert_power_to_dbm(
            direct_rx_raw,
            unit=rx_power_unit,
            field_key="received_power",
            conversions=conversions,
        )
        if not math.isclose(received_power_dbm, raw_rssi_val + cal_offset_db, abs_tol=1e-6):
            raise _RecordRejection(
                "ambiguous_power_measurement",
                "Both received_power_dbm and raw_rssi_dbm were supplied but disagree "
                "with calibration_offset_db",
            )
        measurement_kind: MeasurementInputKind = "rssi_with_offset"
    elif direct_rx_raw is not None:
        cal_offset_db = 0.0 if cal_offset_val is None else cal_offset_val
        received_power_dbm = _convert_power_to_dbm(
            direct_rx_raw,
            unit=rx_power_unit,
            field_key="received_power",
            conversions=conversions,
        )
        measurement_kind = "calibrated_received_power_dbm"
    elif raw_rssi_val is not None:
        if cal_offset_val is None:
            raise _RecordRejection(
                "rssi_calibration_missing",
                "raw_rssi_dbm requires explicit calibration_offset_db to derive calibrated dBm",
            )
        cal_offset_db = cal_offset_val
        received_power_dbm = raw_rssi_val + cal_offset_db
        measurement_kind = "rssi_with_offset"
        conversions["received_power"] = "raw_rssi_dbm+calibration_offset_db->dbm"
    else:
        raise _RecordRejection(
            "missing_received_power",
            "Row must provide calibrated received_power_dbm or raw_rssi_dbm + "
            "calibration_offset_db",
        )

    observed_path_loss_db = (
        tx_power_dbm
        + tx_gain_dbi
        + rx_gain_dbi
        - tx_feed_loss_db
        - rx_feed_loss_db
        - additional_losses_db
        - received_power_dbm
    )

    env_str = _require_str(row, "environment", default=defaults.environment).lower()
    if env_str not in _VALID_ENVIRONMENTS:
        raise _RecordRejection(
            "invalid_environment_tag",
            f"Unsupported environment tag {env_str!r}",
        )

    tx_pol_raw = str(_get_field(row, "tx_polarization", default=defaults.tx_polarization)).lower()
    rx_pol_raw = str(_get_field(row, "rx_polarization", default=defaults.rx_polarization)).lower()
    if tx_pol_raw not in _VALID_POLARIZATIONS or rx_pol_raw not in _VALID_POLARIZATIONS:
        raise _RecordRejection("invalid_polarization", "Unsupported antenna polarization value")

    cal_date_raw = _get_field(row, "calibration_date_utc")
    cal_date = (
        _parse_iso_datetime(cal_date_raw, field_name="calibration_date_utc")
        if cal_date_raw is not None
        else None
    )

    notes_raw = _get_field(row, "notes")
    notes_tuple: tuple[str, ...] = ()
    if isinstance(notes_raw, str) and notes_raw.strip():
        notes_tuple = (notes_raw.strip(),)
    elif isinstance(notes_raw, list):
        notes_tuple = tuple(str(item).strip() for item in notes_raw if str(item).strip())

    try:
        observation = CalibratedObservation(
            observation_id=obs_id,
            observed_at_utc=observed_at,
            tx_coordinates=GeographicCoordinates(latitude=tx_lat, longitude=tx_lon),
            rx_coordinates=GeographicCoordinates(latitude=rx_lat, longitude=rx_lon),
            tx_antenna=AntennaMetadata(
                gain_dbi=tx_gain_dbi,
                height_agl_m=tx_height_m,
                antenna_type=_require_str(row, "tx_antenna_type", default=defaults.tx_antenna_type),
                polarization=tx_pol_raw,
                azimuth_deg=_optional_float(row, "tx_azimuth_deg"),
                tilt_deg=_optional_float(row, "tx_tilt_deg"),
                feedline_loss_db=tx_feed_loss_db,
            ),
            rx_antenna=AntennaMetadata(
                gain_dbi=rx_gain_dbi,
                height_agl_m=rx_height_m,
                antenna_type=_require_str(row, "rx_antenna_type", default=defaults.rx_antenna_type),
                polarization=rx_pol_raw,
                azimuth_deg=_optional_float(row, "rx_azimuth_deg"),
                tilt_deg=_optional_float(row, "rx_tilt_deg"),
                feedline_loss_db=rx_feed_loss_db,
            ),
            tx_power_dbm=tx_power_dbm,
            frequency_mhz=freq_mhz,
            additional_losses_db=additional_losses_db,
            measurement_input_kind=measurement_kind,
            raw_rssi_dbm=raw_rssi_val,
            received_power_dbm=received_power_dbm,
            observed_path_loss_db=observed_path_loss_db,
            environment=env_str,
            receiver_device=ReceiverDeviceMetadata(
                device_id=_require_str(row, "receiver_device_id", "device_id"),
                hardware_model=_require_str(row, "hardware_model", default=defaults.hardware_model),
                calibration_status="calibrated",
                calibration_offset_db=cal_offset_db,
                calibration_uncertainty_db=_optional_float(row, "calibration_uncertainty_db"),
                noise_floor_dbm=_optional_float(row, "noise_floor_dbm"),
                saturation_dbm=_optional_float(row, "saturation_dbm"),
                calibration_date_utc=cal_date,
            ),
            provenance=ObservationProvenance(
                campaign_id=_require_str(row, "campaign_id", default=defaults.campaign_id),
                source_system=_require_str(row, "source_system", default=defaults.source_system),
                observation_kind="calibrated_field_measurement",
                calibration_status="calibrated",
                measurement_conditions=_require_str(
                    row, "measurement_conditions", default=defaults.measurement_conditions
                ),
                license=_require_str(row, "license", default=defaults.license),
                geographic_group=_require_str(
                    row, "geographic_group", default=defaults.geographic_group
                ),
                raw_source_file=source_file,
                raw_record_index=record_index,
                notes=notes_tuple,
            ),
        )
    except ValidationError as exc:
        first_msg = exc.errors()[0]["msg"] if exc.errors() else str(exc)
        raise _RecordRejection("schema_validation_failed", first_msg) from exc

    audit = IngestionAuditRecord(
        observation_id=observation.observation_id,
        source_file=source_file,
        record_index=record_index,
        raw_values=dict(row),
        applied_unit_conversions=conversions,
    )
    return observation, audit


def _ingest_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    source_format: IngestionSourceFormat,
    source_file: str,
    defaults: IngestionDefaults | None = None,
    unit_spec: FieldUnitSpec | None = None,
) -> IngestionResult:
    eff_defaults = defaults if defaults is not None else IngestionDefaults()
    eff_units = unit_spec if unit_spec is not None else FieldUnitSpec()

    observations: list[CalibratedObservation] = []
    quarantined: list[QuarantinedRecord] = []
    audit_log: list[IngestionAuditRecord] = []
    rejection_counts: Counter[str] = Counter()

    for idx, raw_row in enumerate(rows):
        row_dict = dict(raw_row)
        raw_id = row_dict.get("observation_id") or row_dict.get("id")
        obs_id_str = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else None
        try:
            obs, audit = _normalize_row(
                row_dict,
                source_file=source_file,
                record_index=idx,
                defaults=eff_defaults,
                unit_spec=eff_units,
            )
            observations.append(obs)
            audit_log.append(audit)
        except _RecordRejection as exc:
            rejection_counts[exc.code] += 1
            quarantined.append(
                QuarantinedRecord(
                    source_file=source_file,
                    record_index=idx,
                    observation_id=obs_id_str,
                    rejection_code=exc.code,
                    reason=exc.reason,
                    raw_record=row_dict,
                )
            )

    observations.sort(key=lambda item: (item.observed_at_utc, item.observation_id))
    audit_log.sort(key=lambda item: (item.source_file, item.record_index, item.observation_id))

    return IngestionResult(
        source_format=source_format,
        source_files=(source_file,),
        observations=tuple(observations),
        quarantined=tuple(quarantined),
        audit_log=tuple(audit_log),
        rejection_counts_by_code=dict(sorted(rejection_counts.items())),
    )


def ingest_csv_observations(
    path: Path,
    *,
    defaults: IngestionDefaults | None = None,
    unit_spec: FieldUnitSpec | None = None,
) -> IngestionResult:
    """Deterministically ingest calibrated field observations from a CSV file."""

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [dict(row) for row in reader]
    return _ingest_rows(
        rows,
        source_format="csv",
        source_file=path.name,
        defaults=defaults,
        unit_spec=unit_spec,
    )


def ingest_json_observations(
    path: Path,
    *,
    defaults: IngestionDefaults | None = None,
    unit_spec: FieldUnitSpec | None = None,
) -> IngestionResult:
    """Deterministically ingest calibrated field observations from JSON or JSONL."""

    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return IngestionResult(
            source_format="jsonl" if path.suffix.lower() == ".jsonl" else "json",
            source_files=(path.name,),
            observations=(),
            quarantined=(),
            audit_log=(),
            rejection_counts_by_code={},
        )

    if path.suffix.lower() == ".jsonl":
        rows: list[dict[str, Any]] = []
        for line_num, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            parsed = json.loads(stripped)
            if not isinstance(parsed, dict):
                raise SolaraEchoError(
                    f"JSONL line {line_num} in {path.name} must be a JSON object",
                    code="invalid_source_format",
                )
            rows.append(parsed)
        return _ingest_rows(
            rows,
            source_format="jsonl",
            source_file=path.name,
            defaults=defaults,
            unit_spec=unit_spec,
        )

    payload = json.loads(text)
    if isinstance(payload, list):
        raw_list = payload
    elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
        raw_list = payload["records"]
    else:
        raise SolaraEchoError(
            f"JSON source {path.name} must be a JSON array or an object with a 'records' list",
            code="invalid_source_format",
        )

    rows = []
    for item in raw_list:
        if not isinstance(item, dict):
            raise SolaraEchoError(
                f"Each record in {path.name} must be a JSON object",
                code="invalid_source_format",
            )
        rows.append(item)
    return _ingest_rows(
        rows,
        source_format="json",
        source_file=path.name,
        defaults=defaults,
        unit_spec=unit_spec,
    )


def ingest_parquet_observations(
    path: Path,
    *,
    defaults: IngestionDefaults | None = None,
    unit_spec: FieldUnitSpec | None = None,
) -> IngestionResult:
    """Deterministically ingest calibrated observations from a Parquet file via optional pyarrow."""

    try:
        pq = importlib.import_module("pyarrow.parquet")
    except ModuleNotFoundError as exc:
        raise SolaraEchoError(
            "Parquet ingestion requires optional dependency 'pyarrow' "
            "(install with `pip install solaraecho-backend[data]`)",
            code="optional_dependency_missing",
            details={"dependency": "pyarrow", "extra": "data"},
        ) from exc

    table = pq.read_table(path)
    rows: list[dict[str, Any]] = table.to_pylist()
    return _ingest_rows(
        rows,
        source_format="parquet",
        source_file=path.name,
        defaults=defaults,
        unit_spec=unit_spec,
    )


def ingest_field_observations(
    path: Path,
    *,
    defaults: IngestionDefaults | None = None,
    unit_spec: FieldUnitSpec | None = None,
) -> IngestionResult:
    """Dispatch field observation ingestion based on file extension (CSV/JSON/JSONL/Parquet)."""

    suffix = path.suffix.lower()
    if suffix == ".csv":
        return ingest_csv_observations(path, defaults=defaults, unit_spec=unit_spec)
    if suffix in {".json", ".jsonl"}:
        return ingest_json_observations(path, defaults=defaults, unit_spec=unit_spec)
    if suffix == ".parquet":
        return ingest_parquet_observations(path, defaults=defaults, unit_spec=unit_spec)
    raise SolaraEchoError(
        f"Unsupported observation file format '{suffix}' for {path.name}; "
        "supported formats: .csv, .json, .jsonl, .parquet",
        code="unsupported_file_format",
        details={"suffix": suffix, "file": path.name},
    )


class SolaraSignalSummaryIntake:
    """Validated-summary intake gate for future SolaraSignal observation summaries.

    Enforces strict calibration preconditions prior to admission: raw spot
    detections, SNR-only summaries, or records lacking a calibration certificate
    and calibrated TX/RX hardware parameters are quarantined rather than admitted
    as ``CalibratedObservation`` rows.
    """

    SOURCE_SYSTEM = "solarasignal_validated_summary"

    def admit_summaries(
        self,
        summaries: Sequence[Mapping[str, Any]],
        *,
        source_name: str = "solarasignal_batch",
        unit_spec: FieldUnitSpec | None = None,
    ) -> IngestionResult:
        """Evaluate SolaraSignal summary dicts and admit only calibrated summaries."""

        eff_units = unit_spec if unit_spec is not None else FieldUnitSpec()
        observations: list[CalibratedObservation] = []
        quarantined: list[QuarantinedRecord] = []
        audit_log: list[IngestionAuditRecord] = []
        rejection_counts: Counter[str] = Counter()

        for idx, raw_summary in enumerate(summaries):
            summary_dict = dict(raw_summary)
            raw_id = summary_dict.get("summary_id") or summary_dict.get("observation_id")
            obs_id_str = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else None

            precondition_error = self._check_calibration_preconditions(summary_dict)
            if precondition_error is not None:
                code = "solarasignal_calibration_precondition_failed"
                rejection_counts[code] += 1
                quarantined.append(
                    QuarantinedRecord(
                        source_file=source_name,
                        record_index=idx,
                        observation_id=obs_id_str,
                        rejection_code=code,
                        reason=precondition_error,
                        raw_record=summary_dict,
                    )
                )
                continue

            cert_id = str(summary_dict["calibration_certificate_id"]).strip()
            sample_count = int(summary_dict.get("sample_count", 1))
            enriched_row = dict(summary_dict)
            enriched_row["observation_id"] = obs_id_str
            enriched_row["source_system"] = self.SOURCE_SYSTEM
            enriched_row["observation_kind"] = "calibrated_field_measurement"
            existing_notes = enriched_row.get("notes")
            note_items: list[str] = []
            if isinstance(existing_notes, str) and existing_notes.strip():
                note_items.append(existing_notes.strip())
            elif isinstance(existing_notes, list):
                note_items.extend(str(item).strip() for item in existing_notes if str(item).strip())
            note_items.append(
                f"Admitted via SolaraSignalSummaryIntake (cert={cert_id}, samples={sample_count})."
            )
            enriched_row["notes"] = note_items

            try:
                obs, audit = _normalize_row(
                    enriched_row,
                    source_file=source_name,
                    record_index=idx,
                    defaults=IngestionDefaults(source_system=self.SOURCE_SYSTEM),
                    unit_spec=eff_units,
                )
                observations.append(obs)
                audit_log.append(audit)
            except _RecordRejection as exc:
                rejection_counts[exc.code] += 1
                quarantined.append(
                    QuarantinedRecord(
                        source_file=source_name,
                        record_index=idx,
                        observation_id=obs_id_str,
                        rejection_code=exc.code,
                        reason=exc.reason,
                        raw_record=summary_dict,
                    )
                )

        observations.sort(key=lambda item: (item.observed_at_utc, item.observation_id))
        audit_log.sort(key=lambda item: (item.source_file, item.record_index, item.observation_id))

        return IngestionResult(
            source_format="solarasignal_summary",
            source_files=(source_name,),
            observations=tuple(observations),
            quarantined=tuple(quarantined),
            audit_log=tuple(audit_log),
            rejection_counts_by_code=dict(sorted(rejection_counts.items())),
        )

    @staticmethod
    def _check_calibration_preconditions(summary: Mapping[str, Any]) -> str | None:
        if _is_missing(summary.get("calibration_certificate_id")):
            return (
                "SolaraSignal summary lacks calibration_certificate_id; uncalibrated "
                "detection events cannot enter calibrated path-loss datasets"
            )
        cal_status = str(summary.get("calibration_status", "")).strip().lower()
        if cal_status != "calibrated":
            return (
                f"SolaraSignal summary calibration_status is {cal_status!r}; must be 'calibrated'"
            )
        rx_cal = str(summary.get("receiver_calibration_status", "")).strip().lower()
        if rx_cal != "calibrated":
            return (
                "SolaraSignal summary must explicitly attest "
                "receiver_calibration_status == 'calibrated'"
            )
        sample_count = summary.get("sample_count", 1)
        if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count < 1:
            return "SolaraSignal summary sample_count must be an integer >= 1"
        has_power = not _is_missing(summary.get("received_power_dbm")) or (
            not _is_missing(summary.get("raw_rssi_dbm"))
            and not _is_missing(summary.get("calibration_offset_db"))
        )
        if not has_power:
            return (
                "SolaraSignal summary lacks calibrated received_power_dbm (or raw_rssi_dbm + "
                "calibration_offset_db); SNR-only spot reports are not calibrated path loss"
            )
        return None
