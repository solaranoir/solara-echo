"""Shared terrestrial RF applicability checks for SolaraEcho models (SE-P2-S03).

Provides reusable, non-fatal scientific applicability advisories across
registered terrestrial propagation models:
- Far-field check (``distance_m < 10 * wavelength_m``)
- Frequency-band applicability checks (HF ``< 30 MHz`` skywave/groundwave and
  sub-THz ``> 100 GHz`` atmospheric absorption)
- Smooth-Earth radio-horizon distance (``sqrt(2 * k * R_e * h_tx) + sqrt(2 * k * R_e * h_rx)``)
  when antenna heights are provided, or a 50 km surface-path advisory when omitted
- Terrain line-of-sight (LOS) and 60% first Fresnel-zone obstruction checks when
  ``fresnel_clearance`` has been computed
"""

from __future__ import annotations

import math

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.geodesy import WGS84_MEAN_RADIUS_M
from app.solaraecho.schemas import (
    DEFAULT_EARTH_RADIUS_K_FACTOR,
    MAX_ANTENNA_HEIGHT_M,
    MAX_EARTH_RADIUS_K_FACTOR,
    METERS_PER_KM,
    PropagationPathInput,
)

# Exact SI speed of light in vacuum (m/s).
_SPEED_OF_LIGHT_M_S = 299_792_458.0

# Shared terrestrial advisory thresholds.
HF_UPPER_MHZ = 30.0
SUB_THZ_LOWER_MHZ = 100_000.0
NEAR_FIELD_WAVELENGTH_MULTIPLE = 10.0
LONG_TERRESTRIAL_PATH_KM = 50.0


def radio_horizon_distance_m(
    *,
    tx_height_m: float,
    rx_height_m: float,
    effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
) -> float:
    """Compute smooth-Earth terrestrial radio horizon distance in meters.

    Uses ``d_horizon = sqrt(2 * k * R_earth * h_tx) + sqrt(2 * k * R_earth * h_rx)``
    with the WGS84 IUGG mean radius ``R_earth``.
    """

    if (
        isinstance(tx_height_m, bool)
        or not math.isfinite(tx_height_m)
        or tx_height_m < 0.0
        or tx_height_m > MAX_ANTENNA_HEIGHT_M
    ):
        raise ModelValidationError(
            "tx_height_m must be finite and within [0, 50000] m",
            details={"tx_height_m": tx_height_m},
        )
    if (
        isinstance(rx_height_m, bool)
        or not math.isfinite(rx_height_m)
        or rx_height_m < 0.0
        or rx_height_m > MAX_ANTENNA_HEIGHT_M
    ):
        raise ModelValidationError(
            "rx_height_m must be finite and within [0, 50000] m",
            details={"rx_height_m": rx_height_m},
        )
    if (
        isinstance(effective_earth_radius_factor, bool)
        or not math.isfinite(effective_earth_radius_factor)
        or effective_earth_radius_factor <= 0.0
        or effective_earth_radius_factor > MAX_EARTH_RADIUS_K_FACTOR
    ):
        raise ModelValidationError(
            "effective_earth_radius_factor must be finite and within (0, 10]",
            details={"effective_earth_radius_factor": effective_earth_radius_factor},
        )

    effective_radius_m = effective_earth_radius_factor * WGS84_MEAN_RADIUS_M
    return math.sqrt(2.0 * effective_radius_m * tx_height_m) + math.sqrt(
        2.0 * effective_radius_m * rx_height_m
    )


def evaluate_terrestrial_applicability(
    inputs: PropagationPathInput,
    *,
    model_id: str,
    effective_earth_radius_factor: float = DEFAULT_EARTH_RADIUS_K_FACTOR,
) -> tuple[str, ...]:
    """Return ordered, non-fatal terrestrial applicability warnings for ``inputs``."""

    warnings: list[str] = []

    # 1. Far-field applicability check
    wavelength_m = _SPEED_OF_LIGHT_M_S / inputs.frequency_hz
    if inputs.distance_m < NEAR_FIELD_WAVELENGTH_MULTIPLE * wavelength_m:
        warnings.append(
            f"Path distance ({inputs.distance_m:.3f} m) is shorter than 10 wavelengths "
            f"({NEAR_FIELD_WAVELENGTH_MULTIPLE * wavelength_m:.3f} m); far-field assumptions "
            f"for '{model_id}' may not hold in the reactive or radiating near-field."
        )

    # 2. Frequency-band applicability checks
    if inputs.frequency_mhz < HF_UPPER_MHZ:
        warnings.append(
            f"Carrier frequency ({inputs.frequency_mhz:g} MHz) is below 30 MHz (HF); "
            f"'{model_id}' models terrestrial baseline loss only and does not predict "
            "ionospheric skywave or groundwave propagation."
        )
    elif inputs.frequency_mhz > SUB_THZ_LOWER_MHZ:
        warnings.append(
            f"Carrier frequency ({inputs.frequency_mhz:g} MHz) exceeds 100 GHz; "
            f"atmospheric gaseous and precipitation attenuation are not modeled by '{model_id}'."
        )

    # 3. Radio-horizon applicability check
    tx_h = inputs.transmitter.antenna_height_m
    rx_h = inputs.receiver.antenna_height_m
    if tx_h is not None and rx_h is not None:
        k_factor = (
            inputs.fresnel_clearance.effective_earth_radius_factor
            if inputs.fresnel_clearance is not None
            else effective_earth_radius_factor
        )
        horizon_m = radio_horizon_distance_m(
            tx_height_m=tx_h,
            rx_height_m=rx_h,
            effective_earth_radius_factor=k_factor,
        )
        if inputs.distance_m > horizon_m:
            warnings.append(
                f"Path distance ({inputs.distance_km:.2f} km) exceeds the smooth-Earth radio "
                f"horizon ({horizon_m / METERS_PER_KM:.2f} km at k={k_factor:.2f} for "
                f"TX={tx_h:g} m, RX={rx_h:g} m); beyond-horizon diffraction, troposcatter, "
                f"or skywave propagation is not modeled by '{model_id}'."
            )
    elif inputs.distance_km > LONG_TERRESTRIAL_PATH_KM:
        warnings.append(
            f"Surface path exceeds 50 km ({inputs.distance_km:.2f} km) without antenna heights; "
            f"Earth curvature, radio horizon, and terrain obstructions are not modeled by "
            f"'{model_id}'."
        )

    # 4. Line-of-sight and first Fresnel-zone obstruction checks
    fresnel = inputs.fresnel_clearance
    if fresnel is not None:
        if fresnel.line_of_sight_obstructed:
            warnings.append(
                f"Terrain profile indicates line-of-sight obstruction "
                f"(clearance {fresnel.min_clearance_m:.2f} m at "
                f"{fresnel.worst_sample_distance_m:.1f} m from TX); terrain diffraction loss "
                f"is not added to '{model_id}' path_loss_db."
            )
        elif fresnel.fresnel_zone_obstructed:
            pct = fresnel.min_fresnel_ratio * 100.0
            warnings.append(
                f"Terrain profile shows partial first Fresnel-zone obstruction "
                f"({pct:.1f}% < 60% clearance at {fresnel.worst_sample_distance_m:.1f} m "
                f"from TX); diffraction attenuation may occur and is not modeled by '{model_id}'."
            )

    return tuple(warnings)
