"""Stateless point-to-point terrestrial propagation prediction service (SE-MVP-S08, SE-P2-S02).

Composes the deterministic ``ModelRegistry``, ``TerrainProviderRegistry``, WGS84
geodesic distance utility, optional terrain-profile Fresnel clearance, registered
``PropagationModel`` implementations, contract validation, and explicit RF link
budget into a single versioned ``PredictionResponse``.
"""

from __future__ import annotations

from app.solaraecho.errors import TerrainDataUnavailableError
from app.solaraecho.geodesy import prediction_distance_m
from app.solaraecho.link_budget import calculate_link_budget
from app.solaraecho.models.fspl import FreeSpacePathLossModel
from app.solaraecho.models.log_distance import LogDistancePathLossModel
from app.solaraecho.protocol import ModelCapabilities, validate_path_loss_result
from app.solaraecho.registry import ModelRegistry
from app.solaraecho.schemas import (
    SCHEMA_VERSION,
    FresnelClearance,
    PredictionRequest,
    PredictionResponse,
    PropagationPathInput,
    TerrainProfile,
    UnitSemantics,
    unsupported_metrics_without,
)
from app.solaraecho.terrain import (
    TerrainProviderMetadata,
    TerrainProviderRegistry,
    calculate_fresnel_clearance,
    create_default_terrain_registry,
    validate_profile_distance,
)


def create_default_registry() -> ModelRegistry:
    """Build the default deterministic SolaraEcho model registry."""

    return ModelRegistry(
        (
            FreeSpacePathLossModel(),
            LogDistancePathLossModel(),
        )
    )


def _merge_warnings(*groups: tuple[str, ...]) -> tuple[str, ...]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for warning in group:
            if warning not in seen:
                seen.add(warning)
                merged.append(warning)
    return tuple(merged)


class PredictionService:
    """Shared stateless service for model discovery, terrain clearance, and prediction."""

    def __init__(
        self,
        registry: ModelRegistry | None = None,
        terrain_registry: TerrainProviderRegistry | None = None,
    ) -> None:
        self._registry = registry if registry is not None else create_default_registry()
        self._terrain_registry = (
            terrain_registry if terrain_registry is not None else create_default_terrain_registry()
        )

    @property
    def registry(self) -> ModelRegistry:
        """The backing deterministic ``ModelRegistry``."""

        return self._registry

    @property
    def terrain_registry(self) -> TerrainProviderRegistry:
        """The backing deterministic ``TerrainProviderRegistry``."""

        return self._terrain_registry

    def list_models(self, *, default_only: bool = False) -> tuple[ModelCapabilities, ...]:
        """Return registered model capability metadata in deterministic sorted order."""

        return self._registry.list_capabilities(default_only=default_only)

    def list_terrain_providers(self) -> tuple[TerrainProviderMetadata, ...]:
        """Return registered terrain provider metadata in deterministic sorted order."""

        return self._terrain_registry.list_metadata()

    def get_model_capabilities(
        self,
        model_id: str,
        *,
        version: str | None = None,
    ) -> ModelCapabilities:
        """Return capability metadata for a specific registered model and version."""

        return self._registry.get_capabilities(model_id, version=version)

    def _resolve_terrain_and_clearance(
        self,
        request: PredictionRequest,
        *,
        distance_m: float,
    ) -> tuple[TerrainProfile | None, FresnelClearance | None, tuple[str, ...]]:
        if request.terrain is None:
            return None, None, ()

        terrain_warnings: list[str] = []
        profile: TerrainProfile | None = None
        if request.terrain.profile is not None:
            validate_profile_distance(request.terrain.profile, expected_distance_m=distance_m)
            profile = request.terrain.profile
            k_factor = profile.effective_earth_radius_factor
        else:
            assert request.terrain.provider_id is not None
            provider = self._terrain_registry.resolve(request.terrain.provider_id)
            k_factor = request.terrain.effective_earth_radius_factor
            try:
                profile = provider.sample_profile(
                    request.transmitter.coordinates,
                    request.receiver.coordinates,
                    sample_count=request.terrain.sample_count,
                    effective_earth_radius_factor=k_factor,
                )
            except TerrainDataUnavailableError as exc:
                terrain_warnings.append(
                    f"Terrain elevation data unavailable ({exc.message}); "
                    "terrain_clearance_m remains unsupported for this prediction."
                )
                return None, None, tuple(terrain_warnings)

        tx_height_m = request.transmitter.antenna_height_m
        rx_height_m = request.receiver.antenna_height_m
        if tx_height_m is None or rx_height_m is None:
            missing_sides: list[str] = []
            if tx_height_m is None:
                tx_height_m = 0.0
                missing_sides.append("transmitter")
            if rx_height_m is None:
                rx_height_m = 0.0
                missing_sides.append("receiver")
            terrain_warnings.append(
                f"Optional antenna_height_m was omitted for {' and '.join(missing_sides)}; "
                "assumed 0.0 m above ground for terrain clearance calculation."
            )

        fresnel = calculate_fresnel_clearance(
            profile=profile,
            frequency_hz=request.frequency_hz,
            tx_antenna_height_m=tx_height_m,
            rx_antenna_height_m=rx_height_m,
            effective_earth_radius_factor=k_factor,
        )
        return profile, fresnel, tuple(terrain_warnings)

    def predict(self, request: PredictionRequest) -> PredictionResponse:
        """Resolve model, optional terrain clearance, geodesic distance, path loss, and budget."""

        model = self._registry.resolve(request.model_id, version=request.model_version)
        distance_m = prediction_distance_m(
            request.transmitter.coordinates,
            request.receiver.coordinates,
        )
        terrain_profile, fresnel_clearance, terrain_warnings = self._resolve_terrain_and_clearance(
            request,
            distance_m=distance_m,
        )
        path_input = PropagationPathInput.from_request(
            request,
            distance_m=distance_m,
            terrain_profile=terrain_profile,
            fresnel_clearance=fresnel_clearance,
        )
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
        if fresnel_clearance is not None:
            terrain_clearance_m: float | None = fresnel_clearance.min_clearance_m
            unsupported_metrics = unsupported_metrics_without(
                capabilities.unsupported_metrics,
                supported_names=frozenset({"terrain_clearance_m"}),
            )
        else:
            terrain_clearance_m = None
            unsupported_metrics = capabilities.unsupported_metrics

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
            terrain_clearance_m=terrain_clearance_m,
            fresnel_clearance=fresnel_clearance,
            parameters_used=result.parameters_used,
            units=UnitSemantics(),
            assumptions=result.assumptions,
            warnings=_merge_warnings(result.warnings, terrain_warnings),
            unsupported_metrics=unsupported_metrics,
        )
