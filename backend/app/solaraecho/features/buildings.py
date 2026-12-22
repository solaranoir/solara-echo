"""Optional permitted building footprint/height context adapter and path features (SE-P3-S05).

Supports offline import and local caching of licensed WGS84 (``EPSG:4326``)
building footprint polygons with rooftop heights from GeoJSON
``FeatureCollection`` or canonical JSON files. When building data is unavailable
for a region, returns explicit ``buildings_available=False`` fallback flags
rather than silently imputing zeros.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import Field, model_validator

from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.features.context import (
    CacheCatalogEntry,
    ContextLayerUnavailableError,
    GeospatialLayerMetadata,
    load_cache_catalog,
    upsert_cache_catalog,
)
from app.solaraecho.geodesy import sample_geodesic_path
from app.solaraecho.schemas import (
    FiniteFloat,
    GeographicCoordinates,
    StrictInt,
    _FrozenModel,
)

MAX_BUILDING_HEIGHT_M = 1_500.0


def _segments_intersect_2d(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
) -> bool:
    """Return True if 2D closed line segments ``a0-a1`` and ``b0-b1`` intersect."""

    def _orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def _on_segment(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> bool:
        return (
            min(p[0], r[0]) - 1e-12 <= q[0] <= max(p[0], r[0]) + 1e-12
            and min(p[1], r[1]) - 1e-12 <= q[1] <= max(p[1], r[1]) + 1e-12
        )

    o1 = _orient(a0, a1, b0)
    o2 = _orient(a0, a1, b1)
    o3 = _orient(b0, b1, a0)
    o4 = _orient(b0, b1, a1)

    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and (
        (o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)
    ):
        return True
    if abs(o1) <= 1e-12 and _on_segment(a0, b0, a1):
        return True
    if abs(o2) <= 1e-12 and _on_segment(a0, b1, a1):
        return True
    if abs(o3) <= 1e-12 and _on_segment(b0, a0, b1):
        return True
    return abs(o4) <= 1e-12 and _on_segment(b0, a1, b1)


class BuildingFootprint(_FrozenModel):
    """Single WGS84 building footprint polygon with rooftop height in meters."""

    building_id: str = Field(min_length=1, max_length=128)
    footprint_ring: tuple[GeographicCoordinates, ...] = Field(
        description="Ordered WGS84 exterior ring vertices (>= 3 distinct vertices).",
    )
    height_m: FiniteFloat = Field(
        gt=0.0,
        le=MAX_BUILDING_HEIGHT_M,
        description="Building rooftop height above local ground in meters.",
    )
    ground_elevation_m: FiniteFloat | None = Field(
        default=None,
        description="Optional base ground elevation above vertical datum in meters.",
    )
    roof_material: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _validate_polygon_ring(self) -> BuildingFootprint:
        vertices = self.footprint_ring
        if len(vertices) >= 4 and vertices[0] == vertices[-1]:
            vertices = vertices[:-1]
        if len(vertices) < 3:
            raise ValueError("BuildingFootprint requires at least 3 exterior polygon vertices")
        return self

    def _open_ring(self) -> tuple[GeographicCoordinates, ...]:
        if len(self.footprint_ring) >= 4 and self.footprint_ring[0] == self.footprint_ring[-1]:
            return self.footprint_ring[:-1]
        return self.footprint_ring

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Return ``(lat_min, lat_max, lon_min, lon_max)`` bounding box."""

        lats = [pt.latitude for pt in self.footprint_ring]
        lons = [pt.longitude for pt in self.footprint_ring]
        return min(lats), max(lats), min(lons), max(lons)

    def contains_point(self, coords: GeographicCoordinates) -> bool:
        """Return True if ``coords`` falls inside or on the boundary of this footprint."""

        lat_min, lat_max, lon_min, lon_max = self.bounds
        if not (lat_min <= coords.latitude <= lat_max and lon_min <= coords.longitude <= lon_max):
            return False

        ring = self._open_ring()
        inside = False
        px, py = coords.longitude, coords.latitude
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i].longitude, ring[i].latitude
            x2, y2 = ring[(i + 1) % n].longitude, ring[(i + 1) % n].latitude
            # Check exact boundary edge membership first.
            if _segments_intersect_2d((px, py), (px, py), (x1, y1), (x2, y2)):
                return True
            if (y1 > py) != (y2 > py):
                x_intersect = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
                if px < x_intersect:
                    inside = not inside
        return inside

    def segment_intersects(
        self,
        start: GeographicCoordinates,
        end: GeographicCoordinates,
    ) -> bool:
        """Return True if the straight WGS84 segment ``start -> end`` intersects this footprint."""

        lat_min, lat_max, lon_min, lon_max = self.bounds
        seg_lat_min = min(start.latitude, end.latitude)
        seg_lat_max = max(start.latitude, end.latitude)
        seg_lon_min = min(start.longitude, end.longitude)
        seg_lon_max = max(start.longitude, end.longitude)
        if (
            seg_lat_max < lat_min
            or seg_lat_min > lat_max
            or seg_lon_max < lon_min
            or seg_lon_min > lon_max
        ):
            return False
        if self.contains_point(start) or self.contains_point(end):
            return True
        ring = self._open_ring()
        p0 = (start.longitude, start.latitude)
        p1 = (end.longitude, end.latitude)
        n = len(ring)
        for i in range(n):
            e0 = (ring[i].longitude, ring[i].latitude)
            e1 = (ring[(i + 1) % n].longitude, ring[(i + 1) % n].latitude)
            if _segments_intersect_2d(p0, p1, e0, e1):
                return True
        return False


class BuildingLayerTile(_FrozenModel):
    """Permitted WGS84 building-footprint tile covering a rectangular bounding box."""

    tile_id: str = Field(min_length=1, max_length=128)
    lat_min: FiniteFloat = Field(ge=-90.0, le=90.0)
    lat_max: FiniteFloat = Field(ge=-90.0, le=90.0)
    lon_min: FiniteFloat = Field(ge=-180.0, le=180.0)
    lon_max: FiniteFloat = Field(ge=-180.0, le=180.0)
    buildings: tuple[BuildingFootprint, ...] = ()
    metadata: GeospatialLayerMetadata

    @model_validator(mode="after")
    def _validate_bounds_and_metadata(self) -> BuildingLayerTile:
        if self.metadata.layer_kind != "building_footprints":
            raise ValueError("BuildingLayerTile requires layer_kind == 'building_footprints'")
        if self.lat_max <= self.lat_min:
            raise ValueError("lat_max must be strictly greater than lat_min")
        if self.lon_max <= self.lon_min:
            raise ValueError("lon_max must be strictly greater than lon_min")
        return self

    def contains(self, coords: GeographicCoordinates) -> bool:
        return (
            self.lat_min <= coords.latitude <= self.lat_max
            and self.lon_min <= coords.longitude <= self.lon_max
        )


def _buildings_from_geojson(payload: dict[str, Any]) -> tuple[BuildingFootprint, ...]:
    features = payload.get("features")
    if not isinstance(features, list):
        raise SolaraEchoError(
            "GeoJSON building file must be a FeatureCollection with a 'features' list",
            code="invalid_geospatial_source",
        )
    footprints: list[BuildingFootprint] = []
    for idx, feat in enumerate(features):
        if not isinstance(feat, dict):
            raise SolaraEchoError(
                f"GeoJSON feature at index {idx} must be an object",
                code="invalid_geospatial_source",
            )
        geom = feat.get("geometry")
        props = feat.get("properties") or {}
        if not isinstance(geom, dict) or geom.get("type") != "Polygon":
            raise SolaraEchoError(
                f"GeoJSON building feature {idx} must have geometry.type == 'Polygon'",
                code="invalid_geospatial_source",
            )
        coords_rings = geom.get("coordinates")
        if not isinstance(coords_rings, list) or not coords_rings:
            raise SolaraEchoError(
                f"GeoJSON building feature {idx} is missing polygon exterior ring",
                code="invalid_geospatial_source",
            )
        ring_coords = tuple(
            GeographicCoordinates(latitude=float(pt[1]), longitude=float(pt[0]))
            for pt in coords_rings[0]
        )
        building_id = str(props.get("building_id") or feat.get("id") or f"bldg-{idx:04d}")
        if "height_m" not in props:
            raise SolaraEchoError(
                f"GeoJSON building feature '{building_id}' is missing required 'height_m' property",
                code="invalid_geospatial_source",
            )
        footprints.append(
            BuildingFootprint(
                building_id=building_id,
                footprint_ring=ring_coords,
                height_m=float(props["height_m"]),
                ground_elevation_m=(
                    float(props["ground_elevation_m"])
                    if props.get("ground_elevation_m") is not None
                    else None
                ),
                roof_material=props.get("roof_material"),
            )
        )
    footprints.sort(key=lambda item: item.building_id)
    return tuple(footprints)


def import_building_tile(
    source_path: Path,
    *,
    cache_dir: Path,
    metadata: GeospatialLayerMetadata,
    bounds: tuple[float, float, float, float] | None = None,
) -> tuple[BuildingLayerTile, Path]:
    """Import permitted building footprints (GeoJSON or canonical JSON) into local cache."""

    if metadata.layer_kind != "building_footprints":
        raise SolaraEchoError(
            "import_building_tile requires metadata.layer_kind == 'building_footprints'",
            code="invalid_layer_kind",
        )
    raw = json.loads(source_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and raw.get("type") == "FeatureCollection":
        buildings = _buildings_from_geojson(raw)
        if bounds is not None:
            lat_min, lat_max, lon_min, lon_max = bounds
        elif isinstance(raw.get("bbox"), list) and len(raw["bbox"]) == 4:
            # GeoJSON RFC 7946 bbox order: [west, south, east, north]
            lon_min, lat_min, lon_max, lat_max = (float(x) for x in raw["bbox"])
        elif buildings:
            all_bounds = [b.bounds for b in buildings]
            lat_min = min(b[0] for b in all_bounds)
            lat_max = max(b[1] for b in all_bounds)
            lon_min = min(b[2] for b in all_bounds)
            lon_max = max(b[3] for b in all_bounds)
        else:
            raise SolaraEchoError(
                "Empty GeoJSON FeatureCollection requires explicit bounds or bbox",
                code="invalid_geospatial_source",
            )
        tile = BuildingLayerTile(
            tile_id=source_path.stem,
            lat_min=lat_min,
            lat_max=lat_max,
            lon_min=lon_min,
            lon_max=lon_max,
            buildings=buildings,
            metadata=metadata,
        )
    else:
        tile = BuildingLayerTile.model_validate(
            {
                "tile_id": raw["tile_id"],
                "lat_min": raw["lat_min"],
                "lat_max": raw["lat_max"],
                "lon_min": raw["lon_min"],
                "lon_max": raw["lon_max"],
                "buildings": raw.get("buildings", []),
                "metadata": metadata.model_dump(mode="json"),
            }
        )

    rel_path = Path("buildings") / metadata.region_id / f"{tile.tile_id}.json"
    target = cache_dir / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload_bytes = (
        json.dumps(tile.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    target.write_bytes(payload_bytes)
    upsert_cache_catalog(
        cache_dir,
        CacheCatalogEntry(
            tile_id=tile.tile_id,
            relative_path=rel_path.as_posix(),
            content_sha256=hashlib.sha256(payload_bytes).hexdigest(),
            metadata=metadata,
        ),
    )
    return tile, target


class LocalBuildingContextAdapter:
    """Offline WGS84 building footprint and height adapter."""

    def __init__(
        self,
        *,
        adapter_id: str = "local_buildings",
        tiles: Iterable[BuildingLayerTile] = (),
    ) -> None:
        self._adapter_id = adapter_id
        self._tiles: tuple[BuildingLayerTile, ...] = tuple(tiles)

    @classmethod
    def from_cache(
        cls,
        cache_dir: Path,
        *,
        adapter_id: str = "cached_buildings",
        region_id: str | None = None,
    ) -> LocalBuildingContextAdapter:
        catalog = load_cache_catalog(cache_dir)
        loaded: list[BuildingLayerTile] = []
        for entry in catalog.entries:
            if entry.metadata.layer_kind != "building_footprints":
                continue
            if region_id is not None and entry.metadata.region_id != region_id:
                continue
            tile_path = cache_dir / entry.relative_path
            raw_bytes = tile_path.read_bytes()
            if hashlib.sha256(raw_bytes).hexdigest() != entry.content_sha256:
                raise SolaraEchoError(
                    f"Cached building tile SHA-256 mismatch for {entry.relative_path}",
                    code="cache_integrity_error",
                )
            loaded.append(BuildingLayerTile.model_validate(json.loads(raw_bytes.decode("utf-8"))))
        return cls(adapter_id=adapter_id, tiles=loaded)

    @property
    def adapter_id(self) -> str:
        return self._adapter_id

    @property
    def tiles(self) -> tuple[BuildingLayerTile, ...]:
        return self._tiles

    @property
    def layer_metadata(self) -> tuple[GeospatialLayerMetadata, ...]:
        seen: dict[tuple[str, str], GeospatialLayerMetadata] = {}
        for tile in self._tiles:
            seen[(tile.metadata.region_id, tile.metadata.layer_id)] = tile.metadata
        return tuple(seen[k] for k in sorted(seen))

    def tiles_covering_point(self, coords: GeographicCoordinates) -> tuple[BuildingLayerTile, ...]:
        matching = tuple(tile for tile in self._tiles if tile.contains(coords))
        if not matching:
            raise ContextLayerUnavailableError(
                f"No building layer tile covers coordinate "
                f"({coords.latitude:.6f}, {coords.longitude:.6f})",
                details={"adapter_id": self._adapter_id},
            )
        return matching


class BuildingPathFeatures(_FrozenModel):
    """Building intersection and height summary along a link with explicit fallback flag."""

    buildings_available: bool = Field(
        description="True when permitted building tiles covered the link; False otherwise.",
    )
    source_id: str | None = None
    license: str | None = None
    intersected_building_count: StrictInt | None = Field(default=None, ge=0)
    building_path_coverage_fraction: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)
    max_building_height_m: FiniteFloat | None = Field(default=None, ge=0.0)
    mean_intersected_building_height_m: FiniteFloat | None = Field(default=None, gt=0.0)
    tx_in_building: bool | None = None
    rx_in_building: bool | None = None

    @model_validator(mode="after")
    def _verify_availability_consistency(self) -> BuildingPathFeatures:
        if not self.buildings_available:
            fields = (
                self.intersected_building_count,
                self.building_path_coverage_fraction,
                self.max_building_height_m,
                self.mean_intersected_building_height_m,
                self.tx_in_building,
                self.rx_in_building,
            )
            if any(v is not None for v in fields):
                raise ValueError(
                    "Building metrics must be null when buildings_available is False "
                    "(no silent imputation)"
                )
        return self


def extract_building_path_features(
    *,
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
    building_adapter: LocalBuildingContextAdapter | None,
    sample_count: int = 65,
) -> BuildingPathFeatures:
    """Extract deterministic building intersection and height features along a geodesic path."""

    if building_adapter is None:
        return BuildingPathFeatures(buildings_available=False)

    waypoints = sample_geodesic_path(origin, destination, sample_count=sample_count)
    covered_tiles: dict[str, BuildingLayerTile] = {}
    try:
        for _, coords in waypoints:
            for tile in building_adapter.tiles_covering_point(coords):
                covered_tiles[tile.tile_id] = tile
    except ContextLayerUnavailableError:
        return BuildingPathFeatures(buildings_available=False)

    unique_buildings: dict[str, BuildingFootprint] = {}
    source_ids: set[str] = set()
    licenses: set[str] = set()
    for tile in covered_tiles.values():
        source_ids.add(tile.metadata.layer_id)
        licenses.add(tile.metadata.license)
        for bldg in tile.buildings:
            unique_buildings[bldg.building_id] = bldg

    intersected: list[BuildingFootprint] = []
    for bldg in unique_buildings.values():
        hit = False
        for idx in range(len(waypoints) - 1):
            if bldg.segment_intersects(waypoints[idx][1], waypoints[idx + 1][1]):
                hit = True
                break
        if hit:
            intersected.append(bldg)

    in_building_samples = 0
    for _, coords in waypoints:
        if any(bldg.contains_point(coords) for bldg in intersected):
            in_building_samples += 1

    tx_in = any(bldg.contains_point(origin) for bldg in unique_buildings.values())
    rx_in = any(bldg.contains_point(destination) for bldg in unique_buildings.values())
    max_height = max((b.height_m for b in intersected), default=0.0)
    mean_height = sum(b.height_m for b in intersected) / len(intersected) if intersected else None

    return BuildingPathFeatures(
        buildings_available=True,
        source_id=",".join(sorted(source_ids)),
        license=",".join(sorted(licenses)),
        intersected_building_count=len(intersected),
        building_path_coverage_fraction=in_building_samples / len(waypoints),
        max_building_height_m=max_height,
        mean_intersected_building_height_m=mean_height,
        tx_in_building=tx_in,
        rx_in_building=rx_in,
    )
