"""Versioned, leakage-free observation feature table pipeline (SE-P3-S05).

Enriches immutable calibrated observation dataset snapshots (``SE-P3-S03``) with
static geospatial terrain, land-cover, and optional building path features to
produce content-addressed feature tables recording both ``dataset_version`` and
``feature_pipeline_version``.

Zero-leakage guarantee:
- Every ``ObservationFeatureRow`` is computed purely from its single
  ``CalibratedObservation`` and static geospatial context layers (never using
  cross-row statistics, target power/path-loss values, or holdout-fold data).
- Absent terrain, land-cover, or building layers are flagged explicitly via
  ``missing_context_layers`` and per-layer availability booleans rather than
  silently imputed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError, field_validator

from app.solaraecho.applicability import radio_horizon_distance_m
from app.solaraecho.data.schemas import SHA256_HEX_PATTERN, CalibratedObservation, EnvironmentTag
from app.solaraecho.data.versioning import load_dataset_snapshot
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.features.buildings import (
    BuildingPathFeatures,
    LocalBuildingContextAdapter,
    extract_building_path_features,
)
from app.solaraecho.features.context import GeospatialLayerMetadata, LocalLandCoverAdapter
from app.solaraecho.features.path_features import (
    ClutterPathFeatures,
    TerrainPathFeatures,
    extract_clutter_path_features,
    extract_terrain_path_features,
)
from app.solaraecho.geodesy import prediction_distance_m
from app.solaraecho.schemas import (
    DEFAULT_EARTH_RADIUS_K_FACTOR,
    MAX_EARTH_RADIUS_K_FACTOR,
    METERS_PER_KM,
    SCHEMA_VERSION,
    FiniteFloat,
    StrictInt,
    _FrozenModel,
)
from app.solaraecho.terrain import TerrainProvider

FEATURE_PIPELINE_VERSION = "0.1.0"
ContextLayerName = Literal["terrain", "clutter", "buildings"]


class FeatureExtractionConfig(_FrozenModel):
    """Deterministic configuration for observation feature extraction."""

    feature_pipeline_version: str = Field(
        default=FEATURE_PIPELINE_VERSION,
        min_length=1,
        max_length=64,
    )
    sample_count: StrictInt = Field(default=65, ge=2, le=2049)
    effective_earth_radius_factor: FiniteFloat = Field(
        default=DEFAULT_EARTH_RADIUS_K_FACTOR,
        gt=0.0,
        le=MAX_EARTH_RADIUS_K_FACTOR,
    )


class ObservationFeatureRow(_FrozenModel):
    """Leakage-free enriched feature row paired with explicit version lineage and targets."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    dataset_version: str = Field(min_length=1)
    feature_pipeline_version: str = Field(min_length=1)
    observation_id: str = Field(min_length=1)
    observed_at_utc: datetime
    geographic_group: str = Field(min_length=1)
    environment: EnvironmentTag
    receiver_device_id: str = Field(min_length=1)

    # Link & station geometry features (purely from inputs, never targets)
    distance_m: FiniteFloat = Field(gt=0.0)
    distance_km: FiniteFloat = Field(gt=0.0)
    frequency_mhz: FiniteFloat = Field(gt=0.0)
    tx_height_agl_m: FiniteFloat = Field(ge=0.0)
    rx_height_agl_m: FiniteFloat = Field(ge=0.0)
    tx_antenna_gain_dbi: FiniteFloat
    rx_antenna_gain_dbi: FiniteFloat
    radio_horizon_m: FiniteFloat = Field(ge=0.0)
    distance_to_horizon_ratio: FiniteFloat | None = Field(default=None, gt=0.0)

    # Static geospatial context layers (explicit availability flags, no silent imputation)
    terrain: TerrainPathFeatures
    clutter: ClutterPathFeatures
    buildings: BuildingPathFeatures
    missing_context_layers: tuple[ContextLayerName, ...] = ()

    # Reference targets preserved strictly for evaluation/residual computation
    target_received_power_dbm: FiniteFloat
    target_observed_path_loss_db: FiniteFloat


class FeatureTableManifest(_FrozenModel):
    """Immutable manifest for a versioned observation feature table snapshot."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    feature_table_version: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    dataset_content_sha256: str
    feature_pipeline_version: str = Field(min_length=1)
    content_sha256: str
    row_count: StrictInt = Field(ge=0)
    context_layer_coverage: dict[str, StrictInt]
    context_sources: tuple[GeospatialLayerMetadata, ...] = ()
    extraction_config: dict[str, Any]
    geographic_groups: tuple[str, ...] = ()
    leakage_free_per_row: Literal[True] = True
    empirical_accuracy_claimed: Literal[False] = False

    @field_validator("dataset_content_sha256", "content_sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        if not SHA256_HEX_PATTERN.match(value):
            raise ValueError("SHA-256 digest must be 64 lowercase hex characters")
        return value


def extract_observation_feature_row(
    observation: CalibratedObservation,
    *,
    dataset_version: str,
    terrain_provider: TerrainProvider | None = None,
    land_cover_adapter: LocalLandCoverAdapter | None = None,
    building_adapter: LocalBuildingContextAdapter | None = None,
    config: FeatureExtractionConfig | None = None,
) -> ObservationFeatureRow:
    """Compute a single leakage-free ``ObservationFeatureRow`` purely from one observation."""

    eff_config = config if config is not None else FeatureExtractionConfig()
    distance_m = prediction_distance_m(observation.tx_coordinates, observation.rx_coordinates)
    horizon_m = radio_horizon_distance_m(
        tx_height_m=observation.tx_antenna.height_agl_m,
        rx_height_m=observation.rx_antenna.height_agl_m,
        effective_earth_radius_factor=eff_config.effective_earth_radius_factor,
    )
    horizon_ratio = distance_m / horizon_m if horizon_m > 0.0 else None

    terrain_feats = extract_terrain_path_features(
        origin=observation.tx_coordinates,
        destination=observation.rx_coordinates,
        frequency_hz=observation.frequency_hz,
        tx_height_agl_m=observation.tx_antenna.height_agl_m,
        rx_height_agl_m=observation.rx_antenna.height_agl_m,
        terrain_provider=terrain_provider,
        sample_count=eff_config.sample_count,
        effective_earth_radius_factor=eff_config.effective_earth_radius_factor,
    )
    clutter_feats = extract_clutter_path_features(
        origin=observation.tx_coordinates,
        destination=observation.rx_coordinates,
        land_cover_adapter=land_cover_adapter,
        sample_count=eff_config.sample_count,
    )
    building_feats = extract_building_path_features(
        origin=observation.tx_coordinates,
        destination=observation.rx_coordinates,
        building_adapter=building_adapter,
        sample_count=eff_config.sample_count,
    )

    missing_layers: list[ContextLayerName] = []
    if not terrain_feats.terrain_available:
        missing_layers.append("terrain")
    if not clutter_feats.clutter_available:
        missing_layers.append("clutter")
    if not building_feats.buildings_available:
        missing_layers.append("buildings")

    return ObservationFeatureRow(
        dataset_version=dataset_version,
        feature_pipeline_version=eff_config.feature_pipeline_version,
        observation_id=observation.observation_id,
        observed_at_utc=observation.observed_at_utc,
        geographic_group=observation.provenance.geographic_group,
        environment=observation.environment,
        receiver_device_id=observation.receiver_device.device_id,
        distance_m=distance_m,
        distance_km=distance_m / METERS_PER_KM,
        frequency_mhz=observation.frequency_mhz,
        tx_height_agl_m=observation.tx_antenna.height_agl_m,
        rx_height_agl_m=observation.rx_antenna.height_agl_m,
        tx_antenna_gain_dbi=observation.tx_antenna.gain_dbi,
        rx_antenna_gain_dbi=observation.rx_antenna.gain_dbi,
        radio_horizon_m=horizon_m,
        distance_to_horizon_ratio=horizon_ratio,
        terrain=terrain_feats,
        clutter=clutter_feats,
        buildings=building_feats,
        missing_context_layers=tuple(missing_layers),
        target_received_power_dbm=observation.received_power_dbm,
        target_observed_path_loss_db=observation.observed_path_loss_db,
    )


def canonical_feature_rows_jsonl(rows: Sequence[ObservationFeatureRow]) -> bytes:
    """Serialize feature rows into canonical deterministic UTF-8 JSONL bytes."""

    ordered = sorted(rows, key=lambda item: (item.observed_at_utc, item.observation_id))
    if not ordered:
        return b""
    lines = [
        json.dumps(
            row.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        for row in ordered
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_feature_table_snapshot(
    *,
    dataset_snapshot_dir: Path,
    output_dir: Path,
    terrain_provider: TerrainProvider | None = None,
    terrain_metadata: Sequence[GeospatialLayerMetadata] = (),
    land_cover_adapter: LocalLandCoverAdapter | None = None,
    building_adapter: LocalBuildingContextAdapter | None = None,
    config: FeatureExtractionConfig | None = None,
    allow_existing_identical: bool = True,
) -> tuple[FeatureTableManifest, Path]:
    """Enrich a verified calibrated dataset snapshot into an immutable feature table."""

    eff_config = config if config is not None else FeatureExtractionConfig()
    dataset_manifest, observations = load_dataset_snapshot(dataset_snapshot_dir)

    rows = [
        extract_observation_feature_row(
            obs,
            dataset_version=dataset_manifest.dataset_version,
            terrain_provider=terrain_provider,
            land_cover_adapter=land_cover_adapter,
            building_adapter=building_adapter,
            config=eff_config,
        )
        for obs in observations
    ]

    features_bytes = canonical_feature_rows_jsonl(rows)
    content_sha256 = hashlib.sha256(features_bytes).hexdigest()
    feature_table_version = (
        f"{dataset_manifest.dataset_version}__fp-{eff_config.feature_pipeline_version}-"
        f"{content_sha256[:12]}"
    )

    context_sources_map: dict[tuple[str, str, str], GeospatialLayerMetadata] = {}
    for meta in terrain_metadata:
        context_sources_map[(meta.layer_kind, meta.region_id, meta.layer_id)] = meta
    if land_cover_adapter is not None:
        for meta in land_cover_adapter.layer_metadata:
            context_sources_map[(meta.layer_kind, meta.region_id, meta.layer_id)] = meta
    if building_adapter is not None:
        for meta in building_adapter.layer_metadata:
            context_sources_map[(meta.layer_kind, meta.region_id, meta.layer_id)] = meta

    manifest = FeatureTableManifest(
        feature_table_version=feature_table_version,
        dataset_id=dataset_manifest.dataset_id,
        dataset_version=dataset_manifest.dataset_version,
        dataset_content_sha256=dataset_manifest.content_sha256,
        feature_pipeline_version=eff_config.feature_pipeline_version,
        content_sha256=content_sha256,
        row_count=len(rows),
        context_layer_coverage={
            "terrain_available_rows": sum(1 for r in rows if r.terrain.terrain_available),
            "clutter_available_rows": sum(1 for r in rows if r.clutter.clutter_available),
            "buildings_available_rows": sum(1 for r in rows if r.buildings.buildings_available),
        },
        context_sources=tuple(context_sources_map[k] for k in sorted(context_sources_map)),
        extraction_config=eff_config.model_dump(mode="json"),
        geographic_groups=tuple(sorted({r.geographic_group for r in rows})),
    )
    manifest_bytes = (
        json.dumps(manifest.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=True)
        + "\n"
    ).encode("utf-8")

    snapshot_dir = output_dir / dataset_manifest.dataset_id / feature_table_version
    features_path = snapshot_dir / "features.jsonl"
    manifest_path = snapshot_dir / "feature_manifest.json"
    if snapshot_dir.exists():
        if (
            allow_existing_identical
            and features_path.exists()
            and manifest_path.exists()
            and features_path.read_bytes() == features_bytes
            and manifest_path.read_bytes() == manifest_bytes
        ):
            return manifest, snapshot_dir
        raise SolaraEchoError(
            f"Feature table snapshot directory already exists with conflicting content: "
            f"{snapshot_dir}",
            code="immutable_feature_table_conflict",
        )

    snapshot_dir.mkdir(parents=True, exist_ok=False)
    features_path.write_bytes(features_bytes)
    manifest_path.write_bytes(manifest_bytes)
    return manifest, snapshot_dir


def load_feature_table_snapshot(
    snapshot_dir: Path,
) -> tuple[FeatureTableManifest, tuple[ObservationFeatureRow, ...]]:
    """Verify SHA-256 and schema integrity of a feature table snapshot and load its rows."""

    manifest_path = snapshot_dir / "feature_manifest.json"
    features_path = snapshot_dir / "features.jsonl"
    if not manifest_path.is_file() or not features_path.is_file():
        raise SolaraEchoError(
            f"Feature table snapshot {snapshot_dir} is missing feature_manifest.json or "
            "features.jsonl",
            code="feature_table_integrity_error",
        )

    try:
        manifest = FeatureTableManifest.model_validate(
            json.loads(manifest_path.read_text(encoding="utf-8"))
        )
    except (json.JSONDecodeError, ValidationError) as exc:
        raise SolaraEchoError(
            f"Invalid feature_manifest.json in {snapshot_dir}: {exc}",
            code="feature_table_integrity_error",
        ) from exc

    raw_bytes = features_path.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha != manifest.content_sha256:
        raise SolaraEchoError(
            f"Feature table SHA-256 mismatch in {snapshot_dir}: expected "
            f"{manifest.content_sha256}, computed {actual_sha}",
            code="feature_table_integrity_error",
        )

    rows: list[ObservationFeatureRow] = []
    for line_num, line in enumerate(raw_bytes.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(ObservationFeatureRow.model_validate(json.loads(line)))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise SolaraEchoError(
                f"Invalid feature row on line {line_num} of {features_path}: {exc}",
                code="feature_table_integrity_error",
            ) from exc

    if len(rows) != manifest.row_count:
        raise SolaraEchoError(
            f"Row count mismatch in {snapshot_dir}: manifest declares {manifest.row_count}, "
            f"found {len(rows)}",
            code="feature_table_integrity_error",
        )

    return manifest, tuple(rows)


def verify_feature_table_snapshot(snapshot_dir: Path) -> FeatureTableManifest:
    """Verify feature table snapshot integrity and return its validated manifest."""

    manifest, _ = load_feature_table_snapshot(snapshot_dir)
    return manifest
