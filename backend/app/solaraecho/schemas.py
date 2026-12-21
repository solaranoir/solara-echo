"""Versioned prediction schemas and unit contracts for SolaraEcho (SE-MVP-S02).

Unit conventions
----------------
- Coordinates: WGS84 decimal degrees (`latitude` in [-90, 90], `longitude` in [-180, 180]).
- External request frequency: megahertz (`frequency_mhz`, strictly positive).
- Internal canonical frequency and distance: hertz (`frequency_hz`) and meters
  (`distance_m`), both strictly positive, matching the SolaraEcho scientific core.
- Transmit and received power: `dBm` (decibels relative to 1 mW).
- Antenna gains: `dBi` (decibels relative to an isotropic radiator).
- Path loss and additional system losses: `dB` (`additional_losses_db >= 0`).

All models are immutable (`frozen=True`), forbid undeclared fields (`extra="forbid"`),
reject booleans as numeric inputs, and reject non-finite values (`NaN`, `±Inf`).
"""

from __future__ import annotations

import math
import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

SCHEMA_VERSION: Literal["0.1"] = "0.1"
ProvenanceKind = Literal["analytical_modeled"]
EmpiricalValidationStatus = Literal["unvalidated_analytical_baseline"]
ModelParameterValue = bool | int | float | str

MODEL_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
HZ_PER_MHZ = 1_000_000.0
METERS_PER_KM = 1_000.0


def _reject_bool_and_nonfinite(value: object) -> object:
    """Reject booleans and non-finite floats before Pydantic float validation.

    In Python ``bool`` is a subclass of ``int``, so ``True`` would otherwise
    coerce silently to ``1.0``.
    """

    if isinstance(value, bool):
        raise ValueError("Boolean values are not valid numeric inputs")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Value must be finite")
    return value


FiniteFloat = Annotated[float, BeforeValidator(_reject_bool_and_nonfinite)]


def _validate_parameter_mapping(
    params: dict[str, ModelParameterValue],
) -> dict[str, ModelParameterValue]:
    cleaned: dict[str, ModelParameterValue] = {}
    for raw_key, value in params.items():
        key = raw_key.strip()
        if not key:
            raise ValueError("Model parameter names must be non-empty")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"Model parameter '{key}' must be finite")
        cleaned[key] = value
    return cleaned


def _validate_non_empty_messages(
    messages: tuple[str, ...],
    *,
    field_name: str,
    require_at_least_one: bool,
) -> tuple[str, ...]:
    cleaned = tuple(item.strip() for item in messages)
    if any(not item for item in cleaned):
        raise ValueError(f"{field_name} entries must be non-empty strings")
    if require_at_least_one and not cleaned:
        raise ValueError(f"{field_name} must contain at least one entry")
    return cleaned


def _coordinates_are_coincident(
    first: GeographicCoordinates,
    second: GeographicCoordinates,
) -> bool:
    """Return True when two WGS84 coordinates denote the exact same surface point.

    Handles exact equality, identical poles regardless of longitude, and the
    ±180° antimeridian seam.
    """

    if first.latitude != second.latitude:
        return False
    if abs(first.latitude) == 90.0:
        return True
    if first.longitude == second.longitude:
        return True
    return abs(first.longitude) == 180.0 and abs(second.longitude) == 180.0


class _FrozenModel(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )


class GeographicCoordinates(_FrozenModel):
    """WGS84 geodetic coordinates in decimal degrees.

    Field names match Radio Atlas's ``GeographicCoordinates`` TypeScript contract.
    """

    latitude: FiniteFloat = Field(
        ge=-90.0,
        le=90.0,
        description="WGS84 geodetic latitude in decimal degrees [-90, 90].",
    )
    longitude: FiniteFloat = Field(
        ge=-180.0,
        le=180.0,
        description="WGS84 geodetic longitude in decimal degrees [-180, 180].",
    )


class TransmitterInput(_FrozenModel):
    """Transmitter location, output power, and antenna gain."""

    coordinates: GeographicCoordinates = Field(
        description="Transmitter WGS84 geographic coordinates."
    )
    power_dbm: FiniteFloat = Field(
        description="Transmitter output power in dBm (decibels relative to 1 mW)."
    )
    antenna_gain_dbi: FiniteFloat = Field(
        default=0.0,
        description="Transmitter antenna gain in dBi (relative to isotropic).",
    )


class ReceiverInput(_FrozenModel):
    """Receiver location and antenna gain."""

    coordinates: GeographicCoordinates = Field(description="Receiver WGS84 geographic coordinates.")
    antenna_gain_dbi: FiniteFloat = Field(
        default=0.0,
        description="Receiver antenna gain in dBi (relative to isotropic).",
    )


class PredictionRequest(_FrozenModel):
    """External point-to-point propagation prediction request contract (v0.1)."""

    schema_version: Literal["0.1"] = Field(
        default=SCHEMA_VERSION,
        description="Contract schema version.",
    )
    model_id: str = Field(
        min_length=1,
        max_length=64,
        description="Registered propagation model identifier (lowercase slug).",
    )
    model_version: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Optional explicit model version; defaults to the registered default version.",
    )
    transmitter: TransmitterInput
    receiver: ReceiverInput
    frequency_mhz: FiniteFloat = Field(
        gt=0.0,
        description="Carrier frequency in MHz (strictly positive).",
    )
    additional_losses_db: FiniteFloat = Field(
        default=0.0,
        ge=0.0,
        description="Non-negative additional system/feedline losses in dB.",
    )
    model_parameters: dict[str, ModelParameterValue] = Field(
        default_factory=dict,
        description="Explicit model-specific parameters (all floats must be finite).",
    )

    @field_validator("model_id")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        normalized = value.strip()
        if not MODEL_ID_PATTERN.match(normalized):
            raise ValueError(
                "model_id must start with a lowercase letter and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator("model_version")
    @classmethod
    def _validate_model_version(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("model_version must be non-empty when provided")
        return normalized

    @field_validator("model_parameters")
    @classmethod
    def _validate_model_parameters(
        cls, value: dict[str, ModelParameterValue]
    ) -> dict[str, ModelParameterValue]:
        return _validate_parameter_mapping(value)

    @model_validator(mode="after")
    def _reject_coincident_endpoints(self) -> PredictionRequest:
        if _coordinates_are_coincident(self.transmitter.coordinates, self.receiver.coordinates):
            raise ValueError(
                "Transmitter and receiver coordinates must not be coincident; "
                "a strictly positive separation distance is required for prediction"
            )
        return self

    @property
    def frequency_hz(self) -> float:
        """Canonical carrier frequency in hertz."""

        return self.frequency_mhz * HZ_PER_MHZ


class PropagationPathInput(_FrozenModel):
    """Canonical internal input passed to propagation models (meters, Hz, dBm, dBi, dB)."""

    transmitter: TransmitterInput
    receiver: ReceiverInput
    distance_m: FiniteFloat = Field(
        gt=0.0,
        description="Surface separation distance between TX and RX in meters (> 0).",
    )
    frequency_hz: FiniteFloat = Field(
        gt=0.0,
        description="Carrier frequency in hertz (> 0).",
    )
    additional_losses_db: FiniteFloat = Field(
        default=0.0,
        ge=0.0,
        description="Non-negative additional system/feedline losses in dB.",
    )
    model_parameters: dict[str, ModelParameterValue] = Field(
        default_factory=dict,
        description="Explicit model-specific parameters.",
    )

    @field_validator("model_parameters")
    @classmethod
    def _validate_model_parameters(
        cls, value: dict[str, ModelParameterValue]
    ) -> dict[str, ModelParameterValue]:
        return _validate_parameter_mapping(value)

    @model_validator(mode="after")
    def _reject_coincident_endpoints(self) -> PropagationPathInput:
        if _coordinates_are_coincident(self.transmitter.coordinates, self.receiver.coordinates):
            raise ValueError(
                "Transmitter and receiver coordinates must not be coincident; "
                "zero-distance propagation predictions are not supported"
            )
        return self

    @property
    def distance_km(self) -> float:
        """Separation distance in kilometers."""

        return self.distance_m / METERS_PER_KM

    @property
    def frequency_mhz(self) -> float:
        """Carrier frequency in megahertz."""

        return self.frequency_hz / HZ_PER_MHZ

    @classmethod
    def from_request(
        cls,
        request: PredictionRequest,
        *,
        distance_m: float,
    ) -> PropagationPathInput:
        """Build canonical SI/dB propagation inputs from a validated request and distance."""

        return cls(
            transmitter=request.transmitter,
            receiver=request.receiver,
            distance_m=distance_m,
            frequency_hz=request.frequency_hz,
            additional_losses_db=request.additional_losses_db,
            model_parameters=dict(request.model_parameters),
        )


class UnitSemantics(_FrozenModel):
    """Explicit unit labels returned with every SolaraEcho prediction response."""

    coordinates: Literal["WGS84 decimal degrees"] = "WGS84 decimal degrees"
    distance_m: Literal["m"] = "m"
    distance_km: Literal["km"] = "km"
    frequency_hz: Literal["Hz"] = "Hz"
    frequency_mhz: Literal["MHz"] = "MHz"
    tx_power_dbm: Literal["dBm"] = "dBm"
    antenna_gain_dbi: Literal["dBi"] = "dBi"
    additional_losses_db: Literal["dB"] = "dB"
    path_loss_db: Literal["dB"] = "dB"
    received_power_dbm: Literal["dBm"] = "dBm"


class UnsupportedMetric(_FrozenModel):
    """Explicit declaration of a metric not supported by SolaraEcho v0.1 baselines."""

    name: str = Field(min_length=1, description="Canonical identifier of the unsupported metric.")
    supported: Literal[False] = Field(
        default=False,
        description="Always false for declared unsupported metrics.",
    )
    reason: str = Field(
        min_length=1,
        description="Explanation of why this metric is omitted in the current model/release.",
    )

    @field_validator("name", "reason")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("UnsupportedMetric name and reason must be non-empty")
        return stripped


DEFAULT_UNSUPPORTED_METRICS: tuple[UnsupportedMetric, ...] = (
    UnsupportedMetric(
        name="angle_of_arrival_deg",
        reason="Analytical v0.1 baselines do not model directional multipath or antenna arrays.",
    ),
    UnsupportedMetric(
        name="terrain_clearance_m",
        reason="Terrain elevation profiles and Fresnel clearance are deferred beyond v0.1.",
    ),
    UnsupportedMetric(
        name="coverage_probability",
        reason="Analytical baselines do not establish real-world coverage or reachability.",
    ),
    UnsupportedMetric(
        name="hf_skywave_reachability",
        reason="Ionospheric HF skywave propagation is out of scope for terrestrial v0.1.",
    ),
    UnsupportedMetric(
        name="empirical_confidence_interval_db",
        reason="No calibrated field observations exist in v0.1 to support empirical intervals.",
    ),
)


class ModelReference(_FrozenModel):
    """Identifies the concrete propagation model and version used for a prediction."""

    model_id: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=128)

    @field_validator("model_id")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        normalized = value.strip()
        if not MODEL_ID_PATTERN.match(normalized):
            raise ValueError(
                "model_id must start with a lowercase letter and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator("version", "display_name")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must be non-empty")
        return stripped


class PathLossResult(_FrozenModel):
    """Output returned by a ``PropagationModel`` implementation."""

    model_id: str = Field(min_length=1, max_length=64)
    model_version: str = Field(min_length=1, max_length=64)
    path_loss_db: FiniteFloat = Field(description="Predicted propagation path loss in dB.")
    parameters_used: dict[str, ModelParameterValue] = Field(
        default_factory=dict,
        description="Effective model parameters used for the calculation.",
    )
    assumptions: tuple[str, ...] = Field(
        description="Explicit physical and mathematical assumptions for this prediction.",
    )
    warnings: tuple[str, ...] = Field(
        default=(),
        description="Non-fatal applicability or interpretation advisories.",
    )
    provenance: ProvenanceKind = Field(
        default="analytical_modeled",
        description="Data provenance classification matching Radio Atlas standards.",
    )

    @field_validator("model_id")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        normalized = value.strip()
        if not MODEL_ID_PATTERN.match(normalized):
            raise ValueError(
                "model_id must start with a lowercase letter and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator("model_version")
    @classmethod
    def _validate_model_version(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("model_version must be non-empty")
        return stripped

    @field_validator("parameters_used")
    @classmethod
    def _validate_parameters_used(
        cls, value: dict[str, ModelParameterValue]
    ) -> dict[str, ModelParameterValue]:
        return _validate_parameter_mapping(value)

    @field_validator("assumptions")
    @classmethod
    def _validate_assumptions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="assumptions", require_at_least_one=True
        )

    @field_validator("warnings")
    @classmethod
    def _validate_warnings(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="warnings", require_at_least_one=False
        )


class LinkBudgetSummary(_FrozenModel):
    """Explicit link-budget breakdown: ``Pr = Pt + Gt + Gr - PL - additional_losses``."""

    tx_power_dbm: FiniteFloat = Field(description="Transmit power in dBm.")
    tx_antenna_gain_dbi: FiniteFloat = Field(description="Transmit antenna gain in dBi.")
    rx_antenna_gain_dbi: FiniteFloat = Field(description="Receive antenna gain in dBi.")
    path_loss_db: FiniteFloat = Field(description="Propagation path loss in dB.")
    additional_losses_db: FiniteFloat = Field(
        ge=0.0,
        description="Additional non-negative system losses in dB.",
    )
    received_power_dbm: FiniteFloat = Field(description="Theoretical received power in dBm.")

    @model_validator(mode="after")
    def _verify_link_budget_equation(self) -> LinkBudgetSummary:
        expected_rx_dbm = (
            self.tx_power_dbm
            + self.tx_antenna_gain_dbi
            + self.rx_antenna_gain_dbi
            - self.path_loss_db
            - self.additional_losses_db
        )
        if not math.isclose(
            self.received_power_dbm,
            expected_rx_dbm,
            rel_tol=1e-9,
            abs_tol=1e-6,
        ):
            raise ValueError(
                "received_power_dbm is inconsistent with "
                "tx_power_dbm + tx_antenna_gain_dbi + rx_antenna_gain_dbi "
                "- path_loss_db - additional_losses_db"
            )
        return self


class PredictionResponse(_FrozenModel):
    """Versioned SolaraEcho point-to-point propagation prediction response (v0.1)."""

    schema_version: Literal["0.1"] = Field(
        default=SCHEMA_VERSION,
        description="Contract schema version.",
    )
    provenance: ProvenanceKind = Field(
        default="analytical_modeled",
        description="Data provenance classification (analytical model output, not observation).",
    )
    empirical_validation_status: EmpiricalValidationStatus = Field(
        default="unvalidated_analytical_baseline",
        description=(
            "Explicitly indicates that v0.1 analytical outputs are not empirically calibrated."
        ),
    )
    model: ModelReference
    transmitter: TransmitterInput
    receiver: ReceiverInput
    frequency_mhz: FiniteFloat = Field(gt=0.0, description="Carrier frequency in MHz.")
    frequency_hz: FiniteFloat = Field(gt=0.0, description="Carrier frequency in Hz.")
    distance_km: FiniteFloat = Field(gt=0.0, description="Surface separation distance in km.")
    distance_m: FiniteFloat = Field(gt=0.0, description="Surface separation distance in m.")
    path_loss_db: FiniteFloat = Field(description="Predicted propagation path loss in dB.")
    received_power_dbm: FiniteFloat = Field(description="Theoretical received power in dBm.")
    link_budget: LinkBudgetSummary
    parameters_used: dict[str, ModelParameterValue] = Field(
        default_factory=dict,
        description="Effective model parameters used for the prediction.",
    )
    units: UnitSemantics = Field(
        default_factory=UnitSemantics,
        description="Explicit unit definitions for all physical quantities.",
    )
    assumptions: tuple[str, ...] = Field(
        description="Physical and mathematical assumptions underlying this prediction.",
    )
    warnings: tuple[str, ...] = Field(
        default=(),
        description="Applicability or interpretation warnings.",
    )
    unsupported_metrics: tuple[UnsupportedMetric, ...] = Field(
        default=DEFAULT_UNSUPPORTED_METRICS,
        description="Metrics explicitly unsupported in v0.1.",
    )

    @field_validator("parameters_used")
    @classmethod
    def _validate_parameters_used(
        cls, value: dict[str, ModelParameterValue]
    ) -> dict[str, ModelParameterValue]:
        return _validate_parameter_mapping(value)

    @field_validator("assumptions")
    @classmethod
    def _validate_assumptions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="assumptions", require_at_least_one=True
        )

    @field_validator("warnings")
    @classmethod
    def _validate_warnings(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="warnings", require_at_least_one=False
        )

    @model_validator(mode="after")
    def _verify_internal_consistency(self) -> PredictionResponse:
        if _coordinates_are_coincident(self.transmitter.coordinates, self.receiver.coordinates):
            raise ValueError("Transmitter and receiver coordinates must not be coincident")
        if not math.isclose(
            self.frequency_hz, self.frequency_mhz * HZ_PER_MHZ, rel_tol=1e-9, abs_tol=1e-6
        ):
            raise ValueError("frequency_hz must equal frequency_mhz * 1_000_000")
        if not math.isclose(
            self.distance_m, self.distance_km * METERS_PER_KM, rel_tol=1e-9, abs_tol=1e-6
        ):
            raise ValueError("distance_m must equal distance_km * 1_000")
        if not math.isclose(self.path_loss_db, self.link_budget.path_loss_db, rel_tol=1e-9):
            raise ValueError("path_loss_db must match link_budget.path_loss_db")
        if not math.isclose(
            self.received_power_dbm, self.link_budget.received_power_dbm, rel_tol=1e-9
        ):
            raise ValueError("received_power_dbm must match link_budget.received_power_dbm")
        if not math.isclose(
            self.transmitter.power_dbm, self.link_budget.tx_power_dbm, rel_tol=1e-9
        ):
            raise ValueError("transmitter.power_dbm must match link_budget.tx_power_dbm")
        if not math.isclose(
            self.transmitter.antenna_gain_dbi,
            self.link_budget.tx_antenna_gain_dbi,
            rel_tol=1e-9,
        ):
            raise ValueError(
                "transmitter.antenna_gain_dbi must match link_budget.tx_antenna_gain_dbi"
            )
        if not math.isclose(
            self.receiver.antenna_gain_dbi,
            self.link_budget.rx_antenna_gain_dbi,
            rel_tol=1e-9,
        ):
            raise ValueError("receiver.antenna_gain_dbi must match link_budget.rx_antenna_gain_dbi")
        return self
