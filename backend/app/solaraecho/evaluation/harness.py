"""Reproducible evaluation harness with spatial holdout grouping (SE-MVP-S12).

Evaluates ``PredictionService`` against synthetic analytical fixture suites or
structured sample datasets, computing MAE, RMSE, and signed bias in dB overall,
per model, and per optional geographic group identifier (supporting future Phase 3
spatial holdouts).

Synthetic results are always explicitly labeled and v0.1 reports never claim
empirical propagation accuracy.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Literal

from pydantic import Field

from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.evaluation.fixtures import (
    AnalyticalFixtureSuite,
    load_analytical_fixtures,
)
from app.solaraecho.evaluation.metrics import (
    EvaluationMetricSummary,
    compute_error_metrics,
)
from app.solaraecho.schemas import (
    SCHEMA_VERSION,
    FiniteFloat,
    PredictionRequest,
    _FrozenModel,
)
from app.solaraecho.service import PredictionService

UNGROUPED_LABEL = "ungrouped"
SYNTHETIC_DISCLAIMER = (
    "Evaluation results are computed against synthetic analytical fixtures or "
    "uncalibrated test datasets. Passing metrics verify mathematical implementation "
    "only and do not establish empirical real-world accuracy."
)

DatasetKind = Literal["synthetic_analytical", "calibrated_observation"]
ReportDatasetKind = Literal["synthetic_analytical", "mixed", "empty"]


class EvaluationSample(_FrozenModel):
    """Single evaluation input with optional reference values and spatial group ID."""

    sample_id: str = Field(min_length=1)
    request: PredictionRequest
    reference_path_loss_db: FiniteFloat | None = None
    reference_received_power_dbm: FiniteFloat | None = None
    geographic_group: str | None = Field(
        default=None,
        min_length=1,
        description="Optional geographic region/cluster ID for spatial holdout evaluation.",
    )
    dataset_kind: DatasetKind = "synthetic_analytical"


class SampleEvaluationRecord(_FrozenModel):
    """Per-sample evaluation outcome preserving missing-data and failure reasons."""

    sample_id: str
    model_id: str
    model_version: str | None = None
    geographic_group: str
    status: Literal["evaluated", "missing_reference", "prediction_error"]
    predicted_path_loss_db: FiniteFloat | None = None
    reference_path_loss_db: FiniteFloat | None = None
    path_loss_residual_db: FiniteFloat | None = None
    predicted_received_power_dbm: FiniteFloat | None = None
    reference_received_power_dbm: FiniteFloat | None = None
    received_power_residual_db: FiniteFloat | None = None
    error_code: str | None = None
    error_message: str | None = None


class SpatialGroupMetrics(_FrozenModel):
    """Aggregate path-loss and received-power metrics for one geographic group."""

    geographic_group: str
    path_loss_metrics: EvaluationMetricSummary
    received_power_metrics: EvaluationMetricSummary


class EvaluationReport(_FrozenModel):
    """Versioned, explicitly labeled SolaraEcho evaluation report (v0.1)."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    dataset_name: str = Field(min_length=1)
    dataset_kind: ReportDatasetKind
    empirical_accuracy_claimed: Literal[False] = False
    disclaimer: str = SYNTHETIC_DISCLAIMER
    total_samples: int = Field(ge=0)
    evaluated_samples: int = Field(ge=0)
    missing_reference_samples: int = Field(ge=0)
    failed_samples: int = Field(ge=0)
    overall_path_loss_metrics: EvaluationMetricSummary
    overall_received_power_metrics: EvaluationMetricSummary
    metrics_by_model: dict[str, EvaluationMetricSummary]
    metrics_by_geographic_group: dict[str, SpatialGroupMetrics]
    records: tuple[SampleEvaluationRecord, ...]


def samples_from_analytical_fixtures(
    suite: AnalyticalFixtureSuite | None = None,
) -> tuple[EvaluationSample, ...]:
    """Convert the bundled (or supplied) analytical fixture suite into evaluation samples."""

    resolved = suite if suite is not None else load_analytical_fixtures()
    return tuple(
        EvaluationSample(
            sample_id=case.fixture_id,
            request=case.request,
            reference_path_loss_db=case.expected_path_loss_db,
            reference_received_power_dbm=case.expected_received_power_dbm,
            geographic_group=case.geographic_group,
            dataset_kind="synthetic_analytical",
        )
        for case in resolved.prediction_fixtures
    )


def split_by_geographic_group(
    samples: Sequence[EvaluationSample],
    *,
    holdout_groups: Collection[str],
) -> tuple[list[EvaluationSample], list[EvaluationSample]]:
    """Partition samples into ``(in_region, holdout)`` lists by ``geographic_group``.

    Guarantees zero overlap of named geographic groups between partitions for
    spatial holdout workflows. Samples with ``geographic_group is None`` remain
    in ``in_region`` unless ``"ungrouped"`` is explicitly included in ``holdout_groups``.
    """

    holdout_set = set(holdout_groups)
    in_region: list[EvaluationSample] = []
    holdout: list[EvaluationSample] = []
    for sample in samples:
        group_name = sample.geographic_group or UNGROUPED_LABEL
        if group_name in holdout_set:
            holdout.append(sample)
        else:
            in_region.append(sample)
    return in_region, holdout


def evaluate_dataset(
    service: PredictionService,
    samples: Sequence[EvaluationSample],
    *,
    dataset_name: str,
    include_groups: Collection[str] | None = None,
    exclude_groups: Collection[str] | None = None,
) -> EvaluationReport:
    """Evaluate ``PredictionService`` over ``samples`` with optional geographic filtering."""

    include_set = set(include_groups) if include_groups is not None else None
    exclude_set = set(exclude_groups) if exclude_groups is not None else set()

    filtered: list[EvaluationSample] = []
    for sample in samples:
        group_name = sample.geographic_group or UNGROUPED_LABEL
        if include_set is not None and group_name not in include_set:
            continue
        if group_name in exclude_set:
            continue
        filtered.append(sample)

    records: list[SampleEvaluationRecord] = []
    pl_residuals: list[float] = []
    rx_residuals: list[float] = []
    pl_skipped = 0
    rx_skipped = 0
    evaluated_count = 0
    missing_ref_count = 0
    failed_count = 0

    model_pl_residuals: dict[str, list[float]] = {}
    model_skipped: dict[str, int] = {}
    group_pl_residuals: dict[str, list[float]] = {}
    group_pl_skipped: dict[str, int] = {}
    group_rx_residuals: dict[str, list[float]] = {}
    group_rx_skipped: dict[str, int] = {}

    for sample in filtered:
        group_name = sample.geographic_group or UNGROUPED_LABEL
        model_id = sample.request.model_id
        model_pl_residuals.setdefault(model_id, [])
        model_skipped.setdefault(model_id, 0)
        group_pl_residuals.setdefault(group_name, [])
        group_pl_skipped.setdefault(group_name, 0)
        group_rx_residuals.setdefault(group_name, [])
        group_rx_skipped.setdefault(group_name, 0)

        if sample.reference_path_loss_db is None and sample.reference_received_power_dbm is None:
            missing_ref_count += 1
            pl_skipped += 1
            rx_skipped += 1
            model_skipped[model_id] += 1
            group_pl_skipped[group_name] += 1
            group_rx_skipped[group_name] += 1
            records.append(
                SampleEvaluationRecord(
                    sample_id=sample.sample_id,
                    model_id=model_id,
                    model_version=sample.request.model_version,
                    geographic_group=group_name,
                    status="missing_reference",
                )
            )
            continue

        try:
            prediction = service.predict(sample.request)
        except SolaraEchoError as exc:
            failed_count += 1
            pl_skipped += 1
            rx_skipped += 1
            model_skipped[model_id] += 1
            group_pl_skipped[group_name] += 1
            group_rx_skipped[group_name] += 1
            records.append(
                SampleEvaluationRecord(
                    sample_id=sample.sample_id,
                    model_id=model_id,
                    model_version=sample.request.model_version,
                    geographic_group=group_name,
                    status="prediction_error",
                    reference_path_loss_db=sample.reference_path_loss_db,
                    reference_received_power_dbm=sample.reference_received_power_dbm,
                    error_code=exc.code,
                    error_message=exc.message,
                )
            )
            continue

        evaluated_count += 1
        pl_res: float | None = None
        if sample.reference_path_loss_db is not None:
            pl_res = prediction.path_loss_db - sample.reference_path_loss_db
            pl_residuals.append(pl_res)
            model_pl_residuals[model_id].append(pl_res)
            group_pl_residuals[group_name].append(pl_res)
        else:
            pl_skipped += 1
            model_skipped[model_id] += 1
            group_pl_skipped[group_name] += 1

        rx_res: float | None = None
        if sample.reference_received_power_dbm is not None:
            rx_res = prediction.received_power_dbm - sample.reference_received_power_dbm
            rx_residuals.append(rx_res)
            group_rx_residuals[group_name].append(rx_res)
        else:
            rx_skipped += 1
            group_rx_skipped[group_name] += 1

        records.append(
            SampleEvaluationRecord(
                sample_id=sample.sample_id,
                model_id=prediction.model.model_id,
                model_version=prediction.model.version,
                geographic_group=group_name,
                status="evaluated",
                predicted_path_loss_db=prediction.path_loss_db,
                reference_path_loss_db=sample.reference_path_loss_db,
                path_loss_residual_db=pl_res,
                predicted_received_power_dbm=prediction.received_power_dbm,
                reference_received_power_dbm=sample.reference_received_power_dbm,
                received_power_residual_db=rx_res,
            )
        )

    kinds = {sample.dataset_kind for sample in filtered}
    report_kind: ReportDatasetKind
    if not kinds:
        report_kind = "empty"
    elif kinds == {"synthetic_analytical"}:
        report_kind = "synthetic_analytical"
    else:
        report_kind = "mixed"

    metrics_by_model = {
        model_id: compute_error_metrics(
            model_pl_residuals[model_id],
            skipped_count=model_skipped[model_id],
        )
        for model_id in sorted(model_pl_residuals)
    }

    metrics_by_group = {
        group_name: SpatialGroupMetrics(
            geographic_group=group_name,
            path_loss_metrics=compute_error_metrics(
                group_pl_residuals[group_name],
                skipped_count=group_pl_skipped[group_name],
            ),
            received_power_metrics=compute_error_metrics(
                group_rx_residuals[group_name],
                skipped_count=group_rx_skipped[group_name],
            ),
        )
        for group_name in sorted(group_pl_residuals)
    }

    return EvaluationReport(
        schema_version=SCHEMA_VERSION,
        dataset_name=dataset_name,
        dataset_kind=report_kind,
        empirical_accuracy_claimed=False,
        disclaimer=SYNTHETIC_DISCLAIMER,
        total_samples=len(filtered),
        evaluated_samples=evaluated_count,
        missing_reference_samples=missing_ref_count,
        failed_samples=failed_count,
        overall_path_loss_metrics=compute_error_metrics(pl_residuals, skipped_count=pl_skipped),
        overall_received_power_metrics=compute_error_metrics(
            rx_residuals, skipped_count=rx_skipped
        ),
        metrics_by_model=metrics_by_model,
        metrics_by_geographic_group=metrics_by_group,
        records=tuple(records),
    )


def evaluate_analytical_fixtures(
    service: PredictionService | None = None,
    *,
    include_groups: Collection[str] | None = None,
    exclude_groups: Collection[str] | None = None,
) -> EvaluationReport:
    """Run the evaluation harness over the bundled synthetic analytical fixture suite."""

    suite = load_analytical_fixtures()
    resolved_service = service if service is not None else PredictionService()
    return evaluate_dataset(
        resolved_service,
        samples_from_analytical_fixtures(suite),
        dataset_name=suite.suite_name,
        include_groups=include_groups,
        exclude_groups=exclude_groups,
    )
