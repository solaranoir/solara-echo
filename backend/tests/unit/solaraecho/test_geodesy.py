"""Unit tests for WGS84 geodesic distance calculation (SE-MVP-S04)."""

from __future__ import annotations

import math

import pytest

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.geodesy import (
    geodesic_distance_km,
    geodesic_distance_m,
    prediction_distance_m,
)
from app.solaraecho.schemas import GeographicCoordinates


class TestGeodesicDistanceFixtures:
    @pytest.mark.parametrize(
        ("origin", "destination", "expected_m", "tolerance_m"),
        [
            # 1 degree along the WGS84 equator: 2*pi*a/360 = 111_319.49079 m.
            (
                GeographicCoordinates(latitude=0.0, longitude=0.0),
                GeographicCoordinates(latitude=0.0, longitude=1.0),
                111_319.49,
                0.1,
            ),
            # 1 degree along a meridian from equator to 1 deg N on WGS84: 110_574.39 m.
            (
                GeographicCoordinates(latitude=0.0, longitude=0.0),
                GeographicCoordinates(latitude=1.0, longitude=0.0),
                110_574.39,
                0.1,
            ),
            # WGS84 quarter meridian from Equator to North Pole: 10_001_965.7293 m.
            (
                GeographicCoordinates(latitude=0.0, longitude=0.0),
                GeographicCoordinates(latitude=90.0, longitude=0.0),
                10_001_965.729,
                0.05,
            ),
            # Short terrestrial ~5 km VHF link along a meridian near 45 deg N.
            (
                GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
                GeographicCoordinates(latitude=45.568092, longitude=-122.6765),
                5_000.52,
                0.05,
            ),
            # London (51.5074, -0.1278) to Paris (48.8566, 2.3522): WGS84 ellipsoid ~343.92 km.
            (
                GeographicCoordinates(latitude=51.5074, longitude=-0.1278),
                GeographicCoordinates(latitude=48.8566, longitude=2.3522),
                343_923.12,
                1.0,
            ),
            # New York JFK (40.6413, -73.7781) to London LHR (51.4700, -0.4543): ~5_554.5 km.
            (
                GeographicCoordinates(latitude=40.6413, longitude=-73.7781),
                GeographicCoordinates(latitude=51.4700, longitude=-0.4543),
                5_554_500.0,
                500.0,
            ),
        ],
    )
    def test_known_wgs84_distance_fixtures(
        self,
        origin: GeographicCoordinates,
        destination: GeographicCoordinates,
        expected_m: float,
        tolerance_m: float,
    ) -> None:
        actual_m = geodesic_distance_m(origin, destination)
        assert abs(actual_m - expected_m) <= tolerance_m
        assert math.isclose(geodesic_distance_km(origin, destination), actual_m / 1_000.0)

    def test_antimeridian_crossing_takes_shortest_arc(self) -> None:
        # 1 degree across the antimeridian on the equator equals 1 degree from 0 to 1.
        west = GeographicCoordinates(latitude=0.0, longitude=179.5)
        east = GeographicCoordinates(latitude=0.0, longitude=-179.5)
        cross_seam = geodesic_distance_m(west, east)
        reference = geodesic_distance_m(
            GeographicCoordinates(latitude=0.0, longitude=0.0),
            GeographicCoordinates(latitude=0.0, longitude=1.0),
        )
        assert math.isclose(cross_seam, reference, rel_tol=1e-9, abs_tol=1e-6)

        # Mid-latitude antimeridian crossing (Fiji region): 0.2 deg at -16.5 deg lat.
        fiji_a = GeographicCoordinates(latitude=-16.5, longitude=179.9)
        fiji_b = GeographicCoordinates(latitude=-16.5, longitude=-179.9)
        assert 21_000.0 < geodesic_distance_m(fiji_a, fiji_b) < 22_000.0

    def test_symmetry_and_antipodal_fallback(self) -> None:
        portland = GeographicCoordinates(latitude=45.5231, longitude=-122.6765)
        tokyo = GeographicCoordinates(latitude=35.6762, longitude=139.6503)
        assert math.isclose(
            geodesic_distance_m(portland, tokyo),
            geodesic_distance_m(tokyo, portland),
            rel_tol=1e-12,
        )

        # Exact equatorial antipodes trigger the spherical fallback gracefully.
        antipode_dist = geodesic_distance_m(
            GeographicCoordinates(latitude=0.0, longitude=0.0),
            GeographicCoordinates(latitude=0.0, longitude=180.0),
        )
        assert math.isfinite(antipode_dist)
        assert 19_900_000.0 < antipode_dist < 20_100_000.0

    @pytest.mark.parametrize(
        ("origin", "destination"),
        [
            (
                GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
                GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
            ),
            (
                GeographicCoordinates(latitude=90.0, longitude=0.0),
                GeographicCoordinates(latitude=90.0, longitude=135.0),
            ),
            (
                GeographicCoordinates(latitude=-90.0, longitude=-45.0),
                GeographicCoordinates(latitude=-90.0, longitude=90.0),
            ),
            (
                GeographicCoordinates(latitude=25.0, longitude=-180.0),
                GeographicCoordinates(latitude=25.0, longitude=180.0),
            ),
        ],
    )
    def test_coincident_coordinates_return_zero_and_are_rejected_for_prediction(
        self,
        origin: GeographicCoordinates,
        destination: GeographicCoordinates,
    ) -> None:
        assert geodesic_distance_m(origin, destination) == 0.0
        with pytest.raises(ModelValidationError) as exc_info:
            prediction_distance_m(origin, destination)
        assert exc_info.value.code == "zero_distance"
