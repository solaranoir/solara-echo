"""Unit tests for building context adapter and versioned feature tables (SE-P3-S05)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.solaraecho.data import build_dataset_snapshot
from app.solaraecho.errors import SolaraEchoError
from app.solaraecho.features import (
    FEATURE_PIPELINE_VERSION,
    FeatureExtractionConfig,
    GeospatialLayerMetadata,
    LocalBuildingContextAdapter,
    LocalLandCoverAdapter,
    build_feature_table_snapshot,
    extract_building_path_features,
    import_building_tile,
    import_dem_tile,
    import_land_cover_tile,
    load_cached_dem_adapter,
    load_feature_table_snapshot,
    verify_feature_table_snapshot,
)
from app.solaraecho.schemas import GeographicCoordinates

TX_PDX = GeographicCoordinates(latitude=45.52, longitude=-122.68)
RX_PDX = GeographicCoordinates(latitude=45.58, longitude=-122.68)


def _obs_record(obs_id: str, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "observation_id": obs_id,
        "observed_at_utc": "2026-06-15T14:00:00Z",
        "tx_latitude": 45.52,
        "tx_longitude": -122.68,
        "rx_latitude": 45.58,
        "rx_longitude": -122.68,
        "frequency_mhz": 915.0,
        "tx_power_dbm": 30.0,
        "tx_antenna_gain_dbi": 2.0,
        "rx_antenna_gain_dbi": 0.0,
        "tx_height_agl_m": 20.0,
        "rx_height_agl_m": 2.0,
        "received_power_dbm": -72.0,
        "environment": "urban",
        "receiver_device_id": "rx-01",
        "calibration_status": "calibrated",
        "campaign_id": "pdx_urban_2026",
        "source_system": "field_drive_test",
        "measurement_conditions": "Clear sky urban corridor",
        "license": "CC-BY-4.0",
        "geographic_group": "us_or_pdx_core",
    }
    row.update(overrides)
    return row


def _setup_geospatial_cache(tmp_path: Path) -> Path:
    cache_dir = tmp_path / "geo_cache"

    dem_json = tmp_path / "pdx_dem.json"
    dem_json.write_text(
        json.dumps(
            {
                "tile_id": "pdx_dem_tile",
                "lat_min": 45.50,
                "lat_max": 45.62,
                "lon_min": -122.75,
                "lon_max": -122.60,
                "elevations_m": [[40.0, 40.0], [50.0, 50.0]],
            }
        ),
        encoding="utf-8",
    )
    import_dem_tile(
        dem_json,
        cache_dir=cache_dir,
        metadata=GeospatialLayerMetadata(
            layer_id="pdx_dem",
            region_id="us_or_pdx",
            layer_kind="dem_elevation",
            source_name="USGS_3DEP_Fixture",
            license="CC0-1.0",
            attribution="USGS Public Domain Fixture",
            vertical_datum="EGM96_MSL",
            resolution_m=30.0,
        ),
    )

    clutter_json = tmp_path / "pdx_clutter.json"
    clutter_json.write_text(
        json.dumps(
            {
                "tile_id": "pdx_clutter_tile",
                "lat_min": 45.50,
                "lat_max": 45.62,
                "lon_min": -122.75,
                "lon_max": -122.60,
                "classes": [
                    ["urban_medium_density", "urban_medium_density"],
                    ["dense_urban_highrise", "dense_urban_highrise"],
                ],
            }
        ),
        encoding="utf-8",
    )
    import_land_cover_tile(
        clutter_json,
        cache_dir=cache_dir,
        metadata=GeospatialLayerMetadata(
            layer_id="pdx_clutter",
            region_id="us_or_pdx",
            layer_kind="land_cover_clutter",
            source_name="ESA_WorldCover_Fixture",
            license="CC-BY-4.0",
            attribution="ESA Fixture",
            resolution_m=10.0,
        ),
    )

    # GeoJSON building across the TX->RX path (lat 45.54..45.56, lon -122.69..-122.67)
    bldg_geojson = tmp_path / "pdx_buildings.geojson"
    bldg_geojson.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "bbox": [-122.75, 45.50, -122.60, 45.62],
                "features": [
                    {
                        "type": "Feature",
                        "id": "tower-central",
                        "properties": {"height_m": 42.0, "roof_material": "concrete"},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-122.69, 45.54],
                                    [-122.67, 45.54],
                                    [-122.67, 45.56],
                                    [-122.69, 45.56],
                                    [-122.69, 45.54],
                                ]
                            ],
                        },
                    },
                    {
                        "type": "Feature",
                        "id": "off-path-warehouse",
                        "properties": {"height_m": 15.0},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-122.63, 45.54],
                                    [-122.61, 45.54],
                                    [-122.61, 45.56],
                                    [-122.63, 45.56],
                                    [-122.63, 45.54],
                                ]
                            ],
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    import_building_tile(
        bldg_geojson,
        cache_dir=cache_dir,
        metadata=GeospatialLayerMetadata(
            layer_id="pdx_buildings",
            region_id="us_or_pdx",
            layer_kind="building_footprints",
            source_name="Overture_Fixture",
            license="ODbL-1.0",
            attribution="Overture Buildings Synthetic Fixture",
            resolution_m=1.0,
        ),
    )
    return cache_dir


class TestBuildingContextAdapter:
    def test_geojson_import_intersects_path_building_and_flags_missing_coverage(
        self, tmp_path: Path
    ) -> None:
        cache_dir = _setup_geospatial_cache(tmp_path)
        adapter = LocalBuildingContextAdapter.from_cache(cache_dir, region_id="us_or_pdx")
        assert len(adapter.tiles) == 1

        covered = extract_building_path_features(
            origin=TX_PDX,
            destination=RX_PDX,
            building_adapter=adapter,
            sample_count=19,
        )
        assert covered.buildings_available is True
        assert covered.license == "ODbL-1.0"
        assert covered.intersected_building_count == 1
        assert math.isclose(covered.max_building_height_m or 0.0, 42.0)
        assert math.isclose(covered.mean_intersected_building_height_m or 0.0, 42.0)
        assert covered.building_path_coverage_fraction is not None
        assert covered.building_path_coverage_fraction > 0.0
        assert covered.tx_in_building is False
        assert covered.rx_in_building is False

        # Absent adapter -> explicit unavailable flag, zero silent imputation
        absent = extract_building_path_features(
            origin=TX_PDX,
            destination=RX_PDX,
            building_adapter=None,
            sample_count=19,
        )
        assert absent.buildings_available is False
        assert absent.intersected_building_count is None
        assert absent.max_building_height_m is None


class TestVersionedFeatureTablePipeline:
    def test_enriches_dataset_reproducibly_tracks_versions_and_guarantees_zero_leakage(
        self, tmp_path: Path
    ) -> None:
        cache_dir = _setup_geospatial_cache(tmp_path)
        dem_adapter, dem_metas = load_cached_dem_adapter(cache_dir, region_id="us_or_pdx")
        clutter_adapter = LocalLandCoverAdapter.from_cache(cache_dir, region_id="us_or_pdx")
        building_adapter = LocalBuildingContextAdapter.from_cache(cache_dir, region_id="us_or_pdx")

        # Dataset with 1 covered Portland observation + 1 uncovered Seattle observation
        src_full = tmp_path / "full.json"
        pdx_rec = _obs_record("obs-pdx-1")
        sea_rec = _obs_record(
            "obs-sea-2",
            observed_at_utc="2026-06-15T14:10:00Z",
            tx_latitude=47.60,
            tx_longitude=-122.33,
            rx_latitude=47.65,
            rx_longitude=-122.33,
            geographic_group="us_wa_seattle",
        )
        src_full.write_text(json.dumps([sea_rec, pdx_rec]), encoding="utf-8")

        ds_manifest, ds_dir = build_dataset_snapshot(
            dataset_id="pnw_urban",
            input_paths=[src_full],
            output_dir=tmp_path / "datasets",
        )

        cfg = FeatureExtractionConfig(sample_count=17)
        ft_m1, ft_dir1 = build_feature_table_snapshot(
            dataset_snapshot_dir=ds_dir,
            output_dir=tmp_path / "features_run1",
            terrain_provider=dem_adapter,
            terrain_metadata=dem_metas,
            land_cover_adapter=clutter_adapter,
            building_adapter=building_adapter,
            config=cfg,
        )
        ft_m2, ft_dir2 = build_feature_table_snapshot(
            dataset_snapshot_dir=ds_dir,
            output_dir=tmp_path / "features_run2",
            terrain_provider=dem_adapter,
            terrain_metadata=dem_metas,
            land_cover_adapter=clutter_adapter,
            building_adapter=building_adapter,
            config=cfg,
        )

        # Byte-identical reproducibility & version tracking
        assert ft_m1 == ft_m2
        assert ft_m1.dataset_version == ds_manifest.dataset_version
        assert ft_m1.feature_pipeline_version == FEATURE_PIPELINE_VERSION
        assert ft_m1.leakage_free_per_row is True
        assert ft_m1.empirical_accuracy_claimed is False
        assert ft_m1.context_layer_coverage == {
            "terrain_available_rows": 1,
            "clutter_available_rows": 1,
            "buildings_available_rows": 1,
        }
        assert (ft_dir1 / "features.jsonl").read_bytes() == (
            ft_dir2 / "features.jsonl"
        ).read_bytes()
        assert (ft_dir1 / "feature_manifest.json").read_bytes() == (
            ft_dir2 / "feature_manifest.json"
        ).read_bytes()

        loaded_manifest, rows = load_feature_table_snapshot(ft_dir1)
        assert loaded_manifest == ft_m1
        row_by_id = {row.observation_id: row for row in rows}
        assert row_by_id["obs-pdx-1"].missing_context_layers == ()
        assert row_by_id["obs-pdx-1"].buildings.intersected_building_count == 1

        # Uncovered Seattle row has explicit missing_context_layers and zero silent imputation
        assert row_by_id["obs-sea-2"].missing_context_layers == ("terrain", "clutter", "buildings")
        assert row_by_id["obs-sea-2"].terrain.terrain_available is False
        assert row_by_id["obs-sea-2"].clutter.clutter_available is False
        assert row_by_id["obs-sea-2"].buildings.buildings_available is False

        # Zero data leakage: building a 1-row dataset with only obs-pdx-1 yields identical features
        src_single = tmp_path / "single.json"
        src_single.write_text(json.dumps([pdx_rec]), encoding="utf-8")
        _, ds_single_dir = build_dataset_snapshot(
            dataset_id="pnw_single",
            input_paths=[src_single],
            output_dir=tmp_path / "datasets_single",
        )
        _, ft_single_dir = build_feature_table_snapshot(
            dataset_snapshot_dir=ds_single_dir,
            output_dir=tmp_path / "features_single",
            terrain_provider=dem_adapter,
            terrain_metadata=dem_metas,
            land_cover_adapter=clutter_adapter,
            building_adapter=building_adapter,
            config=cfg,
        )
        _, single_rows = load_feature_table_snapshot(ft_single_dir)
        assert len(single_rows) == 1
        assert single_rows[0].terrain == row_by_id["obs-pdx-1"].terrain
        assert single_rows[0].clutter == row_by_id["obs-pdx-1"].clutter
        assert single_rows[0].buildings == row_by_id["obs-pdx-1"].buildings
        assert single_rows[0].distance_m == row_by_id["obs-pdx-1"].distance_m

        # Tamper detection on feature table
        (ft_dir2 / "features.jsonl").write_bytes((ft_dir2 / "features.jsonl").read_bytes() + b"\n")
        with pytest.raises(SolaraEchoError) as exc_info:
            verify_feature_table_snapshot(ft_dir2)
        assert exc_info.value.code == "feature_table_integrity_error"
