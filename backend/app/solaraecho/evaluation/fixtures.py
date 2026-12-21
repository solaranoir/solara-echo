"""Typed loader for independent SolaraEcho analytical fixtures (SE-MVP-S11).

All expected values in ``analytical_fixtures_v0_1.json`` are derived
independently from closed-form mathematical equations (WGS84 arc integrals,
ITU-R P.525, log-distance formula, and RF link budget) and are explicitly
labeled ``synthetic_analytical`` rather than empirical measurements.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from app.solaraecho.schemas import (
    SCHEMA_VERSION,
    FiniteFloat,
    PredictionRequest,
    _FrozenModel,
)

DEFAULT_FIXTURE_PATH = Path(__file__).resolve().parent / "analytical_fixtures_v0_1.json"


class PowerConversionFixture(_FrozenModel):
    """Independent expected-value fixture for watts-to-dBm unit conversion."""

    fixture_id: str = Field(min_length=1)
    power_watts: FiniteFloat = Field(gt=0.0)
    expected_dbm: FiniteFloat
    tolerance_db: FiniteFloat = Field(gt=0.0)
    provenance: str = Field(min_length=1)


class AnalyticalFixtureCase(_FrozenModel):
    """Independent expected-value fixture for end-to-end point-to-point prediction."""

    fixture_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    geographic_group: str = Field(min_length=1)
    provenance: str = Field(min_length=1)
    request: PredictionRequest
    expected_distance_m: FiniteFloat = Field(gt=0.0)
    distance_tolerance_m: FiniteFloat = Field(gt=0.0)
    expected_path_loss_db: FiniteFloat
    path_loss_tolerance_db: FiniteFloat = Field(gt=0.0)
    expected_received_power_dbm: FiniteFloat
    received_power_tolerance_db: FiniteFloat = Field(gt=0.0)


class BoundaryCaseFixture(_FrozenModel):
    """Negative / boundary-case fixture expected to fail predictably."""

    fixture_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    expected_stage: Literal["schema", "service"]
    expected_error_code: str = Field(min_length=1)
    payload: dict[str, Any]


class AnalyticalFixtureSuite(_FrozenModel):
    """Versioned synthetic analytical fixture suite with documented provenance."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    suite_name: str = Field(min_length=1)
    dataset_kind: Literal["synthetic_analytical"] = "synthetic_analytical"
    empirical_accuracy_claimed: Literal[False] = False
    provenance_summary: str = Field(min_length=1)
    power_conversion_fixtures: tuple[PowerConversionFixture, ...]
    prediction_fixtures: tuple[AnalyticalFixtureCase, ...]
    boundary_cases: tuple[BoundaryCaseFixture, ...]


def load_analytical_fixtures(path: Path | None = None) -> AnalyticalFixtureSuite:
    """Load and validate the bundled (or custom) analytical fixture suite."""

    target = path if path is not None else DEFAULT_FIXTURE_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    return AnalyticalFixtureSuite.model_validate(raw)
