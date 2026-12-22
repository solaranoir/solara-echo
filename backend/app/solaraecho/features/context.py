"""Licensed geospatial DEM terrain and land-cover/clutter import & cache adapters (SE-P3-S04).

Enforces explicit license, attribution, spatial resolution, and WGS84
(``EPSG:4326``) CRS validation on every imported layer, persisting a
deterministic content-addressed ``catalog.json`` alongside cached tiles for
offline CI and field-benchmark reproducibility.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.solaraecho.data.schemas import SHA256_HEX_PATTERN
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.schemas import (
    MODEL_ID_PATTERN,
    FiniteFloat,
    GeographicCoordinates,
    _FrozenModel,
    _validate_non_empty_messages,
)
from app.solaraecho.terrain import ElevationGridTile, LocalElevationTileAdapter

LayerKind = Literal["dem_elevation", "land_cover_clutter", "building_footprints"]
ClutterClass = Literal[
    "water",
    "open_barren",
    "grassland_cropland",
    "forest_dense_vegetation",
    "suburban_low_density",
    "urban_medium_density",
    "dense_urban_highrise",
    "wetland_ice",
    "unknown",
]

# Standard integer land-cover codes supported when importing ESRI ASCII (.asc) grids.
DEFAULT_ASCII_CLUTTER_CODE_MAP: dict[int, ClutterClass] = {
    0: "unknown",
    10: "forest_dense_vegetation",
    20: "grassland_cropland",
    30: "grassland_cropland",
    40: "grassland_cropland",
    50: "urban_medium_density",
    51: "suburban_low_density",
    52: "dense_urban_highrise",
    60: "open_barren",
    70: "wetland_ice",
    80: "water",
    90: "wetland_ice",
}


class ContextLayerUnavailableError(SolaraEchoError):
    """Raised when a geospatial context layer lacks coverage for a requested coordinate."""

    default_code = "context_layer_unavailable"


def _require_non_empty(value: str, *, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must be a non-empty string")
    return stripped


class GeospatialLayerMetadata(_FrozenModel):
    """Validated license, CRS, resolution, and attribution metadata per imported region."""

    layer_id: str = Field(
        min_length=1,
        max_length=64,
        description="Stable lowercase slug identifying the imported layer.",
    )
    region_id: str = Field(
        min_length=1,
        max_length=64,
        description="Stable lowercase slug identifying the geographic region.",
    )
    layer_kind: LayerKind = Field(
        description=(
            "Geospatial layer category: dem_elevation, land_cover_clutter, or building_footprints."
        ),
    )
    source_name: str = Field(
        min_length=1,
        max_length=128,
        description=(
            "Authoritative source name (e.g. USGS_3DEP, ESA_WorldCover, synthetic_ci_fixture)."
        ),
    )
    license: str = Field(
        min_length=1,
        max_length=128,
        description=(
            "Explicit license or usage terms governing this layer (e.g. CC0-1.0, CC-BY-4.0)."
        ),
    )
    attribution: str = Field(
        min_length=1,
        max_length=256,
        description="Required attribution statement for the source dataset.",
    )
    crs: Literal["EPSG:4326"] = Field(
        default="EPSG:4326",
        description="Horizontal coordinate reference system (strictly WGS84 / EPSG:4326).",
    )
    vertical_datum: str | None = Field(
        default=None,
        max_length=64,
        description="Vertical datum (required when layer_kind == 'dem_elevation', e.g. EGM96_MSL).",
    )
    resolution_m: FiniteFloat = Field(
        gt=0.0,
        description="Nominal horizontal spatial resolution in meters (> 0).",
    )
    permit_verified: Literal[True] = Field(
        default=True,
        description="Explicit attestation that data license permits local import and caching.",
    )
    notes: tuple[str, ...] = Field(
        default=(),
        description="Optional processing or licensing notes.",
    )

    @field_validator("layer_id", "region_id")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        normalized = value.strip()
        if not MODEL_ID_PATTERN.match(normalized):
            raise ValueError(
                "Slug fields must start with a lowercase letter and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator("source_name", "license", "attribution")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        return _require_non_empty(value, field_name="metadata text field")

    @field_validator("vertical_datum")
    @classmethod
    def _strip_vertical_datum(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_non_empty_messages(value, field_name="notes", require_at_least_one=False)

    @model_validator(mode="after")
    def _validate_kind_requirements(self) -> GeospatialLayerMetadata:
        if self.layer_kind == "dem_elevation" and self.vertical_datum is None:
            raise ValueError("vertical_datum is required when layer_kind == 'dem_elevation'")
        return self


class LicensedElevationTile(_FrozenModel):
    """DEM elevation grid tile paired with mandatory license/CRS/attribution metadata."""

    tile: ElevationGridTile
    metadata: GeospatialLayerMetadata

    @model_validator(mode="after")
    def _validate_dem_consistency(self) -> LicensedElevationTile:
        if self.metadata.layer_kind != "dem_elevation":
            raise ValueError("LicensedElevationTile requires layer_kind == 'dem_elevation'")
        if self.tile.license is not None and self.tile.license != self.metadata.license:
            raise ValueError("tile.license must match metadata.license when both are specified")
        return self


class LandCoverGridTile(_FrozenModel):
    """Regular WGS84 land-cover/clutter classification grid tile.

    ``classes`` is indexed ``[row][col]`` south-to-north (``lat_min`` -> ``lat_max``)
    and west-to-east (``lon_min`` -> ``lon_max``).
    """

    tile_id: str = Field(min_length=1, max_length=128)
    lat_min: FiniteFloat = Field(ge=-90.0, le=90.0)
    lat_max: FiniteFloat = Field(ge=-90.0, le=90.0)
    lon_min: FiniteFloat = Field(ge=-180.0, le=180.0)
    lon_max: FiniteFloat = Field(ge=-180.0, le=180.0)
    classes: tuple[tuple[ClutterClass, ...], ...] = Field(
        description="2D south-to-north, west-to-east clutter class grid (>= 2x2).",
    )
    metadata: GeospatialLayerMetadata

    @model_validator(mode="after")
    def _validate_grid_and_metadata(self) -> LandCoverGridTile:
        if self.metadata.layer_kind != "land_cover_clutter":
            raise ValueError("LandCoverGridTile requires layer_kind == 'land_cover_clutter'")
        if self.lat_max <= self.lat_min:
            raise ValueError("lat_max must be strictly greater than lat_min")
        if self.lon_max <= self.lon_min:
            raise ValueError("lon_max must be strictly greater than lon_min")
        if len(self.classes) < 2:
            raise ValueError("LandCoverGridTile requires at least 2 latitude rows")
        col_count = len(self.classes[0])
        if col_count < 2:
            raise ValueError("LandCoverGridTile requires at least 2 longitude columns")
        for row in self.classes:
            if len(row) != col_count:
                raise ValueError("All rows in LandCoverGridTile.classes must have equal length")
        return self

    def contains(self, coords: GeographicCoordinates) -> bool:
        return (
            self.lat_min <= coords.latitude <= self.lat_max
            and self.lon_min <= coords.longitude <= self.lon_max
        )

    def sample_nearest(self, coords: GeographicCoordinates) -> ClutterClass:
        """Return the nearest clutter class cell for ``coords`` in WGS84."""

        if not self.contains(coords):
            raise ContextLayerUnavailableError(
                f"Coordinates ({coords.latitude:.6f}, {coords.longitude:.6f}) fall outside "
                f"land-cover tile '{self.tile_id}'",
                details={"tile_id": self.tile_id},
            )
        rows = len(self.classes)
        cols = len(self.classes[0])
        row_pos = ((coords.latitude - self.lat_min) / (self.lat_max - self.lat_min)) * (rows - 1)
        col_pos = ((coords.longitude - self.lon_min) / (self.lon_max - self.lon_min)) * (cols - 1)
        r_idx = min(rows - 1, max(0, int(math.floor(row_pos + 0.5))))
        c_idx = min(cols - 1, max(0, int(math.floor(col_pos + 0.5))))
        return self.classes[r_idx][c_idx]


class CacheCatalogEntry(_FrozenModel):
    """Single cached geospatial tile entry persisted in ``catalog.json``."""

    tile_id: str = Field(min_length=1, max_length=128)
    relative_path: str = Field(min_length=1, max_length=256)
    content_sha256: str
    metadata: GeospatialLayerMetadata

    @field_validator("content_sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        if not SHA256_HEX_PATTERN.match(value):
            raise ValueError("content_sha256 must be a 64-character lowercase hex SHA-256 digest")
        return value


class GeospatialCacheCatalog(_FrozenModel):
    """Deterministic manifest indexing all cached geospatial tiles in a local directory."""

    schema_version: Literal["0.1"] = "0.1"
    entries: tuple[CacheCatalogEntry, ...] = ()


def _parse_esri_ascii_grid(path: Path) -> tuple[float, float, float, float, list[list[float]]]:
    """Parse an ESRI ASCII Grid (.asc) in EPSG:4326 into south-to-north rows."""

    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    header: dict[str, float] = {}
    data_start = 0
    for idx, line in enumerate(lines):
        parts = line.split()
        if len(parts) == 2 and parts[0].lower() in {
            "ncols",
            "nrows",
            "xllcorner",
            "yllcorner",
            "xllcenter",
            "yllcenter",
            "cellsize",
            "nodata_value",
        }:
            header[parts[0].lower()] = float(parts[1])
            data_start = idx + 1
        else:
            break

    required = {"ncols", "nrows", "cellsize"}
    if not required.issubset(header):
        raise SolaraEchoError(
            f"ESRI ASCII grid {path.name} is missing required headers (ncols, nrows, cellsize)",
            code="invalid_geospatial_source",
        )
    ncols = int(header["ncols"])
    nrows = int(header["nrows"])
    cellsize = header["cellsize"]
    if ncols < 2 or nrows < 2 or cellsize <= 0.0:
        raise SolaraEchoError(
            f"ESRI ASCII grid {path.name} has invalid dimensions or cellsize",
            code="invalid_geospatial_source",
        )

    lon_min = header.get("xllcorner", header.get("xllcenter"))
    lat_min = header.get("yllcorner", header.get("yllcenter"))
    if lon_min is None or lat_min is None:
        raise SolaraEchoError(
            f"ESRI ASCII grid {path.name} requires xllcorner/yllcorner or xllcenter/yllcenter",
            code="invalid_geospatial_source",
        )
    lon_max = lon_min + cellsize * (ncols - 1)
    lat_max = lat_min + cellsize * (nrows - 1)
    nodata = header.get("nodata_value")

    raw_rows: list[list[float]] = []
    for row_line in lines[data_start:]:
        vals = [float(token) for token in row_line.split()]
        if len(vals) != ncols:
            raise SolaraEchoError(
                f"ESRI ASCII grid {path.name} row length {len(vals)} != ncols ({ncols})",
                code="invalid_geospatial_source",
            )
        if nodata is not None and any(math.isclose(v, nodata, abs_tol=1e-9) for v in vals):
            raise SolaraEchoError(
                f"ESRI ASCII grid {path.name} contains NODATA cells; fill or mask before import",
                code="geospatial_nodata_unsupported",
            )
        raw_rows.append(vals)

    if len(raw_rows) != nrows:
        raise SolaraEchoError(
            f"ESRI ASCII grid {path.name} row count {len(raw_rows)} != nrows ({nrows})",
            code="invalid_geospatial_source",
        )
    # ESRI ASCII grids store north-to-south; flip to south-to-north to match SolaraEcho grid order.
    south_to_north = list(reversed(raw_rows))
    return lat_min, lat_max, lon_min, lon_max, south_to_north


def upsert_cache_catalog(cache_dir: Path, entry: CacheCatalogEntry) -> GeospatialCacheCatalog:
    """Persist or update an entry in ``<cache_dir>/catalog.json`` deterministically."""

    catalog_path = cache_dir / "catalog.json"
    entries_by_path: dict[str, CacheCatalogEntry] = {}
    if catalog_path.is_file():
        existing = GeospatialCacheCatalog.model_validate(
            json.loads(catalog_path.read_text(encoding="utf-8"))
        )
        for item in existing.entries:
            entries_by_path[item.relative_path] = item
    entries_by_path[entry.relative_path] = entry
    ordered = tuple(entries_by_path[k] for k in sorted(entries_by_path))
    catalog = GeospatialCacheCatalog(entries=ordered)
    catalog_bytes = (
        json.dumps(catalog.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=True)
        + "\n"
    ).encode("utf-8")
    catalog_path.write_bytes(catalog_bytes)
    return catalog


def load_cache_catalog(cache_dir: Path) -> GeospatialCacheCatalog:
    """Load and validate ``<cache_dir>/catalog.json``."""

    catalog_path = cache_dir / "catalog.json"
    if not catalog_path.is_file():
        return GeospatialCacheCatalog(entries=())
    return GeospatialCacheCatalog.model_validate(
        json.loads(catalog_path.read_text(encoding="utf-8"))
    )


def import_dem_tile(
    source_path: Path,
    *,
    cache_dir: Path,
    metadata: GeospatialLayerMetadata,
) -> tuple[LicensedElevationTile, Path]:
    """Import a permitted DEM tile (JSON or ESRI ``.asc``) into the local cache."""

    if metadata.layer_kind != "dem_elevation":
        raise SolaraEchoError(
            "import_dem_tile requires metadata.layer_kind == 'dem_elevation'",
            code="invalid_layer_kind",
        )
    assert metadata.vertical_datum is not None

    suffix = source_path.suffix.lower()
    if suffix == ".json":
        raw = json.loads(source_path.read_text(encoding="utf-8"))
        if "tile" in raw and isinstance(raw["tile"], dict):
            tile_payload = dict(raw["tile"])
        else:
            tile_payload = dict(raw)
        tile_payload.setdefault("vertical_datum", metadata.vertical_datum)
        tile_payload.setdefault("resolution_m", metadata.resolution_m)
        tile_payload.setdefault("license", metadata.license)
        tile = ElevationGridTile.model_validate(tile_payload)
    elif suffix == ".asc":
        lat_min, lat_max, lon_min, lon_max, rows = _parse_esri_ascii_grid(source_path)
        tile = ElevationGridTile(
            tile_id=source_path.stem,
            lat_min=lat_min,
            lat_max=lat_max,
            lon_min=lon_min,
            lon_max=lon_max,
            elevations_m=tuple(tuple(row) for row in rows),
            vertical_datum=metadata.vertical_datum,
            resolution_m=metadata.resolution_m,
            license=metadata.license,
        )
    else:
        raise SolaraEchoError(
            f"Unsupported DEM tile format '{suffix}'; supported: .json, .asc",
            code="unsupported_file_format",
        )

    licensed = LicensedElevationTile(tile=tile, metadata=metadata)
    rel_path = Path("dem") / metadata.region_id / f"{tile.tile_id}.json"
    target = cache_dir / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload_bytes = (
        json.dumps(licensed.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=True)
        + "\n"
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
    return licensed, target


def import_land_cover_tile(
    source_path: Path,
    *,
    cache_dir: Path,
    metadata: GeospatialLayerMetadata,
    ascii_code_map: Mapping[int, ClutterClass] | None = None,
) -> tuple[LandCoverGridTile, Path]:
    """Import a permitted land-cover/clutter tile (JSON or ESRI ``.asc``) into local cache."""

    if metadata.layer_kind != "land_cover_clutter":
        raise SolaraEchoError(
            "import_land_cover_tile requires metadata.layer_kind == 'land_cover_clutter'",
            code="invalid_layer_kind",
        )

    suffix = source_path.suffix.lower()
    if suffix == ".json":
        raw = json.loads(source_path.read_text(encoding="utf-8"))
        tile = LandCoverGridTile.model_validate(
            {
                "tile_id": raw["tile_id"],
                "lat_min": raw["lat_min"],
                "lat_max": raw["lat_max"],
                "lon_min": raw["lon_min"],
                "lon_max": raw["lon_max"],
                "classes": raw["classes"],
                "metadata": metadata.model_dump(mode="json"),
            }
        )
    elif suffix == ".asc":
        lat_min, lat_max, lon_min, lon_max, rows = _parse_esri_ascii_grid(source_path)
        code_map = ascii_code_map if ascii_code_map is not None else DEFAULT_ASCII_CLUTTER_CODE_MAP
        mapped_rows: list[tuple[ClutterClass, ...]] = []
        for row in rows:
            mapped_row: list[ClutterClass] = []
            for val in row:
                code = int(round(val))
                if not math.isclose(val, float(code), abs_tol=1e-6) or code not in code_map:
                    raise SolaraEchoError(
                        f"Unknown land-cover integer code {val!r} in {source_path.name}",
                        code="invalid_clutter_code",
                    )
                mapped_row.append(code_map[code])
            mapped_rows.append(tuple(mapped_row))
        tile = LandCoverGridTile(
            tile_id=source_path.stem,
            lat_min=lat_min,
            lat_max=lat_max,
            lon_min=lon_min,
            lon_max=lon_max,
            classes=tuple(mapped_rows),
            metadata=metadata,
        )
    else:
        raise SolaraEchoError(
            f"Unsupported land-cover tile format '{suffix}'; supported: .json, .asc",
            code="unsupported_file_format",
        )

    rel_path = Path("land_cover") / metadata.region_id / f"{tile.tile_id}.json"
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


def load_cached_dem_adapter(
    cache_dir: Path,
    *,
    provider_id: str = "cached_dem",
    region_id: str | None = None,
) -> tuple[LocalElevationTileAdapter, tuple[GeospatialLayerMetadata, ...]]:
    """Load verified cached DEM tiles into a ``LocalElevationTileAdapter``."""

    catalog = load_cache_catalog(cache_dir)
    tiles: list[ElevationGridTile] = []
    metadatas: list[GeospatialLayerMetadata] = []
    for entry in catalog.entries:
        if entry.metadata.layer_kind != "dem_elevation":
            continue
        if region_id is not None and entry.metadata.region_id != region_id:
            continue
        tile_path = cache_dir / entry.relative_path
        raw_bytes = tile_path.read_bytes()
        if hashlib.sha256(raw_bytes).hexdigest() != entry.content_sha256:
            raise SolaraEchoError(
                f"Cached DEM tile SHA-256 mismatch for {entry.relative_path}",
                code="cache_integrity_error",
            )
        licensed = LicensedElevationTile.model_validate(json.loads(raw_bytes.decode("utf-8")))
        tiles.append(licensed.tile)
        metadatas.append(licensed.metadata)

    first_meta = metadatas[0] if metadatas else None
    adapter = LocalElevationTileAdapter(
        provider_id=provider_id,
        display_name="Cached Permitted DEM Elevation Tiles",
        tiles=tiles,
        vertical_datum=(
            first_meta.vertical_datum
            if first_meta is not None and first_meta.vertical_datum is not None
            else "EGM96_MSL"
        ),
        resolution_m=first_meta.resolution_m if first_meta is not None else None,
        license=first_meta.license if first_meta is not None else None,
    )
    return adapter, tuple(metadatas)


class LocalLandCoverAdapter:
    """Offline WGS84 land-cover/clutter sampling adapter backed by cached or in-memory tiles."""

    def __init__(
        self,
        *,
        adapter_id: str = "local_land_cover",
        tiles: Iterable[LandCoverGridTile] = (),
    ) -> None:
        self._adapter_id = adapter_id
        self._tiles: tuple[LandCoverGridTile, ...] = tuple(tiles)

    @classmethod
    def from_cache(
        cls,
        cache_dir: Path,
        *,
        adapter_id: str = "cached_land_cover",
        region_id: str | None = None,
    ) -> LocalLandCoverAdapter:
        catalog = load_cache_catalog(cache_dir)
        loaded: list[LandCoverGridTile] = []
        for entry in catalog.entries:
            if entry.metadata.layer_kind != "land_cover_clutter":
                continue
            if region_id is not None and entry.metadata.region_id != region_id:
                continue
            tile_path = cache_dir / entry.relative_path
            raw_bytes = tile_path.read_bytes()
            if hashlib.sha256(raw_bytes).hexdigest() != entry.content_sha256:
                raise SolaraEchoError(
                    f"Cached land-cover tile SHA-256 mismatch for {entry.relative_path}",
                    code="cache_integrity_error",
                )
            loaded.append(LandCoverGridTile.model_validate(json.loads(raw_bytes.decode("utf-8"))))
        return cls(adapter_id=adapter_id, tiles=loaded)

    @property
    def adapter_id(self) -> str:
        return self._adapter_id

    @property
    def tiles(self) -> tuple[LandCoverGridTile, ...]:
        return self._tiles

    @property
    def layer_metadata(self) -> tuple[GeospatialLayerMetadata, ...]:
        seen: dict[tuple[str, str], GeospatialLayerMetadata] = {}
        for tile in self._tiles:
            key = (tile.metadata.region_id, tile.metadata.layer_id)
            seen[key] = tile.metadata
        return tuple(seen[k] for k in sorted(seen))

    def sample_point(self, coords: GeographicCoordinates) -> tuple[ClutterClass, LandCoverGridTile]:
        for tile in self._tiles:
            if tile.contains(coords):
                return tile.sample_nearest(coords), tile
        raise ContextLayerUnavailableError(
            f"No land-cover tile covers coordinate ({coords.latitude:.6f}, {coords.longitude:.6f}) "
            f"in adapter '{self._adapter_id}'",
            details={"adapter_id": self._adapter_id, "loaded_tile_count": len(self._tiles)},
        )
