"""WGS84 geodesic surface distance calculation for SolaraEcho (SE-MVP-S04).

Uses Vincenty's inverse ellipsoidal geodesic formula on the WGS84 ellipsoid
(semi-major axis ``a = 6_378_137.0 m``, flattening ``f = 1 / 298.257223563``)
with an explicit IUGG mean-radius spherical Haversine fallback for near-antipodal
coordinate pairs where Vincenty's iteration may fail to converge.

This module has zero third-party dependencies beyond the Python standard library
and Pydantic schemas, consistent with ADR-001.
"""

from __future__ import annotations

import math

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.schemas import (
    METERS_PER_KM,
    GeographicCoordinates,
    _coordinates_are_coincident,
)

# WGS84 reference ellipsoid parameters (NIMA TR8350.2).
WGS84_SEMI_MAJOR_AXIS_M = 6_378_137.0
WGS84_FLATTENING = 1.0 / 298.257223563
WGS84_SEMI_MINOR_AXIS_M = WGS84_SEMI_MAJOR_AXIS_M * (1.0 - WGS84_FLATTENING)
# IUGG mean Earth radius (2a + b) / 3, used only as a near-antipodal fallback.
WGS84_MEAN_RADIUS_M = (2.0 * WGS84_SEMI_MAJOR_AXIS_M + WGS84_SEMI_MINOR_AXIS_M) / 3.0

_VINCENTY_TOLERANCE_RAD = 1e-12
_VINCENTY_MAX_ITERATIONS = 200


def _wrap_longitude_delta_rad(delta_lon_deg: float) -> float:
    """Wrap a longitude difference in degrees into the shortest arc ``[-pi, pi]``."""

    wrapped_deg = (delta_lon_deg + 180.0) % 360.0 - 180.0
    if wrapped_deg == -180.0 and delta_lon_deg > 0.0:
        wrapped_deg = 180.0
    return math.radians(wrapped_deg)


def _haversine_distance_m(
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
) -> float:
    """Spherical great-circle fallback distance in meters using the WGS84 mean radius."""

    lat1 = math.radians(origin.latitude)
    lat2 = math.radians(destination.latitude)
    dlat = lat2 - lat1
    dlon = _wrap_longitude_delta_rad(destination.longitude - origin.longitude)

    sin_half_dlat = math.sin(dlat / 2.0)
    sin_half_dlon = math.sin(dlon / 2.0)
    hav = sin_half_dlat * sin_half_dlat + math.cos(lat1) * math.cos(lat2) * (
        sin_half_dlon * sin_half_dlon
    )
    clamped = min(1.0, max(0.0, hav))
    central_angle = 2.0 * math.atan2(math.sqrt(clamped), math.sqrt(1.0 - clamped))
    return WGS84_MEAN_RADIUS_M * central_angle


def geodesic_distance_m(
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
) -> float:
    """Compute the WGS84 surface geodesic distance between two points in meters.

    - Returns ``0.0`` for coincident coordinates (including identical poles with
      differing longitudes and identical latitudes across the ``±180°`` antimeridian).
    - Handles antimeridian crossings via shortest-arc longitude wrapping.
    - Falls back to the IUGG mean-radius Haversine formula if Vincenty iteration
      does not converge on near-antipodal points.
    """

    if _coordinates_are_coincident(origin, destination):
        return 0.0

    lat1 = math.radians(origin.latitude)
    lat2 = math.radians(destination.latitude)
    lon_diff = _wrap_longitude_delta_rad(destination.longitude - origin.longitude)

    u1 = math.atan((1.0 - WGS84_FLATTENING) * math.tan(lat1))
    u2 = math.atan((1.0 - WGS84_FLATTENING) * math.tan(lat2))
    sin_u1 = math.sin(u1)
    cos_u1 = math.cos(u1)
    sin_u2 = math.sin(u2)
    cos_u2 = math.cos(u2)

    lam = lon_diff
    sin_sigma = 0.0
    cos_sigma = 0.0
    sigma = 0.0
    cos_sq_alpha = 0.0
    cos_2sigma_m = 0.0

    for _ in range(_VINCENTY_MAX_ITERATIONS):
        sin_lam = math.sin(lam)
        cos_lam = math.cos(lam)
        sin_sigma = math.hypot(
            cos_u2 * sin_lam,
            cos_u1 * sin_u2 - sin_u1 * cos_u2 * cos_lam,
        )
        if sin_sigma == 0.0:
            return 0.0
        cos_sigma = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = (cos_u1 * cos_u2 * sin_lam) / sin_sigma
        cos_sq_alpha = 1.0 - sin_alpha * sin_alpha
        if cos_sq_alpha == 0.0:
            # Equatorial geodesic: cos(2 * sigma_m) term vanishes.
            cos_2sigma_m = 0.0
        else:
            cos_2sigma_m = cos_sigma - (2.0 * sin_u1 * sin_u2) / cos_sq_alpha

        c_term = (
            (WGS84_FLATTENING / 16.0)
            * cos_sq_alpha
            * (4.0 + WGS84_FLATTENING * (4.0 - 3.0 * cos_sq_alpha))
        )
        lam_next = lon_diff + (1.0 - c_term) * WGS84_FLATTENING * sin_alpha * (
            sigma
            + c_term
            * sin_sigma
            * (cos_2sigma_m + c_term * cos_sigma * (-1.0 + 2.0 * cos_2sigma_m * cos_2sigma_m))
        )
        if abs(lam_next - lam) <= _VINCENTY_TOLERANCE_RAD:
            lam = lam_next
            break
        lam = lam_next
    else:
        return _haversine_distance_m(origin, destination)

    u_sq = (
        cos_sq_alpha
        * (
            WGS84_SEMI_MAJOR_AXIS_M * WGS84_SEMI_MAJOR_AXIS_M
            - WGS84_SEMI_MINOR_AXIS_M * WGS84_SEMI_MINOR_AXIS_M
        )
        / (WGS84_SEMI_MINOR_AXIS_M * WGS84_SEMI_MINOR_AXIS_M)
    )
    coeff_a = 1.0 + (u_sq / 16384.0) * (4096.0 + u_sq * (-768.0 + u_sq * (320.0 - 175.0 * u_sq)))
    coeff_b = (u_sq / 1024.0) * (256.0 + u_sq * (-128.0 + u_sq * (74.0 - 47.0 * u_sq)))
    delta_sigma = (
        coeff_b
        * sin_sigma
        * (
            cos_2sigma_m
            + (coeff_b / 4.0)
            * (
                cos_sigma * (-1.0 + 2.0 * cos_2sigma_m * cos_2sigma_m)
                - (coeff_b / 6.0)
                * cos_2sigma_m
                * (-3.0 + 4.0 * sin_sigma * sin_sigma)
                * (-3.0 + 4.0 * cos_2sigma_m * cos_2sigma_m)
            )
        )
    )
    return WGS84_SEMI_MINOR_AXIS_M * coeff_a * (sigma - delta_sigma)


def geodesic_distance_km(
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
) -> float:
    """Compute the WGS84 surface geodesic distance between two points in kilometers."""

    return geodesic_distance_m(origin, destination) / METERS_PER_KM


def prediction_distance_m(
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
) -> float:
    """Compute surface distance in meters for propagation prediction, rejecting zero distance."""

    distance = geodesic_distance_m(origin, destination)
    if not math.isfinite(distance) or distance <= 0.0:
        raise ModelValidationError(
            "Propagation prediction requires a strictly positive separation distance; "
            "origin and destination coordinates are coincident",
            code="zero_distance",
            details={
                "origin": {"latitude": origin.latitude, "longitude": origin.longitude},
                "destination": {
                    "latitude": destination.latitude,
                    "longitude": destination.longitude,
                },
            },
        )
    return distance
