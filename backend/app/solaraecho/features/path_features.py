"""Reusable terrestrial terrain and land-cover path-feature extractors (SE-P3-S04).

All extractors compute deterministic per-path features from static geospatial
layers and return explicit availability flags (``terrain_available``,
``clutter_available``) rather than silently imputing missing environmental data.
"""

from __future__ import annotations

import math
from collections import Counter

from pydantic import Field, model_validator

from app.solaraecho.errors import TerrainDataUnavailableError
from app.solaraecho.features.context import (
    ClutterClass,
    ContextLayerUnavailableError,
    LocalLandCoverAdapter,
)
from app.solaraecho.geodesy import sample_geodesic_path
from app.solaraecho.schemas import (
    DEFAULT_EARTH_RADIUS_K_FACTOR,
    FiniteFloat,
    GeographicCoordinates,
    _FrozenModel,
)
from app.solaraecho.terrain import (
    TerrainProvider,
    calculate_fresnel_clearance,
    earth_curvature_bulge_m,
)

_URBAN_CLASSES = frozenset({"suburban_low_density", "urban_medium_density", "dense_urban_highrise"})
_VEGETATION_CLASSES = frozenset({"forest_dense_vegetation", "grassland_cropland"})


class TerrainPathFeatures(_FrozenModel):
    """Summary of terrain elevation, relief, Fresnel clearance, and obstruction along a path."""

    terrain_available: bool = Field(
        description="True when a verified terrain profile covered the link; False otherwise.",
    )
    source_id: str | None = None
    license: str | None = None
    min_elevation_m: FiniteFloat | None = None
    max_elevation_m: FiniteFloat | None = None
    mean_elevation_m: FiniteFloat | None = None
    elevation_std_m: FiniteFloat | None = Field(default=None, ge=0.0)
    tx_ground_elevation_m: FiniteFloat | None = None
    rx_ground_elevation_m: FiniteFloat | None = None
    min_clearance_m: FiniteFloat | None = None
    min_fresnel_ratio: FiniteFloat | None = None
    line_of_sight_obstructed: bool | None = None
    fresnel_zone_obstructed: bool | None = None
    obstructed_sample_fraction: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)
    max_obstruction_depth_m: FiniteFloat | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def _verify_availability_consistency(self) -> TerrainPathFeatures:
        numeric_fields = (
            self.min_elevation_m,
            self.max_elevation_m,
            self.mean_elevation_m,
            self.elevation_std_m,
            self.min_clearance_m,
            self.min_fresnel_ratio,
            self.obstructed_sample_fraction,
            self.max_obstruction_depth_m,
        )
        if not self.terrain_available and any(val is not None for val in numeric_fields):
            raise ValueError(
                "Terrain path metrics must be null when terrain_available is False "
                "(no silent imputation)"
            )
        return self


class ClutterPathFeatures(_FrozenModel):
    """Land-cover and clutter class fractions sampled along a geodesic path."""

    clutter_available: bool = Field(
        description="True when permitted land-cover tiles covered the link; False otherwise.",
    )
    source_id: str | None = None
    license: str | None = None
    dominant_clutter_class: ClutterClass | None = None
    clutter_fractions: dict[ClutterClass, FiniteFloat] = Field(
        default_factory=dict,
        description="Normalized fraction [0, 1] of path samples per clutter class (sums to 1).",
    )
    urban_fraction: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)
    vegetation_fraction: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)
    water_fraction: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _verify_clutter_consistency(self) -> ClutterPathFeatures:
        if not self.clutter_available:
            if self.clutter_fractions or self.dominant_clutter_class is not None:
                raise ValueError(
                    "Clutter metrics must be empty/null when clutter_available is False"
                )
            return self
        total = sum(self.clutter_fractions.values())
        if not math.isclose(total, 1.0, rel_tol=1e-6, abs_tol=1e-6):
            raise ValueError(f"clutter_fractions must sum to 1.0 when available, got {total}")
        return self


def extract_terrain_path_features(
    *,
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
    frequency_hz: float,
    tx_height_agl_m: float,
    rx_height_agl_m: float,
    terrain_provider: TerrainProvider | None,
    sample_count: int = 65,
    effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
) -> TerrainPathFeatures:
    """Extract elevation summary, Fresnel clearance, and obstruction metrics along a link."""

    if terrain_provider is None:
        return TerrainPathFeatures(terrain_available=False)

    try:
        profile = terrain_provider.sample_profile(
            origin,
            destination,
            sample_count=sample_count,
            effective_earth_radius_factor=effective_earth_radius_factor,
        )
    except TerrainDataUnavailableError:
        return TerrainPathFeatures(terrain_available=False)

    fresnel = calculate_fresnel_clearance(
        profile=profile,
        frequency_hz=frequency_hz,
        tx_antenna_height_m=tx_height_agl_m,
        rx_antenna_height_m=rx_height_agl_m,
        effective_earth_radius_factor=effective_earth_radius_factor,
    )

    elevs = [sample.elevation_m for sample in profile.samples]
    mean_elev = sum(elevs) / len(elevs)
    variance = sum((e - mean_elev) ** 2 for e in elevs) / len(elevs)
    std_elev = math.sqrt(variance)

    total_distance_m = profile.total_distance_m
    tx_ant_elev = profile.samples[0].elevation_m + tx_height_agl_m
    rx_ant_elev = profile.samples[-1].elevation_m + rx_height_agl_m
    interior = profile.samples[1:-1]
    if interior:
        obstructed_count = 0
        for sample in interior:
            los_h = tx_ant_elev + (rx_ant_elev - tx_ant_elev) * (
                sample.distance_m / total_distance_m
            )
            bulge = earth_curvature_bulge_m(
                distance_from_tx_m=sample.distance_m,
                total_distance_m=total_distance_m,
                effective_earth_radius_factor=effective_earth_radius_factor,
            )
            if los_h - (sample.elevation_m + bulge) < 0.0:
                obstructed_count += 1
        obstructed_fraction = obstructed_count / len(interior)
    else:
        obstructed_fraction = 1.0 if fresnel.line_of_sight_obstructed else 0.0

    return TerrainPathFeatures(
        terrain_available=True,
        source_id=profile.provenance.source_id,
        license=profile.provenance.license,
        min_elevation_m=min(elevs),
        max_elevation_m=max(elevs),
        mean_elevation_m=mean_elev,
        elevation_std_m=std_elev,
        tx_ground_elevation_m=profile.samples[0].elevation_m,
        rx_ground_elevation_m=profile.samples[-1].elevation_m,
        min_clearance_m=fresnel.min_clearance_m,
        min_fresnel_ratio=fresnel.min_fresnel_ratio,
        line_of_sight_obstructed=fresnel.line_of_sight_obstructed,
        fresnel_zone_obstructed=fresnel.fresnel_zone_obstructed,
        obstructed_sample_fraction=obstructed_fraction,
        max_obstruction_depth_m=max(0.0, -fresnel.min_clearance_m),
    )


def extract_clutter_path_features(
    *,
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
    land_cover_adapter: LocalLandCoverAdapter | None,
    sample_count: int = 65,
) -> ClutterPathFeatures:
    """Extract normalized land-cover/clutter class fractions along a geodesic path."""

    if land_cover_adapter is None:
        return ClutterPathFeatures(clutter_available=False)

    waypoints = sample_geodesic_path(origin, destination, sample_count=sample_count)
    counts: Counter[ClutterClass] = Counter()
    source_ids: set[str] = set()
    licenses: set[str] = set()
    try:
        for _, coords in waypoints:
            clutter_class, tile = land_cover_adapter.sample_point(coords)
            counts[clutter_class] += 1
            source_ids.add(tile.metadata.layer_id)
            licenses.add(tile.metadata.license)
    except ContextLayerUnavailableError:
        return ClutterPathFeatures(clutter_available=False)

    total = len(waypoints)
    fractions: dict[ClutterClass, float] = {
        cls_name: counts[cls_name] / total for cls_name in sorted(counts)
    }
    dominant = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
    urban_frac = sum(frac for cls_name, frac in fractions.items() if cls_name in _URBAN_CLASSES)
    veg_frac = sum(frac for cls_name, frac in fractions.items() if cls_name in _VEGETATION_CLASSES)
    water_frac = fractions.get("water", 0.0)

    return ClutterPathFeatures(
        clutter_available=True,
        source_id=",".join(sorted(source_ids)),
        license=",".join(sorted(licenses)),
        dominant_clutter_class=dominant,
        clutter_fractions=fractions,
        urban_fraction=min(1.0, urban_frac),
        vegetation_fraction=min(1.0, veg_frac),
        water_fraction=min(1.0, water_frac),
    )
