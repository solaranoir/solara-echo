"""Configurable observation quality filters with auditable reason codes (SE-P3-S03).

Filters calibrated field observations deterministically for:
- Exact duplicate observation IDs
- Implausible timestamps (before earliest or after latest allowed UTC bounds)
- Implausible geodesic link distances (too short or too long)
- Incomplete, excessive-uncertainty, or stale receiver calibration metadata
- Receiver noise-floor clipping and receiver compression/saturation
- Short-window burst duplicates for identical receiver/link/frequency tuples
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import Field, field_validator, model_validator

from app.solaraecho.data.schemas import CalibratedObservation, _normalize_utc_datetime
from app.solaraecho.geodesy import geodesic_distance_m
from app.solaraecho.schemas import FiniteFloat, StrictInt, _FrozenModel


class QualityFilterConfig(_FrozenModel):
    """Explicit configuration controlling observation quality-filter thresholds."""

    min_margin_above_noise_floor_db: FiniteFloat = Field(
        default=3.0,
        ge=0.0,
        description="Minimum margin above receiver noise_floor_dbm to avoid noise-floor clipping.",
    )
    min_headroom_below_saturation_db: FiniteFloat = Field(
        default=1.0,
        ge=0.0,
        description="Minimum headroom below receiver saturation_dbm to avoid clipping/compression.",
    )
    deduplicate_exact_ids: bool = Field(
        default=True,
        description="Drop duplicate observation_id values, keeping the first in canonical order.",
    )
    burst_window_seconds: FiniteFloat = Field(
        default=1.0,
        ge=0.0,
        description=(
            "Minimum separation in seconds between repeated measurements from the same "
            "receiver/link/frequency tuple (0 disables burst deduplication)."
        ),
    )
    earliest_valid_timestamp_utc: datetime = Field(
        default=datetime(2000, 1, 1, 0, 0, 0, tzinfo=UTC),
        description="Earliest plausible UTC observation timestamp.",
    )
    latest_valid_timestamp_utc: datetime | None = Field(
        default=None,
        description="Optional latest plausible UTC observation timestamp.",
    )
    min_distance_m: FiniteFloat = Field(
        default=1.0,
        gt=0.0,
        description="Minimum plausible geodesic separation distance in meters.",
    )
    max_distance_m: FiniteFloat = Field(
        default=500_000.0,
        gt=0.0,
        description="Maximum plausible terrestrial geodesic separation distance in meters.",
    )
    require_calibration_date: bool = Field(
        default=False,
        description="When true, drop records missing receiver_device.calibration_date_utc.",
    )
    require_calibration_uncertainty: bool = Field(
        default=False,
        description="When true, drop records missing receiver_device.calibration_uncertainty_db.",
    )
    max_calibration_uncertainty_db: FiniteFloat | None = Field(
        default=None,
        gt=0.0,
        description="Optional maximum acceptable 1-sigma receiver calibration uncertainty in dB.",
    )
    max_calibration_age_days: FiniteFloat | None = Field(
        default=None,
        gt=0.0,
        description="Optional maximum days elapsed between receiver calibration and observation.",
    )

    @field_validator("earliest_valid_timestamp_utc")
    @classmethod
    def _validate_earliest(cls, value: datetime) -> datetime:
        return _normalize_utc_datetime(value)

    @field_validator("latest_valid_timestamp_utc")
    @classmethod
    def _validate_latest(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _normalize_utc_datetime(value)

    @model_validator(mode="after")
    def _validate_bounds(self) -> QualityFilterConfig:
        if self.max_distance_m < self.min_distance_m:
            raise ValueError("max_distance_m must be >= min_distance_m")
        if (
            self.latest_valid_timestamp_utc is not None
            and self.latest_valid_timestamp_utc < self.earliest_valid_timestamp_utc
        ):
            raise ValueError("latest_valid_timestamp_utc must be >= earliest_valid_timestamp_utc")
        return self


class FilteredOutRecord(_FrozenModel):
    """Auditable record dropped by a quality filter with an explicit reason code."""

    observation_id: str = Field(min_length=1)
    observed_at_utc: datetime
    filter_code: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class QualityFilterResult(_FrozenModel):
    """Deterministic output of running quality filters over calibrated observations."""

    retained: tuple[CalibratedObservation, ...]
    dropped: tuple[FilteredOutRecord, ...]
    dropped_counts_by_code: dict[str, StrictInt]
    filter_config: QualityFilterConfig


def _check_single_observation(
    obs: CalibratedObservation,
    *,
    config: QualityFilterConfig,
) -> tuple[str, str] | None:
    if obs.observed_at_utc < config.earliest_valid_timestamp_utc:
        return (
            "implausible_timestamp",
            f"observed_at_utc ({obs.observed_at_utc.isoformat()}) predates "
            f"earliest_valid_timestamp_utc ({config.earliest_valid_timestamp_utc.isoformat()})",
        )
    if (
        config.latest_valid_timestamp_utc is not None
        and obs.observed_at_utc > config.latest_valid_timestamp_utc
    ):
        return (
            "implausible_timestamp",
            f"observed_at_utc ({obs.observed_at_utc.isoformat()}) exceeds "
            f"latest_valid_timestamp_utc ({config.latest_valid_timestamp_utc.isoformat()})",
        )

    distance_m = geodesic_distance_m(obs.tx_coordinates, obs.rx_coordinates)
    if distance_m < config.min_distance_m or distance_m > config.max_distance_m:
        return (
            "implausible_distance",
            f"Geodesic link distance {distance_m:.2f} m falls outside allowed bounds "
            f"[{config.min_distance_m:.2f}, {config.max_distance_m:.2f}] m",
        )

    device = obs.receiver_device
    if config.require_calibration_date and device.calibration_date_utc is None:
        return (
            "incomplete_calibration_metadata",
            "receiver_device.calibration_date_utc is required by filter configuration",
        )
    if config.require_calibration_uncertainty and device.calibration_uncertainty_db is None:
        return (
            "incomplete_calibration_metadata",
            "receiver_device.calibration_uncertainty_db is required by filter configuration",
        )
    if (
        config.max_calibration_uncertainty_db is not None
        and device.calibration_uncertainty_db is not None
        and device.calibration_uncertainty_db > config.max_calibration_uncertainty_db
    ):
        return (
            "excessive_calibration_uncertainty",
            f"calibration_uncertainty_db ({device.calibration_uncertainty_db} dB) exceeds "
            f"maximum ({config.max_calibration_uncertainty_db} dB)",
        )
    if config.max_calibration_age_days is not None and device.calibration_date_utc is not None:
        age_days = (obs.observed_at_utc - device.calibration_date_utc).total_seconds() / 86_400.0
        if age_days < 0.0:
            return (
                "implausible_calibration_date",
                "receiver calibration_date_utc is later than observed_at_utc",
            )
        if age_days > config.max_calibration_age_days:
            return (
                "stale_calibration",
                f"Receiver calibration age ({age_days:.1f} days) exceeds "
                f"max_calibration_age_days ({config.max_calibration_age_days:g} days)",
            )

    if device.noise_floor_dbm is not None:
        min_valid_dbm = device.noise_floor_dbm + config.min_margin_above_noise_floor_db
        if obs.received_power_dbm <= min_valid_dbm:
            return (
                "noise_floor_clipping",
                f"received_power_dbm ({obs.received_power_dbm:.2f} dBm) is within "
                f"{config.min_margin_above_noise_floor_db:g} dB of noise_floor_dbm "
                f"({device.noise_floor_dbm:.2f} dBm)",
            )

    if device.saturation_dbm is not None:
        max_valid_dbm = device.saturation_dbm - config.min_headroom_below_saturation_db
        if obs.received_power_dbm >= max_valid_dbm:
            return (
                "receiver_saturation",
                f"received_power_dbm ({obs.received_power_dbm:.2f} dBm) is within "
                f"{config.min_headroom_below_saturation_db:g} dB of saturation_dbm "
                f"({device.saturation_dbm:.2f} dBm)",
            )

    return None


def apply_quality_filters(
    observations: Sequence[CalibratedObservation],
    config: QualityFilterConfig | None = None,
) -> QualityFilterResult:
    """Apply deterministic quality filters to calibrated observations.

    Observations are sorted canonically by ``(observed_at_utc, observation_id)``
    prior to filtering so duplicate and burst-window decisions are completely
    independent of input ordering.
    """

    eff_config = config if config is not None else QualityFilterConfig()
    ordered = sorted(observations, key=lambda item: (item.observed_at_utc, item.observation_id))

    retained: list[CalibratedObservation] = []
    dropped: list[FilteredOutRecord] = []
    counts: Counter[str] = Counter()
    seen_ids: set[str] = set()
    last_retained_by_burst_key: dict[tuple[str, float, float, float, float, float], datetime] = {}

    for obs in ordered:
        if eff_config.deduplicate_exact_ids and obs.observation_id in seen_ids:
            counts["duplicate_observation_id"] += 1
            dropped.append(
                FilteredOutRecord(
                    observation_id=obs.observation_id,
                    observed_at_utc=obs.observed_at_utc,
                    filter_code="duplicate_observation_id",
                    reason=f"Duplicate observation_id '{obs.observation_id}'",
                )
            )
            continue

        single_rejection = _check_single_observation(obs, config=eff_config)
        if single_rejection is not None:
            code, reason = single_rejection
            counts[code] += 1
            dropped.append(
                FilteredOutRecord(
                    observation_id=obs.observation_id,
                    observed_at_utc=obs.observed_at_utc,
                    filter_code=code,
                    reason=reason,
                )
            )
            continue

        burst_key = (
            obs.receiver_device.device_id,
            round(obs.tx_coordinates.latitude, 6),
            round(obs.tx_coordinates.longitude, 6),
            round(obs.rx_coordinates.latitude, 6),
            round(obs.rx_coordinates.longitude, 6),
            round(obs.frequency_mhz, 6),
        )
        if eff_config.burst_window_seconds > 0.0 and burst_key in last_retained_by_burst_key:
            elapsed_s = (
                obs.observed_at_utc - last_retained_by_burst_key[burst_key]
            ).total_seconds()
            if elapsed_s < eff_config.burst_window_seconds:
                counts["burst_duplicate"] += 1
                dropped.append(
                    FilteredOutRecord(
                        observation_id=obs.observation_id,
                        observed_at_utc=obs.observed_at_utc,
                        filter_code="burst_duplicate",
                        reason=(
                            f"Burst repeat {elapsed_s:.3f} s after prior retained observation "
                            f"(window={eff_config.burst_window_seconds:g} s)"
                        ),
                    )
                )
                continue

        seen_ids.add(obs.observation_id)
        last_retained_by_burst_key[burst_key] = obs.observed_at_utc
        retained.append(obs)

    return QualityFilterResult(
        retained=tuple(retained),
        dropped=tuple(dropped),
        dropped_counts_by_code=dict(sorted(counts.items())),
        filter_config=eff_config,
    )
