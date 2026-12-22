"""Configurable log-distance path loss baseline with optional seeded shadowing (SE-MVP-S06).

Implements the standard parameterized log-distance formulation:

    PL(d) = PL(d0) + 10 * n * log10(d / d0) + X_sigma

where:
- ``d0`` (``reference_distance_m``): strictly positive reference distance in meters.
- ``PL(d0)`` (``reference_loss_db``): explicit path loss in dB at ``d0``.
- ``n`` (``path_loss_exponent``): strictly positive dimensionless path-loss exponent.
- ``X_sigma``: zero-mean Gaussian shadowing realization in dB with standard
  deviation ``shadowing_std_db >= 0``. Defaults to deterministic ``0.0``; when
  ``shadowing_std_db > 0``, an explicit integer ``random_seed`` is required so
  every stochastic realization is reproducible.

Distances strictly below ``reference_distance_m`` are rejected with
``ModelApplicabilityError``. Parameters are explicit caller assumptions, not
fitted empirical site properties.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping

from pydantic import Field, ValidationError, field_validator, model_validator

from app.solaraecho.applicability import evaluate_terrestrial_applicability
from app.solaraecho.errors import ModelApplicabilityError, ModelValidationError
from app.solaraecho.protocol import ApplicabilityRange, ModelCapabilities, ParameterSpec
from app.solaraecho.schemas import (
    FiniteFloat,
    ModelParameterValue,
    PathLossResult,
    PropagationPathInput,
    _FrozenModel,
)


def _reject_bool_int(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("Boolean values are not valid integer seeds")
    return value


class LogDistanceParameters(_FrozenModel):
    """Validated explicit parameters for the log-distance propagation model."""

    reference_distance_m: FiniteFloat = Field(
        gt=0.0,
        description="Reference distance d0 in meters (> 0).",
    )
    reference_loss_db: FiniteFloat = Field(
        description="Explicit path loss PL(d0) at the reference distance in dB.",
    )
    path_loss_exponent: FiniteFloat = Field(
        gt=0.0,
        description="Dimensionless path-loss exponent n (> 0).",
    )
    shadowing_std_db: FiniteFloat = Field(
        default=0.0,
        ge=0.0,
        description="Optional Gaussian shadowing standard deviation sigma in dB (>= 0).",
    )
    random_seed: int | None = Field(
        default=None,
        description=(
            "Explicit integer seed required whenever shadowing_std_db > 0 "
            "for reproducible stochastic realizations."
        ),
    )

    @field_validator("random_seed", mode="before")
    @classmethod
    def _validate_seed_not_bool(cls, value: object) -> object:
        return _reject_bool_int(value)

    @model_validator(mode="after")
    def _require_seed_for_nonzero_shadowing(self) -> LogDistanceParameters:
        if self.shadowing_std_db > 0.0 and self.random_seed is None:
            raise ValueError(
                "random_seed is required when shadowing_std_db > 0 to guarantee reproducibility"
            )
        return self


def parse_log_distance_parameters(
    raw_parameters: Mapping[str, ModelParameterValue],
) -> LogDistanceParameters:
    """Parse and validate log-distance parameters, raising ``ModelValidationError`` on failure."""

    try:
        return LogDistanceParameters.model_validate(dict(raw_parameters))
    except ValidationError as exc:
        raise ModelValidationError(
            f"Invalid log_distance model parameters: {exc.errors()[0]['msg']}",
            details={"model_id": LogDistancePathLossModel.MODEL_ID, "errors": exc.errors()},
        ) from exc


def calculate_log_distance_db(
    *,
    distance_m: float,
    reference_distance_m: float,
    reference_loss_db: float,
    path_loss_exponent: float,
    shadowing_std_db: float = 0.0,
    random_seed: int | None = None,
) -> tuple[float, float]:
    """Calculate log-distance path loss and applied shadowing sample in dB.

    Returns ``(path_loss_db, shadowing_sample_db)``.
    """

    if (
        isinstance(distance_m, bool)
        or not isinstance(distance_m, (int, float))
        or not math.isfinite(float(distance_m))
        or float(distance_m) <= 0.0
    ):
        raise ModelValidationError(
            "distance_m must be strictly positive and finite",
            details={"parameter": "distance_m"},
        )

    params = parse_log_distance_parameters(
        {
            "reference_distance_m": reference_distance_m,
            "reference_loss_db": reference_loss_db,
            "path_loss_exponent": path_loss_exponent,
            "shadowing_std_db": shadowing_std_db,
            **({"random_seed": random_seed} if random_seed is not None else {}),
        }
    )

    d_m = float(distance_m)
    if d_m < params.reference_distance_m:
        raise ModelApplicabilityError(
            LogDistancePathLossModel.MODEL_ID,
            (f"distance {d_m} m is below reference_distance_m ({params.reference_distance_m} m)"),
            details={
                "distance_m": d_m,
                "reference_distance_m": params.reference_distance_m,
            },
        )

    mean_loss_db = params.reference_loss_db + (
        10.0 * params.path_loss_exponent * math.log10(d_m / params.reference_distance_m)
    )
    if params.shadowing_std_db == 0.0:
        shadowing_sample_db = 0.0
    else:
        assert params.random_seed is not None
        rng = random.Random(params.random_seed)
        shadowing_sample_db = rng.gauss(0.0, params.shadowing_std_db)

    return mean_loss_db + shadowing_sample_db, shadowing_sample_db


class LogDistancePathLossModel:
    """Configurable log-distance path-loss baseline with optional seeded shadowing."""

    MODEL_ID = "log_distance"
    VERSION = "0.1.0"

    def __init__(self) -> None:
        self._capabilities = ModelCapabilities(
            model_id=self.MODEL_ID,
            version=self.VERSION,
            display_name="Log-Distance Path Loss",
            summary=(
                "Configurable log-distance path-loss baseline PL(d) = PL(d0) + "
                "10n log10(d/d0) + X_sigma with deterministic mean default and "
                "optional reproducible seeded Gaussian shadowing."
            ),
            category="empirical_baseline",
            deterministic_default=True,
            supports_seeded_stochasticity=True,
            supports_terrain=False,
            supports_aoa=False,
            supports_hf_skywave=False,
            parameters=(
                ParameterSpec(
                    name="reference_distance_m",
                    value_type="float",
                    unit="m",
                    required=True,
                    description="Reference distance d0 in meters (path distance must be >= d0).",
                    constraints="> 0",
                ),
                ParameterSpec(
                    name="reference_loss_db",
                    value_type="float",
                    unit="dB",
                    required=True,
                    description="Explicit reference path loss PL(d0) in dB at d0.",
                    constraints="finite",
                ),
                ParameterSpec(
                    name="path_loss_exponent",
                    value_type="float",
                    unit="dimensionless",
                    required=True,
                    description="Positive path-loss decay exponent n.",
                    constraints="> 0",
                ),
                ParameterSpec(
                    name="shadowing_std_db",
                    value_type="float",
                    unit="dB",
                    required=False,
                    default=0.0,
                    description="Optional zero-mean Gaussian shadowing standard deviation sigma.",
                    constraints=">= 0 (0 disables shadowing for deterministic mean prediction)",
                ),
                ParameterSpec(
                    name="random_seed",
                    value_type="int",
                    unit=None,
                    required=False,
                    default=None,
                    description="PRNG seed required when shadowing_std_db > 0.",
                    constraints="integer",
                ),
            ),
            applicability=ApplicabilityRange(
                environments=("terrestrial_parameterized_baseline",),
                notes=(
                    "Requires path distance_m >= reference_distance_m.",
                    "Reference loss, reference distance, and exponent are caller assumptions, "
                    "not fitted environmental measurements.",
                ),
            ),
            assumptions=(
                "Parameterized log-distance decay: PL(d) = PL(d0) + 10n log10(d/d0) + X_sigma.",
                "Reference loss, reference distance, and path-loss exponent are explicit "
                "user-supplied assumptions rather than empirically fitted site parameters.",
                "Shadowing X_sigma defaults to 0 dB (deterministic mean prediction) unless "
                "shadowing_std_db > 0 with an explicit random_seed.",
            ),
            limitations=(
                "Valid only for distances greater than or equal to reference_distance_m.",
                "Does not model terrain elevation, buildings, Fresnel clearance, or HF skywave.",
                "Does not claim empirical accuracy without calibrated site measurements.",
            ),
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        return self._capabilities

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        """Validate required parameters and reject distances below reference_distance_m."""

        params = parse_log_distance_parameters(inputs.model_parameters)
        self._capabilities.applicability.validate_inputs(
            model_id=self.MODEL_ID,
            frequency_mhz=inputs.frequency_mhz,
            distance_m=inputs.distance_m,
        )
        if inputs.distance_m < params.reference_distance_m:
            raise ModelApplicabilityError(
                self.MODEL_ID,
                (
                    f"distance {inputs.distance_m} m is below reference_distance_m "
                    f"({params.reference_distance_m} m)"
                ),
                details={
                    "distance_m": inputs.distance_m,
                    "reference_distance_m": params.reference_distance_m,
                },
            )

        warnings: list[str] = list(
            evaluate_terrestrial_applicability(inputs, model_id=self.MODEL_ID)
        )
        if params.shadowing_std_db > 0.0:
            warnings.append(
                "Output includes a seeded synthetic Gaussian shadowing draw; it is a "
                "reproducible simulation sample, not a calibrated empirical confidence interval."
            )
        return tuple(warnings)

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        """Compute deterministic or seeded-shadowing log-distance path loss in dB."""

        warnings = self.check_applicability(inputs)
        params = parse_log_distance_parameters(inputs.model_parameters)
        loss_db, shadowing_sample_db = calculate_log_distance_db(
            distance_m=inputs.distance_m,
            reference_distance_m=params.reference_distance_m,
            reference_loss_db=params.reference_loss_db,
            path_loss_exponent=params.path_loss_exponent,
            shadowing_std_db=params.shadowing_std_db,
            random_seed=params.random_seed,
        )
        parameters_used: dict[str, ModelParameterValue] = {
            "reference_distance_m": params.reference_distance_m,
            "reference_loss_db": params.reference_loss_db,
            "path_loss_exponent": params.path_loss_exponent,
            "shadowing_std_db": params.shadowing_std_db,
            "shadowing_sample_db": shadowing_sample_db,
        }
        if params.random_seed is not None:
            parameters_used["random_seed"] = params.random_seed

        return PathLossResult(
            model_id=self.MODEL_ID,
            model_version=self.VERSION,
            path_loss_db=loss_db,
            parameters_used=parameters_used,
            assumptions=self._capabilities.assumptions,
            warnings=warnings,
        )
