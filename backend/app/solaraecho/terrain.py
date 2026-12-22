"""Pluggable terrestrial terrain-profile providers and Fresnel clearance (SE-P2-S02).

Provides:
- ``TerrainProvider`` protocol and deterministic ``TerrainProviderRegistry``.
- ``DeterministicFixtureTerrainProvider`` for analytical flat-earth and
  single-knife-edge CI verification fixtures.
- ``ElevationGridTile`` and ``LocalElevationTileAdapter`` for offline gridded
  WGS84 elevation tiles with bilinear interpolation and clean unavailability
  reporting (``TerrainDataUnavailableError``).
- ``calculate_fresnel_clearance`` computing effective Earth curvature bulge
  (k-factor) and first Fresnel-zone clearance along a terrain profile.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import Field, field_validator, model_validator

from app.solaraecho.errors import (
    ModelRegistryError,
    ModelValidationError,
    TerrainDataUnavailableError,
    UnknownTerrainProviderError,
)
from app.solaraecho.geodesy import WGS84_MEAN_RADIUS_M, sample_geodesic_path
from app.solaraecho.models.fspl import SPEED_OF_LIGHT_M_S
from app.solaraecho.schemas import (
    DEFAULT_EARTH_RADIUS_K_FACTOR,
    FRESNEL_CLEARANCE_THRESHOLD_RATIO,
    MAX_ANTENNA_HEIGHT_M,
    MAX_EARTH_RADIUS_K_FACTOR,
    MAX_TERRAIN_ELEVATION_M,
    MIN_TERRAIN_ELEVATION_M,
    MODEL_ID_PATTERN,
    FiniteFloat,
    FresnelClearance,
    FresnelClearanceStatus,
    GeographicCoordinates,
    TerrainElevationSample,
    TerrainProfile,
    TerrainSourceProvenance,
    _FrozenModel,
)


class TerrainProviderMetadata(_FrozenModel):
    """Discovery metadata describing a registered ``TerrainProvider``."""

    provider_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=128)
    summary: str = Field(min_length=1)
    provenance: TerrainSourceProvenance

    @field_validator("provider_id")
    @classmethod
    def _validate_provider_id(cls, value: str) -> str:
        normalized = value.strip()
        if not MODEL_ID_PATTERN.match(normalized):
            raise ValueError(
                "provider_id must start with a lowercase letter and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator("display_name", "summary")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("TerrainProviderMetadata text fields must be non-empty")
        return stripped


@runtime_checkable
class TerrainProvider(Protocol):
    """Pluggable contract implemented by terrestrial elevation-profile providers."""

    @property
    def provider_id(self) -> str:
        """Stable lowercase slug identifying this terrain provider."""

    @property
    def metadata(self) -> TerrainProviderMetadata:
        """Self-describing provenance and capability metadata."""

    def sample_profile(
        self,
        origin: GeographicCoordinates,
        destination: GeographicCoordinates,
        *,
        sample_count: int = 65,
        effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
    ) -> TerrainProfile:
        """Return an ordered terrain elevation profile between two WGS84 endpoints."""


class DeterministicFixtureTerrainProvider:
    """Analytical deterministic terrain provider for CI and physics verification.

    Supports flat-earth surfaces (``obstacle_fraction=None``) and single
    knife-edge / triangular-ridge obstacle profiles with explicit provenance.
    """

    def __init__(
        self,
        *,
        provider_id: str = "fixture_flat_earth",
        display_name: str = "Deterministic Flat-Earth Fixture",
        summary: str = (
            "Analytical constant-elevation fixture provider for offline Fresnel "
            "and Earth-curvature verification; not real topographic data."
        ),
        base_elevation_m: float = 0.0,
        obstacle_fraction: float | None = None,
        obstacle_height_m: float = 0.0,
        obstacle_half_width_fraction: float = 0.0,
    ) -> None:
        if not MODEL_ID_PATTERN.match(provider_id):
            raise ModelValidationError(
                f"Invalid terrain provider_id '{provider_id}'",
                details={"provider_id": provider_id},
            )
        if not (MIN_TERRAIN_ELEVATION_M <= base_elevation_m <= MAX_TERRAIN_ELEVATION_M):
            raise ModelValidationError(
                "base_elevation_m is outside valid terrestrial elevation bounds",
                details={"base_elevation_m": base_elevation_m},
            )
        if obstacle_fraction is not None and not (0.0 < obstacle_fraction < 1.0):
            raise ModelValidationError(
                "obstacle_fraction must be strictly between 0 and 1",
                details={"obstacle_fraction": obstacle_fraction},
            )
        if obstacle_half_width_fraction < 0.0:
            raise ModelValidationError(
                "obstacle_half_width_fraction must be non-negative",
                details={"obstacle_half_width_fraction": obstacle_half_width_fraction},
            )
        peak_elevation_m = base_elevation_m + obstacle_height_m
        if not (MIN_TERRAIN_ELEVATION_M <= peak_elevation_m <= MAX_TERRAIN_ELEVATION_M):
            raise ModelValidationError(
                "Combined base_elevation_m + obstacle_height_m exceeds valid elevation bounds",
                details={"peak_elevation_m": peak_elevation_m},
            )

        self._provider_id = provider_id
        self._base_elevation_m = float(base_elevation_m)
        self._obstacle_fraction = obstacle_fraction
        self._obstacle_height_m = float(obstacle_height_m)
        self._obstacle_half_width_fraction = float(obstacle_half_width_fraction)
        self._provenance = TerrainSourceProvenance(
            source_id=provider_id,
            source_kind="deterministic_fixture",
            vertical_datum="EGM96_MSL",
            license="CC0-1.0",
            notes=(
                "Synthetic analytical terrain fixture for deterministic verification; "
                "does not represent real DEM measurements.",
            ),
        )
        self._metadata = TerrainProviderMetadata(
            provider_id=provider_id,
            display_name=display_name,
            summary=summary,
            provenance=self._provenance,
        )

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def metadata(self) -> TerrainProviderMetadata:
        return self._metadata

    def _elevation_at_fraction(self, fraction: float) -> float:
        if self._obstacle_fraction is None or self._obstacle_height_m == 0.0:
            return self._base_elevation_m
        delta = abs(fraction - self._obstacle_fraction)
        if self._obstacle_half_width_fraction == 0.0:
            if math.isclose(delta, 0.0, abs_tol=1e-9):
                return self._base_elevation_m + self._obstacle_height_m
            return self._base_elevation_m
        if delta >= self._obstacle_half_width_fraction:
            return self._base_elevation_m
        weight = 1.0 - (delta / self._obstacle_half_width_fraction)
        return self._base_elevation_m + self._obstacle_height_m * weight

    def sample_profile(
        self,
        origin: GeographicCoordinates,
        destination: GeographicCoordinates,
        *,
        sample_count: int = 65,
        effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
    ) -> TerrainProfile:
        waypoints = sample_geodesic_path(origin, destination, sample_count=sample_count)
        total_distance_m = waypoints[-1][0]
        raw_points: list[tuple[float, float, GeographicCoordinates | None]] = [
            (
                dist_m,
                self._elevation_at_fraction(dist_m / total_distance_m),
                coords,
            )
            for dist_m, coords in waypoints
        ]

        # Guarantee an exact peak sample for a zero-width knife-edge obstacle.
        if self._obstacle_fraction is not None and self._obstacle_height_m != 0.0:
            obstacle_dist_m = total_distance_m * self._obstacle_fraction
            if not any(
                math.isclose(pt[0], obstacle_dist_m, rel_tol=1e-9, abs_tol=1e-6)
                for pt in raw_points
            ):
                raw_points.append(
                    (
                        obstacle_dist_m,
                        self._base_elevation_m + self._obstacle_height_m,
                        None,
                    )
                )
                raw_points.sort(key=lambda item: item[0])

        samples = tuple(
            TerrainElevationSample(
                distance_m=dist_m,
                elevation_m=elev_m,
                coordinates=coords,
            )
            for dist_m, elev_m, coords in raw_points
        )
        return TerrainProfile(
            samples=samples,
            provenance=self._provenance,
            effective_earth_radius_factor=effective_earth_radius_factor,
        )


class ElevationGridTile(_FrozenModel):
    """Regular WGS84 geographic elevation grid tile for offline terrain sampling.

    ``elevations_m`` is indexed ``[row][col]`` where ``row = 0`` corresponds to
    ``lat_min`` (south) increasing to ``lat_max`` (north), and ``col = 0``
    corresponds to ``lon_min`` (west) increasing to ``lon_max`` (east).
    """

    tile_id: str = Field(min_length=1, max_length=128)
    lat_min: FiniteFloat = Field(ge=-90.0, le=90.0)
    lat_max: FiniteFloat = Field(ge=-90.0, le=90.0)
    lon_min: FiniteFloat = Field(ge=-180.0, le=180.0)
    lon_max: FiniteFloat = Field(ge=-180.0, le=180.0)
    elevations_m: tuple[tuple[FiniteFloat, ...], ...] = Field(
        description="2D south-to-north, west-to-east grid of elevations in meters (>= 2x2).",
    )
    vertical_datum: str = Field(default="EGM96_MSL", min_length=1, max_length=64)
    resolution_m: FiniteFloat | None = Field(default=None, gt=0.0)
    license: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _validate_grid_geometry(self) -> ElevationGridTile:
        if self.lat_max <= self.lat_min:
            raise ValueError("lat_max must be strictly greater than lat_min")
        if self.lon_max <= self.lon_min:
            raise ValueError("lon_max must be strictly greater than lon_min")
        if len(self.elevations_m) < 2:
            raise ValueError("ElevationGridTile requires at least 2 latitude rows")
        col_count = len(self.elevations_m[0])
        if col_count < 2:
            raise ValueError("ElevationGridTile requires at least 2 longitude columns")
        for row in self.elevations_m:
            if len(row) != col_count:
                raise ValueError("All rows in elevations_m must have equal length")
            for elev in row:
                if not (MIN_TERRAIN_ELEVATION_M <= elev <= MAX_TERRAIN_ELEVATION_M):
                    raise ValueError(
                        f"Elevation {elev} m is outside valid terrestrial bounds "
                        f"[{MIN_TERRAIN_ELEVATION_M}, {MAX_TERRAIN_ELEVATION_M}]"
                    )
        return self

    def contains(self, coords: GeographicCoordinates) -> bool:
        """Return True when ``coords`` lies within the tile bounding box."""

        return (
            self.lat_min <= coords.latitude <= self.lat_max
            and self.lon_min <= coords.longitude <= self.lon_max
        )

    def sample_bilinear(self, coords: GeographicCoordinates) -> float:
        """Evaluate terrain elevation in meters at ``coords`` using bilinear interpolation."""

        if not self.contains(coords):
            raise TerrainDataUnavailableError(
                f"Coordinates ({coords.latitude:.6f}, {coords.longitude:.6f}) fall outside "
                f"tile '{self.tile_id}'",
                details={"tile_id": self.tile_id},
            )
        rows = len(self.elevations_m)
        cols = len(self.elevations_m[0])
        row_pos = ((coords.latitude - self.lat_min) / (self.lat_max - self.lat_min)) * (rows - 1)
        col_pos = ((coords.longitude - self.lon_min) / (self.lon_max - self.lon_min)) * (cols - 1)

        r0 = min(int(math.floor(row_pos)), rows - 2)
        c0 = min(int(math.floor(col_pos)), cols - 2)
        r1 = r0 + 1
        c1 = c0 + 1
        ty = row_pos - r0
        tx = col_pos - c0

        z00 = self.elevations_m[r0][c0]
        z01 = self.elevations_m[r0][c1]
        z10 = self.elevations_m[r1][c0]
        z11 = self.elevations_m[r1][c1]

        south_interp = z00 + tx * (z01 - z00)
        north_interp = z10 + tx * (z11 - z10)
        return south_interp + ty * (north_interp - south_interp)


class LocalElevationTileAdapter:
    """Offline elevation-tile ``TerrainProvider`` using local JSON grid tiles."""

    def __init__(
        self,
        *,
        provider_id: str = "local_elevation_tiles",
        display_name: str = "Local Offline Elevation Tiles",
        summary: str = (
            "Offline WGS84 gridded elevation-tile adapter using bilinear interpolation "
            "without network calls."
        ),
        tiles: Iterable[ElevationGridTile] = (),
        tile_directory: Path | None = None,
        vertical_datum: str = "EGM96_MSL",
        resolution_m: float | None = None,
        license: str | None = None,
    ) -> None:
        if not MODEL_ID_PATTERN.match(provider_id):
            raise ModelValidationError(
                f"Invalid terrain provider_id '{provider_id}'",
                details={"provider_id": provider_id},
            )
        loaded_tiles: list[ElevationGridTile] = list(tiles)
        if tile_directory is not None:
            if not tile_directory.is_dir():
                raise ModelValidationError(
                    f"Terrain tile directory does not exist: {tile_directory}",
                    details={"tile_directory": str(tile_directory)},
                )
            for tile_path in sorted(tile_directory.glob("*.json")):
                raw = json.loads(tile_path.read_text(encoding="utf-8"))
                loaded_tiles.append(ElevationGridTile.model_validate(raw))

        self._provider_id = provider_id
        self._tiles: tuple[ElevationGridTile, ...] = tuple(loaded_tiles)
        inferred_res = resolution_m
        if inferred_res is None and self._tiles:
            inferred_res = self._tiles[0].resolution_m
        inferred_license = license
        if inferred_license is None and self._tiles:
            inferred_license = self._tiles[0].license
        self._provenance = TerrainSourceProvenance(
            source_id=provider_id,
            source_kind="elevation_tile_grid",
            vertical_datum=vertical_datum,
            resolution_m=inferred_res,
            license=inferred_license,
            notes=(f"Loaded {len(self._tiles)} offline elevation tile(s).",),
        )
        self._metadata = TerrainProviderMetadata(
            provider_id=provider_id,
            display_name=display_name,
            summary=summary,
            provenance=self._provenance,
        )

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def metadata(self) -> TerrainProviderMetadata:
        return self._metadata

    @property
    def tiles(self) -> tuple[ElevationGridTile, ...]:
        return self._tiles

    def _sample_point(self, coords: GeographicCoordinates) -> float:
        for tile in self._tiles:
            if tile.contains(coords):
                return tile.sample_bilinear(coords)
        raise TerrainDataUnavailableError(
            f"No elevation tile covers coordinate "
            f"({coords.latitude:.6f}, {coords.longitude:.6f}) in provider '{self._provider_id}'",
            details={
                "provider_id": self._provider_id,
                "latitude": coords.latitude,
                "longitude": coords.longitude,
                "loaded_tile_count": len(self._tiles),
            },
        )

    def sample_profile(
        self,
        origin: GeographicCoordinates,
        destination: GeographicCoordinates,
        *,
        sample_count: int = 65,
        effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
    ) -> TerrainProfile:
        waypoints = sample_geodesic_path(origin, destination, sample_count=sample_count)
        samples = tuple(
            TerrainElevationSample(
                distance_m=dist_m,
                elevation_m=self._sample_point(coords),
                coordinates=coords,
            )
            for dist_m, coords in waypoints
        )
        return TerrainProfile(
            samples=samples,
            provenance=self._provenance,
            effective_earth_radius_factor=effective_earth_radius_factor,
        )


class TerrainProviderRegistry:
    """Deterministic registry of pluggable ``TerrainProvider`` implementations."""

    def __init__(self, providers: Iterable[TerrainProvider] = ()) -> None:
        self._providers: dict[str, TerrainProvider] = {}
        for provider in providers:
            self.register(provider)

    def register(self, provider: TerrainProvider) -> None:
        if not isinstance(provider, TerrainProvider):
            raise ModelRegistryError(
                "Registered terrain provider does not satisfy TerrainProvider protocol"
            )
        pid = provider.provider_id
        if pid in self._providers:
            raise ModelRegistryError(
                f"Terrain provider '{pid}' is already registered",
                details={"provider_id": pid},
            )
        self._providers[pid] = provider

    def resolve(self, provider_id: str) -> TerrainProvider:
        normalized = provider_id.strip()
        if normalized not in self._providers:
            raise UnknownTerrainProviderError(
                normalized,
                available_providers=tuple(sorted(self._providers)),
            )
        return self._providers[normalized]

    def list_metadata(self) -> tuple[TerrainProviderMetadata, ...]:
        return tuple(self._providers[pid].metadata for pid in sorted(self._providers))


def create_default_terrain_registry() -> TerrainProviderRegistry:
    """Create the default offline terrain-provider registry with deterministic fixtures."""

    return TerrainProviderRegistry(
        (
            DeterministicFixtureTerrainProvider(
                provider_id="fixture_flat_earth",
                display_name="Deterministic Flat-Earth Fixture (0 m MSL)",
                summary=(
                    "Analytical zero-elevation flat-Earth fixture provider for offline "
                    "Earth-curvature and first Fresnel-zone checks; not real DEM data."
                ),
                base_elevation_m=0.0,
            ),
        )
    )


def validate_profile_distance(
    profile: TerrainProfile,
    *,
    expected_distance_m: float,
    relative_tolerance: float = 0.02,
    abs_tolerance_m: float = 1.0,
) -> None:
    """Ensure a caller-supplied terrain profile matches the WGS84 link distance."""

    tolerance_m = max(abs_tolerance_m, relative_tolerance * expected_distance_m)
    mismatch_m = abs(profile.total_distance_m - expected_distance_m)
    if mismatch_m > tolerance_m:
        raise ModelValidationError(
            (
                f"TerrainProfile total_distance_m ({profile.total_distance_m:.2f} m) does not "
                f"match WGS84 link distance ({expected_distance_m:.2f} m) within "
                f"{tolerance_m:.2f} m tolerance"
            ),
            code="invalid_terrain_profile",
            details={
                "profile_distance_m": profile.total_distance_m,
                "expected_distance_m": expected_distance_m,
                "tolerance_m": tolerance_m,
            },
        )


def earth_curvature_bulge_m(
    *,
    distance_from_tx_m: float,
    total_distance_m: float,
    effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
) -> float:
    """Calculate effective Earth-curvature bulge ``d1 * d2 / (2 * k * R_earth)`` in meters."""

    d1 = distance_from_tx_m
    d2 = total_distance_m - distance_from_tx_m
    effective_radius_m = effective_earth_radius_factor * WGS84_MEAN_RADIUS_M
    return (d1 * d2) / (2.0 * effective_radius_m)


def first_fresnel_radius_m(
    *,
    distance_from_tx_m: float,
    total_distance_m: float,
    frequency_hz: float,
) -> float:
    """Calculate first Fresnel-zone radius ``r1 = sqrt(lambda * d1 * d2 / d)`` in meters."""

    wavelength_m = SPEED_OF_LIGHT_M_S / frequency_hz
    d1 = distance_from_tx_m
    d2 = total_distance_m - distance_from_tx_m
    return math.sqrt((wavelength_m * d1 * d2) / total_distance_m)


def calculate_fresnel_clearance(
    *,
    profile: TerrainProfile,
    frequency_hz: float,
    tx_antenna_height_m: float = 0.0,
    rx_antenna_height_m: float = 0.0,
    effective_earth_radius_factor: float | None = None,
) -> FresnelClearance:
    """Evaluate first Fresnel-zone and line-of-sight clearance across ``profile``.

    Uses effective Earth radius ``R_e = k * R_earth`` (WGS84 mean radius) and the
    exact SI wavelength ``lambda = c / frequency_hz``. When ``profile`` supplies
    only the two endpoint samples, a linearly interpolated midpoint sample at
    ``d / 2`` is evaluated so Earth-curvature bulge and Fresnel clearance are
    still computed accurately.
    """

    if not math.isfinite(frequency_hz) or frequency_hz <= 0.0:
        raise ModelValidationError(
            "frequency_hz must be strictly positive and finite",
            details={"frequency_hz": frequency_hz},
        )
    if (
        not math.isfinite(tx_antenna_height_m)
        or tx_antenna_height_m < 0.0
        or tx_antenna_height_m > MAX_ANTENNA_HEIGHT_M
    ):
        raise ModelValidationError(
            "tx_antenna_height_m is out of valid bounds",
            details={"tx_antenna_height_m": tx_antenna_height_m},
        )
    if (
        not math.isfinite(rx_antenna_height_m)
        or rx_antenna_height_m < 0.0
        or rx_antenna_height_m > MAX_ANTENNA_HEIGHT_M
    ):
        raise ModelValidationError(
            "rx_antenna_height_m is out of valid bounds",
            details={"rx_antenna_height_m": rx_antenna_height_m},
        )

    k_factor = (
        profile.effective_earth_radius_factor
        if effective_earth_radius_factor is None
        else effective_earth_radius_factor
    )
    if not math.isfinite(k_factor) or k_factor <= 0.0 or k_factor > MAX_EARTH_RADIUS_K_FACTOR:
        raise ModelValidationError(
            "effective_earth_radius_factor must lie in (0, 10]",
            details={"effective_earth_radius_factor": k_factor},
        )

    total_distance_m = profile.total_distance_m
    tx_ground_m = profile.samples[0].elevation_m
    rx_ground_m = profile.samples[-1].elevation_m
    tx_ant_elev_m = tx_ground_m + tx_antenna_height_m
    rx_ant_elev_m = rx_ground_m + rx_antenna_height_m

    interior_samples: list[tuple[float, float]] = [
        (sample.distance_m, sample.elevation_m) for sample in profile.samples[1:-1]
    ]
    if not interior_samples:
        # Evaluate midpoint linear elevation so 2-point flat-earth profiles work accurately.
        interior_samples.append((total_distance_m / 2.0, (tx_ground_m + rx_ground_m) / 2.0))

    worst_ratio = math.inf
    worst_clearance_m = math.inf
    worst_distance_m = 0.0
    worst_r1_m = 0.0

    for d1_m, terrain_elev_m in interior_samples:
        los_elev_m = tx_ant_elev_m + (rx_ant_elev_m - tx_ant_elev_m) * (d1_m / total_distance_m)
        bulge_m = earth_curvature_bulge_m(
            distance_from_tx_m=d1_m,
            total_distance_m=total_distance_m,
            effective_earth_radius_factor=k_factor,
        )
        clearance_m = los_elev_m - (terrain_elev_m + bulge_m)
        r1_m = first_fresnel_radius_m(
            distance_from_tx_m=d1_m,
            total_distance_m=total_distance_m,
            frequency_hz=frequency_hz,
        )
        ratio = clearance_m / r1_m
        if ratio < worst_ratio or (
            math.isclose(ratio, worst_ratio, rel_tol=1e-12, abs_tol=1e-12)
            and clearance_m < worst_clearance_m
        ):
            worst_ratio = ratio
            worst_clearance_m = clearance_m
            worst_distance_m = d1_m
            worst_r1_m = r1_m

    los_obstructed = worst_clearance_m < 0.0
    fresnel_obstructed = worst_ratio < FRESNEL_CLEARANCE_THRESHOLD_RATIO
    if los_obstructed:
        status: FresnelClearanceStatus = "los_obstructed"
    elif fresnel_obstructed:
        status = "partial_fresnel_obstruction"
    else:
        status = "clear"

    return FresnelClearance(
        zone_number=1,
        effective_earth_radius_factor=k_factor,
        tx_antenna_height_m=tx_antenna_height_m,
        rx_antenna_height_m=rx_antenna_height_m,
        tx_ground_elevation_m=tx_ground_m,
        rx_ground_elevation_m=rx_ground_m,
        min_clearance_m=worst_clearance_m,
        min_fresnel_ratio=worst_ratio,
        worst_sample_distance_m=worst_distance_m,
        first_fresnel_radius_at_worst_m=worst_r1_m,
        line_of_sight_obstructed=los_obstructed,
        fresnel_zone_obstructed=fresnel_obstructed,
        clearance_status=status,
        sample_count=len(profile.samples),
        provenance=profile.provenance,
    )
