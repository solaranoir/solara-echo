"""Unit tests for terrain providers, geodesic sampling, and Fresnel clearance (SE-P2-S02)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from app.solaraecho import (
    SPEED_OF_LIGHT_M_S,
    WGS84_MEAN_RADIUS_M,
    DeterministicFixtureTerrainProvider,
    ElevationGridTile,
    GeographicCoordinates,
    LocalElevationTileAdapter,
    ModelValidationError,
    PredictionRequest,
    PredictionService,
    ReceiverInput,
    TerrainDataUnavailableError,
    TerrainElevationSample,
    TerrainProfile,
    TerrainProfileConfig,
    TerrainProvider,
    TerrainProviderRegistry,
    TerrainSourceProvenance,
    TransmitterInput,
    UnknownTerrainProviderError,
    calculate_fresnel_clearance,
    earth_curvature_bulge_m,
    first_fresnel_radius_m,
    geodesic_distance_m,
    sample_geodesic_path,
)

TX_PORTLAND = GeographicCoordinates(latitude=45.5231, longitude=-122.6765)
RX_NORTH_10KM = GeographicCoordinates(latitude=45.613084, longitude=-122.6765)


class TestGeodesicSampling:
    def test_endpoints_and_monotonic_distances(self) -> None:
        samples = sample_geodesic_path(TX_PORTLAND, RX_NORTH_10KM, sample_count=11)
        assert len(samples) == 11
        assert samples[0] == (0.0, TX_PORTLAND)
        assert samples[-1][1] == RX_NORTH_10KM
        expected_total = geodesic_distance_m(TX_PORTLAND, RX_NORTH_10KM)
        assert math.isclose(samples[-1][0], expected_total, rel_tol=1e-12)
        distances = [d for d, _ in samples]
        assert distances == sorted(distances)

    def test_handles_antimeridian_crossing_smoothly(self) -> None:
        west = GeographicCoordinates(latitude=0.0, longitude=179.5)
        east = GeographicCoordinates(latitude=0.0, longitude=-179.5)
        samples = sample_geodesic_path(west, east, sample_count=5)
        midpoint_coords = samples[2][1]
        assert abs(midpoint_coords.latitude) < 1e-6
        assert abs(abs(midpoint_coords.longitude) - 180.0) < 1e-6


class TestAnalyticalFresnelFixtures:
    """Independent closed-form Fresnel and Earth-curvature fixtures."""

    def test_flat_earth_10km_at_146_52_mhz_partial_and_clear_regimes(self) -> None:
        # Independent closed-form values at d = 10,000 m, f = 146.52 MHz, k = 4/3:
        #   lambda = 299792458 / 146.52e6 = 2.046085571935572 m
        #   midpoint bulge = (5000 * 5000) / (2 * (4/3) * 6371008.7714150598) ≈ 1.4715095 m
        #   midpoint r1 = sqrt(lambda * 5000 * 5000 / 10000) ≈ 71.5207238 m
        d_m = 10_000.0
        f_hz = 146_520_000.0
        k = 4.0 / 3.0
        expected_bulge = (5_000.0 * 5_000.0) / (2.0 * k * WGS84_MEAN_RADIUS_M)
        expected_r1 = math.sqrt((SPEED_OF_LIGHT_M_S / f_hz) * 5_000.0 * 5_000.0 / d_m)

        profile = TerrainProfile(
            samples=(
                TerrainElevationSample(distance_m=0.0, elevation_m=0.0),
                TerrainElevationSample(distance_m=5_000.0, elevation_m=0.0),
                TerrainElevationSample(distance_m=d_m, elevation_m=0.0),
            ),
            provenance=TerrainSourceProvenance(
                source_id="flat_10km", source_kind="deterministic_fixture"
            ),
            effective_earth_radius_factor=k,
        )

        # 30 m antennas: positive clearance (28.53 m), but 28.53 / 71.52 = 0.399 < 0.6 -> partial
        partial = calculate_fresnel_clearance(
            profile=profile,
            frequency_hz=f_hz,
            tx_antenna_height_m=30.0,
            rx_antenna_height_m=30.0,
        )
        assert math.isclose(partial.min_clearance_m, 30.0 - expected_bulge, abs_tol=1e-6)
        assert math.isclose(partial.first_fresnel_radius_at_worst_m, expected_r1, abs_tol=1e-6)
        assert math.isclose(
            partial.min_fresnel_ratio, (30.0 - expected_bulge) / expected_r1, abs_tol=1e-6
        )
        assert partial.line_of_sight_obstructed is False
        assert partial.fresnel_zone_obstructed is True
        assert partial.clearance_status == "partial_fresnel_obstruction"

        # 80 m antennas: 78.53 / 71.52 = 1.098 >= 0.6 -> clear
        clear = calculate_fresnel_clearance(
            profile=profile,
            frequency_hz=f_hz,
            tx_antenna_height_m=80.0,
            rx_antenna_height_m=80.0,
        )
        assert clear.line_of_sight_obstructed is False
        assert clear.fresnel_zone_obstructed is False
        assert clear.clearance_status == "clear"
        assert math.isclose(clear.min_clearance_m, 80.0 - expected_bulge, abs_tol=1e-6)

    def test_two_point_flat_earth_profile_evaluates_midpoint_bulge(self) -> None:
        profile = TerrainProfile(
            samples=(
                TerrainElevationSample(distance_m=0.0, elevation_m=50.0),
                TerrainElevationSample(distance_m=20_000.0, elevation_m=50.0),
            ),
            provenance=TerrainSourceProvenance(
                source_id="flat_2pt", source_kind="deterministic_fixture"
            ),
        )
        bulge = earth_curvature_bulge_m(distance_from_tx_m=10_000.0, total_distance_m=20_000.0)
        r1 = first_fresnel_radius_m(
            distance_from_tx_m=10_000.0,
            total_distance_m=20_000.0,
            frequency_hz=915_000_000.0,
        )
        res = calculate_fresnel_clearance(
            profile=profile,
            frequency_hz=915_000_000.0,
            tx_antenna_height_m=25.0,
            rx_antenna_height_m=25.0,
        )
        assert math.isclose(res.worst_sample_distance_m, 10_000.0, abs_tol=1e-6)
        assert math.isclose(res.min_clearance_m, 25.0 - bulge, abs_tol=1e-6)
        assert math.isclose(res.first_fresnel_radius_at_worst_m, r1, abs_tol=1e-6)
        # 19.11 m / 40.47 m ≈ 0.472 < 0.6 -> partial first Fresnel obstruction
        assert res.clearance_status == "partial_fresnel_obstruction"

        # Raising masts to 35 m gives (35 - 5.89) / 40.47 ≈ 0.719 >= 0.6 -> clear
        clear_res = calculate_fresnel_clearance(
            profile=profile,
            frequency_hz=915_000_000.0,
            tx_antenna_height_m=35.0,
            rx_antenna_height_m=35.0,
        )
        assert clear_res.clearance_status == "clear"

    def test_single_knife_edge_obstacle_matches_independent_formula(self) -> None:
        # 10 km link at 915 MHz, TX=100 m ground + 20 m mast (120 m), RX=100 m + 40 m mast (140 m)
        # Knife-edge ridge at d1 = 2,500 m (25% of path), ridge elevation = 150 m MSL
        # LOS height at 2,500 m = 120 + 0.25 * (140 - 120) = 125.0 m
        # Bulge at 2,500 m (d2 = 7,500 m, k = 4/3) = (2500 * 7500) / (2 * 4/3 * R_earth)
        # Clearance = 125.0 - (150.0 + bulge) < 0 -> los_obstructed
        d_m = 10_000.0
        d1 = 2_500.0
        d2 = 7_500.0
        f_hz = 915_000_000.0
        k = 4.0 / 3.0
        expected_bulge = (d1 * d2) / (2.0 * k * WGS84_MEAN_RADIUS_M)
        expected_clearance = 125.0 - (150.0 + expected_bulge)
        expected_r1 = math.sqrt((SPEED_OF_LIGHT_M_S / f_hz) * d1 * d2 / d_m)

        provider = DeterministicFixtureTerrainProvider(
            provider_id="fixture_knife_edge",
            base_elevation_m=100.0,
            obstacle_fraction=0.25,
            obstacle_height_m=50.0,
        )
        assert isinstance(provider, TerrainProvider)
        profile = provider.sample_profile(TX_PORTLAND, RX_NORTH_10KM, sample_count=41)
        actual_d = profile.total_distance_m
        scale = actual_d / d_m

        res = calculate_fresnel_clearance(
            profile=profile,
            frequency_hz=f_hz,
            tx_antenna_height_m=20.0,
            rx_antenna_height_m=40.0,
        )
        assert res.line_of_sight_obstructed is True
        assert res.fresnel_zone_obstructed is True
        assert res.clearance_status == "los_obstructed"
        assert math.isclose(res.worst_sample_distance_m, 0.25 * actual_d, rel_tol=1e-6)
        assert math.isclose(res.min_clearance_m, expected_clearance, abs_tol=0.01)
        assert math.isclose(
            res.first_fresnel_radius_at_worst_m, expected_r1 * math.sqrt(scale), abs_tol=0.05
        )


class TestLocalElevationTileAdapterAndServiceDegradation:
    def test_tile_adapter_bilinear_interpolation_from_json_directory(self, tmp_path: Path) -> None:
        # Sloped planar tile: elevation(lat, lon) = 100 + 200*(lat - 45.5) + 50*(lon + 122.8)
        lat_min, lat_max = 45.5, 45.7
        lon_min, lon_max = -122.8, -122.6
        tile_dict = {
            "tile_id": "oregon_test_tile",
            "lat_min": lat_min,
            "lat_max": lat_max,
            "lon_min": lon_min,
            "lon_max": lon_max,
            "elevations_m": [
                [100.0, 110.0],
                [140.0, 150.0],
            ],
            "vertical_datum": "EGM96_MSL",
            "resolution_m": 30.0,
            "license": "CC0-1.0",
        }
        (tmp_path / "oregon_test.json").write_text(json.dumps(tile_dict), encoding="utf-8")

        adapter = LocalElevationTileAdapter(tile_directory=tmp_path)
        assert isinstance(adapter, TerrainProvider)
        assert len(adapter.tiles) == 1

        profile = adapter.sample_profile(TX_PORTLAND, RX_NORTH_10KM, sample_count=5)
        assert profile.provenance.source_kind == "elevation_tile_grid"
        assert profile.provenance.license == "CC0-1.0"
        assert len(profile.samples) == 5

        for sample in profile.samples:
            assert sample.coordinates is not None
            expected = (
                100.0
                + 200.0 * (sample.coordinates.latitude - lat_min)
                + 50.0 * (sample.coordinates.longitude - lon_min)
            )
            assert math.isclose(sample.elevation_m, expected, abs_tol=1e-6)

    def test_missing_elevation_tile_degrades_cleanly_in_prediction_service(self) -> None:
        # Tile covers only Japan; Portland path has no coverage -> graceful degradation
        far_tile = ElevationGridTile(
            tile_id="tokyo_only",
            lat_min=35.0,
            lat_max=36.0,
            lon_min=139.0,
            lon_max=140.0,
            elevations_m=((10.0, 10.0), (10.0, 10.0)),
        )
        adapter = LocalElevationTileAdapter(provider_id="local_tiles", tiles=(far_tile,))
        with pytest.raises(TerrainDataUnavailableError):
            adapter.sample_profile(TX_PORTLAND, RX_NORTH_10KM, sample_count=5)

        terrain_registry = TerrainProviderRegistry((adapter,))
        service = PredictionService(terrain_registry=terrain_registry)
        response = service.predict(
            PredictionRequest(
                model_id="fspl",
                transmitter=TransmitterInput(
                    coordinates=TX_PORTLAND, power_dbm=37.0, antenna_height_m=30.0
                ),
                receiver=ReceiverInput(coordinates=RX_NORTH_10KM, antenna_height_m=30.0),
                frequency_mhz=146.52,
                terrain=TerrainProfileConfig(provider_id="local_tiles", sample_count=9),
            )
        )
        assert response.terrain_clearance_m is None
        assert response.fresnel_clearance is None
        assert "terrain_clearance_m" in {m.name for m in response.unsupported_metrics}
        assert any("Terrain elevation data unavailable" in w for w in response.warnings)

    def test_service_activates_terrain_clearance_and_rejects_mismatched_inline_profile(
        self,
    ) -> None:
        service = PredictionService()
        ok = service.predict(
            PredictionRequest(
                model_id="fspl",
                transmitter=TransmitterInput(
                    coordinates=TX_PORTLAND, power_dbm=37.0, antenna_height_m=80.0
                ),
                receiver=ReceiverInput(coordinates=RX_NORTH_10KM, antenna_height_m=80.0),
                frequency_mhz=146.52,
                terrain=TerrainProfileConfig(provider_id="fixture_flat_earth", sample_count=17),
            )
        )
        assert ok.fresnel_clearance is not None
        assert ok.terrain_clearance_m == ok.fresnel_clearance.min_clearance_m
        assert ok.fresnel_clearance.clearance_status == "clear"
        assert "terrain_clearance_m" not in {m.name for m in ok.unsupported_metrics}

        # Unknown provider -> UnknownTerrainProviderError
        with pytest.raises(UnknownTerrainProviderError):
            service.predict(
                PredictionRequest(
                    model_id="fspl",
                    transmitter=TransmitterInput(coordinates=TX_PORTLAND, power_dbm=37.0),
                    receiver=ReceiverInput(coordinates=RX_NORTH_10KM),
                    frequency_mhz=146.52,
                    terrain=TerrainProfileConfig(provider_id="no_such_provider"),
                )
            )

        # Inline profile whose length mismatches the 10 km link -> ModelValidationError
        mismatched = TerrainProfile(
            samples=(
                TerrainElevationSample(distance_m=0.0, elevation_m=0.0),
                TerrainElevationSample(distance_m=500.0, elevation_m=0.0),
            ),
            provenance=TerrainSourceProvenance(source_id="short", source_kind="inline_profile"),
        )
        with pytest.raises(ModelValidationError, match="does not match WGS84 link distance"):
            service.predict(
                PredictionRequest(
                    model_id="fspl",
                    transmitter=TransmitterInput(coordinates=TX_PORTLAND, power_dbm=37.0),
                    receiver=ReceiverInput(coordinates=RX_NORTH_10KM),
                    frequency_mhz=146.52,
                    terrain=TerrainProfileConfig(profile=mismatched),
                )
            )
