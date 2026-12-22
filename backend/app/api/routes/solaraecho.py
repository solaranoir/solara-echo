"""SolaraEcho FastAPI routes (SE-MVP-E03).

Mounted under Radio Atlas's ``/api/v1`` prefix (ADR-001):
- ``GET /api/v1/solaraecho/models`` — model discovery (SE-MVP-S09)
- ``POST /api/v1/solaraecho/predict`` — stateless point-to-point prediction (SE-MVP-S10)
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.errors import APIError, APIErrorResponse, ValidationErrorResponse
from app.solaraecho.errors import (
    ModelApplicabilityError,
    ModelContractError,
    ModelValidationError,
    SolaraEchoError,
    UnknownModelError,
    UnknownTerrainProviderError,
)
from app.solaraecho.protocol import ModelCapabilities
from app.solaraecho.schemas import SCHEMA_VERSION, PredictionRequest, PredictionResponse
from app.solaraecho.service import PredictionService
from app.solaraecho.terrain import TerrainProviderMetadata

router = APIRouter(prefix="/solaraecho", tags=["solaraecho"])


class ModelDiscoveryResponse(BaseModel):
    """Versioned listing of registered SolaraEcho propagation models and terrain providers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["0.1"] = Field(
        default=SCHEMA_VERSION,
        description="Contract schema version.",
    )
    models: list[ModelCapabilities] = Field(
        description=(
            "Registered propagation models in deterministic sorted order, including "
            "supported parameters, versions, applicability ranges, assumptions, and limitations."
        ),
    )
    terrain_providers: list[TerrainProviderMetadata] = Field(
        default_factory=list,
        description=(
            "Registered offline terrestrial terrain-profile providers available for optional "
            "line-of-sight and first Fresnel-zone clearance evaluation."
        ),
    )


@lru_cache(maxsize=1)
def get_prediction_service() -> PredictionService:
    """Return the shared stateless SolaraEcho ``PredictionService``."""

    return PredictionService()


ServiceDep = Annotated[PredictionService, Depends(get_prediction_service)]


def _error_example(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, **extra}}


_PREDICT_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {
        "model": ValidationErrorResponse,
        "description": (
            "Request validation failed (`validation_error`), unknown model or version "
            "(`unknown_model`), unknown terrain provider (`unknown_terrain_provider`), "
            "invalid model parameters or terrain profile (`invalid_model_parameters` / "
            "`invalid_terrain_profile` / `zero_distance`), or inputs outside model applicability "
            "(`model_not_applicable`)."
        ),
        "content": {
            "application/json": {
                "examples": {
                    "validation_error": {
                        "summary": "Schema validation failure",
                        "value": _error_example(
                            "validation_error",
                            "Request validation failed",
                            details=[
                                {
                                    "type": "greater_than",
                                    "loc": ["body", "frequency_mhz"],
                                    "msg": "Input should be greater than 0",
                                }
                            ],
                        ),
                    },
                    "unknown_model": {
                        "summary": "Unregistered model identifier or version",
                        "value": _error_example(
                            "unknown_model",
                            "Unknown propagation model 'itu_p1812'",
                        ),
                    },
                    "unknown_terrain_provider": {
                        "summary": "Unregistered terrain provider identifier",
                        "value": _error_example(
                            "unknown_terrain_provider",
                            "Unknown terrain provider 'srtm_remote'",
                        ),
                    },
                    "invalid_model_parameters": {
                        "summary": "Invalid or missing model-specific parameters",
                        "value": _error_example(
                            "invalid_model_parameters",
                            "Invalid log_distance model parameters: Field required",
                        ),
                    },
                    "model_not_applicable": {
                        "summary": "Inputs outside model applicability domain",
                        "value": _error_example(
                            "model_not_applicable",
                            "Model 'log_distance' is not applicable: distance 50.0 m is below "
                            "reference_distance_m (100.0 m)",
                        ),
                    },
                }
            }
        },
    },
    500: {
        "model": APIErrorResponse,
        "description": "Internal model output contract violation (`model_contract_violation`).",
        "content": {
            "application/json": {
                "example": _error_example(
                    "model_contract_violation",
                    "Model 'fspl' returned mismatched model_id",
                )
            }
        },
    },
}


@router.get(
    "/models",
    response_model=ModelDiscoveryResponse,
    summary="List registered SolaraEcho propagation models and terrain providers",
    description=(
        "Returns registered terrestrial propagation models and offline terrain-profile "
        "providers in deterministic sorted order along with versions, supported parameters, "
        "applicability notes, physical assumptions, limitations, and explicitly unsupported "
        "metrics. Stateless; no database is required."
    ),
)
def list_models(
    service: ServiceDep,
    default_only: Annotated[
        bool,
        Query(
            description=(
                "When true, return only the active default version for each model identifier."
            ),
        ),
    ] = False,
) -> ModelDiscoveryResponse:
    """Discover registered propagation models, terrain providers, and capability metadata."""

    return ModelDiscoveryResponse(
        schema_version=SCHEMA_VERSION,
        models=list(service.list_models(default_only=default_only)),
        terrain_providers=list(service.list_terrain_providers()),
    )


@router.post(
    "/predict",
    response_model=PredictionResponse,
    summary=(
        "Predict terrestrial path loss, theoretical received power, and optional terrain clearance"
    ),
    description=(
        "Computes WGS84 geodesic separation distance, analytical path loss (dB), "
        "theoretical received power (dBm), optional first Fresnel-zone terrain clearance (m), "
        "and terrestrial applicability warnings for a point-to-point link using a registered "
        "propagation model. Stateless; no database is required."
    ),
    responses=_PREDICT_RESPONSES,
)
def predict_propagation(
    request: PredictionRequest,
    service: ServiceDep,
) -> PredictionResponse:
    """Execute a stateless point-to-point propagation prediction."""

    try:
        return service.predict(request)
    except (
        UnknownModelError,
        UnknownTerrainProviderError,
        ModelValidationError,
        ModelApplicabilityError,
    ) as exc:
        raise APIError(422, exc.code, exc.message) from exc
    except (ModelContractError, SolaraEchoError) as exc:
        raise APIError(500, exc.code, exc.message) from exc
