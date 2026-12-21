"""SolaraEcho FastAPI routes (SE-MVP-E03).

Mounted under Radio Atlas's ``/api/v1`` prefix (ADR-001):
- ``GET /api/v1/solaraecho/models`` — model discovery (SE-MVP-S09)
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.solaraecho.protocol import ModelCapabilities
from app.solaraecho.schemas import SCHEMA_VERSION
from app.solaraecho.service import PredictionService

router = APIRouter(prefix="/solaraecho", tags=["solaraecho"])


class ModelDiscoveryResponse(BaseModel):
    """Versioned listing of registered SolaraEcho propagation models and capabilities."""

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


@lru_cache(maxsize=1)
def get_prediction_service() -> PredictionService:
    """Return the shared stateless SolaraEcho ``PredictionService``."""

    return PredictionService()


ServiceDep = Annotated[PredictionService, Depends(get_prediction_service)]


@router.get(
    "/models",
    response_model=ModelDiscoveryResponse,
    summary="List registered SolaraEcho propagation models",
    description=(
        "Returns registered terrestrial propagation models in deterministic sorted order "
        "along with their versions, supported parameters, applicability notes, physical "
        "assumptions, limitations, and explicitly unsupported metrics. Stateless; no "
        "database is required."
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
    """Discover registered propagation models and their capability metadata."""

    return ModelDiscoveryResponse(
        schema_version=SCHEMA_VERSION,
        models=list(service.list_models(default_only=default_only)),
    )
