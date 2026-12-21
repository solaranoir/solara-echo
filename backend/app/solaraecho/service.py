"""Stateless point-to-point terrestrial propagation prediction service (SE-MVP-S08).

Composes the deterministic ``ModelRegistry``, WGS84 geodesic distance utility,
registered ``PropagationModel`` implementations, contract validation, and
explicit RF link budget into a single versioned ``PredictionResponse``.
"""

from __future__ import annotations

from app.solaraecho.geodesy import prediction_distance_m
from app.solaraecho.link_budget import calculate_link_budget
from app.solaraecho.models.fspl import FreeSpacePathLossModel
from app.solaraecho.models.log_distance import LogDistancePathLossModel
from app.solaraecho.protocol import ModelCapabilities, validate_path_loss_result
from app.solaraecho.registry import ModelRegistry
from app.solaraecho.schemas import (
    SCHEMA_VERSION,
    PredictionRequest,
    PredictionResponse,
    PropagationPathInput,
    UnitSemantics,
)


def create_default_registry() -> ModelRegistry:
    """Build the default deterministic SolaraEcho v0.1 model registry."""

    return ModelRegistry(
        (
            FreeSpacePathLossModel(),
            LogDistancePathLossModel(),
        )
    )


class PredictionService:
    """Shared stateless service for model discovery and path-loss prediction."""

    def __init__(self, registry: ModelRegistry | None = None) -> None:
        self._registry = registry if registry is not None else create_default_registry()

    @property
    def registry(self) -> ModelRegistry:
        """The backing deterministic ``ModelRegistry``."""

        return self._registry

    def list_models(self, *, default_only: bool = False) -> tuple[ModelCapabilities, ...]:
        """Return registered model capability metadata in deterministic sorted order."""

        return self._registry.list_capabilities(default_only=default_only)

    def get_model_capabilities(
        self,
        model_id: str,
        *,
        version: str | None = None,
    ) -> ModelCapabilities:
        """Return capability metadata for a specific registered model and version."""

        return self._registry.get_capabilities(model_id, version=version)

    def predict(self, request: PredictionRequest) -> PredictionResponse:
        """Resolve model, compute geodesic distance, path loss, and link budget."""

        model = self._registry.resolve(request.model_id, version=request.model_version)
        distance_m = prediction_distance_m(
            request.transmitter.coordinates,
            request.receiver.coordinates,
        )
        path_input = PropagationPathInput.from_request(request, distance_m=distance_m)
        raw_result = model.predict_path_loss(path_input)
        result = validate_path_loss_result(model, raw_result)
        link_budget = calculate_link_budget(
            tx_power_dbm=request.transmitter.power_dbm,
            tx_antenna_gain_dbi=request.transmitter.antenna_gain_dbi,
            rx_antenna_gain_dbi=request.receiver.antenna_gain_dbi,
            path_loss_db=result.path_loss_db,
            additional_losses_db=request.additional_losses_db,
        )

        capabilities = model.capabilities
        return PredictionResponse(
            schema_version=SCHEMA_VERSION,
            provenance=result.provenance,
            empirical_validation_status="unvalidated_analytical_baseline",
            model=capabilities.reference,
            transmitter=request.transmitter,
            receiver=request.receiver,
            frequency_mhz=path_input.frequency_mhz,
            frequency_hz=path_input.frequency_hz,
            distance_km=path_input.distance_km,
            distance_m=path_input.distance_m,
            path_loss_db=result.path_loss_db,
            received_power_dbm=link_budget.received_power_dbm,
            link_budget=link_budget,
            parameters_used=result.parameters_used,
            units=UnitSemantics(),
            assumptions=result.assumptions,
            warnings=result.warnings,
            unsupported_metrics=capabilities.unsupported_metrics,
        )
