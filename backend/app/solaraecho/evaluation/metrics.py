"""Residual error metrics (MAE, RMSE, signed bias in dB) for SolaraEcho (SE-MVP-S12).

Residual sign convention
------------------------
    residual_db = predicted_db - reference_db

- ``signed_bias_db = mean(residual_db)``: positive values indicate systematic
  over-prediction relative to reference; negative values indicate under-prediction.
- ``mae_db = mean(|residual_db|)``: mean absolute error in dB.
- ``rmse_db = sqrt(mean(residual_db ** 2))``: root mean square error in dB.

Empty / missing-data behavior
-----------------------------
When zero valid finite residuals are supplied, ``compute_error_metrics()`` returns
an ``EvaluationMetricSummary`` with ``sample_count = 0``, ``is_empty = True``, and
``None`` for every metric (never dividing by zero or fabricating ``0.0`` error).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import Field

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.schemas import FiniteFloat, _FrozenModel


class EvaluationMetricSummary(_FrozenModel):
    """Aggregate residual statistics in dB with explicit empty-data semantics."""

    sample_count: int = Field(ge=0, description="Number of finite residuals included.")
    skipped_count: int = Field(
        default=0,
        ge=0,
        description="Number of samples omitted due to missing references or prediction errors.",
    )
    mae_db: FiniteFloat | None = Field(
        default=None,
        ge=0.0,
        description="Mean absolute error in dB, or None when sample_count == 0.",
    )
    rmse_db: FiniteFloat | None = Field(
        default=None,
        ge=0.0,
        description="Root mean square error in dB, or None when sample_count == 0.",
    )
    signed_bias_db: FiniteFloat | None = Field(
        default=None,
        description="Mean signed residual (predicted - reference) in dB, or None when empty.",
    )
    max_abs_error_db: FiniteFloat | None = Field(
        default=None,
        ge=0.0,
        description="Maximum absolute residual in dB, or None when sample_count == 0.",
    )
    is_empty: bool = Field(
        description="True when sample_count == 0 and no aggregate metrics can be computed.",
    )


def compute_error_metrics(
    residuals_db: Sequence[float],
    *,
    skipped_count: int = 0,
) -> EvaluationMetricSummary:
    """Compute MAE, RMSE, signed bias, and max absolute error from dB residuals."""

    if isinstance(skipped_count, bool) or skipped_count < 0:
        raise ModelValidationError(
            "skipped_count must be a non-negative integer",
            details={"skipped_count": skipped_count},
        )

    validated: list[float] = []
    for index, value in enumerate(residuals_db):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ModelValidationError(
                f"Residual at index {index} must be a finite number",
                details={"index": index},
            )
        numeric = float(value)
        if not math.isfinite(numeric):
            raise ModelValidationError(
                f"Residual at index {index} must be finite",
                details={"index": index},
            )
        validated.append(numeric)

    count = len(validated)
    if count == 0:
        return EvaluationMetricSummary(
            sample_count=0,
            skipped_count=skipped_count,
            mae_db=None,
            rmse_db=None,
            signed_bias_db=None,
            max_abs_error_db=None,
            is_empty=True,
        )

    signed_bias = math.fsum(validated) / count
    abs_errors = [abs(item) for item in validated]
    mae = math.fsum(abs_errors) / count
    rmse = math.sqrt(math.fsum(item * item for item in validated) / count)
    max_abs = max(abs_errors)

    return EvaluationMetricSummary(
        sample_count=count,
        skipped_count=skipped_count,
        mae_db=mae,
        rmse_db=rmse,
        signed_bias_db=signed_bias,
        max_abs_error_db=max_abs,
        is_empty=False,
    )
