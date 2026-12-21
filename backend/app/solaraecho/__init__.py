"""SolaraEcho terrestrial propagation intelligence module.

Pure, stateless domain contracts, model protocol, and deterministic registry
following Radio Atlas backend conventions (ADR-001).
"""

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
    "DEFAULT_UNSUPPORTED_METRICS",
    "EmpiricalValidationStatus",
    "GeographicCoordinates",
    "LinkBudgetSummary",
    "ModelParameterValue",
    "ModelReference",
    "PathLossResult",
    "PredictionRequest",
    "PredictionResponse",
    "PropagationPathInput",
    "ProvenanceKind",
    "ReceiverInput",
    "SCHEMA_VERSION",
    "TransmitterInput",
    "UnitSemantics",
    "UnsupportedMetric",
]
