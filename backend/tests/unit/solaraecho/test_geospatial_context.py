"""Unit tests for permitted DEM/land-cover import, caching, and path features (SE-P3-S04)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.features import (
    GeospatialLayerMetadata,
    LocalLandCoverAdapter,
    extract_clutter_path_features,
    extract_terrain_path_features,
    import_dem_tile,
    import_land_cover_tile,
    load_cache_catalog,
    load_cached_dem_adapter,
)
from app.solaraecho.schemas import GeographicCoordinates

TX = GeographicCoordinates(latitude=45.52, longitude=-122.68)
RX = GeographicCoordinates(latitude=45.60, longitude=-122.68)
RX_OUTSIDE = GeographicCoordinates(latitude=47.60, longitude=-122.33)


def _dem_meta() -> GeospatialLayerMetadata:
    return GeospatialLayerMetadata(
        layer_id="pdx_dem_30m",
        region_id="us_or_portland",
        layer_kind="dem_elevation",
        source_name="USGS_3DEP_Fixture",
        license="CC0-1.0",
        attribution="USGS 3DEP Public Domain Fixture",
        crs="EPSG:4326",
        vertical_datum="EGM96_MSL",
        resolution_m=30.0,
    )


def _clutter_meta() -> GeospatialLayerMetadata:
    return GeospatialLayerMetadata(
        layer_id="pdx_clutter_10m",
        region_id="us_or_portland",
        layer_kind="land_cover_clutter",
        source_name="ESA_WorldCover_Fixture",
        license="CC-BY-4.0",
        attribution="ESA WorldCover Synthetic Fixture",
        crs="EPSG:4326",
        resolution_m=10.0,
    )


class TestPermittedMetadataAndCacheImport:
    def test_rejects_unpermitted_non_epsg4326_or_missing_vertical_datum(self) -> None:
        with pytest.raises(ValidationError):
            GeospatialLayerMetadata(
                layer_id="bad_crs",
                region_id="us_or_portland",
                layer_kind="land_cover_clutter",
                source_name="Unknown",
                license="CC0-1.0",
                attribution="Attr",
                crs="EPSG:3857",
                resolution_m=10.0,
            )

        with pytest.raises(ValidationError):
            GeospatialLayerMetadata(
                layer_id="unpermitted",
                region_id="us_or_portland",
                layer_kind="land_cover_clutter",
                source_name="Proprietary",
                license="Proprietary",
                attribution="Attr",
                resolution_m=10.0,
                permit_verified=False,
            )

        with pytest.raises(ValidationError, match="vertical_datum is required"):
            GeospatialLayerMetadata(
                layer_id="dem_no_datum",
                region_id="us_or_portland",
                layer_kind="dem_elevation",
                source_name="USGS",
                license="CC0-1.0",
                attribution="USGS",
                resolution_m=30.0,
            )

    def test_imports_json_and_ascii_tiles_into_deterministic_cache_catalog(
        self, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "geo_cache"

        # 1. ESRI ASCII DEM grid (3x3 ridge across middle latitude 45.56)
        dem_asc = tmp_path / "pdx_ridge.asc"
        dem_asc.write_text(
            "\n".join(
                [
                    "ncols 3",
                    "nrows 3",
                    "xllcorner -122.75",
                    "yllcorner 45.50",
                    "cellsize 0.06",
                    "50 50 50",
                    "120 120 120",
                    "50 50 50",
                ]
            ),
            encoding="utf-8",
        )
        licensed_dem, dem_cached = import_dem_tile(
            dem_asc, cache_dir=cache_dir, metadata=_dem_meta()
        )
        assert dem_cached.is_file()
        assert licensed_dem.metadata.crs == "EPSG:4326"
        assert licensed_dem.metadata.license == "CC0-1.0"

        # 2. JSON land-cover grid (south half urban_medium_density, north half forest)
        clutter_json = tmp_path / "pdx_clutter.json"
        clutter_json.write_text(
            json.dumps(
                {
                    "tile_id": "pdx_clutter_01",
                    "lat_min": 45.50,
                    "lat_max": 45.62,
                    "lon_min": -122.75,
                    "lon_max": -122.63,
                    "classes": [
                        ["urban_medium_density", "urban_medium_density"],
                        ["forest_dense_vegetation", "forest_dense_vegetation"],
                    ],
                }
            ),
            encoding="utf-8",
        )
        clutter_tile, clutter_cached = import_land_cover_tile(
            clutter_json, cache_dir=cache_dir, metadata=_clutter_meta()
        )
        assert clutter_cached.is_file()
        assert clutter_tile.metadata.attribution == "ESA WorldCover Synthetic Fixture"

        # 3. Verify catalog persistence & integrity checks
        catalog = load_cache_catalog(cache_dir)
        assert len(catalog.entries) == 2
        assert {e.metadata.license for e in catalog.entries} == {"CC0-1.0", "CC-BY-4.0"}
        assert all(e.metadata.crs == "EPSG:4326" for e in catalog.entries)

        dem_adapter, dem_metas = load_cached_dem_adapter(cache_dir, region_id="us_or_portland")
        assert len(dem_adapter.tiles) == 1
        assert dem_metas[0].layer_id == "pdx_dem_30m"

        clutter_adapter = LocalLandCoverAdapter.from_cache(cache_dir, region_id="us_or_portland")
        assert len(clutter_adapter.tiles) == 1

        # 4. Path feature extraction on covered link
        terrain_feats = extract_terrain_path_features(
            origin=TX,
            destination=RX,
            frequency_hz=146_520_000.0,
            tx_height_agl_m=15.0,
            rx_height_agl_m=15.0,
            terrain_provider=dem_adapter,
            sample_count=17,
        )
        assert terrain_feats.terrain_available is True
        assert terrain_feats.license == "CC0-1.0"
        assert terrain_feats.max_elevation_m is not None
        assert terrain_feats.max_elevation_m > 115.0
        assert terrain_feats.elevation_std_m is not None
        assert terrain_feats.elevation_std_m > 0.0
        assert terrain_feats.line_of_sight_obstructed is True
        assert terrain_feats.obstructed_sample_fraction is not None
        assert terrain_feats.obstructed_sample_fraction > 0.0
        assert terrain_feats.max_obstruction_depth_m is not None
        assert terrain_feats.max_obstruction_depth_m > 0.0

        clutter_feats = extract_clutter_path_features(
            origin=TX,
            destination=RX,
            land_cover_adapter=clutter_adapter,
            sample_count=17,
        )
        assert clutter_feats.clutter_available is True
        assert clutter_feats.license == "CC-BY-4.0"
        assert math.isclose(sum(clutter_feats.clutter_fractions.values()), 1.0, abs_tol=1e-9)
        assert clutter_feats.urban_fraction is not None
        assert clutter_feats.vegetation_fraction is not None
        assert clutter_feats.urban_fraction > 0.0
        assert clutter_feats.vegetation_fraction > 0.0

        # 5. Uncovered region returns explicit unavailable flags with zero silent imputation
        uncovered_terrain = extract_terrain_path_features(
            origin=TX,
            destination=RX_OUTSIDE,
            frequency_hz=146_520_000.0,
            tx_height_agl_m=15.0,
            rx_height_agl_m=15.0,
            terrain_provider=dem_adapter,
            sample_count=9,
        )
        assert uncovered_terrain.terrain_available is False
        assert uncovered_terrain.min_clearance_m is None

        uncovered_clutter = extract_clutter_path_features(
            origin=TX,
            destination=RX_OUTSIDE,
            land_cover_adapter=clutter_adapter,
            sample_count=9,
        )
        assert uncovered_clutter.clutter_available is False
        assert uncovered_clutter.clutter_fractions == {}

        # 6. Tampered cached file triggers cache_integrity_error
        dem_cached.write_bytes(dem_cached.read_bytes() + b"\n")
        with pytest.raises(SolaraEchoError) as exc_info:
            load_cached_dem_adapter(cache_dir)
        assert exc_info.value.code == "cache_integrity_error"
