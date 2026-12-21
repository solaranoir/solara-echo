"""SolaraEcho analytical fixture suite and evaluation harness (SE-MVP-E04)."""

from app.solaraecho.evaluation.fixtures import (
    DEFAULT_FIXTURE_PATH,
    AnalyticalFixtureCase,
    AnalyticalFixtureSuite,
    BoundaryCaseFixture,
    PowerConversionFixture,
    load_analytical_fixtures,
)
from app.solaraecho.evaluation.harness import (
    SYNTHETIC_DISCLAIMER,
    UNGROUPED_LABEL,
    DatasetKind,
    EvaluationReport,
    EvaluationSample,
    ReportDatasetKind,
    SampleEvaluationRecord,
    SpatialGroupMetrics,
    evaluate_analytical_fixtures,
    evaluate_dataset,
    samples_from_analytical_fixtures,
    split_by_geographic_group,
)
from app.solaraecho.evaluation.metrics import (
    EvaluationMetricSummary,
    compute_error_metrics,
)

__all__ = [
    "AnalyticalFixtureCase",
    "AnalyticalFixtureSuite",
    "BoundaryCaseFixture",
    "DEFAULT_FIXTURE_PATH",
    "DatasetKind",
    "EvaluationMetricSummary",
    "EvaluationReport",
    "EvaluationSample",
    "PowerConversionFixture",
    "ReportDatasetKind",
    "SYNTHETIC_DISCLAIMER",
    "SampleEvaluationRecord",
    "SpatialGroupMetrics",
    "UNGROUPED_LABEL",
    "compute_error_metrics",
    "evaluate_analytical_fixtures",
    "evaluate_dataset",
    "load_analytical_fixtures",
    "samples_from_analytical_fixtures",
    "split_by_geographic_group",
]
