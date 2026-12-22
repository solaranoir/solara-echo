"""Reproducible Phase 3 empirical baseline benchmark and readiness checkpoint (SE-P3-S07).

Benchmarks v0.1 and Phase 2 physics baselines (``fspl``, terrain-checked
``fspl``, and parameterized ``log_distance`` baselines) against a versioned
calibrated observation snapshot on geographic spatial holdouts, computes
per-slice metrics, measurement uncertainty summaries, environment-specific
target proposals, and executes the End Phase 3 readiness checkpoint:

    "Are measurements sufficiently calibrated and geographically diverse for
    ML? If not, prioritize collection."
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from app.solaraecho.data.schemas import CalibratedObservation
from app.solaraecho.data.versioning import load_dataset_snapshot
from app.solaraecho.evaluation.field import (
    CalibratedFieldEvaluationReport,
    FieldModelSpec,
    SpatialHoldoutConfig,
    SpatialHoldoutSplit,
    build_spatial_holdout_split,
    classify_frequency_band,
    evaluate_calibrated_observations,
)
from app.solaraecho.features.pipeline import FeatureTableManifest, load_feature_table_snapshot
from app.solaraecho.schemas import SCHEMA_VERSION, FiniteFloat, StrictInt, _FrozenModel
from app.solaraecho.service import PredictionService

DEFAULT_REFERENCE_CAMPAIGN_PATH = Path(__file__).resolve().parent / "phase3_reference_campaign.json"
_SYNTHETIC_SOURCE_MARKERS = ("reference_fixture", "synthetic", "fixture")


class Phase3ReadinessCriteria(_FrozenModel):
    """Explicit readiness criteria for the End Phase 3 decision checkpoint."""

    min_geographic_groups: StrictInt = Field(default=4, ge=2)
    min_holdout_samples: StrictInt = Field(default=20, ge=1)
    min_environments: StrictInt = Field(default=2, ge=1)
    min_frequency_bands: StrictInt = Field(default=2, ge=1)
    min_receiver_devices: StrictInt = Field(default=2, ge=1)
    min_uncertainty_documented_fraction: FiniteFloat = Field(default=0.9, ge=0.0, le=1.0)
    require_real_field_campaign: bool = True


class EnvironmentTargetProposal(_FrozenModel):
    """Data-driven environment-specific accuracy target proposal."""

    environment: str = Field(min_length=1)
    holdout_sample_count: StrictInt = Field(ge=1)
    best_baseline_spec_id: str = Field(min_length=1)
    best_baseline_mae_db: FiniteFloat = Field(ge=0.0)
    best_baseline_rmse_db: FiniteFloat = Field(ge=0.0)
    mean_calibration_uncertainty_db: FiniteFloat | None = Field(default=None, ge=0.0)
    proposed_target_mae_db: FiniteFloat = Field(gt=0.0)
    target_status: Literal["provisional_reference_fixture", "field_derived_proposal"]
    rationale: str = Field(min_length=1)


class Phase3CheckpointAssessment(_FrozenModel):
    """Structured End Phase 3 go/no-go readiness assessment for owner review."""

    decision: Literal["ready_for_ml", "collect_more_field_data"]
    pipeline_verified: bool
    real_field_data_verified: bool
    geographic_group_count: StrictInt = Field(ge=0)
    holdout_sample_count: StrictInt = Field(ge=0)
    environment_count: StrictInt = Field(ge=0)
    frequency_band_count: StrictInt = Field(ge=0)
    receiver_device_count: StrictInt = Field(ge=0)
    uncertainty_documented_fraction: FiniteFloat = Field(ge=0.0, le=1.0)
    collection_gaps: tuple[str, ...]
    recommendation: str = Field(min_length=1)
    owner_approval_required: Literal[True] = True


class BaselineBenchmarkReport(_FrozenModel):
    """Reproducible Phase 3 physics-baseline benchmark and readiness checkpoint report."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    dataset_id: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    dataset_content_sha256: str = Field(min_length=64, max_length=64)
    feature_pipeline_version: str | None = None
    feature_table_version: str | None = None
    split_summary: SpatialHoldoutSplit
    model_reports: tuple[CalibratedFieldEvaluationReport, ...]
    environment_target_proposals: tuple[EnvironmentTargetProposal, ...]
    checkpoint_assessment: Phase3CheckpointAssessment
    reproduction_command: str = Field(min_length=1)
    empirical_accuracy_claimed: bool

    @model_validator(mode="after")
    def _enforce_no_false_empirical_claim(self) -> BaselineBenchmarkReport:
        if not self.checkpoint_assessment.real_field_data_verified and (
            self.empirical_accuracy_claimed
        ):
            raise ValueError(
                "empirical_accuracy_claimed must be False unless real calibrated field data "
                "is verified"
            )
        return self


def default_phase3_baseline_specs() -> tuple[FieldModelSpec, ...]:
    """Return standard v0.1 and Phase 2 physics baselines for Phase 3 benchmarking."""

    return (
        FieldModelSpec(spec_id="fspl_baseline", model_id="fspl"),
        FieldModelSpec(
            spec_id="fspl_terrain_checked",
            model_id="fspl",
            terrain_provider_id="fixture_flat_earth",
            terrain_sample_count=33,
        ),
        FieldModelSpec(
            spec_id="log_distance_n2_5",
            model_id="log_distance",
            model_parameters={
                "reference_distance_m": 100.0,
                "reference_loss_db": 60.0,
                "path_loss_exponent": 2.5,
            },
        ),
        FieldModelSpec(
            spec_id="log_distance_n3_0",
            model_id="log_distance",
            model_parameters={
                "reference_distance_m": 100.0,
                "reference_loss_db": 60.0,
                "path_loss_exponent": 3.0,
            },
        ),
    )


def _is_real_field_campaign(observations: Sequence[CalibratedObservation]) -> bool:
    if not observations:
        return False
    for obs in observations:
        src = obs.provenance.source_system.lower()
        campaign = obs.provenance.campaign_id.lower()
        if any(marker in src or marker in campaign for marker in _SYNTHETIC_SOURCE_MARKERS):
            return False
    return True


def assess_phase3_readiness(
    *,
    observations: Sequence[CalibratedObservation],
    split_summary: SpatialHoldoutSplit,
    criteria: Phase3ReadinessCriteria | None = None,
) -> Phase3CheckpointAssessment:
    """Evaluate End Phase 3 checkpoint criteria and identify concrete collection gaps."""

    eff = criteria if criteria is not None else Phase3ReadinessCriteria()
    geo_groups = {obs.provenance.geographic_group for obs in observations}
    envs = {obs.environment for obs in observations}
    bands = {classify_frequency_band(obs.frequency_mhz) for obs in observations}
    devices = {obs.receiver_device.device_id for obs in observations}
    unc_documented = sum(
        1 for obs in observations if obs.receiver_device.calibration_uncertainty_db is not None
    )
    unc_fraction = unc_documented / len(observations) if observations else 0.0
    holdout_count = len(split_summary.holdout_ids)
    real_field = _is_real_field_campaign(observations)

    gaps: list[str] = []
    if eff.require_real_field_campaign and not real_field:
        gaps.append(
            "Dataset is a synthetic/reference fixture rather than real calibrated field "
            "measurements; ingest real field campaigns before empirical accuracy claims or ML."
        )
    if len(geo_groups) < eff.min_geographic_groups:
        gaps.append(
            f"Geographic diversity below target ({len(geo_groups)} < {eff.min_geographic_groups} "
            "distinct geographic_group regions)."
        )
    if holdout_count < eff.min_holdout_samples:
        gaps.append(
            f"Held-out sample count below target ({holdout_count} < {eff.min_holdout_samples} "
            "geographically held-out observations)."
        )
    if len(envs) < eff.min_environments:
        gaps.append(
            f"Environment diversity below target ({len(envs)} < {eff.min_environments} "
            "terrestrial environment classes)."
        )
    if len(bands) < eff.min_frequency_bands:
        gaps.append(
            f"Frequency-band diversity below target ({len(bands)} < {eff.min_frequency_bands} "
            "radio frequency bands)."
        )
    if len(devices) < eff.min_receiver_devices:
        gaps.append(
            f"Receiver hardware diversity below target ({len(devices)} < "
            f"{eff.min_receiver_devices} calibrated receiver devices)."
        )
    if unc_fraction < eff.min_uncertainty_documented_fraction:
        gaps.append(
            f"Calibration uncertainty documentation ({unc_fraction:.1%}) below target "
            f"({eff.min_uncertainty_documented_fraction:.0%})."
        )

    if not gaps:
        decision: Literal["ready_for_ml", "collect_more_field_data"] = "ready_for_ml"
        recommendation = (
            "Calibrated field dataset satisfies geographic, environment, frequency-band, device, "
            "and uncertainty readiness criteria for downstream modeling and ML evaluation "
            "(subject to owner approval)."
        )
    else:
        decision = "collect_more_field_data"
        recommendation = (
            "Phase 3 data pipeline, spatial-holdout harness, and baseline reporting are verified, "
            "but field collection gaps remain before Phase 5 ML training. Prioritize collecting "
            "calibrated field observations addressing the listed gaps; Phase 4 physics/ITU-R "
            "modeling may proceed in parallel with owner approval."
        )

    return Phase3CheckpointAssessment(
        decision=decision,
        pipeline_verified=True,
        real_field_data_verified=real_field,
        geographic_group_count=len(geo_groups),
        holdout_sample_count=holdout_count,
        environment_count=len(envs),
        frequency_band_count=len(bands),
        receiver_device_count=len(devices),
        uncertainty_documented_fraction=unc_fraction,
        collection_gaps=tuple(gaps),
        recommendation=recommendation,
    )


def _propose_environment_targets(
    model_reports: Sequence[CalibratedFieldEvaluationReport],
    *,
    real_field_data_verified: bool,
) -> tuple[EnvironmentTargetProposal, ...]:
    envs = sorted({env for report in model_reports for env in report.metrics_by_environment})
    proposals: list[EnvironmentTargetProposal] = []
    status: Literal["provisional_reference_fixture", "field_derived_proposal"] = (
        "field_derived_proposal" if real_field_data_verified else "provisional_reference_fixture"
    )

    for env in envs:
        candidates: list[tuple[float, str, float, int, float | None]] = []
        for report in model_reports:
            slice_metric = report.metrics_by_environment.get(env)
            if (
                slice_metric is None
                or slice_metric.path_loss_metrics.is_empty
                or slice_metric.path_loss_metrics.mae_db is None
                or slice_metric.path_loss_metrics.rmse_db is None
            ):
                continue
            candidates.append(
                (
                    slice_metric.path_loss_metrics.mae_db,
                    report.spec_id,
                    slice_metric.path_loss_metrics.rmse_db,
                    slice_metric.path_loss_metrics.sample_count,
                    slice_metric.mean_calibration_uncertainty_db,
                )
            )
        if not candidates:
            continue
        candidates.sort(key=lambda item: (item[0], item[1]))
        best_mae, best_spec, best_rmse, count, mean_unc = candidates[0]
        floor_db = max(2.0, 2.0 * mean_unc) if mean_unc is not None else 2.0
        proposed = round(max(floor_db, 0.75 * best_mae) * 2.0) / 2.0
        proposals.append(
            EnvironmentTargetProposal(
                environment=env,
                holdout_sample_count=count,
                best_baseline_spec_id=best_spec,
                best_baseline_mae_db=best_mae,
                best_baseline_rmse_db=best_rmse,
                mean_calibration_uncertainty_db=mean_unc,
                proposed_target_mae_db=proposed,
                target_status=status,
                rationale=(
                    f"Set at max(2x calibration uncertainty={floor_db:.1f} dB, 75% of best "
                    f"physics baseline '{best_spec}' MAE={best_mae:.2f} dB) for '{env}'."
                ),
            )
        )
    return tuple(proposals)


def run_baseline_benchmark(
    *,
    dataset_snapshot_dir: Path,
    feature_snapshot_dir: Path | None = None,
    model_specs: Sequence[FieldModelSpec] | None = None,
    split_config: SpatialHoldoutConfig | None = None,
    criteria: Phase3ReadinessCriteria | None = None,
    service: PredictionService | None = None,
    reproduction_command: str | None = None,
) -> BaselineBenchmarkReport:
    """Run all physics baselines on spatial holdouts and produce the Phase 3 report."""

    dataset_manifest, observations = load_dataset_snapshot(dataset_snapshot_dir)
    feature_manifest: FeatureTableManifest | None = None
    if feature_snapshot_dir is not None:
        feature_manifest, _ = load_feature_table_snapshot(feature_snapshot_dir)

    resolved_service = service if service is not None else PredictionService()
    resolved_specs = (
        tuple(model_specs) if model_specs is not None else default_phase3_baseline_specs()
    )
    eff_split_config = split_config if split_config is not None else SpatialHoldoutConfig()
    split_summary = build_spatial_holdout_split(observations, config=eff_split_config)

    reports = tuple(
        evaluate_calibrated_observations(
            service=resolved_service,
            dataset_manifest=dataset_manifest,
            observations=observations,
            model_spec=spec,
            split_config=eff_split_config,
            partition="holdout",
            feature_manifest=feature_manifest,
        )
        for spec in resolved_specs
    )

    assessment = assess_phase3_readiness(
        observations=observations,
        split_summary=split_summary,
        criteria=criteria,
    )
    proposals = _propose_environment_targets(
        reports,
        real_field_data_verified=assessment.real_field_data_verified,
    )
    repro_cmd = (
        reproduction_command
        if reproduction_command is not None
        else (
            "python -m app.solaraecho.evaluation.cli benchmark "
            f"--dataset-dir {dataset_snapshot_dir}"
        )
    )
    return BaselineBenchmarkReport(
        dataset_id=dataset_manifest.dataset_id,
        dataset_version=dataset_manifest.dataset_version,
        dataset_content_sha256=dataset_manifest.content_sha256,
        feature_pipeline_version=(
            feature_manifest.feature_pipeline_version if feature_manifest is not None else None
        ),
        feature_table_version=(
            feature_manifest.feature_table_version if feature_manifest is not None else None
        ),
        split_summary=split_summary,
        model_reports=reports,
        environment_target_proposals=proposals,
        checkpoint_assessment=assessment,
        reproduction_command=repro_cmd,
        empirical_accuracy_claimed=False,
    )


def _fmt_metric(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def render_baseline_report_markdown(report: BaselineBenchmarkReport) -> str:
    """Render a deterministic Markdown summary of a ``BaselineBenchmarkReport``."""

    assess = report.checkpoint_assessment
    lines: list[str] = [
        "# SolaraEcho — Phase 3 Baseline Evaluation & Readiness Report",
        "",
        f"- **Dataset Version:** `{report.dataset_version}`",
        f"- **Dataset Content SHA-256:** `{report.dataset_content_sha256}`",
        f"- **Feature Pipeline Version:** `{report.feature_pipeline_version or 'not_attached'}`",
        f"- **Holdout Groups:** `{', '.join(report.split_summary.holdout_groups)}` "
        f"(buffer `{report.split_summary.config.buffer_distance_m:g} m`, "
        f"zero group leakage verified: `{report.split_summary.zero_group_leakage_verified}`)",
        f"- **Real Field Data Verified:** `{assess.real_field_data_verified}`",
        f"- **Empirical Accuracy Claimed:** `{report.empirical_accuracy_claimed}`",
        f"- **End Phase 3 Decision:** `{assess.decision}` (owner approval required)",
        "",
        "## 1. Physics Baseline Comparison (Geographic Holdout)",
        "",
        (
            "| Spec ID | Model | Version | Holdout N | MAE (dB) | RMSE (dB) "
            "| Bias (dB) | Terrain Checked |"
        ),
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in report.model_reports:
        m = item.overall_path_loss_metrics
        terrain_flag = item.lineage.terrain_provider_id or "none"
        lines.append(
            f"| `{item.spec_id}` | `{item.lineage.model_id}` | `{item.lineage.model_version}` | "
            f"{m.sample_count} | {_fmt_metric(m.mae_db)} | {_fmt_metric(m.rmse_db)} | "
            f"{_fmt_metric(m.signed_bias_db)} | `{terrain_flag}` |"
        )

    lines.extend(
        [
            "",
            "## 2. Proposed Environment-Specific Targets",
            "",
            (
                "| Environment | Holdout N | Best Baseline | Baseline MAE (dB) "
                "| Mean Cal Unc (dB) | Proposed Target MAE (dB) | Status |"
            ),
            "| --- | ---: | --- | ---: | ---: | ---: | --- |",
        ]
    )
    for prop in report.environment_target_proposals:
        lines.append(
            f"| `{prop.environment}` | {prop.holdout_sample_count} | "
            f"`{prop.best_baseline_spec_id}` | {prop.best_baseline_mae_db:.2f} | "
            f"{_fmt_metric(prop.mean_calibration_uncertainty_db)} | "
            f"{prop.proposed_target_mae_db:.1f} | `{prop.target_status}` |"
        )

    lines.extend(
        [
            "",
            "## 3. End Phase 3 Readiness Checkpoint",
            "",
            f"- **Geographic Groups:** {assess.geographic_group_count}",
            f"- **Holdout Observations:** {assess.holdout_sample_count}",
            f"- **Environments:** {assess.environment_count}",
            f"- **Frequency Bands:** {assess.frequency_band_count}",
            f"- **Calibrated Receiver Devices:** {assess.receiver_device_count}",
            f"- **Uncertainty Documented:** {assess.uncertainty_documented_fraction:.1%}",
            "",
            f"**Recommendation:** {assess.recommendation}",
            "",
        ]
    )
    if assess.collection_gaps:
        lines.append("### Documented Collection Gaps")
        lines.append("")
        for gap in assess.collection_gaps:
            lines.append(f"- {gap}")
        lines.append("")

    lines.extend(
        [
            "## 4. Reproducible Command",
            "",
            "```bash",
            report.reproduction_command,
            "```",
            "",
        ]
    )
    return "\n".join(lines)
