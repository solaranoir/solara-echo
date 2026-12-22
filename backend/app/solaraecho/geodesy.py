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


def _coords_to_unit_vector(coords: GeographicCoordinates) -> tuple[float, float, float]:
    lat = math.radians(coords.latitude)
    lon = math.radians(coords.longitude)
    cos_lat = math.cos(lat)
    return (
        cos_lat * math.cos(lon),
        cos_lat * math.sin(lon),
        math.sin(lat),
    )


def _unit_vector_to_coords(vec: tuple[float, float, float]) -> GeographicCoordinates:
    x, y, z = vec
    norm = math.sqrt(x * x + y * y + z * z)
    if norm == 0.0:
        return GeographicCoordinates(latitude=0.0, longitude=0.0)
    xn, yn, zn = x / norm, y / norm, max(-1.0, min(1.0, z / norm))
    lat_deg = math.degrees(math.asin(zn))
    lon_deg = math.degrees(math.atan2(yn, xn))
    lat_deg = max(-90.0, min(90.0, lat_deg))
    lon_deg = max(-180.0, min(180.0, lon_deg))
    return GeographicCoordinates(latitude=lat_deg, longitude=lon_deg)


def sample_geodesic_path(
    origin: GeographicCoordinates,
    destination: GeographicCoordinates,
    *,
    sample_count: int = 65,
) -> tuple[tuple[float, GeographicCoordinates], ...]:
    """Sample evenly spaced ``(distance_m, coordinates)`` waypoints along a path.

    Distances are scaled to the exact WGS84 Vincenty surface distance from ``0.0``
    to ``prediction_distance_m(origin, destination)``. Intermediate waypoints use
    great-circle spherical linear interpolation (SLERP), handling antimeridian
    crossings and high latitudes cleanly.
    """

    if isinstance(sample_count, bool) or sample_count < 2:
        raise ModelValidationError(
            "sample_count must be an integer >= 2",
            details={"sample_count": sample_count},
        )

    total_distance_m = prediction_distance_m(origin, destination)
    v0 = _coords_to_unit_vector(origin)
    v1 = _coords_to_unit_vector(destination)
    dot = max(-1.0, min(1.0, v0[0] * v1[0] + v0[1] * v1[1] + v0[2] * v1[2]))
    omega = math.acos(dot)
    sin_omega = math.sin(omega)

    # Deterministic orthogonal tangent axis for near-antipodal endpoints (sin_omega ≈ 0).
    if sin_omega < 1e-12:
        ref = (0.0, 0.0, 1.0) if abs(v0[2]) < 0.9 else (1.0, 0.0, 0.0)
        cx = v0[1] * ref[2] - v0[2] * ref[1]
        cy = v0[2] * ref[0] - v0[0] * ref[2]
        cz = v0[0] * ref[1] - v0[1] * ref[0]
        cnorm = math.sqrt(cx * cx + cy * cy + cz * cz)
        ortho = (cx / cnorm, cy / cnorm, cz / cnorm)
    else:
        ortho = (0.0, 0.0, 0.0)

    samples: list[tuple[float, GeographicCoordinates]] = []
    intervals = sample_count - 1
    for idx in range(sample_count):
        if idx == 0:
            samples.append((0.0, origin))
            continue
        if idx == intervals:
            samples.append((total_distance_m, destination))
            continue
        fraction = idx / intervals
        distance_m = total_distance_m * fraction
        if sin_omega < 1e-12:
            angle = math.pi * fraction
            vec = (
                math.cos(angle) * v0[0] + math.sin(angle) * ortho[0],
                math.cos(angle) * v0[1] + math.sin(angle) * ortho[1],
                math.cos(angle) * v0[2] + math.sin(angle) * ortho[2],
            )
        else:
            w0 = math.sin((1.0 - fraction) * omega) / sin_omega
            w1 = math.sin(fraction * omega) / sin_omega
            vec = (
                w0 * v0[0] + w1 * v1[0],
                w0 * v0[1] + w1 * v1[1],
                w0 * v0[2] + w1 * v1[2],
            )
        samples.append((distance_m, _unit_vector_to_coords(vec)))
    return tuple(samples)
