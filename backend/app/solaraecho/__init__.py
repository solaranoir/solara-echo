"""SolaraEcho terrestrial propagation intelligence module.

Pure, stateless domain contracts, model protocol, and deterministic registry
following Radio Atlas backend conventions (ADR-001).
"""

from app.solaraecho.errors import (
    DuplicateModelError,
    ModelApplicabilityError,
    ModelContractError,
    ModelRegistryError,
    ModelValidationError,
    SolaraEchoError,
    UnknownModelError,
)
from app.solaraecho.protocol import (
    ApplicabilityRange,
    ModelCapabilities,
    ModelCategory,
    ParameterSpec,
    ParameterValueType,
    PropagationModel,
    validate_path_loss_result,
)
from app.solaraecho.registry import ModelRegistry
from app.solaraecho.schemas import (
    DEFAULT_UNSUPPORTED_METRICS,
    SCHEMA_VERSION,
    EmpiricalValidationStatus,
    GeographicCoordinates,
    LinkBudgetSummary,
    ModelParameterValue,
    ModelReference,
    PathLossResult,
    PredictionRequest,
    PredictionResponse,
    PropagationPathInput,
    ProvenanceKind,
    ReceiverInput,
    TransmitterInput,
    UnitSemantics,
    UnsupportedMetric,
)

__all__ = [
    "ApplicabilityRange",
    "DEFAULT_UNSUPPORTED_METRICS",
    "DuplicateModelError",
    "EmpiricalValidationStatus",
    "GeographicCoordinates",
    "LinkBudgetSummary",
    "ModelApplicabilityError",
    "ModelCapabilities",
    "ModelCategory",
    "ModelContractError",
    "ModelParameterValue",
    "ModelReference",
    "ModelRegistry",
    "ModelRegistryError",
    "ModelValidationError",
    "ParameterSpec",
    "ParameterValueType",
    "PathLossResult",
    "PredictionRequest",
    "PredictionResponse",
    "PropagationModel",
    "PropagationPathInput",
    "ProvenanceKind",
    "ReceiverInput",
    "SCHEMA_VERSION",
    "SolaraEchoError",
    "TransmitterInput",
    "UnitSemantics",
    "UnknownModelError",
    "UnsupportedMetric",
    "validate_path_loss_result",
]
