"""Deterministic registry for versioned SolaraEcho propagation models (SE-MVP-S03)."""

from __future__ import annotations

from collections.abc import Iterable

from app.solaraecho.errors import (
    DuplicateModelError,
    ModelRegistryError,
    UnknownModelError,
)
from app.solaraecho.protocol import ModelCapabilities, PropagationModel


class ModelRegistry:
    """In-memory deterministic registry keyed by ``(model_id, version)``.

    Registration order never affects enumeration order: model IDs, versions, and
    capability listings are always returned in deterministic sorted order.
    """

    def __init__(self, models: Iterable[PropagationModel] = ()) -> None:
        self._models: dict[tuple[str, str], PropagationModel] = {}
        self._versions_by_id: dict[str, set[str]] = {}
        self._default_version: dict[str, str] = {}
        for model in models:
            self.register(model)

    def register(
        self,
        model: PropagationModel,
        *,
        set_default: bool = False,
    ) -> None:
        """Register a ``PropagationModel`` under its declared ``(model_id, version)``.

        The first version registered for a ``model_id`` becomes its default unless
        a subsequent registration passes ``set_default=True``.
        """

        if not isinstance(model, PropagationModel):
            raise ModelRegistryError(
                "Registered object does not satisfy the PropagationModel protocol",
                details={"type": type(model).__name__},
            )
        capabilities = model.capabilities
        if not isinstance(capabilities, ModelCapabilities):
            raise ModelRegistryError(
                "PropagationModel.capabilities must return a ModelCapabilities instance",
                details={"type": type(capabilities).__name__},
            )

        key = (capabilities.model_id, capabilities.version)
        if key in self._models:
            raise DuplicateModelError(capabilities.model_id, capabilities.version)

        self._models[key] = model
        self._versions_by_id.setdefault(capabilities.model_id, set()).add(capabilities.version)
        if capabilities.model_id not in self._default_version or set_default:
            self._default_version[capabilities.model_id] = capabilities.version

    def resolve(
        self,
        model_id: str,
        version: str | None = None,
    ) -> PropagationModel:
        """Resolve a registered model by ``model_id`` and optional ``version``.

        Raises ``UnknownModelError`` if the model or requested version does not exist.
        """

        normalized_id = model_id.strip()
        if normalized_id not in self._versions_by_id:
            raise UnknownModelError(
                normalized_id,
                version=version,
                available_models=self.list_model_ids(),
            )

        if version is None:
            resolved_version = self._default_version[normalized_id]
        else:
            resolved_version = version.strip()
            if (normalized_id, resolved_version) not in self._models:
                raise UnknownModelError(
                    normalized_id,
                    version=resolved_version,
                    available_models=self.list_model_ids(),
                    available_versions=self.list_versions(normalized_id),
                )

        return self._models[(normalized_id, resolved_version)]

    def has_model(self, model_id: str, version: str | None = None) -> bool:
        """Return True if ``model_id`` (and optional ``version``) is registered."""

        normalized_id = model_id.strip()
        if version is None:
            return normalized_id in self._versions_by_id
        return (normalized_id, version.strip()) in self._models

    def default_version(self, model_id: str) -> str:
        """Return the active default version registered for ``model_id``."""

        normalized_id = model_id.strip()
        if normalized_id not in self._default_version:
            raise UnknownModelError(
                normalized_id,
                available_models=self.list_model_ids(),
            )
        return self._default_version[normalized_id]

    def list_model_ids(self) -> tuple[str, ...]:
        """Return all registered model identifiers in deterministic sorted order."""

        return tuple(sorted(self._versions_by_id))

    def list_versions(self, model_id: str) -> tuple[str, ...]:
        """Return all registered versions for ``model_id`` in deterministic sorted order."""

        normalized_id = model_id.strip()
        versions = self._versions_by_id.get(normalized_id)
        if versions is None:
            raise UnknownModelError(
                normalized_id,
                available_models=self.list_model_ids(),
            )
        return tuple(sorted(versions))

    def list_capabilities(
        self,
        *,
        default_only: bool = False,
    ) -> tuple[ModelCapabilities, ...]:
        """Return capabilities for registered models sorted by ``(model_id, version)``."""

        if default_only:
            return tuple(
                self._models[(model_id, self._default_version[model_id])].capabilities
                for model_id in self.list_model_ids()
            )
        return tuple(self._models[key].capabilities for key in sorted(self._models))

    def get_capabilities(
        self,
        model_id: str,
        version: str | None = None,
    ) -> ModelCapabilities:
        """Return capability metadata for a specific registered model and version."""

        return self.resolve(model_id, version=version).capabilities

    def __len__(self) -> int:
        return len(self._models)

    def __contains__(self, model_id: object) -> bool:
        if not isinstance(model_id, str):
            return False
        return self.has_model(model_id)
