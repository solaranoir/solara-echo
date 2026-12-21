"""Free-space path loss (FSPL) analytical model (SE-MVP-S05).

Implements ITU-R P.525 free-space basic transmission loss using the exact SI
speed of light ``c = 299_792_458 m/s``:

    FSPL(dB) = 20 * log10(4 * pi * d_m * f_hz / c)
             = FSPL_CONSTANT_KM_MHZ + 20 * log10(d_km) + 20 * log10(f_MHz)

where ``FSPL_CONSTANT_KM_MHZ = 20 * log10(4 * pi * 1e9 / c) ≈ 32.447783 dB``.

Assumptions & limitations
-------------------------
- Unobstructed, lossless, isotropic far-field propagation in free space.
- Does not model terrain profiles, Fresnel clearance, buildings, vegetation,
  ground reflections, multipath fading, atmospheric absorption, or ionospheric
  HF skywave propagation.
- Theoretical outputs do not establish real-world reachability or empirical
  accuracy.
"""

from __future__ import annotations

import math

from app.solaraecho.errors import ModelValidationError
from app.solaraecho.protocol import ApplicabilityRange, ModelCapabilities
from app.solaraecho.schemas import PathLossResult, PropagationPathInput

# Exact SI speed of light in vacuum (m/s).
SPEED_OF_LIGHT_M_S = 299_792_458.0
# Exact constant in km / MHz form: 20 * log10(4 * pi * 1000 m/km * 1e6 Hz/MHz / c) ≈ 32.447783 dB.
FSPL_CONSTANT_KM_MHZ = 20.0 * math.log10(
    (4.0 * math.pi * 1_000.0 * 1_000_000.0) / SPEED_OF_LIGHT_M_S
)

# Advisory thresholds (non-fatal scientific interpretation warnings).
_HF_UPPER_MHZ = 30.0
_NEAR_FIELD_WAVELENGTH_MULTIPLE = 10.0
_LONG_TERRESTRIAL_PATH_KM = 50.0


def _require_positive_finite(value: object, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ModelValidationError(
            f"{name} must be a positive finite number",
            details={"parameter": name},
        )
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0.0:
        raise ModelValidationError(
            f"{name} must be strictly positive and finite",
            details={"parameter": name},
        )
    return numeric


def calculate_fspl_db(*, distance_km: float, frequency_mhz: float) -> float:
    """Calculate ITU-R P.525 free-space path loss in dB from km and MHz."""

    d_km = _require_positive_finite(distance_km, name="distance_km")
    f_mhz = _require_positive_finite(frequency_mhz, name="frequency_mhz")
    return FSPL_CONSTANT_KM_MHZ + 20.0 * math.log10(d_km) + 20.0 * math.log10(f_mhz)


class FreeSpacePathLossModel:
    """ITU-R P.525 unobstructed far-field free-space path loss model."""

    MODEL_ID = "fspl"
    VERSION = "0.1.0"

    def __init__(self) -> None:
        self._capabilities = ModelCapabilities(
            model_id=self.MODEL_ID,
            version=self.VERSION,
            display_name="Free-Space Path Loss (FSPL)",
            summary=(
                "Analytical ITU-R P.525 free-space attenuation in unobstructed "
                "far-field conditions using exact speed-of-light constants."
            ),
            category="analytical_physics",
            deterministic_default=True,
            supports_seeded_stochasticity=False,
            supports_terrain=False,
            supports_aoa=False,
            supports_hf_skywave=False,
            parameters=(),
            applicability=ApplicabilityRange(
                environments=("free_space_ideal", "terrestrial_line_of_sight_ideal"),
                notes=(
                    "Requires strictly positive separation distance and carrier frequency.",
                    "Valid only as an idealized far-field unobstructed lower-bound reference.",
                ),
            ),
            assumptions=(
                "Unobstructed free-space far-field propagation between isotropic radiators.",
                "Exact SI speed-of-light formulation (ITU-R P.525): L = 20 log10(4*pi*d*f/c).",
                "No terrain obstruction, ground reflection, atmospheric loss, or multipath.",
            ),
            limitations=(
                "Does not model terrain elevation, Fresnel clearance, buildings, or foliage.",
                "Does not model ionospheric HF skywave propagation or tropospheric ducting.",
                "Theoretical path loss does not establish real-world reachability or coverage.",
            ),
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        return self._capabilities

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        """Validate that no unknown parameters were passed and emit physics advisories."""

        if inputs.model_parameters:
            unknown = sorted(inputs.model_parameters)
            raise ModelValidationError(
                f"FSPL does not accept model_parameters; unexpected keys: {', '.join(unknown)}",
                details={"model_id": self.MODEL_ID, "unexpected_parameters": unknown},
            )

        self._capabilities.applicability.validate_inputs(
            model_id=self.MODEL_ID,
            frequency_mhz=inputs.frequency_mhz,
            distance_m=inputs.distance_m,
        )

        warnings: list[str] = []
        wavelength_m = SPEED_OF_LIGHT_M_S / inputs.frequency_hz
        if inputs.distance_m < _NEAR_FIELD_WAVELENGTH_MULTIPLE * wavelength_m:
            warnings.append(
                "Path distance is shorter than 10 wavelengths; far-field FSPL assumptions "
                "may not hold in the reactive or radiating near-field."
            )
        if inputs.frequency_mhz < _HF_UPPER_MHZ:
            warnings.append(
                "Carrier frequency is below 30 MHz (HF); FSPL models idealized line-of-sight "
                "spreading only and does not predict ionospheric skywave propagation."
            )
        if inputs.distance_km > _LONG_TERRESTRIAL_PATH_KM:
            warnings.append(
                "Surface path exceeds 50 km; Earth curvature, radio horizon, and terrain "
                "obstructions are not modeled by FSPL."
            )
        return tuple(warnings)

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        """Compute deterministic free-space path loss in dB for canonical path inputs."""

        warnings = self.check_applicability(inputs)
        loss_db = calculate_fspl_db(
            distance_km=inputs.distance_km,
            frequency_mhz=inputs.frequency_mhz,
        )
        return PathLossResult(
            model_id=self.MODEL_ID,
            model_version=self.VERSION,
            path_loss_db=loss_db,
            parameters_used={},
            assumptions=self._capabilities.assumptions,
            warnings=warnings,
        )
