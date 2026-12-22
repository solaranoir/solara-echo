"""Calibrated field dataset evaluation with geographic spatial holdouts (SE-P3-S06).

Extends the SolaraEcho evaluation harness to consume immutable versioned
calibrated observation snapshots (``dataset_kind = 'calibrated_field'``) and
optional versioned feature tables, enforcing:
- Geographic-group spatial holdout splits with optional WGS84 physical buffer
  isolation (zero group or buffer leakage).
- Stratified MAE, RMSE, and signed bias (dB) breakdowns by frequency band,
  environment, geographic group, and receiver device.
- Full evaluation lineage persistence (model version, dataset version & SHA-256,
  feature pipeline version & SHA-256, terrain provider, and split config).
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from app.solaraecho.data.schemas import CalibratedObservation, DatasetManifest
from app.solaraecho.data.versioning import load_dataset_snapshot
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.evaluation.metrics import EvaluationMetricSummary, compute_error_metrics
from app.solaraecho.features.pipeline import FeatureTableManifest, load_feature_table_snapshot
from app.solaraecho.geodesy import geodesic_distance_m
from app.solaraecho.schemas import (
    SCHEMA_VERSION,
    FiniteFloat,
    ModelParameterValue,
    PredictionRequest,
    ReceiverInput,
    StrictInt,
    TerrainProfileConfig,
    TransmitterInput,
    _FrozenModel,
)
from app.solaraecho.service import PredictionService

EvaluationPartition = Literal["holdout", "in_region", "all"]


def classify_frequency_band(frequency_mhz: float) -> str:
    """Classify carrier frequency (MHz) into standard ITU radio bands."""

    if frequency_mhz < 30.0:
        return "HF (<30 MHz)"
    if frequency_mhz < 300.0:
        return "VHF (30-300 MHz)"
    if frequency_mhz < 3_000.0:
        return "UHF (300-3000 MHz)"
    if frequency_mhz < 30_000.0:
        return "SHF (3-30 GHz)"
    return "EHF (>=30 GHz)"


class SpatialHoldoutConfig(_FrozenModel):
    """Configuration for geographic-group spatial holdouts and buffer isolation."""

    split_name: str = Field(default="geographic_holdout_v1", min_length=1, max_length=128)
    holdout_groups: tuple[str, ...] = Field(
        default=(),
        description=(
            "Explicit geographic_group identifiers assigned to holdout. When empty, "
            "groups are partitioned deterministically using holdout_fraction and split_seed."
        ),
    )
    holdout_fraction: FiniteFloat = Field(
        default=0.25,
        gt=0.0,
        lt=1.0,
        description="Fraction of sorted unique geographic groups held out when holdout_groups=().",
    )
    buffer_distance_m: FiniteFloat = Field(
        default=0.0,
        ge=0.0,
        description=(
            "Spatial exclusion buffer in meters around holdout TX/RX endpoints; non-holdout "
            "observations within this WGS84 distance of any holdout point are isolated."
        ),
    )
    split_seed: StrictInt = Field(
        default=2026,
        description="Deterministic seed used when selecting holdout groups automatically.",
    )


class SpatialHoldoutSplit(_FrozenModel):
    """Verified leak-free spatial holdout partition over calibrated observations."""

    config: SpatialHoldoutConfig
    in_region_ids: tuple[str, ...]
    holdout_ids: tuple[str, ...]
    buffer_excluded_ids: tuple[str, ...]
    in_region_groups: tuple[str, ...]
    holdout_groups: tuple[str, ...]
    zero_group_leakage_verified: Literal[True] = True

    @model_validator(mode="after")
    def _verify_disjoint_partitions(self) -> SpatialHoldoutSplit:
        if not set(self.in_region_groups).isdisjoint(set(self.holdout_groups)):
            raise ValueError("Geographic group leakage detected between in_region and holdout")
        in_set = set(self.in_region_ids)
        hold_set = set(self.holdout_ids)
        buf_set = set(self.buffer_excluded_ids)
        if not (
            in_set.isdisjoint(hold_set)
            and in_set.isdisjoint(buf_set)
            and hold_set.isdisjoint(buf_set)
        ):
            raise ValueError("Observation IDs must be strictly disjoint across split partitions")
        return self


def build_spatial_holdout_split(
    observations: Sequence[CalibratedObservation],
    config: SpatialHoldoutConfig | None = None,
) -> SpatialHoldoutSplit:
    """Partition observations into ``in_region``, ``holdout``, and ``buffer_excluded``."""

    eff_config = config if config is not None else SpatialHoldoutConfig()
    ordered = sorted(observations, key=lambda item: (item.observed_at_utc, item.observation_id))
    all_groups = sorted({obs.provenance.geographic_group for obs in ordered})

    if eff_config.holdout_groups:
        holdout_group_set = set(eff_config.holdout_groups)
    elif len(all_groups) <= 1:
        holdout_group_set = set(all_groups)
    else:
        rng = random.Random(eff_config.split_seed)
        shuffled = list(all_groups)
        rng.shuffle(shuffled)
        holdout_count = max(
            1, min(len(all_groups) - 1, round(len(all_groups) * eff_config.holdout_fraction))
        )
        holdout_group_set = set(shuffled[:holdout_count])

    holdout_obs = [obs for obs in ordered if obs.provenance.geographic_group in holdout_group_set]
    candidate_in_region = [
        obs for obs in ordered if obs.provenance.geographic_group not in holdout_group_set
    ]

    in_region_obs: list[CalibratedObservation] = []
    buffer_excluded_obs: list[CalibratedObservation] = []

    if eff_config.buffer_distance_m > 0.0 and holdout_obs:
        holdout_points = [
            coord for obs in holdout_obs for coord in (obs.tx_coordinates, obs.rx_coordinates)
        ]
        for obs in candidate_in_region:
            too_close = False
            for pt in (obs.tx_coordinates, obs.rx_coordinates):
                for hold_pt in holdout_points:
                    if geodesic_distance_m(pt, hold_pt) < eff_config.buffer_distance_m:
                        too_close = True
                        break
                if too_close:
                    break
            if too_close:
                buffer_excluded_obs.append(obs)
            else:
                in_region_obs.append(obs)
    else:
        in_region_obs = candidate_in_region

    return SpatialHoldoutSplit(
        config=eff_config,
        in_region_ids=tuple(obs.observation_id for obs in in_region_obs),
        holdout_ids=tuple(obs.observation_id for obs in holdout_obs),
        buffer_excluded_ids=tuple(obs.observation_id for obs in buffer_excluded_obs),
        in_region_groups=tuple(sorted({obs.provenance.geographic_group for obs in in_region_obs})),
        holdout_groups=tuple(sorted({obs.provenance.geographic_group for obs in holdout_obs})),
    )


class FieldModelSpec(_FrozenModel):
    """Model and optional terrain-provider configuration to evaluate on field observations."""

    spec_id: str = Field(min_length=1, max_length=64)
    model_id: str = Field(min_length=1, max_length=64)
    model_version: str | None = Field(default=None, min_length=1, max_length=64)
    model_parameters: dict[str, ModelParameterValue] = Field(default_factory=dict)
    terrain_provider_id: str | None = Field(default=None, min_length=1, max_length=64)
    terrain_sample_count: StrictInt = Field(default=33, ge=2, le=2049)


class EvaluationLineage(_FrozenModel):
    """Persisted version lineage for a calibrated field evaluation run."""

    model_id: str
    model_version: str
    dataset_id: str
    dataset_version: str
    dataset_content_sha256: str
    feature_pipeline_version: str | None = None
    feature_table_version: str | None = None
    feature_table_sha256: str | None = None
    terrain_provider_id: str | None = None
    split_config: dict[str, Any]


class StratifiedSliceMetrics(_FrozenModel):
    """Path-loss, received-power, and calibration uncertainty summary for one slice."""

    slice_key: str
    path_loss_metrics: EvaluationMetricSummary
    received_power_metrics: EvaluationMetricSummary
    mean_calibration_uncertainty_db: FiniteFloat | None = Field(default=None, ge=0.0)


class FieldSampleEvaluationRecord(_FrozenModel):
    """Per-observation calibrated field evaluation record."""

    observation_id: str
    model_id: str
    model_version: str | None = None
    partition: Literal["holdout", "in_region"]
    geographic_group: str
    environment: str
    frequency_band: str
    receiver_device_id: str
    status: Literal["evaluated", "prediction_error"]
    predicted_path_loss_db: FiniteFloat | None = None
    observed_path_loss_db: FiniteFloat
    path_loss_residual_db: FiniteFloat | None = None
    predicted_received_power_dbm: FiniteFloat | None = None
    observed_received_power_dbm: FiniteFloat
    received_power_residual_db: FiniteFloat | None = None
    terrain_clearance_m: FiniteFloat | None = None
    clearance_status: str | None = None
    warning_count: StrictInt = 0
    error_code: str | None = None
    error_message: str | None = None


class CalibratedFieldEvaluationReport(_FrozenModel):
    """Versioned, stratified evaluation report for calibrated field observations."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    dataset_kind: Literal["calibrated_field"] = "calibrated_field"
    partition_evaluated: EvaluationPartition
    spec_id: str
    lineage: EvaluationLineage
    split_summary: SpatialHoldoutSplit
    total_samples: StrictInt = Field(ge=0)
    evaluated_samples: StrictInt = Field(ge=0)
    failed_samples: StrictInt = Field(ge=0)
    overall_path_loss_metrics: EvaluationMetricSummary
    overall_received_power_metrics: EvaluationMetricSummary
    mean_calibration_uncertainty_db: FiniteFloat | None = Field(default=None, ge=0.0)
    metrics_by_frequency_band: dict[str, StratifiedSliceMetrics]
    metrics_by_environment: dict[str, StratifiedSliceMetrics]
    metrics_by_geographic_group: dict[str, StratifiedSliceMetrics]
    metrics_by_device: dict[str, StratifiedSliceMetrics]
    terrain_clearance_summary: dict[str, StrictInt]
    records: tuple[FieldSampleEvaluationRecord, ...]


def _observation_to_request(
    obs: CalibratedObservation,
    spec: FieldModelSpec,
) -> PredictionRequest:
    terrain_cfg = (
        TerrainProfileConfig(
            provider_id=spec.terrain_provider_id,
            sample_count=spec.terrain_sample_count,
        )
        if spec.terrain_provider_id is not None
        else None
    )
    return PredictionRequest(
        model_id=spec.model_id,
        model_version=spec.model_version,
        transmitter=TransmitterInput(
            coordinates=obs.tx_coordinates,
            power_dbm=obs.tx_power_dbm,
            antenna_gain_dbi=obs.tx_antenna.gain_dbi,
            antenna_height_m=obs.tx_antenna.height_agl_m,
        ),
        receiver=ReceiverInput(
            coordinates=obs.rx_coordinates,
            antenna_gain_dbi=obs.rx_antenna.gain_dbi,
            antenna_height_m=obs.rx_antenna.height_agl_m,
        ),
        frequency_mhz=obs.frequency_mhz,
        additional_losses_db=obs.total_system_losses_db,
        model_parameters=dict(spec.model_parameters),
        terrain=terrain_cfg,
    )


def _compute_slice_dict(
    bucket_pl: dict[str, list[float]],
    bucket_rx: dict[str, list[float]],
    bucket_skipped: dict[str, int],
    bucket_unc: dict[str, list[float]],
) -> dict[str, StratifiedSliceMetrics]:
    result: dict[str, StratifiedSliceMetrics] = {}
    for key in sorted(bucket_pl):
        unc_vals = bucket_unc[key]
        mean_unc = math.fsum(unc_vals) / len(unc_vals) if unc_vals else None
        result[key] = StratifiedSliceMetrics(
            slice_key=key,
            path_loss_metrics=compute_error_metrics(
                bucket_pl[key], skipped_count=bucket_skipped[key]
            ),
            received_power_metrics=compute_error_metrics(
                bucket_rx[key], skipped_count=bucket_skipped[key]
            ),
            mean_calibration_uncertainty_db=mean_unc,
        )
    return result


def evaluate_calibrated_observations(
    *,
    service: PredictionService,
    dataset_manifest: DatasetManifest,
    observations: Sequence[CalibratedObservation],
    model_spec: FieldModelSpec,
    split_config: SpatialHoldoutConfig | None = None,
    partition: EvaluationPartition = "holdout",
    feature_manifest: FeatureTableManifest | None = None,
) -> CalibratedFieldEvaluationReport:
    """Evaluate a model specification against calibrated field observations on spatial splits."""

    if (
        feature_manifest is not None
        and feature_manifest.dataset_version != dataset_manifest.dataset_version
    ):
        raise SolaraEchoError(
            f"Feature table dataset_version '{feature_manifest.dataset_version}' does not match "
            f"dataset manifest version '{dataset_manifest.dataset_version}'",
            code="lineage_mismatch",
        )

    capabilities = service.get_model_capabilities(
        model_spec.model_id,
        version=model_spec.model_version,
    )
    split = build_spatial_holdout_split(observations, config=split_config)
    holdout_set = set(split.holdout_ids)
    in_region_set = set(split.in_region_ids)

    obs_by_id = {obs.observation_id: obs for obs in observations}
    selected_pairs: list[tuple[CalibratedObservation, Literal["holdout", "in_region"]]] = []
    if partition in ("holdout", "all"):
        for oid in split.holdout_ids:
            selected_pairs.append((obs_by_id[oid], "holdout"))
    if partition in ("in_region", "all"):
        for oid in split.in_region_ids:
            selected_pairs.append((obs_by_id[oid], "in_region"))
    assert holdout_set.isdisjoint(in_region_set)

    pl_residuals: list[float] = []
    rx_residuals: list[float] = []
    uncertainties: list[float] = []
    failed_count = 0
    evaluated_count = 0
    clearance_counts: Counter[str] = Counter()
    records: list[FieldSampleEvaluationRecord] = []

    slice_buckets: dict[
        str,
        tuple[
            dict[str, list[float]], dict[str, list[float]], dict[str, int], dict[str, list[float]]
        ],
    ] = {
        "band": ({}, {}, {}, {}),
        "env": ({}, {}, {}, {}),
        "geo": ({}, {}, {}, {}),
        "device": ({}, {}, {}, {}),
    }

    for obs, part_name in selected_pairs:
        band = classify_frequency_band(obs.frequency_mhz)
        env = obs.environment
        geo = obs.provenance.geographic_group
        device = obs.receiver_device.device_id
        slice_keys = {"band": band, "env": env, "geo": geo, "device": device}

        for dim, key in slice_keys.items():
            b_pl, b_rx, b_skip, b_unc = slice_buckets[dim]
            b_pl.setdefault(key, [])
            b_rx.setdefault(key, [])
            b_skip.setdefault(key, 0)
            b_unc.setdefault(key, [])

        request = _observation_to_request(obs, model_spec)
        try:
            pred = service.predict(request)
        except SolaraEchoError as exc:
            failed_count += 1
            for dim, key in slice_keys.items():
                slice_buckets[dim][2][key] += 1
            clearance_counts["unavailable"] += 1
            records.append(
                FieldSampleEvaluationRecord(
                    observation_id=obs.observation_id,
                    model_id=model_spec.model_id,
                    model_version=capabilities.version,
                    partition=part_name,
                    geographic_group=geo,
                    environment=env,
                    frequency_band=band,
                    receiver_device_id=device,
                    status="prediction_error",
                    observed_path_loss_db=obs.observed_path_loss_db,
                    observed_received_power_dbm=obs.received_power_dbm,
                    error_code=exc.code,
                    error_message=exc.message,
                )
            )
            continue

        evaluated_count += 1
        pl_res = pred.path_loss_db - obs.observed_path_loss_db
        rx_res = pred.received_power_dbm - obs.received_power_dbm
        pl_residuals.append(pl_res)
        rx_residuals.append(rx_res)
        if obs.receiver_device.calibration_uncertainty_db is not None:
            uncertainties.append(obs.receiver_device.calibration_uncertainty_db)

        for dim, key in slice_keys.items():
            b_pl, b_rx, _, b_unc = slice_buckets[dim]
            b_pl[key].append(pl_res)
            b_rx[key].append(rx_res)
            if obs.receiver_device.calibration_uncertainty_db is not None:
                b_unc[key].append(obs.receiver_device.calibration_uncertainty_db)

        if pred.fresnel_clearance is not None:
            clearance_status: str | None = pred.fresnel_clearance.clearance_status
            clearance_counts[pred.fresnel_clearance.clearance_status] += 1
        else:
            clearance_status = None
            clearance_counts["unavailable"] += 1

        records.append(
            FieldSampleEvaluationRecord(
                observation_id=obs.observation_id,
                model_id=pred.model.model_id,
                model_version=pred.model.version,
                partition=part_name,
                geographic_group=geo,
                environment=env,
                frequency_band=band,
                receiver_device_id=device,
                status="evaluated",
                predicted_path_loss_db=pred.path_loss_db,
                observed_path_loss_db=obs.observed_path_loss_db,
                path_loss_residual_db=pl_res,
                predicted_received_power_dbm=pred.received_power_dbm,
                observed_received_power_dbm=obs.received_power_dbm,
                received_power_residual_db=rx_res,
                terrain_clearance_m=pred.terrain_clearance_m,
                clearance_status=clearance_status,
                warning_count=len(pred.warnings),
            )
        )

    mean_unc = math.fsum(uncertainties) / len(uncertainties) if uncertainties else None
    lineage = EvaluationLineage(
        model_id=capabilities.model_id,
        model_version=capabilities.version,
        dataset_id=dataset_manifest.dataset_id,
        dataset_version=dataset_manifest.dataset_version,
        dataset_content_sha256=dataset_manifest.content_sha256,
        feature_pipeline_version=(
            feature_manifest.feature_pipeline_version if feature_manifest is not None else None
        ),
        feature_table_version=(
            feature_manifest.feature_table_version if feature_manifest is not None else None
        ),
        feature_table_sha256=(
            feature_manifest.content_sha256 if feature_manifest is not None else None
        ),
        terrain_provider_id=model_spec.terrain_provider_id,
        split_config=split.config.model_dump(mode="json"),
    )

    return CalibratedFieldEvaluationReport(
        partition_evaluated=partition,
        spec_id=model_spec.spec_id,
        lineage=lineage,
        split_summary=split,
        total_samples=len(selected_pairs),
        evaluated_samples=evaluated_count,
        failed_samples=failed_count,
        overall_path_loss_metrics=compute_error_metrics(pl_residuals, skipped_count=failed_count),
        overall_received_power_metrics=compute_error_metrics(
            rx_residuals, skipped_count=failed_count
        ),
        mean_calibration_uncertainty_db=mean_unc,
        metrics_by_frequency_band=_compute_slice_dict(*slice_buckets["band"]),
        metrics_by_environment=_compute_slice_dict(*slice_buckets["env"]),
        metrics_by_geographic_group=_compute_slice_dict(*slice_buckets["geo"]),
        metrics_by_device=_compute_slice_dict(*slice_buckets["device"]),
        terrain_clearance_summary=dict(sorted(clearance_counts.items())),
        records=tuple(records),
    )


def evaluate_calibrated_field_dataset(
    *,
    dataset_snapshot_dir: Path,
    model_spec: FieldModelSpec,
    service: PredictionService | None = None,
    split_config: SpatialHoldoutConfig | None = None,
    partition: EvaluationPartition = "holdout",
    feature_snapshot_dir: Path | None = None,
) -> CalibratedFieldEvaluationReport:
    """Load verified dataset/feature snapshots and run calibrated spatial-holdout evaluation."""

    dataset_manifest, observations = load_dataset_snapshot(dataset_snapshot_dir)
    feature_manifest: FeatureTableManifest | None = None
    if feature_snapshot_dir is not None:
        feature_manifest, _ = load_feature_table_snapshot(feature_snapshot_dir)
    resolved_service = service if service is not None else PredictionService()
    return evaluate_calibrated_observations(
        service=resolved_service,
        dataset_manifest=dataset_manifest,
        observations=observations,
        model_spec=model_spec,
        split_config=split_config,
        partition=partition,
        feature_manifest=feature_manifest,
    )
