"""Domain error hierarchy for SolaraEcho (SE-MVP-S03).

All errors carry stable machine-readable ``code`` values and optional structured
``details`` so API routes (SE-MVP-E03) can map them cleanly to Radio Atlas
``APIError`` responses without coupling the domain layer to FastAPI.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class SolaraEchoError(Exception):
    """Base exception for all SolaraEcho domain failures."""

    default_code: str = "solaraecho_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code or self.default_code
        self.message = message
        self.details: dict[str, Any] = dict(details) if details is not None else {}


class ModelRegistryError(SolaraEchoError):
    """Raised when a model registration or registry invariant is violated."""

    default_code = "model_registry_error"


class DuplicateModelError(ModelRegistryError):
    """Raised when registering a ``(model_id, version)`` pair that already exists."""

    default_code = "duplicate_model"

    def __init__(self, model_id: str, version: str) -> None:
        super().__init__(
            f"Propagation model '{model_id}' version '{version}' is already registered",
            details={"model_id": model_id, "version": version},
        )
        self.model_id = model_id
        self.version = version


class UnknownModelError(SolaraEchoError):
    """Raised when a requested model identifier or version is not registered."""

    default_code = "unknown_model"

    def __init__(
        self,
        model_id: str,
        *,
        version: str | None = None,
        available_models: tuple[str, ...] = (),
        available_versions: tuple[str, ...] = (),
    ) -> None:
        if version is None:
            message = f"Unknown propagation model '{model_id}'"
        else:
            message = f"Unknown propagation model '{model_id}' version '{version}'"
        details: dict[str, Any] = {
            "model_id": model_id,
            "available_models": list(available_models),
        }
        if version is not None:
            details["version"] = version
            details["available_versions"] = list(available_versions)
        super().__init__(message, details=details)
        self.model_id = model_id
        self.version = version
        self.available_models = available_models
        self.available_versions = available_versions


class ModelValidationError(SolaraEchoError):
    """Raised when model-specific parameters fail validation."""

    default_code = "invalid_model_parameters"


class ModelApplicabilityError(SolaraEchoError):
    """Raised when inputs fall outside a model's valid applicability domain."""

    default_code = "model_not_applicable"

    def __init__(
        self,
        model_id: str,
        reason: str,
        *,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"model_id": model_id, "reason": reason}
        if details is not None:
            payload.update(details)
        super().__init__(
            f"Model '{model_id}' is not applicable: {reason}",
            details=payload,
        )
        self.model_id = model_id
        self.reason = reason


class ModelContractError(SolaraEchoError):
    """Raised when a propagation model violates its output contract."""

    default_code = "model_contract_violation"


class TerrainError(SolaraEchoError):
    """Base error for terrestrial terrain profile resolution failures."""

    default_code = "terrain_error"


class UnknownTerrainProviderError(TerrainError):
    """Raised when a requested TerrainProvider identifier is not registered."""

    default_code = "unknown_terrain_provider"

    def __init__(
        self,
        provider_id: str,
        *,
        available_providers: tuple[str, ...] = (),
    ) -> None:
        super().__init__(
            f"Unknown terrain provider '{provider_id}'",
            details={
                "provider_id": provider_id,
                "available_providers": list(available_providers),
            },
        )
        self.provider_id = provider_id
        self.available_providers = available_providers


class TerrainDataUnavailableError(TerrainError):
    """Raised when an elevation adapter lacks tile coverage for a requested path."""

    default_code = "terrain_data_unavailable"
