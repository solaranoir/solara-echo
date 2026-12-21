"""PropagationModel protocol, capability metadata, and applicability rules (SE-MVP-S03).

Models implement ``PropagationModel`` via structural subtyping (``typing.Protocol``),
exposing explicit ``ModelCapabilities``, input applicability checks, and pure
synchronous path-loss predictions.
"""

from __future__ import annotations

import math
from typing import Literal, Protocol, runtime_checkable

from pydantic import Field, field_validator, model_validator

from app.solaraecho.errors import ModelApplicabilityError, ModelContractError
from app.solaraecho.schemas import (
    DEFAULT_UNSUPPORTED_METRICS,
    MODEL_ID_PATTERN,
    FiniteFloat,
    ModelParameterValue,
    ModelReference,
    PathLossResult,
    PropagationPathInput,
    UnsupportedMetric,
    _FrozenModel,
    _validate_non_empty_messages,
)

ModelCategory = Literal["analytical_physics", "empirical_baseline"]
ParameterValueType = Literal["float", "int", "str", "bool"]


class ParameterSpec(_FrozenModel):
    """Schema describing one explicit parameter accepted by a propagation model."""

    name: str = Field(min_length=1, max_length=64)
    value_type: ParameterValueType
    unit: str | None = Field(default=None, max_length=32)
    required: bool = False
    default: ModelParameterValue | None = None
    description: str = Field(min_length=1)
    constraints: str | None = None

    @field_validator("name", "description")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("ParameterSpec name and description must be non-empty")
        return stripped

    @field_validator("unit", "constraints")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _validate_default_consistency(self) -> ParameterSpec:
        if self.required and self.default is not None:
            raise ValueError(
                f"Parameter '{self.name}' cannot be both required and declare a default value"
            )
        if self.default is None:
            return self
        if self.value_type == "bool":
            if not isinstance(self.default, bool):
                raise ValueError(f"Default for bool parameter '{self.name}' must be a bool")
        elif self.value_type == "int":
            if isinstance(self.default, bool) or not isinstance(self.default, int):
                raise ValueError(f"Default for int parameter '{self.name}' must be an int")
        elif self.value_type == "float":
            if isinstance(self.default, bool) or not isinstance(self.default, (int, float)):
                raise ValueError(f"Default for float parameter '{self.name}' must be numeric")
            if not math.isfinite(float(self.default)):
                raise ValueError(f"Default for float parameter '{self.name}' must be finite")
        elif self.value_type == "str" and not isinstance(self.default, str):
            raise ValueError(f"Default for str parameter '{self.name}' must be a str")
        return self


class ApplicabilityRange(_FrozenModel):
    """Declared input-domain applicability bounds for a propagation model.

    Input limits define mathematical or modeling applicability only; they do not
    imply empirical accuracy validation.
    """

    min_frequency_mhz: FiniteFloat | None = Field(default=None, gt=0.0)
    max_frequency_mhz: FiniteFloat | None = Field(default=None, gt=0.0)
    min_distance_m: FiniteFloat | None = Field(default=None, gt=0.0)
    max_distance_m: FiniteFloat | None = Field(default=None, gt=0.0)
    environments: tuple[str, ...] = ("terrestrial_ideal",)
    notes: tuple[str, ...] = ()

    @field_validator("environments")
    @classmethod
    def _validate_environments(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="environments", require_at_least_one=True
        )

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(value, field_name="notes", require_at_least_one=False)

    @model_validator(mode="after")
    def _validate_bounds_order(self) -> ApplicabilityRange:
        if (
            self.min_frequency_mhz is not None
            and self.max_frequency_mhz is not None
            and self.min_frequency_mhz > self.max_frequency_mhz
        ):
            raise ValueError("min_frequency_mhz must be less than or equal to max_frequency_mhz")
        if (
            self.min_distance_m is not None
            and self.max_distance_m is not None
            and self.min_distance_m > self.max_distance_m
        ):
            raise ValueError("min_distance_m must be less than or equal to max_distance_m")
        return self

    def validate_inputs(
        self,
        *,
        model_id: str,
        frequency_mhz: float,
        distance_m: float,
    ) -> None:
        """Raise ``ModelApplicabilityError`` if frequency or distance falls out of bounds."""

        if self.min_frequency_mhz is not None and frequency_mhz < self.min_frequency_mhz:
            raise ModelApplicabilityError(
                model_id,
                f"frequency {frequency_mhz} MHz is below minimum {self.min_frequency_mhz} MHz",
                details={
                    "frequency_mhz": frequency_mhz,
                    "min_frequency_mhz": self.min_frequency_mhz,
                },
            )
        if self.max_frequency_mhz is not None and frequency_mhz > self.max_frequency_mhz:
            raise ModelApplicabilityError(
                model_id,
                f"frequency {frequency_mhz} MHz exceeds maximum {self.max_frequency_mhz} MHz",
                details={
                    "frequency_mhz": frequency_mhz,
                    "max_frequency_mhz": self.max_frequency_mhz,
                },
            )
        if self.min_distance_m is not None and distance_m < self.min_distance_m:
            raise ModelApplicabilityError(
                model_id,
                f"distance {distance_m} m is below minimum {self.min_distance_m} m",
                details={"distance_m": distance_m, "min_distance_m": self.min_distance_m},
            )
        if self.max_distance_m is not None and distance_m > self.max_distance_m:
            raise ModelApplicabilityError(
                model_id,
                f"distance {distance_m} m exceeds maximum {self.max_distance_m} m",
                details={"distance_m": distance_m, "max_distance_m": self.max_distance_m},
            )


class ModelCapabilities(_FrozenModel):
    """Self-describing metadata exposed by every registered ``PropagationModel``."""

    model_id: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=128)
    summary: str = Field(min_length=1)
    category: ModelCategory
    deterministic_default: bool = True
    supports_seeded_stochasticity: bool = False
    supports_terrain: bool = False
    supports_aoa: bool = False
    supports_hf_skywave: bool = False
    is_empirically_calibrated: Literal[False] = False
    parameters: tuple[ParameterSpec, ...] = ()
    applicability: ApplicabilityRange = Field(default_factory=ApplicabilityRange)
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    unsupported_metrics: tuple[UnsupportedMetric, ...] = DEFAULT_UNSUPPORTED_METRICS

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

    @field_validator("version", "display_name", "summary")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Capability text fields must be non-empty")
        return stripped

    @field_validator("assumptions")
    @classmethod
    def _validate_assumptions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="assumptions", require_at_least_one=True
        )

    @field_validator("limitations")
    @classmethod
    def _validate_limitations(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(
            value, field_name="limitations", require_at_least_one=True
        )

    @field_validator("parameters")
    @classmethod
    def _reject_duplicate_parameters(
        cls, value: tuple[ParameterSpec, ...]
    ) -> tuple[ParameterSpec, ...]:
        seen: set[str] = set()
        for spec in value:
            if spec.name in seen:
                raise ValueError(f"Duplicate parameter specification '{spec.name}'")
            seen.add(spec.name)
        return value

    @property
    def reference(self) -> ModelReference:
        """Compact identifier reference embedded in prediction responses."""

        return ModelReference(
            model_id=self.model_id,
            version=self.version,
            display_name=self.display_name,
        )


@runtime_checkable
class PropagationModel(Protocol):
    """Pluggable contract implemented by every SolaraEcho propagation model."""

    @property
    def capabilities(self) -> ModelCapabilities:
        """Immutable capability, parameter, and applicability metadata."""

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        """Validate model-specific inputs and applicability.

        Raises ``ModelValidationError`` for invalid parameters or
        ``ModelApplicabilityError`` for out-of-domain inputs. Returns non-fatal
        advisory warnings when inputs are valid.
        """

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        """Compute path loss in dB for canonical SI/dB ``PropagationPathInput``."""


def validate_path_loss_result(
    model: PropagationModel,
    result: PathLossResult,
) -> PathLossResult:
    """Verify that a model's output satisfies its registered identity and finiteness contract."""

    expected = model.capabilities
    if result.model_id != expected.model_id:
        raise ModelContractError(
            f"Model '{expected.model_id}' returned mismatched model_id '{result.model_id}'",
            details={
                "expected_model_id": expected.model_id,
                "actual_model_id": result.model_id,
            },
        )
    if result.model_version != expected.version:
        raise ModelContractError(
            f"Model '{expected.model_id}' version '{expected.version}' returned "
            f"mismatched model_version '{result.model_version}'",
            details={
                "model_id": expected.model_id,
                "expected_version": expected.version,
                "actual_version": result.model_version,
            },
        )
    if not math.isfinite(result.path_loss_db):
        raise ModelContractError(
            f"Model '{expected.model_id}' returned non-finite path_loss_db",
            details={"model_id": expected.model_id},
        )
    return result
